"""O3 야간 상권 효율 프론티어 (분위수 GBM, SPEC-v2 §2).

질문: "이 상권의 구조(점포·업종·유동·주거)라면 야간 매출 비중이 **어디까지** 갈 수 있나?"
평균 예측(alley_score)은 '보통 이 정도'를, 분위수 0.9 예측은 '같은 구조의 잘하는 상권 상위 10% 수준'을 준다.

- 모델: HistGradientBoostingRegressor(loss="quantile") 를 q = 0.1, 0.5, 0.9 로 3개 학습.
  0.5·0.9 가 본 지표이고 0.1 은 80% 구간(interval)의 아래 끝을 위해 같이 학습한다.
- 특징·타깃·표본 필터는 alley_score 와 **완전히 같다**(alley_score.featurize/target/choose_cat_keys 재사용).
  같은 시기 야간 매출 필드(sales_21_24, sales_00_06, sales_17_21, 전년 야간 비중, 외식업 야간 비중,
  주말 매출 비중 = alley_score.LEAK_FIELDS)는 입력에 없다.
- 5겹 CV(out-of-fold): 분위수별 pinball loss(+상수 분위수 기준선 대비 skill), q90 경험적 커버리지
  (실제 ≤ q90 비율, 목표 0.90), [q10, q90] 구간 커버리지(목표 0.80), 분위수 교차 비율.
- 보정(cross-conformal, CQR 단측): 폴드 k 의 q90 은 다른 폴드 OOF 잔차(y − q90)의 0.9 분위수만큼 옮긴다.
  보정 전·후 커버리지를 모두 보고한다. 최종 achievable 은 보정된 q90(상수 이동이라 순위는 그대로).
- 상권별 값(학습에 들어간 상권은 OOF 예측 = 자기 값을 외우지 않은 예측):
  actual(실제 야간 매출 비중), q50, q90(=achievable), gap = q90 − actual, efficiency = actual / q90,
  interval = [q10, q90], position(frontier/above_median/below_median), headroom_sales_won(gap × 분기 매출).

결과: data/scores/frontier_scores.json, 지표: data/models/frontier_metrics.json.
`frontier_scores(area)` 는 캐시 파일만 읽는다(< 50ms). 캐시가 없거나 데이터 지문이 다르면 한 번 학습한다.
빌드: `python -m engine.frontier` (app/ 에서).
"""
from __future__ import annotations

import json
import math
import threading

from . import alley_score, data, geo

QUANTILES = (0.1, 0.5, 0.9)
TARGET_Q = 0.9
SCORES_FILE = "frontier_scores.json"
METRICS_FILE = "frontier_metrics.json"
MODEL_ID = "frontier-qgbm-v1"
INPUTS = ["OA-15572", "OA-15568", "OA-15577", "OA-15560", "OA-15584", "OA-15569"]

_lock = threading.Lock()
_cache: dict = {}


# ---------------------------------------------------------------- 지표
def pinball(y, pred, q: float) -> float:
    """평균 pinball(분위수) 손실. y, pred: 같은 길이의 수열."""
    tot = 0.0
    n = 0
    for a, b in zip(y, pred):
        d = float(a) - float(b)
        tot += max(q * d, (q - 1.0) * d)
        n += 1
    return tot / n if n else 0.0


def _conformal_offset(resid, level: float) -> float:
    """잔차 분포의 유한표본 보정 분위수 ceil((n+1)·level)/n (split-conformal)."""
    import numpy as np
    r = np.sort(np.asarray(resid, dtype=float))
    n = len(r)
    if n == 0:
        return 0.0
    k = min(n - 1, max(0, int(math.ceil((n + 1) * level)) - 1))
    return float(r[k])


def _dataset(features_all: list[dict]):
    import numpy as np
    allrows = [r for r in features_all or [] if isinstance(r, dict)]
    rows = [r for r in allrows if alley_score._ok(alley_score.target(r)) and 0.0 <= alley_score.target(r) <= 1.0
            and alley_score._f(r.get("stores"), 0) > 0]
    cat_keys = alley_score.choose_cat_keys(rows)
    X = np.array([alley_score.featurize(r, cat_keys) for r in rows], dtype=float)
    y = np.array([alley_score.target(r) for r in rows], dtype=float)
    return allrows, rows, cat_keys, X, y


def _keep_mask(X):
    """학습 표본에서 전부 결측인 특징 열은 뺀다(예: fixture 에는 00~06시 유동·고객 연령 비중이 없다).
    실제 데이터는 모든 열에 값이 있어 마스크가 전부 True → 결과가 바뀌지 않는다."""
    import numpy as np
    if X.ndim != 2 or X.shape[0] == 0:
        return None
    keep = ~np.all(np.isnan(X), axis=0)
    return None if bool(keep.all()) else keep


# 분위수별 설정. q50 은 alley_score 와 같은 설정, 꼬리 분위수(q10·q90)는 더 강한 규제.
# 6개 후보 격자를 같은 5겹 CV 로 비교해 골랐다(q90 pinball 0.00992 → 0.00944, 원 커버리지 0.83 → 0.87;
# 같은 폴드에서 고른 것이라 약간 낙관적일 수 있음 — 그래서 커버리지는 cross-conformal 로 따로 보정한다).
HPARAMS = {
    0.5: {"max_iter": 300, "learning_rate": 0.05, "max_leaf_nodes": 15, "min_samples_leaf": 20},
    "tail": {"max_iter": 100, "learning_rate": 0.05, "max_leaf_nodes": 8, "min_samples_leaf": 80},
}


def _make(q: float, seed: int, n: int):
    from sklearn.ensemble import HistGradientBoostingRegressor
    hp = dict(HPARAMS.get(q) or HPARAMS["tail"])
    hp["min_samples_leaf"] = max(5, min(hp["min_samples_leaf"], n // 20))
    return HistGradientBoostingRegressor(loss="quantile", quantile=q, l2_regularization=1.0, early_stopping=False,
                                         random_state=seed, **hp)


# ---------------------------------------------------------------- 학습
def train_frontier(features_all: list[dict] | None = None, save: bool = True, seed: int = 42,
                   folds: int = 5) -> dict:
    """분위수 GBM 3개 학습 + 5겹 CV 지표 + 상권별 프론티어 점수. save=True 면 JSON 두 개를 쓴다.

    반환: metrics dict (+ "_scores": 상권별 점수, 파일·메모리 캐시는 전체 데이터 학습 또는 save=True 일 때만 갱신)."""
    import numpy as np
    from sklearn.model_selection import KFold

    official = features_all is None          # 실제(또는 fixture) 전체 데이터로 학습할 때만 캐시를 바꾼다
    if features_all is None:
        features_all = data.load_or("alley_features_all", None) or []
    allrows, rows, cat_keys, X, y = _dataset(features_all)
    keep = _keep_mask(X)
    if keep is not None:
        X = X[:, keep]
    if len(rows) < 30:
        raise ValueError(f"학습 표본이 너무 적습니다: {len(rows)}건")
    n = len(rows)
    folds = folds if n >= 50 else 3
    kf = KFold(n_splits=folds, shuffle=True, random_state=seed)
    split = list(kf.split(X))
    oof = {q: np.zeros(n) for q in QUANTILES}
    fold_id = np.zeros(n, dtype=int)
    per_fold = []
    for fi, (tr, te) in enumerate(split):
        fold_id[te] = fi
        rec = {"fold": fi, "n_test": int(len(te))}
        for q in QUANTILES:
            m = _make(q, seed, n).fit(X[tr], y[tr])
            pr = m.predict(X[te])
            oof[q][te] = pr
            const = float(np.quantile(y[tr], q))
            rec[f"pinball_q{int(q*100)}"] = round(pinball(y[te], pr, q), 5)
            rec[f"pinball_const_q{int(q*100)}"] = round(pinball(y[te], [const] * len(te), q), 5)
        rec["coverage_q90"] = round(float(np.mean(y[te] <= oof[0.9][te])), 4)
        per_fold.append(rec)

    raw = np.vstack([oof[q] for q in QUANTILES]).T            # n × 3
    crossing = float(np.mean((raw[:, 0] > raw[:, 1]) | (raw[:, 1] > raw[:, 2])))
    fixed = np.sort(raw, axis=1)                                # 재배열(rearrangement)로 교차 제거
    q10, q50, q90 = fixed[:, 0], fixed[:, 1], fixed[:, 2]

    # cross-conformal: 폴드 k 는 다른 폴드 잔차로 보정
    q90_cal = np.zeros(n)
    lo_cal, hi_cal = np.zeros(n), np.zeros(n)
    for fi, (tr, te) in enumerate(split):
        off = _conformal_offset(y[tr] - q90[tr], TARGET_Q)
        q90_cal[te] = q90[te] + off
        e = np.maximum(q10[tr] - y[tr], y[tr] - q90[tr])
        off2 = _conformal_offset(e, 0.8)
        lo_cal[te], hi_cal[te] = q10[te] - off2, q90[te] + off2
    off_all = _conformal_offset(y - q90, TARGET_Q)
    off_int = _conformal_offset(np.maximum(q10 - y, y - q90), 0.8)

    def pin_summary(q, pred):
        mod = pinball(y, pred, q)
        const = float(np.mean([r[f"pinball_const_q{int(q*100)}"] * r["n_test"] for r in per_fold])) * folds / n
        return {"pinball": round(mod, 5), "pinball_constant_baseline": round(const, 5),
                "skill": round(1.0 - mod / const, 4) if const > 0 else None,
                "fold_pinball": [r[f"pinball_q{int(q*100)}"] for r in per_fold]}

    cov90 = [float(np.mean(y[te] <= q90[te])) for _, te in split]
    cov90c = [float(np.mean(y[te] <= q90_cal[te])) for _, te in split]
    metrics = {
        "model": "HistGradientBoostingRegressor(loss='quantile')",
        "model_id": MODEL_ID,
        "target": "night_sales_share (21~24시 매출 / 전체 매출)",
        "quantiles": list(QUANTILES),
        "trained_on": "data" if data.source_of("alley_features_all") == "data" else "fixture",
        "n_samples": int(n),
        "n_dropped_null_target": int(len(allrows) - n),
        "n_features": len(_kept_names(cat_keys, keep)),
        "features": _kept_names(cat_keys, keep),
        "excluded_leak_fields": list(alley_score.LEAK_FIELDS),
        "hyperparameters": {str(k): v for k, v in HPARAMS.items()},
        "cv_folds": folds,
        "cv": {
            "q10": pin_summary(0.1, q10), "q50": pin_summary(0.5, q50), "q90": pin_summary(0.9, q90),
            "coverage_q90_raw": round(float(np.mean(y <= q90)), 4),
            "coverage_q90_raw_fold_sd": round(float(np.std(cov90)), 4),
            "coverage_q90_calibrated": round(float(np.mean(y <= q90_cal)), 4),
            "coverage_q90_calibrated_fold_sd": round(float(np.std(cov90c)), 4),
            "coverage_q50_raw": round(float(np.mean(y <= q50)), 4),
            "coverage_q10_raw": round(float(np.mean(y <= q10)), 4),
            "interval80_coverage_raw": round(float(np.mean((y >= q10) & (y <= q90))), 4),
            "interval80_coverage_calibrated": round(float(np.mean((y >= lo_cal) & (y <= hi_cal))), 4),
            "interval80_mean_width_raw": round(float(np.mean(q90 - q10)), 4),
            "quantile_crossing_rate_before_fix": round(crossing, 4),
            "conformal_offset_q90": round(off_all, 5),
            "conformal_offset_interval80": round(off_int, 5),
            "per_fold": per_fold,
        },
        "calibration": "cross-conformal(CQR 단측): 폴드 k 의 q90 을 나머지 폴드 OOF 잔차 0.9 분위수만큼 이동. "
                       "achievable = 보정 q90 (상수 이동이라 gap 순위 불변)",
        "target_mean": round(float(y.mean()), 4),
        "data_fingerprint": data.fingerprint("alley_features_all"),
        "trained_at": geo.iso(geo.now_kst()),
        "inputs": INPUTS,
    }

    # 최종 모델(전체 학습): 학습에 없던 상권(대상 지역 alleys 중 표본 필터에 걸린 곳)용
    finals = {q: _make(q, seed, n).fit(X, y) for q in QUANTILES}
    oof_by_code = {str(r.get("code")): (float(q10[i]), float(q50[i]), float(q90[i])) for i, r in enumerate(rows)}
    scores = _score_rows(allrows, data.alleys(), cat_keys, finals, oof_by_code, off_all, off_int, keep=keep)
    metrics["n_scored"] = len(scores)
    metrics["comparison_jamsil"] = compare_with_alley_scores(scores, "jamsil")
    doc = {"built_at": metrics["trained_at"], "model_id": MODEL_ID, "data_fingerprint": metrics["data_fingerprint"],
           "data_size": _data_size(),
           "conformal_offset_q90": round(off_all, 5), "definition": {
               "actual": "실제 야간(21~24시) 매출 비중", "q50": "같은 구조 상권의 중앙값(분위수 GBM)",
               "q90": "achievable: 같은 구조 상권 상위 10% 수준(보정 q90)", "gap": "q90 − actual (>0 이면 성장 여지)",
               "efficiency": "actual / q90 (1 이상이면 프론티어 위)", "interval": "[q10, q90] 80% 예측 구간",
               "headroom_sales_won": "gap × 분기 매출(원): 프론티어까지 늘 수 있는 분기 야간 매출(가정: 총매출 불변)"},
           "alleys": scores}
    if official or save:
        with _lock:
            _cache.clear()
            _cache["doc"] = doc
            _cache["metrics"] = metrics
    if save:
        sd, md = data.scores_dir(), data.models_dir()
        sd.mkdir(parents=True, exist_ok=True)
        md.mkdir(parents=True, exist_ok=True)
        with (sd / SCORES_FILE).open("w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        with (md / METRICS_FILE).open("w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=1)
    return dict(metrics, _scores=scores) if not (official or save) else metrics


def _row_out(r: dict, qs: tuple, off_q90: float, off_int: float) -> dict | None:
    actual = alley_score.target(r)
    if not alley_score._ok(actual):
        return None
    lo, mid, hi = sorted(min(1.0, max(0.0, v)) for v in qs)
    ach = min(1.0, max(mid, hi + off_q90))
    gap = ach - actual
    eff = actual / ach if ach > 1e-9 else None
    if actual >= ach:
        pos = "frontier"
    elif actual >= mid:
        pos = "above_median"
    else:
        pos = "below_median"
    st = alley_score._f(r.get("sales_total"))
    head = int(round(max(0.0, gap) * st)) if alley_score._ok(st) and st > 0 else None
    return {"code": str(r.get("code")), "name": r.get("name"), "type": r.get("type"), "area": r.get("area"),
            "district": r.get("district"), "lat": r.get("lat"), "lng": r.get("lng"),
            "actual": round(actual, 4), "q10": round(lo, 4), "q50": round(mid, 4), "q90": round(ach, 4),
            "q90_raw": round(hi, 4), "achievable": round(ach, 4), "gap": round(gap, 4),
            "efficiency": round(eff, 4) if eff is not None else None,
            "interval": [round(max(0.0, lo - off_int), 4), round(min(1.0, hi + off_int), 4)],
            "position": pos, "headroom_sales_won": head}


def _kept_names(cat_keys, keep) -> list[str]:
    names = alley_score.feature_names(cat_keys)
    return names if keep is None else [n for n, k in zip(names, keep) if k]


def _score_rows(allrows, area_alleys, cat_keys, finals, oof_by_code, off_q90, off_int, keep=None) -> list[dict]:
    import numpy as np
    by_code: dict[str, dict] = {}
    for r in allrows:
        by_code[str(r.get("code"))] = r
    for a in area_alleys or []:          # 대상 지역 alleys.json 이 features 에 없으면 추가
        by_code.setdefault(str(a.get("code")), a)
    rows = list(by_code.values())
    need = [r for r in rows if str(r.get("code")) not in oof_by_code]
    pred = {}
    if need:
        Xn = np.array([alley_score.featurize(r, cat_keys) for r in need], dtype=float)
        if keep is not None:
            Xn = Xn[:, keep]
        ps = np.vstack([finals[q].predict(Xn) for q in QUANTILES]).T
        for r, p in zip(need, ps):
            pred[str(r.get("code"))] = tuple(float(v) for v in p)
    area_of = {str(a.get("code")): a.get("area") for a in area_alleys or []}
    out = []
    for r in rows:
        c = str(r.get("code"))
        qs = oof_by_code.get(c) or pred.get(c)
        if qs is None:
            continue
        o = _row_out(r, qs, off_q90, off_int)
        if o is None:
            continue
        o["area"] = o["area"] or area_of.get(c)
        o["oof"] = c in oof_by_code
        out.append(o)
    # 지역 내 gap 순위
    by_area: dict = {}
    for o in out:
        if o["area"]:
            by_area.setdefault(o["area"], []).append(o)
    for lst in by_area.values():
        lst.sort(key=lambda o: (-o["gap"], o["code"]))
        for i, o in enumerate(lst):
            o["gap_rank_in_area"] = i + 1
    out.sort(key=lambda o: (o["area"] is None, o["area"] or "", -o["gap"], o["code"]))
    return out


# ---------------------------------------------------------------- 기존 잠재력 점수와 비교
def _spearman(a: list[float], b: list[float]) -> float | None:
    from scipy.stats import spearmanr
    if len(a) < 3:
        return None
    v = spearmanr(a, b).statistic
    return round(float(v), 4) if v == v else None


def compare_with_alley_scores(scores: list[dict], area: str = "jamsil", top: int = 10) -> dict:
    """프론티어 gap 순위 vs alley_scores.json 잠재력(potential) 순위. 차이 원인을 자동으로 설명한다."""
    doc = None
    p = data.scores_dir() / "alley_scores.json"
    try:
        with p.open(encoding="utf-8") as f:
            doc = json.load(f)
        rows = [a for a in doc.get("alleys", []) if a.get("area") == area]
        src = "data/scores/alley_scores.json"
    except (OSError, ValueError):
        rows = alley_score.scored_alleys(area)
        src = "alley_score.scored_alleys (live)"
    fr = {o["code"]: o for o in scores if o.get("area") == area}
    both = [a for a in rows if str(a["code"]) in fr]
    if not both:
        return {"area": area, "n": 0, "note": "비교할 상권 없음"}
    pot = sorted(both, key=lambda a: (-float(a.get("potential") or 0), str(a["code"])))
    pr = {str(a["code"]): i + 1 for i, a in enumerate(pot)}
    gp = sorted(both, key=lambda a: (-fr[str(a["code"])]["gap"], str(a["code"])))
    gr = {str(a["code"]): i + 1 for i, a in enumerate(gp)}
    codes = [str(a["code"]) for a in both]
    disp = [a for a in both if a.get("role") != "anchor"]
    top_pot = [str(a["code"]) for a in pot[:top]]
    top_gap = [str(a["code"]) for a in gp[:top]]

    def why(a: dict) -> list[str]:
        c = str(a["code"])
        f = fr[c]
        parts = a.get("potential_parts") or {}
        out = []
        if a.get("role") == "anchor":
            out.append("이미 뜬 상권(앵커)이라 잠재력이 30 이하로 묶임 — 프론티어는 이 제한이 없다")
        mean_gap = a.get("gap")
        if mean_gap is not None and f["gap"] - mean_gap > 0.04:
            out.append(f"구조가 이질적이라 상위 10% 수준(q90 {f['q90']*100:.0f}%)이 평균 예측"
                       f"({(a.get('predicted_night_share') or 0)*100:.0f}%)보다 훨씬 높음")
        if parts.get("access") is not None and parts["access"] < 0.35:
            out.append(f"앵커 접근성 낮음(access {parts['access']:.2f}) — 잠재력은 감점, 프론티어는 무관")
        if parts.get("access") is not None and parts["access"] > 0.8 and pr[c] < gr[c]:
            out.append(f"앵커 접근성 높음(access {parts['access']:.2f})이 잠재력 순위를 끌어올림")
        if parts.get("residential_penalty", 0) > 0.3:
            out.append(f"주거·소음 벌점 {parts['residential_penalty']:.2f} — 잠재력만 감점")
        if parts.get("viability") is not None and parts["viability"] < 0.9:
            out.append(f"야간 업종 점포가 적어 규모 감점(viability {parts['viability']:.2f})")
        if parts.get("demand") is not None and parts["demand"] > 0.8 and pr[c] < gr[c]:
            out.append(f"기존 유동이 많아(demand {parts['demand']:.2f}) 잠재력 가점")
        if f["position"] == "frontier":
            out.append("실제 야간 비중이 이미 q90 이상(프론티어 위) → gap 음수")
        if f["actual"] <= 0.0:
            out.append("실제 야간 매출 0(소규모 상권 추정매출 미집계 가능성) — 비율 gap 만 크고 금액 여지는 작음")
        return out or ["두 점수 모두 구조 대비 여지를 보지만 가중치 구성(접근성·점포·유동 45%)이 다름"]

    diffs = sorted(codes, key=lambda c: (-abs(pr[c] - gr[c]), c))[:6]
    by = {str(a["code"]): a for a in both}
    viable = [c for c in codes if alley_score._f(by[c].get("night_stores"), 0.0) >= 25]
    head = sorted(codes, key=lambda c: (-(fr[c].get("headroom_sales_won") or 0), c))
    hr = {c: i + 1 for i, c in enumerate(head)}
    return {
        "area": area, "source": src, "n": len(both),
        "spearman_gap_vs_potential": _spearman([fr[c]["gap"] for c in codes],
                                               [float(by[c].get("potential") or 0) for c in codes]),
        "spearman_gap_vs_potential_dispersal_only": _spearman(
            [fr[str(a["code"])]["gap"] for a in disp], [float(a.get("potential") or 0) for a in disp]),
        "spearman_frontier_gap_vs_mean_gap": _spearman(
            [fr[c]["gap"] for c in codes if by[c].get("gap") is not None],
            [float(by[c]["gap"]) for c in codes if by[c].get("gap") is not None]),
        "spearman_gap_vs_potential_viable_only": _spearman(
            [fr[c]["gap"] for c in viable], [float(by[c].get("potential") or 0) for c in viable]),
        "n_viable_night_stores_ge_25": len(viable),
        "spearman_headroom_won_vs_potential": _spearman(
            [float(fr[c].get("headroom_sales_won") or 0) for c in codes],
            [float(by[c].get("potential") or 0) for c in codes]),
        f"top{top}_overlap": len(set(top_pot) & set(top_gap)),
        f"top{top}_overlap_potential_vs_headroom_won": len(set(top_pot) & set(head[:top])),
        f"top{top}_by_headroom_won": [{"code": c, "name": by[c].get("name"),
                                       "headroom_sales_won": fr[c].get("headroom_sales_won"),
                                       "frontier_gap": fr[c]["gap"], "potential": by[c].get("potential"),
                                       "potential_rank": pr[c], "role": by[c].get("role")} for c in head[:top]],
        f"top{top}_by_potential": [{"code": c, "name": by[c].get("name"), "potential": by[c].get("potential"),
                                    "frontier_gap": fr[c]["gap"], "frontier_rank": gr[c]} for c in top_pot],
        f"top{top}_by_frontier_gap": [{"code": c, "name": by[c].get("name"), "frontier_gap": fr[c]["gap"],
                                       "efficiency": fr[c]["efficiency"], "potential": by[c].get("potential"),
                                       "potential_rank": pr[c]} for c in top_gap],
        "largest_rank_differences": [{"code": c, "name": by[c].get("name"), "potential_rank": pr[c],
                                      "frontier_rank": gr[c], "headroom_rank": hr[c],
                                      "potential": by[c].get("potential"),
                                      "frontier_gap": fr[c]["gap"], "role": by[c].get("role"), "why": why(by[c])}
                                     for c in diffs],
        "explanation": ("잠재력(alley_score)은 평균 예측 대비 갭 30% + 구조 적합 20% + 앵커 접근성 20% + 야간 점포 15% + "
                        "기존 유동 15% − 주거 벌점이고 앵커는 30점 상한이다. 프론티어 gap 은 '같은 구조 상위 10% 수준까지 남은 "
                        "야간 매출 비중'만 본다. 그래서 (1) 접근성·주거 벌점 때문에 잠재력이 낮지만 구조상 여지가 큰 골목은 "
                        "프론티어에서 올라가고, (2) 앵커와 가까워 잠재력이 높지만 이미 구조 대비 잘하고 있는 상권은 내려간다. "
                        "(3) 구조가 이질적인(업종 구성이 넓은) 상권은 평균 예측보다 q90 이 훨씬 높아 gap 이 커진다. "
                        "(4) 비율 gap 상위에는 야간 업종 점포가 적거나 실제 야간 매출이 0으로 잡힌 소규모 상권이 많다 — "
                        "잠재력은 규모 감점(viability)으로 이들을 내리므로, 실무 순위는 금액 여지(headroom_sales_won)나 "
                        "야간 점포 25곳 이상 상권으로 본다. "
                        "라우터에는 둘을 함께 쓴다(hooks_h.apply_frontier: 효용에 gap 가점, 규모 감점 동일 적용)."),
    }


# ---------------------------------------------------------------- 조회 (API)
def _load_doc() -> dict | None:
    fp = data.fingerprint("alley_features_all")
    with _lock:
        d = _cache.get("doc")
    if d is not None and d.get("data_fingerprint") == fp:
        return d
    p = data.scores_dir() / SCORES_FILE
    try:
        with p.open(encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = None
    if d is not None and (d.get("data_fingerprint") == fp or
                          (d.get("data_size") is not None and d.get("data_size") == _data_size())):
        # 같은 데이터 파일(크기 동일)이면 mtime 이 달라도(복사·배포) 캐시를 쓴다
        with _lock:
            _cache["doc"] = d
        return d
    return None


def _data_size() -> int | None:
    p = data.path_of("alley_features_all")
    try:
        return p.stat().st_size if p is not None else None
    except OSError:
        return None


def frontier_metrics() -> dict | None:
    with _lock:
        m = _cache.get("metrics")
    if m is not None:
        return m
    try:
        with (data.models_dir() / METRICS_FILE).open(encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    with _lock:
        _cache["metrics"] = m
    return m


def frontier_scores(area: str | None = None, train_if_missing: bool = True) -> list[dict]:
    """[{code, name, type, area, actual, q10, q50, q90, achievable, gap, efficiency, interval, position,
    headroom_sales_won, gap_rank_in_area, oof}] — area=None 이면 서울 전체. gap 내림차순."""
    d = _load_doc()
    if d is None:
        if not train_if_missing:
            return []
        train_frontier(save=data.source_of("alley_features_all") == "data")
        with _lock:
            d = _cache.get("doc")
    rows = d.get("alleys", []) if d else []
    if area is not None:
        data.area(area)            # 알 수 없는 지역이면 KeyError
        rows = [r for r in rows if r.get("area") == area]
    return sorted(rows, key=lambda r: (-r["gap"], r["code"]))


def gap_of(code: str) -> dict | None:
    """상권 코드 → 프론티어 행 (hooks_h 가 쓴다)."""
    d = _load_doc()
    if d is None:
        return None
    with _lock:
        idx = _cache.get("idx")
        if idx is None or idx[0] is not d:
            idx = (d, {r["code"]: r for r in d.get("alleys", [])})
            _cache["idx"] = idx
    return idx[1].get(str(code))


def api_payload(area: str) -> dict:
    """GET /api/frontier?area= 응답."""
    m = frontier_metrics() or {}
    cv = m.get("cv") or {}
    return {"area": area, "alleys": frontier_scores(area), "model": {
        "id": MODEL_ID, "n_samples": m.get("n_samples"), "cv_folds": m.get("cv_folds"),
        "pinball_q50": (cv.get("q50") or {}).get("pinball"), "pinball_q90": (cv.get("q90") or {}).get("pinball"),
        "skill_q90": (cv.get("q90") or {}).get("skill"), "coverage_q90_raw": cv.get("coverage_q90_raw"),
        "coverage_q90_calibrated": cv.get("coverage_q90_calibrated")},
        "data_sources": INPUTS, "fallback": False}


if __name__ == "__main__":
    met = train_frontier()
    cv = met["cv"]
    print(json.dumps({"n": met["n_samples"], "q50": cv["q50"]["pinball"], "q90": cv["q90"]["pinball"],
                      "skill_q90": cv["q90"]["skill"], "cov90_raw": cv["coverage_q90_raw"],
                      "cov90_cal": cv["coverage_q90_calibrated"], "int80": cv["interval80_coverage_raw"],
                      "cmp": {k: v for k, v in met["comparison_jamsil"].items() if k.startswith("spearman")
                              or k.startswith("top10_overlap")}}, ensure_ascii=False, indent=1))
