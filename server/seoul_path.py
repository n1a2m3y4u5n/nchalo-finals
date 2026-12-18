"""서울시 대중교통 환승경로 조회(공공데이터포털 15000414) — ODsay 가 막혔을 때의 두 번째 길찾기(#450).

`GET http://ws.bus.go.kr/api/rest/pathinfo/getPathInfoByBusNSub?serviceKey=&startX=경도&startY=위도&endX=&endY=&resultType=json`
- 키: DATA_GO_KR_KEY(버스 도착정보와 같은 키). 이 서비스(15000414)에 활용신청이 안 된 키면 not_approved → 1시간 쉰다.
- 응답(공공데이터포털 명세의 필드 이름): msgBody.itemList[] = {distance(m), time(분), pathList[]}, pathList[] =
  {fname·fx·fy(탄 곳), tname·tx·ty(내린 곳), routeNm(노선), routeId, railLinkId(지하철 구간이면 값)}.
  실제 응답은 운영 키가 승인되기 전이라 확인하지 못했다. 이름이 다르면 None 을 돌려주고 엔진이 지금처럼 자체 지하철·근사로 간다.
- 요금·구간별 시간은 주지 않는다 → 요금은 수도권 통합 거리 요금(기본 1,550원, 10km 초과 5km마다 100원, 50km 초과 8km마다 100원)으로
  어림, 걷는 구간은 직선거리 × 1.3 ÷ 4km/h, 탄 구간은 남은 시간을 직선거리 비율로 나눈다.
- 결과는 server/transit_route.parse 와 같은 모양 {"paths": [{total_min, fare_won, sections[...]}]} 에 source "seoul" 을 붙인다.
- 한도: 하루 SEOUL_PATH_DAILY_LIMIT(기본 900)회, 캐시 30분(좌표 소수 3자리), 연속 실패 3번이면 10분 쉰다.
"""
from __future__ import annotations

import math
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

URL = "http://ws.bus.go.kr/api/rest/pathinfo/getPathInfoByBusNSub"
DATASET = "공공데이터포털 15000414 서울특별시_대중교통환승경로 조회 서비스"
TTL_S = 30 * 60
NOT_APPROVED_S = 3600
FAIL_BREAK_S = 600
FAIL_TRIPS = 3
WALK_KMH = 4.0
DETOUR = 1.3
KST = timezone(timedelta(hours=9))
_SUBWAY_NAME = re.compile(r"호선|선$|GTX|경의|분당|공항|경춘|수인|우이|김포|에버라인|자기부상")

_lock = threading.Lock()
_cache: dict[tuple, tuple[float, Any]] = {}
_state = {"day": "", "calls": 0, "until": 0.0, "fails": 0, "reason": None}


def _day(now: float) -> str:
    return datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d")


def reset() -> None:
    with _lock:
        _cache.clear()
        _state.update(day="", calls=0, until=0.0, fails=0, reason=None)


def status(limit: int = 900) -> dict:
    return {"dataset": DATASET, "calls_today": _state["calls"], "daily_limit": limit,
            "blocked": time.time() < _state["until"], "reason": _state["reason"]}


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def fare_won(km: float) -> int:
    """수도권 통합 거리 요금(교통카드 성인, 2025-06-28~ 기본 1,550원)."""
    f = 1550
    if km > 10:
        f += 100 * math.ceil((min(km, 50) - 10) / 5)
    if km > 50:
        f += 100 * math.ceil((km - 50) / 8)
    return f


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([v] if isinstance(v, dict) else [])


def _rows(j: dict) -> list[dict]:
    head = j.get("msgHeader") or {}
    code = str(head.get("headerCd", ""))
    if code in ("7", "30"):
        raise PermissionError("not_approved")
    if code == "4":
        return []
    if code not in ("0", ""):
        raise RuntimeError(f"headerCd={code}")
    return [x for x in _as_list((j.get("msgBody") or {}).get("itemList")) if isinstance(x, dict)]


def _walk(a, b) -> dict:
    d = _km(a, b) * DETOUR
    return {"mode": "walk", "minutes": round(d / WALK_KMH * 60, 1), "distance_m": round(d * 1000)}


def parse_item(it: dict, origin, dest) -> dict | None:
    total = _num(it.get("time"))
    legs = []
    for p in _as_list(it.get("pathList")):
        f = (_num(p.get("fy")), _num(p.get("fx")))
        t = (_num(p.get("ty")), _num(p.get("tx")))
        if None in f or None in t:
            return None
        name = str(p.get("routeNm") or "").strip()
        sub = bool(str(p.get("railLinkId") or "").strip()) or bool(_SUBWAY_NAME.search(name))
        legs.append({"mode": "subway" if sub else "bus", "lines": [name] if name else [], "start": p.get("fname"),
                     "end": p.get("tname"), "stations": 0, "subway_code": None, "f": f, "t": t})
    if total is None or not legs:
        return None
    secs, pos = [], (float(origin[0]), float(origin[1]))
    for lg in legs:
        if _km(pos, lg["f"]) > 0.05:
            secs.append(_walk(pos, lg["f"]))
        secs.append(lg)
        pos = lg["t"]
    if _km(pos, (float(dest[0]), float(dest[1]))) > 0.05:
        secs.append(_walk(pos, (float(dest[0]), float(dest[1]))))
    walk_min = sum(s["minutes"] for s in secs if s["mode"] == "walk")
    ride_km = [_km(s["f"], s["t"]) for s in secs if s["mode"] != "walk"]
    left = total - walk_min
    for s, k in zip([s for s in secs if s["mode"] != "walk"], ride_km):
        s["distance_m"] = round(k * 1000)
        s["minutes"] = round(left * k / sum(ride_km), 1) if left > 0 and sum(ride_km) > 0 else round(k / 20 * 60, 1)
        s["path"] = [[round(s["f"][0], 6), round(s["f"][1], 6)], [round(s["t"][0], 6), round(s["t"][1], 6)]]
        del s["f"], s["t"]
    dist_km = (_num(it.get("distance")) or 0) / 1000 or sum(ride_km)
    rides = [s for s in secs if s["mode"] != "walk"]
    return {"source": "seoul", "total_min": max(total, walk_min + 1), "fare_won": fare_won(dist_km),
            "fare_approx": True, "bus_transfers": sum(1 for s in rides if s["mode"] == "bus"),
            "subway_transfers": sum(1 for s in rides if s["mode"] == "subway"),
            "first": rides[0]["start"], "last": rides[-1]["end"], "sections": secs}


def parse(j: dict, origin, dest, max_paths: int = 5) -> dict | None:
    out = [p for p in (parse_item(it, origin, dest) for it in _rows(j)[:max_paths]) if p]
    return {"paths": out} if out else None


def make_search(get_json: Callable[[dict], dict], limit: int = 900) -> Callable:
    """get_json(params) → 응답 JSON(dict). 키·URL 은 호출하는 쪽(ExternalService)이 다룬다."""
    def search(origin, dest, depart=None) -> dict | None:
        now = time.time()
        ck = (round(float(origin[0]), 3), round(float(origin[1]), 3), round(float(dest[0]), 3), round(float(dest[1]), 3))
        with _lock:
            hit = _cache.get(ck)
            if hit and hit[0] > now:
                return hit[1]
            if now < _state["until"]:
                return None
            if _state["day"] != _day(now):
                _state.update(day=_day(now), calls=0)
            if _state["calls"] >= limit:
                return None
            _state["calls"] += 1
        params = {"startX": f"{float(origin[1]):.6f}", "startY": f"{float(origin[0]):.6f}",
                  "endX": f"{float(dest[1]):.6f}", "endY": f"{float(dest[0]):.6f}", "resultType": "json"}
        try:
            val = parse(get_json(params), origin, dest)
        except PermissionError:
            with _lock:
                _state.update(until=now + NOT_APPROVED_S, reason="not_approved")
            return None
        except Exception:          # 네트워크·형식 오류: 키가 든 URL 은 남기지 않는다
            with _lock:
                _state["fails"] += 1
                if _state["fails"] >= FAIL_TRIPS:
                    _state.update(until=now + FAIL_BREAK_S, reason="failures", fails=0)
            return None
        with _lock:
            _state.update(fails=0, reason=None)
            _cache[ck] = (now + TTL_S, val)
        return val
    return search
