"""본선 재실행(2026-12-18): 예선 exp4_ablation.py 를 nchalo-finals origin/main(2bb7728) 엔진으로 다시 돌린다. 이용률 3% 추가.
환경변수 NCHALO_MAIN = 작업 사본 경로. 사용: NCHALO_MAIN=... python -P rerun_ablation_main.py 10

실험 4: 분산 효과의 강건성·구성 요소 제거(ablation) — 엔진 소스는 고치지 않는다.

행사: 잠실 ev-002(샘플, 잠실실내체육관 11,000명, 21:00 종료, 공연 보정 퇴장 분포), n_users = 5,000(엔진 상한, 1명 = 2.2명).
이용률 10%, 순응 0.75(E2 주 시나리오와 같은 가정), 시드 1..N(공통 난수 → 같은 시드끼리 짝 비교).

A 블록 (engine.simulate 기본 경로, 순응 0.75·좌석 정원 켬)
  full         : 엔진 그대로
  no_offsets   : 구성원별 출발 지연 끔 — dispersion.OFFSETS = (0,) 를 실행 중에만 바꿈(모듈 상수, 소스 무수정)
  no_seatcap   : 골목 좌석 정원 끔 — simulate(seat_capacity=False) (공개 인자)
B 블록 (engine.bench 와 같은 비교 기준: 순응 1.0·좌석 정원 없음, 이용률만 10%로)
  gfbr                 : 귀가 그룹 먼저(N차로)
  independent_posthoc  : 그룹 우선 끔 = 독립 경로 + 사후 일괄 매칭 (bench 의 함수 그대로)
  realtime_pooling     : 그룹 우선 끔 = 독립 경로 + 실시간 2자 매칭 (bench 의 함수 그대로)
노출되지 않은 스위치(문서로만 남김): 막차 보장(homeplan) 끄기, 종료 시각 엇갈림(grouping.assign_ends 가 10~20분으로 고정 clamp).

지표: 역 15분 피크 변화율(N차로 vs 기존, 같은 시드), 동승 성사율(전체 이용자 대비·따르는 구매자 대비),
골목 추가 방문(명)·골목 추가 결제(원, 방문 × 골목 21~24시 객단가 food_ticket_21_24, 없으면 중앙값), 정원 초과로 못 산 비율,
막차 이후 승차 비율. 평균 ± 95% CI(t, 시드 간), 짝 차이(full 대비)도 같이.
사용: python -P research/proposal/exp/exp4_ablation.py [n_seeds=24]
"""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path

EXP = Path(__file__).resolve().parent
import os
APP = Path(os.environ["NCHALO_MAIN"])  # nchalo-finals origin/main 작업 사본
sys.path.insert(0, str(APP))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from engine import bench, capacity, data, dispersion, hooks_h, simulate  # noqa: E402

AREA, EVENT, N_USERS, ADOPT, COMPLY = "jamsil", "ev-002", 5000, 0.10, 0.75
N_SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 24
SEEDS = list(range(1, N_SEEDS + 1))
T95 = {5: 2.571, 10: 2.228, 15: 2.131, 20: 2.086, 23: 2.069, 24: 2.064, 29: 2.045, 30: 2.042}


def tcrit(n):
    df = n - 1
    return T95.get(df, 1.96 if df > 30 else 2.1)


def ci(vals):
    v = [float(x) for x in vals if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if not v:
        return None
    m = statistics.fmean(v)
    se = statistics.stdev(v) / math.sqrt(len(v)) if len(v) > 1 else 0.0
    return {"mean": m, "lo": m - tcrit(len(v)) * se, "hi": m + tcrit(len(v)) * se, "sd": statistics.pstdev(v),
            "n": len(v)}


_TICKET = {}


def ticket(code):
    if code not in _TICKET:
        a = data.alley(str(code)) or {}
        _TICKET[code] = capacity._num(a.get("food_ticket_21_24"))
    return _TICKET[code]


def alley_sales(base, nch, scale):
    known = [t for t in (ticket(c) for c in set(base["alley_visits"]) | set(nch["alley_visits"])) if t]
    med = statistics.median(known) if known else 42986
    dv = {c: nch["alley_visits"].get(c, 0) - base["alley_visits"].get(c, 0)
          for c in set(base["alley_visits"]) | set(nch["alley_visits"])}
    won = sum(d * scale * (ticket(c) or med) for c, d in dv.items())
    return sum(dv.values()) * scale, won


def seat_load(agents, scale):
    """따른 구매자의 골목 체류를 엔진 좌석 장부(capacity.SeatLedger)에 사후 기록 → 골목별 최대 점유율."""
    L = capacity.SeatLedger(AREA)
    for a in agents:
        if a.get("adopter") and a.get("alley_stays"):
            L.book(a["alley_stays"], scale)
    pk = L.peak_load()
    return (max(pk.values()) if pk else 0.0), sum(1 for v in pk.values() if v > 1.0 + 1e-9)


def summarize_sim(r, agents=None):
    b, n, d = r["baseline"], r["nchalo"], r["delta"]
    scale = r["params"]["scale_people_per_agent"]
    visits_people, sales_won = alley_sales(b, n, scale)
    followers = n.get("n_adopters") or 0
    return {"station_peak_pct": 100 * d["station_peak_15min_pct"],
            "station_peak_people": d["people_station_peak_15min"],
            "ride_match_rate_all": 100 * n["ride_match_rate"],
            "match_among_followers": (100 * n["ride_match_rate"] * N_USERS / followers) if followers else None,
            "alley_extra_visits_people": visits_people, "alley_extra_sales_won": sales_won,
            "turned_away_share": 100 * n.get("turned_away_share", 0.0),
            "after_last_train_share": 100 * n.get("after_last_train_share", 0.0),
            "alley_gini_delta": d["alley_gini"], "n_followers": followers,
            "anchor_peak_pct": 100 * d["anchor_peak_pct"],
            **(dict(zip(("max_alley_seat_load", "n_alleys_over_seats"), seat_load(agents, scale)))
               if agents is not None else {})}


def run_A(seed, cfg, adopt=ADOPT):
    old = dispersion.OFFSETS
    try:
        if cfg == "no_offsets":
            dispersion.OFFSETS = (0,)
        tr = hooks_h.traced_simulate(AREA, EVENT, n_users=N_USERS, seed=seed, adoption=adopt, compliance=COMPLY,
                                     seat_capacity=(cfg != "no_seatcap"))
    finally:
        dispersion.OFFSETS = old
    return summarize_sim(tr["result"], tr["nchalo_agents"])


def run_B(seed):
    """bench.run_seed 와 같은 절차(이용률만 ADOPT). 엔진 함수 호출만."""
    tr = hooks_h.traced_simulate(AREA, EVENT, n_users=N_USERS, seed=seed, adoption=ADOPT, compliance=1.0,
                                 seat_capacity=False)
    res = tr["result"]
    stations = data.subway(AREA, margin_km=0.5)
    buyers, pkg_of_buyer, pkg_saving, parties_all = {}, {}, {}, []
    for rec in tr["dispatch"]:
        pkg = rec["pkg"]
        store = sum((s.get("item") or {}).get("list", 0) - (s.get("item") or {}).get("package", 0)
                    for s in pkg["stops"] if s.get("item"))
        for b in rec["buyers"]:
            buyers[b["id"]] = b
            pkg_of_buyer[b["id"]] = rec["D"]
            pkg_saving[b["id"]] = store
        parties_all.extend(list(rec["D"]["parties"].values()))
    t = time.perf_counter()
    routes = {}
    for rec in tr["dispatch"]:
        routes.update(bench._independent_routes(rec, AREA))
    post = bench._posthoc(routes, buyers, parties_all)
    rt = bench._realtime(routes, buyers, parties_all)
    ag = {"independent_posthoc": bench._agents_from(routes, post, tr, stations, pkg_saving, pkg_of_buyer),
          "realtime_pooling": bench._agents_from(routes, rt["by_buyer"], tr, stations, pkg_saving, pkg_of_buyer),
          "gfbr": tr["nchalo_agents"]}
    codes = set(res.get("alley_names") or {})
    for lst in ag.values():
        for a in lst:
            codes.update(c for (c, _, _) in a["alley_stays"])
    codes = sorted(codes)
    base = bench._metrics(tr["baseline_agents"], tr, codes, N_USERS)
    out = {}
    n_adopt = sum(1 for a in tr["nchalo_agents"] if a.get("adopter"))
    for k, v in ag.items():
        m = bench._metrics(v, tr, codes, N_USERS)
        out[k] = {"station_peak_pct": 100 * (m["station_peak_15min"] - base["station_peak_15min"]) / base["station_peak_15min"],
                  "ride_match_rate_all": 100 * m["ride_match_rate"],
                  "match_among_buyers": 100 * m["match_rate_requesters"],
                  "anchor_peak_pct": 100 * (m["anchor_peak"] - base["anchor_peak"]) / base["anchor_peak"],
                  "avg_saving_won": m["avg_saving_won"]}
    out["n_adopters"] = n_adopt
    return out


def main():
    t0 = time.perf_counter()
    per = []
    for s in SEEDS:
        row = {"seed": s}
        for cfg in ("full", "no_offsets", "no_seatcap"):
            row[cfg] = run_A(s, cfg)
            row[cfg + "@30"] = run_A(s, cfg, 0.30)
        row["full@3"] = run_A(s, "full", 0.03)
        row["B"] = run_B(s)
        per.append(row)
        print(f"seed {s} done {time.perf_counter() - t0:.0f}s  full peak {row['full']['station_peak_pct']:.2f}% "
              f"match {row['full']['match_among_followers']} | B gfbr {row['B']['gfbr']['match_among_buyers']:.1f} "
              f"post {row['B']['independent_posthoc']['match_among_buyers']:.1f} rt {row['B']['realtime_pooling']['match_among_buyers']:.1f}",
              flush=True)
    keysA = list(per[0]["full"].keys())
    summ = {"A": {}, "A_paired_vs_full": {}, "B": {}, "B_paired_vs_gfbr": {}}
    for cfg in ("full", "no_offsets", "no_seatcap", "full@30", "no_offsets@30", "no_seatcap@30", "full@3"):
        if cfg == "full@3":
            summ["A"][cfg] = {k: ci([r[cfg][k] for r in per]) for k in keysA}
            continue
        ref = "full@30" if cfg.endswith("@30") else "full"
        summ["A"][cfg] = {k: ci([r[cfg][k] for r in per]) for k in keysA}
        if cfg != ref:
            summ["A_paired_vs_full"][cfg] = {k: ci([(r[cfg][k] - r[ref][k]) if r[cfg][k] is not None and
                                                    r[ref][k] is not None else None for r in per]) for k in keysA}
    keysB = list(per[0]["B"]["gfbr"].keys())
    for st in ("gfbr", "independent_posthoc", "realtime_pooling"):
        summ["B"][st] = {k: ci([r["B"][st][k] for r in per]) for k in keysB}
        if st != "gfbr":
            summ["B_paired_vs_gfbr"][st] = {k: ci([r["B"][st][k] - r["B"]["gfbr"][k] for r in per]) for k in keysB}
    doc = {"params": {"area": AREA, "event": EVENT, "n_users": N_USERS, "adoption": ADOPT, "compliance_A": COMPLY,
                      "compliance_B": 1.0, "seat_capacity_B": False, "seeds": SEEDS},
           "elapsed_s": round(time.perf_counter() - t0, 1), "summary": summ, "per_seed": per,
           "not_exposed": {"last_train_guarantee": "simulate._subway_home 이 항상 homeplan.last_ride 를 쓴다(끄는 인자 없음)",
                           "end_time_stagger": "grouping.assign_ends 가 stagger_min 을 STAGGER_RANGE(10~20분)로 clamp"}}
    (EXP / "out").mkdir(exist_ok=True)
    (EXP / "out" / "rerun_ablation_main.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    for blk in ("A", "B"):
        for cfg, v in summ[blk].items():
            print(blk, cfg, {k: (f"{x['mean']:.2f} [{x['lo']:.2f},{x['hi']:.2f}]" if x else None) for k, x in v.items()})
    for blk in ("A_paired_vs_full", "B_paired_vs_gfbr"):
        for cfg, v in summ[blk].items():
            print(blk, cfg, {k: (f"{x['mean']:.2f} [{x['lo']:.2f},{x['hi']:.2f}]" if x else None) for k, x in v.items()})
    print("elapsed", doc["elapsed_s"])


if __name__ == "__main__":
    main()
