"""실험 4-보강: 분산 효과의 강건성 — 행사(샘플 3개) × 순응률(0.43 고베 / 0.75 주 가정 / 1.0) 에서 이용률 10% 효과.

engine.simulate 기본 경로(좌석 정원 켬), n_users 5,000, 시드 1..20. 평균 ± t 95% CI(시드 간).
사용: python -P research/proposal/exp/exp4b_robustness.py
"""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path

EXP = Path(__file__).resolve().parent
sys.path.insert(0, str(EXP.parents[2] / "app"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from engine import data, simulate  # noqa: E402

sys.path.insert(0, str(EXP))
from exp4_ablation import alley_sales, ci  # noqa: E402

EVENTS = ["ev-002", "ev-001", "ev-005"]
COMPS = [0.43, 0.75, 1.0]
SEEDS = list(range(1, 21))
ADOPT = 0.10


def main():
    t0 = time.perf_counter()
    cells = {}
    for ev in EVENTS:
        e = data.event(ev)
        for c in COMPS:
            rows = []
            for s in SEEDS:
                r = simulate.simulate("jamsil", ev, n_users=5000, seed=s, adoption=ADOPT, compliance=c)
                n, d = r["nchalo"], r["delta"]
                fol = n.get("n_adopters") or 0
                _, won = alley_sales(r["baseline"], n, r["params"]["scale_people_per_agent"])
                rows.append({"peak": 100 * d["station_peak_15min_pct"],
                             "match": 100 * n["ride_match_rate"] * 5000 / fol if fol else None,
                             "sales_manwon": won / 1e4, "turned": 100 * n.get("turned_away_share", 0),
                             "late": 100 * n.get("after_last_train_share", 0)})
            key = f"{ev}|{c}"
            cells[key] = {"event": ev, "title": e.get("title"), "attendance": e.get("expected_attendance"),
                          "calibration": r["params"]["calibration"], "compliance": c,
                          **{k: ci([x[k] for x in rows]) for k in rows[0]}}
            v = cells[key]
            print(f"{key} {v['attendance']} peak {v['peak']['mean']:.2f} [{v['peak']['lo']:.2f},{v['peak']['hi']:.2f}] "
                  f"match {v['match']['mean']:.1f} sales {v['sales_manwon']['mean']:.0f} turned {v['turned']['mean']:.2f} "
                  f"late {v['late']['mean']:.2f}  {time.perf_counter() - t0:.0f}s", flush=True)
    (EXP / "out" / "exp4b_robustness.json").write_text(json.dumps({"adoption": ADOPT, "seeds": SEEDS, "cells": cells,
                                                                   "elapsed_s": round(time.perf_counter() - t0, 1)},
                                                                  ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
