"""귀가 동승 그룹 (concept §6-3 ①②, §9 택시 합승 규정).

제약 기반 군집:
1. 출발점(마지막 골목, 정해지기 전에는 지역 중심) 기준 방위각으로 부채꼴(±35°)을 잡고,
2. 가장 먼 사람을 씨앗으로 같은 부채꼴 안에서 '가는 길 위'(씨앗 경로에서 벗어난 거리)가 가까운
   사람부터 탐욕적으로 붙인다.
   - 중형(≤4명)은 같은 성별만. 혼성은 대형(≤6명)에서만(2단계에서 남은 사람끼리).
   - 하차 순서는 최근접 이웃, 우회율(공유 경로상 하차 지점까지 거리 ÷ 직선거리) ≤ 1.35.
   - 종료 희망 시간대(end_window)가 겹쳐야 한다.
   - 요금: 합승 경로(실제 다중 하차 거리·시간)의 미터 요금 × (1 + 기사 프리미엄 20%)를 각 일행의 단독 거리에
     비례해 나누고 1인 100원 단위 올림(합계 ≥ 청구액). 일행마다 단독 택시보다 20% 이상 싸지 않으면 그룹을 만들지 않는다.
     기사 프리미엄 20%는 가정치다(일본 2025 막차 이후 동승 실증에서 운행당 수입 1.9~2.1배: 합승 1건이 단독 1건보다
     기사에게 유리하도록 얹는 몫).
   - 성별 미상 일행은 자기 일행끼리만 타거나, 4팀 이상 모인 대형 그룹에서 20% 절감이 될 때만 합승한다.
3. 그룹마다 마지막 골목(end_alley)과 종료 시각(end_time)을 정한다. 같은 골목에서 출발하는
   그룹끼리는 15분(10~20분 범위) 간격으로 엇갈려 택시 승차 피크를 흩는다. 주거 인접 골목은 23시까지.
"""
from __future__ import annotations

import math
from datetime import timedelta

from . import data, geo, pricing

CAP_MID = 4
CAP_LARGE = 6
MAX_DETOUR = 1.35
DETOUR_FLOOR_KM = 1.0
DRIVER_PREMIUM = 0.2        # 합승 청구액 = 합승 경로 미터 요금 × 1.2 (가정치, 위 설명)
MIN_SAVING = 0.20           # 일행마다 단독 대비 최소 절감률
MIN_PARTIES_UNKNOWN = 4     # 성별 미상 일행이 낄 수 있는 대형 그룹의 최소 팀 수
ANGLE_WINDOW = 35.0
STAGGER_MIN = 15
STAGGER_RANGE = (10, 20)


def norm_gender(g) -> str:
    s = str(g or "").strip().lower()
    if s in ("f", "female", "w", "woman", "여", "여자", "여성"):
        return "F"
    if s in ("m", "male", "man", "남", "남자", "남성"):
        return "M"
    return "U"


def _window(b: dict, fallback) -> tuple:
    w = b.get("end_window") or []
    try:
        a, z = geo.parse_iso(w[0]), geo.parse_iso(w[1])
        if z < a:
            a, z = z, a
        return a, z
    except (IndexError, ValueError, TypeError):
        return fallback


class _Unit:
    """같이 온 일행(party) 단위. 일행은 쪼개지 않는다."""
    __slots__ = ("ids", "genders", "home", "dist", "bearing", "win", "members")

    def __init__(self, members: list[dict], origin, win):
        self.members = members
        self.ids = [str(m["id"]) for m in members]
        self.genders = {norm_gender(m.get("gender")) for m in members}
        h = members[0]["home"]
        self.home = (float(h["lat"]), float(h["lng"]))
        self.dist = geo.dist_km(origin, self.home)
        self.bearing = geo.bearing_deg(origin, self.home)
        self.win = win

    @property
    def size(self) -> int:
        return len(self.members)


def _nn_route(origin, units: list[_Unit]) -> list[_Unit]:
    left = list(units)
    cur = origin
    order = []
    while left:
        nxt = min(left, key=lambda u: geo.dist_km(cur, u.home))
        order.append(nxt)
        left.remove(nxt)
        cur = nxt.home
    return order


def _ceil100(x: float) -> int:
    return int(math.ceil(x / 100.0 - 1e-9) * 100)


def evaluate(units: list[_Unit], origin, depart: str, vehicle: str) -> dict:
    """하차 순서·우회율·요금 분담 계산. ok=False 면 제약 위반."""
    order = _nn_route(origin, units)
    cum = 0.0
    cur = origin
    detours = []
    per = {}
    for u in order:
        cum += geo.dist_km(cur, u.home)
        cur = u.home
        # 1km 미만 단거리는 1km 로 보고 우회율 계산(짧은 귀가의 수백 m 우회는 허용)
        r = cum / max(DETOUR_FLOOR_KM, u.dist)
        detours.append(r)
        per[id(u)] = cum
    total_km = cum * geo.ROUTE_FACTOR
    minutes = geo.taxi_minutes(total_km) + 2.0 * (len(order) - 1)
    meter = pricing.taxi_fare(total_km, minutes, depart, vehicle)
    solo_each, share, party_saving = {}, {}, {}
    solo_trip = {}
    for u in units:
        km = max(0.3, u.dist) * geo.ROUTE_FACTOR
        trip = pricing.taxi_fare(km, geo.taxi_minutes(km), depart, "중형" if u.size <= CAP_MID else "대형")
        solo_trip[id(u)] = trip
        for i in u.ids:
            solo_each[i] = int(round(trip / u.size / 100.0)) * 100     # 일행끼리만 탈 때 1인 요금
    multi = len(units) > 1
    if not multi:
        share = dict(solo_each)
        charged = solo_trip[id(units[0])]
        party_saving[units[0].ids[0]] = 0.0
    else:
        charged = meter * (1.0 + DRIVER_PREMIUM)
        dsum = sum(max(0.3, u.dist) for u in units) or 1.0
        for u in units:
            each = _ceil100(charged * max(0.3, u.dist) / dsum / u.size)
            for i in u.ids:
                share[i] = each
            party_saving[u.ids[0]] = 1.0 - each * u.size / max(1.0, solo_trip[id(u)])
    max_det = max(detours) if detours else 1.0
    ok = True
    if multi:
        ok = max_det <= MAX_DETOUR and min(party_saving.values()) >= MIN_SAVING
    return {"ok": ok, "order": order, "detour": max_det, "meter": meter, "charged": int(round(charged)),
            "km": total_km, "minutes": minutes, "solo_each": solo_each, "share": share,
            "party_saving": party_saving, "min_saving": min(party_saving.values()) if party_saving else 0.0}


def _ceil5(t):
    """5분 단위 올림(초 제거)."""
    t2 = t.replace(second=0, microsecond=0)
    if t2 < t:
        t2 += timedelta(minutes=1)
    rem = t2.minute % 5
    return t2 + timedelta(minutes=(5 - rem) % 5)


def _route_detour(units: list[_Unit], origin) -> float:
    order = _nn_route(origin, units)
    cum, cur, worst = 0.0, origin, 1.0
    for u in order:
        cum += geo.dist_km(cur, u.home)
        cur = u.home
        d = geo.dist_km(origin, u.home)
        worst = max(worst, cum / max(DETOUR_FLOOR_KM, d))
    return worst


def _win_ok(units: list[_Unit]) -> bool:
    return max(u.win[0] for u in units) <= min(u.win[1] for u in units)


def _greedy(pool: list[_Unit], origin, cap: int, vehicle: str, depart_of) -> list[list[_Unit]]:
    pool = sorted(pool, key=lambda u: (-u.dist, u.ids[0]))
    groups = []
    while pool:
        seed = pool.pop(0)
        grp = [seed]
        size = seed.size
        cands = [u for u in pool if geo.ang_diff(u.bearing, seed.bearing) <= ANGLE_WINDOW
                 and u.dist <= seed.dist * 1.05 + 0.5]
        cands.sort(key=lambda u: (geo.point_seg_km(u.home, origin, seed.home), u.ids[0]))
        for c in cands[:24]:
            if size + c.size > cap:
                continue
            trial = grp + [c]
            if not _win_ok(trial):
                continue
            if evaluate(trial, origin, depart_of(trial), vehicle)["ok"]:
                grp = trial
                size += c.size
            if size >= cap:
                break
        for u in grp[1:]:
            pool.remove(u)
        groups.append(grp)
    return groups


def _depart_of(units: list[_Unit]):
    a = max(u.win[0] for u in units)
    z = min(u.win[1] for u in units)
    if z < a:
        z = a
    return geo.iso(a + (z - a) / 2)


def cluster(buyers: list[dict], max_size: int = 4, origin=None) -> list[list[_Unit]]:
    """성별·방향·시간대 제약 군집(종료 골목 배정 전)."""
    max_size = max(1, min(int(max_size or 4), CAP_LARGE))
    cap_mid = min(max_size, CAP_MID)
    cap_large = CAP_LARGE if max_size >= CAP_MID else max_size     # 대형(6~10인승)은 6명까지
    if origin is None:
        origin = _origin_for(buyers)
    now = geo.now_kst().replace(hour=23, minute=0, second=0, microsecond=0)
    fallback = (now, now + timedelta(minutes=90))
    parties: dict[str, list[dict]] = {}
    for b in buyers:
        key = str(b.get("party_id") or b.get("party") or f"solo:{b['id']}")
        parties.setdefault(key, []).append(b)
    units = []
    for key in sorted(parties):
        mem = parties[key]
        wins = [_window(m, fallback) for m in mem]
        win = (max(w[0] for w in wins), min(w[1] for w in wins))
        if win[1] < win[0]:
            win = (win[0], win[0])
        units.append(_Unit(mem, origin, win))
    groups: list[list[_Unit]] = []
    leftovers: list[_Unit] = []
    for g in ("F", "M"):
        pool = [u for u in units if u.genders == {g} and u.size <= cap_mid]
        for grp in _greedy(pool, origin, cap_mid, "중형", _depart_of):
            if len(grp) > 1:
                groups.append(grp)
            else:
                leftovers.extend(grp)
    placed = {id(u) for grp in groups for u in grp} | {id(u) for u in leftovers}
    leftovers.extend(u for u in units if id(u) not in placed)
    if cap_large < 2:
        return groups + [[u] for u in leftovers]
    # 2단계: 성별을 아는 남은 사람(혼성 일행 포함)은 대형 혼성 그룹
    known = [u for u in leftovers if "U" not in u.genders]
    unknown = [u for u in leftovers if "U" in u.genders]
    singles: list[_Unit] = []
    for grp in _greedy(known, origin, cap_large, "대형", _depart_of):
        if len(grp) > 1:
            groups.append(grp)
        else:
            singles.append(grp[0])
    # 3단계: 성별 미상 일행은 4팀 이상 대형 그룹에서 20% 절감이 될 때만 합승(아니면 자기 일행끼리)
    if unknown:
        for grp in _greedy(unknown + singles, origin, cap_large, "대형", _depart_of):
            has_u = any("U" in u.genders for u in grp)
            if len(grp) >= (MIN_PARTIES_UNKNOWN if has_u else 2):
                groups.append(grp)
            else:
                groups.extend([u] for u in grp)
    else:
        groups.extend([u] for u in singles)
    return groups


def _origin_for(buyers: list[dict]):
    areas = [b.get("area") for b in buyers if b.get("area")]
    if areas:
        try:
            return data.area_center(max(set(areas), key=areas.count))
        except KeyError:
            pass
    if buyers:
        return (sum(float(b["home"]["lat"]) for b in buyers) / len(buyers),
                sum(float(b["home"]["lng"]) for b in buyers) / len(buyers))
    return data.area_center("jamsil")


def vehicle_for(units: list[_Unit]) -> str:
    genders = set().union(*(u.genders for u in units))
    size = sum(u.size for u in units)
    if len(units) == 1:
        return "중형" if size <= 4 else "대형"
    if size > CAP_MID or len(genders) > 1 or "U" in genders:
        return "대형"
    return "중형"


def end_candidates(area: str, limit: int = 6) -> list[dict]:
    from . import alley_score
    rows = alley_score.dispersal_alleys(area)
    return [{"code": a["code"], "name": a.get("name"), "lat": a["lat"], "lng": a["lng"],
             "potential": a.get("potential", 50.0), "close_by": a.get("close_by")} for a in rows[:limit]]


def _close_dt(t, close_by: str | None):
    """'23:00' 같은 마감 시각을 t 가 속한 밤의 실제 시각으로."""
    if not close_by:
        return None
    h, m = (int(x) for x in str(close_by).split(":")[:2])
    night = t if t.hour >= 12 else t - timedelta(days=1)
    c = night.replace(hour=h % 24, minute=m, second=0, microsecond=0)
    if h < 12:
        c += timedelta(days=1)
    return c


def assign_ends(groups: list[list[_Unit]], candidates: list[dict], origin, stagger_min: int = STAGGER_MIN,
                group_prefix: str = "G", per_slot: int = 1) -> list[dict]:
    """그룹마다 마지막 골목·종료 시각을 정하고 요금을 다시 계산한다.

    같은 골목에서는 한 '출발 회차'에 per_slot 그룹까지 같은 시각, 다음 회차는 stagger_min(10~20분) 뒤.
    기본 per_slot=1 이면 같은 골목의 그룹끼리 종료 시각이 모두 stagger_min 이상 벌어진다.
    """
    per_slot = max(1, int(per_slot or 1))
    stagger_min = int(max(STAGGER_RANGE[0], min(STAGGER_RANGE[1], stagger_min)))
    queue = sorted(groups, key=lambda g: (max(u.win[0] for u in g), -sum(u.size for u in g), g[0].ids[0]))
    last_end: dict[str, object] = {}
    slot_count: dict[str, int] = {}
    out: list[dict] = []
    while queue:
        grp = queue.pop(0)
        w0 = max(u.win[0] for u in grp)
        w1 = min(u.win[1] for u in grp)
        if w1 < w0:
            w1 = w0
        best = None
        for c in candidates or [None]:
            if c is None:
                t = _ceil5(w0)
                cost = 0.0
            else:
                prev = last_end.get(c["code"])
                if prev is None:
                    t = w0
                elif slot_count.get(c["code"], 0) < per_slot and prev >= w0:
                    t = prev
                else:
                    t = max(w0, prev + timedelta(minutes=stagger_min))
                t = _ceil5(t)
                close = _close_dt(t, c.get("close_by"))
                late = t > w1
                if close is not None and t > close:
                    late = True
                extra = sum(geo.dist_km(c, u.home) - geo.dist_km(origin, u.home) for u in grp) / max(1, len(grp))
                cost = (geo.minutes_between(w0, t) / 60.0 + 0.25 * max(0.0, extra)
                        + 0.3 * (1.0 - float(c.get("potential") or 50) / 100.0) + (5.0 if late else 0.0))
            ok = True
            if len(grp) > 1:
                cpt = (c["lat"], c["lng"]) if c else origin
                ok = evaluate(grp, cpt, geo.iso(t), vehicle_for(grp))["ok"]
                if not ok:
                    cost += 10.0
            if best is None or cost < best[0]:
                best = (cost, c, t, ok)
        _, cand, t, ok = best
        if not ok:
            # 마지막 골목 기준으로 다시 계산하니 우회·20% 절감 조건이 깨졌다 → 그룹을 풀고 일행별로 다시 배정
            queue = [[u] for u in grp] + queue
            continue
        if cand is not None:
            if last_end.get(cand["code"]) == t:
                slot_count[cand["code"]] = slot_count.get(cand["code"], 0) + 1
            else:
                slot_count[cand["code"]] = 1
            last_end[cand["code"]] = t
        o = (cand["lat"], cand["lng"]) if cand else origin
        out.append(_finish(grp, o, t, cand, w0, w1))
    for i, g in enumerate(out):
        g["group_id"] = f"{group_prefix}{i + 1:02d}"
    return out


def _finish(grp: list[_Unit], origin, t, cand, w0, w1) -> dict:
    vehicle = vehicle_for(grp)
    depart = geo.iso(t)
    ev = evaluate(grp, origin, depart, vehicle)
    fare_ok = len(grp) == 1 or ev["min_saving"] >= MIN_SAVING
    members = [i for u in grp for i in u.ids]
    genders = set().union(*(u.genders for u in grp))
    bearing = geo.circular_mean([geo.bearing_deg(origin, u.home) for u in grp])
    return {
        "group_id": "",
        "members": members,
        "size": len(members),
        "vehicle": vehicle,
        "gender": next(iter(genders)) if len(genders) == 1 else "mixed",
        "end_alley": cand["code"] if cand else None,
        "end_alley_name": cand.get("name") if cand else None,
        "end_lat": round(origin[0], 6), "end_lng": round(origin[1], 6),
        "end_time": depart,
        "window": [geo.iso(w0), geo.iso(w1)],
        "window_violation": t > w1,
        "bearing_deg": round(bearing, 1),
        "drop_order": [i for u in ev["order"] for i in u.ids],
        "distance_km": round(ev["km"], 2),
        "minutes": round(ev["minutes"], 1),
        "fare_total": ev["meter"],
        "fare_charged": ev["charged"],
        "driver_premium": DRIVER_PREMIUM if len(grp) > 1 else 0.0,
        "fare_collected": sum(ev["share"].values()),
        "min_party_saving": round(ev["min_saving"], 3),
        "has_unknown_gender": "U" in genders,
        "fare_solo_each": ev["solo_each"],
        "fare_share_each": ev["share"],
        "detour_ratio": round(ev["detour"], 3),
        "matched": len(grp) > 1,
        "fare_ok": fare_ok,
        "fare_assumption": vehicle == "대형",
    }


def form_groups(buyers: list[dict], max_size: int = 4, candidates: list[dict] | None = None,
                stagger_min: int = STAGGER_MIN) -> list[dict]:
    """buyer: {"id","gender","home":{"lat","lng"},"end_window":[iso,iso],"area", "party_id"(선택)}

    -> [{"group_id","members","vehicle","end_alley","end_time","bearing_deg",
         "fare_solo_each":{id:원},"fare_share_each":{id:원},"detour_ratio", ...}]
    """
    buyers = [b for b in buyers or [] if isinstance(b, dict) and b.get("home") and b.get("id") is not None]
    if not buyers:
        return []
    origin = _origin_for(buyers)
    if candidates is None:
        areas = [b.get("area") for b in buyers if b.get("area")]
        candidates = []
        if areas:
            try:
                candidates = end_candidates(max(set(areas), key=areas.count))
            except KeyError:
                candidates = []
    if not candidates:
        return assign_ends(cluster(buyers, max_size=max_size, origin=origin), [], origin, stagger_min=stagger_min)
    # ① 일행마다 마지막 골목을 먼저 정한다: 집 가는 길에 가까운 골목, 골목별 인원은 고르게(평균의 1.6배까지)
    parties: dict[str, list[dict]] = {}
    for b in buyers:
        parties.setdefault(str(b.get("party_id") or b.get("party") or f"solo:{b['id']}"), []).append(b)
    cap = max(4, math.ceil(1.6 * len(buyers) / len(candidates)))
    load = {c["code"]: 0 for c in candidates}
    pick: dict[str, list[dict]] = {c["code"]: [] for c in candidates}
    order = sorted(parties, key=lambda k: (-geo.dist_km(origin, parties[k][0]["home"]), k))
    for k in order:
        h = parties[k][0]["home"]
        ranked = sorted(candidates, key=lambda c: (geo.dist_km(c, h) + 0.15 * load[c["code"]] / max(1, cap), c["code"]))
        c = next((c for c in ranked if load[c["code"]] + len(parties[k]) <= cap), ranked[0])
        load[c["code"]] += len(parties[k])
        pick[c["code"]].extend(parties[k])
    # ② 골목마다 그 골목을 출발점으로 방위각 군집 ③ 같은 골목은 stagger_min 간격으로 종료 시각 배정
    out = []
    for c in candidates:
        mem = pick[c["code"]]
        if not mem:
            continue
        o = (c["lat"], c["lng"])
        units = cluster(mem, max_size=max_size, origin=o)
        # 구매자가 많아 시간창 안에 한 대씩 엇갈려 다 못 보내면 회차당 여러 대(per_slot)로 늘린다
        wins = [_window(m, (geo.now_kst(), geo.now_kst() + timedelta(minutes=90))) for m in mem]
        span = max(0.0, geo.minutes_between(min(w[0] for w in wins), max(w[1] for w in wins)))
        slots = int(span // stagger_min) + 1
        per_slot = max(1, math.ceil(len(units) / slots))
        out.extend(assign_ends(units, [c], o, stagger_min=stagger_min, per_slot=per_slot))
    out.sort(key=lambda g: (g["end_time"], g["end_alley"] or "", g["members"][0]))
    for i, g in enumerate(out):
        g["group_id"] = f"G{i + 1:02d}"
    return out


def summary(groups: list[dict]) -> dict:
    n = sum(g["size"] for g in groups)
    matched = sum(g["size"] for g in groups if g.get("matched"))
    saving = sum(g["fare_solo_each"][i] - g["fare_share_each"][i] for g in groups for i in g["members"]
                 if g.get("matched"))
    return {"n_buyers": n, "n_groups": len(groups), "match_rate": round(matched / n, 3) if n else 0.0,
            "avg_saving_matched": int(saving / matched) if matched else 0}
