"""Part 1 재현(가벼운 것): 현재 엔진으로 기존 숫자를 다시 계산해 기록값과 비교한다. 엔진·기존 출력 무수정.

① 엔진 그대로(engine_as_is): simulate(잠실 ev-002, n_users 5,000, 순응 0.75) 이용률 3·10·30% × 시드 1..10
   → 역 15분 피크 변화율·따르는 구매자 동승 성사율의 중앙값 [5%, 95%] 를 research/impact/problem/results.json 과 비교
② GFBR 벤치마크: engine.bench.run_benchmark(use_cache=False, save=False) (시드 20개) → data/scores/gfbr_benchmark.json 과 비교
③ 해시: research/impact/problem/results.json 의 engine_state(파일 sha256 앞 12자리)와 현재 파일 비교
④ 기록값 읽기: linger.json(ELI v2, 감지 재현율, 행사 밤 예측 AUC), 모델 지표(alley_model_metrics, frontier_metrics)
사용: python -P research/proposal/exp/exp0_reproduce.py
"""
from __future__ import annotations

import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

EXP = Path(__file__).resolve().parent
PROJ = EXP.parents[2]
APP = PROJ / "app"
sys.path.insert(0, str(APP))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from engine import bench, simulate  # noqa: E402


def q3(v):
    return [float(np.median(v)), float(np.percentile(v, 5)), float(np.percentile(v, 95))]


def main():
    out = {}
    E2 = json.load(open(PROJ / "research/impact/problem/results.json", encoding="utf-8"))
    # ③ 해시
    changed = []
    for k, v in E2["engine_state"].items():
        p = APP / k
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else None
        if h != v["sha256_12"]:
            changed.append(k)
    out["hash_check"] = {"files": len(E2["engine_state"]), "changed": changed}
    print("hash changed:", changed, flush=True)
    # ① engine_as_is
    t0 = time.perf_counter()
    rows = {}
    for a in (0.03, 0.10, 0.30):
        pk, mt = [], []
        for s in range(1, 11):
            r = simulate.simulate("jamsil", "ev-002", n_users=5000, seed=s, adoption=a, compliance=0.75)
            pk.append(-r["delta"]["station_peak_15min_pct"])
            fol = r["nchalo"]["n_adopters"]
            mt.append(r["nchalo"]["ride_match_rate"] * 5000 / fol if fol else float("nan"))
        rec = E2["engine_as_is"]["ev-002"]["by"][f"{a:.3f}|0.75"]
        rows[f"{a:.2f}"] = {"peak15_red_new": q3(pk), "peak15_red_recorded": rec["station_peak_15min_pct"],
                            "match_followers_new": q3(mt), "match_followers_recorded": rec["match_among_followers"]}
        print(a, rows[f"{a:.2f}"], flush=True)
    out["engine_as_is_ev002"] = {"rows": rows, "elapsed_s": round(time.perf_counter() - t0, 1)}
    # ② GFBR 벤치마크
    t0 = time.perf_counter()
    doc = bench.run_benchmark(use_cache=False, save=False)
    rec = json.load(open(APP / "data/scores/gfbr_benchmark.json", encoding="utf-8"))
    cmpb = {}
    for st in ("gfbr", "independent_posthoc", "realtime_pooling", "baseline"):
        for m in ("ride_match_rate", "match_rate_requesters", "station_peak_15min", "anchor_peak", "avg_saving_won"):
            cmpb[f"{st}.{m}"] = {"new": doc["summary"][st][m]["mean"], "recorded": rec["summary"][st][m]["mean"]}
    for st in ("gfbr", "independent_posthoc", "realtime_pooling"):
        cmpb[f"{st}.compute_ms"] = {"new": doc["summary"][st]["compute_ms"]["mean"],
                                    "recorded": rec["summary"][st]["compute_ms"]["mean"]}
    out["gfbr_benchmark"] = {"compare": cmpb, "elapsed_s": round(time.perf_counter() - t0, 1),
                             "realtime_request_match": doc["sanity_check"]["realtime_request_stats"]["request_match_rate"]}
    print(json.dumps(out["gfbr_benchmark"], ensure_ascii=False)[:1500], flush=True)
    # ④ 기록값
    L = json.load(open(APP / "data/linger.json", encoding="utf-8"))
    out["recorded"] = {
        "eli_v2_POI109": L["venues"]["POI109"]["eli"][0],
        "eli_v2_POI127": L["venues"]["POI127"]["eli"][0],
        "eli_dest_POI109": L["venues"]["POI109"]["eli_dest"][0],
        "placebo_POI109": L["venues"]["POI109"]["placebo"],
        "detector_calendar_check": L["model_card"]["detector"]["stadium_calendar_check"]["summary"],
        "event_night_forecast_validation": L["forecast"]["validation_summary"],
        "rr_event_all_primary": L["venues"]["POI109"]["return_boarding"]["strata"]["event_all"]["primary"],
        "alley_model": {k: v for k, v in json.load(open(APP / "data/models/alley_model_metrics.json", encoding="utf-8")).items()
                        if k in ("n_samples", "cv_r2_mean", "cv_r2_std", "cv_mae_mean", "baseline_mae_mean_predictor",
                                 "ridge_cv_r2_mean", "persistence_r2_prev_year_reference")},
        "frontier_model_cv": {k: v for k, v in json.load(open(APP / "data/models/frontier_metrics.json", encoding="utf-8"))["cv"].items()
                              if not isinstance(v, (list, dict)) or k in ("q10", "q50", "q90")},
    }
    for k in ("eli_v2_POI109", "eli_v2_POI127", "eli_dest_POI109"):
        for drop in ("by_station",):
            out["recorded"][k].pop(drop, None)
    (EXP / "out").mkdir(exist_ok=True)
    (EXP / "out" / "exp0_reproduce.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved")


if __name__ == "__main__":
    main()
