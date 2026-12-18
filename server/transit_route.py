"""ODsay 대중교통 길찾기 (#258). engine.transit_route 에 꽂는다(server/live_hooks.py).

`GET https://api.odsay.com/v1/api/searchPubTransPathT?SX=경도&SY=위도&EX=경도&EY=위도&apiKey=...`
- 키: 환경변수 ODSAY_API_KEY(Fly 비밀값). 웹 플랫폼 키라 `Referer` 헤더가 등록 도메인이어야 한다
  (ODSAY_REFERER, 기본 https://nchalo-seoul-night.fly.dev). 키에 '+' 등이 있어 quote(safe='')로 넣는다.
- 응답: result.path[].info(totalTime·payment·busTransitCount·subwayTransitCount·firstStartStation·lastEndStation),
  subPath[](trafficType 1 지하철·2 버스·3 도보, sectionTime, distance, stationCount, startName/endName,
  startX/startY/endX/endY, lane[name|busNo, subwayCode], passStopList.stations[x,y,stationName]).
- 오류는 `error`(객체 또는 목록, code·msg|message)로 온다 → None(엔진이 근사로 계산).
- 3초 제한, 캐시: 좌표 소수 3자리 + 출발 10분 단위로 30분, 실패는 5분. 키는 로그·예외·응답에 남기지 않는다.
- 한도 보호(차단기): 하루 호출 상한(ODSAY_DAILY_LIMIT, 기본 900) · 하루 한도 오류(코드에 limit·quota·exceed)
  → 자정(KST)까지 · 인증 오류(HTTP 401·403, 코드에 auth·key) 1시간 · 연속 실패 3번 → 10분 동안 호출하지 않는다.
  막힌 동안 search() 는 None 을 돌려주고, 엔진은 지금처럼 시간표·거리 근사(approx)로 계산한다.
- 429(초당 호출 제한, #318): HTTP 429 나 본문 error.code "429" 는 하루 한도가 아니라 짧은 연달아 호출 제한이다
  (2026-12-18 배포 직후 plan 한 번의 호출 3개가 1초 안에 나가 세 번째가 429 → 예전 코드는 이를 '하루 한도'로 보고
  자정까지 막아 그 뒤 모든 귀가 경로가 approx 가 됐다). 이제 호출 사이를 MIN_GAP_S 만큼 띄우고, 429 면 RETRY_S 뒤
  한 번 다시 묻고, 그래도 429 면 RATE_BREAK_S 동안만 쉰다. 성공 없이 RATE_TRIPS_QUOTA 번 연달아 쉬면 그때 자정까지 막는다.
- 영속 캐시·상태(#324): 하루 호출 수·차단 시각이 메모리에만 있어 배포마다 0 이 됐다(하루 한도를 지키지 못함). 이제 Fly 볼륨의
  SQLite(ODSAY_CACHE_PATH, fly.toml 에서 /data/odsay_cache.db)에 상태와 성공 응답을 둔다. 응답 키는 출발·도착 좌표를
  약 150m 격자로 반올림 + 평일/주말, 7일 동안 쓴다(막힌 동안에도 이 캐시는 쓴다). 경로가 없으면 엔진이 자체 지하철 경로로 간다.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

log = logging.getLogger("nchalo.server")

URL = "https://api.odsay.com/v1/api/searchPubTransPathT"
DEFAULT_REFERER = "https://nchalo-seoul-night.fly.dev"
TIMEOUT_S = 3.0
TTL_S = 30 * 60
FAIL_TTL_S = 5 * 60
BUCKET_MIN = 10
MAX_PATHS = 5
INTERCITY = {4: "train", 5: "express_bus", 6: "intercity_bus", 7: "air"}   # 도시간 subPath.trafficType

DAILY_LIMIT = 900
MIN_GAP_S = 0.35          # 호출 사이 최소 간격(초당 제한 회피)
RETRY_S = 1.2             # 429 뒤 한 번 다시 묻기 전 대기
RATE_BREAK_S = 90         # 429 가 이어지면 이만큼만 쉰다
RATE_TRIPS_QUOTA = 5      # 성공 없이 429 휴식이 이만큼 이어지면 하루 한도로 본다
STREAK_MAX = 3
STREAK_BREAK_S = 10 * 60
AUTH_BREAK_S = 60 * 60
KST = timezone(timedelta(hours=9))
_QUOTA = re.compile(r"limit|quota|exceed|over|초과|한도", re.I)
_RATE = re.compile(r"^-?429$|rate|too.?many|per.?sec", re.I)
_AUTH = re.compile(r"auth|key|401|403", re.I)

_lock = threading.Lock()
_cache: dict[Any, tuple[float, Any]] = {}
_state: dict[str, Any] = {"day": None, "calls": 0, "streak": 0, "until": 0.0, "reason": None, "rate_trips": 0,
                          "last_call": 0.0}
_pace = threading.Lock()
_sleep = time.sleep
GRID_LAT = 0.00135        # 약 150m
GRID_LNG = 0.0017         # 약 150m(위도 37.5°)
PERSIST_TTL_S = 7 * 24 * 3600
_STATE_KEYS = ("day", "calls", "until", "reason", "rate_trips")
_db: dict[str, Any] = {"loaded": False}


class OdsayError(Exception):
    """ODsay 오류 응답(코드만 담는다)."""


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _state.update(day=None, calls=0, streak=0, until=0.0, reason=None, rate_trips=0, last_call=0.0)
        _db["loaded"] = False


# ------------------------------------------------------------------ 영속 저장(Fly 볼륨)
def _store_path() -> str | None:
    """ODSAY_CACHE_PATH(fly.toml: /data/odsay_cache.db). 없으면 메모리만(로컬·테스트)."""
    p = (os.environ.get("ODSAY_CACHE_PATH") or "").strip()
    return None if not p or p in ("off", "0") else p


def _conn() -> sqlite3.Connection | None:
    path = _store_path()
    if not path:
        return None
    try:
        c = sqlite3.connect(path, timeout=2.0)
        c.execute("CREATE TABLE IF NOT EXISTS odsay_cache (k TEXT PRIMARY KEY, exp REAL, v TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS odsay_state (k TEXT PRIMARY KEY, v TEXT)")
        return c
    except Exception as e:  # noqa: BLE001 - 저장소가 없어도 메모리로 돈다
        log.warning("odsay: 캐시 저장소 열기 실패 (%s)", type(e).__name__)
        return None


def _load_state() -> None:
    """(잠금 안에서) 처음 한 번 저장된 하루 호출 수·차단 상태를 읽는다."""
    if _db["loaded"]:
        return
    _db["loaded"] = True
    c = _conn()
    if c is None:
        return
    try:
        with c:
            rows = dict(c.execute("SELECT k, v FROM odsay_state").fetchall())
        for k in _STATE_KEYS:
            if k in rows:
                _state[k] = json.loads(rows[k])
    except Exception as e:  # noqa: BLE001
        log.warning("odsay: 상태 읽기 실패 (%s)", type(e).__name__)
    finally:
        c.close()


def _save_state() -> None:
    c = _conn()
    if c is None:
        return
    try:
        with c:
            c.executemany("INSERT OR REPLACE INTO odsay_state (k, v) VALUES (?, ?)",
                          [(k, json.dumps(_state[k])) for k in _STATE_KEYS])
    except Exception as e:  # noqa: BLE001
        log.warning("odsay: 상태 저장 실패 (%s)", type(e).__name__)
    finally:
        c.close()


def persist_key(origin, dest, depart=None) -> str:
    """출발·도착 약 150m 격자 + 평일(wd)/주말(we)."""
    def g(p):
        return f"{round(float(p[0]) / GRID_LAT)}:{round(float(p[1]) / GRID_LNG)}"
    day = "wd"
    if depart:
        t = depart if isinstance(depart, datetime) else datetime.fromisoformat(str(depart))
        day = "we" if t.weekday() >= 5 else "wd"
    return f"{g(origin)}|{g(dest)}|{day}"


def _persist_get(pk: str) -> dict | None:
    c = _conn()
    if c is None:
        return None
    try:
        with c:
            row = c.execute("SELECT exp, v FROM odsay_cache WHERE k = ?", (pk,)).fetchone()
        return json.loads(row[1]) if row and row[0] > time.time() else None
    except Exception:  # noqa: BLE001
        return None
    finally:
        c.close()


def _persist_put(pk: str, val: dict) -> None:
    c = _conn()
    if c is None:
        return
    try:
        with c:
            now = time.time()
            c.execute("INSERT OR REPLACE INTO odsay_cache (k, exp, v) VALUES (?, ?, ?)",
                      (pk, now + PERSIST_TTL_S, json.dumps(val, ensure_ascii=False)))
            c.execute("DELETE FROM odsay_cache WHERE exp < ?", (now,))
    except Exception as e:  # noqa: BLE001
        log.warning("odsay: 캐시 저장 실패 (%s)", type(e).__name__)
    finally:
        c.close()


def _limit() -> int:
    try:
        return max(0, int(os.environ.get("ODSAY_DAILY_LIMIT") or DAILY_LIMIT))
    except ValueError:
        return DAILY_LIMIT


def _next_midnight(now: float) -> float:
    d = datetime.fromtimestamp(now, KST).date() + timedelta(days=1)
    return datetime(d.year, d.month, d.day, tzinfo=KST).timestamp()


def _admit(now: float) -> bool:
    """호출해도 되는지(잠금 안에서). 날짜가 바뀌면 하루 호출 수를 비운다."""
    day = datetime.fromtimestamp(now, KST).date().isoformat()
    if _state["day"] != day:
        _state.update(day=day, calls=0)
        if _state["reason"] in ("quota", "daily_limit"):
            _state.update(until=0.0, reason=None)
    if _state["until"] > now:
        return False
    if _state["calls"] >= _limit():
        _state.update(until=_next_midnight(now), reason="daily_limit")
        log.warning("odsay: 하루 호출 상한 %d 도달 → 자정까지 근사 경로", _limit())
        return False
    _state["calls"] += 1
    return True


def _trip(reason: str, now: float) -> None:
    if reason == "rate":
        _state["rate_trips"] += 1
        if _state["rate_trips"] >= RATE_TRIPS_QUOTA:
            reason = "quota"
    breaks = {"auth": AUTH_BREAK_S, "rate": RATE_BREAK_S}
    until = _next_midnight(now) if reason == "quota" else now + breaks.get(reason, STREAK_BREAK_S)
    _state.update(until=until, reason=reason, streak=0)
    log.warning("odsay: 호출 중단(%s) → %s 까지 근사 경로", reason,
                datetime.fromtimestamp(until, KST).strftime("%m-%d %H:%M"))


def _classify(code: str) -> str | None:
    if _RATE.search(code):
        return "rate"
    if _QUOTA.search(code):
        return "quota"
    if _AUTH.search(code):
        return "auth"
    return None


def status() -> dict:
    """운영 화면용 상태(키 값은 없다)."""
    now = time.time()
    with _lock:
        _load_state()
        blocked = _state["until"] > now
        return {"enabled": bool(_key()), "calls_today": _state["calls"], "daily_limit": _limit(),
                "blocked": blocked, "blocked_reason": _state["reason"] if blocked else None,
                "blocked_until": datetime.fromtimestamp(_state["until"], KST).isoformat() if blocked else None,
                "persistent": bool(_store_path()),
                "fallback": "카카오 대중교통이 1순위(ODsay 는 12-19 부터 쓰지 않음) → 서울시 환승경로 → 자체 지하철 경로(local) → 시간표·거리 근사(approx)"}


# ODsay 를 아예 쓰지 않는다(12-19 결정). 키가 있어도 부르지 않고 저장해 둔 응답도 쓰지 않는다.
# 대중교통은 카카오 → 서울시 환승경로 → 자체 지하철 경로 → 근사 순서로 간다. 다시 켜려면 NCHALO_ODSAY=1(시험용).
def enabled() -> bool:
    return os.environ.get("NCHALO_ODSAY", "0") == "1"


def _key() -> str:
    if not enabled():
        return ""
    return (os.environ.get("ODSAY_API_KEY") or "").strip()


def build_url(sx: float, sy: float, ex: float, ey: float, key: str) -> str:
    return (f"{URL}?SX={sx:.6f}&SY={sy:.6f}&EX={ex:.6f}&EY={ey:.6f}"
            f"&apiKey={urllib.parse.quote(key, safe='')}")


def _http_get(url: str, headers: dict | None = None, timeout: float = TIMEOUT_S) -> dict:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 주소
        return json.loads(resp.read().decode("utf-8"))


def cache_key(origin, dest, depart=None) -> tuple:
    o = (round(float(origin[0]), 3), round(float(origin[1]), 3))
    d = (round(float(dest[0]), 3), round(float(dest[1]), 3))
    b = None
    if depart:
        t = depart if isinstance(depart, datetime) else datetime.fromisoformat(str(depart))
        b = t.strftime("%Y-%m-%dT%H:") + f"{t.minute // BUCKET_MIN * BUCKET_MIN:02d}"
    return ("odsay", o, d, b)


def search(origin, dest, depart=None) -> dict | None:
    """origin/dest=(lat,lng) → {"paths":[...]} 또는 None(키 없음·오류·결과 없음)."""
    key = _key()
    if not key:
        return None
    ck = cache_key(origin, dest, depart)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(ck)
        if hit and hit[0] > now:
            return hit[1]
    pk = persist_key(origin, dest, depart)
    got = _persist_get(pk)
    if got:                                              # 볼륨 캐시(7일): 막힌 동안에도 쓴다
        with _lock:
            _cache[ck] = (time.monotonic() + TTL_S, got)
        return got
    with _lock:
        _load_state()
        ok = _admit(time.time())
        _save_state()
        if not ok:
            return None   # 막힘: 캐시에 실패로 남기지 않는다(풀리면 바로 다시 묻는다)
    val, hard = None, False
    for attempt in (0, 1):
        val, hard, kind = _call_once(ck, key)
        if kind != "rate" or attempt:
            break
        _sleep(RETRY_S)                                   # 초당 제한: 잠깐 쉬고 한 번만 다시
        with _lock:
            ok = _admit(time.time())
            _save_state()
            if not ok:
                break
    with _lock:
        if val:
            _state.update(streak=0, rate_trips=0)
        elif kind:
            _trip(kind, time.time())
        elif hard:
            _state["streak"] += 1
            if _state["streak"] >= STREAK_MAX:
                _trip("streak", time.time())
        else:
            _state["streak"] = 0   # 결과 없음 같은 정상 오류는 연속 실패로 세지 않는다
        _save_state()
    with _lock:
        if val or not kind:      # 한도·인증 차단은 캐시에 실패로 남기지 않는다(풀리면 바로 다시 묻는다)
            _cache[ck] = (time.monotonic() + (TTL_S if val else FAIL_TTL_S), val)
    if val:
        _persist_put(pk, val)
    return val


def _call_once(ck, key) -> tuple[dict | None, bool, str | None]:
    """한 번 묻는다 → (결과|None, 연결 실패 여부, 차단 종류 rate|quota|auth|None). 호출 사이는 MIN_GAP_S 띄운다."""
    with _pace:
        gap = MIN_GAP_S - (time.monotonic() - _state["last_call"])
        if gap > 0:
            _sleep(gap)
        _state["last_call"] = time.monotonic()
    try:
        url = build_url(ck[1][1], ck[1][0], ck[2][1], ck[2][0], key)
        ref = (os.environ.get("ODSAY_REFERER") or DEFAULT_REFERER).strip()
        return parse(_http_get(url, {"Referer": ref}, TIMEOUT_S)), False, None
    except OdsayError as e:
        log.warning("odsay: 오류 응답 (%s)", e)
        return None, False, _classify(str(e))
    except urllib.error.HTTPError as e:
        log.warning("odsay: HTTP %s", e.code)
        return None, True, "rate" if e.code == 429 else "auth" if e.code in (401, 403) else None
    except Exception as e:  # noqa: BLE001 - URL(키)이 새지 않게 예외 종류만 남긴다
        log.warning("odsay: 조회 실패 (%s)", type(e).__name__)
        return None, True, None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _error(j) -> str | None:
    e = j.get("error") if isinstance(j, dict) else None
    if not e:
        return None
    e = e[0] if isinstance(e, list) and e else e
    if isinstance(e, dict):
        return re.sub(r"[^\w-]", "", str(e.get("code") or "error"))[:24]   # 메시지는 남기지 않는다
    return "error"


def _digits(v) -> str | None:
    """'24-123' → '24123'. 숫자가 없으면 None."""
    s = re.sub(r"\D", "", str(v if v is not None else ""))
    return s or None


def _section(sp: dict) -> dict | None:
    tt = int(_num(sp.get("trafficType")) or 0)
    kind = {1: "subway", 2: "bus", 3: "walk", **INTERCITY}.get(tt)
    if kind is None:
        return None
    out = {"mode": kind, "minutes": _num(sp.get("sectionTime")) or 0.0,
           "distance_m": _num(sp.get("distance")) or 0.0}
    if kind == "walk":
        return out
    if tt in INTERCITY:          # 도시간 결과(열차·고속·시외·항공): 이름과 양 끝만(엔진은 귀가 지하철로 쓰지 않는다)
        out.update({"lines": [], "start": sp.get("startName"), "end": sp.get("endName"), "stations": 0,
                    "subway_code": None, "path": [[y, x] for x, y in ((_num(sp.get("startX")), _num(sp.get("startY"))),
                                                                      (_num(sp.get("endX")), _num(sp.get("endY"))))
                                                  if x is not None and y is not None]})
        return out
    lanes = [ln for ln in sp.get("lane") or [] if isinstance(ln, dict)]
    names = [str(ln.get("name") if kind == "subway" else ln.get("busNo") or ln.get("name") or "") for ln in lanes]
    out.update({"lines": [n for n in names if n], "start": sp.get("startName"), "end": sp.get("endName"),
                "stations": int(_num(sp.get("stationCount")) or 0),
                "subway_code": lanes[0].get("subwayCode") if lanes and kind == "subway" else None})
    if sp.get("way"):                                        # 방면(지하철: 다음 역 쪽), 출구 번호(있을 때만)
        out["direction"] = str(sp["way"])
    for src, dst in (("endExitNo", "exit_no"), ("startExitNo", "start_exit_no")):
        if str(sp.get(src) or "").strip():
            out[dst] = str(sp[src]).strip()
    if kind == "bus" and lanes and _num(lanes[0].get("type")) is not None:
        out["bus_type"] = int(_num(lanes[0].get("type")))   # 11 간선·12 지선·14 광역 등(노선 색, #296)
    if kind == "bus":                                        # 실시간 도착 조회용 ID(#321): 서울 노선ID·정류소 고유번호
        ids = {"bus_route_id": _digits(lanes[0].get("busLocalBlID")) if lanes else None,
               "bus_city": _digits(lanes[0].get("busCityCode")) if lanes else None,
               "ars_id": _digits(sp.get("startArsID")), "station_id": _digits(sp.get("startLocalStationID"))}
        out.update({k: v for k, v in ids.items() if v})
    pts = []
    for s in ((sp.get("passStopList") or {}).get("stations") or []):
        x, y = _num((s or {}).get("x")), _num((s or {}).get("y"))
        if x is not None and y is not None:
            pts.append([y, x])
    if not pts:
        for xs, ys in (("startX", "startY"), ("endX", "endY")):
            x, y = _num(sp.get(xs)), _num(sp.get(ys))
            if x is not None and y is not None:
                pts.append([y, x])
    out["path"] = pts
    return out


def parse(j: dict) -> dict | None:
    err = _error(j)
    if err:
        raise OdsayError(err)
    paths = ((j or {}).get("result") or {}).get("path") or []
    out = []
    for p in paths[:MAX_PATHS]:
        info = (p or {}).get("info") or {}
        if _num(info.get("totalTime")) is None:
            continue
        secs = [s for s in (_section(sp) for sp in p.get("subPath") or [] if isinstance(sp, dict)) if s]
        out.append({"total_min": _num(info["totalTime"]), "fare_won": int(_num(info.get("payment")) or 0),
                    "bus_transfers": int(_num(info.get("busTransitCount")) or 0),
                    "subway_transfers": int(_num(info.get("subwayTransitCount")) or 0),
                    "first": info.get("firstStartStation"), "last": info.get("lastEndStation"),
                    "sections": secs})
    return {"paths": out} if out else None
