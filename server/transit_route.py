"""ODsay 대중교통 길찾기 (#258). engine.transit_route 에 꽂는다(server/live_hooks.py).

`GET https://api.odsay.com/v1/api/searchPubTransPathT?SX=경도&SY=위도&EX=경도&EY=위도&apiKey=...`
- 키: 환경변수 ODSAY_API_KEY(Fly 비밀값). 웹 플랫폼 키라 `Referer` 헤더가 등록 도메인이어야 한다
  (ODSAY_REFERER, 기본 https://nchalo-seoul-night.fly.dev). 키에 '+' 등이 있어 quote(safe='')로 넣는다.
- 응답: result.path[].info(totalTime·payment·busTransitCount·subwayTransitCount·firstStartStation·lastEndStation),
  subPath[](trafficType 1 지하철·2 버스·3 도보, sectionTime, distance, stationCount, startName/endName,
  startX/startY/endX/endY, lane[name|busNo, subwayCode], passStopList.stations[x,y,stationName]).
- 오류는 `error`(객체 또는 목록, code·msg|message)로 온다 → None(엔진이 근사로 계산).
- 3초 제한, 캐시: 좌표 소수 3자리 + 출발 10분 단위로 30분, 실패는 5분. 키는 로그·예외·응답에 남기지 않는다.
- 한도 보호(차단기): 하루 호출 상한(ODSAY_DAILY_LIMIT, 기본 900) · 한도/인증 오류(HTTP 429·401·403, 코드에
  limit·quota·exceed·auth·key) → 자정(KST)까지 · 인증 오류 1시간 · 연속 실패 3번 → 10분 동안 호출하지 않는다.
  막힌 동안 search() 는 None 을 돌려주고, 엔진은 지금처럼 시간표·거리 근사(approx)로 계산한다.
"""
from __future__ import annotations

import json
import logging
import os
import re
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

DAILY_LIMIT = 900
STREAK_MAX = 3
STREAK_BREAK_S = 10 * 60
AUTH_BREAK_S = 60 * 60
KST = timezone(timedelta(hours=9))
_QUOTA = re.compile(r"limit|quota|exceed|over|429", re.I)
_AUTH = re.compile(r"auth|key|401|403", re.I)

_lock = threading.Lock()
_cache: dict[Any, tuple[float, Any]] = {}
_state: dict[str, Any] = {"day": None, "calls": 0, "streak": 0, "until": 0.0, "reason": None}


class OdsayError(Exception):
    """ODsay 오류 응답(코드만 담는다)."""


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _state.update(day=None, calls=0, streak=0, until=0.0, reason=None)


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
    until = _next_midnight(now) if reason == "quota" else now + (AUTH_BREAK_S if reason == "auth" else STREAK_BREAK_S)
    _state.update(until=until, reason=reason, streak=0)
    log.warning("odsay: 호출 중단(%s) → %s 까지 근사 경로", reason,
                datetime.fromtimestamp(until, KST).strftime("%m-%d %H:%M"))


def _classify(code: str) -> str | None:
    if _QUOTA.search(code):
        return "quota"
    if _AUTH.search(code):
        return "auth"
    return None


def status() -> dict:
    """운영 화면용 상태(키 값은 없다)."""
    now = time.time()
    with _lock:
        blocked = _state["until"] > now
        return {"enabled": bool(_key()), "calls_today": _state["calls"], "daily_limit": _limit(),
                "blocked": blocked, "blocked_reason": _state["reason"] if blocked else None,
                "blocked_until": datetime.fromtimestamp(_state["until"], KST).isoformat() if blocked else None,
                "fallback": "시간표·거리 근사(approx)"}


def _key() -> str:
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
    with _lock:
        if not _admit(time.time()):
            return None   # 막힘: 캐시에 실패로 남기지 않는다(풀리면 바로 다시 묻는다)
    val, hard = None, False
    try:
        url = build_url(ck[1][1], ck[1][0], ck[2][1], ck[2][0], key)
        ref = (os.environ.get("ODSAY_REFERER") or DEFAULT_REFERER).strip()
        val = parse(_http_get(url, {"Referer": ref}, TIMEOUT_S))
        with _lock:
            _state["streak"] = 0
    except OdsayError as e:
        log.warning("odsay: 오류 응답 (%s)", e)
        kind = _classify(str(e))
        with _lock:
            if kind:
                _trip(kind, time.time())
            else:
                _state["streak"] = 0   # 결과 없음 같은 정상 오류는 연속 실패로 세지 않는다
    except urllib.error.HTTPError as e:
        log.warning("odsay: HTTP %s", e.code)
        kind = "quota" if e.code == 429 else "auth" if e.code in (401, 403) else None
        hard = True
        with _lock:
            if kind:
                _trip(kind, time.time())
            else:
                _state["streak"] += 1
    except Exception as e:  # noqa: BLE001 - URL(키)이 새지 않게 예외 종류만 남긴다
        log.warning("odsay: 조회 실패 (%s)", type(e).__name__)
        hard = True
        with _lock:
            _state["streak"] += 1
    if hard:
        with _lock:
            if _state["streak"] >= STREAK_MAX:
                _trip("streak", time.time())
    with _lock:
        _cache[ck] = (time.monotonic() + (TTL_S if val else FAIL_TTL_S), val)
    return val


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


def _section(sp: dict) -> dict | None:
    tt = int(_num(sp.get("trafficType")) or 0)
    kind = {1: "subway", 2: "bus", 3: "walk"}.get(tt)
    if kind is None:
        return None
    out = {"mode": kind, "minutes": _num(sp.get("sectionTime")) or 0.0,
           "distance_m": _num(sp.get("distance")) or 0.0}
    if kind == "walk":
        return out
    lanes = [ln for ln in sp.get("lane") or [] if isinstance(ln, dict)]
    names = [str(ln.get("name") if kind == "subway" else ln.get("busNo") or ln.get("name") or "") for ln in lanes]
    out.update({"lines": [n for n in names if n], "start": sp.get("startName"), "end": sp.get("endName"),
                "stations": int(_num(sp.get("stationCount")) or 0),
                "subway_code": lanes[0].get("subwayCode") if lanes and kind == "subway" else None})
    if kind == "bus" and lanes and _num(lanes[0].get("type")) is not None:
        out["bus_type"] = int(_num(lanes[0].get("type")))   # 11 간선·12 지선·14 광역 등(노선 색, #296)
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
