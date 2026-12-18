"""카카오맵 대중교통 경로 조회 — ODsay 다음, 서울시 환승경로(#456) 앞의 길찾기(#483).

`GET https://dapi.kakao.com/v2/routing/publictraffic?start_x=경도&start_y=위도&end_x=&end_y=` (`Authorization: KakaoAK <KAKAO_REST_API_KEY>`)
- 2026-07-21 출시, 하루 1,000건 무료(넘으면 10원/건). 카카오 앱 관리에서 "카카오맵 API 활성화"가 되어 있어야 한다.
  활성화 전이면 401·403 → 1시간 쉰다. 무료 쿼터를 다 쓰면 400·code -10 → 자정(KST)까지 쉰다.
- 응답(카카오 개발자 문서의 필드 이름): status(OK·NO_RESULTS·…), routes[].properties{type, totalDistance m, totalTime 초,
  transfers, fare{value}}, routes[].steps[]{properties{type BUS|SUBWAY|WALKING, distance m, time 초, stops[{name}],
  vehicles[{type, name}]}, path{points [[x, y], …]}}. 실제 응답은 운영 키 활성화 전이라 확인하지 못했다.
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
MAX_POINTS = 80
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


def _thin(pts: list) -> list:
    if len(pts) <= MAX_POINTS:
        return pts
    step = (len(pts) - 1) / (MAX_POINTS - 1)
    return [pts[round(i * step)] for i in range(MAX_POINTS)]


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
    out.update({"lines": names, "start": stops[0] if stops else None,
                "end": stops[-1] if stops else None, "stations": max(0, len(stops) - 1), "subway_code": None,
                "path": _thin(pts)})
    if kind == "bus" and veh and str(veh[0].get("type") or "") in BUS_TYPE:
        out["bus_type"] = BUS_TYPE[str(veh[0]["type"])]
    return out


def parse(j: dict) -> dict | None:
    if not isinstance(j, dict) or str(j.get("status") or "").upper() != "OK":
        return None
    out = []
    for r in (j.get("routes") or [])[:MAX_PATHS]:
        pr = (r or {}).get("properties") or {}
        total = _num(pr.get("totalTime"))
        secs = [s for s in (_section(st) for st in (r or {}).get("steps") or [] if isinstance(st, dict)) if s]
        rides = [s for s in secs if s["mode"] != "walk"]
        if total is None or not rides:
            continue
        out.append({"source": "kakao", "total_min": round(total / 60, 1),
                    "fare_won": int(_num((pr.get("fare") or {}).get("value")) or 0),
                    "bus_transfers": sum(1 for s in rides if s["mode"] == "bus"),
                    "subway_transfers": sum(1 for s in rides if s["mode"] == "subway"),
                    "first": rides[0]["start"], "last": rides[-1]["end"], "sections": secs})
    return {"paths": out} if out else None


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


def make_search(get_json: Callable[[dict], dict] = _http_get, limit: int | None = None) -> Callable:
    lim = limit if limit is not None else int(os.environ.get("KAKAO_TRANSIT_DAILY_LIMIT", "900"))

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
            val = parse(get_json(params))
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
    return search
