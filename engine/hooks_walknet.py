"""O7 연결 함수 (agent I): router 도보 구간을 실제 보행 네트워크(OSM)로 바꾸는 래퍼.

기존 engine 파일은 고치지 않는다(B 작업 중). 오케스트레이터가 B 완료 뒤 아래 둘 중 하나로 연결한다.

(a) 런타임 교체(코드 수정 없음): 서버 시작 시
        from engine import hooks_walknet
        hooks_walknet.install()          # router.leg_between 을 래퍼로 교체
        hooks_walknet.warm()             # (선택) 세 지역 그래프 미리 적재, 지역당 약 1초
    router 안의 호출(_Ctx.leg, assign_dispersion 등)은 모두 모듈 전역 이름
    `leg_between` 을 호출 시점에 찾으므로 교체가 그대로 적용된다. uninstall()로 원복.
(b) 코드 통합: router.leg_between 의 walk 결과를 `walk_leg(area, a, b)`(None 이면 기존 값 유지)로 바꾼다.

새 API: `POST /api/route` 는 `route(body)` 를 그대로 돌려주면 된다(그래프가 없으면 직선 근사 + "fallback": true).

대체 동작: 그래프 파일이 없거나(walknet.WalknetUnavailable) 경로 탐색이 실패하면 기존 직선 근사 결과를
그대로 돌려준다(도보 구간에는 "routed": False 표시). 환경변수 NCHALO_WALKNET_DISABLE=1 로 강제로 끌 수 있다.
"""
from __future__ import annotations

import math
import threading
from collections import OrderedDict

from . import data, extroute, geo, localwalk, walknet

_lock = threading.Lock()
_ORIG: dict = {}
_leg_cache: OrderedDict = OrderedDict()
_LEG_CACHE_MAX = 4096


def _router():
    from . import router
    return router


def _orig(name: str):
    """설치 전 원래 함수(설치하지 않았으면 현재 모듈 속성)."""
    fn = _ORIG.get(name)
    if fn is not None:
        return fn
    fn = getattr(_router(), name)
    if fn is leg_between:          # 설치 기록 없이 교체된 경우(재귀 방지)
        raise RuntimeError(f"hooks_walknet: 원래 {name} 를 찾을 수 없습니다")
    return fn


def available(area: str) -> bool:
    return walknet.available(area)


def warm(areas: list[str] | None = None) -> dict:
    """그래프를 미리 적재한다. -> {area: True|False}"""
    out = {}
    for a in areas or [x["id"] for x in data.areas()]:
        out[a] = walknet.available(a)
    return out


# =========================================================================== 도보 구간
PICK_PAD_DEG = 0.004   # 지역 핵심 범위(bbox) 밖 약 400m 까지는 그 지역 그래프로 본다


def pick_area(area: str, la, lb) -> str:
    """두 점을 함께 담는 보행 그래프 지역(12-19).

    지역 그래프는 핵심 범위 둘레만 담는다(마포 그래프는 한강 남쪽 당산·양평동이 없다). 코스 지역 그래프로만 길을 찾으면
    여의도 → 선유도역처럼 다른 지역에 걸친 구간이 강을 두 번 건너는 터무니없는 길이 된다(마포대교로 북쪽 → 양화대교로 남쪽).
    요청 지역이 두 점을 다 담으면 그대로, 아니면 두 점을 다 담는 다른 핵심 지역, 없으면 요청 지역 그대로.
    """
    def inside(x: str) -> bool:
        try:
            b = walknet._net(x).meta.get("bbox")
        except (walknet.WalknetUnavailable, ValueError, KeyError):
            return False
        if not b or len(b) != 4:
            return False
        return all(b[0] - PICK_PAD_DEG <= p[0] <= b[1] + PICK_PAD_DEG and b[2] - PICK_PAD_DEG <= p[1] <= b[3] + PICK_PAD_DEG
                   for p in (la, lb))
    if not area or str(area).startswith("g_") or area == "auto":
        return area
    if inside(area):
        return area
    for x in data.areas():
        if x["id"] != area and inside(x["id"]):
            return x["id"]
    return area


def walk_leg(area: str, a, b, mode: str = "walk") -> dict | None:
    """router 도보 구간 형식 {"mode":"walk","minutes","distance_km","line",...}. 그래프가 없거나 실패하면 None.

    출발점별 Dijkstra 트리를 캐시해(walknet.route_many) 라우터가 같은 출발점에서 여러 후보를 평가할 때 빠르다.
    """
    la, lb = geo.latlng(a), geo.latlng(b)
    area = pick_area(area, la, lb)
    try:
        net = walknet._net(area)
    except (walknet.WalknetUnavailable, ValueError, KeyError):
        return None
    key = (net.cache_token, mode, la, lb)
    with _lock:
        hit = _leg_cache.get(key)
        if hit is not None:
            _leg_cache.move_to_end(key)
            return dict(hit)
    try:
        r = walknet.route_many(area, la, [lb], mode=mode)[0]
    except (walknet.WalknetUnavailable, ValueError, KeyError):
        r = None
    if r is None:
        return None
    km = float(r["distance_km"])
    minutes = float(math.ceil(km / geo.WALK_KMH * 60.0))
    leg = {"mode": "walk", "minutes": minutes, "distance_km": round(km, 2), "line": r["line"],
           "routed": True, "lit_ratio": r["lit_ratio"], "straight_km": r["straight_km"], "source": "osm"}
    with _lock:
        _leg_cache[key] = leg
        while len(_leg_cache) > _LEG_CACHE_MAX:
            _leg_cache.popitem(last=False)
    return dict(leg)


def leg_between(area: str, a, b, mode_hint: str | None = None) -> dict:
    """router.leg_between 대체: 이동 수단 결정(도보/따릉이/버스)은 기존 규칙 그대로, 도보 구간만 실제 경로로."""
    base = _orig("leg_between")(area, a, b, mode_hint)
    if base.get("mode") != "walk":
        return base
    r = walk_leg(area, a, b)
    if r is None:
        out = dict(base)
        out["routed"] = False
        return out
    return r



# =========================================================================== POST /api/route
# =========================================================================== 도보 30분 초과 -> 대중교통 제안
TRANSIT_SUGGEST_MIN = 30.0      # 걸어서 이만큼(분)을 넘는 구간에는 대중교통을 권한다
TRANSIT_STATION_KM = 1.5        # 출발·도착 지점에서 이 직선거리 안의 역만 쓴다
SUBWAY_KMH = 30.0               # 지하철 평균 표정 속도(정차 포함, 가정). router 의 택시·귀가 추정(30km/h)과 같은 자리
SUBWAY_WAIT_MIN = 5.0           # 승차 대기(가정)
SUBWAY_TRANSFER_MIN = 10.0      # 두 역이 같은 노선이 아니면 환승 한 번을 더한다(가정)
BUS_KMH, BUS_FIXED_MIN = 18.0, 8.0  # router.leg_between 의 버스 구간 추정과 같은 값


def transit_hint(area: str, a, b, walk_minutes: float) -> dict | None:
    """걸어서 walk_minutes 가 30분을 넘으면 대중교통 제안, 아니면 None.

    역은 data/transit.json 의 실제 지하철역(좌표·노선)만 쓴다. 시각표가 없어 소요 시간은 추정이다:
    역까지 걷기 + 대기 5분 + (두 역 직선거리 x 1.3 / 30km/h) + 역에서 걷기(노선이 다르면 환승 10분 가정). 추정이 걸어가는 시간보다 짧을 때만 역을 보인다.
    두 점 근처에 역이 없으면 router 의 버스 추정(직선 x 1.3 / 18km/h + 8분)으로 역 이름 없이 분만 낸다. 항상 estimated: True.
    """
    if not walk_minutes or walk_minutes <= TRANSIT_SUGGEST_MIN:
        return None
    la, lb = geo.latlng(a), geo.latlng(b)
    base = {"mode": "transit", "recommended": True, "threshold_min": int(TRANSIT_SUGGEST_MIN),
            "walk_min": int(math.ceil(walk_minutes)), "estimated": True}
    try:
        stations = data.subway()
    except Exception:  # noqa: BLE001  역 데이터가 없어도 /api/route 는 계속 답한다
        stations = []

    def nearest(p):
        c = [(geo.dist_km(p, s), s) for s in stations if s.get("lat") is not None and s.get("lng") is not None]
        c = [x for x in c if x[0] <= TRANSIT_STATION_KM]
        return min(c, key=lambda x: x[0]) if c else None

    sa, sb = nearest(la), nearest(lb)
    if sa and sb and sa[1].get("name") != sb[1].get("name"):
        w1 = geo.walk_minutes(la, sa[1])
        w2 = geo.walk_minutes(lb, sb[1])
        ride = geo.walk_km(sa[1], sb[1]) / SUBWAY_KMH * 60.0
        transfer = not (set(map(str, sa[1].get("lines") or [])) & set(map(str, sb[1].get("lines") or [])))
        total = int(math.ceil(w1 + SUBWAY_WAIT_MIN + ride + w2 + (SUBWAY_TRANSFER_MIN if transfer else 0.0)))
        if total < walk_minutes:
            def st(row, w):
                return {"name": row.get("name"), "lines": row.get("lines") or [], "lat": row.get("lat"),
                        "lng": row.get("lng"), "walk_min": int(math.ceil(w))}
            return {**base, "minutes": total, "from_station": st(sa[1], w1), "to_station": st(sb[1], w2),
                    "transfer": transfer,
                    "basis": "지하철역은 실제 위치, 소요 시간은 시각표 없이 추정(역까지 걷기+대기 5분+역 간 직선x1.3÷30km/h+걷기"
                             + ("+환승 10분 가정)" if transfer else ")")}
    km = geo.walk_km(la, lb)
    bus = int(math.ceil(km / BUS_KMH * 60.0 + BUS_FIXED_MIN))
    if bus >= walk_minutes:
        return None
    return {**base, "minutes": bus, "from_station": None, "to_station": None,
            "basis": "가까운 지하철역을 찾지 못해 버스 추정(직선x1.3÷18km/h+8분)으로 낸 값"}


def _with_transit(area: str, la, lb, mode: str, r: dict) -> dict:
    t = transit_hint(area, la, lb, float(r.get("minutes") or 0))
    if t:
        r["transit"] = t
    return r


def _car_route(area: str, la, lb) -> dict:
    ext = extroute.car_route(la, lb)
    base = {"area": area, "mode": "car", "lit_ratio": None, "straight_km": round(geo.dist_km(la, lb), 3)}
    if ext:
        return {**base, "line": ext["line"], "distance_km": ext["distance_km"], "minutes": ext["minutes"],
                "approximate": False, "fallback": False, "geometry": "osm", "source": ext["source"],
                "attribution": ext["attribution"]}
    km = geo.dist_km(la, lb) * 1.3
    return {**base, "line": [[la[0], la[1]], [lb[0], lb[1]]], "distance_km": round(km, 3),
            "minutes": round(km / extroute.CAR_KMH * 60.0, 1), "approximate": True, "fallback": True,
            "note": "도로 경로를 받지 못해 직선거리 × 1.3 으로 근사했습니다"}


def route(req: dict) -> dict:
    """POST /api/route 본문 {"area","a"|"from":{lat,lng},"b"|"to":{lat,lng},"mode":"walk|night_safe|car"}(car=택시 도로 경로, taxi 도 받는다).

    그래프가 있으면 walknet.shortest_path + "fallback": False, 없으면 직선 × 1.3 근사 + "fallback": True.
    잘못된 입력은 ValueError(서버에서 400으로).
    """
    req = req or {}
    area = req.get("area") or "jamsil"
    a = req.get("a") or req.get("from")
    b = req.get("b") or req.get("to")
    if a is None or b is None:
        raise ValueError("a(from)와 b(to) 좌표가 필요합니다")
    try:
        la, lb = geo.latlng(a), geo.latlng(b)
    except (KeyError, TypeError, ValueError, IndexError):
        raise ValueError("좌표 형식은 {\"lat\":..,\"lng\":..} 또는 [lat, lng] 입니다") from None
    mode = req.get("mode") or "walk"
    if mode == "taxi":
        mode = "car"
    if mode == "car":                      # 택시·자동차 구간: 보행 그래프와 무관하게 도로 라우터(#404)
        return _car_route(area, la, lb)
    if mode not in walknet.PUBLIC_MODES:
        raise ValueError(f"mode 는 {', '.join(walknet.PUBLIC_MODES + ('car',))} 중 하나")
    # 임시 지역(g_…)·"auto"·모르는 지역은 오류 대신 두 점이 속한 핵심 지역 그래프로(없으면 외부 라우터로) 길을 찾는다(#377)
    try:
        data.area(area)
        known = True
    except KeyError:
        if not (area == "auto" or area.startswith("g_")):
            raise
        known = False
    reason = "알 수 없는 지역"
    local = []
    if area.startswith("g_"):                    # 임시 지역: 받아 둔 로컬 보행망(없으면 _net 이 백그라운드 빌드를 예약한다)
        local = [area]
        # 이 지역 보행망을 아직 못 받았으면(Overpass 실패 등) 두 점을 모두 담는 이웃 임시 지역 보행망을 쓴다(#710).
        # 없으면 외부 라우터에 기대는데, 그것마저 실패하면 직선 근사가 나간다.
        near = localwalk.find_ready(la, lb)
        if near and near != area:
            local.append(near)
    elif area != "auto" and known:               # 핵심 지역 밖 두 점(예: 잠실 예약의 종로 구간)도 받아 둔 로컬 보행망이 있으면 그것으로
        near = localwalk.find_ready(la, lb)
        if near:
            local = [near]
    elif area == "auto":                         # 두 점이 모두 들어가는 로컬 보행망이 있으면 그것, 없으면 중간 지점 둘레로 예약
        got = localwalk.find_ready(la, lb)
        if got:
            local = [got]
        elif localwalk.bbox_of(localwalk.temp_id((la[0] + lb[0]) / 2, (la[1] + lb[1]) / 2)):
            localwalk.request_build(localwalk.temp_id((la[0] + lb[0]) / 2, (la[1] + lb[1]) / 2))
    first = pick_area(area, la, lb) if known else area   # 두 점을 함께 담는 지역 그래프부터(강 두 번 건너기 방지)
    cores = ([first] if known else []) + [x["id"] for x in data.areas() if x["id"] != first]
    best = None
    for cand in dict.fromkeys(local + cores if area.startswith("g_") else cores + local):
        try:
            r = walknet.shortest_path(cand, la, lb, mode)
            r["fallback"] = False
            if cand.startswith("g_"):
                r["source"] = "osm-local"
            # 터무니없는 우회(직선의 3배 넘고 1km 넘게 더 걷기)면 다른 그래프도 보고 가장 짧은 길을 쓴다(12-19)
            st = geo.dist_km(la, lb)
            if float(r["distance_km"]) > max(3.0 * st, st + 1.0):
                if best is None or float(r["distance_km"]) < float(best[1]["distance_km"]):
                    best = (cand, r)
                continue
            return _with_transit(cand, la, lb, mode, r)
        except (walknet.WalknetUnavailable, ValueError) as e:     # 그래프 없음 · 그래프에서 너무 먼 점 · 길 없음
            if cand in (area, first):
                reason = str(e)
    if best is not None:
        return _with_transit(best[0], la, lb, mode, best[1])
    # 보행 그래프가 없는 곳: 외부 도보 라우터, 그것도 안 되면 직선 × 1.3 근사
    ext = extroute.foot_route(la, lb)
    if ext:
        return _with_transit(area, la, lb, mode, {
            "area": area, "mode": mode, "line": ext["line"], "distance_km": ext["distance_km"],
            "minutes": ext["minutes"], "lit_ratio": None, "straight_km": round(geo.dist_km(la, lb), 3),
            "approximate": False, "fallback": False, "geometry": "osm", "source": ext["source"],
            "attribution": ext["attribution"], "reason": reason})
    km = geo.walk_km(la, lb)
    per_km = 60.0 / geo.WALK_KMH
    return _with_transit(area, la, lb, mode, {
        "area": area, "mode": mode, "line": [[la[0], la[1]], [lb[0], lb[1]]], "distance_km": round(km, 3),
        "minutes": round(km * per_km, 1), "lit_ratio": None, "straight_km": round(geo.dist_km(la, lb), 3),
        "approximate": True, "fallback": True, "reason": reason,
        "note": "보행 네트워크가 없어 직선거리 × 1.3 으로 근사했습니다"})


# =========================================================================== 설치/해제
def install(router_mod=None) -> dict:
    """router.leg_between 을 래퍼로 교체. 이미 설치돼 있으면 그대로. -> 상태 dict"""
    router_mod = router_mod or _router()
    with _lock:
        if router_mod.leg_between is not leg_between:
            _ORIG["leg_between"] = router_mod.leg_between
            router_mod.leg_between = leg_between
    return installed()


def uninstall(router_mod=None) -> dict:
    router_mod = router_mod or _router()
    with _lock:
        if router_mod.leg_between is leg_between and "leg_between" in _ORIG:
            router_mod.leg_between = _ORIG.pop("leg_between")
        _leg_cache.clear()
    return installed()


def installed() -> dict:
    return {"leg_between": _router().leg_between is leg_between,
            "graphs": {a["id"]: walknet._path(a["id"]).is_file() for a in data.areas()}}
