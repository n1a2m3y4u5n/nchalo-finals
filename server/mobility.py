"""자차·택시 귀가용 외부 조회 (#232). engine.carplan 에 꽂는다(server/live_hooks.py).

- 길찾기: 카카오모빌리티 자동차 길찾기 `GET https://apis-navi.kakaomobility.com/v1/directions`
  (`Authorization: KakaoAK <KAKAO_REST_API_KEY>`, places.py 와 같은 키). routes[0].summary 의 distance(m)·duration(s)·
  fare.taxi·fare.toll 을 쓴다. result_code != 0 이거나 실패하면 None → 엔진이 직선×1.35, 시속 25km 로 계산(approx).
- 주차장: SEOUL_API_KEY 가 있을 때만 서울 열린데이터 `GetParkInfo`(공영주차장 안내 정보: 이름·좌표·요금)와
  `GetParkingInfo`(시영주차장 실시간 주차대수)를 받아 주차장 코드로 합친다. 5분 캐시, 호출당 2초 제한.
  두 서비스의 필드 이름이 판에 따라 달라(PKLT_NM/PARKING_NAME, LAT/LOT/LNG 등) 방어적으로 읽는다.
- 키는 환경변수에서만 읽고 로그·응답·예외 메시지에 남기지 않는다(키가 URL 경로에 들어가는 서울 API 는 URL 을 남기지 않음).
- 길찾기 결과(거리·시간·요금과 도로 따라 그린 선 path)는 출발·도착을 약 50m 격자로, 시각은 시(KST) 단위로 묶어 24시간 캐시한다.
  메모리 + sqlite(data/ 의 directions_cache.db, NCHALO_DB_PATH 가 :memory: 이면 디스크 없이 메모리만). 호출은 2.5초 제한, 실패하면 None.
- 메모리 캐시만 쓴다(주차장). 테스트는 `_http_get` 을 바꿔 끼운다.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("nchalo.server")

DIRECTIONS_URL = "https://apis-navi.kakaomobility.com/v1/directions"
FUTURE_URL = "https://apis-navi.kakaomobility.com/v1/future/directions"
SEOUL_URL = "http://openapi.seoul.go.kr:8088/{key}/json/{service}/{start}/{end}/"
PARK_INFO_SERVICE = "GetParkInfo"
PARK_LIVE_SERVICE = "GetParkingInfo"
TIMEOUT_S = 2.0
DIRECTIONS_TIMEOUT_S = 2.5
DIRECTIONS_TTL_S = 24 * 3600
GRID_DEG = 0.0005            # 약 50m
PATH_MAX = 300
KST = timezone(timedelta(hours=9))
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
def _simplify(pts: list[list[float]], max_pts: int = PATH_MAX) -> list[list[float]]:
    """Douglas-Peucker. 허용 오차를 2m 부터 두 배씩 키워 max_pts 이하가 될 때까지(끝점은 항상 남김)."""
    if len(pts) <= max_pts:
        return pts
    lat0 = math.radians(pts[0][0])
    xy = [((p[1]) * 111320.0 * math.cos(lat0), p[0] * 110540.0) for p in pts]

    def dp(tol: float) -> list[int]:
        keep = {0, len(pts) - 1}
        stack = [(0, len(pts) - 1)]
        while stack:
            i, j = stack.pop()
            (x1, y1), (x2, y2) = xy[i], xy[j]
            dx, dy = x2 - x1, y2 - y1
            norm = math.hypot(dx, dy)
            far, far_d = -1, tol
            for k in range(i + 1, j):
                x, y = xy[k]
                d = abs(dy * (x - x1) - dx * (y - y1)) / norm if norm else math.hypot(x - x1, y - y1)
                if d > far_d:
                    far, far_d = k, d
            if far >= 0:
                keep.add(far)
                stack += [(i, far), (far, j)]
        return sorted(keep)
    tol = 2.0
    idx = dp(tol)
    while len(idx) > max_pts:
        tol *= 2
        idx = dp(tol)
    return [pts[i] for i in idx]


def _road_path(route: dict) -> list[list[float]]:
    """routes[0].sections[].roads[].vertexes([x1,y1,x2,y2,…] 경도·위도) → [[lat,lng],…] (연속 중복 제거, 5자리)."""
    out: list[list[float]] = []
    for sec in route.get("sections") or []:
        for road in sec.get("roads") or []:
            v = road.get("vertexes") or []
            for i in range(0, len(v) - 1, 2):
                try:
                    pt = [round(float(v[i + 1]), 5), round(float(v[i]), 5)]
                except (TypeError, ValueError):
                    continue
                if not out or out[-1] != pt:
                    out.append(pt)
    return out


def _db_path() -> str | None:
    base = os.environ.get("NCHALO_DB_PATH") or str(Path(__file__).resolve().parent.parent / "data" / "nchalo.db")
    if base == ":memory:" or os.environ.get("NCHALO_DIRECTIONS_CACHE", "").lower() in ("off", "0"):
        return None
    return str(Path(base).with_name("directions_cache.db"))


def _db_get(path: str, key: str, now: float):
    try:
        with contextlib.closing(sqlite3.connect(path, timeout=1.0)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS dirs(k TEXT PRIMARY KEY, ts REAL, v TEXT)")
            db.commit()
            row = db.execute("SELECT ts, v FROM dirs WHERE k=?", (key,)).fetchone()
        if row and now - row[0] < DIRECTIONS_TTL_S:
            return json.loads(row[1])
    except Exception:  # noqa: BLE001 - 디스크 캐시는 없어도 된다
        pass
    return None


def _db_put(path: str, key: str, now: float, val: dict) -> None:
    try:
        with contextlib.closing(sqlite3.connect(path, timeout=1.0)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS dirs(k TEXT PRIMARY KEY, ts REAL, v TEXT)")
            db.execute("DELETE FROM dirs WHERE ts < ?", (now - DIRECTIONS_TTL_S,))
            db.execute("INSERT OR REPLACE INTO dirs VALUES (?,?,?)", (key, now, json.dumps(val, ensure_ascii=False)))
            db.commit()
    except Exception:  # noqa: BLE001
        pass


def _depart_dt(depart) -> datetime | None:
    if depart in (None, ""):
        return None
    try:
        dt = depart if isinstance(depart, datetime) else datetime.fromisoformat(str(depart).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(KST) if dt.tzinfo else dt.replace(tzinfo=KST)


def _night_cap_s(origin, dest) -> float:
    """출발이 먼 미래일 때 현재 교통의 소요 시간을 눌러 둘 상한: 직선×1.3(도로) 밤 근사(engine.homecar.estimate) × 1.3."""
    from engine import homecar
    return homecar.estimate(origin, dest)["minutes"] * 1.3 * 60.0


def directions(origin: tuple[float, float], dest: tuple[float, float], depart=None) -> dict | None:
    """{distance_m, duration_s, taxi_won, toll_won, path?}. 실패·키 없음은 None(호출한 쪽이 근사로 돌아간다).
    depart(ISO)가 지금보다 5분 넘게 뒤면 미래 길찾기(/v1/future/directions, departure_time=KST YYYYMMDDHHMM)를 먼저 묻는다.
    그게 안 되면 현재 교통 길찾기로 가되, 출발이 30분 넘게 뒤면 소요 시간을 밤 근사×1.3 으로 눌러 둔다."""
    api_key = (os.environ.get("KAKAO_REST_API_KEY") or "").strip()
    if not api_key:
        return None
    g = lambda v: round(round(v / GRID_DEG) * GRID_DEG, 4)   # noqa: E731
    now_dt = datetime.now(KST)
    dep = _depart_dt(depart)
    future = dep is not None and dep > now_dt + timedelta(minutes=5)
    hour = (dep if future else now_dt).strftime("%Y%m%d%H")
    ck = ("directions", g(origin[0]), g(origin[1]), g(dest[0]), g(dest[1]), hour)
    now = time.time()
    with _lock:
        hit = _cache.get(ck)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    dbp = _db_path()
    skey = "|".join(str(x) for x in ck[1:])
    if dbp and (val := _db_get(dbp, skey, now)):
        with _lock:
            _cache[ck] = (time.monotonic() + DIRECTIONS_TTL_S, val)
        return val
    base = {"origin": f"{round(origin[1], 6)},{round(origin[0], 6)}",
            "destination": f"{round(dest[1], 6)},{round(dest[0], 6)}", "priority": "RECOMMEND"}
    headers = {"Authorization": f"KakaoAK {api_key}"}
    fell_back = False

    def call():
        nonlocal fell_back
        if future:
            try:
                qs = urllib.parse.urlencode(dict(base, departure_time=dep.strftime("%Y%m%d%H%M")))
                got = parse_directions(_http_get(f"{FUTURE_URL}?{qs}", headers, DIRECTIONS_TIMEOUT_S))
                if got:
                    return got
            except Exception as e:  # noqa: BLE001 - 미래 길찾기 미승인·실패는 현재 교통으로
                log.warning("mobility: 미래 길찾기 실패 (%s)", type(e).__name__)
            fell_back = True
        got = parse_directions(_http_get(f"{DIRECTIONS_URL}?{urllib.parse.urlencode(base)}", headers, DIRECTIONS_TIMEOUT_S))
        if got and fell_back and dep > now_dt + timedelta(minutes=30):
            got["duration_s"] = min(got["duration_s"], _night_cap_s(origin, dest))
        return got
    val = _cached(ck, DIRECTIONS_TTL_S, call)
    if fell_back and val:                                # 근사로 만든 값은 오래 두지 않는다(미래 길찾기가 풀리면 바로 쓴다)
        with _lock:
            _cache[ck] = (time.monotonic() + 600, val)
    elif val and dbp:
        _db_put(dbp, skey, now, val)
    return val


def parse_directions(j: dict) -> dict | None:
    routes = (j or {}).get("routes") or []
    if not routes or not isinstance(routes[0], dict) or int(routes[0].get("result_code") or 0) != 0:
        return None
    s = routes[0].get("summary") or {}
    fare = s.get("fare") or {}
    if s.get("distance") is None or s.get("duration") is None:
        return None
    out = {"distance_m": float(s["distance"]), "duration_s": float(s["duration"]),
           "taxi_won": int(fare.get("taxi") or 0) or None, "toll_won": int(fare.get("toll") or 0)}
    path = _simplify(_road_path(routes[0]))
    if len(path) >= 2:
        out["path"] = path
    return out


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
