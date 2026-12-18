"""서울 전 지하철역 행사 밤 표 만들기 (#306). 실행: python -m ml.train_venue_any [OA-12921 2025 CSV] [OA-22441 2025 CSV]

공연장 예측을 과거 자료가 있는 4곳에서 서울 어느 공연장이든으로 넓히려고, 역마다 같은 표를 만든다.
1) OA-12921(서울교통공사 1~8호선 역별·일별·시간대별 승하차, 2025)과 OA-22441(9호선 2·3단계 언주~중앙보훈병원 13역,
   "순승차")에서 역 이름별(호선 합) 날짜별 21~23시 승차. 9호선 파일은 경로를 줄 때만 더한다.
2) log1p 승차 → 요일 중앙값 + 월 보정 기준선 → z = 잔차 / 아래쪽 잔차 퍼짐(1.4826·중앙값, 하한 0.10).
   깨끗한 밤만으로 네 번 다시. 시즌 행사 역(종합운동장형)은 비시즌 밤만으로 기준선(detect 설명). linger 의 혼합 EM 대신 고정 문턱.
3) 행사 밤 = z ≥ 2.5 (기존 4곳 linger 판정과 겹침이 3.0 보다 높아서 고름, 지표 파일 agreement). 역마다 요일×월 계층 빈도(#195 hier_table, a1=30, a2=10)로 행사 밤 확률 표.
4) 행사 밤 초과 승차(승차 − 기준선) 중앙값·80%·90% 분위.
검증: 짝수 주 판정으로 만든 표로 홀수 주 판정을 예측(요일만 빈도 기준선과 비교), 기존 4곳 대표역은 linger 판정과 일치율.
결과: ml/models/venue_any.json(런타임 표), ml/models/venue_any_metrics.json.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .event_forecast import hier_table
from .recompute_10_6 import DAYS, load

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "models" / "venue_any.json"
OUT_METRICS = Path(__file__).resolve().parent / "models" / "venue_any_metrics.json"
A1, A2, Z_EVENT, FLOOR = 30.0, 10.0, 2.5, 0.10
# 기존 4곳 대표역(linger primary_station 의 역 이름)
KNOWN = {"POI109": "종합운동장", "POI106": "월드컵경기장", "POI127": "올림픽공원", "POI105": "여의나루"}


def norm(name: str) -> str:
    """'올림픽공원(한국체대)' → '올림픽공원', '서울역' 은 그대로(stations_seoul 이름과 맞춤)."""
    n = re.sub(r"\(.*?\)", "", str(name)).strip()
    return n


def boardings(content: bytes, line9: bytes | None = None) -> dict[tuple[str, str], np.ndarray]:
    """(역 이름, 호선) → 365일 21~23시 승차. 365일이 다 있는 줄만.

    OA-12921 열 22·23 = 21-22·22-23시. OA-22441(9호선 2·3단계)은 열 6+시 → 27·28, 구분 '순승차'.
    """
    acc: dict[tuple, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in csv.reader(io.StringIO(content.decode("cp949"), newline="")):
        if len(r) > 23 and r[5] == "승차" and r[1][:4] == "2025":
            try:
                acc[(norm(r[4]), r[2])][r[1]] += int(r[22]) + int(r[23])
            except ValueError:
                continue
    for r in csv.reader(io.StringIO(line9.decode("cp949"), newline="")) if line9 else []:
        if len(r) > 28 and r[5] == "순승차" and r[1][:4] == "2025":
            try:
                acc[(norm(r[4]), "9호선")][r[1]] += int(r[27]) + int(r[28])
            except ValueError:
                continue
    out = {}
    for key, by_day in acc.items():
        if len(by_day) >= 360:
            out[key] = np.array([by_day.get(d.isoformat(), np.nan) for d in DAYS], dtype=float)
    return out


def _scale(r: np.ndarray, pick: np.ndarray) -> float:
    """아래쪽 잔차만으로 잰 퍼짐(행사로 위쪽이 두꺼워도 부풀지 않음)."""
    neg = pick & (r <= 0)
    return max(1.4826 * float(np.median(-r[neg])), FLOOR) if neg.sum() >= 5 else FLOOR


def detect(x: np.ndarray, days: list | None = None) -> tuple[np.ndarray, np.ndarray, bool]:
    """행사 밤(z ≥ Z_EVENT), 기준선 승차(사람 수), 시즌 제외 여부.

    - 보통 역: 요일 중앙값 + 월 보정 기준선. 시작은 요일별 25% 분위, 깨끗한 밤(z < Z)만으로 네 번 다시 만든다.
      퍼짐은 아래쪽 잔차로만 잰다(행사가 많으면 MAD 가 부풀어 행사를 못 잡는다).
    - 시즌 행사 역(4~10월 중앙값 상승이 25% 분위 상승보다 log 0.5 넘게 큼 = 시즌에 두 봉우리, 쉬는 날은 평소 수준):
      종합운동장처럼 시즌 밤 절반 넘게가 행사라 월 보정이 행사를 먹는다 → 비시즌 밤만으로 요일 기준선(linger 와 같은 처리).
      한강공원처럼 시즌 내내 고르게 오르는 역(여의나루·자양·동작)은 두 분위가 같이 올라 여기에 들지 않는다.
    """
    lx = np.log1p(x)
    have = ~np.isnan(lx)
    days = days or DAYS   # x 와 같은 길이의 날짜(요일·월을 여기서 읽는다)
    wd = np.array([d.weekday() for d in days])
    mo = np.array([d.month for d in days])
    season = (mo >= 4) & (mo <= 10)
    q = lambda m, p: float(np.percentile(lx[m & have], p))
    jump50, jump25 = q(season, 50) - q(~season, 50), q(season, 25) - q(~season, 25)
    heavy = jump50 > 0.3 and jump50 - jump25 > 0.5
    pool = have & ~season if heavy else have
    base = np.zeros(len(lx))
    for w in range(7):
        base[wd == w] = q(pool & (wd == w), 25)
    clean = pool.copy()
    z = np.zeros(len(lx))
    for _ in range(4):
        r = lx - base
        for w in range(7):
            z[wd == w] = r[wd == w] / _scale(r, clean & (wd == w))
        clean = pool & (np.nan_to_num(z) < Z_EVENT)
        for w in range(7):
            pick = clean & (wd == w)
            base[wd == w] = np.median(lx[pick if pick.sum() >= 5 else (wd == w) & have])
        if not heavy:
            r = lx - base
            for m in range(1, 13):
                pick = clean & (mo == m)
                if pick.sum() >= 8:
                    base[mo == m] += np.median(r[pick])
    r = lx - base
    for w in range(7):
        z[wd == w] = r[wd == w] / _scale(r, clean & (wd == w))
    return np.nan_to_num(z) >= Z_EVENT, np.expm1(base), heavy


def auc(y, p) -> float | None:
    y, p = np.asarray(y, bool), np.asarray(p, float)
    pos, neg = p[y], p[~y]
    if not len(pos) or not len(neg):
        return None
    ranks = np.argsort(np.argsort(np.concatenate([pos, neg]), kind="mergesort"), kind="mergesort") + 1.0
    # 동점 평균 순위
    allv = np.concatenate([pos, neg])
    for v in np.unique(allv):
        m = allv == v
        ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def brier(y, p) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def holdout(flags: dict[str, np.ndarray], days: list | None = None, cov: dict | None = None) -> dict:
    """짝수 주 판정으로 만든 표 → 홀수 주 예측(같은 해 안에서 요일×월 표가 맞는지). 행사 밤이 10번 이상인 역.
    cov[역] = 그 날 판정이 있는지(호선 자료 기간이 달라 빈 날이 있을 때). 빈 날은 학습·시험 모두에서 뺀다."""
    days = days or DAYS
    train = np.array([d.isocalendar()[1] % 2 == 0 for d in days])
    wd = np.array([d.weekday() for d in days])
    names = [n for n, f in flags.items() if f.sum() >= 10]
    cv = {n: (cov or {}).get(n, np.ones(len(days), bool)) for n in names}
    rows = [(n, d, int(flags[n][i])) for n in names for i, d in enumerate(days) if train[i] and cv[n][i]]
    tab = hier_table(rows, A1, A2)
    y, p_h, p_w, per = [], [], [], {}
    for n in names:
        f = flags[n]
        c = cv[n]
        wrate = [(f[train & c & (wd == w)].sum() + 1) / ((train & c & (wd == w)).sum() + 2) for w in range(7)]
        ys, ph = [], []
        for i, d in enumerate(days):
            if not train[i] and c[i]:
                ys.append(int(f[i]))
                ph.append(tab[n][d.weekday()][d.month - 1])
                p_w.append(wrate[d.weekday()])
        y += ys
        p_h += ph
        per[n] = {"events": int(f.sum()), "auc": None if auc(ys, ph) is None else round(auc(ys, ph), 3)}
    return {"split": "ISO 짝수 주 학습 → 홀수 주 시험", "stations": len(names), "nights": len(y), "events": int(sum(y)),
            "hier": {"auc": auc(y, p_h), "brier": brier(y, p_h)},
            "weekday_only": {"auc": auc(y, p_w), "brier": brier(y, p_w)}, "per_station": per}


def agreement(flags: dict[str, np.ndarray], days: list | None = None) -> dict:
    """기존 4곳: linger 2025 판정(p ≥ 0.5)과 이 표의 판정 비교(기간이 2025 와 겹치는 날만)."""
    days = days or DAYS
    idx = [(i, (d - date(2025, 1, 1)).days) for i, d in enumerate(days) if d.year == 2025]
    if not idx:
        return {"note": "2025 와 겹치는 날 없음"}
    ours_i, ref_i = [i for i, _ in idx], [j for _, j in idx]
    lg = json.loads((ROOT / "data" / "linger.json").read_text(encoding="utf-8"))["venues"]
    out = {}
    for code, st in KNOWN.items():
        if st not in flags:
            out[code] = {"station": st, "missing": True}
            continue
        ref = np.array([(p or 0) >= 0.5 for p in lg[code]["daily"]["2025"]["p"][:365]])[ref_i]
        ours = flags[st][ours_i]
        both = int((ref & ours).sum())
        union = int((ref | ours).sum())
        out[code] = {"station": st, "days": len(ref_i), "linger": int(ref.sum()), "ours": int(ours.sum()), "both": both,
                     "jaccard": round(both / union, 3) if union else None}
    return out


def collect(files: list[bytes]) -> dict[tuple[str, str], dict[str, float]]:
    """(역, 호선) → {날짜: 21~23시 승차}. 세 형식을 머리글로 알아본다.
    OA-12921(1~8호선): 승하차구분 '승차', 열 22·23. data.go.kr 15099330(1~8호선, 승객유형별): '승차' 행을 유형 합, 열 23·24.
    OA-22441(9호선 2·3단계): 구분 '순승차', 열 27·28."""
    acc: dict = defaultdict(lambda: defaultdict(float))
    for content in files:
        rd = csv.reader(io.StringIO(content.decode("cp949"), newline=""))
        head = next(rd)
        if "승객유형" in head:
            cols, kind, line9 = (23, 24), "승차", False
        elif head[5] == "구분":
            cols, kind, line9 = (27, 28), "순승차", True
        else:
            cols, kind, line9 = (22, 23), "승차", False
        for r in rd:
            if len(r) > max(cols) and r[5] == kind:
                try:
                    acc[(norm(r[4]), "9호선" if line9 else r[2])][r[1]] += float(r[cols[0]] or 0) + float(r[cols[1]] or 0)
                except ValueError:
                    continue
    return acc


def latest_series(acc: dict, end: date, n_days: int = 365) -> tuple[list, dict]:
    """기간 = end 까지 365일. 호선마다 자기 자료의 마지막 날(≤ end)까지 365일로 판정하고 기간에 맞춰 놓는다.
    → (기간 날짜들, {(역,호선): (x, flags, base, heavy, covered)}). 자기 365일 중 360일 미만이면 뺀다."""
    days = [end - timedelta(days=n_days - 1 - i) for i in range(n_days)]
    pos = {d.isoformat(): i for i, d in enumerate(days)}
    out = {}
    for key, by_day in acc.items():
        last = min(end, max(date.fromisoformat(d) for d in by_day))
        first = max(days[0], min(date.fromisoformat(d) for d in by_day))
        own = [first + timedelta(days=i) for i in range((last - first).days + 1)]   # 기간 안에서 그 호선 자료가 있는 날 전부
        x_own = np.array([by_day.get(d.isoformat(), np.nan) for d in own], dtype=float)
        if np.isfinite(x_own).sum() < 360:
            continue
        f_own, b_own, heavy = detect(x_own, own)
        x, f, b, cov = np.full(n_days, np.nan), np.zeros(n_days, bool), np.full(n_days, np.nan), np.zeros(n_days, bool)
        for i, d in enumerate(own):
            j = pos.get(d.isoformat())
            if j is not None:
                x[j], f[j], b[j], cov[j] = x_own[i], f_own[i], b_own[i], True
        out[key] = (x, f, b, heavy, cov)
    return days, out


def build_latest(files: list[bytes], end: date) -> tuple[dict, dict]:
    """최신 12개월 표(#370). 날짜마다 자료가 있는 호선 중 하나라도 튀면 행사 밤(자료 없는 호선은 그날 판정에서 빠진다)."""
    days, series = latest_series(collect(files), end)
    coords = {s["name"]: s for s in json.loads((ROOT / "data" / "stations_seoul.json").read_text(encoding="utf-8"))["subway"]}
    by_name: dict[str, list] = defaultdict(list)
    for (name, line), v in sorted(series.items()):
        by_name[name].append((line, *v))
    flags, covs, stations, unmatched, lines_end = {}, {}, {}, [], {}
    for name, rows in sorted(by_name.items()):
        cov = np.logical_or.reduce([r[5] for r in rows])
        ev = np.logical_or.reduce([r[2] & r[5] for r in rows])
        full = np.logical_and.reduce([r[5] for r in rows])
        flags[name], covs[name] = ev, cov
        s = coords.get(name) or coords.get(name.removesuffix("역"))
        if not s:
            unmatched.append(name)
            continue
        excess = np.nansum([np.where(r[5], np.clip(r[1] - r[3], 0, None), 0.0) for r in rows], axis=0)[ev]
        x_full = np.sum([r[1] for r in rows], axis=0)[full] if full.any() else np.array([np.nan])
        q = [int(round(v)) for v in np.percentile(excess, [50, 80, 90])] if len(excess) >= 3 else None
        stations[name] = {"lat": s["lat"], "lng": s["lng"], "lines": s.get("lines"), "events": int(ev.sum()),
                          "season_heavy": any(r[4] for r in rows), "base_median": int(round(float(np.nanmedian(x_full)))),
                          "excess_q": q, "days_covered": int(cov.sum())}
        for r in rows:
            last = max(i for i in range(365) if r[5][i])
            lines_end[r[0]] = max(lines_end.get(r[0], ""), days[last].isoformat())
    rows_h = [(n, d, int(flags[n][i])) for n in stations for i, d in enumerate(days) if covs[n][i]]
    tab = hier_table(rows_h, A1, A2)
    for n in stations:
        stations[n]["p"] = [[round(v, 3) for v in row] for row in tab[n]]
    model = {"model_id": "venue-any-0.2", "built_from": "OA-12921 2025 + data.go.kr 15099330 2026-01~06 (1~8호선), "
             "OA-22441 2025~2026-01 (9호선 2·3단계)", "period": [days[0].isoformat(), days[-1].isoformat()],
             "line_data_until": dict(sorted(lines_end.items())),
             "window": "21~23시 승차", "rule": f"강건 z ≥ {Z_EVENT:g}", "a1": A1, "a2": A2, "stations": stations}
    metrics = {"model_id": model["model_id"], "period": model["period"], "line_data_until": model["line_data_until"],
               "station_lines": len(series), "stations_matched": len(stations), "unmatched": unmatched,
               "holdout_alt_weeks": holdout({n: flags[n] for n in stations}, days, {n: covs[n] for n in stations}),
               "agreement_with_linger_2025": agreement(flags, days)}
    return model, metrics


def build(content: bytes, line9: bytes | None = None) -> tuple[dict, dict]:
    board = boardings(content, line9)
    coords = {s["name"]: s for s in json.loads((ROOT / "data" / "stations_seoul.json").read_text(encoding="utf-8"))["subway"]}
    by_name: dict[str, list] = defaultdict(list)
    for (name, _line), x in sorted(board.items()):
        by_name[name].append((x, *detect(x)))
    flags, stations, unmatched = {}, {}, []
    for name, rows in sorted(by_name.items()):
        # 호선마다 따로 판정하고 어느 한 줄이라도 튀면 그 역의 행사 밤(9호선처럼 큰 줄이 작은 줄 신호를 덮지 않게)
        ev = np.logical_or.reduce([r[1] for r in rows])
        heavy = any(r[3] for r in rows)
        x = np.sum([r[0] for r in rows], axis=0)
        flags[name] = ev
        s = coords.get(name) or coords.get(name.removesuffix("역"))
        if not s:
            unmatched.append(name)
            continue
        excess = np.sum([np.clip(r[0] - r[2], 0, None) for r in rows], axis=0)[ev]
        q = [int(round(v)) for v in np.percentile(excess, [50, 80, 90])] if len(excess) >= 3 else None
        stations[name] = {"lat": s["lat"], "lng": s["lng"], "lines": s.get("lines"), "events": int(ev.sum()), "season_heavy": heavy,
                          "base_median": int(round(float(np.nanmedian(x)))), "excess_q": q}
    rows = [(n, d, int(flags[n][i])) for n in stations for i, d in enumerate(DAYS)]
    tab = hier_table(rows, A1, A2)
    for n in stations:
        stations[n]["p"] = [[round(v, 3) for v in row] for row in tab[n]]
    model = {"model_id": "venue-any-0.1", "built_from": "OA-12921 2025 (서울교통공사 1~8호선)"
             + (" + OA-22441 2025 (9호선 2·3단계)" if line9 else ""),
             "window": "21~23시 승차", "rule": f"강건 z ≥ {Z_EVENT:g}", "a1": A1, "a2": A2, "stations": stations}
    metrics = {"model_id": model["model_id"], "stations_in_csv": len(by_name), "station_lines": len(board), "stations_matched": len(stations),
               "unmatched": unmatched, "holdout_alt_weeks": holdout({n: flags[n] for n in stations}),
               "agreement_with_linger_2025": agreement(flags)}
    return model, metrics


def main(argv: list[str]) -> None:
    if len(argv) > 2 and argv[1] == "--latest":   # python -m ml.train_venue_any --latest YYYY-MM-DD 파일...
        files = [Path(a).read_bytes() for a in argv[3:]]
        model, metrics = build_latest(files, date.fromisoformat(argv[2]))
        metrics["sha256"] = {Path(a).name: hashlib.sha256(b).hexdigest() for a, b in zip(argv[3:], files)}
        OUT.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        OUT_METRICS.write_text(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(json.dumps({k: v for k, v in metrics.items() if k != "holdout_alt_weeks"}, ensure_ascii=False, indent=1)[:2500])
        h = metrics["holdout_alt_weeks"]
        print("holdout", {k: h[k] for k in ("stations", "nights", "events", "hier", "weekday_only")})
        return
    content, sha = load(argv[1] if len(argv) > 1 else None)
    line9 = Path(argv[2]).read_bytes() if len(argv) > 2 else None
    model, metrics = build(content, line9)
    metrics["sha256"] = sha
    if line9:
        metrics["sha256_oa22441"] = hashlib.sha256(line9).hexdigest()
    model["sha256"] = sha
    OUT.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    OUT_METRICS.write_text(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=1)[:3000])


if __name__ == "__main__":
    main(sys.argv)
