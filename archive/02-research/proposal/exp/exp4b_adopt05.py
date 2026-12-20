"""exp4 B 블록(그룹 우선 끄기)을 이용률 5%로 다시 돌린다. 기획안의 대표 이용률(5%)과 맞추기 위해서다.

같은 절차: exp4_ablation.run_B(전원 준수, 좌석 정원 없음, 같은 시드 1~30). 출력: out/exp4b_adopt05.json
"""
import json
import pathlib
import statistics as st
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import exp4_ablation as X  # noqa: E402

X.ADOPT = 0.05
t0 = time.perf_counter()
rows = []
for s in X.SEEDS:
    rows.append(X.run_B(s))
    print(f"seed {s} {time.perf_counter() - t0:.0f}s gfbr {rows[-1]['gfbr']['match_among_buyers']:.1f} "
          f"post {rows[-1]['independent_posthoc']['match_among_buyers']:.1f} rt {rows[-1]['realtime_pooling']['match_among_buyers']:.1f}", flush=True)


def ci(v):
    m = st.mean(v)
    h = 2.045 * st.stdev(v) / len(v) ** 0.5
    return {"mean": round(m, 2), "lo": round(m - h, 2), "hi": round(m + h, 2)}


summary = {k: {m: ci([r[k][m] for r in rows]) for m in ("match_among_buyers", "avg_saving_won", "station_peak_pct")}
           for k in ("gfbr", "independent_posthoc", "realtime_pooling")}
out = {"experiment": "exp4 B @ adoption 5%", "params": {"area": X.AREA, "event": X.EVENT, "n_users": X.N_USERS, "adoption": 0.05,
       "compliance": 1.0, "seeds": list(X.SEEDS)}, "summary": summary, "per_seed": rows,
       "runtime_sec": round(time.perf_counter() - t0, 1)}
(HERE / "out" / "exp4b_adopt05.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))
