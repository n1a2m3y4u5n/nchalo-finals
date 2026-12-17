"""행사 귀가 총량 학습·검증 (#193). 실행: python -m ml.train_exit_total

- 축소 세기 k, 기울기 릿지 λ: 2023 → 2024 MAE(명) 최소. 2025 는 보지 않는다.
- 점 예측 검증: 2023+2024 로 적합 → 2025 밤. 기준선은 장소별 중앙값(2023+2024).
- 구간: 2023+2024 상반기로 적합한 모델을 고정하고 2024 하반기 밤으로 q 를 잰 뒤, 같은 모델로 2025 포함률을 잰다.
- 배포: 점 예측은 2023~2025 전부로 다시 적합, q 는 위 보정 밤 값(덜 학습된 모델의 잔차라 보수적)을 쓴다.
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import numpy as np

from .exit_total import MODEL_ID, MODEL_PATH, conformal_q, fit_means, mean_log

ROOT = Path(__file__).resolve().parents[1]
GRID_K = (1, 5, 20, 50, 100)
GRID_LAM = (1, 10, 50, 200, 1e6)
LEVELS = {"80": 0.2, "90": 0.1}


def load(linger: dict):
    rows = []
    for v, info in linger["venues"].items():
        for n in info["nights"]:
            ex, am = n.get("venue_excess"), n.get("arrival_mult_17_20")
            if ex and ex > 0 and am and am > 0:
                rows.append({"v": v, "d": date.fromisoformat(n["date"]), "h": bool(n["holiday"]),
                             "y": math.log(ex), "x": math.log(am)})
    return rows


def fit(rows, k, lam=None):
    m = fit_means([(r["v"], r["d"], r["h"], r["y"]) for r in rows], k)
    if lam is None:
        return {"means": m}
    X = np.array([r["x"] for r in rows])
    Y = np.array([r["y"] - mean_log(m, r["v"], r["d"], r["h"]) for r in rows])
    A = np.column_stack([np.ones_like(X), X])
    g = np.linalg.lstsq(A, Y, rcond=None)[0]
    slopes = {}
    for v in sorted({r["v"] for r in rows}):
        s = np.array([r["v"] == v for r in rows])
        As, rs = A[s], Y[s] - A[s] @ g
        slopes[v] = (g + np.linalg.solve(As.T @ As + lam * np.eye(2), As.T @ rs)).tolist()
    return {"means": m, "slopes": slopes}


def pred(model, r):
    if "median" in model:
        return model["median"][r["v"]]
    mu = mean_log(model["means"], r["v"], r["d"], r["h"])
    if "slopes" in model:
        a, b = model["slopes"][r["v"]]
        mu += a + b * r["x"]
    return mu


def mae(model, rows):
    return float(np.mean([abs(math.exp(r["y"]) - math.exp(pred(model, r))) for r in rows]))


def summary(model, rows):
    e = np.array([math.exp(pred(model, r)) for r in rows])
    t = np.array([math.exp(r["y"]) for r in rows])
    return {"n": len(rows), "mae": round(float(np.mean(np.abs(e - t)))),
            "median_ape": round(float(np.median(np.abs(e - t) / t)), 3)}


def main():
    linger = json.loads((ROOT / "data" / "linger.json").read_text(encoding="utf-8"))
    rows = load(linger)
    yr = lambda *ys: [r for r in rows if r["d"].year in ys]  # noqa: E731
    t23, t24, t25 = yr(2023), yr(2024), yr(2025)
    h1 = [r for r in t24 if r["d"].month <= 6]
    h2 = [r for r in t24 if r["d"].month > 6]

    k_db = min(GRID_K, key=lambda k: mae(fit(t23, k), t24))
    k_sd, lam = min(((k, la) for k in GRID_K for la in GRID_LAM), key=lambda p: mae(fit(t23, *p), t24))
    params = {"day_before": (k_db, None), "same_day": (k_sd, lam)}

    med = {v: float(np.median([r["y"] for r in t23 + t24 if r["v"] == v])) for v in {r["v"] for r in rows}}
    base = {"median": med}
    val = {"baseline_venue_median": summary(base, t25)}
    per_venue = {}
    stages = {}
    for st, (k, la) in params.items():
        m_pt = fit(t23 + t24, k, la)
        val[st] = summary(m_pt, t25)
        for v in sorted(med):
            sel = [r for r in t25 if r["v"] == v]
            if sel:
                per_venue.setdefault(v, {"baseline": summary(base, sel)})[st] = summary(m_pt, sel)
        m_cal = fit(t23 + h1, k, la)
        sc = [abs(r["y"] - pred(m_cal, r)) for r in h2]
        q = {lvl: conformal_q(sc, a) for lvl, a in LEVELS.items()}
        cover = {}
        for lvl, qq in q.items():
            if qq is not None:
                cover[lvl] = round(float(np.mean([abs(r["y"] - pred(m_cal, r)) <= qq for r in t25])), 3)
                cover[lvl + "_by_venue"] = {v: round(float(np.mean([abs(r["y"] - pred(m_cal, r)) <= qq
                                                                     for r in t25 if r["v"] == v])), 3)
                                            for v in sorted(med) if any(r["v"] == v for r in t25)}
        val[st]["interval"] = {"calibration_nights": len(sc), "q_log": {a: round(b, 4) for a, b in q.items()},
                               "ratio_hi_lo": {a: round(math.exp(2 * b), 2) for a, b in q.items()},
                               "coverage_2025": cover}
        m_all = fit(rows, k, la)
        stages[st] = {"k": k, "lam": la, "means": m_all["means"], "slopes": m_all.get("slopes"),
                      "q": {a: round(b, 4) for a, b in q.items()}}
    model = {"id": MODEL_ID, "venues": sorted(med), "trained_on": [2023, 2024, 2025], "stages": stages,
             "target": "행사장 역 21~23시 초과 승차(명), data/linger.json nights.venue_excess"}
    out = {"model": MODEL_ID, "selection": {"rule": "2023→2024 MAE 최소", "day_before_k": k_db,
                                            "same_day_k": k_sd, "same_day_lam": lam},
           "validation_2025": val, "per_venue_2025": per_venue,
           "note": "행사 밤은 감지된 밤만이다(감지 놓친 밤은 없음). 종료 직후 단계(실제 종료시각)는 자료가 없어 만들지 않았다."}
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (MODEL_PATH.parent / "exit_total_metrics.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
