"""따릉이 실시간 대여 가능 대수 캐시 (서울 공공자전거 실시간 대여정보 bikeList).

- 키는 환경변수 SEOUL_API_KEY. 없거나 호출이 실패하면 조용히 '모름'(None)으로 둔다. 키는 로그·예외 메시지에 남기지 않는다.
- 약 3분 캐시(TTL). 만료되면 요청이 들어올 때 백그라운드 스레드가 새로 받아 온다(계획 요청을 막지 않는다).
  새로 받는 동안과 실패했을 때는 이전 값을 STALE_MAX_S(15분)까지만 쓰고, 그보다 오래되면 '모름'.
- 한 번 새로 받을 때 호출은 1~1000, 1001~2000, 2001~3000 세 쪽(약 2,700곳)이다. 한 쪽이라도 실패하면 이번 갱신은 버리고 60초 뒤 다시 한다.
- 대여소 번호(이름 앞 '102.' 의 102)를 열쇠로 쓴다. bike_docks.json·transit.json 의 id 'OA13252-102' 끝 숫자와 같다.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime
from typing import Callable

from . import geo

TTL_S = 180.0
STALE_MAX_S = 900.0
RETRY_S = 60.0                 # 실패 뒤 다시 시도하기까지
COLD_WAIT_S = 3.0              # 값이 하나도 없는 첫 요청이 갱신을 기다려 주는 최대 시간
PAGE = 1000
PAGES = 3                      # 약 2,700곳 → 3쪽이면 충분. 호출 수의 상한이기도 하다
TIMEOUT_S = 5.0
URL = "http://openapi.seoul.go.kr:8088/{key}/json/bikeList/{a}/{b}/"
SOON_MIN = 60.0                # 출발이 이 안(분)일 때만 '지금 대수'를 믿는다

_lock = threading.Lock()
_state: dict = {"at": 0.0, "counts": {}, "fail_at": 0.0, "busy": False, "calls": 0}
_done = threading.Event()
_fetcher: Callable[[int, int], list[dict]] | None = None   # 테스트용: (a, b) -> bikeList row 목록


def _key() -> str:
    return (os.environ.get("SEOUL_API_KEY") or "").strip()


def enabled() -> bool:
    """NCHALO_BIKE_LIVE=0 이면 끈다. 테스트용 fetcher 가 있으면 켠다."""
    if _fetcher is not None:
        return True
    return os.environ.get("NCHALO_BIKE_LIVE", "1").strip().lower() not in ("0", "off", "false", "no") and bool(_key())


def set_fetcher(fn: Callable[[int, int], list[dict]] | None) -> None:
    """테스트에서 실제 호출 대신 쓸 함수를 끼운다. None 이면 원래대로."""
    global _fetcher
    _fetcher = fn
    reset()


def reset() -> None:
    with _lock:
        _state.update({"at": 0.0, "counts": {}, "fail_at": 0.0, "busy": False, "calls": 0})
    _done.clear()


def calls() -> int:
    return _state["calls"]


def _http_page(a: int, b: int) -> list[dict]:
    with urllib.request.urlopen(URL.format(key=_key(), a=a, b=b), timeout=TIMEOUT_S) as f:
        body = json.loads(f.read().decode("utf-8"))
    return (body.get("rentBikeStatus") or {}).get("row") or []


def parse(rows: list[dict]) -> dict[int, int]:
    out: dict[int, int] = {}
    for r in rows:
        m = re.match(r"\s*(\d+)\.", str(r.get("stationName") or ""))
        if not m:
            continue
        try:
            out[int(m.group(1))] = max(0, int(r.get("parkingBikeTotCnt")))
        except (TypeError, ValueError):
            continue
    return out


def _refresh() -> None:
    fetch = _fetcher or _http_page
    counts: dict[int, int] = {}
    ok = True
    try:
        for i in range(PAGES):
            a = i * PAGE + 1
            _state["calls"] += 1
            rows = fetch(a, a + PAGE - 1)
            counts.update(parse(rows))
            if len(rows) < PAGE:
                break
    except Exception:                       # 키·네트워크·형식 어느 쪽이든 조용히 '모름'. 메시지에 키가 섞일 수 있어 남기지 않는다
        ok = False
    with _lock:
        if ok and counts:
            _state.update({"at": time.time(), "counts": counts, "fail_at": 0.0})
        else:
            _state["fail_at"] = time.time()
        _state["busy"] = False
    _done.set()


def _snapshot() -> tuple[dict[int, int], float] | None:
    """({대여소 번호: 대수}, 받은 시각 epoch) 또는 None(모름). 만료됐으면 백그라운드 갱신을 시작한다."""
    if not enabled():
        return None
    now = time.time()
    start = False
    with _lock:
        age = now - _state["at"] if _state["at"] else None
        if (age is None or age > TTL_S) and not _state["busy"] and now - _state["fail_at"] >= RETRY_S:
            _state["busy"] = True
            start = True
            if age is None:
                _done.clear()
    if start:
        threading.Thread(target=_refresh, name="bike-live", daemon=True).start()
    if _state["at"] == 0.0 and (start or _state["busy"]):
        _done.wait(COLD_WAIT_S)             # 첫 값이 없을 때만 잠깐 기다린다
    with _lock:
        if _state["at"] and time.time() - _state["at"] <= STALE_MAX_S:
            return _state["counts"], _state["at"]
    return None


def dock_no(dock: dict) -> int | None:
    m = re.search(r"(\d+)$", str((dock or {}).get("id") or ""))
    return int(m.group(1)) if m else None


def avail(dock: dict, when=None) -> tuple[int | None, str | None]:
    """대여소 dock 의 지금 자전거 수와 기준 시각(ISO KST). 모르면 (None, None).

    when(출발 시각)이 지금부터 SOON_MIN 분보다 뒤면 지금 대수는 의미가 없어 모른다고 본다.
    """
    if when is not None:
        try:
            if (geo.parse_iso(when) - geo.now_kst()).total_seconds() / 60.0 > SOON_MIN:
                return None, None
        except (TypeError, ValueError):
            return None, None
    snap = _snapshot()
    n = dock_no(dock)
    if snap is None or n is None or n not in snap[0]:
        return None, None
    return snap[0][n], geo.iso(datetime.fromtimestamp(snap[1], geo.KST))
