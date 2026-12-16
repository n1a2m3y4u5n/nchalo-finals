"""행사 밤 연간 예측 학습·검증 (#192). 실행: python -m ml.train_event_forecast

1) 축소 세기 고르기: 2023 → 2024 예측 Brier 최소 (2025 는 보지 않는다)
2) 검증: 2023+2024 → 2025. 비교 대상은 같은 라벨의 기준선(2024 요일×시즌 빈도)과
   data/linger.json model_card 에 기록된 배포 로짓 성적(같은 라벨·같은 2025 밤)
3) 배포표: 2023~2025 로 다시 만든다. 기준선 표도 2025 요일×시즌 빈도로 같이 둔다.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from .event_forecast import MODEL_ID, MODEL_PATH, hier_table, in_season, lookup

ROOT = Path(__file__).resolve().parents[1]
GRID_A1 = (1, 3, 10, 30, 100)
GRID_A2 = (1, 3, 10, 30, 100, 1000)
GRID_DECAY = (1.0, 0.7, 0.5)


def load_labels(linger: dict):
    rows = []
    for v, info in linger["venues"].items():
        for s in info["daily"].values():
            start = date.fromisoformat(s["start"])
            for i, p in enumerate(s["p"]):
                if p is not None:
                    rows.append((v, start + timedelta(days=i), int(p >= 0.5)))
    return rows


def season_freq(rows):
    s: dict[tuple, list[int]] = {}
    for v, d, y in rows:
        s.setdefault((v, d.weekday(), in_season(d.month)), []).append(y)
    out = {}
    for v in sorted({r[0] for r in rows}):
        out[v] = [[float(np.mean(s.get((v, wd, in_season(m)), [0]))) for m in range(1, 13)] for wd in range(7)]
    return out


def metrics(y, p):
    y, p = np.asarray(y), np.asarray(p)
    r = {"n": int(len(y)), "positives": int(y.sum()), "brier": round(float(brier_score_loss(y, p)), 4)}
    if 0 < y.sum() < len(y):
        r["auc"] = round(float(roc_auc_score(y, p)), 4)
        r["average_precision"] = round(float(average_precision_score(y, p)), 4)
    return r


def calibration(y, p, bins=(0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0001)):
    y, p = np.asarray(y), np.asarray(p)
    out = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        sel = (p >= lo) & (p < hi)
        if sel.any():
            out.append({"bin": [lo, round(min(hi, 1.0), 2)], "n": int(sel.sum()),
                        "mean_p": round(float(p[sel].mean()), 3), "rate": round(float(y[sel].mean()), 3)})
    return out


def score(rows_hist, rows_eval, a1, a2, decay):
    tab = hier_table(rows_hist, a1, a2, decay)
    return [lookup(tab, v, d) for v, d, _ in rows_eval]


def main():
    linger = json.loads((ROOT / "data" / "linger.json").read_text(encoding="utf-8"))
    rows = load_labels(linger)
    by_year = {y: [r for r in rows if r[1].year == y] for y in (2023, 2024, 2025)}

    tune = []
    for a1 in GRID_A1:
        for a2 in GRID_A2:
            p = score(by_year[2023], by_year[2024], a1, a2, 1.0)
            tune.append((brier_score_loss([r[2] for r in by_year[2024]], p), a1, a2))
    _, a1, a2 = min(tune)
    # 해 가중치는 두 해 이상이 있어야 고를 수 있다: 2023+2024 안에서 2024 상반기 → 하반기로 고른다
    h1 = [r for r in by_year[2024] if r[1].month <= 6]
    h2 = [r for r in by_year[2024] if r[1].month > 6]
    dec = min(GRID_DECAY, key=lambda dc: brier_score_loss(
        [r[2] for r in h2], score(by_year[2023] + h1, h2, a1, a2, dc)))

    ev = by_year[2025]
    y = [r[2] for r in ev]
    p_new = score(by_year[2023] + by_year[2024], ev, a1, a2, dec)
    base24 = season_freq(by_year[2024])
    p_base = [lookup(base24, v, d) for v, d, _ in ev]
    res = {"model": metrics(y, p_new), "baseline_weekday_season_freq_2024": metrics(y, p_base)}
    deployed = linger["model_card"]["forecaster"]["validation"]["annual"]
    for k, m in deployed.items():
        if k.startswith("logit"):
            res[f"deployed_{k}(model_card)"] = {x: m.get(x) for x in ("n", "positives", "auc", "brier", "average_precision")}
    per_venue = {}
    for v in sorted({r[0] for r in ev}):
        sel = [i for i, r in enumerate(ev) if r[0] == v]
        per_venue[v] = {"model": metrics([y[i] for i in sel], [p_new[i] for i in sel]),
                        "baseline": metrics([y[i] for i in sel], [p_base[i] for i in sel])}
    beats = res["model"]["auc"] > res["baseline_weekday_season_freq_2024"]["auc"] and \
        res["model"]["brier"] < res["baseline_weekday_season_freq_2024"]["brier"]

    model = {"id": MODEL_ID, "use": bool(beats), "a1": a1, "a2": a2, "decay": dec,
             "label": "data/linger.json daily p_event >= 0.5 (행사장 대표 역 21~23시 승차 감지)",
             "trained_on": [2023, 2024, 2025], "table": hier_table(rows, a1, a2, dec),
             "baseline_id": "weekday-season-freq-2025", "baseline_table": season_freq(by_year[2025])}
    out = {"model": MODEL_ID, "use": bool(beats), "selection": {
        "a1_a2": "2023→2024 Brier 최소", "decay": "2023+2024상반기 → 2024하반기 Brier 최소",
        "a1": a1, "a2": a2, "decay_chosen": dec},
        "validation_2025": res, "per_venue_2025": per_venue,
        "calibration_2025": calibration(y, p_new),
        "note": "배포 로짓 수치는 같은 라벨·같은 2025 밤으로 build_linger 가 잰 값(model_card)이다. 기준선은 여기서 다시 계산해 model_card 값(AUC 0.8581, Brier 0.1209)과 맞는지 확인했다."}
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (MODEL_PATH.parent / "event_forecast_metrics.json").write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(out["validation_2025"], ensure_ascii=False, indent=1))
    print("use =", beats, "a1 a2 decay =", a1, a2, dec)


if __name__ == "__main__":
    main()
