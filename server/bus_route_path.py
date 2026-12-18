"""서울 버스 노선 실제 모양(12-19 사용자 신고: "버스만 경로에 들어가면 직선"). 공공데이터포털 15000193 서울특별시_노선정보조회.

카카오 대중교통 버스 path 는 20km 노선도 점 7~8개, 서울시 환승경로는 탄 곳·내린 곳 두 점뿐이라 지도에 직선으로 보였다.
버스 번호로 노선 ID 를 찾고, 노선 전체 좌표(정류장 사이 도로 모양)를 받아 탄 곳~내린 곳만 잘라 쓴다.

  GET http://ws.bus.go.kr/api/rest/busRouteInfo/getBusRouteList?serviceKey=&strSrch=번호&resultType=json
      → msgBody.itemList[{busRouteId, busRouteNm, ...}]
  GET http://ws.bus.go.kr/api/rest/busRouteInfo/getRoutePath?serviceKey=&busRouteId=&resultType=json
      → msgBody.itemList[{no, gpsX(경도), gpsY(위도), posX, posY}]

- 서울 노선 목록에 없는 번호(경기 광역·M·G·좌석 등)는 경기도_버스노선 조회 v2(apis.data.go.kr/6410000/busrouteservice/v2:
  getBusRouteListv2 keyword → routeId, getBusRouteLineListv2 routeId → [{lineSeq, x, y}])로 찾는다.
- 키: DATA_GO_KR_KEY(버스 도착정보와 같은 키). 이 서비스에 활용신청이 안 된 키면 not_approved → 1시간 쉬고, 엔진은 다음 방법
  (자동차 도로로 이은 근사 → 보행망 근사)으로 그린다. 직선 두 점으로 돌아가지 않는다.
- 노선 좌표는 바뀌지 않으므로 노선 ID·좌표를 메모리 + SQLite(BUS_ROUTE_CACHE_PATH, 없으면 NCHALO_DB_PATH 옆 bus_routes.db)에
  30일 둔다. 같은 노선은 다시 묻지 않는다. 두 곳 모두에 없는 번호는 None → 근사.
- 하루 호출 상한 BUS_ROUTE_DAILY_LIMIT(기본 600). 키는 로그·예외에 남기지 않는다.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

log = logging.getLogger("nchalo.server")

LIST_URL = "http://ws.bus.go.kr/api/rest/busRouteInfo/getBusRouteList"
PATH_URL = "http://ws.bus.go.kr/api/rest/busRouteInfo/getRoutePath"
GG_LIST_URL = "https://apis.data.go.kr/6410000/busrouteservice/v2/getBusRouteListv2"      # 경기도_버스노선 조회 v2
GG_LINE_URL = "https://apis.data.go.kr/6410000/busrouteservice/v2/getBusRouteLineListv2"
DATASET = "공공데이터포털 15000193 서울특별시_노선정보조회 서비스"
TTL_S = 30 * 24 * 3600
MISS_TTL_S = 24 * 3600            # 서울 노선이 아닌 번호(경기 버스 등)
NOT_APPROVED_S = 3600
FAIL_BREAK_S = 600
FAIL_TRIPS = 3
SNAP_M = 350.0                    # 탄 곳·내린 곳이 노선 좌표에서 이보다 멀면 다른 노선으로 본다
DETOUR = 3.0                      # 자른 노선 길이가 직선의 이 배(+1.5km)를 넘으면 버린다(방향 반대 등)
KST = timezone(timedelta(hours=9))

_lock = threading.Lock()
_mem: dict[str, tuple[float, Any]] = {}
_state = {"day": "", "calls": 0, "until": 0.0, "fails": 0, "reason": None}


class NotApproved(Exception):
    """키가 15000193 에 활용 승인되지 않음."""


def reset() -> None:
    with _lock:
        _mem.clear()
        _state.update(day="", calls=0, until=0.0, fails=0, reason=None)


def status() -> dict:
    return {"dataset": DATASET, "calls_today": _state["calls"], "blocked": time.time() < _state["until"],
            "reason": _state["reason"]}


# ------------------------------------------------------------------ 순수 함수(테스트 대상)
def norm_no(name: str) -> str:
    """'N31(심야)' → 'N31', '9302하남' 처럼 뒤에 붙은 지역명·괄호는 뗀다. 숫자·영문·하이픈만."""
    s = re.sub(r"\(.*?\)", "", str(name or "")).strip()
    m = re.search(r"[A-Za-z]*\d+(?:-\d+)?[A-Za-z]?", s)
    if m:
        return m.group(0)
    return re.sub(r"\s+", "", s)


def _rows(j: dict) -> list[dict]:
    body = (j or {}).get("msgBody") or {}
    rows = body.get("itemList") or []
    rows = rows if isinstance(rows, list) else [rows]
    return [r for r in rows if isinstance(r, dict)]


def _head(j: dict) -> str:
    return str(((j or {}).get("msgHeader") or {}).get("headerCd", ""))


def check(j: dict) -> list[dict]:
    """응답 머리 확인 → itemList. 미승인(headerCd 7·30)은 NotApproved, 결과 없음(4)은 []."""
    code = _head(j)
    if code in ("7", "30"):
        raise NotApproved(code)
    if code == "4":
        return []
    if code not in ("0", ""):
        raise RuntimeError(f"headerCd={code}")
    return _rows(j)


def gg_check(j: dict, key: str) -> list[dict]:
    """경기 v2 응답 → msgBody[key] 목록(하나면 dict 로 온다). resultCode 0 정상, 4 결과 없음."""
    r = (j or {}).get("response") or j or {}
    code = str((r.get("msgHeader") or {}).get("resultCode", ""))
    if code in ("4", "04"):
        return []
    if code not in ("0", "00", ""):
        if code in ("30", "20", "7"):
            raise NotApproved(code)
        raise RuntimeError(f"resultCode={code}")
    rows = (r.get("msgBody") or {}).get(key) or []
    rows = rows if isinstance(rows, list) else [rows]
    return [x for x in rows if isinstance(x, dict)]


def gg_pick(rows: list[dict], no: str) -> str | None:
    want = norm_no(no)
    for r in rows:
        if norm_no(r.get("routeName")) == want and str(r.get("routeId") or "").strip():
            return str(r["routeId"]).strip()
    return None


def gg_line(rows: list[dict]) -> list[list[float]]:
    """경기 v2 busRouteLineList[{lineSeq, x, y}] → [[lat, lng], …]."""
    return parse_path([{"no": r.get("lineSeq"), "gpsX": r.get("x"), "gpsY": r.get("y")} for r in rows])


def pick_route(rows: list[dict], no: str) -> str | None:
    """노선 목록에서 번호가 꼭 같은 노선 ID. 없으면 None(경기 버스 등)."""
    want = norm_no(no)
    for r in rows:
        if norm_no(r.get("busRouteNm")) == want and str(r.get("busRouteId") or "").strip():
            return str(r["busRouteId"]).strip()
    return None


def parse_path(rows: list[dict]) -> list[list[float]]:
    """getRoutePath itemList → [[lat, lng], …](no 순서)."""
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    pts = []
    for r in sorted(rows, key=lambda r: num(r.get("no")) or 0):
        x, y = num(r.get("gpsX")), num(r.get("gpsY"))
        if x is not None and y is not None and 33 < y < 39 and 124 < x < 132:
            pts.append([round(y, 6), round(x, 6)])
    return pts


def _m(a, b) -> float:
    k = math.cos(math.radians((a[0] + b[0]) / 2.0))
    return math.hypot((a[0] - b[0]) * 111195.0, (a[1] - b[1]) * 111195.0 * k)


def _nearest(line: list, p, start: int = 0) -> tuple[int, float]:
    best, bi = float("inf"), -1
    for i in range(start, len(line)):
        d = _m(line[i], p)
        if d < best:
            best, bi = d, i
    return bi, best


def slice_path(line: list, board, alight) -> list[list[float]] | None:
    """노선 전체 좌표에서 탄 곳 → 내린 곳 구간만. 순환·회차 노선은 내린 곳을 탄 곳 뒤에서 찾고, 없으면 처음으로 돌아 이어 붙인다.
    탄 곳·내린 곳이 노선에서 SNAP_M 넘게 떨어지거나 자른 길이가 터무니없으면 None."""
    if not line or len(line) < 2:
        return None
    ia, da = _nearest(line, board)
    if da > SNAP_M:
        return None
    ib, db = _nearest(line, alight, ia + 1)
    if ib < 0 or db > SNAP_M:
        ib, db = _nearest(line, alight, 0)
        if db > SNAP_M or ib == ia:
            return None
        seg = line[ia:] + line[:ib + 1]           # 순환 노선: 끝에서 처음으로 돈다
    else:
        seg = line[ia:ib + 1]
    if len(seg) < 2:
        return None
    straight = _m(board, alight)
    if sum(_m(p, q) for p, q in zip(seg, seg[1:])) > straight * DETOUR + 1500.0:
        return None
    return [list(map(float, board))] + seg + [list(map(float, alight))]


# ------------------------------------------------------------------ 저장소
def _store_path() -> str | None:
    p = (os.environ.get("BUS_ROUTE_CACHE_PATH") or "").strip()
    if p in ("off", "0"):
        return None
    if p:
        return p
    db = (os.environ.get("NCHALO_DB_PATH") or "").strip()
    return os.path.join(os.path.dirname(db), "bus_routes.db") if db and os.path.dirname(db) else None


def _conn() -> sqlite3.Connection | None:
    path = _store_path()
    if not path:
        return None
    try:
        c = sqlite3.connect(path, timeout=2.0)
        c.execute("CREATE TABLE IF NOT EXISTS bus_route (k TEXT PRIMARY KEY, exp REAL, v TEXT)")
        return c
    except Exception as e:  # noqa: BLE001 - 저장소가 없어도 메모리로 돈다
        log.warning("bus_route: 캐시 저장소 열기 실패 (%s)", type(e).__name__)
        return None


def _get(k: str):
    now = time.time()
    with _lock:
        hit = _mem.get(k)
        if hit and hit[0] > now:
            return True, hit[1]
    c = _conn()
    if c is None:
        return False, None
    try:
        with c:
            row = c.execute("SELECT exp, v FROM bus_route WHERE k = ?", (k,)).fetchone()
        if row and row[0] > now:
            val = json.loads(row[1])
            with _lock:
                _mem[k] = (row[0], val)
            return True, val
    except Exception:  # noqa: BLE001
        pass
    finally:
        c.close()
    return False, None


def _put(k: str, val, ttl: float) -> None:
    exp = time.time() + ttl
    with _lock:
        _mem[k] = (exp, val)
    c = _conn()
    if c is None:
        return
    try:
        with c:
            c.execute("INSERT OR REPLACE INTO bus_route (k, exp, v) VALUES (?, ?, ?)", (k, exp, json.dumps(val)))
    except Exception as e:  # noqa: BLE001
        log.warning("bus_route: 캐시 저장 실패 (%s)", type(e).__name__)
    finally:
        c.close()


# ------------------------------------------------------------------ 조회
def make_lookup(get_json: Callable[[str, dict], dict], limit: int | None = None,
                get_gg: Callable[[str, dict], dict] | None = None) -> Callable:
    """get_json(url, params) → 서울 응답 JSON, get_gg(url, params) → 경기 v2 응답 JSON(미승인이면 NotApproved 를 던져도 된다).
    반환: line(bus_no, path) → 탄 곳~내린 곳 노선 좌표 [[lat,lng],…] 또는 None.
    서울 노선 목록에 없는 번호(경기 광역·M·G·좌석 등)는 경기도_버스노선 조회 v2 로 찾는다."""
    lim = limit if limit is not None else int(os.environ.get("BUS_ROUTE_DAILY_LIMIT", "600"))

    def ask(url: str, params: dict, fetch=None, parse=check):
        now = time.time()
        day = datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d")
        with _lock:
            if now < _state["until"]:
                return None
            if _state["day"] != day:
                _state.update(day=day, calls=0)
            if _state["calls"] >= lim:
                return None
            _state["calls"] += 1
        try:
            rows = parse((fetch or get_json)(url, params))
        except NotApproved:
            with _lock:
                _state.update(until=now + NOT_APPROVED_S, reason="not_approved", fails=0)
            log.info("bus_route: %s 미승인 → 1시간 근사 경로", DATASET)
            return None
        except Exception as e:  # noqa: BLE001 - 키가 든 URL 은 남기지 않는다
            with _lock:
                _state["fails"] += 1
                if _state["fails"] >= FAIL_TRIPS:
                    _state.update(until=now + FAIL_BREAK_S, reason="failures", fails=0)
            log.info("bus_route: 조회 실패 (%s)", type(e).__name__)
            return None
        with _lock:
            _state.update(fails=0, reason=None)
        return rows

    def route_id(no: str) -> str | None:
        """서울 노선 ID, 없으면 'gg:<경기 노선 ID>'."""
        k = f"id:{no}"
        ok, val = _get(k)
        if ok and val:
            return val
        if not ok:
            rows = ask(LIST_URL, {"strSrch": no})
            if rows is None:
                return None                               # 막힘·실패: 기억하지 않는다(풀리면 다시 묻는다)
            rid = pick_route(rows, no)
            _put(k, rid or "", TTL_S if rid else MISS_TTL_S)
            if rid:
                return rid
        if get_gg is None:
            return None
        gk = f"gid:{no}"
        ok, val = _get(gk)
        if ok:
            return f"gg:{val}" if val else None
        rows = ask(GG_LIST_URL, {"keyword": no}, get_gg, lambda j: gg_check(j, "busRouteList"))
        if rows is None:
            return None
        gid = gg_pick(rows, no)
        _put(gk, gid or "", TTL_S if gid else MISS_TTL_S)
        return f"gg:{gid}" if gid else None

    def full_path(rid: str) -> list | None:
        k = f"path:{rid}"
        ok, val = _get(k)
        if ok:
            return val or None
        if rid.startswith("gg:"):
            rows = ask(GG_LINE_URL, {"routeId": rid[3:]}, get_gg, lambda j: gg_check(j, "busRouteLineList"))
            pts = gg_line(rows) if rows is not None else None
        else:
            rows = ask(PATH_URL, {"busRouteId": rid})
            pts = parse_path(rows) if rows is not None else None
        if pts is None:
            return None
        _put(k, pts if len(pts) >= 2 else [], TTL_S if len(pts) >= 2 else MISS_TTL_S)
        return pts if len(pts) >= 2 else None

    def line(bus_no: str, path: list) -> list | None:
        no = norm_no(bus_no)
        if not no or not isinstance(path, list) or len(path) < 2:
            return None
        rid = route_id(no)
        if not rid:
            return None
        full = full_path(rid)
        if not full:
            return None
        return slice_path(full, path[0], path[-1])

    line.status = status
    return line
