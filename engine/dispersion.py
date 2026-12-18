"""귀가 그룹 우선 역산 분산 배정 (concept §6-3, 새로움 1·2번).

순서: ① 귀가 그룹을 먼저 만든다(grouping) → ② 그룹마다 마지막 골목·종료 시각을 정하고 같은 골목은
10~20분 간격으로 엇갈린다(grouping.assign_ends) → ③ 구성원마다 앞 거점의 순서와 출발 지연(offset)을
다르게 주어 거점별 15분 구간 인원이 정원을 넘지 않게 한다(이 모듈).

③은 탐욕적 최소 비용 배정이다. 그룹을 종료 시각 순으로, 일행(party) 단위로 처리하며 각 일행에
(앞 거점 순열 × 출발 지연) 후보 중 증분 비용이 가장 작은 것을 준다.
  비용 = Σ_거점,구간 [(load+n)²−load²]/cap  (볼록 → 고르게 퍼짐)
       + 50·max(0, load+n−cap)              (정원 초과 강한 벌점)
       + 앵커 퇴장 구간(5분) 혼잡 비용          (행사 종료 직후 한꺼번에 나가지 않게)
       + 같은 그룹 안 같은 순서 벌점(중간은 흩어지고 끝은 모인다) + 출발 지연·마지막 골목 대기 미세 벌점
도착이 늦어 종료 시각을 못 맞추는 후보는 버린다(전부 불가면 가장 덜 늦는 후보).
"""
from __future__ import annotations

import math
from datetime import timedelta
from itertools import permutations

from . import geo

BIN_MIN = 15
EXIT_BIN_MIN = 5
OFFSETS = (0, 10, 20, 30, 40)
LETTERS = "ABCDEFGH"


def _bins(arr, dep, t_ref):
    """[arr, dep) 가 걸친 15분 구간 번호."""
    a = int(math.floor(geo.minutes_between(t_ref, arr) / BIN_MIN))
    b = int(math.floor((geo.minutes_between(t_ref, dep) - 1e-6) / BIN_MIN))
    return range(a, max(a, b) + 1)

# 가장 짧은 순서보다 더 걷는 1분마다 붙는 비용(혼잡 비용과 같은 단위). 지그재그 순서를 피하게 한다.
DETOUR_W = 0.25


def simulate_option(nodes: dict, prefix: list[str], perm: tuple, end_key: str, t0, offset: int,
                    end_time, travel, start_point) -> dict:
    """한 후보(순서·지연)의 시간표. nodes[key] = {lat,lng,dwell,min_dwell,max_dwell,close}."""
    seq = list(prefix) + list(perm) + [end_key]
    t = t0 + timedelta(minutes=offset)
    cur = start_point
    times = []
    late = 0.0
    for i, k in enumerate(seq):
        n = nodes[k]
        arr = t + timedelta(minutes=travel(cur, k))
        if i == len(seq) - 1:
            dep = max(end_time, arr + timedelta(minutes=n["min_dwell"]))
            late = max(0.0, geo.minutes_between(end_time, arr + timedelta(minutes=n["min_dwell"])))
        else:
            dep = arr + timedelta(minutes=n["dwell"])
        if n.get("close") is not None and dep > n["close"]:
            late += geo.minutes_between(n["close"], dep) + 30.0
        times.append((k, arr, dep))
        t = dep
        cur = k
    end_dwell = geo.minutes_between(times[-1][1], times[-1][2])
    over_wait = max(0.0, end_dwell - nodes[end_key]["max_dwell"])
    return {"seq": seq, "times": times, "late": late, "over_wait": over_wait, "offset": offset}


def assign(nodes: dict, order_keys: list[str], prefix: list[str], groups: list[dict], parties: dict,
           t0, travel, start_point, cap: dict, end_key_of, offsets=OFFSETS, exit_cap: int | None = None) -> dict:
    """groups: grouping 결과(end_time·end_alley 포함), parties: {party_key: [buyer ids]} (그룹 내부 일행),
    end_key_of(group) -> nodes 의 키. 반환: {"by_buyer": {id: 배정}, "load": {key: {bin: n}}, "exit": {bin: n}}"""
    load: dict[str, dict[int, int]] = {k: {} for k in nodes}
    exit_load: dict[int, int] = {}
    by_buyer: dict[str, dict] = {}
    letters = {k: LETTERS[i] for i, k in enumerate(order_keys)}
    if exit_cap is None:
        n_all = sum(len(v) for v in parties.values())
        exit_cap = max(3, int(math.ceil(n_all * EXIT_BIN_MIN / (max(offsets) + EXIT_BIN_MIN))))
    for g in sorted(groups, key=lambda g: (g["end_time"], g["group_id"])):
        ends = end_key_of(g)
        ends = [ends] if isinstance(ends, str) else list(ends)
        end_time = geo.parse_iso(g["end_time"])
        free = [k for k in order_keys if k not in prefix]
        # 마지막은 그룹의 마지막 골목(그 골목 안 어느 가게든), 앞은 자유 순열
        perms = [p for p in permutations(free) if p and p[-1] in ends] or [tuple(free)]
        # 걷는 시간(출발 → 앞 구간 → 순서): 분산 때문에 왔던 길을 되짚는 지그재그 순서가 고르지 않게(12-19)
        def _walk(perm, _pre=list(prefix)):
            seq, cur, tot = _pre + list(perm), start_point, 0.0
            for k in seq:
                tot += float(travel(cur, k) or 0)
                cur = k
            return tot
        walk_of = {p: _walk(p) for p in perms}
        walk_min = min(walk_of.values()) if walk_of else 0.0
        used_perms: dict[tuple, int] = {}
        g_parties = [p for p in parties.values() if p and p[0] in set(g["members"])]
        g_parties.sort(key=lambda p: (-len(p), p[0]))
        for party in g_parties:
            n = len(party)
            best = None
            fallback = None
            for perm in perms:
                for off in offsets:
                    opt = simulate_option(nodes, prefix, perm[:-1], perm[-1], t0, off, end_time, travel, start_point)
                    cost = 0.0
                    for (k, arr, dep) in opt["times"]:
                        c = max(1, cap.get(k, 8))
                        L = load[k]
                        for b in _bins(arr, dep, t0):
                            x = L.get(b, 0)
                            cost += ((x + n) ** 2 - x ** 2) / c + 50.0 * max(0, x + n - c) - 50.0 * max(0, x - c)
                    eb = off // EXIT_BIN_MIN
                    x = exit_load.get(eb, 0)
                    cost += 0.7 * ((x + n) ** 2 - x ** 2) / exit_cap
                    cost += 0.6 * used_perms.get(perm, 0) + 0.01 * off + 0.02 * opt["over_wait"]
                    cost += DETOUR_W * (walk_of.get(perm, walk_min) - walk_min)   # 되짚는 걸음 1분마다
                    if opt["late"] > 0:
                        lc = cost + 1000.0 + opt["late"] * 10
                        if fallback is None or lc < fallback[0]:
                            fallback = (lc, opt, perm)
                        continue
                    if best is None or cost < best[0]:
                        best = (cost, opt, perm)
            chosen = best or fallback
            _, opt, perm = chosen
            used_perms[perm] = used_perms.get(perm, 0) + 1
            for (k, arr, dep) in opt["times"]:
                for b in _bins(arr, dep, t0):
                    load[k][b] = load[k].get(b, 0) + n
            eb = opt["offset"] // EXIT_BIN_MIN
            exit_load[eb] = exit_load.get(eb, 0) + n
            label = "→".join(letters.get(k, "?") for k in opt["seq"] if k not in prefix)
            for bid in party:
                by_buyer[bid] = {"group_id": g["group_id"], "seq": opt["seq"], "slot": label,
                                 "start_offset_min": opt["offset"], "times": opt["times"],
                                 "end_key": opt["seq"][-1], "end_time": g["end_time"], "late_min": round(opt["late"], 1),
                                 "party": list(party)}
    return {"by_buyer": by_buyer, "load": load, "exit": exit_load, "letters": letters, "exit_cap": exit_cap}


def peak_ratio(load: dict, cap: dict) -> dict:
    out = {}
    for k, bins in load.items():
        if not bins:
            out[k] = {"peak": 0, "cap": cap.get(k, 0), "ratio": 0.0}
            continue
        pk = max(bins.values())
        c = max(1, cap.get(k, 1))
        out[k] = {"peak": pk, "cap": c, "ratio": round(pk / c, 2)}
    return out


def naive_peak(nodes: dict, order_keys: list[str], prefix: list[str], groups: list[dict], parties: dict, t0,
               travel, start_point, end_key_of) -> dict:
    """비교용: 모두 같은 순서(정규 순서)·지연 0으로 움직일 때 거점별 피크."""
    load: dict[str, dict[int, int]] = {k: {} for k in nodes}
    for g in groups:
        ends = end_key_of(g)
        ends = [ends] if isinstance(ends, str) else list(ends)
        free = [k for k in order_keys if k not in prefix]
        end_key = [k for k in free if k in ends][-1] if any(k in ends for k in free) else free[-1]
        middle = tuple(k for k in free if k != end_key)
        opt = simulate_option(nodes, prefix, middle, end_key, t0, 0, geo.parse_iso(g["end_time"]), travel,
                              start_point)
        n = sum(len(p) for p in parties.values() if p and p[0] in set(g["members"]))
        for (k, arr, dep) in opt["times"]:
            for b in _bins(arr, dep, t0):
                load[k][b] = load[k].get(b, 0) + n
    return {k: (max(v.values()) if v else 0) for k, v in load.items()}
