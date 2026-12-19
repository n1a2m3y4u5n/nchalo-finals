"""본선 재실행(2026-12-18): GFBR 벤치(engine.bench), 퇴장 파동(engine.exitwave), 역혼잡통행료 대 현행 할인(engine.externality)을
nchalo-finals origin/main(2bb7728) 엔진으로 다시 계산한다. 엔진 무수정. 환경변수 NCHALO_MAIN = 작업 사본 경로.
퇴장 파동 1회 순편익(엔진 직접 계산판) = 대기 시간가치 절감(엔진 queue_cost_won: 기존 − 파동 기대) − 수용 비용 WTA(엔진 수용률 곡선,
θ 1.0배) − 운영비 가정 없음. 예선 E1의 MC(처리용량 247~320명/분, θ 1.0~1.8배)와 같은 계산이 아니다.
사용: python -P rerun_modules_main.py [bench_seeds=20]
"""
import json, math, os, sys, time
from pathlib import Path
APP = Path(os.environ["NCHALO_MAIN"]); sys.path.insert(0, str(APP)); os.chdir(APP)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from engine import bench, exitwave, externality  # noqa
OUT = Path(__file__).resolve().parent / "out"; OUT.mkdir(exist_ok=True)
NS = int(sys.argv[1]) if len(sys.argv) > 1 else 20
doc = {"engine": "nchalo-finals origin/main 2bb7728"}
t = time.time()
b = bench.run_benchmark(seeds=list(range(1, NS + 1)), use_cache=False, save=False) if "use_cache" in bench.run_benchmark.__code__.co_varnames else bench.run_benchmark(seeds=list(range(1, NS + 1)))
doc["bench"] = {"summary": b.get("summary"), "paired": b.get("paired"), "params": b.get("params"), "elapsed_s": round(time.time() - t, 1)}
print("bench", round(time.time() - t), json.dumps(b.get("summary"), ensure_ascii=False)[:1500], flush=True)
th = exitwave.THETA_WON
rows = []
for att in (9000, 11000, 13000, 15000, 18000):
    r = exitwave.plan_exit_waves("POI109", attendance=att)
    secs = r.get("sections") or []
    cv = lambda s: float((s.get("coupon") or {}).get("value_won") or 0)
    wta = sum(s["size"] * 0.96 * (th - (th + cv(s)) * math.exp(-cv(s) / th)) for s in secs if cv(s) > 0)
    qc = r["queue_cost_won"]
    rows.append({"attendance": att, "queue_cost_all": qc["all_at_once"], "queue_cost_waves_expected": qc["waves_expected"],
                 "queue_saving_won": qc["all_at_once"] - qc["waves_expected"], "coupon_budget_won": r["coupon_budget_expected_won"],
                 "wta_won": round(wta), "net_won": round(qc["all_at_once"] - qc["waves_expected"] - wta),
                 "queue_person_min_all": r["all_at_once"]["queue_person_min"], "queue_person_min_expected": r["waves_expected_compliance"]["queue_person_min"],
                 "queue_max_all": r["all_at_once"]["queue_max"], "queue_max_expected": r["waves_expected_compliance"]["queue_max"], "queue_max_full": r["waves"]["queue_max"],
                 "reduction": r["reduction"]})
    print("exit", rows[-1], flush=True)
doc["exitwave_POI109"] = rows
t = time.time()
bc = externality.budget_comparison()
doc["budget_comparison"] = bc
print("budget", round(time.time() - t), json.dumps({k: v for k, v in bc.items() if k != "curves"}, ensure_ascii=False)[:2500], flush=True)
(OUT / "rerun_modules_main.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
