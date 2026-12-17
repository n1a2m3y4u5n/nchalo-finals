"""자차·택시 귀가용 외부 조회 (#232). engine.carplan 에 꽂는다(server/live_hooks.py).

- 길찾기: 카카오모빌리티 자동차 길찾기 `GET https://apis-navi.kakaomobility.com/v1/directions`
  (`Authorization: KakaoAK <KAKAO_REST_API_KEY>`, places.py 와 같은 키). routes[0].summary 의 distance(m)·duration(s)·
  fare.taxi·fare.toll 을 쓴다. result_code != 0 이거나 실패하면 None → 엔진이 직선×1.35, 시속 25km 로 계산(approx).
- 주차장: SEOUL_API_KEY 가 있을 때만 서울 열린데이터 `GetParkInfo`(공영주차장 안내 정보: 이름·좌표·요금)와
  `GetParkingInfo`(시영주차장 실시간 주차대수)를 받아 주차장 코드로 합친다. 5분 캐시, 호출당 2초 제한.
  두 서비스의 필드 이름이 판에 따라 달라(PKLT_NM/PARKING_NAME, LAT/LOT/LNG 등) 방어적으로 읽는다.
- 키는 환경변수에서만 읽고 로그·응답·예외 메시지에 남기지 않는다(키가 URL 경로에 들어가는 서울 API 는 URL 을 남기지 않음).
- 메모리 캐시만 쓴다. 테스트는 `_http_get` 을 바꿔 끼운다.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any

log = logging.getLogger("nchalo.server")

DIRECTIONS_URL = "https://apis-navi.kakaomobility.com/v1/directions"
SEOUL_URL = "http://openapi.seoul.go.kr:8088/{key}/json/{service}/{start}/{end}/"
PARK_INFO_SERVICE = "GetParkInfo"
PARK_LIVE_SERVICE = "GetParkingInfo"
TIMEOUT_S = 2.0
DIRECTIONS_TTL_S = 600
PARKING_TTL_S = 300
FAIL_TTL_S = 60
PAGE = 1000
MAX_PAGES = 3

_lock = threading.Lock()
_cache: dict[Any, tuple[float, Any]] = {}


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _cached(key, ttl: float, fn):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    try:
        val, ok = fn(), True
    except Exception as e:  # noqa: BLE001 - 키·주소가 새지 않게 예외 종류만 남긴다
        log.warning("mobility: %s 조회 실패 (%s)", key[0], type(e).__name__)
        val, ok = None, False
    with _lock:
        _cache[key] = (time.monotonic() + (ttl if ok and val is not None else FAIL_TTL_S), val)
    return val


def _http_get(url: str, headers: dict | None = None, timeout: float = TIMEOUT_S) -> dict:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 주소
        return json.loads(resp.read().decode("utf-8"))


# --------------------------------------------------------------------------- 길찾기
def directions(origin: tuple[float, float], dest: tuple[float, float]) -> dict | None:
    key = (os.environ.get("KAKAO_REST_API_KEY") or "").strip()
    if not key:
        return None
    o, d = (round(origin[0], 4), round(origin[1], 4)), (round(dest[0], 4), round(dest[1], 4))

    def call():
        qs = urllib.parse.urlencode({"origin": f"{o[1]},{o[0]}", "destination": f"{d[1]},{d[0]}",
                                     "priority": "RECOMMEND"})
        j = _http_get(f"{DIRECTIONS_URL}?{qs}", {"Authorization": f"KakaoAK {key}"})
        return parse_directions(j)
    return _cached(("directions", o, d), DIRECTIONS_TTL_S, call)


def parse_directions(j: dict) -> dict | None:
    routes = (j or {}).get("routes") or []
    if not routes or not isinstance(routes[0], dict) or int(routes[0].get("result_code") or 0) != 0:
        return None
    s = routes[0].get("summary") or {}
    fare = s.get("fare") or {}
    if s.get("distance") is None or s.get("duration") is None:
        return None
    return {"distance_m": float(s["distance"]), "duration_s": float(s["duration"]),
            "taxi_won": int(fare.get("taxi") or 0) or None, "toll_won": int(fare.get("toll") or 0)}


# --------------------------------------------------------------------------- 주차장
def _f(row: dict, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return v
    return None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _rows(service: str, key: str) -> list[dict]:
    """한 서비스의 전체 행(쪽당 1,000행). 전체 2초 안에서만 다음 쪽을 받는다."""
    out: list[dict] = []
    deadline = time.monotonic() + TIMEOUT_S
    for p in range(MAX_PAGES):
        left = deadline - time.monotonic()
        if left <= 0.05:
            break
        url = SEOUL_URL.format(key=urllib.parse.quote(key, safe=""), service=service, start=p * PAGE + 1,
                               end=(p + 1) * PAGE)
        j = _http_get(url, timeout=left)
        body = j.get(service) if isinstance(j, dict) else None
        if not isinstance(body, dict):
            break
        rows = [r for r in body.get("row") or [] if isinstance(r, dict)]
        out += rows
        total = int(_num(body.get("list_total_count")) or 0)
        if len(rows) < PAGE or len(out) >= total:
            break
    return out


def fee_text(r: dict) -> str | None:
    base, mins = _num(_f(r, "BSC_PRK_CRG", "RATES")), _num(_f(r, "BSC_PRK_HR", "TIME_RATE"))
    add, add_m = _num(_f(r, "ADD_PRK_CRG", "ADD_RATES")), _num(_f(r, "ADD_PRK_HR", "ADD_TIME_RATE"))
    pay = str(_f(r, "PAY_YN_NM", "PAY_NM") or "")
    if base is None:
        return pay or None
    if base == 0 and not add:
        return "무료"
    s = f"{mins:.0f}분 {base:,.0f}원" if mins else f"{base:,.0f}원"
    if add and add_m:
        s += f", 추가 {add_m:.0f}분당 {add:,.0f}원"
    return s


def merge_parking(info: list[dict], live: list[dict]) -> list[dict]:
    """안내 정보(좌표·요금) + 실시간(현재 주차 대수) → [{name, lat, lng, capacity, available, fee_text}]."""
    live_by = {}
    for r in live or []:
        code = _f(r, "PKLT_CD", "PARKING_CODE")
        if code is not None:
            live_by[str(code)] = r
    seen, out = set(), []
    for r in list(info or []) + list(live or []):
        code = str(_f(r, "PKLT_CD", "PARKING_CODE") or "")
        lat, lng = _num(_f(r, "LAT")), _num(_f(r, "LOT", "LNG", "LOn"))
        if not code or code in seen or lat is None or lng is None:
            continue
        seen.add(code)
        lv = live_by.get(code, r)
        cap = _num(_f(lv, "TPKCT", "CAPACITY")) or _num(_f(r, "TPKCT", "CAPACITY"))
        now = _num(_f(lv, "NOW_PRK_VHCL_CNT", "CUR_PARKING"))
        avail = int(max(0, cap - now)) if cap is not None and now is not None and code in live_by else None
        out.append({"name": _f(r, "PKLT_NM", "PARKING_NAME"), "lat": lat, "lng": lng,
                    "capacity": int(cap) if cap is not None else None, "available": avail, "fee_text": fee_text(r)})
    return out


def parking_all() -> list[dict]:
    key = (os.environ.get("SEOUL_API_KEY") or "").strip()
    if not key:
        return []
    with ThreadPoolExecutor(max_workers=2) as pool:   # 두 서비스를 동시에(전체 약 2초)
        fi = pool.submit(_cached, ("parkinfo",), PARKING_TTL_S, lambda: _rows(PARK_INFO_SERVICE, key))
        fl = pool.submit(_cached, ("parklive",), PARKING_TTL_S, lambda: _rows(PARK_LIVE_SERVICE, key))
        info, live = fi.result() or [], fl.result() or []
    return merge_parking(info, live)


def parking(lat: float, lng: float) -> list[dict]:
    """engine.carplan 이 거리순으로 1~2곳만 고른다."""
    return parking_all()
