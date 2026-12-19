"""실험 3: 확장성·지연 시간(이 PC 단일 프로세스, 엔진 함수 직접 호출, 소스 무수정).

행사: ev-005(샘플, 석촌호수 크리스마스 빛축제 30,000명, 잠실). 구매자 수 N = 100, 500, 1,000, 3,000, 10,000.
  ① router.plan_packages(req, k=3)            : 패키지 동선 생성(구매자 수와 무관) — 첫 호출(콜드)·반복(웜)
  ② grouping.cluster(N명, 최대 4인)            : 귀가 그룹 만들기
  ③ router._dispatch(패키지 1개, N명, 그룹 주입) : GFBR 배정(그룹별 마지막 골목·종료 시각 + 구성원 순서·출발 지연)
     — N명 전원을 패키지 하나에 몰아 넣은 최악의 경우(실제 simulate 는 여러 패키지로 나눈다)
  ④ simulate.simulate(n_users=5,000, adoption=N/5,000) : 종단 간(엔진 상한 5,000 에이전트라 N ≤ 5,000)
  ⑤ exitwave.plan_exit_waves(구역 4~8)          : 구역별 퇴장 파동 계획(POI120 3만 명, POI109 1.1만 명)
  ⑥ externality.pigouvian_discount             : 거점·시각 하나의 할인 견적(캐시 표 조회) — 첫 호출·반복
p50/p95 는 반복 측정의 분위수(반복이 적으면 p95 ≈ 최댓값). 복잡도는 log-log 기울기로 경험 추정.
사용: python -P research/proposal/exp/exp3_scaling.py
"""
from __future__ import annotations

import json
import math
import platform
import statistics
import sys
import time
from datetime import timedelta
from pathlib import Path

EXP = Path(__file__).resolve().parent
APP = EXP.parents[2] / "app"
sys.path.insert(0, str(APP))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import numpy as np  # noqa: E402

T_IMPORT = time.perf_counter()
from engine import data, exitwave, externality, geo, grouping, router, simulate  # noqa: E402

T_IMPORT = time.perf_counter() - T_IMPORT
AREA, EVENT = "jamsil", "ev-005"
NS = [100, 500, 1000, 3000, 10000]


def q(v, p):
    return float(np.percentile(v, p)) if v else None


def stats(ms):
    return {"n": len(ms), "p50_ms": q(ms, 50), "p95_ms": q(ms, 95), "min_ms": min(ms), "max_ms": max(ms)}


def timeit(fn, reps):
    out, last = [], None
    for _ in range(reps):
        t = time.perf_counter()
        last = fn()
        out.append(1000 * (time.perf_counter() - t))
    return out, last


def slope(ns, ms):
    x = np.log(np.array(ns, float))
    y = np.log(np.array(ms, float))
    return float(np.polyfit(x, y, 1)[0]) if len(ns) >= 2 else None


def main():
    res = {"machine": {"python": platform.python_version(), "platform": platform.platform(),
                       "processor": platform.processor(), "engine_import_ms": round(1000 * T_IMPORT, 1)}}
    ev = data.event(EVENT)
    t_end = geo.parse_iso(ev["end"])
    req = {"area": AREA, "mode": "event", "event_id": EVENT, "start": ev["end"], "duration_min": 180,
           "party_size": 2, "budget_per_person": 50000, "prefs": [], "home": None, "district_scope": None}
    # ① 패키지 생성
    t = time.perf_counter()
    pk = router.plan_packages(req, k=3)
    cold = 1000 * (time.perf_counter() - t)
    warm, pk = timeit(lambda: router.plan_packages(req, k=3), 10)
    res["plan_packages"] = {"event": EVENT, "attendance": ev.get("expected_attendance"), "cold_ms": cold, **stats(warm),
                            "n_packages": len(pk)}
    print("plan_packages", res["plan_packages"], flush=True)

    # ②③ 그룹·배정
    pkg = pk[0]
    t_nat = geo.parse_iso(pkg["meta"]["natural_end"])
    win = (t_nat - timedelta(minutes=10), t_nat + timedelta(minutes=35))
    pts = [(s["lat"], s["lng"]) for p in pk for s in p["stops"] if s.get("kind") == "alley"]
    origin = (sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)) if pts else None
    rows_c, rows_d = [], []
    for N in NS:
        buyers = router.synth_buyers(AREA, N, 11, (t_end, t_end + timedelta(hours=3)), prefix="s")
        bw = [dict(b, end_window=[geo.iso(win[0]), geo.iso(win[1])]) for b in buyers]
        reps = 5 if N <= 1000 else 3
        ms, units = timeit(lambda: grouping.cluster(bw, max_size=4, origin=origin), reps)
        n_groups = len(units)
        rc = {"N": len(buyers), **stats(ms), "groups": n_groups,
              "group_size_mean": len(buyers) / max(1, n_groups)}
        rows_c.append(rc)
        print("cluster", rc, flush=True)
        reps_d = 3 if N <= 1000 else 1
        ms_d = []
        D = None
        for _ in range(reps_d):
            units_i = grouping.cluster(bw, max_size=4, origin=origin)
            t = time.perf_counter()
            D = router._dispatch(pkg, bw, win, pre_units=units_i)
            ms_d.append(1000 * (time.perf_counter() - t))
        rd = {"N": len(buyers), **stats(ms_d), "assigned": len(D["res"]["by_buyer"]) if D else 0,
              "groups": len(D["groups"]) if D else 0}
        rows_d.append(rd)
        print("dispatch", rd, flush=True)
        if max(ms_d) > 180_000:
            print("dispatch too slow, stop scaling", flush=True)
            break
    res["cluster"] = {"rows": rows_c, "loglog_slope": slope([r["N"] for r in rows_c], [r["p50_ms"] for r in rows_c])}
    res["dispatch_one_package_worst_case"] = {"rows": rows_d, "loglog_slope": slope([r["N"] for r in rows_d],
                                                                                   [r["p50_ms"] for r in rows_d])}

    # ④ 종단 간 simulate
    rows_s = []
    for N in [100, 500, 1000, 3000, 5000]:
        ms = []
        info = None
        for seed in (1, 2, 3):
            t = time.perf_counter()
            r = simulate.simulate(AREA, EVENT, n_users=5000, seed=seed, adoption=N / 5000)
            ms.append(1000 * (time.perf_counter() - t))
            info = r
        rs = {"buyers_target": N, "followers_last": info["nchalo"]["n_adopters"],
              "rounds": info["params"]["seat_capacity"].get("rounds"), **stats(ms)}
        rows_s.append(rs)
        print("simulate", rs, flush=True)
    res["simulate_end_to_end"] = {"n_users_agents": 5000, "rows": rows_s,
                                  "note": "에이전트 5,000명(=3만 명 ÷ 6) 고정, 이용률로 구매자 수 조절. 기존·N차로 두 시나리오 + 지표 계산 포함"}

    # ⑤ 퇴장 파동
    rows_x = []
    for venue, att, end in (("POI120", 30000, ev["end"]), ("POI109", 11000, data.event("ev-002")["end"])):
        for sec in (4, 5, 6, 7, 8):
            ms, plan = timeit(lambda: exitwave.plan_exit_waves(venue, attendance=att, end_time=end, sections=sec), 5)
            rx = {"venue": venue, "attendance": att, "sections": sec, **stats(ms)}
            for k in ("reduction", "queue_reduction_pct", "peak_queue_reduction"):
                if isinstance(plan, dict) and k in plan:
                    rx[k] = plan[k]
            rows_x.append(rx)
            print("exitwave", rx, flush=True)
    res["plan_exit_waves"] = {"rows": rows_x}

    # ⑥ 피구 할인 견적
    t = time.perf_counter()
    doc = externality._event_doc("jamsil", "ev-002")
    load_ms = 1000 * (time.perf_counter() - t)
    tab = [r for r in doc["table"] if r.get("scenario") == "nchalo"]
    refs = [(r["stop_ref"], r["slot_start"]) for r in tab][:400] or [("POI109", ev["end"])]
    ms = []
    for sref, slot in refs:
        t = time.perf_counter()
        externality.pigouvian_discount("jamsil", "ev-002", sref, slot)
        ms.append(1000 * (time.perf_counter() - t))
    res["pigouvian_discount"] = {"event": "ev-002", "table_rows": len(doc["table"]), "doc_load_ms": load_ms,
                                 **stats(ms)}
    print("pigouvian", res["pigouvian_discount"], flush=True)
    (EXP / "out").mkdir(exist_ok=True)
    (EXP / "out" / "exp3_scaling.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("slopes cluster", res["cluster"]["loglog_slope"], "dispatch", res["dispatch_one_package_worst_case"]["loglog_slope"])


if __name__ == "__main__":
    main()
