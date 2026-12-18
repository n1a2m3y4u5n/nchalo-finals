"""보행 네트워크(walknet)가 없는 곳의 도보 경로: 외부 보행 라우터(OSM 기반) 대체 조회(#377).

walknet 은 잠실·마포·여의도 3개 지역 그래프만 갖고 있다. 임시 지역(g_…)이나 그래프 밖 좌표는 지금까지 두 점을 잇는
직선(점선)으로 그렸다. 여기서는 FOSSGIS 의 공개 도보 라우터(OSRM, OpenStreetMap 데이터)에서 길 따라가는 좌표를 받아 온다.

  GET https://routing.openstreetmap.de/routed-foot/route/v1/foot/{lng},{lat};{lng},{lat}?overview=full&geometries=geojson

FOSSGIS 가 막히거나 느리면 같은 곳의 Valhalla 보행 라우팅(https://valhalla1.openstreetmap.de/route, costing=pedestrian)으로 한 번 더 시도한다.
택시 구간용으로 같은 서버들의 자동차 라우팅(car_route: routed-car OSRM, Valhalla costing=auto)도 있다(#404).
공개 서버라 가볍게만 쓴다.
  - 호출당 OSRM 4.5초·Valhalla 2.5초 제한, 한 번에 동시 4건까지(같은 두 점을 동시에 물으면 한 번만 묻는다),
    OSRM 은 연속 3번·Valhalla 는 연속 2번 실패하면 20초 쉰다(서버 보호, 죽은 서버가 지연을 만들지 않게).
  - 좌표를 소수 5자리로 맞춰 결과를 메모리에 캐시한다(성공 24시간, 실패 12초, 최대 2,048건). 클라이언트 재시도(4·12·30초 뒤)는 이 캐시를 거친다.
  - User-Agent 에 앱 이름과 저장소 주소를 적는다(개인 연락처 없음).
  - NCHALO_EXTROUTE_DISABLE=1 이면 아예 부르지 않는다(테스트는 기본으로 끈다).
어느 경우든 실패하면 None 을 돌려주고, 부르는 쪽이 직선 근사로 이어 간다. 테스트는 `_http_get` 을 바꿔 끼운다.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict

log = logging.getLogger("nchalo.engine")

URL = "https://routing.openstreetmap.de/routed-foot/route/v1/foot"
CAR_URL = "https://routing.openstreetmap.de/routed-car/route/v1/driving"
VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
USER_AGENT = "nchalo-finals/1.0 (post-concert night walking route fallback; https://github.com/n1a2m3y4u5n/nchalo-finals)"
ATTRIBUTION = "경로: OpenStreetMap contributors (ODbL), routing.openstreetmap.de · valhalla1.openstreetmap.de"
TIMEOUT_S = 4.5               # OSRM 호출당 제한(공개 서버가 가끔 3초를 넘긴다)
VALHALLA_TIMEOUT_S = 2.5      # 보조 서버: 우리 IP 에서 타임아웃이 잦아 오래 붙들지 않는다
OK_TTL_S = 24 * 3600
FAIL_TTL_S = 12               # 클라이언트 재시도(4·12·30초 뒤)가 같은 실패 기록에 계속 막히지 않을 만큼만
CACHE_MAX = 2048
MAX_CONCURRENT = 4
BREAK_AFTER = 3
BREAK_AFTER_BY = {"valhalla": 2}   # 보조 서버는 두 번 실패하면 바로 쉰다
BREAK_S = 20.0                 # 쉬는 시간: 클라이언트 재시도(4·12·30초 뒤, 누적 4·16·46초)가 쉬는 동안에만 몰려 실패하지 않을 만큼 짧게
MAX_KM = 6.0                  # 이보다 먼 두 점은 걸어갈 구간이 아니다(대중교통 구간)
CAR_MAX_KM = 60.0             # 택시(자동차) 구간은 더 멀어도 된다
CAR_KMH = 28.0                # 서울 밤 택시 평균 속도 가정(서버가 시간을 안 줄 때)

_lock = threading.Lock()
_cache: OrderedDict = OrderedDict()      # key -> (expires, result|None)
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)
_inflight: dict = {}         # key -> Event (같은 두 점을 동시에 묻는 호출을 하나로 모은다)
_fails: dict = {}            # 백엔드 이름 -> 연속 실패 횟수
_broken_until: dict = {}     # 백엔드 이름 -> 쉬는 시각(monotonic)


def disabled() -> bool:
    return os.environ.get("NCHALO_EXTROUTE_DISABLE", "").strip().lower() not in ("", "0", "false", "no")


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _inflight.clear()
        _fails.clear()
        _broken_until.clear()


def _http_get(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 https 주소
        return json.loads(resp.read().decode("utf-8"))


def _dist_km(a, b) -> float:
    k = math.cos(math.radians((a[0] + b[0]) / 2.0))
    return math.hypot((a[0] - b[0]) * 111.195, (a[1] - b[1]) * 111.195 * k)


def _finish(line: list, km: float, la, lb, source: str, minutes: float | None = None) -> dict | None:
    line = [p for p in line if len(p) == 2]
    if len(line) < 2:
        return None
    # 라우터는 두 점을 가까운 길로 붙이므로 양 끝은 실제 가게·출구 자리로 잇는다
    first, last = [round(la[0], 5), round(la[1], 5)], [round(lb[0], 5), round(lb[1], 5)]
    if line[0] != first:
        line.insert(0, first)
    if line[-1] != last:
        line.append(last)
    if km <= 0:
        km = sum(_dist_km(p, q) for p, q in zip(line, line[1:]))
    if minutes is None:
        minutes = km / (CAR_KMH if "car" in source else 4.5) * 60.0
    return {"line": line, "distance_km": round(km, 3), "minutes": round(minutes, 1),
            "source": source, "attribution": ATTRIBUTION}


def _parse(doc: dict, la, lb, source: str = "osm-foot") -> dict | None:
    """OSRM 응답."""
    routes = doc.get("routes") if isinstance(doc, dict) else None
    if doc.get("code") != "Ok" or not routes:
        return None
    r = routes[0]
    coords = ((r.get("geometry") or {}).get("coordinates")) or []
    line = [[round(float(c[1]), 5), round(float(c[0]), 5)] for c in coords if isinstance(c, (list, tuple)) and len(c) >= 2]
    minutes = float(r["duration"]) / 60.0 if "car" in source and r.get("duration") else None
    return _finish(line, float(r.get("distance") or 0.0) / 1000.0, la, lb, source, minutes)


def _decode6(shape: str) -> list[list[float]]:
    """Valhalla 폴리라인(소수 6자리) -> [[lat,lng],..]."""
    out, i, lat, lng = [], 0, 0, 0
    while i < len(shape):
        vals = []
        for _ in range(2):
            shift = result = 0
            while True:
                b = ord(shape[i]) - 63
                i += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(result >> 1) if result & 1 else result >> 1)
        lat += vals[0]
        lng += vals[1]
        out.append([round(lat / 1e6, 5), round(lng / 1e6, 5)])
    return out


def _parse_valhalla(doc: dict, la, lb, source: str = "osm-valhalla") -> dict | None:
    trip = doc.get("trip") if isinstance(doc, dict) else None
    legs = (trip or {}).get("legs") or []
    if not legs or not isinstance(legs[0].get("shape"), str):
        return None
    summ = trip.get("summary") or {}
    minutes = float(summ["time"]) / 60.0 if "car" in source and summ.get("time") else None
    return _finish(_decode6(legs[0]["shape"]), float(summ.get("length") or 0.0), la, lb, source, minutes)


def _osrm_url(la, lb) -> str:
    return f"{URL}/{la[1]:.6f},{la[0]:.6f};{lb[1]:.6f},{lb[0]:.6f}?overview=full&geometries=geojson&steps=false"


def _osrm_car_url(la, lb) -> str:
    return f"{CAR_URL}/{la[1]:.6f},{la[0]:.6f};{lb[1]:.6f},{lb[0]:.6f}?overview=full&geometries=geojson&steps=false"


def _valhalla_url(la, lb, costing: str = "pedestrian") -> str:
    q = {"locations": [{"lat": round(la[0], 6), "lon": round(la[1], 6)}, {"lat": round(lb[0], 6), "lon": round(lb[1], 6)}],
         "costing": costing, "directions_options": {"narrative": False}}
    return f"{VALHALLA_URL}?{urllib.parse.urlencode({'json': json.dumps(q, separators=(',', ':'))})}"


def _valhalla_car_url(la, lb) -> str:
    return _valhalla_url(la, lb, "auto")


def _parse_car(doc, la, lb):
    return _parse(doc, la, lb, "osm-car")


def _parse_valhalla_car(doc, la, lb):
    return _parse_valhalla(doc, la, lb, "osm-valhalla-car")


# (서버 이름, 주소 만들기, 응답 해석). 서버 이름은 실패·휴식 기록의 열쇠(도보·자동차 공통)
BACKENDS = (("osrm", _osrm_url, _parse), ("valhalla", _valhalla_url, _parse_valhalla))
CAR_BACKENDS = (("osrm", _osrm_car_url, _parse_car), ("valhalla", _valhalla_car_url, _parse_valhalla_car))
PROFILES = {"foot": BACKENDS, "car": CAR_BACKENDS}


def _timeout(name: str) -> float:
    return VALHALLA_TIMEOUT_S if name == "valhalla" else TIMEOUT_S


def _ask(name: str, url_of, parse, la, lb) -> tuple[dict | None, bool]:
    """백엔드 하나에 묻는다. -> (결과 또는 None, 서버 쪽 실패 여부). 쉬는 중이면 (None, False)."""
    with _lock:
        if _broken_until.get(name, 0.0) > time.monotonic():
            return None, False
    if not _slots.acquire(timeout=3 * TIMEOUT_S):
        return None, False
    try:
        out, failed = parse(_http_get(url_of(la, lb), _timeout(name)), la, lb), False   # 길 없음 응답은 서버 탓이 아니다
    except Exception as e:  # noqa: BLE001 - 네트워크·JSON 오류는 모두 다음 백엔드·직선 근사로
        log.info("외부 경로 실패(%s): %s %s", name, type(e).__name__, str(e)[:80])
        out, failed = None, True
    finally:
        _slots.release()
    with _lock:
        _fails[name] = _fails.get(name, 0) + 1 if failed else 0
        if failed and _fails[name] >= BREAK_AFTER_BY.get(name, BREAK_AFTER):
            _broken_until[name] = time.monotonic() + BREAK_S
    return out, failed


def foot_route(a, b) -> dict | None:
    """a→b 도보 경로 {"line":[[lat,lng],..],"distance_km","minutes","source"}. 못 받으면 None. a·b 는 (lat,lng) 또는 {lat,lng}."""
    return _route(a, b, "foot")


def car_route(a, b) -> dict | None:
    """a→b 자동차(택시) 경로. 모양은 foot_route 와 같고 source 는 osm-car, minutes 는 도로 소요 시간. 못 받으면 None."""
    return _route(a, b, "car")


def _route(a, b, profile: str) -> dict | None:
    if disabled():
        return None
    la = (float(a["lat"]), float(a["lng"])) if isinstance(a, dict) else (float(a[0]), float(a[1]))
    lb = (float(b["lat"]), float(b["lng"])) if isinstance(b, dict) else (float(b[0]), float(b[1]))
    car = profile == "car"
    d = _dist_km(la, lb)
    if d > (CAR_MAX_KM if car else MAX_KM):
        return None
    if d < 0.005:                                    # 같은 자리(5m 안): 물을 필요 없다
        return _finish([[round(la[0], 5), round(la[1], 5)], [round(lb[0], 5), round(lb[1], 5)]], d, la, lb,
                       "osm-car" if car else "osm-foot", 0.0 if car else None)
    key = (("car",) if car else ()) + (round(la[0], 5), round(la[1], 5), round(lb[0], 5), round(lb[1], 5))
    while True:
        with _lock:
            hit = _cache.get(key)
            if hit is not None and hit[0] > time.monotonic():
                _cache.move_to_end(key)
                return dict(hit[1]) if hit[1] else None
            waiting = _inflight.get(key)
            if waiting is None:
                _inflight[key] = done = threading.Event()
                break
        if not waiting.wait(timeout=4 * TIMEOUT_S):
            return None
    try:
        out = _lookup(la, lb, profile)
        with _lock:
            _cache[key] = (time.monotonic() + (OK_TTL_S if out else FAIL_TTL_S), out)
            _cache.move_to_end(key)
            while len(_cache) > CACHE_MAX:
                _cache.popitem(last=False)
    finally:
        with _lock:
            _inflight.pop(key, None)
        done.set()
    return dict(out) if out else None


VIA_MAX = 25                  # OSRM 공개 서버에 한 번에 넘기는 경유점 상한
VIA_MIN_GAP_M = 40.0          # 이보다 가까운 경유점은 건너뛴다(정류장 맞은편 차로로 붙어 유턴하는 일을 줄인다)


def _via_points(points) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for p in points or []:
        try:
            q = (float(p[0]), float(p[1]))
        except (TypeError, ValueError, IndexError):
            continue
        if not pts or _dist_km(pts[-1], q) * 1000.0 >= VIA_MIN_GAP_M:
            pts.append(q)
    if points and len(pts) >= 1:
        try:
            last = (float(points[-1][0]), float(points[-1][1]))
            if pts[-1] != last:
                pts[-1] = last                          # 끝점(내리는 정류장)은 그대로 둔다
        except (TypeError, ValueError, IndexError):
            pass
    if len(pts) > VIA_MAX:                              # 고르게 솎되 양 끝은 남긴다
        step = (len(pts) - 1) / (VIA_MAX - 1)
        pts = [pts[round(i * step)] for i in range(VIA_MAX)]
    return pts


def car_via(points) -> dict | None:
    """경유점 [[lat,lng],…](버스 노선의 듬성한 좌표, 정류장)을 차례로 지나는 자동차 도로 경로(OSRM 한 번, 실패하면 None).
    버스 구간이 노선 좌표 7~8개뿐이거나 탄 곳·내린 곳 두 점뿐이라 지도에 직선으로 보이던 것(12-19)을 도로 모양으로 메운다.
    결과 모양은 car_route 와 같다. 캐시·동시 호출 제한·쉬기는 car_route 와 같이 쓴다."""
    if disabled():
        return None
    pts = _via_points(points)
    if len(pts) < 2:
        return None
    if len(pts) == 2:
        return car_route(pts[0], pts[1])
    if sum(_dist_km(p, q) for p, q in zip(pts, pts[1:])) > CAR_MAX_KM:
        return None
    key = ("via",) + tuple(round(c, 5) for p in pts for c in p)
    with _lock:
        hit = _cache.get(key)
        if hit is not None and hit[0] > time.monotonic():
            _cache.move_to_end(key)
            return dict(hit[1]) if hit[1] else None
    coords = ";".join(f"{p[1]:.6f},{p[0]:.6f}" for p in pts)
    url = f"{CAR_URL}/{coords}?overview=full&geometries=geojson&steps=false&continue_straight=false"
    out, _failed = _ask("osrm", lambda _a, _b: url, _parse_car, pts[0], pts[-1])
    if not out:                                         # OSRM 이 막히면 Valhalla(자동차)로 한 번 더
        q = {"locations": [{"lat": round(p[0], 6), "lon": round(p[1], 6), "type": "through" if 0 < i < len(pts) - 1 else "break"}
                           for i, p in enumerate(pts)], "costing": "auto", "directions_options": {"narrative": False}}
        vurl = f"{VALHALLA_URL}?{urllib.parse.urlencode({'json': json.dumps(q, separators=(',', ':'))})}"
        out, _failed = _ask("valhalla", lambda _a, _b: vurl, _parse_valhalla_car, pts[0], pts[-1])
    with _lock:
        _cache[key] = (time.monotonic() + (OK_TTL_S if out else FAIL_TTL_S), out)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return dict(out) if out else None


def _lookup(la, lb, profile: str = "foot") -> dict | None:
    with _lock:
        # 최근 실패가 적은 서버부터(안 되는 서버가 매번 시간을 먹지 않게). 쉬는 서버는 _ask 가 즉시 건너뛴다
        order = sorted(PROFILES[profile], key=lambda b: _fails.get(b[0], 0))
    for name, url_of, parse in order:
        out, _failed = _ask(name, url_of, parse, la, lb)
        if out:
            return out
    return None
