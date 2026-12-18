"""동선 구간 좌표를 길 따라 채운다(#302). plan_extras.apply 가 마지막에 패키지마다 부른다.

지도는 구간의 `line` 을 그린다. 이전에는 도보 구간만 OSM 보행망(walknet) 경로였고, 따릉이는
[출발, 대여소, 반납소, 도착] 4점 직선, 귀가 지하철은 [마지막 가게, 역, 집] 3점 직선이어서 지도에 건물을
가로지르는 선이 나왔다. 여기서 구간마다 아래 필드를 붙인다(모두 선택 필드, 기존 필드는 그대로).

  line      길 따라가는 좌표(소수 5자리, 약 3 m 허용 오차로 단순화). 실제 경로가 없으면 직선 그대로.
  geometry  "road"(OSM 보행망) | "transit"(ODsay 정류장 좌표) | "mixed"(둘 이상 섞임) | "straight"(직선 근사)
  line_approx  선에 직선 근사 조각이 하나라도 있으면 true. 화면은 그 조각을 점선으로 그린다.
               (기존 `approx` 는 시간·요금 근사 뜻이라 건드리지 않는다.)
  parts     구간 안 조각들 [{mode, i:[시작, 끝], approx}] — line 의 인덱스 범위(양 끝 포함), approx 는 그 조각이 직선 근사인지.
            조각이 둘 이상일 때만.

경로 출처
  - 도보: 라우터가 이미 받은 walknet 경로(routed: true). 없으면 walknet 으로 다시 시도.
  - 따릉이: 출발→대여소 도보, 대여소→반납소 walknet(walk 모드, 자전거도로·차도 포함), 반납소→도착 도보.
  - 지하철·버스: ODsay 경로(home_plan.route.sections 또는 구간 path)가 있으면 정류장 좌표, 없으면 역까지만 도보 경로이고
    나머지는 직선 근사. 택시·자차는 차도 그래프가 없어 직선 근사.
walknet 은 서버가 hooks_walknet.install() 했을 때만 쓴다(그래프 없음·비활성 → 모두 직선 근사로 표시만).
경로는 hooks_walknet.walk_leg 의 LRU 캐시(4096개)를 그대로 쓴다. 외부 서비스 호출은 없다.
"""
from __future__ import annotations

import math

ROUND = 5
TOL_M = 3.0
M_PER_DEG = math.pi / 180.0 * 6371008.8
MIN_PART_M = 8.0          # 이보다 짧은 도보 조각(대여소가 가게 바로 앞)은 따로 두지 않는다
ROAD_MODES = ("walk",)


def _pt(p) -> list[float]:
    return [round(float(p[0]), ROUND), round(float(p[1]), ROUND)]


def _ll(s: dict) -> list[float]:
    return [float(s["lat"]), float(s["lng"])]


def _dist_m(a, b) -> float:
    k = math.cos(math.radians((a[0] + b[0]) / 2.0))
    return math.hypot((a[0] - b[0]) * M_PER_DEG, (a[1] - b[1]) * M_PER_DEG * k)


def simplify(line: list, tol_m: float = TOL_M) -> list[list[float]]:
    """소수 5자리로 반올림, 연속 중복 제거, Douglas-Peucker(tol_m 미터). 양 끝점은 남긴다."""
    pts: list[list[float]] = []
    for p in line or []:
        q = _pt(p)
        if not pts or pts[-1] != q:
            pts.append(q)
    if len(pts) <= 2:
        return pts
    lat0 = math.radians(sum(p[0] for p in pts) / len(pts))
    xy = [(p[1] * M_PER_DEG * math.cos(lat0), p[0] * M_PER_DEG) for p in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = xy[i], xy[j]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        best, bk = -1.0, -1
        for k in range(i + 1, j):
            x, y = xy[k]
            if L2 == 0:
                d = math.hypot(x - x1, y - y1)
            else:
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
                d = math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
            if d > best:
                best, bk = d, k
        if bk >= 0 and best > tol_m:
            keep[bk] = True
            stack += [(i, bk), (bk, j)]
    return [p for p, k in zip(pts, keep) if k]


def _walknet_on() -> bool:
    try:
        from . import hooks_walknet, router
    except Exception:  # noqa: BLE001
        return False
    return router.leg_between is hooks_walknet.leg_between


def _road(area: str, a, b) -> list | None:
    """walknet 도보 경로 좌표(없으면 None). hooks_walknet 캐시를 쓴다."""
    from . import hooks_walknet
    try:
        r = hooks_walknet.walk_leg(area, {"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]})
    except Exception:  # noqa: BLE001 - 경로 실패는 직선 근사로
        return None
    line = (r or {}).get("line")
    if isinstance(line, list) and len(line) >= 2:
        return line
    # 그래프가 없는 곳(임시 지역·그래프 밖 좌표): 외부 보행 라우터(캐시·시간 제한 있음), 안 되면 직선 근사(#377)
    from . import extroute
    ext = extroute.foot_route(a, b)
    return ext["line"] if ext else None


def _car(a, b) -> list | None:
    """자동차 도로 경로 좌표(없으면 None). 버스 근사선용."""
    try:
        from . import extroute
        r = extroute.car_route(a, b)
    except Exception:  # noqa: BLE001
        return None
    line = (r or {}).get("line")
    return line if isinstance(line, list) and len(line) > 2 else None


def _piece(mode: str, line: list | None, a, b, approx: bool | None = None) -> dict:
    if line and len(line) >= 2:
        return {"mode": mode, "line": simplify(line), "approx": bool(approx)}
    return {"mode": mode, "line": [_pt(a), _pt(b)], "approx": True}


def _walk_piece(area: str, a, b, road: bool) -> dict | None:
    if _dist_m(a, b) < MIN_PART_M:
        return None
    return _piece("walk", _road(area, a, b) if road else None, a, b)


DENSE_GAP_M = 250.0      # 버스 노선 점 사이가 이보다 멀면 도로를 따라 메운다
DENSE_DETOUR = 1.6       # 메운 길이 직선의 이 배(+300m)를 넘으면 버리고 직선 그대로


def densify_bus(area: str, pts: list) -> list:
    """카카오 버스 노선 좌표는 20km 노선도 점 7~8개뿐이라 점 사이가 직선으로 보였다(12-19, 실제 응답 fixture 로 확인).
    점 사이가 DENSE_GAP_M 보다 멀면 보행망 도로 모양으로 메운다(그래프 밖·크게 돌아가면 그 조각만 직선 그대로). 외부 호출 없음."""
    if not isinstance(pts, list) or len(pts) < 2:
        return pts
    from . import hooks_walknet
    out = [list(pts[0])]
    for a, b in zip(pts, pts[1:]):
        d = _dist_m(a, b)
        seg = None
        if d > DENSE_GAP_M:
            try:
                r = hooks_walknet.walk_leg(area, {"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]})
            except Exception:  # noqa: BLE001
                r = None
            line = (r or {}).get("line")
            if isinstance(line, list) and len(line) > 2 and (r.get("distance_km") or 0) * 1000.0 <= d * DENSE_DETOUR + 300.0:
                seg = [list(x) for x in line[1:-1]]
        if seg:
            out += seg
        out.append(list(b))
    return out


BUS_VIA_DETOUR = 1.5      # 도로로 이은 길이가 노선 좌표를 이은 길이(또는 구간 거리)의 이 배(+500m)를 넘으면 버린다
BUS_TWO_POINT_DETOUR = 2.0


def _len_m(pts: list) -> float:
    return sum(_dist_m(a, b) for a, b in zip(pts, pts[1:]))


_bus_line = None          # 서버가 꽂는다(server/bus_route_path, 서울 노선 실제 좌표): fn(버스 번호, [[lat,lng],…]) → 좌표 | None


def set_bus_line(fn=None) -> None:
    global _bus_line
    _bus_line = fn


def shape_bus(area: str, pts: list, dist_m: float | None = None, road: bool = True, bus_no: str | None = None) -> list:
    """버스 노선 좌표 → 도로를 따라가는 선(12-19 사용자 신고: 버스만 직선).

    카카오 버스 path 는 20km 노선도 점 7~8개, 서울시 환승경로는 탄 곳·내린 곳 두 점뿐이라 지도에 직선으로 보였다.
    0) 서버가 서울 노선 좌표(15000193 getRoutePath)를 꽂았고 버스 번호가 있으면 그 노선의 탄 곳~내린 곳.
    1) 노선 좌표를 차례로 지나는 자동차 도로 경로(extroute.car_via, OSRM 한 번·24시간 캐시) — 버스가 실제로 다니는 차도를 따른다.
       길이가 노선 좌표 길이(또는 응답의 구간 거리)보다 크게 길면(맞은편 차로로 붙어 돈 경우) 버린다.
    2) 안 되면 보행망 안에서 점 사이를 메운다(densify_bus, #875).
    3) 그래도 안 되면 받은 좌표 그대로."""
    if not isinstance(pts, list) or len(pts) < 2:
        return pts
    if bus_no and _bus_line is not None:            # 0) 서울 버스 노선 실제 좌표(탄 곳~내린 곳)
        try:
            real = _bus_line(bus_no, pts)
        except Exception:  # noqa: BLE001
            real = None
        if isinstance(real, list) and len(real) > 2:
            return simplify(real, TOL_M)
    try:
        from . import extroute
        r = extroute.car_via(pts)
    except Exception:  # noqa: BLE001 - 외부 경로 실패는 다음 방법으로
        r = None
    line = (r or {}).get("line")
    if isinstance(line, list) and len(line) > len(pts):
        ref = max(_len_m(pts), float(dist_m or 0))
        loose = len(pts) == 2                      # 두 점뿐(서울시 환승경로): 노선을 모르니 가장 빠른 차도로 이은 근사, 더 너그럽게
        if _len_m(line) <= ref * (BUS_TWO_POINT_DETOUR if loose else BUS_VIA_DETOUR) + 500.0:
            return simplify(line, TOL_M)
    pair = _pairwise_car(pts)                       # 경유점 한 번이 맞은편 차로로 붙어 크게 돌면: 점 사이마다 따로(각각 확인)
    if pair:
        return simplify(pair, TOL_M)
    return densify_bus(area, pts) if road else pts


PAIR_DETOUR = 1.6


def _pairwise_car(pts: list) -> list | None:
    """노선 점 사이마다 자동차 도로 경로. 크게 도는 조각은 그 조각만 직선. 하나도 못 받으면 None."""
    from concurrent.futures import ThreadPoolExecutor
    from . import extroute

    def one(ab):
        a, b = ab
        d = _dist_m(a, b)
        if d < DENSE_GAP_M:
            return None
        try:
            r = extroute.car_route(a, b)
        except Exception:  # noqa: BLE001
            return None
        line = (r or {}).get("line")
        if isinstance(line, list) and len(line) > 2 and _len_m(line) <= d * PAIR_DETOUR + 300.0:
            return [list(x) for x in line[1:-1]]
        return None
    pairs = list(zip(pts, pts[1:]))
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(pairs)))) as pool:
        segs = list(pool.map(one, pairs))
    if not any(segs):
        return None
    out = [list(pts[0])]
    for (_a, b), seg in zip(pairs, segs):
        out += seg or []
        out.append(list(b))
    return out


def _shape_sec(area: str, sec: dict, road: bool) -> None:
    if sec.get("mode") == "bus" and isinstance(sec.get("path"), list) and len(sec["path"]) >= 2 and not sec.get("dense"):
        try:
            no = sec.get("bus_no") or (sec.get("lines") or [None])[0] or sec.get("line")
            sec["path"] = shape_bus(area, sec["path"], sec.get("distance_m"), road, no)
            sec["dense"] = True
        except Exception:  # noqa: BLE001
            pass


def _shape_buses(pkg: dict, road: bool) -> None:
    """귀갓길 sections·귀가 선택지 sections·가게 사이 버스 path 를 도로 모양으로. 코스 상세·길 안내·AI 답 지도가 같이 쓴다."""
    area = pkg.get("area") or "jamsil"
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan") or {}
    for sec in ((hp.get("route") or {}).get("sections") or []):
        _shape_sec(area, sec, road)
    for opt in hp.get("home_options") or []:
        for sec in (opt or {}).get("sections") or []:
            _shape_sec(area, sec, road)
    for lg in pkg.get("legs") or []:
        if lg.get("mode") == "bus" and lg.get("routed") and isinstance(lg.get("path"), list) and len(lg["path"]) >= 4 and not lg.get("dense"):
            try:
                rides = [x for x in lg.get("segments") or [] if x.get("mode") in ("bus", "subway")]
                no = rides[0].get("line") if len(rides) == 1 and rides[0].get("mode") == "bus" else None
                lg["path"] = lg["path"][:1] + shape_bus(area, lg["path"][1:-1], None, road, no) + lg["path"][-1:]
                lg["dense"] = True
            except Exception:  # noqa: BLE001
                pass


def _ride_path(pkg: dict, lg: dict, b: dict) -> list | None:
    """대중교통 탈것 좌표: 귀가면 home_plan.route.sections(#297), 아니면 구간 path(transit_route._summary)."""
    if b.get("kind") == "home":
        hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan") or {}
        secs = (hp.get("route") or {}).get("sections") or []
        pts = [p for s in secs if s.get("mode") in ("subway", "bus") for p in (s.get("path") or [])]   # 버스 구간 path 는 apply 에서 먼저 메운다
        if len(pts) >= 2:
            return pts
    # 대중교통 길찾기로 받은 구간(카카오·서울시·자체·ODsay)이면 노선 좌표를 쓴다. 예전에는 ODsay 만 받아서
    # 카카오가 1순위가 된 뒤(#565) 가게 사이 버스 구간이 노선을 받고도 직선으로 그려졌다(12-19).
    if lg.get("routed") and isinstance(lg.get("path"), list) and len(lg["path"]) >= 4:
        return lg["path"][1:-1]                      # _summary 가 앞뒤에 붙인 출발·도착점은 뺀다
    return None


def _pieces(pkg: dict, lg: dict, a: dict, b: dict, road: bool) -> list[dict]:
    area = pkg.get("area") or "jamsil"
    mode = lg.get("mode")
    line = lg.get("line") if isinstance(lg.get("line"), list) else []
    pa, pb = _ll(a), _ll(b)
    if mode in ROAD_MODES:
        if lg.get("routed"):
            return [_piece(mode, line, pa, pb, approx=len(line) <= 2 or lg.get("routed") is False)]
        return [_piece(mode, _road(area, pa, pb) if road else None, pa, pb)]
    if mode == "bike" and len(line) == 4:
        da, db = line[1], line[2]
        out = [_walk_piece(area, pa, da, road),
               _piece("bike", _road(area, da, db) if road else None, da, db),
               _walk_piece(area, db, pb, road)]
        return [x for x in out if x]
    if mode in ("subway", "bus"):
        ride = _ride_path(pkg, lg, b)
        if ride:
            return [x for x in (_walk_piece(area, pa, ride[0], road),
                                {"mode": mode, "line": simplify(ride, 1.0), "approx": False, "transit": True},
                                _walk_piece(area, ride[-1], pb, road)) if x]
        if mode == "subway" and len(line) == 3:      # [마지막 가게, 역, 집]: 역까지는 도보 경로, 그 뒤는 직선
            return [x for x in (_walk_piece(area, pa, line[1], road), _piece(mode, None, line[1], pb)) if x]
        if mode == "bus":                            # 노선을 못 받은 버스(12-19): 직선 대신 차도(없으면 보행망)를 따라 그린 근사선(근사 표시는 그대로)
            shape = _car(pa, pb) or (_road(area, pa, pb) if road else None)
            if shape and len(shape) > 2:
                return [_piece(mode, shape, pa, pb, approx=True)]
    return [_piece(mode, None, pa, pb)]              # 택시·자차·버스 근사: 차도 그래프가 없어 직선


def _join(pieces: list[dict]) -> tuple[list, list[dict]]:
    line: list = []
    parts = []
    for p in pieces:
        pts = p["line"]
        if line and pts and line[-1] == pts[0]:
            pts = pts[1:]
        start = max(0, len(line) - 1) if line else 0
        line += pts
        parts.append({"mode": p["mode"], "i": [start, len(line) - 1], "approx": p["approx"]})
    return line, parts


def apply(pkg: dict, road: bool | None = None) -> dict:
    """패키지의 구간마다 line·geometry·line_approx(·parts)를 채운다. 패키지를 제자리에서 고치고 돌려준다."""
    if road is None:
        road = _walknet_on()
    _shape_buses(pkg, road)
    stops = pkg.get("stops") or []
    by = {s.get("order"): s for s in stops}
    for lg in pkg.get("legs") or []:
        a, b = by.get(lg.get("from")), by.get(lg.get("to"))
        if not a or not b or not all(isinstance(s.get(k), (int, float)) for s in (a, b) for k in ("lat", "lng")):
            continue
        try:
            pieces = _pieces(pkg, lg, a, b, road)
        except Exception:  # noqa: BLE001 - 좌표 보강 실패로 동선을 잃지 않는다
            continue
        if not pieces:
            continue
        line, parts = _join(pieces)
        kinds = {("transit" if p.get("transit") else "straight" if p["approx"] else "road") for p in pieces}
        lg["line"] = line
        lg["line_approx"] = any(p["approx"] for p in pieces)
        lg["geometry"] = kinds.pop() if len(kinds) == 1 else "mixed"
        if len(parts) > 1:
            lg["parts"] = parts
        else:
            lg.pop("parts", None)
    return pkg
