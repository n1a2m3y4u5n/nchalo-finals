"""동승 성사 확률 모델 학습 (이슈 #134). 오프라인 전용: engine 과 scikit-learn 을 쓴다. 실행 경로(ml/ride_match.py)는 쓰지 않는다.

    python -m ml.train_ride_match --labels <라벨.csv.gz>     # 라벨이 있으면 다시 만들지 않는다
    python -m ml.train_ride_match --labels x.csv.gz --regen  # 라벨을 처음부터 다시 만든다(약 10분, 코어 수에 비례)

1) 라벨: 시나리오마다 engine.router.synth_buyers 로 모의 구매자 풀을 뽑고, 내 일행(성별·인원·귀가지)을 얹어
   engine.grouping.form_groups 를 돌려, 내 일행이 절감 20% 이상 조로 묶였는지(matched) 본다(router 의 confirmed 와 같은 기준).
   격자: 지역 3 × 구매자 수 × 종료 창 폭 × 성별(F·M·U) × 일행 1~4 × 귀가지(od_demand 표본 2 + 무작위 좌표 2) × 시드 30,
   출석률 1.0 과 0.6(풀에서 일행 단위로 40% 제외).
2) 나누기: 시드 앞 60% 학습, 다음 20% 보정(isotonic·하한), 뒤 20% 시험. 귀가 구(od_demand 목적지, 무작위 좌표는 가장 가까운 목적지)
   일부를 통째로 시험에만 쓴다(held-out district). 시험은 시드만, 구만, 둘 다 따로 잰다.
3) 모델: 로지스틱(표준화) → isotonic 보정. p_low 는 보정 구간별로, 보정 시드 뒷부분에서 풀 단위 관측 성사율이 예측보다
   10% 확률로 낮았던 정도(풀 간 변동 − 이항 잡음의 10분위 + 평균 과대예측분)다.
4) 비교: 상수 0.65(Beta(13,7) 평균), 포아송 해석식 1-exp(-λ). λ = 일행 수 × 방향 부채꼴 비중 × 성별 계수, 규모 모수는 학습 시드에서 적합.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import random
import sys
import zlib
from datetime import datetime, timedelta, timezone
from multiprocessing import Pool
from pathlib import Path

import importlib

rm = importlib.import_module("ml.ride_match")  # `from ml import ride_match` 는 같은 이름의 함수(ml.ride_match)를 돌려준다

KST = timezone(timedelta(hours=9))
T0 = datetime(2026, 12, 18, 21, 30, tzinfo=KST)
AREAS = ("jamsil", "mapo", "yeouido")
N_GRID = (10, 20, 36, 60, 100, 150, 200)
WIDTH_GRID = (20, 45, 70)
GENDERS = ("F", "M", "U")
PARTIES = (1, 2, 3, 4)
ATT_GRID = (1.0, 0.6)
SEEDS = 30
COLS = ["area", "n", "att", "width", "gender", "party", "seed", "kind", "lat", "lng", "district", "y", "gsize"]
OUT_DIR = Path(__file__).resolve().parent / "models"


def _crc(*parts) -> int:
    return zlib.crc32("|".join(str(p) for p in parts).encode())


# ---------------------------------------------------------------- 지역 요약, 구 나누기
def area_summary() -> tuple[dict, dict]:
    """(실행용 지역 요약, 학습용 구 목록). 요약 = 중심과 수요 [방위, 거리, 비중]."""
    from engine import data, geo
    areas, districts = {}, {}
    for a in AREAS:
        c = data.area_center(a)
        od = sorted(data.od_demand(a), key=lambda r: -float(r["share"]))
        areas[a] = {"center": [round(c[0], 6), round(c[1], 6)],
                    "demand": [[round(geo.bearing_deg(c, (r["lat"], r["lng"])), 1),
                                round(geo.dist_km(c, (r["lat"], r["lng"])), 2), round(float(r["share"]), 5)] for r in od]}
        districts[a] = [{"dest": r["dest"], "lat": float(r["lat"]), "lng": float(r["lng"]), "share": float(r["share"]),
                         "heldout": i % 4 == 2} for i, r in enumerate(od)]  # 비중 상위 1·2위는 학습, 3위부터 4칸마다 시험
    return areas, districts


def nearest_district(dist_rows: list[dict], lat: float, lng: float) -> dict:
    return min(dist_rows, key=lambda d: rm._dist_km((lat, lng), (d["lat"], d["lng"])))


# ---------------------------------------------------------------- 라벨 만들기
def sample_homes(area: str, dist_rows: list[dict], center, pool_key: tuple) -> list[tuple]:
    """풀마다 귀가지 4곳: od_demand 표본 2(비중^0.5 가중 + 1km 퍼짐), 무작위 좌표 2(0.5~40km 로그균등, 방위 균등)."""
    from engine import geo
    R = random.Random(_crc("home", *pool_key))
    w = [d["share"] ** 0.5 for d in dist_rows]
    out = []
    for _ in range(2):
        d = R.choices(dist_rows, weights=w)[0]
        la, ln = geo.offset(d["lat"], d["lng"], R.gauss(0, 1.0), R.gauss(0, 1.0))
        out.append(("od", la, ln))
    for _ in range(2):
        km = math.exp(R.uniform(math.log(0.5), math.log(40.0)))
        la, ln = geo.destination(center[0], center[1], R.uniform(0, 360), km)
        out.append(("rand", la, ln))
    return out


def run_pool(args: tuple) -> list[list]:
    """풀 하나(지역·구매자 수·창 폭·시드)의 모든 일행·귀가지·출석률 조합을 돌려 행 목록을 돌려준다."""
    area, n, width, seed, dist_rows, center = args
    from engine import geo, grouping, router
    win = (T0, T0 + timedelta(minutes=width))
    win_iso = [geo.iso(win[0]), geo.iso(win[1])]
    pool_seed = _crc("pool", area, n, width, seed)
    pool = router.synth_buyers(area, n, pool_seed, win)
    homes = sample_homes(area, dist_rows, center, (area, n, width, seed))
    parties: dict[str, list[dict]] = {}
    for b in pool:
        parties.setdefault(b["party_id"], []).append(b)
    keys = sorted(parties)
    rows = []
    for att in ATT_GRID:
        if att < 1.0:
            R = random.Random(_crc("att", area, n, width, seed))
            kept = [b for k in keys if R.random() < att for b in parties[k]]
        else:
            kept = pool
        for kind, la, ln in homes:
            dname = nearest_district(dist_rows, la, ln)["dest"]
            for g in GENDERS:
                for ps in PARTIES:
                    me = [{"id": f"me-{j + 1}", "gender": g, "home": {"lat": la, "lng": ln}, "end_window": win_iso,
                           "area": area, "party_id": "me"} for j in range(ps)]
                    groups = grouping.form_groups(kept + me, max_size=6 if ps >= 4 else 4)
                    mine = next((x for x in groups if "me-1" in x["members"]), None)
                    ok = bool(mine and mine.get("matched")
                              and (mine.get("min_party_saving") or 0) >= grouping.MIN_SAVING - 0.005)
                    rows.append([area, n, att, width, g, ps, seed, kind, round(la, 6), round(ln, 6), dname, int(ok),
                                 mine["size"] if mine else ps])
    return rows


def generate(path: Path, seeds: int, ns, widths, workers: int) -> int:
    areas, districts = area_summary()
    jobs = [(a, n, w, s, districts[a], areas[a]["center"]) for a in AREAS for n in ns for w in widths
            for s in range(seeds)]
    jobs.sort(key=lambda j: -j[1])  # 큰 풀을 먼저(작업 시간 균형)
    total = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(COLS)
        with Pool(workers) as pl:
            for i, rows in enumerate(pl.imap_unordered(run_pool, jobs, chunksize=2)):
                wr.writerows(rows)
                total += len(rows)
                if (i + 1) % 100 == 0:
                    print(f"  풀 {i + 1}/{len(jobs)}, 행 {total}", file=sys.stderr, flush=True)
    return total


def load_labels(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        out = []
        for r in rd:
            out.append({"area": r["area"], "n": int(r["n"]), "att": float(r["att"]), "width": int(r["width"]),
                        "gender": r["gender"], "party": int(r["party"]), "seed": int(r["seed"]), "kind": r["kind"],
                        "lat": float(r["lat"]), "lng": float(r["lng"]), "district": r["district"], "y": int(r["y"]),
                        "gsize": int(r["gsize"])})
    return out


# ---------------------------------------------------------------- 평가 도구
def brier(y, p) -> float:
    import numpy as np
    y, p = np.asarray(y, float), np.asarray(p, float)
    return float(np.mean((p - y) ** 2)) if len(y) else float("nan")


def logloss(y, p) -> float:
    import numpy as np
    y, p = np.asarray(y, float), np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))) if len(y) else float("nan")


def calib_table(y, p, bins: int = 10) -> dict:
    """예측값 10구간(0.1 간격): 구간별 평균 예측, 관측 성사율, 건수. ece = 건수 가중 |예측 - 관측|."""
    import numpy as np
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    rows, ece = [], 0.0
    for b in range(bins):
        m = idx == b
        k = int(m.sum())
        if k:
            rows.append({"bin": f"{b / bins:.1f}-{(b + 1) / bins:.1f}", "n": k, "mean_pred": round(float(p[m].mean()), 4),
                         "observed": round(float(y[m].mean()), 4)})
            ece += k * abs(float(p[m].mean()) - float(y[m].mean()))
    return {"bins": rows, "ece": round(ece / max(1, len(y)), 4)}


def score_set(y, preds: dict) -> dict:
    out = {"n": int(len(y)), "base_rate": round(float(sum(y) / max(1, len(y))), 4)}
    for name, p in preds.items():
        out[name] = {"brier": round(brier(y, p), 5), "logloss": round(logloss(y, p), 5), "calibration": calib_table(y, p)}
    b0 = out["constant_0.65"]["brier"]
    for name in preds:
        out[name]["brier_skill_vs_constant"] = round(1 - out[name]["brier"] / b0, 4) if b0 else None
    return out


# ---------------------------------------------------------------- 학습

BAND_MIN_ROWS = 20   # 풀×구간 칸이 이 행 수 이상이어야 하한 폭 계산과 적중 검사에 쓴다
BAND_Z = 1.2816      # 정규 10분위


CELL_KINDS = ("pool", "district")


def make_cells(rs: list[dict], preds, kind: str) -> dict:
    cells: dict = {}
    for r, p in zip(rs, preds):
        key = r["pool"] if kind == "pool" else (r["area"], r["district"])
        c = cells.setdefault((key, min(int(p * 10), 9)), [0, 0.0, 0.0])
        c[0] += 1
        c[1] += r["y"]
        c[2] += float(p)
    return cells


def band_delta(cell: dict) -> list[float]:
    """구간별 하한 폭. cell = {(풀, 구간): [행 수, 관측 합, 예측 합]}.
    풀 단위 평균 잔차의 흩어짐에서 이항 표본 잡음을 뺀 풀 간 변동의 10분위 + 평균 과대예측분."""
    import numpy as np
    out = []
    for b in range(10):
        cs = [c for (pk, bb), c in cell.items() if bb == b and c[0] >= BAND_MIN_ROWS]
        if len(cs) < 5:
            out.append(out[-1] if out else 0.05)
            continue
        res = np.array([(c[1] - c[2]) / c[0] for c in cs])
        noise = np.mean([(c[2] / c[0]) * (1 - c[2] / c[0]) / c[0] for c in cs])
        excess = max(0.0, float(res.var()) - float(noise))
        out.append(round(BAND_Z * math.sqrt(excess) + max(0.0, -float(res.mean())), 4))
    return out

def fit_poisson(rows: list[dict], cones: list[float]) -> dict:
    """λ = c[일행 수] × (n_eff / 1.45) × 부채꼴 비중 × (U 이면 gU). 학습 행의 Brier 를 최소로 하는 c(4개)와 gU 를 적합한다."""
    import numpy as np
    from scipy.optimize import minimize
    y = np.array([r["y"] for r in rows], float)
    ne = np.array([r["n"] * r["att"] for r in rows]) / rm.MEAN_PARTY
    cone = np.array(cones)
    u = np.array([r["gender"] == "U" for r in rows])
    pk = np.array([r["party"] - 1 for r in rows])

    def loss(x):
        c = np.exp(x[:4])
        gu = 1 / (1 + np.exp(-x[4]))
        lam = c[pk] * ne * cone * np.where(u, gu, 1.0)
        return float(np.mean((1 - np.exp(-lam) - y) ** 2))

    best = min((minimize(loss, x0, method="Nelder-Mead", options={"maxiter": 4000, "xatol": 1e-4, "fatol": 1e-9})
                for x0 in ([-2, -2, -2, -2, 0.0], [-3, -3, -3, -3, -1.0], [-1, -1, -1, -1, 1.0])), key=lambda r: r.fun)
    return {"c": [round(float(v), 5) for v in np.exp(best.x[:4])], "gU": round(float(1 / (1 + math.exp(-best.x[4]))), 5)}


def train(labels: Path, out_dir: Path, c_reg: float = 1.0) -> dict:
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression

    areas, districts = area_summary()
    held = {(a, d["dest"]) for a in AREAS for d in districts[a] if d["heldout"]}
    rows = load_labels(labels)
    seeds = sorted({r["seed"] for r in rows})
    n_tr, n_cal = int(round(0.6 * len(seeds))), int(round(0.2 * len(seeds)))
    s_tr, s_cal, s_te = set(seeds[:n_tr]), set(seeds[n_tr:n_tr + n_cal]), set(seeds[n_tr + n_cal:])
    s_cal_a, s_cal_b = set(sorted(s_cal)[:len(s_cal) // 2]), set(sorted(s_cal)[len(s_cal) // 2:])

    cone_cache: dict = {}

    def cone_of(r):
        k = (r["area"], round(r["lat"], 6), round(r["lng"], 6))
        if k not in cone_cache:
            cone_cache[k] = rm.cone_share(areas[r["area"]], (r["lat"], r["lng"]))
        return cone_cache[k]

    for r in rows:
        r["cone"], r["dist"] = cone_of(r)
        r["held"] = (r["area"], r["district"]) in held
        r["n_eff"] = r["n"] * r["att"]
        r["pool"] = (r["area"], r["n"], r["width"], r["att"], r["seed"])

    def pick(seed_set, held_flag):
        return [r for r in rows if r["seed"] in seed_set and r["held"] == held_flag]

    train_rows = pick(s_tr, False)
    cal_rows = pick(s_cal, False)
    pc = fit_poisson(train_rows, [r["cone"] for r in train_rows])
    pc["mean_party"] = rm.MEAN_PARTY

    def X(rs):
        return np.array([rm.feature_vector(pc, r["cone"], r["dist"], r["gender"], r["party"], r["n_eff"], r["width"])
                         for r in rs])

    def Y(rs):
        return np.array([r["y"] for r in rs], float)

    Xtr = X(train_rows)
    mean, scale = Xtr.mean(axis=0), Xtr.std(axis=0)
    scale[scale == 0] = 1.0
    lr = LogisticRegression(C=c_reg, max_iter=2000).fit((Xtr - mean) / scale, Y(train_rows))

    def raw(rs):
        return lr.predict_proba((X(rs) - mean) / scale)[:, 1]

    def iso_fit(rs):
        return IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(raw(rs), Y(rs))

    # 하한 폭: 보정 앞 절반으로 isotonic 을 맞추고 뒤 절반에서 풀×구간 평균 잔차의 10분위를 잰다
    iso_a = iso_fit([r for r in cal_rows if r["seed"] in s_cal_a])
    part_b = [r for r in cal_rows if r["seed"] in s_cal_b]
    pb = iso_a.predict(raw(part_b))
    edges = [i / 10 for i in range(11)]
    delta_by = {k: band_delta(make_cells(part_b, pb, k)) for k in CELL_KINDS}
    delta = [max(delta_by[k][i] for k in CELL_KINDS) for i in range(10)]
    iso = iso_fit(cal_rows)  # 최종 보정표는 보정 시드 전체로

    model = {
        "model": rm.MODEL_ID, "features": list(rm.FEATURES), "mean": [round(float(v), 6) for v in mean],
        "scale": [round(float(v), 6) for v in scale], "coef": [round(float(v), 6) for v in lr.coef_[0]],
        "intercept": round(float(lr.intercept_[0]), 6),
        "iso_x": [round(float(v), 5) for v in iso.X_thresholds_], "iso_y": [round(float(v), 5) for v in iso.y_thresholds_],
        "band_edges": edges, "band_delta": delta, "poisson": pc,
        "areas": areas, "defaults": {"n_buyers": 36, "width_min": 45.0},
        "grid": {"n_eff": [min(r["n_eff"] for r in rows), max(r["n_eff"] for r in rows)],
                 "width_min": [min(r["width"] for r in rows), max(r["width"] for r in rows)],
                 "dist_km": [0.0, round(max(r["dist"] for r in rows), 1)]},
        "trained": {"rows": len(rows), "seeds": {"train": sorted(s_tr), "cal": sorted(s_cal), "test": sorted(s_te)},
                    "heldout_districts": sorted(f"{a}:{d}" for a, d in held), "c_reg": c_reg,
                    "label": "form_groups 가 내 일행을 절감 20% 이상 조로 묶음(router confirmed 와 같은 기준)"},
    }

    # ---- 시험
    def predict_all(rs):
        rawp = raw(rs)
        cal = iso.predict(rawp)
        ne = np.array([r["n_eff"] for r in rs]) / rm.MEAN_PARTY
        cone = np.array([r["cone"] for r in rs])
        g = np.array([pc["gU"] if r["gender"] == "U" else 1.0 for r in rs])
        c = np.array([pc["c"][r["party"] - 1] for r in rs])
        return {"model": cal, "constant_0.65": np.full(len(rs), rm.PRIOR_P), "poisson": 1 - np.exp(-c * ne * cone * g),
                "logistic_uncalibrated": rawp}

    hgb = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(Xtr, Y(train_rows))
    sets = {"test_seeds": pick(s_te, False), "test_districts": pick(s_tr | s_cal, True), "test_both": pick(s_te, True)}
    metrics = {"model": rm.MODEL_ID, "label": model["trained"]["label"], "split": model["trained"]["seeds"],
               "heldout_districts": model["trained"]["heldout_districts"], "poisson_params": pc,
               "rows": {"train": len(train_rows), "cal": len(cal_rows), **{k: len(v) for k, v in sets.items()}},
               "logistic": {"features": list(rm.FEATURES), "coef_standardized": model["coef"]}, "sets": {}}
    allt = sets["test_seeds"] + sets["test_districts"] + sets["test_both"]
    sets["test_all"] = allt
    for name, rs in sets.items():
        if not rs:
            continue
        preds = predict_all(rs)
        s = score_set(Y(rs), preds)
        s["hgb_diagnostic_brier"] = round(brier(Y(rs), hgb.predict_proba(X(rs))[:, 1]), 5)
        metrics["sets"][name] = s

    # ---- 하부 집단(시험 전체)
    preds = predict_all(allt)
    yy = Y(allt)

    def group(keyf):
        out = {}
        for k in sorted({keyf(r) for r in allt}, key=str):
            m = np.array([keyf(r) == k for r in allt])
            out[str(k)] = {"n": int(m.sum()), "observed": round(float(yy[m].mean()), 4),
                           "model_pred": round(float(preds["model"][m].mean()), 4),
                           "brier_model": round(brier(yy[m], preds["model"][m]), 4),
                           "brier_constant": round(brier(yy[m], preds["constant_0.65"][m]), 4),
                           "brier_poisson": round(brier(yy[m], preds["poisson"][m]), 4)}
        return out

    metrics["by_group"] = {"area": group(lambda r: r["area"]), "n_eff": group(lambda r: round(r["n_eff"], 1)),
                           "gender": group(lambda r: r["gender"]), "party": group(lambda r: r["party"]),
                           "width": group(lambda r: r["width"]), "attendance": group(lambda r: r["att"]),
                           "home_kind": group(lambda r: r["kind"])}

    # ---- p_low 적중: 시험 풀×구간 단위로 관측 성사율이 p_low 이상인 비율
    pm = preds["model"]
    cover = {}
    for kind in CELL_KINDS:
        tot = hit = 0
        for (pk, b), c in make_cells(allt, pm, kind).items():
            if c[0] < BAND_MIN_ROWS:
                continue
            tot += 1
            hit += (c[1] / c[0]) >= max(0.0, c[2] / c[0] - delta[b])
        cover[kind] = {"cells": tot, "observed_at_or_above_p_low": round(hit / max(1, tot), 3)}
    metrics["p_low_coverage"] = {
        "by_cell_kind": cover, "target": 0.9, "delta_by_bin": dict(zip([f"{e:.1f}" for e in edges[:-1]], delta)),
        "delta_by_cell_kind": {k: dict(zip([f"{e:.1f}" for e in edges[:-1]], v)) for k, v in delta_by.items()},
        "cell": f"예측 구간 x (pool: 모의 풀 = 지역·구매자 수·창·출석·시드 | district: 지역·귀가 구), {BAND_MIN_ROWS}행 이상. "
                "하한 폭은 두 종류 중 큰 값"}

    # ---- 예시
    def example(area, lat, lng, g, ps, n, w=45, att=1.0):
        r = rm.ride_match({"area": area, "home": {"lat": lat, "lng": lng}, "gender": g, "party_size": ps, "n_buyers": n,
                           "end_window": w, "attendance": att}, model=model)
        return {"request": {"area": area, "home": [lat, lng], "gender": g, "party_size": ps, "n_buyers": n,
                            "end_window_min": w, "attendance": att}, "p_match": r["p_match"], "p_low": r["p_low"]}

    metrics["examples"] = [example("jamsil", 37.5663, 126.8349, "F", 2, 36), example("jamsil", 37.5663, 126.8349, "F", 2, 100),
                           example("jamsil", 37.5663, 126.8349, "F", 2, 36, att=0.6),
                           example("jamsil", 37.5663, 126.8349, "U", 1, 36), example("jamsil", 37.5133, 127.1002, "M", 1, 36),
                           example("jamsil", 37.4979, 127.0276, "M", 3, 200),
                           example("mapo", 37.5705, 126.9768, "F", 1, 36), example("yeouido", 37.4795, 126.9516, "M", 4, 100)]
    metrics["notes"] = [
        "라벨은 모의 구매자(synth_buyers)와 귀가 그룹(form_groups) 결과다. 실측 성사율이 아니다. 해외 실증 9.8~20.8%.",
        "구매자 풀은 모든 일행이 같은 종료 창에 끝나고 방향·인원 분포가 od_demand 로 정해진다. 실제 관객 분포와 다를 수 있다.",
        "시험 3종: 시드만(학습에 안 쓴 시드), 구만(학습에 안 쓴 귀가 구), 둘 다. test_all 은 세 종의 합.",
        "constant_0.65 는 기획안 사전 Beta(13,7)의 평균. logistic_uncalibrated 는 isotonic 보정 전, hgb_diagnostic 은 참고용(배포하지 않음)."]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ride_match.json").write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "ride_match_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
    return metrics


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", required=True)
    ap.add_argument("--regen", action="store_true")
    ap.add_argument("--seeds", type=int, default=SEEDS)
    ap.add_argument("--n", default=",".join(map(str, N_GRID)))
    ap.add_argument("--widths", default=",".join(map(str, WIDTH_GRID)))
    ap.add_argument("--workers", type=int, default=max(1, (__import__("os").cpu_count() or 2) - 2))
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    a = ap.parse_args(argv)
    p = Path(a.labels)
    if a.regen or not p.exists():
        n = generate(p, a.seeds, [int(x) for x in a.n.split(",")], [int(x) for x in a.widths.split(",")], a.workers)
        print(f"라벨 {n}행 → {p}", file=sys.stderr)
    return train(p, Path(a.out_dir))


if __name__ == "__main__":
    m = main()
    for k, v in m["sets"].items():
        print(k, v["n"], "brier model/const/poisson:", v["model"]["brier"], v["constant_0.65"]["brier"], v["poisson"]["brier"])
