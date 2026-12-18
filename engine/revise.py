"""코스 한 곳 고치기 (이슈 #641): 만들어 둔 패키지에서 말한 부분만 바꾸고 나머지 가게는 그대로 잠근다.

revise_package(req, pkg, ops, ...) -> {"ok", "package", "changes", "notes", "reason"?}
  req   /api/plan 이 돌려준 request(저장된 계획의 요청)
  pkg   바꿀 패키지(저장된 것)
  ops   구조화된 고치기 목록. 말을 ops 로 바꾸는 일(AI 도구 호출 또는 규칙 해석)은 서버의 몫이고, 엔진은 ops 만 믿는다.

  {"op": "replace_stop", "order": 2, "kind": "cafe"|None, "place": "가게 이름"|None, "avoid_kind": "bar"|None,
   "prefer": "quiet"|"cheap"|"close"|None, "exclude": [ref, ...]}   order = 정거장 번호(출발 1, 첫 가게 2 …, 화면의 'N차')
  {"op": "remove_stop", "order": 3}
  {"op": "add_stop", "kind": "karaoke", "position": 3|None}        position 이 없으면 가장 잘 맞는 자리
  {"op": "budget", "max": 30000} 또는 {"op": "budget", "delta": -5000}   1인 기준 원. delta 가 없으면 '조금 더 싸게'
  {"op": "end_by", "time": "23:00"}                                   집(없으면 마지막 가게)에 이 시각 전에 닿게
  {"op": "less_walking"}
  {"op": "home_mode", "mode": "subway"|"car"|"taxi"}
  {"op": "keep", "order": 2}                                          바뀌지 않게 잠금(말하지 않은 가게는 원래 잠겨 있다)

가드는 plan_packages 와 같은 함수(router._evaluate)를 그대로 쓴다: 영업시간(마지막 입장 포함)·미성년 22시·막차 여유·예산·좌석·
같은 종류 중복 금지·술집 제외. 후보는 엔진이 가진 가게(router._candidates + 같은 종류의 이웃 골목 가게)뿐이고, 없는 가게를 지어내지 않는다.
못 맞추면 {"ok": False, "reason": 한 문장, "code": ...} 이고 원래 패키지는 그대로다.
"""
from __future__ import annotations

import itertools
import re
from datetime import timedelta

from . import activities, capacity, data, geo, party, router, tastefit, variety

MAX_STOPS = 4               # 가게(출발 제외) 최대 수
POOL = 12                   # 열린 자리 하나가 보는 후보 수(효용 순)
MAX_COMBOS = 4000           # 한 번에 평가하는 조합 상한
NEAR_KM = 3.5
MIN_WALK_GAIN = 3           # '덜 걷게'는 걷는 시간이 이만큼(분) 줄어야 바뀐 것으로 본다
MIN_CHEAPER = 1000          # '더 싸게'로 줄이는 1인 목표 최소(원)
BASE_KINDS = ("restaurant", "bar", "cafe", "dessert")
KIND_KO = {"restaurant": "식당", "bar": "술집", "cafe": "카페", "dessert": "디저트 가게", "spot": "명소"}
FINISH_SLACK_MIN = 12          # end_by: 마무리 분산 배정이 끝 시각을 미루는 최대 폭(10분) + 여유
OPS = ("replace_stop", "remove_stop", "add_stop", "budget", "end_by", "less_walking", "home_mode", "keep")
HOME_MODES = {"subway": "transit", "transit": "transit", "car": "car", "taxi": "taxi"}


def kind_ko(kind: str | None) -> str:
    if kind in KIND_KO:
        return KIND_KO[kind]
    return (activities.KINDS.get(kind or "") or {}).get("ko") or "가게"


def josa(word: str, pair: str = "을를") -> str:
    """받침이 있으면 pair[0], 없으면 pair[1] (을/를, 이/가, 은/는). '으로'는 ㄹ 받침도 '로'."""
    c = (word or " ")[-1]
    has = "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 != 0
    if pair == "으로":
        return word + ("으로" if has and (ord(c) - 0xAC00) % 28 != 8 else "로")
    return word + (pair[0] if has else pair[1])


def valid_kind(kind) -> bool:
    return kind in BASE_KINDS or kind in activities.KINDS


class ReviseFail(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


def _fail(code: str, reason: str):
    return {"ok": False, "code": code, "reason": reason}


# =========================================================================== ops 정리
def normalize_ops(ops) -> list[dict]:
    """모르는 op·잘못된 값은 버리고, 값을 알맞은 형으로 맞춘다."""
    out: list[dict] = []
    for o in ops or []:
        if not isinstance(o, dict) or o.get("op") not in OPS:
            continue
        n = {"op": o["op"]}
        for k in ("order", "position"):
            if o.get(k) is not None:
                try:
                    n[k] = int(o[k])
                except (TypeError, ValueError):
                    pass
        if o["op"] in ("replace_stop", "add_stop"):
            for k in ("kind", "avoid_kind"):
                if valid_kind(o.get(k)):
                    n[k] = o[k]
            if isinstance(o.get("place"), str) and o["place"].strip():
                n["place"] = o["place"].strip()[:40]
            if o.get("prefer") in ("quiet", "cheap", "close"):
                n["prefer"] = o["prefer"]
            if isinstance(o.get("exclude"), list):
                n["exclude"] = [str(x) for x in o["exclude"][:20]]
        if o["op"] == "budget":
            for k in ("max", "delta"):
                if o.get(k) is not None:
                    try:
                        n[k] = int(o[k])
                    except (TypeError, ValueError):
                        pass
        if o["op"] == "end_by" and isinstance(o.get("time"), str) and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", o["time"].strip()):
            n["time"] = o["time"].strip()
        if o["op"] == "home_mode":
            m = HOME_MODES.get(o.get("mode"))
            if m:
                n["mode"] = m
            else:
                continue
        if o["op"] in ("remove_stop", "keep") and "order" not in n:
            continue
        if o["op"] == "end_by" and "time" not in n:
            continue
        if o["op"] == "budget" and "max" not in n and "delta" not in n:
            n["delta"] = 0
        out.append(n)
    return out


# =========================================================================== 도우미
def _index_of(pkg: dict) -> int:
    m = re.search(r"-(\d+)-[0-9a-f]{1,8}$", str(pkg.get("id") or ""))
    return max(0, int(m.group(1)) - 1) if m else 0


def _shops(pkg: dict) -> list[dict]:
    return [s for s in (pkg.get("stops") or [])[1:] if s.get("kind") != "home"]


def home_arrival(pkg: dict):
    """집 도착(집 정거장이 없으면 마지막 가게를 나서는 시각). -> (시각, 집인가)"""
    stops = pkg.get("stops") or []
    if not stops:
        return None, False
    last = stops[-1]
    if last.get("kind") == "home":
        return geo.parse_iso(last["arrive"]), True
    return geo.parse_iso(last.get("depart") or last["arrive"]), False


def walk_minutes(pkg_or_legs) -> float:
    legs = pkg_or_legs.get("legs") if isinstance(pkg_or_legs, dict) else pkg_or_legs
    return float(sum(float(lg.get("minutes") or 0) for lg in (legs or []) if lg.get("mode") == "walk"))


def spend_est(ctx, route: list[dict]) -> float:
    """router._evaluate 가 예산과 견주는 값(1인): 가게 정가×0.8 + 이용료 + 귀가 추정."""
    return sum(n.get("list", 0) * 0.8 for n in route) + router.SERVICE_FEE[ctx.q["mode"]] + ctx.ride_est


def _node_for(ctx, theme: dict, stop: dict, pool: dict[str, dict]) -> dict | None:
    """저장된 정거장 하나를 엔진 노드로 되돌린다: 후보 풀 → 가게 목록 → 놀거리 장소 → 장소 순으로 ref 를 찾는다."""
    ref = str(stop.get("ref"))
    if ref in pool:
        return dict(pool[ref])
    q = ctx.q
    for code, plist in router._pois_by_alley(ctx.area).items():
        for p in plist:
            if str(p.get("id")) == ref:
                n = router._poi_node(q, p, ctx.alleys.get(str(code)))
                n["util"] = router._util(q, n, theme)
                return n
    try:
        for p in data.activity_spots(ctx.area):
            if str(p.get("id")) == ref:
                n = router._spot_act_node(q, p)
                n["util"] = router._util(q, n, theme)
                return n
    except Exception:  # noqa: BLE001 - 놀거리 자료가 없으면 아래로
        pass
    p = data.place(ref)
    if p:
        n = router._place_node(q, p, "spot")
        n["util"] = router._util(q, n, theme)
        return n
    return None


def _extra_nodes(ctx, theme: dict, start: dict, kinds: set, have: set, radius: float) -> list[dict]:
    """기본 후보(상위 8골목) 밖에서 같은 종류 가게를 더 찾는다. 후보 거르는 규칙은 router._candidates 와 같다."""
    q = ctx.q
    out = []
    w1 = min(q["t_limit"], q["t0"] + timedelta(minutes=capacity.VISIT_WINDOW_MIN))
    for code, plist in router._pois_by_alley(ctx.area).items():
        a = ctx.alleys.get(str(code))
        if a is None or a.get("role") == "anchor" or geo.dist_km(start, a) > radius:
            continue
        if not ctx.basic and not capacity.night_status(a)[0]:
            continue
        if ctx.ledger is not None and ctx.ledger.remaining_seats(a["code"], q["t0"], w1) < ctx.need:
            continue
        ps = tastefit.drop(q, party.drop_bars(q, [p for p in plist if p.get("kind") in kinds and str(p.get("id")) not in have]))
        for p in ps[:3]:
            n = router._poi_node(q, p, a)
            n["util"] = router._util(q, n, theme)
            n["district"] = a.get("district")
            if ctx.scope_gu and a.get("district") != ctx.scope_gu:
                n["util"] *= router.SCOPE_OUT_FACTOR
                n["out_of_scope"] = True
            out.append(n)
    return out


def _match_place(name: str, nodes: list[dict]) -> list[dict]:
    key = re.sub(r"\s+", "", name)
    exact = [n for n in nodes if re.sub(r"\s+", "", str(n.get("name"))) == key]
    return exact or [n for n in nodes if key and key in re.sub(r"\s+", "", str(n.get("name")))]


def _all_named(ctx, theme: dict, name: str) -> list[dict]:
    """이름으로 찾기: 지역 안 모든 가게(후보 풀 밖 포함). 없는 이름은 빈 목록."""
    key = re.sub(r"\s+", "", name)
    out = []
    for code, plist in router._pois_by_alley(ctx.area).items():
        for p in plist:
            if key and key in re.sub(r"\s+", "", str(p.get("name") or "")):
                n = router._poi_node(ctx.q, p, ctx.alleys.get(str(code)))
                n["util"] = router._util(ctx.q, n, theme)
                out.append(n)
    return out


# =========================================================================== 풀이
def _ok_kind(n: dict, kinds: set | None, avoid: set) -> bool:
    k = n.get("poi_kind")
    return (not kinds or k in kinds) and k not in avoid and n.get("role") in ("poi", "spot")


def _prefer_bonus(ctx, prefer: str | None, node: dict, t_arr, legs_in: float) -> float:
    if prefer == "quiet":
        ci = ctx.cong(node["cong_code"], t_arr) if node.get("cong_code") else 0.4
        return 2.0 * (0.5 - ci)
    if prefer == "cheap":
        return -float(node.get("list", 0)) / 8000.0
    if prefer == "close":
        return -legs_in / 20.0
    return 0.0


def _solve(ctx, theme, start, depart0, slots, used, accept=None, limit=MAX_COMBOS):
    """slots: [{"node"}(잠금) | {"open": True, "cands": [...], "prefer": ..., "none": 가게 없애기 허용}].
    열린 자리의 후보 조합을 모두 평가해 router._evaluate(가드) 를 통과하는 가장 좋은 경로를 돌려준다. -> (점수, route, times, legs) 또는 None"""
    open_idx = [i for i, s in enumerate(slots) if s.get("open")]
    lists = [list(slots[i]["cands"]) + ([None] if slots[i].get("none") else []) for i in open_idx]
    best = None
    n_try = 0
    for combo in (itertools.product(*lists) if lists else [()]):
        n_try += 1
        if n_try > limit:
            break
        fill = dict(zip(open_idx, combo))
        route = [start]
        refs = set()
        bad = False
        for i, s in enumerate(slots):
            n = fill[i] if s.get("open") else s["node"]
            if n is None:
                continue
            if n["ref"] in refs:
                bad = True
                break
            refs.add(n["ref"])
            route.append(n)
        if bad or len(route) < 2 or len(route) - 1 > MAX_STOPS:
            continue
        r = router._evaluate(ctx, route, theme, used, depart0)
        if r is None:
            continue
        v, times, legs = r
        if accept is not None and not accept(route, times, legs):
            continue
        score = v
        for i in open_idx:
            n = fill[i]
            if n is None:
                continue
            pos = route.index(n)
            score += _prefer_bonus(ctx, slots[i].get("prefer"), n, times[pos][0], float(legs[pos - 1]["minutes"]))
            if slots[i].get("same_kind") and n.get("poi_kind") == slots[i]["same_kind"]:
                score += 0.3
        key = (score, tuple(sorted(str(x["ref"]) for x in route[1:])))
        if best is None or key[0] > best[0][0] + 1e-9 or (abs(key[0] - best[0][0]) <= 1e-9 and key[1] < best[0][1]):
            best = (key, route, times, legs)
    return None if best is None else (best[0][0], best[1], best[2], best[3])


def _walk_of(legs) -> float:
    return float(sum(float(lg.get("minutes") or 0) for lg in legs if lg.get("mode") == "walk"))


def _clock_on(t0, hhmm: str):
    """t0 가 속한 밤의 hh:mm(자정 넘김 포함)."""
    h, m = (int(x) for x in hhmm.split(":"))
    base = t0.replace(hour=h, minute=m, second=0, microsecond=0)
    if h < 12 and t0.hour >= 12:
        base += timedelta(days=1)
    elif h >= 12 and t0.hour < 5:
        base -= timedelta(days=1)
    return base


# =========================================================================== 진입점
def revise_package(req: dict, pkg: dict, ops, ledger=None, taken_names=()) -> dict:
    ops = normalize_ops(ops)
    if not ops:
        return _fail("no_ops", "어디를 어떻게 바꿀지 알아듣지 못했어요.")
    try:
        return _revise(req, pkg, ops, ledger, taken_names)
    except ReviseFail as e:
        return _fail(e.code, e.reason)


def _revise(req: dict, pkg: dict, ops: list[dict], ledger, taken_names) -> dict:
    area = pkg.get("area") or req.get("area")
    if data.is_temp(area) or (req.get("area") == "auto"):
        raise ReviseFail("unsupported_area", "이 지역 코스는 아직 한 곳씩 바꾸는 것을 지원하지 않아요.")
    req2 = dict(req)
    req2.pop("parsed", None)
    for o in ops:                                 # 귀가 방법은 요청 쪽 값이라 계획 준비 전에 반영한다
        if o["op"] == "home_mode":
            req2["home_mode"] = o["mode"]
    q = router.farhome.swap_home(router._norm_req(req2))
    if data.is_temp(q["area"]):
        raise ReviseFail("unsupported_area", "이 지역 코스는 아직 한 곳씩 바꾸는 것을 지원하지 않아요.")
    ctx, used, anchors, late_reason = router._prepare(q, req2, ledger)
    idx = _index_of(pkg)
    theme = router.THEMES[idx % len(router.THEMES)]
    start, depart0 = router._start_node(q, anchors, idx)
    if (pkg.get("stops") or [{}])[0].get("ref") not in (None, start.get("ref")) and anchors:
        for a in anchors:                         # 일상 모드: 이 안의 출발 앵커
            if a.get("ref") == pkg["stops"][0].get("ref"):
                start = dict(a)
                start["arrive"] = q["t0"]
                depart0 = q["t0"] + timedelta(minutes=start["dwell"])
                break
    if (pkg.get("meta") or {}).get("guard") is False and ctx.guard:
        ctx.relax_last_train = True               # 원래 막차 뒤 귀가 안내가 붙은 안
    variety.begin(ctx, idx, 3)
    used = {"_pois": set()}
    radius = router.SEARCH_KM if q["mode"] == "event" else 2.5

    old_shops = _shops(pkg)
    base_pool = {str(n["ref"]): n for n in router._candidates(ctx, start, theme, used, radius_km=radius)}
    cur = []
    for s in old_shops:
        n = _node_for(ctx, theme, s, base_pool)
        if n is None:
            raise ReviseFail("lost_stop", "원래 가게 정보를 다시 불러오지 못해 바꿀 수 없어요.")
        cur.append(n)
    cur_orders = [s["order"] for s in old_shops]
    order_to_i = {o: i for i, o in enumerate(cur_orders)}
    if len(cur) == 0:
        raise ReviseFail("no_stops", "바꿀 가게가 없는 코스예요.")

    # ---- ops 풀기
    replace: dict[int, dict] = {}
    remove: set[int] = set()
    adds: list[dict] = []
    keep: set[int] = set()
    budget_op = end_op = None
    less_walk = False
    home_op = None
    for o in ops:
        k = o["op"]
        if k in ("replace_stop", "remove_stop", "keep"):
            if o["order"] == 1:
                raise ReviseFail("start", "1차는 공연장(출발)이라 바꿀 수 없어요.")
            if o["order"] not in order_to_i:
                raise ReviseFail("no_order", f"{o['order']}차는 이 코스에 없어요.")
        if k == "replace_stop":
            replace[order_to_i[o["order"]]] = o
        elif k == "remove_stop":
            remove.add(order_to_i[o["order"]])
        elif k == "keep":
            keep.add(order_to_i[o["order"]])
        elif k == "add_stop":
            adds.append(o)
        elif k == "budget":
            budget_op = o
        elif k == "end_by":
            end_op = o
        elif k == "less_walking":
            less_walk = True
        elif k == "home_mode":
            home_op = o
    for i in replace:
        if i in remove:
            raise ReviseFail("conflict", "같은 가게를 바꾸면서 동시에 빼 달라는 말은 처리할 수 없어요.")
    for i in keep:
        if i in replace or i in remove:
            raise ReviseFail("conflict", "그대로 두라고 한 가게를 바꾸라는 말이 같이 있어요.")

    old_spend = spend_est(ctx, [start] + cur)
    old_walk = _walk_of(router._schedule(ctx, [start] + cur, depart0)[1])
    old_arr, has_home = home_arrival(pkg)
    notes: list[str] = []
    changes: list[dict] = []

    # ---- 제약(예산·끝 시각)
    if budget_op is not None:
        if "max" in budget_op:
            q["budget"] = max(1000, int(budget_op["max"]))
        else:
            d = int(budget_op.get("delta") or 0)
            d = d if d < 0 else -max(MIN_CHEAPER, int(old_spend * 0.05))
            q["budget"] = max(1000, int(old_spend + d))
    if end_op is not None:
        target = _clock_on(q["t0"], end_op["time"])
        home_min = 0.0
        if has_home:
            stops = pkg["stops"]
            home_min = max(0.0, geo.minutes_between(geo.parse_iso(stops[-2]["depart"]), geo.parse_iso(stops[-1]["arrive"])))
        # 마무리의 분산 배정이 끝 시각을 t_limit 뒤 최대 10분까지 미룰 수 있어(router._finish), 그만큼 앞당겨 둔다
        q["t_limit"] = min(q["t_limit"], target - timedelta(minutes=home_min + FINISH_SLACK_MIN))
        if q["t_limit"] <= q["t0"] + timedelta(minutes=40):
            raise ReviseFail("end_too_early", f"{end_op['time']} 전에 집에 가려면 시간이 너무 빠듯해서 코스를 짤 수 없어요.")

    def walk_ok(route, times, legs):
        return _walk_of(legs) <= old_walk - MIN_WALK_GAIN

    # ---- 자리 만들기
    slots: list[dict] = []
    for i, n in enumerate(cur):
        slots.append({"node": n, "i": i, "src": cur_orders[i]})
    explicit = bool(replace or remove or adds)

    def cands_for(kinds, avoid, exclude_refs, near_start=True, prefer=None, place=None):
        have = {str(x["ref"]) for x in cur}
        if place:
            nodes = _match_place(place, list(base_pool.values())) or _all_named(ctx, theme, place)
            nodes = [n for n in nodes if str(n["ref"]) not in exclude_refs]
            if not nodes:
                raise ReviseFail("no_place", f"'{place}'{josa(place, '은는')[len(place):]} 이 지역 가게 목록에서 찾지 못했어요.")
            return nodes[:POOL]
        pool = [n for n in base_pool.values() if _ok_kind(n, kinds, avoid)]
        if kinds and len(pool) < 6:
            seen = {str(n["ref"]) for n in pool} | have
            pool += [n for n in _extra_nodes(ctx, theme, start, set(kinds), seen, radius) if _ok_kind(n, kinds, avoid)]
        pool = [n for n in pool if str(n["ref"]) not in exclude_refs]
        pool.sort(key=lambda n: (-n.get("util", 0.0), geo.dist_km(start, n), str(n["ref"])))
        if prefer == "cheap":                     # 싸게: 효용 상위 절반 + 가장 싼 절반
            cheap = sorted(pool, key=lambda n: (n.get("list", 0), str(n["ref"])))[:POOL // 2]
            top = [n for n in pool if n not in cheap][:POOL - len(cheap)]
            return top + cheap
        return pool[:POOL]

    # 바꾸기·빼기
    for s in slots:
        i = s["i"]
        if i in remove:
            s["drop"] = True
        elif i in replace:
            o = replace[i]
            avoid = {o["avoid_kind"]} if o.get("avoid_kind") else set()
            same_kind = None
            if o.get("kind"):
                kinds = {o["kind"]}
            elif o.get("place") or avoid:
                kinds = None
            else:
                kinds = None                          # 종류를 말하지 않은 '더 조용한 데'는 같은 종류를 조금 더 쳐 주되 다른 종류도 본다
                same_kind = cur[i].get("poi_kind")
            ex = {str(x) for x in (o.get("exclude") or [])} | {str(cur[i]["ref"])}
            c = cands_for(kinds, avoid, ex, place=o.get("place"), prefer=o.get("prefer"))
            if not c:
                raise ReviseFail("no_cand", f"{cur_orders[i]}차를 바꿀 만한 {kind_ko(o.get('kind')) if o.get('kind') else '다른 가게'}를 이 근처에서 찾지 못했어요.")
            s.update(open=True, cands=c, prefer=o.get("prefer"), same_kind=same_kind)
    slots = [s for s in slots if not s.get("drop")]
    if not slots and not adds:
        raise ReviseFail("empty", "가게를 모두 빼면 코스가 없어져요. 하나는 남겨 주세요.")

    for a in adds:
        if activities.is_activity(a.get("kind")):
            have_act = [cur[i] for i in range(len(cur)) if i not in remove and i not in replace and cur[i].get("act")]
            if have_act:
                raise ReviseFail("one_activity", f"놀거리는 코스에 하나만 넣을 수 있어요. 지금 있는 {josa(have_act[0]['name'])} 바꾸거나 빼면 {josa(kind_ko(a['kind']))} 넣을 수 있어요.")
    # 넣기: 자리를 정하거나(position) 가능한 모든 자리를 시도한다
    variants = [slots]
    for a in adds:
        c = cands_for({a["kind"]} if a.get("kind") else None, set(), set(), place=a.get("place"))
        if not c:
            raise ReviseFail("no_cand", f"이 근처에서 영업 중인 {josa(kind_ko(a.get('kind')))} 찾지 못했어요.")
        nxt = []
        for sl in variants:
            positions = [a["position"] - 2] if a.get("position") else list(range(len(sl) + 1))
            for p in positions:
                p = max(0, min(len(sl), p))
                nxt.append(sl[:p] + [{"open": True, "cands": c, "prefer": a.get("prefer"), "new": True, "src": None}] + sl[p:])
        variants = nxt
    if len(slots) + len(adds) > MAX_STOPS:
        raise ReviseFail("too_many", f"가게는 {MAX_STOPS}곳까지만 넣을 수 있어요.")

    accept = walk_ok if less_walk else None
    result = None
    if explicit:
        for sl in variants:
            r = _solve(ctx, theme, start, depart0, sl, used, accept)
            if r and (result is None or r[0] > result[0][0]):
                result = (r, sl)
        if result is None:
            raise ReviseFail(*_diagnose(ctx, theme, start, depart0, variants[0], used, q, late_reason, accept))
        (score, route, times, legs), chosen = result
    else:
        route0 = [start] + cur
        if not (budget_op or end_op or less_walk or home_op):   # '그대로 두고'만 있으면 바꿀 것이 없다
            return {"ok": True, "package": None, "changes": [], "notes": ["알겠어요, 그 가게는 그대로 둘게요."], "unchanged": True}
        base_eval = router._evaluate(ctx, route0, theme, used, depart0)
        satisfied = _satisfied(ctx, q, route0, base_eval, budget_op, end_op, less_walk, pkg, has_home)
        if home_op is not None and not (budget_op or end_op or less_walk):
            if base_eval is None:
                base_eval = _force_schedule(ctx, route0, theme, used, depart0, relax=True)
            score, (times, legs) = 0.0, (base_eval[1], base_eval[2])
            route, chosen = route0, slots
        elif satisfied and not less_walk:
            return {"ok": True, "package": None, "changes": [], "notes": ["이미 그 조건을 지키는 코스예요. 그대로 둘게요."], "unchanged": True}
        else:
            r = _global_search(ctx, theme, start, depart0, slots, used, keep, accept, budget_op, end_op, less_walk, cands_for)
            if r is None:
                raise ReviseFail(*_diagnose(ctx, theme, start, depart0, slots, used, q, late_reason, accept, global_op=True))
            (score, route, times, legs), chosen = r

    # ---- 바뀐 점 정리
    new_refs = [str(n["ref"]) for n in route[1:]]
    old_by_ref = {str(s["ref"]): s for s in old_shops}
    kept = [r for r in new_refs if r in old_by_ref]
    for s in old_shops:
        if str(s["ref"]) not in new_refs:
            changes.append({"action": "removed", "order": s["order"], "from": _brief(s)})
    new_pos = {str(n["ref"]): pos + 2 for pos, n in enumerate(route[1:])}
    for n in route[1:]:
        if str(n["ref"]) not in old_by_ref:
            changes.append({"action": "added", "order": new_pos[str(n["ref"])], "to": _brief_node(n)})
    # 바꾸기: 지워진 것과 새로 들어온 것을 같은 번호로 묶는다
    rem = [c for c in changes if c["action"] == "removed"]
    add = [c for c in changes if c["action"] == "added"]
    paired = []
    for r_ in list(rem):
        match = next((a for a in add if a["order"] == r_["order"]), None)
        if match is None and len(rem) == 1 and len(add) == 1:
            match = add[0]
        if match is not None:
            paired.append({"action": "replaced", "order": match["order"], "from": r_["from"], "to": match["to"]})
            rem.remove(r_)
            add.remove(match)
    changes = paired + rem + add
    if not changes and home_op is None:
        return {"ok": True, "package": None, "changes": [], "notes": ["바꿀 만한 가게가 없었어요. 그대로 둘게요."], "unchanged": True}

    relaxed = (pkg.get("meta") or {}).get("guard") is False
    new = router._build_package(ctx, q, route, times, legs, theme, idx, relaxed, late_reason)
    if budget_op is not None and "max" in budget_op:
        new["meta"]["budget"] = int(budget_op["max"])
    elif budget_op is not None:
        new["meta"]["budget"] = int(req.get("budget_per_person") or new["meta"].get("budget") or 50000)
    out = router._finish([new], q)[0]
    out["meta"]["revised"] = True
    final_order = {str(s.get("ref")): s.get("order") for s in out.get("stops") or []}
    for c in changes:                          # 분산 배정이 가게 순서를 다시 정할 수 있어, 새 가게의 번호는 마무리된 코스 기준
        if c.get("to") and final_order.get(c["to"]["ref"]):
            c["new_order"] = final_order[c["to"]["ref"]]     # order 는 말한 번호 그대로, new_order 는 마무리된 코스에서 새 가게의 번호

    # ---- 확인: 끝 시각·예산이 마무리(분산·귀가 계산) 뒤에도 지켜졌는지
    if end_op is not None:
        arr, _h = home_arrival(out)
        if arr is not None and arr > _clock_on(q["t0"], end_op["time"]) + timedelta(minutes=1):
            raise ReviseFail("end_late", f"{end_op['time']} 전에 집에 도착하는 구성을 만들지 못했어요.")
    if budget_op is not None and "max" in budget_op and (out.get("price") or {}).get("package_total", 0) > int(budget_op["max"]):
        raise ReviseFail("over_budget", f"1인 {int(budget_op['max']):,}원 안에서는 코스를 만들지 못했어요.")
    names = set(taken_names or ())
    nm = out.get("package_name_ko")
    if nm in names:
        for alt in out.get("package_name_alts") or []:
            if alt not in names:
                out["package_name_ko"] = alt
                out["package_name"] = alt if q["lang"] != "en" else out.get("package_name")
                break
    return {"ok": True, "package": out, "changes": changes, "notes": notes, "unchanged": False,
            "guard": {"relaxed": relaxed, "late_reason": late_reason}}


def _brief(s: dict) -> dict:
    return {"ref": str(s.get("ref")), "name": s.get("name_ko") or s.get("name"), "kind": s.get("poi_kind"),
            "kind_ko": kind_ko(s.get("poi_kind")), "list": s.get("list_price")}


def _brief_node(n: dict) -> dict:
    return {"ref": str(n.get("ref")), "name": n.get("name"), "kind": n.get("poi_kind"), "kind_ko": kind_ko(n.get("poi_kind")),
            "list": n.get("list")}


def _force_schedule(ctx, route, theme, used, depart0, relax=False):
    """가드를 풀어서라도(원래 막차 뒤 안내가 붙은 안이면) 지금 경로의 시간표를 얻는다."""
    r = router._evaluate(ctx, route, theme, used, depart0)
    if r is not None:
        return r
    old = ctx.relax_last_train
    ctx.relax_last_train = True
    try:
        r = router._evaluate(ctx, route, theme, used, depart0)
    finally:
        ctx.relax_last_train = old
    if r is not None:
        return r
    times, legs = router._schedule(ctx, route, depart0)
    return 0.0, times, legs


def _satisfied(ctx, q, route0, base_eval, budget_op, end_op, less_walk, pkg, has_home) -> bool:
    """전역 조건(예산·끝 시각)을 지금 코스가 이미 지키는가. 아무 조건도 못 읽으면 False."""
    if not (budget_op or end_op):
        return False
    ok = True
    if budget_op is not None:
        ok = ok and (budget_op.get("max") is not None) and spend_est(ctx, route0) <= q["budget"]
    if end_op is not None:
        arr, _h = home_arrival(pkg)
        ok = ok and arr is not None and arr <= _clock_on(q["t0"], end_op["time"])
    return ok and not less_walk


def _global_search(ctx, theme, start, depart0, slots, used, keep, accept, budget_op, end_op, less_walk, cands_for):
    """말한 가게가 없는 조건(싸게·덜 걷게·일찍 귀가): 가게를 하나씩, 안 되면 둘을 풀어 가장 적게 바꾸는 안을 찾는다."""
    movable = [i for i, s in enumerate(slots) if s["i"] not in keep]
    # 가게를 없애는 건 마지막 수단: 먼저 바꿔서 맞추고, 안 되면 없앤다(끝 시각은 처음부터 허용)
    may_drop = end_op is not None or budget_op is not None
    soft = budget_op is not None and "max" not in budget_op and not int(budget_op.get("delta") or 0)   # '좀 더 싸게'(금액 없음)
    levels = [ctx.q["budget"], max(1000, int(spend_est(ctx, [start] + [s["node"] for s in slots if not s.get("open")]) - 1))] if soft else [ctx.q["budget"]]
    passes = [(1, end_op is not None, 0), (2, end_op is not None, 0)]
    if soft:
        passes += [(1, False, 1), (2, False, 1)]
    if may_drop:
        passes += [(1, True, len(levels) - 1), (2, True, len(levels) - 1)]
    budget0 = ctx.q["budget"]
    try:
        return _global_passes(ctx, theme, start, depart0, slots, used, keep, accept, budget_op, less_walk, cands_for, movable, passes, levels)
    finally:
        ctx.q["budget"] = budget0


def _global_passes(ctx, theme, start, depart0, slots, used, keep, accept, budget_op, less_walk, cands_for, movable, passes, levels):
    for size, allow_none, lv in passes:
        ctx.q["budget"] = levels[lv]
        best = None
        for combo in itertools.combinations(movable, size):
            sl = []
            for j, s in enumerate(slots):
                if j in combo:
                    n0 = s["node"]
                    kinds = {n0.get("poi_kind")}
                    c = cands_for(kinds, set(), {str(n0["ref"])}, prefer="cheap" if budget_op is not None else None)
                    sl.append({"open": True, "cands": c, "none": allow_none and len(slots) > 1, "src": s["src"],
                               "prefer": "cheap" if budget_op is not None else ("close" if less_walk else None)})
                else:
                    sl.append(s)
            if not any(x.get("open") for x in sl):
                continue
            r = _solve(ctx, theme, start, depart0, sl, used, accept)
            if r and (best is None or r[0] > best[0][0]):
                best = (r, sl)
        if best is not None:
            return best
    return None


def _diagnose(ctx, theme, start, depart0, slots, used, q, late_reason, accept, global_op=False):
    """못 맞춘 까닭 하나를 찾는다: 막차 → 예산 → 시간 순으로 하나씩 풀어 보고 풀렸을 때 그 조건 때문이라고 말한다."""
    open_slots = [dict(s) for s in slots]
    if global_op:
        open_slots = [{**s, "open": True, "cands": [s["node"]]} if not s.get("open") else s for s in slots]

    def tries():
        return _solve(ctx, theme, start, depart0, slots, used, None, limit=1500) if not global_op else None

    saved = (ctx.guard, ctx.relax_last_train, q["budget"], q["t_limit"])
    try:
        if ctx.guard:
            ctx.guard = False
            if tries():
                return "last_train", "막차 시각 전에 집에 갈 수 있는 구성이 없어요."
            ctx.guard = saved[0]
        q["budget"] = 10 ** 7
        if tries():
            return "budget", "예산 안에서 맞는 가게를 찾지 못했어요."
        q["budget"] = saved[2]
        q["t_limit"] = saved[3] + timedelta(hours=3)
        if tries():
            return "time", "남은 시간 안에 들어가는 구성이 없어요."
    finally:
        ctx.guard, ctx.relax_last_train, q["budget"], q["t_limit"] = saved[0], saved[1], saved[2], saved[3]
    return "no_fit", "영업시간이나 자리 때문에 맞는 가게를 찾지 못했어요."


# =========================================================================== 바뀐 값
def summarize(old: dict, new: dict) -> dict:
    """원래 패키지와 바뀐 패키지의 1인 가격·집 도착(없으면 마지막 가게 출발)·걷는 시간 차이. 양수 = 늘어남."""
    po = ((old.get("price") or {}).get("package_total"))
    pn = ((new.get("price") or {}).get("package_total"))
    ao, ho = home_arrival(old)
    an, hn = home_arrival(new)
    return {"price_each": (pn - po) if isinstance(po, (int, float)) and isinstance(pn, (int, float)) else None,
            "arrive_min": round(geo.minutes_between(ao, an)) if ao and an else None,
            "arrive_is_home": bool(ho and hn),
            "walk_min": round(walk_minutes(new) - walk_minutes(old))}
