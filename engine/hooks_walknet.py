"""O7 연결 함수 (agent I): router 도보 구간과 running.run_course 경로를 실제 보행 네트워크(OSM)로 바꾸는 래퍼.

기존 engine 파일은 고치지 않는다(B 작업 중). 오케스트레이터가 B 완료 뒤 아래 둘 중 하나로 연결한다.

(a) 런타임 교체(코드 수정 없음): 서버 시작 시
        from engine import hooks_walknet
        hooks_walknet.install()          # router.leg_between, running.run_course 를 래퍼로 교체
        hooks_walknet.warm()             # (선택) 세 지역 그래프 미리 적재, 지역당 약 1초
    router 안의 호출(_Ctx.leg, _running_route, assign_dispersion 등)은 모두 모듈 전역 이름
    `leg_between`·`running.run_course` 를 호출 시점에 찾으므로 교체가 그대로 적용된다. uninstall()로 원복.
(b) 코드 통합: router.leg_between 의 walk 결과를 `walk_leg(area, a, b)`(None 이면 기존 값 유지)로 바꾸고,
    running.run_course 반환 직전에 `apply_real_course(area, start, result, ...)` 를 부른다.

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
# running.run_course 안내 문구 중 근사 그래프 기준이라 실제 경로와 맞지 않게 되는 것(앞부분으로 판별)
STALE_NOTES = ("도로망 없이", "지나는 산책로", "출발점에서 코스 시작점까지")
LIT_NOTE = "가로등 밝은 구간"


def _router():
    from . import router
    return router


def _running():
    from . import running
    return running


def _orig(name: str):
    """설치 전 원래 함수(설치하지 않았으면 현재 모듈 속성)."""
    fn = _ORIG.get(name)
    if fn is not None:
        return fn
    mod = _router() if name == "leg_between" else _running()
    fn = getattr(mod, name)
    if fn is leg_between or fn is run_course:          # 설치 기록 없이 교체된 경우(재귀 방지)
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
def walk_leg(area: str, a, b, mode: str = "walk") -> dict | None:
    """router 도보 구간 형식 {"mode":"walk","minutes","distance_km","line",...}. 그래프가 없거나 실패하면 None.

    출발점별 Dijkstra 트리를 캐시해(walknet.route_many) 라우터가 같은 출발점에서 여러 후보를 평가할 때 빠르다.
    """
    la, lb = geo.latlng(a), geo.latlng(b)
    key = (area, mode, round(la[0], 5), round(la[1], 5), round(lb[0], 5), round(lb[1], 5))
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
    minutes = float(math.ceil(km / geo.WALK_KMH * 60.0)) if mode != "run" else float(math.ceil(r["minutes"]))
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



# =========================================================================== 러닝 코스
def _avoid_points(area: str, crowd_avoided: list) -> list[dict]:
    names = {str(c.get("name")) for c in crowd_avoided or [] if c.get("name")}
    if not names:
        return []
    out = []
    for p in data.places(area):
        if str(p.get("name")) in names:
            out.append({"lat": float(p["lat"]), "lng": float(p["lng"]), "radius_km": 0.3, "weight": 0.8})
    return out


def _near_line(items: list, line: list, r_km: float, cap: int = 40) -> list:
    sub = line[:: max(1, len(line) // 160)] + [line[-1]]
    out = []
    for x in items:
        if geo.point_line_km(x, sub) <= r_km:
            out.append(x)
            if len(out) >= cap:
                break
    return out


def _prefer_for(when) -> str:
    if when is None:
        return "lit"
    try:
        h = geo.parse_iso(when).hour
    except (TypeError, ValueError):
        return "lit"
    return "park" if 6 <= h < 18 else "lit"


def apply_real_course(area: str, start, course: dict | None, distance_km: float = 5.0, plogging: bool = True,
                      when: str | None = None, variant: int = 0) -> dict | None:
    """running.run_course 결과(course)의 경로 관련 필드를 실제 보행 네트워크 루프로 바꾼다.

    바뀌는 필드: line, distance_km, minutes, pattern, waypoints, lit_ratio, safe_route_ratio, safety_score,
    bins_near, toilets, water, drop_points, notes(근사 안내 → OSM 안내), data_sources(+OSM), approximate=False.
    유지: course_id(플로깅 위치 검증용 COURSES 도 새 선으로 갱신), crowd_avoided, target_km, start.
    그래프가 없거나 실패하면 course 를 그대로 돌려준다(course 가 None 이면 None).
    """
    running = _running()
    try:
        loop = walknet.loop_course(area, start, distance_km, prefer=_prefer_for(when), variant=variant,
                                   avoid=_avoid_points(area, (course or {}).get("crowd_avoided")))
    except (walknet.WalknetUnavailable, ValueError, KeyError):
        return course
    out = dict(course or {})
    line = loop["line"]
    sf = data.safety(area)
    bins = _near_line(sf["bins"], line, 0.06)
    toilets = _near_line(sf["toilets"], line, 0.15)
    water = _near_line(sf["water"], line, 0.15)
    green = min(1.0, loop["park_ratio"] + loop["river_ratio"])
    notes = []
    for n in out.get("notes") or []:
        if n.startswith(STALE_NOTES):          # 근사 그래프 기준 안내(경로가 바뀌어 맞지 않음)
            continue
        if n.startswith(LIT_NOTE):
            n = (f"가로등·밝은 길 구간 {loop['lit_ratio'] * 100:.0f}% · 안심귀갓길 구간 "
                 f"{loop['safe_route_ratio'] * 100:.0f}% · 공원·수변 구간 {green * 100:.0f}%")
        notes.append(n)
    if not any(n.startswith("가로등·밝은 길") for n in notes):
        notes.insert(0, f"가로등·밝은 길 구간 {loop['lit_ratio'] * 100:.0f}% · 안심귀갓길 구간 "
                        f"{loop['safe_route_ratio'] * 100:.0f}% · 공원·수변 구간 {green * 100:.0f}%")
    if loop["streets"]:
        notes.append("주요 경유 길: " + ", ".join(s["name"] for s in loop["streets"][:3]))
    if loop["repeat_ratio"] >= 0.2:
        notes.append(f"코스의 {loop['repeat_ratio'] * 100:.0f}%는 같은 길을 되돌아옵니다.")
    if loop["start_snap_m"] > 300:
        notes.append(f"출발점에서 가장 가까운 보행로까지 {loop['start_snap_m']:.0f}m 걸어가야 해요.")
    notes.append("OpenStreetMap 실제 보행로 위 코스입니다 (© OpenStreetMap contributors, ODbL). "
                 "밝기는 가로등·도로 등급·점포 불빛으로 추정한 값이에요.")
    src = list(out.get("data_sources") or [])
    for s in loop["data_sources"]:
        if s not in src:
            src.append(s)
    cid = out.get("course_id") or ("crs-" + format(geo.stable_seed(area, start, distance_km, variant, "osm"), "08x"))
    out.update({
        "course_id": cid, "area": area, "line": line, "distance_km": loop["distance_km"],
        "target_km": loop["target_km"], "minutes": loop["minutes"], "pattern": loop["pattern"],
        "waypoints": loop["waypoints"], "safety_score": loop["safety_score"], "lit_ratio": loop["lit_ratio"],
        "safe_route_ratio": loop["safe_route_ratio"], "park_ratio": loop["park_ratio"],
        "river_ratio": loop["river_ratio"], "repeat_ratio": loop["repeat_ratio"],
        "bins_near": [{"lat": x["lat"], "lng": x["lng"]} for x in bins],
        "toilets": [{"lat": x["lat"], "lng": x["lng"], "name": x.get("name")} for x in toilets],
        "water": [{"lat": x["lat"], "lng": x["lng"]} for x in water],
        "drop_points": running.drop_points(area, line[-1], plogging=plogging),
        "notes": notes, "approximate": False, "geometry": "osm", "attribution": walknet.ATTRIBUTION,
        "data_sources": src,
    })
    out.setdefault("crowd_avoided", [])
    out.setdefault("start", {"lat": geo.latlng(start)[0], "lng": geo.latlng(start)[1]})
    with running._lock:
        running.COURSES[cid] = {"line": line, "area": area}
    return out


def run_course(area: str, start: dict, distance_km: float = 5.0, plogging: bool = True, when: str | None = None,
               variant: int = 0) -> dict:
    """running.run_course 대체(같은 시그니처·스키마). 기존 결과를 만든 뒤 경로만 실제 루프로 바꾼다."""
    orig = _orig("run_course")
    if not walknet.available(area):
        return orig(area, start, distance_km, plogging, when, variant)
    try:
        base = orig(area, start, distance_km, plogging, when, variant)
    except ValueError:
        base = None
    out = apply_real_course(area, start, base, distance_km, plogging, when, variant)
    if out is None:
        raise ValueError(f"{area} 지역 코스를 만들 수 없습니다")
    return out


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
    if mode != "run":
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
    """POST /api/route 본문 {"area","a"|"from":{lat,lng},"b"|"to":{lat,lng},"mode":"walk|run|night_safe|car"}(car=택시 도로 경로, taxi 도 받는다).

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
    elif area == "auto":                         # 두 점이 모두 들어가는 로컬 보행망이 있으면 그것, 없으면 중간 지점 둘레로 예약
        got = localwalk.find_ready(la, lb)
        if got:
            local = [got]
        elif localwalk.bbox_of(localwalk.temp_id((la[0] + lb[0]) / 2, (la[1] + lb[1]) / 2)):
            localwalk.request_build(localwalk.temp_id((la[0] + lb[0]) / 2, (la[1] + lb[1]) / 2))
    cores = ([area] if known else []) + [x["id"] for x in data.areas() if x["id"] != area]
    for cand in dict.fromkeys(local + cores if area.startswith("g_") else cores + local):
        try:
            r = walknet.shortest_path(cand, la, lb, mode)
            r["fallback"] = False
            if cand.startswith("g_"):
                r["source"] = "osm-local"
            return _with_transit(cand, la, lb, mode, r)
        except (walknet.WalknetUnavailable, ValueError) as e:     # 그래프 없음 · 그래프에서 너무 먼 점 · 길 없음
            if cand == area:
                reason = str(e)
    # 보행 그래프가 없는 곳: 외부 도보 라우터(run 은 제외), 그것도 안 되면 직선 × 1.3 근사
    ext = extroute.foot_route(la, lb) if mode != "run" else None
    if ext:
        return _with_transit(area, la, lb, mode, {
            "area": area, "mode": mode, "line": ext["line"], "distance_km": ext["distance_km"],
            "minutes": ext["minutes"], "lit_ratio": None, "straight_km": round(geo.dist_km(la, lb), 3),
            "approximate": False, "fallback": False, "geometry": "osm", "source": ext["source"],
            "attribution": ext["attribution"], "reason": reason})
    km = geo.walk_km(la, lb)
    per_km = geo.RUN_MIN_PER_KM if mode == "run" else 60.0 / geo.WALK_KMH
    return _with_transit(area, la, lb, mode, {
        "area": area, "mode": mode, "line": [[la[0], la[1]], [lb[0], lb[1]]], "distance_km": round(km, 3),
        "minutes": round(km * per_km, 1), "lit_ratio": None, "straight_km": round(geo.dist_km(la, lb), 3),
        "approximate": True, "fallback": True, "reason": reason,
        "note": "보행 네트워크가 없어 직선거리 × 1.3 으로 근사했습니다"})


# =========================================================================== 설치/해제
def install(router_mod=None, running_mod=None) -> dict:
    """router.leg_between, running.run_course 를 래퍼로 교체. 이미 설치돼 있으면 그대로. -> 상태 dict"""
    router_mod = router_mod or _router()
    running_mod = running_mod or _running()
    with _lock:
        if router_mod.leg_between is not leg_between:
            _ORIG["leg_between"] = router_mod.leg_between
            router_mod.leg_between = leg_between
        if running_mod.run_course is not run_course:
            _ORIG["run_course"] = running_mod.run_course
            running_mod.run_course = run_course
    return installed()


def uninstall(router_mod=None, running_mod=None) -> dict:
    router_mod = router_mod or _router()
    running_mod = running_mod or _running()
    with _lock:
        if router_mod.leg_between is leg_between and "leg_between" in _ORIG:
            router_mod.leg_between = _ORIG.pop("leg_between")
        if running_mod.run_course is run_course and "run_course" in _ORIG:
            running_mod.run_course = _ORIG.pop("run_course")
        _leg_cache.clear()
    return installed()


def installed() -> dict:
    return {"leg_between": _router().leg_between is leg_between, "run_course": _running().run_course is run_course,
            "graphs": {a["id"]: walknet._path(a["id"]).is_file() for a in data.areas()}}
