"""카카오맵 대중교통 경로 조회 — ODsay 다음, 서울시 환승경로(#456) 앞의 길찾기(#483).

`GET https://dapi.kakao.com/v2/routing/publictraffic?start_x=경도&start_y=위도&end_x=&end_y=` (`Authorization: KakaoAK <KAKAO_REST_API_KEY>`)
- 2026-07-21 출시, 하루 1,000건 무료(넘으면 10원/건). 카카오 앱 관리에서 "카카오맵 API 활성화"가 되어 있어야 한다.
  활성화 전이면 401·403 → 1시간 쉰다. 무료 쿼터를 다 쓰면 400·code -10 → 자정(KST)까지 쉰다.
- 응답(카카오 개발자 문서의 필드 이름): status(OK·NO_RESULTS·…), routes[].properties{type, totalDistance m, totalTime 초,
  transfers, fare{value}}, routes[].steps[]{properties{type BUS|SUBWAY|WALKING, distance m, time 초, stops[{name}],
  vehicles[{type, name}]}, path{points [[x, y], …]}}. 2026-12-18 실제 응답으로 확인(#495):
  routes 는 버스·지하철이 섞인 순서, steps 에 출발지→첫 정류장·마지막 정류장→도착 도보가 없고 방면도 없다.
  이름이 다르면 None → 다음 길찾기(서울시 → 자체 지하철)로 간다.
- 결과는 server/transit_route.parse 와 같은 모양 {"paths": [...]} 에 source "kakao".
- 출발 시각은 넣을 수 없다(API 에 값이 없음). 막차는 엔진이 지금처럼 따로 본다.
- 한도: 하루 KAKAO_TRANSIT_DAILY_LIMIT(기본 900)회, 캐시 30분(좌표 소수 3자리), 연속 실패 3번이면 10분 쉰다. KAKAO_TRANSIT=0 이면 끈다.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

URL = "https://dapi.kakao.com/v2/routing/publictraffic"
TIMEOUT_S = 3.0
TTL_S = 30 * 60
DENIED_S = 3600
FAIL_BREAK_S = 600
FAIL_TRIPS = 3
MAX_PATHS = 3
MAX_POINTS = 240
PER_REQUEST = 4            # plan 한 번에 카카오에 물을 수 있는 서로 다른 귀가 구간 수(캐시에 있는 것은 세지 않는다)
GUARD_RATIO = 0.7          # 오늘 호출이 한도의 70%를 넘으면 plan 당 1번으로 줄인다
KST = timezone(timedelta(hours=9))
BUS_TYPE = {"간선": 11, "지선": 12, "순환": 13, "광역": 14, "급행": 15, "마을": 3, "직행": 4, "공항": 5}

_lock = threading.Lock()
_cache: dict[tuple, tuple[float, Any]] = {}
_state = {"day": "", "calls": 0, "until": 0.0, "fails": 0, "reason": None}


class Denied(Exception):
    """키 미활성·인증 실패(401·403)."""


class QuotaOut(Exception):
    """하루 무료 쿼터 소진(400, code -10)."""


def reset() -> None:
    with _lock:
        _cache.clear()
        _state.update(day="", calls=0, until=0.0, fails=0, reason=None)


def status(limit: int = 900) -> dict:
    return {"calls_today": _state["calls"], "daily_limit": limit, "blocked": time.time() < _state["until"],
            "reason": _state["reason"]}


def _key() -> str:
    return (os.environ.get("KAKAO_REST_API_KEY") or "").strip()


def enabled() -> bool:
    return bool(_key()) and os.environ.get("KAKAO_TRANSIT", "1") not in ("0", "off")


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _perp_m(p, a, b) -> float:
    """점 p 에서 선분 ab 까지 m(작은 구역 평면 근사)."""
    import math
    kx = 111320.0 * math.cos(math.radians(a[0]))
    ky = 110574.0
    ax, ay, bx, by = a[1] * kx, a[0] * ky, b[1] * kx, b[0] * ky
    px, py = p[1] * kx, p[0] * ky
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / n))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _rdp(pts: list, eps: float) -> list:
    """Douglas-Peucker: 선에서 eps m 넘게 벗어나는 꼭짓점만 남긴다(반복형이라 긴 선도 재귀 한도 없음)."""
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        far, at = 0.0, -1
        for k in range(i + 1, j):
            d = _perp_m(pts[k], pts[i], pts[j])
            if d > far:
                far, at = d, k
        if at >= 0 and far > eps:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(pts, keep) if k]


def _thin(pts: list) -> list:
    """점이 MAX_POINTS 를 넘으면 모양을 지키며 줄인다. 번호 간격으로 솎으면 급한 굽이를 건너뛰어 선로가 역에서 100m 넘게
    벗어나 보였다(2호선 신촌 148m). 허용 오차를 2m부터 1.5배씩 키워 점 수가 한도 안에 들어오는 가장 작은 값으로 맞춘다."""
    if len(pts) <= MAX_POINTS:
        return pts
    eps = 2.0
    out = _rdp(pts, eps)
    while len(out) > MAX_POINTS and eps < 2000:
        eps *= 1.5
        out = _rdp(pts, eps)
    return out


WALK_KMH = 4.8
DETOUR = 1.3
TYPE_RANK = {"SUBWAY": 0, "BUS_AND_SUBWAY": 1, "BUS": 2}


def _uniq(xs: list) -> list:
    return list(dict.fromkeys(x for x in xs if x))


def _section(st: dict) -> dict | None:
    pr = (st or {}).get("properties") or {}
    kind = {"SUBWAY": "subway", "BUS": "bus", "WALKING": "walk"}.get(str(pr.get("type") or "").upper())
    if kind is None:
        return None
    out = {"mode": kind, "minutes": round((_num(pr.get("time")) or 0) / 60, 1), "distance_m": _num(pr.get("distance")) or 0.0}
    if kind == "walk":
        return out if (out["minutes"] > 0 or out["distance_m"] > 0) else None   # 같은 역 갈아타기의 0분 도보는 뺀다(#494)
    veh = [v for v in pr.get("vehicles") or [] if isinstance(v, dict)]
    stops = [str((s or {}).get("name") or "") for s in pr.get("stops") or [] if isinstance(s, dict)]
    pts = []
    for p in ((st.get("path") or {}).get("points") or []):
        if isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[0]) is not None and _num(p[1]) is not None:
            pts.append([round(float(p[1]), 6), round(float(p[0]), 6)])
    names = [str(v.get("name")) for v in veh if v.get("name")]
    if kind == "subway" and veh and all("급행" in str(v.get("type") or "") for v in veh):
        names = [n if "급행" in n else f"{n}(급행)" for n in names]   # 9호선 일반 → 급행 갈아타기가 '9호선 → 9호선'으로 보이지 않게(#494)
    names = _uniq(names)                         # 같은 노선 열차가 여럿이면 한 번만(#495)
    out.update({"lines": names, "start": stops[0] if stops else None,
                "end": stops[-1] if stops else None, "stations": max(0, len(stops) - 1), "subway_code": None,
                "path": _thin(pts)})
    if kind == "subway":
        from engine.subway_router import direction
        d = direction(names[0] if names else "", stops)
        if d:
            out["direction"] = d                  # 응답에 방면이 없어 노선 순서로 정한다(#495)
    if kind == "bus" and veh and str(veh[0].get("type") or "") in BUS_TYPE:
        out["bus_type"] = BUS_TYPE[str(veh[0]["type"])]
    return out


def _km(a, b) -> float:
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def _walk(a, b, cap: float | None) -> dict:
    km = _km(a, b) * DETOUR
    m = km / WALK_KMH * 60
    if cap is not None:
        m = min(m, max(0.0, cap))
    return {"mode": "walk", "minutes": round(m, 1), "distance_m": round(km * 1000)}


def _ends(secs: list[dict], total: float, origin, dest) -> list[dict]:
    """카카오 steps 에는 출발지→첫 정류장, 마지막 정류장→도착 도보가 없다(totalTime 에만 들어 있다, #495).
    직선 × 1.3 ÷ 4.8km/h 로 앞뒤 도보를 붙이고, 둘을 합쳐 totalTime − 탄 시간을 넘지 않게 줄인다."""
    rides = [s for s in secs if s["mode"] != "walk"]
    first, last = (rides[0].get("path") or [None])[0], (rides[-1].get("path") or [None])[-1]
    if origin is None or dest is None or first is None or last is None:
        return secs
    gap = total - sum(float(s["minutes"]) for s in secs)
    o, d = (float(origin[0]), float(origin[1])), (float(dest[0]), float(dest[1]))
    wa, wb = _walk(o, first, None), _walk(last, d, None)
    both = wa["minutes"] + wb["minutes"]
    if both > gap > 0:
        wa["minutes"], wb["minutes"] = round(wa["minutes"] * gap / both, 1), round(wb["minutes"] * gap / both, 1)
    out = list(secs)
    if secs[0]["mode"] != "walk" and _km(o, first) > 0.03:
        out.insert(0, wa)
    if secs[-1]["mode"] != "walk" and _km(last, d) > 0.03:
        out.append(wb)
    return out


def parse(j: dict, origin=None, dest=None) -> dict | None:
    """routes 는 버스·지하철이 섞인 순서로 온다. 지하철만 → 버스+지하철 → 버스만, 그 안에서 빠른 순으로 MAX_PATHS 개(#495)."""
    if not isinstance(j, dict) or str(j.get("status") or "").upper() != "OK":
        return None
    out = []
    for r in j.get("routes") or []:
        pr = (r or {}).get("properties") or {}
        total = _num(pr.get("totalTime"))
        secs = [s for s in (_section(st) for st in (r or {}).get("steps") or [] if isinstance(st, dict)) if s]
        rides = [s for s in secs if s["mode"] != "walk"]
        if total is None or not rides:
            continue
        rank = TYPE_RANK.get(str(pr.get("type") or "").upper(),
                             0 if all(s["mode"] == "subway" for s in rides) else 2 if all(s["mode"] == "bus" for s in rides) else 1)
        out.append((rank, total, {"source": "kakao", "total_min": round(total / 60, 1),
                    "fare_won": int(_num((pr.get("fare") or {}).get("value")) or 0),
                    "bus_transfers": sum(1 for s in rides if s["mode"] == "bus"),
                    "subway_transfers": sum(1 for s in rides if s["mode"] == "subway"),
                    "first": rides[0]["start"], "last": rides[-1]["end"],
                    "sections": _ends(secs, total / 60, origin, dest)}))
    out.sort(key=lambda x: (x[0], x[1]))
    return {"paths": [p for _, _, p in out[:MAX_PATHS]]} if out else None


def _http_get(params: dict) -> dict:
    req = urllib.request.Request(f"{URL}?{urllib.parse.urlencode(params)}",
                                 headers={"Authorization": f"KakaoAK {_key()}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 - 고정된 주소
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Denied(str(e.code)) from None
        if e.code == 400:                 # 무료 쿼터 소진: HTTP 400 + 에러 코드 -10(카카오맵 공통 문서 FAQ) → 자정까지
            try:
                body = json.loads(e.read().decode("utf-8") or "{}")
            except Exception:
                body = {}
            if str(body.get("code")) == "-10":
                raise QuotaOut("-10") from None
        raise RuntimeError(f"http_{e.code}") from None


def _daily_limit(limit: int | None = None) -> int:
    return limit if limit is not None else int(os.environ.get("KAKAO_TRANSIT_DAILY_LIMIT", "900"))


def request_budget(limit: int | None = None) -> int:
    """이번 plan 요청에서 카카오에 새로 물을 수 있는 횟수. 오늘 호출이 한도의 70%를 넘으면 1번."""
    lim = _daily_limit(limit)
    day = datetime.fromtimestamp(time.time(), KST).strftime("%Y-%m-%d")
    with _lock:
        calls = _state["calls"] if _state["day"] == day else 0
    return 1 if calls >= GUARD_RATIO * lim else PER_REQUEST


def make_search(get_json: Callable[[dict], dict] = _http_get, limit: int | None = None) -> Callable:
    lim = _daily_limit(limit)

    def search(origin, dest, depart=None) -> dict | None:
        now = time.time()
        day = datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d")
        ck = (round(float(origin[0]), 3), round(float(origin[1]), 3), round(float(dest[0]), 3), round(float(dest[1]), 3))
        with _lock:
            hit = _cache.get(ck)
            if hit and hit[0] > now:
                return hit[1]
            if now < _state["until"]:
                return None
            if _state["day"] != day:
                _state.update(day=day, calls=0)
            if _state["calls"] >= lim:
                return None
            _state["calls"] += 1
        params = {"start_x": f"{float(origin[1]):.6f}", "start_y": f"{float(origin[0]):.6f}",
                  "end_x": f"{float(dest[1]):.6f}", "end_y": f"{float(dest[0]):.6f}"}
        try:
            val = parse(get_json(params), origin, dest)
        except Denied:
            with _lock:
                _state.update(until=now + DENIED_S, reason="denied")
            return None
        except QuotaOut:
            nxt = datetime.fromtimestamp(now, KST).date() + timedelta(days=1)
            with _lock:
                _state.update(until=datetime(nxt.year, nxt.month, nxt.day, tzinfo=KST).timestamp(), reason="quota")
            return None
        except Exception:          # 키가 든 헤더·URL 은 남기지 않는다
            with _lock:
                _state["fails"] += 1
                if _state["fails"] >= FAIL_TRIPS:
                    _state.update(until=now + FAIL_BREAK_S, reason="failures", fails=0)
            return None
        with _lock:
            _state.update(fails=0, reason=None)
            _cache[ck] = (now + TTL_S, val)
        return val

    def peek(origin, dest, depart=None):
        """캐시에 있는 결과만(호출 없음, 횟수에도 안 셈)."""
        ck = (round(float(origin[0]), 3), round(float(origin[1]), 3), round(float(dest[0]), 3), round(float(dest[1]), 3))
        with _lock:
            hit = _cache.get(ck)
        return hit[1] if hit and hit[0] > time.time() else None

    search.budget = lambda: request_budget(lim)   # engine/transit_route.apply 가 읽는다
    search.peek = peek
    return search
