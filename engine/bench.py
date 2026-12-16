"""O5 귀가 그룹 우선 역산 경로(GFBR) 벤치마크 (SPEC-v2 §2).

같은 시뮬레이터(engine.simulate), 같은 이용자·패키지·난수에서 '패키지 이용자의 배정·동승 방식'만 바꿔 비교한다.
  ① independent_posthoc: 독립 경로 + 사후 동승 매칭.
     일행마다 혼잡을 피하는 순서·출발 지연을 고른다(dispersion 과 같은 볼록 혼잡 비용, 단 귀가 그룹·종료 시각 조율 없음,
     마지막 가게에서 자연스럽게 끝남). 끝난 뒤 같은 가게에서 끝난 사람끼리 '끝난 시각 + 10분 안' 창으로
     grouping.cluster(같은 성별 중형·혼성 대형, 우회율 1.35, 요금 분담) 일괄 매칭.
  ② realtime_pooling: 같은 독립 경로 + 반반택시형 실시간 동승. 끝난 시각에 요청 → 열린 요청 중
     승차지 1km 이내, 대기 ≤ 10분, 경로 겹침 ≥ 70%(공유 구간 ÷ 긴 쪽 경로), 같은 성별(혼성 일행 불가),
     합계 4명 이하, 두 쪽 모두 단독보다 싼 상대와 2자 매칭(먼저 온 요청이 기다림). 10분 안에 못 찾으면 실패.
     실패 사유: 그 10분 동안 반경 안에 다른 요청이 하나도 없으면 '상대 없음', 있었으면 '조건 불일치'.
  ③ gfbr: N차로 방식 = engine.simulate 의 N차로 시나리오 그대로(귀가 그룹 먼저 → 그룹별 마지막 골목·종료 시각
     엇갈림 → 구성원별 순서·지연 역산, router._dispatch).
지표(simulate._metrics 와 같은 정의): 동승 조 편성률(모의, 전체 이용자 대비), 앵커 피크(5분), 역 15분 피크, 골목 방문 지니,
1인 평균 절감(패키지 이용자), 계산 시간(배정·매칭 단계, ms) + 요청자 대비 동승 조 편성률.
일행 단위 재계산(시드 30개, 출석률 60%·호출료 포함 재검사)은 run_party_study 이고 결과는 같은 파일의 party_study 키.
시드 20개 평균 ± 표준편차. 결과: data/scores/gfbr_benchmark.json (`python -m engine.bench`).
에이전트 1명 = 관객 scale 명이라 매칭 밀도는 실제보다 낮다(모든 전략에 똑같이 적용).
"""
from __future__ import annotations

import json
import math
import statistics
import time
from datetime import timedelta
from itertools import permutations

from . import data, dispersion, geo, grouping, hooks_h, pricing, router, simulate

RT_RADIUS_KM = 1.0
RT_WAIT_MIN = 10.0
RT_OVERLAP = 0.70
RT_MAX_SEATS = 4
POSTHOC_WINDOW_MIN = 10
SPARSE_SHARE = 0.15
SCORES_FILE = "gfbr_benchmark.json"
METRICS = ("ride_match_rate", "match_rate_requesters", "anchor_peak", "station_peak_15min", "alley_gini",
           "avg_saving_won", "compute_ms")
STRATS = ("independent_posthoc", "realtime_pooling", "gfbr")
PILOT = {"realtime_match_rate": 0.208, "no_partner_share_of_failures": 0.667,
         "source": "일본 2019 택시 동승 실증(concept-package.md §6-3): 요청 20.8% 성사, 실패의 66.7%가 '상대 없음'"}


# ---------------------------------------------------------------- ① 독립 경로(혼잡 회피, 그룹 조율 없음)
def _independent_routes(rec: dict, area: str, offsets=dispersion.OFFSETS) -> dict:
    D = rec["D"]
    nodes = {k: dict(v) for k, v in D["nodes"].items()}
    for k in D["keys"]:
        nodes[k]["min_dwell"] = nodes[k]["dwell"]          # 마지막 가게도 원래 체류 시간만큼 머물고 끝
    keys, prefix, t0, cap = D["keys"], D["prefix"], D["t0"], D["cap"]
    parties = list(D["parties"].values())
    n_all = sum(len(p) for p in parties)
    exit_cap = max(3, int(math.ceil(n_all * dispersion.EXIT_BIN_MIN / (max(offsets) + dispersion.EXIT_BIN_MIN))))
    tc: dict = {}

    def travel(a, b):
        if (a, b) not in tc:
            tc[(a, b)] = router.leg_between(area, nodes[a], nodes[b])["minutes"]
        return tc[(a, b)]

    perms = [p for p in permutations(keys)] or [tuple(keys)]
    load: dict = {k: {} for k in nodes}
    exit_load: dict = {}
    out = {}
    for party in parties:
        n = len(party)
        best = None
        for perm in perms:
            for off in offsets:
                opt = dispersion.simulate_option(nodes, prefix, perm[:-1], perm[-1], t0, off, t0, travel, "__start__")
                cost = 0.0
                for (k, arr, dep) in opt["times"]:
                    c = max(1, cap.get(k, 8))
                    L = load[k]
                    for b in dispersion._bins(arr, dep, t0):
                        x = L.get(b, 0)
                        cost += ((x + n) ** 2 - x ** 2) / c + 50.0 * max(0, x + n - c) - 50.0 * max(0, x - c)
                    cl = nodes[k].get("close")
                    if cl is not None and dep > cl:
                        cost += 1000.0 + 10.0 * geo.minutes_between(cl, dep)
                eb = off // dispersion.EXIT_BIN_MIN
                x = exit_load.get(eb, 0)
                cost += 0.7 * ((x + n) ** 2 - x ** 2) / exit_cap + 0.01 * off
                if best is None or cost < best[0]:
                    best = (cost, opt)
        _, opt = best
        for (k, arr, dep) in opt["times"]:
            for b in dispersion._bins(arr, dep, t0):
                load[k][b] = load[k].get(b, 0) + n
        eb = opt["offset"] // dispersion.EXIT_BIN_MIN
        exit_load[eb] = exit_load.get(eb, 0) + n
        end_key = opt["seq"][-1]
        for bid in party:
            out[bid] = {"times": opt["times"], "offset": opt["offset"], "end_key": end_key,
                        "end_time": opt["times"][-1][2], "end_pt": (nodes[end_key]["lat"], nodes[end_key]["lng"])}
    return out


# ---------------------------------------------------------------- 매칭
def _posthoc(routes: dict, buyers: dict, parties: list[list[str]], groups_out: list | None = None) -> dict:
    """같은 마지막 가게, 끝난 시각 + 10분 창이 겹치는 사람끼리 grouping 엔진으로 일괄 매칭.

    groups_out 을 주면 매칭된 조(구성원·출발지·시각)를 거기에 담는다(일행 단위 재계산용)."""
    by_end: dict = {}
    for p in parties:
        r = routes[p[0]]
        by_end.setdefault(r["end_key"], []).append(p)
    res = {}
    for key, plist in sorted(by_end.items()):
        pt = routes[plist[0][0]]["end_pt"]
        bl = []
        for p in plist:
            t = routes[p[0]]["end_time"]
            for bid in p:
                b = dict(buyers[bid])
                b["end_window"] = [geo.iso(t), geo.iso(t + timedelta(minutes=POSTHOC_WINDOW_MIN))]
                bl.append(b)
        units = grouping.cluster(bl, max_size=4, origin=pt)
        for g in grouping.assign_ends(units, [], pt):
            if groups_out is not None:
                groups_out.append({"members": list(g["members"]), "matched": bool(g["matched"]), "origin": pt,
                                   "depart": g["end_time"]})
            for m in g["members"]:
                res[m] = {"matched": bool(g["matched"]), "depart": geo.parse_iso(g["end_time"]),
                          "saving": max(0, g["fare_solo_each"][m] - g["fare_share_each"][m]) if g["matched"] else 0}
    return res


def _gromov_overlap(o, h1, h2) -> float:
    d1, d2, d12 = geo.dist_km(o, h1), geo.dist_km(o, h2), geo.dist_km(h1, h2)
    shared = max(0.0, (d1 + d2 - d12) / 2.0)
    return shared / max(1e-9, max(d1, d2)), shared / max(1e-9, min(d1, d2))


def _pair_fare(a: dict, b: dict, depart: str) -> dict:
    """먼저 온 a(대기) → b 승차지 → 가까운 집 → 먼 집. 두 쪽 다 단독보다 싸고 우회율 ≤ 1.35 여야 ok."""
    pa, pb = a["pt"], b["pt"]
    ha, hb = a["home"], b["home"]
    first, second = (a, b) if geo.dist_km(pb, ha) <= geo.dist_km(pb, hb) else (b, a)
    leg0 = geo.dist_km(pa, pb)
    leg1 = geo.dist_km(pb, first["home"])
    leg2 = geo.dist_km(first["home"], second["home"])
    total = (leg0 + leg1 + leg2) * geo.ROUTE_FACTOR
    meter = pricing.taxi_fare(total, geo.taxi_minutes(total) + 2.0 * 2, depart, "중형")
    ride = {id(a): leg0 + (leg1 if first is a else leg1 + leg2), id(b): (leg1 if first is b else leg1 + leg2)}
    solo, share = {}, {}
    w = {}
    for u in (a, b):
        km = max(0.3, geo.dist_km(u["pt"], u["home"])) * geo.ROUTE_FACTOR
        solo[id(u)] = pricing.taxi_fare(km, geo.taxi_minutes(km), depart, "중형")
        w[id(u)] = solo[id(u)]
    ws = sum(w.values())
    ok = True
    for u in (a, b):
        share[id(u)] = int(math.ceil(meter * w[id(u)] / ws / 100.0 - 1e-9) * 100)
        det = ride[id(u)] / max(grouping.DETOUR_FLOOR_KM, geo.dist_km(u["pt"], u["home"]))
        if det > grouping.MAX_DETOUR or share[id(u)] >= solo[id(u)]:
            ok = False
    return {"ok": ok, "solo": solo, "share": share}


def _realtime(routes: dict, buyers: dict, parties: list[list[str]], overlap_mode: str = "longer",
              groups_out: list | None = None) -> dict:
    """반반택시형 온라인 2자 매칭. 반환: {"by_buyer": {...}, "stats": {...}}

    groups_out 을 주면 성사된 2자 조를 담는다(일행 단위 재계산용)."""
    reqs = []
    for p in parties:
        r = routes[p[0]]
        gs = {grouping.norm_gender(buyers[b].get("gender")) for b in p}
        h = buyers[p[0]]["home"]
        reqs.append({"party": p, "t": r["end_time"], "pt": r["end_pt"], "home": (float(h["lat"]), float(h["lng"])),
                     "gender": next(iter(gs)) if len(gs) == 1 else "mixed", "size": len(p), "matched_at": None,
                     "partner": None})
    reqs.sort(key=lambda q: (q["t"], q["party"][0]))
    pool: list[dict] = []
    for r in reqs:
        pool = [q for q in pool if q["matched_at"] is None and geo.minutes_between(q["t"], r["t"]) <= RT_WAIT_MIN]
        best = None
        for q in pool:
            if geo.dist_km(q["pt"], r["pt"]) > RT_RADIUS_KM or q["size"] + r["size"] > RT_MAX_SEATS:
                continue
            if r["gender"] == "mixed" or q["gender"] == "mixed" or r["gender"] != q["gender"] or r["gender"] == "U":
                continue
            o = ((q["pt"][0] + r["pt"][0]) / 2, (q["pt"][1] + r["pt"][1]) / 2)
            ov_long, ov_short = _gromov_overlap(o, q["home"], r["home"])
            ov = ov_long if overlap_mode == "longer" else ov_short
            if ov < RT_OVERLAP:
                continue
            fare = _pair_fare(q, r, geo.iso(r["t"]))
            if not fare["ok"]:
                continue
            if best is None or ov > best[0]:
                best = (ov, q, fare)
        if best:
            _, q, fare = best
            q["matched_at"] = r["t"]
            r["matched_at"] = r["t"]
            q["partner"], r["partner"] = r, q
            q["fare"], r["fare"] = fare, fare
        else:
            pool.append(r)
    # 실패 사유: 대기 10분 동안 반경 안에 열려 있던 다른 요청이 있었나
    fails = [r for r in reqs if r["matched_at"] is None]
    no_partner = 0
    for r in fails:
        w0, w1 = r["t"], r["t"] + timedelta(minutes=RT_WAIT_MIN)
        seen = False
        for q in reqs:
            if q is r or geo.dist_km(q["pt"], r["pt"]) > RT_RADIUS_KM:
                continue
            q0 = q["t"]
            q1 = q["matched_at"] if q["matched_at"] is not None else q["t"] + timedelta(minutes=RT_WAIT_MIN)
            if q0 <= w1 and q1 >= w0:
                seen = True
                break
        no_partner += 0 if seen else 1
    if groups_out is not None:
        seen_pairs: set = set()
        for r in reqs:
            q = r.get("partner")
            if q is None or id(q) in seen_pairs:
                continue
            seen_pairs.add(id(r))
            groups_out.append({"members": list(q["party"]) + list(r["party"]), "matched": True, "origin": q["pt"],
                               "depart": geo.iso(r["matched_at"])})
    out = {}
    for r in reqs:
        for bid in r["party"]:
            if r["matched_at"] is not None:
                f = r["fare"]
                sv = max(0, f["solo"][id(r)] - f["share"][id(r)]) // max(1, r["size"])
                out[bid] = {"matched": True, "depart": r["matched_at"], "saving": int(sv)}
            else:
                out[bid] = {"matched": False, "depart": None, "saving": 0}
    n_req = len(reqs)
    n_ok = n_req - len(fails)
    return {"by_buyer": out, "stats": {"requests": n_req, "matched_requests": n_ok,
                                       "request_match_rate": round(n_ok / n_req, 4) if n_req else 0.0,
                                       "failures": len(fails), "no_partner": no_partner,
                                       "no_partner_share_of_failures": round(no_partner / len(fails), 4) if fails else 0.0}}


# ---------------------------------------------------------------- 에이전트 구성
def _agents_from(routes: dict, rides: dict, trace: dict, stations, pkg_saving: dict, pkg_of_buyer: dict) -> list[dict]:
    gf = {a["id"]: a for a in trace["nchalo_agents"]}
    off_gfbr = {}
    for rec in trace["dispatch"]:
        for bid, a in rec["D"]["res"]["by_buyer"].items():
            off_gfbr[bid] = a["start_offset_min"]
    out = []
    for ag in trace["nchalo_agents"]:
        bid = ag["id"]
        if bid not in routes:
            out.append(ag)                                 # 비구매자: N차로 시나리오와 똑같다(공통 난수)
            continue
        r = routes[bid]
        a0, a1 = gf[bid]["anchor"]
        plaza = a1 - a0
        ex = a0 + timedelta(minutes=r["offset"] - off_gfbr.get(bid, 0))
        stays = []
        for (key, arr, dep) in r["times"]:
            code = pkg_of_buyer[bid]["by_key"][key].get("alley_code")
            if code and pkg_of_buyer[bid]["by_key"][key].get("role") == "poi":
                if stays and stays[-1][0] == str(code):
                    stays[-1] = (stays[-1][0], stays[-1][1], dep)
                else:
                    stays.append((str(code), arr, dep))
        ride = rides.get(bid) or {"matched": False, "saving": 0}
        agent = {"id": bid, "anchor": (ex, ex + plaza), "alley_stays": stays, "station_t": None, "station": None,
                 "adopter": True, "matched": bool(ride["matched"])}
        saving = pkg_saving.get(bid, 0) + (ride["saving"] if ride["matched"] else 0)
        if not ride["matched"]:
            st = simulate._nearest_station(r["end_pt"], stations)
            if st:
                agent["station"] = st["name"]
                agent["station_t"] = r["end_time"] + timedelta(minutes=geo.walk_minutes(r["end_pt"], st))
        agent["saving"] = saving
        out.append(agent)
    return out


def _metrics(agents, trace, codes, n_users) -> dict:
    ev = data.event(trace["result"]["params"]["event_id"])
    t_end = geo.parse_iso(ev["end"])
    m = simulate._metrics(agents, t_end - timedelta(minutes=10), t_end + timedelta(minutes=240), codes, n_users)
    adopters = [a for a in agents if a.get("adopter")]
    m["match_rate_requesters"] = round(sum(1 for a in adopters if a.get("matched")) / len(adopters), 4) if adopters \
        else 0.0
    m.pop("timeline", None)
    m["alley_visits"] = {c: n for c, n in m["alley_visits"].items() if n}
    return m


def run_seed(area: str, event_id: str, n_users: int, seed: int) -> dict:
    # 배정 방식 비교라 세 방식 모두 완전 순응·골목 좌석 정원 없음(독립·실시간 방식은 구매자 전원을 다시 배정한다).
    # 순응률·정원 효과는 simulate 지표로 본다.
    tr = hooks_h.traced_simulate(area, event_id, n_users=n_users, seed=seed, compliance=1.0, seat_capacity=False)
    res = tr["result"]
    stations = data.subway(area, margin_km=0.5)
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
    # ③ GFBR (simulate 그대로)
    gfbr_ms = 1000.0 * sum(r["elapsed_s"] for r in tr["dispatch"])
    # ①② 독립 경로
    t = time.perf_counter()
    routes = {}
    for rec in tr["dispatch"]:
        routes.update(_independent_routes(rec, area))
    route_ms = 1000.0 * (time.perf_counter() - t)
    t = time.perf_counter()
    post = _posthoc(routes, buyers, parties_all)
    post_ms = 1000.0 * (time.perf_counter() - t)
    t = time.perf_counter()
    rt = _realtime(routes, buyers, parties_all)
    rt_ms = 1000.0 * (time.perf_counter() - t)
    rt_short = _realtime(routes, buyers, parties_all, overlap_mode="shorter")["stats"]
    # 희소 수요 민감도: 일행의 15%만 앱으로 요청(일본 실증처럼 요청이 드문 상황)
    import random as _rnd
    rs = _rnd.Random(seed * 7919 + 1)
    sparse = [p for p in parties_all if rs.random() < SPARSE_SHARE] or parties_all[:1]
    rt_sparse = _realtime(routes, buyers, sparse)["stats"]
    ag = {"independent_posthoc": _agents_from(routes, post, tr, stations, pkg_saving, pkg_of_buyer),
          "realtime_pooling": _agents_from(routes, rt["by_buyer"], tr, stations, pkg_saving, pkg_of_buyer),
          "gfbr": tr["nchalo_agents"]}
    codes = set(res.get("alley_names") or {})
    for lst in ag.values():
        for a in lst:
            codes.update(c for (c, _, _) in a["alley_stays"])
    codes = sorted(codes)
    out = {k: _metrics(v, tr, codes, res["params"]["n_users"]) for k, v in ag.items()}
    out["independent_posthoc"]["compute_ms"] = round(route_ms + post_ms, 2)
    out["realtime_pooling"]["compute_ms"] = round(route_ms + rt_ms, 2)
    out["gfbr"]["compute_ms"] = round(gfbr_ms, 2)
    out["baseline"] = _metrics(tr["baseline_agents"], tr, codes, res["params"]["n_users"])
    out["baseline"]["compute_ms"] = 0.0
    # simulate 원 지표와 일치 확인(GFBR = simulate N차로)
    out["gfbr"]["simulate_check"] = {k: res["nchalo"][k] for k in ("anchor_peak", "station_peak_15min",
                                                                   "ride_match_rate", "avg_saving_won")}
    return {"seed": seed, "metrics": out, "realtime_stats": rt["stats"], "realtime_stats_overlap_vs_shorter": rt_short,
            "realtime_stats_sparse": rt_sparse,
            "n_adopters": sum(1 for a in tr["nchalo_agents"] if a.get("adopter"))}


def _agg(vals: list[float]) -> dict:
    vals = [float(v) for v in vals]
    return {"mean": round(statistics.fmean(vals), 4), "sd": round(statistics.pstdev(vals) if len(vals) > 1 else 0.0, 4),
            "min": round(min(vals), 4), "max": round(max(vals), 4)}


def _summarize(per_seed: list[dict]) -> dict:
    out = {}
    for s in STRATS + ("baseline",):
        out[s] = {m: _agg([r["metrics"][s][m] for r in per_seed]) for m in METRICS}
    paired = {}
    for other in ("independent_posthoc", "realtime_pooling"):
        paired[f"gfbr_minus_{other}"] = {m: _agg([r["metrics"]["gfbr"][m] - r["metrics"][other][m] for r in per_seed])
                                         for m in METRICS if m != "compute_ms"}
    rt = {k: _agg([r["realtime_stats"][k] for r in per_seed]) for k in
          ("request_match_rate", "no_partner_share_of_failures", "requests")}
    rt2 = {k: _agg([r["realtime_stats_overlap_vs_shorter"][k] for r in per_seed]) for k in
           ("request_match_rate", "no_partner_share_of_failures")}
    rt3 = {k: _agg([r["realtime_stats_sparse"][k] for r in per_seed]) for k in
           ("request_match_rate", "no_partner_share_of_failures", "requests")}
    m = rt["request_match_rate"]["mean"]
    npf = rt["no_partner_share_of_failures"]["mean"]
    plausible = 0.10 <= m <= 0.40
    verdict = (f"실시간 동승 요청 성사율 {m*100:.1f}% (일본 실증 20.8%), 실패 중 '상대 없음' {npf*100:.1f}% (실증 66.7%) → "
               + ("성사율은 실증과 같은 범위(10~40%)라 기준선으로 쓸 만하다." if plausible else
                  "성사율이 실증 범위(10~40%)를 벗어나 해석에 주의가 필요하다.")
               + (" 실패 원인 구성도 실증처럼 '상대 없음'이 다수다." if npf >= 0.5 else
                  " 다만 행사 종료 직후는 요청이 촘촘해 실패 원인이 '상대 없음'이 아니라 '조건 불일치'(성별·경로 겹침 70%·"
                  "요금)다 — 귀가 목적지가 수도권 전역에 흩어져 있기 때문.")
               + f" 요청이 드문 경우(일행 {int(SPARSE_SHARE*100)}%만 요청)에는 성사율 "
                 f"{rt3['request_match_rate']['mean']*100:.1f}%, 실패 중 '상대 없음' "
                 f"{rt3['no_partner_share_of_failures']['mean']*100:.1f}%"
               + ("로 실증 구성에 가까워진다." if rt3["no_partner_share_of_failures"]["mean"] >= 0.4 else
                  " — 요청이 몇 개 골목에 몰려 있어 드물어도 '상대 없음'은 적다. 실증의 '상대 없음' 다수는 도시 전역에 "
                  "흩어진 요청에서 나온 것이고, 행사 귀가에서는 경로·성별 조건이 병목이다(GFBR 이 미리 방향별로 묶는 이유).")
               + f" 경로 겹침을 짧은 쪽 경로 기준으로 재면 성사율 {rt2['request_match_rate']['mean']*100:.1f}%(정의 민감).")
    return {"summary": out, "paired": paired,
            "sanity_check": {"pilot": PILOT, "realtime_request_stats": rt,
                             "realtime_request_stats_if_overlap_vs_shorter_trip": rt2,
                             "realtime_request_stats_sparse_15pct": rt3,
                             "plausible_range": [0.10, 0.40], "plausible": plausible, "verdict": verdict}}


def run_benchmark(area: str = "jamsil", event_id: str | None = "ev-002", n_users: int = 500, seeds=None,
                  use_cache: bool = True, save: bool = False) -> dict:
    """세 전략 비교(시드별 + 평균±표준편차). use_cache=True 면 같은 조건의 캐시 결과를 먼저 돌려준다(< 50ms).

    새로 계산하면 시드당 약 0.3~1초(시드 20개 ≈ 10~20초) — API 는 캐시를 쓴다."""
    seeds = list(seeds) if seeds is not None else list(range(1, 21))
    if not event_id:
        evs = sorted(data.events(area), key=lambda e: e.get("start", ""))
        event_id = evs[0]["id"] if evs else None
    params = {"area": area, "event_id": event_id, "n_users": int(n_users), "seeds": seeds}
    if use_cache:
        try:
            with (data.scores_dir() / SCORES_FILE).open(encoding="utf-8") as f:
                doc = json.load(f)
            if doc.get("params") == params:
                return dict(doc, cached=True)
        except (OSError, ValueError):
            pass
    t = time.perf_counter()
    per_seed = [run_seed(area, event_id, int(n_users), s) for s in seeds]
    summ = _summarize(per_seed)
    ev = data.event(event_id)
    doc = {"params": params, "event_title": ev.get("title"), "attendance": ev.get("expected_attendance"),
           "built_at": geo.iso(geo.now_kst()), "elapsed_s": round(time.perf_counter() - t, 1),
           "strategies": {
               "independent_posthoc": "독립 경로(혼잡 회피 순서·지연) + 사후 일괄 동승 매칭(같은 가게, 끝난 뒤 10분 창)",
               "realtime_pooling": "독립 경로 + 반반택시형 실시간 2자 매칭(1km, 10분, 경로 겹침 70%, 같은 성별)",
               "gfbr": "귀가 그룹 우선 역산(N차로, engine.simulate)"},
           **summ, "per_seed": [{"seed": r["seed"], "n_adopters": r["n_adopters"],
                                 "realtime_stats": r["realtime_stats"], "realtime_stats_sparse": r["realtime_stats_sparse"],
                                 **{s: {m: r["metrics"][s][m] for m in METRICS} for s in STRATS + ("baseline",)},
                                 "gfbr_simulate_check": r["metrics"]["gfbr"]["simulate_check"]} for r in per_seed],
           "comparison_basis": {"compliance": 1.0, "seat_capacity": False},
           "notes": ["가상 이용자 시뮬레이션(실측 아님). 행사는 샘플 데이터.",
                     "세 전략은 완전 순응(compliance 1.0)·골목 좌석 정원 없음으로 비교한다(배정 방식만의 차이). "
                     "순응률 0.75·좌석 정원을 넣은 효과는 engine.simulate 기본값 결과를 본다.",
                     "ride_match_rate = 동승 성사 인원 ÷ 전체 이용자(simulate 정의), match_rate_requesters = ÷ 패키지 이용자.",
                     "compute_ms = 배정·매칭 단계 시간(패키지 생성·공통 부분 제외).",
                     "에이전트 1명 = 관객 scale 명이라 매칭 밀도는 실제보다 낮다(세 전략 공통)."],
           "cached": False}
    if save:
        d = data.scores_dir()
        d.mkdir(parents=True, exist_ok=True)
        with (d / SCORES_FILE).open("w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=None, separators=(",", ":"))
    return doc


# ---------------------------------------------------------------- 일행 단위 재계산 (#99, #104-9)
PARTY_SEEDS = list(range(1, 31))
ATTENDANCE = 0.60            # 구매한 일행 중 실제로 나오는 비율 - 가정(실측 아님)
CALL_FEE_WON = 1000          # 택시 호출료 - 가정(한 대에 한 번, 일행 수로 나눔)
RECHECK_MIN_SAVING = 0.20    # 호출료를 넣고도 일행마다 단독보다 20% 이상 싸야 한다
PARTY_STUDY_LABEL = "모의, 실측 아님"


def _party_index(parties: list[list[str]]) -> dict:
    return {b: i for i, p in enumerate(parties) for b in p}


def _matched_party_ids(groups: list[dict], party_of: dict) -> set:
    """매칭된 조(2일행 이상)에 든 일행 번호 집합."""
    out = set()
    for g in groups:
        if not g.get("matched"):
            continue
        ids = {party_of[m] for m in g["members"] if m in party_of}
        if len(ids) >= 2:
            out |= ids
    return out


def _recheck_group(members: list[list[str]], buyers: dict, origin, depart: str,
                   call_fee: int = CALL_FEE_WON) -> bool:
    """한 조(일행 목록)를 호출료 포함 요금, 우회율, 차내 시간으로 다시 검사한다. 일행이 하나뿐이면 False.

    1) 우회율 <= 1.35  2) 일행마다 (분담액 + 호출료/일행 수) <= (단독 요금 + 호출료) x 0.8
    3) 일행마다 차내 시간 <= 단독 차내 시간 x 1.35 (정차 1회당 2분 포함, 단독은 1km 미만도 1km 로 본다)."""
    if len(members) < 2:
        return False
    t = geo.parse_iso(depart)
    units = [grouping._Unit([dict(buyers[b], id=b) for b in p], origin, (t, t)) for p in members]
    ev = grouping.evaluate(units, origin, depart, grouping.vehicle_for(units))
    if ev["detour"] > grouping.MAX_DETOUR + 1e-9:
        return False
    n = len(units)
    cum, cur = 0.0, origin
    for pos, u in enumerate(ev["order"]):
        cum += geo.dist_km(cur, u.home)
        cur = u.home
        solo_party = sum(ev["solo_each"][i] for i in u.ids)
        pay = sum(ev["share"][i] for i in u.ids) + call_fee / n
        if pay > (solo_party + call_fee) * (1.0 - RECHECK_MIN_SAVING) + 1e-9:
            return False
        ride_min = geo.taxi_minutes(cum * geo.ROUTE_FACTOR) + 2.0 * pos
        solo_min = geo.taxi_minutes(max(grouping.DETOUR_FLOOR_KM, u.dist) * geo.ROUTE_FACTOR)
        if ride_min > solo_min * grouping.MAX_DETOUR + 1e-9:
            return False
    return True


def _rate_row(matched: set, parties_in: list, parties_all_n: int) -> dict:
    n_in = len(parties_in)
    return {"matched_parties": len(matched), "parties": n_in,
            "rate": round(len(matched) / n_in, 4) if n_in else 0.0,
            "rate_vs_all_buyers": round(len(matched) / parties_all_n, 4) if parties_all_n else 0.0}


def _recheck_groups(groups: list[dict], parties: list[list[str]], party_of: dict, buyers: dict) -> set:
    """매칭된 조를 일행 단위로 다시 검사해 통과한 일행 번호 집합을 돌려준다(통과 못 하면 단독 귀가)."""
    ok = set()
    for g in groups:
        if not g.get("matched"):
            continue
        idx = sorted({party_of[m] for m in g["members"] if m in party_of})
        if len(idx) < 2:
            continue
        if _recheck_group([parties[i] for i in idx], buyers, g["origin"], g["depart"]):
            ok |= set(idx)
    return ok


def party_study_seed(area: str, event_id: str, n_users: int, seed: int, attendance: float = ATTENDANCE) -> dict:
    """한 시드에서 세 전략의 동승 성사율을 일행 단위로 다시 계산한다.

    A: 구매 일행 전원이 나오고 각 방식이 만든 조를 그대로 센다(분모만 일행으로 바꾼 기존 조건).
    A_recheck: A의 조를 호출료 포함 요금, 우회율, 차내 시간으로 다시 검사.
    B: 구매 일행의 attendance(60%)만 나온다. GFBR 은 예약 때 만든 조에서 불참 일행을 빼고, 사후 매칭과 실시간
       동승은 나온 일행끼리 다시 매칭한다. B_recheck 는 그 결과를 호출료 포함으로 재검사한다.
    rate = 나온 일행 대비, rate_vs_all_buyers = 구매한 전체 일행 대비."""
    tr = hooks_h.traced_simulate(area, event_id, n_users=n_users, seed=seed, compliance=1.0, seat_capacity=False)
    buyers, parties_all, gfbr_groups = {}, [], []
    for rec in tr["dispatch"]:
        for b in rec["buyers"]:
            buyers[b["id"]] = b
        parties_all.extend(list(rec["D"]["parties"].values()))
        for g in rec["D"]["groups"]:
            gfbr_groups.append({"members": list(g["members"]), "matched": bool(g.get("matched")),
                                "origin": (g.get("end_lat"), g.get("end_lng")), "depart": g["end_time"]})
    routes = {}
    for rec in tr["dispatch"]:
        routes.update(_independent_routes(rec, area))
    party_of = _party_index(parties_all)
    N = len(parties_all)

    def strat_groups(plist):
        post_g, rt_g = [], []
        _posthoc(routes, buyers, plist, post_g)
        _realtime(routes, buyers, plist, groups_out=rt_g)
        return post_g, rt_g

    post_g, rt_g = strat_groups(parties_all)
    base_groups = {"independent_posthoc": post_g, "realtime_pooling": rt_g, "gfbr": gfbr_groups}
    out = {"seed": seed, "parties": N, "persons": sum(len(p) for p in parties_all),
           "party_size_mix": {str(k): sum(1 for p in parties_all if len(p) == k)
                              for k in sorted({len(p) for p in parties_all})}}
    out["A"] = {s: _rate_row(_matched_party_ids(g, party_of), parties_all, N) for s, g in base_groups.items()}
    out["A_recheck"] = {s: _rate_row(_recheck_groups(g, parties_all, party_of, buyers), parties_all, N)
                        for s, g in base_groups.items()}
    import random as _rnd
    rs = _rnd.Random(seed * 104729 + 7)
    present = [i for i in range(N) if rs.random() < attendance]
    pset = set(present)
    att = [parties_all[i] for i in present]
    post_b, rt_b = strat_groups(att)
    gfbr_b = []
    for g in gfbr_groups:
        mem = [m for m in g["members"] if party_of.get(m) in pset]
        if mem:
            gfbr_b.append({**g, "members": mem})
    b_groups = {"independent_posthoc": post_b, "realtime_pooling": rt_b, "gfbr": gfbr_b}
    out["B_no_recheck"] = {s: _rate_row(_matched_party_ids(g, party_of), att, N) for s, g in b_groups.items()}
    out["B_recheck"] = {s: _rate_row(_recheck_groups(g, parties_all, party_of, buyers), att, N)
                        for s, g in b_groups.items()}
    out["attending_parties"] = len(att)
    return out


def run_party_study(area: str = "jamsil", event_id: str | None = "ev-002", n_users: int = 500, seeds=None) -> dict:
    """일행 단위 동승 성사율 재계산(시드 30개) + 출석률 60%와 호출료 포함 재검사(모의, 실측 아님)."""
    seeds = list(seeds) if seeds is not None else list(PARTY_SEEDS)
    if not event_id:
        evs = sorted(data.events(area), key=lambda e: e.get("start", ""))
        event_id = evs[0]["id"] if evs else None
    t = time.perf_counter()
    per = [party_study_seed(area, event_id, int(n_users), s) for s in seeds]
    scens = ("A", "A_recheck", "B_no_recheck", "B_recheck")
    summary = {sc: {s: {k: _agg([r[sc][s][k] for r in per]) for k in ("rate", "rate_vs_all_buyers", "matched_parties")}
                    for s in STRATS} for sc in scens}
    ev = data.event(event_id)
    return {
        "label": PARTY_STUDY_LABEL, "simulated": True,
        "params": {"area": area, "event_id": event_id, "n_users": int(n_users), "seeds": seeds,
                   "attendance": ATTENDANCE, "call_fee_won": CALL_FEE_WON, "min_saving": RECHECK_MIN_SAVING,
                   "max_detour": grouping.MAX_DETOUR},
        "event_title": ev.get("title"), "built_at": geo.iso(geo.now_kst()),
        "elapsed_s": round(time.perf_counter() - t, 1),
        "unit": "일행(함께 온 일행을 한 단위로 세고 쪼개지 않음)",
        "scenarios": {
            "A": "구매 일행 전원이 나옴, 각 방식이 만든 조를 그대로(분모=구매 일행). 기존 사람 단위 성사율과 같은 조건",
            "A_recheck": "A의 조를 호출료 포함 20% 이상 절약, 우회율 1.35 이하, 차내 시간 단독의 1.35배 이하로 다시 검사",
            "B_no_recheck": f"구매 일행의 {int(ATTENDANCE * 100)}%만 나옴(일행 단위 무작위). GFBR 은 예약 때 만든 조에서 "
                            "불참 일행을 빼고, 나머지 두 방식은 나온 일행끼리 다시 매칭. 분모=나온 일행",
            "B_recheck": "B에 A_recheck 와 같은 재검사를 적용(출석률 60% + 시간·요금 재검사)"},
        "summary": summary,
        "per_seed": [{"seed": r["seed"], "parties": r["parties"], "attending_parties": r["attending_parties"],
                      **{k: {s: r[k][s]["rate"] for s in STRATS} for k in scens}} for r in per],
        "party_size_mix_seed1": per[0]["party_size_mix"] if per else None,
        "assumptions": [
            "가상 이용자 시뮬레이션(모의, 실측 아님). 행사는 샘플 데이터(ev-002).",
            "A는 이용자 전원이 안내에 따르는 가정(compliance 1.0). 일본 실증(도쿄 2018 신청 5,036명 중 494명 9.8%, "
            "나가오카 요청 519명 중 탑승 108명 20.8%)은 분모가 달라 직접 비교하지 않는다.",
            f"출석률 {int(ATTENDANCE * 100)}%, 호출료 {CALL_FEE_WON:,}원(조당 1회, 일행 수로 나눔)은 가정이다.",
            "재검사에서 실시간 동승 조의 출발지는 먼저 기다린 일행의 승차지로 계산해 두 번째 일행의 승차지 이동은 반영하지 않는다(약간 후하게 본다).",
            "에이전트 1명 = 관객 scale 명이라 매칭 밀도는 실제보다 낮다(세 전략 공통).",
            "사람 단위 성사율(summary.*.ride_match_rate)과 정의가 달라 같은 수가 아니다.",
            "기획안의 78%·57%·34%는 전원 준수 가정의 모의값이며 이 재계산에서 그대로 재현되지 않는다(실측 아님). "
            "발표에서는 '전원 준수 가정 모의'로 표기하고 일본 실증 9.8~20.8%와 분모가 다름을 함께 말한다."],
    }


def build_party_study(**kw) -> dict:
    """run_party_study 결과를 data/scores/gfbr_benchmark.json 의 `party_study` 키로 합친다(다른 키는 그대로)."""
    study = run_party_study(**kw)
    path = data.scores_dir() / SCORES_FILE
    try:
        with path.open(encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    doc["party_study"] = study
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=None, separators=(",", ":"))
    return study


def table(doc: dict) -> list[dict]:
    """보고용 표(전략 × 지표 mean±sd 문자열)."""
    rows = []
    for s in STRATS + ("baseline",):
        r = {"strategy": s}
        for m in METRICS:
            a = doc["summary"][s][m]
            r[m] = f"{a['mean']:.4g} ± {a['sd']:.2g}"
        rows.append(r)
    return rows


if __name__ == "__main__":
    doc = run_benchmark(use_cache=False, save=True)
    for r in table(doc):
        print(r)
    print(json.dumps(doc["sanity_check"], ensure_ascii=False, indent=1))
    print("elapsed", doc["elapsed_s"], "s")
