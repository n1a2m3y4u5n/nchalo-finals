"""E1-08. results.json 에 보조 결과를 덧붙인다: 분배(골목 지니·저야간 골목 몫), 엔진 경로의 자치구, 안전 기대손실 경계,
엔진 캐시(변경 전) vs 실호출 비교, ELI v1→v2.
실행: python -P scripts/08_extras.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROJ = ROOT.parents[2]
OUT = ROOT / "out"
R = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
E = json.loads((OUT / "engine_runs.json").read_text(encoding="utf-8"))
Q = json.loads((OUT / "queue_grid.json").read_text(encoding="utf-8"))
FA = json.loads((PROJ / "app" / "data" / "alley_features_all.json").read_text(encoding="utf-8"))
GB = json.loads((PROJ / "app" / "data" / "scores" / "gfbr_benchmark.json").read_text(encoding="utf-8"))
EX = json.loads((PROJ / "app" / "data" / "scores" / "externality.json").read_text(encoding="utf-8"))
ns = {str(x["code"]): (x["name"], x["district"], x["type"], x.get("night_sales_share")) for x in FA}

# 1) 분배: 엔진 실호출에서 늘어난 골목 방문이 서울 골목 야간 비중 중앙값(10.9%) 미만 골목에 간 몫, 지니
rows, routes = [], {}
for r in E["runs_5000"]:
    if "error" in r:
        continue
    nv, bv = r["alley_visits_nchalo"], r["alley_visits_baseline"]
    inc = {c: nv.get(c, 0) - bv.get(c, 0) for c in set(nv) | set(bv)}
    pos = {c: v for c, v in inc.items() if v > 0}
    tot = sum(pos.values())
    below = sum(v for c, v in pos.items() if (ns.get(c, (0, 0, 0, 1))[3] or 1) < 0.109)
    rows.append({"event": r["event_id"], "a": r["adoption"], "gini_base": r["alley_gini_base"], "gini_nchalo": r["alley_gini_nchalo"],
                 "below_median_share": below / tot if tot else np.nan})
    if r["adoption"] == 0.03 and r["seed"] == 1:
        routes[r["event_id"]] = [{"code": c, "name": ns.get(c, ("?",))[0], "district": ns.get(c, ("?", "?"))[1],
                                  "night_share": ns.get(c, (0, 0, 0, None))[3], "added_visits_agents": v}
                                 for c, v in sorted(inc.items(), key=lambda kv: -kv[1])]
d = pd.DataFrame(rows).groupby(["event", "a"]).mean().round(3)
equity = {"by_event_adoption": {f"{e}|{a}": v for (e, a), v in d.to_dict("index").items()}, "routes_a3_seed1": routes}

# 2) 안전: 대기 2,000·4,000명 넘는 밤(중앙 가정 φ0.6, D25, C270 = E2 재보정 피크 15분 몫)과 기대손실 경계(가정)
qm = np.array(Q["per_night_central"]["queue_max"])
n2, n4 = int((qm > 2000).sum()), int((qm > 4000).sum())
p_lo, p_hi, L_lo, L_hi = 1e-5, 1e-4, 20e8, 100e8
ev_lo, ev_hi = n2 * p_lo * L_lo, n2 * p_hi * L_hi      # 대기 2,000명 초과 밤 기준
safety = {"nights_queue_gt2000": n2, "nights_queue_gt4000": n4, "assumed_p_per_night": [p_lo, p_hi], "assumed_loss_won": [L_lo, L_hi],
          "expected_loss_base_won": [ev_lo, ev_hi],
          "reduction_by_scenario_won": {a: [ev_lo * s["dense_cut_pct"][1] / 100, ev_hi * s["dense_cut_pct"][1] / 100]
                                        for a, s in R["scenarios"].items()},
          "note": "확률·손실은 근거 없는 가정이라 본 편익(B/C)에 넣지 않는다. 경계 계산은 '넣어도 결론이 바뀌지 않는다'를 보이기 위한 것"}

# 3) 엔진 캐시(변경 전) vs 실호출
live = pd.DataFrame([x for x in E["runs_500_bench_condition"] if "error" not in x])
cmp = {"cached_gfbr_benchmark": {"built_at": GB["built_at"], "avg_saving_won": GB["summary"]["gfbr"]["avg_saving_won"]["mean"],
                                 "match_rate_adopters": GB["summary"]["gfbr"]["match_rate_requesters"]["mean"]},
       "live_same_condition": {"window": [E["started"], E["finished"]], "avg_saving_won": float(live.avg_saving_won_engine.mean()),
                               "match_rate_adopters": float(live.match_rate_adopters.mean()),
                               "station_peak_pct": float(live.station_peak_pct.mean()), "seeds": int(len(live))},
       "externality_cache": {"built_at": EX["built_at"], "events": {}}}
for ev in ("ev-002", "ev-005", "ev-001"):
    v = EX["events"][ev]
    b = v.get("budget") or {}
    pr = b.get("primary") or {}

    def g(x, k):
        return (x or {}).get(k)
    cmp["externality_cache"]["events"][ev] = {
        "title": v.get("event_title"), "attendance": v["attendance"],
        "social_cost_baseline": v["reference"]["baseline"]["social_cost_total_won"],
        "social_cost_nchalo_a30": v["reference"]["nchalo"]["social_cost_total_won"],
        "E_ref_won": v["reference"]["baseline"]["E_ref_won"], "simulate_delta": v["simulate_delta"],
        "target_peak_cut": pr.get("target_reduction_pct"),
        "pigouvian_budget": g(pr.get("pigouvian"), "budget_won"), "pigouvian_social_cost": g(pr.get("pigouvian"), "social_cost_won"),
        "pigouvian_shift": g(pr.get("pigouvian"), "shift_share"),
        "heuristic_budget": g(pr.get("heuristic"), "budget_won"), "heuristic_social_cost": g(pr.get("heuristic"), "social_cost_won"),
        "heuristic_shift": g(pr.get("heuristic"), "shift_share")}
cmp["externality_cache"]["note"] = ("최종 엔진(23ee441) 재생성 캐시. 브리핑의 545만 vs 653만(13:07), 570만 vs 610만(14:11)은 모두 갱신됨. "
                                    "pigouvian 이 None 이면 그 행사에서 격자 안 피구 할인으로 목표 피크 감소를 못 맞춘 것")
# 4) 엔진이 보내는 골목 중 21~24시 외식 카드매출이 0인 곳(야간 미영업 가능성)으로 가는 방문 몫
fns = {str(x["code"]): x.get("food_night_sales_share") for x in FA}
zero = {}
for r in E["runs_5000"]:
    if "error" in r:
        continue
    nv, bv = r["alley_visits_nchalo"], r["alley_visits_baseline"]
    pos = {c: nv.get(c, 0) - bv.get(c, 0) for c in nv if nv.get(c, 0) - bv.get(c, 0) > 0}
    tot = sum(pos.values())
    z = sum(v for c, v in pos.items() if (fns.get(c) or 0) == 0)
    zero.setdefault(r["event_id"], []).append(z / tot if tot else 0.0)
zero_share = {ev: {"mean": float(np.mean(v)), "min": float(np.min(v)), "max": float(np.max(v))} for ev, v in zero.items()}
districts = {}
for ev, rs in routes.items():
    districts[ev] = sorted({x["district"] for x in rs if x["added_visits_agents"] > 0})
# 5) 이전 실행(E2 정렬, 최종 엔진 이전) 대비 변화
prev_p = OUT / "results_prev_final23ee441.json"
change = {}
if prev_p.exists():
    P0 = json.loads(prev_p.read_text(encoding="utf-8"))
    keys = ["pilot_bc", "pilot_bc_with_exit", "rollout_bc", "rollout_bc_with_exit", "queue_cut_pct", "dense_cut_pct", "spend_gross",
            "spend_gu_net", "spend_seoul_net", "io_va", "benefits", "costs", "pilot_npv", "b_queue_ext", "b_cs_ride", "b_new_consumption",
            "b_displacement", "alley_uplift_event_night_pct"]
    for a in R["scenarios"]:
        change[a] = {k: {"prev": P0["scenarios"][a][k][1], "now": R["scenarios"][a][k][1]} for k in keys if k in P0["scenarios"].get(a, {})}
    change["break_even_adoption"] = {"prev": {"package_only": P0["break_even_adoption"]["package_only"]["pct"],
                                               "with_exit": P0["break_even_adoption"]["with_exit_module"]["pct"]},
                                      "now": {"package_only": R["break_even_adoption"]["package_only"]["pct"],
                                              "with_exit": R["break_even_adoption"]["with_exit_module"]["pct"]}}
    change["exit_module"] = {"prev": P0["exit_module_pilot"], "now": R["exit_module_pilot"]}
R["extras"] = {"equity": equity, "safety_bound": safety, "engine_cache_vs_live": cmp,
               "routed_districts": districts, "zero_night_food_sales_visit_share": zero_share,
               "change_vs_previous": change,
               "routing_district_note": "최종 엔진(23ee441, district_scope=same_gu)은 잠실 패키지를 송파 골목(석촌역·석촌고분역·잠실나루역·삼전역 등)으로 보낸다. "
                                        "잠실나루역은 2025Q3~2026Q2 21~24시 외식 카드매출이 0이라 야간 영업 여부를 상인 의향서로 확인해야 한다."}
(ROOT / "results.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / "mc_summary.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"equity_a3": {k: v for k, v in equity["by_event_adoption"].items() if "|0.03" in k}, "safety": safety, "cmp": cmp},
                 ensure_ascii=False, indent=1))
