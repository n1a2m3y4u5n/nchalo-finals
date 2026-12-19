"""E1-02. 엔진 실호출(읽기 전용)로 이용률별 이용자 단위 값을 뽑는다.

- engine.hooks_h.traced_simulate (simulate 를 그대로 실행하며 내부 에이전트·배정 결과를 함께 받음)
  잠실 ev-002(관객 11,000)·ev-001(KSPO 15,000), n_users=5000, adoption 1~30%, seed 1~8.
  뽑는 값: 역 15분 피크 감소율, 패키지 이용자 수, 동승 성사율(이용자 대비), 가게 할인액, 1인 동승 절감액,
           골목 결제액(패키지가), 동승 차량 주행거리 vs 단독 주행거리(일행 단위), 골목별 방문.
- engine.exitwave.plan_exit_waves: 종합운동장(POI109) 관객 규모별 동시 퇴장·자발형·관리형 대기와 쿠폰.
엔진 상태(파일 수정 시각·해시)와 실행 시각을 결과에 기록한다. app/ 는 수정하지 않는다.
실행: python -P scripts/02_engine_runs.py   (cwd 무관)
출력: out/engine_runs.json
"""
from __future__ import annotations

import hashlib
import json
import statistics as st
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJ = ROOT.parents[2]
APP = PROJ / "app"
sys.path.insert(0, str(APP))

from engine import exitwave, geo, hooks_h  # noqa: E402

OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

ADOPTIONS = [0.01, 0.02, 0.03, 0.05, 0.10, 0.20, 0.30]
SEEDS = list(range(1, 9))
EVENTS = [("jamsil", "ev-002"), ("jamsil", "ev-001")]


def engine_state() -> dict:
    files = {}
    for p in sorted((APP / "engine").glob("*.py")) + [APP / "data" / "events.json"]:
        b = p.read_bytes()
        files[p.relative_to(APP).as_posix()] = {"mtime": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
                                                "md5": hashlib.md5(b).hexdigest()[:10]}
    return files


def one_run(area, ev, n_users, seed, adoption) -> dict:
    t0 = time.perf_counter()
    r = hooks_h.traced_simulate(area, ev, n_users=n_users, seed=seed, adoption=adoption)
    res = r["result"]
    scale = res["params"]["scale_people_per_agent"]
    nch = r["nchalo_agents"]
    adopters = [a for a in nch if a.get("adopter")]
    n_ad = len(adopters)
    # 배정 기록: 구매자 → 패키지, 그룹
    pkg_of, buyer = {}, {}
    groups = []
    for d in r["dispatch"]:
        pkg = d["pkg"]
        items = [(s.get("item") or {}) for s in pkg["stops"] if s.get("item")]
        lst = sum(i.get("list", 0) for i in items)
        pk = sum(i.get("package", 0) for i in items)
        for b in d["buyers"]:
            pkg_of[b["id"]] = {"list": lst, "package": pk}
            buyer[b["id"]] = b
        if d["D"]:
            groups.extend(d["D"]["groups"])
    store_disc, gmv, lst_tot = [], [], []
    for a in adopters:
        p = pkg_of.get(a["id"])
        if p:
            store_disc.append(p["list"] - p["package"])
            gmv.append(p["package"])
            lst_tot.append(p["list"])
    matched_ids = [a["id"] for a in adopters if a.get("matched")]
    compliers = [a for a in adopters if a.get("complied", True)]
    ride_sav = []
    shared_km = solo_km = 0.0
    n_groups = 0
    group_sizes = []
    for g in groups:
        if not g.get("matched"):
            continue
        n_groups += 1
        group_sizes.append(len(g["members"]))
        shared_km += float(g.get("distance_km") or 0.0)
        end = (g["end_lat"], g["end_lng"])
        seen = set()
        for m in g["members"]:
            b = buyer.get(m)
            if b is None:
                continue
            ride_sav.append(max(0, g["fare_solo_each"].get(m, 0) - g["fare_share_each"].get(m, 0)))
            if b["party_id"] in seen:
                continue
            seen.add(b["party_id"])
            h = b.get("home") or {}
            if h.get("lat") is not None:
                solo_km += geo.dist_km(end, (h["lat"], h["lng"])) * geo.ROUTE_FACTOR
    # 골목 방문(에이전트 수)
    visits = res["nchalo"]["alley_visits"]
    base_visits = res["baseline"]["alley_visits"]
    return {
        "area": area, "event_id": ev, "n_users": n_users, "seed": seed, "adoption": adoption, "scale": scale,
        "attendance": round(scale * n_users),
        "station_peak_pct": res["delta"]["station_peak_15min_pct"], "anchor_peak_pct": res["delta"]["anchor_peak_pct"],
        "people_station_peak": res["delta"]["people_station_peak_15min"],
        "n_adopters": n_ad, "match_rate_adopters": (len(matched_ids) / n_ad) if n_ad else 0.0,
        "n_compliers": len(compliers),
        "match_rate_compliers": (sum(1 for a in compliers if a.get("matched")) / len(compliers)) if compliers else 0.0,
        "compliance": res["params"].get("compliance"), "compliance_realized": res["params"].get("compliance_realized"),
        "district_scope": res["params"].get("district_scope"),
        "night_ticket_won": res["nchalo"].get("night_ticket_won"), "night_ticket_coverage": res["nchalo"].get("night_ticket_coverage"),
        "adopter_alley_visits": res["nchalo"].get("adopter_alley_visits"), "turned_away_share": res["nchalo"].get("turned_away_share"),
        "avg_saving_won_engine": res["nchalo"]["avg_saving_won"],
        "store_discount_mean": st.mean(store_disc) if store_disc else 0.0,
        "pkg_gmv_mean": st.mean(gmv) if gmv else 0.0, "pkg_list_mean": st.mean(lst_tot) if lst_tot else 0.0,
        "ride_saving_matched_mean": st.mean(ride_sav) if ride_sav else 0.0,
        "n_matched_groups": n_groups, "group_size_mean": st.mean(group_sizes) if group_sizes else 0.0,
        "shared_km_total": shared_km, "solo_km_total_parties": solo_km,
        "matched_agents": len(matched_ids),
        "alley_visits_nchalo": visits, "alley_visits_baseline": base_visits,
        "alley_gini_base": res["baseline"]["alley_gini"], "alley_gini_nchalo": res["nchalo"]["alley_gini"],
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def exit_runs() -> list[dict]:
    out = []
    for att in (3000, 5000, 7000, 9000, 11000, 13000, 15000, 18000, 22000):
        p = exitwave.plan_exit_waves("POI109", attendance=att, end_time="2026-12-12T21:00:00+09:00")
        secs = [{"size": s["size"], "offset": s["release_offset_min"],
                 "coupon": (s["coupon"] or {}).get("value_won", 0), "uptake": (s["coupon"] or {}).get("expected_uptake", 0.0)}
                for s in p["sections"]]
        out.append({"venue": "POI109", "attendance": att, "station": p["station"] if isinstance(p["station"], str) else p["station"].get("name"),
                    "all_at_once": p["all_at_once"], "managed": p["waves"], "voluntary": p["waves_expected_compliance"],
                    "coupon_budget_expected_won": p["coupon_budget_expected_won"], "queue_cost_won": p["queue_cost_won"],
                    "hold_person_min": p["hold_person_min"], "sections": secs,
                    "queue_timeline": {k: [x[k] for x in p["timeline"]] for k in ("queue_all_at_once", "queue_waves", "queue_expected")},
                    "timeline_step_min": (geo.minutes_between(geo.parse_iso(p["timeline"][1]["t"]), geo.parse_iso(p["timeline"][0]["t"]))
                                          if len(p["timeline"]) > 1 else None)})
    return out


def main():
    started = datetime.now().isoformat(timespec="seconds")
    state = engine_state()
    runs = []
    for area, ev in EVENTS:
        for a in ADOPTIONS:
            for s in SEEDS:
                try:
                    runs.append(one_run(area, ev, 5000, s, a))
                except Exception as e:  # 엔진이 수정 중일 수 있다
                    runs.append({"area": area, "event_id": ev, "adoption": a, "seed": s, "error": repr(e)})
            print(ev, a, "done", flush=True)
    small = []
    for s in range(1, 21):  # 캐시 벤치(n_users=500, 30%)와 같은 조건 — 엔진 변경 후 값
        try:
            small.append(one_run("jamsil", "ev-002", 500, s, 0.3))
        except Exception as e:
            small.append({"seed": s, "error": repr(e)})
    try:
        ex = exit_runs()
    except Exception as e:
        ex = [{"error": repr(e)}]
    doc = {"started": started, "finished": datetime.now().isoformat(timespec="seconds"), "engine_state": state,
           "note": "엔진 실호출(읽기 전용). 커밋 5134d60(68c5ce4 야간 영업 근거 없는 골목 제외·야간 좌석 추정 + K2 night_ticket·eli_dest) 상태. "
                   "이전 실행: out/engine_runs_prev_23ee441.json(23ee441), out/engine_runs_prev.json(14:14).",
           "runs_5000": runs, "runs_500_bench_condition": small, "exit_waves_POI109": ex}
    (OUT / "engine_runs.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print("saved", len(runs), len(small), len(ex))


if __name__ == "__main__":
    main()
