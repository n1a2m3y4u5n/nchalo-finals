"""실시간 지하철 도착으로 귀가 대기·막차 판단 (#233, 계약 #230).

지하철 귀가 구간의 탑승 시각(마지막 가게 출발 + 역까지 도보)이 지금부터 LIVE_WINDOW_MIN 안이면, 주입된 도착정보
함수(서버가 /api/external/subway 와 같은 ExternalService.subway 를 꽂는다)로 그 역의 실제 다음 열차를 본다.
  - 탈 수 있는 귀가 방향 열차가 있으면 시간표 대기(ASSUMED_WAIT_MIN)를 실제 대기로 바꾸고 live=true, next_trains.
  - 귀가 방향 막차(lstcarAt)가 이미 떠났거나 그 방향 열차가 더 없으면, 걸어갈 수 있는 다른 역 중 실제로 탈 수 있는
    열차가 있는 역으로 바꾸고, 그것도 없으면 택시(집을 알면) 또는 N버스로 바꾼다(switched_from, switch_reason).
더 먼 미래 계획은 시간표를 그대로 두고 live=false. 도착정보 함수가 없으면(엔진 테스트 기본) 패키지를 바꾸지 않는다.
결정적: 함수와 시계(set_fetcher(fn, clock))를 주입하면 같은 입력에 같은 결과.
"""
from __future__ import annotations

import math
import re
from datetime import timedelta
from typing import Callable

from . import carplan, data, geo, homeplan

LIVE_WINDOW_MIN = 20
ASSUMED_WAIT_MIN = 10.0       # homeplan 귀가 구간 시간에 들어 있는 승강장 대기·환승 몫(router: 도보 + 주행 + 10분)
ALT_STATIONS = 2
MAX_WAIT_MIN = 30.0          # 이보다 오래 기다려야 하는 열차는 '탈 수 있는 열차'로 치지 않는다
NEXT_TRAINS = 3
NIGHT_BUS_WON = 2500

_fetch: Callable | None = None   # station_name -> {"trains":[{line,destination,direction,seconds,is_last_train}], "fallback"}
_clock: Callable | None = None


def set_fetcher(fn: Callable | None = None, clock: Callable | None = None) -> None:
    global _fetch, _clock
    _fetch, _clock = fn, clock


def _now():
    return _clock() if _clock else geo.now_kst()


def _station_key(name: str) -> str:
    return re.sub(r"\(.*?\)", "", str(name or "")).strip()


def _get(name: str) -> dict | None:
    try:
        r = _fetch(_station_key(name)) if _fetch else None
    except Exception:  # noqa: BLE001 - 도착정보 실패는 시간표로
        return None
    if not isinstance(r, dict) or r.get("fallback"):
        return None
    return r


def _terminus(train: dict):
    for s in (train.get("destination"), str(train.get("direction") or "").split("행")[0]):
        c = homeplan.TERMINI.get(str(s or "").replace("역", "").strip())
        if c:
            return c
    return None


def _home_trains(st: dict, trains: list[dict], home) -> list[dict]:
    """귀가 방향 열차(종착 좌표를 모르면 남긴다 — 막차가 떠났다고 잘못 판단하지 않도록)."""
    if not home:
        return list(trains)
    b_home = geo.bearing_deg(st, home)
    out = []
    for t in trains:
        c = _terminus(t)
        if c is None or geo.ang_diff(geo.bearing_deg(st, c), b_home) <= homeplan.DIR_TOL_DEG:
            out.append(t)
    return out


def _read(st: dict, feed: dict, home, offset_s: float) -> dict:
    """{"state": "ok"|"gone"|"unknown", "next": train|None, "wait_s", "next_trains"}."""
    trains = [t for t in feed.get("trains") or [] if isinstance(t, dict)]
    mine = sorted(_home_trains(st, trains, home), key=lambda t: t.get("seconds") or 0)
    nxt = [{"line": t.get("line"), "dest": t.get("destination"), "arrive_in_s": int(t.get("seconds") or 0)}
           for t in mine[:NEXT_TRAINS]]
    reach = [t for t in mine if offset_s <= (t.get("seconds") or 0) <= offset_s + MAX_WAIT_MIN * 60]
    if reach:
        return {"state": "ok", "next": reach[0], "wait_s": (reach[0].get("seconds") or 0) - offset_s,
                "next_trains": nxt}
    if not mine or any(t.get("is_last_train") and (t.get("seconds") or 0) < offset_s for t in mine):
        return {"state": "gone", "next": None, "wait_s": None, "next_trains": nxt}
    return {"state": "unknown", "next": None, "wait_s": None, "next_trains": nxt}


def _alt_station(area: str, last: dict, home, t_dep, now, skip: str) -> tuple[dict, dict, float] | None:
    near = sorted((s for s in data.subway(area, margin_km=1.0) or []
                   if s.get("name") != skip and geo.dist_km(last, s) <= homeplan.STATION_RADIUS_KM),
                  key=lambda s: (geo.dist_km(last, s), s.get("name")))
    for st in near[:ALT_STATIONS]:
        walk = geo.walk_minutes(last, st)
        feed = _get(st.get("name"))
        if feed is None:
            continue
        r = _read(st, feed, home, geo.minutes_between(now, t_dep + timedelta(minutes=walk)) * 60.0)
        if r["state"] == "ok":
            return st, r, walk
    return None


def apply(pkg: dict, q: dict) -> dict:
    if _fetch is None or carplan.home_mode(q) != "transit":
        return pkg
    legs = pkg.get("legs") or []
    for lg in legs:
        if lg.get("mode") == "subway":
            _live_leg(pkg, q, lg)
    return pkg


def _live_leg(pkg: dict, q: dict, lg: dict) -> None:
    stops = pkg["stops"]
    a = stops[lg["from"] - 1]
    t_dep = geo.parse_iso(a["depart"])
    walk = float(lg.get("walk_min") or 0)
    now = _now()
    offset_min = geo.minutes_between(now, t_dep + timedelta(minutes=walk))
    lg["live"] = False
    if offset_min > LIVE_WINDOW_MIN or offset_min < -5:
        return
    st = next((s for s in data.subway(pkg["area"], margin_km=1.0) or [] if s.get("name") == lg.get("station")), None)
    feed = _get(lg.get("station")) if st else None
    if feed is None:
        return
    home = q.get("home")
    home_ll = (home["lat"], home["lng"]) if home else None
    r = _read(st, feed, home_ll, offset_min * 60.0)
    if r["state"] == "unknown":
        lg["next_trains"] = r["next_trains"]
        return
    if r["state"] == "gone":
        alt = _alt_station(pkg["area"], a, home_ll, t_dep, now, st.get("name"))
        if alt is None:
            _switch_off_subway(pkg, q, lg, st, r)
            return
        st, r, walk = alt
        old = lg.get("station")
        lg.update({"station": st.get("name"), "walk_min": round(walk, 1)})
        _note(pkg, f"{old}역 귀가 방향 막차가 이미 떠나 {st.get('name')}역에서 타요")
    wait = r["wait_s"] / 60.0
    ride = max(0.0, float(lg["minutes"]) - float(lg.get("walk_min") or 0) - ASSUMED_WAIT_MIN)
    lg.update({"live": True, "wait_min": round(wait, 1), "next_trains": r["next_trains"],
               "minutes": round(walk + wait + ride, 1)})
    hp = pkg.get("home_plan") or {}
    hp.update({"live": True, "next_trains": r["next_trains"], "station": lg["station"], "walk_min": lg["walk_min"]})
    _shift_home(pkg, lg)


def _shift_home(pkg: dict, lg: dict) -> None:
    a, b = pkg["stops"][lg["from"] - 1], pkg["stops"][lg["to"] - 1]
    if b.get("kind") == "home":
        t = geo.parse_iso(a["depart"]) + timedelta(minutes=lg["minutes"])
        b["arrive"] = b["depart"] = geo.iso(t)


def _note(pkg: dict, line: str) -> None:
    ex = list(pkg.get("explain") or [])
    at = len(ex) - 1 if ex and str(ex[-1]).startswith(("단품 합계", "Separately")) else len(ex)
    pkg["explain"] = ex[:at] + [line] + ex[at:]


def _switch_off_subway(pkg: dict, q: dict, lg: dict, st: dict, r: dict) -> None:
    hp = pkg.get("home_plan") or {}
    reason = f"실시간 도착정보: {st.get('name')}역 귀가 방향 막차가 이미 떠났어요"
    a = pkg["stops"][lg["from"] - 1]
    party = max(1, int(q.get("party_size") or 1))
    if q.get("home"):
        dv = carplan.drive(a, q["home"], a.get("depart"))
        for k in ("station", "walk_min", "last_train", "wait_min"):
            lg.pop(k, None)
        lg.update({"mode": "taxi", "live": True, "next_trains": r["next_trains"], **dv,
                   "line": [[a["lat"], a["lng"]], [q["home"]["lat"], q["home"]["lng"]]]})
        each = int(math.ceil(dv["fare_taxi_won"] / party / 100.0) * 100)
        line = {"name": "귀가 택시", "list": each, "package": each, "funded_by": ""}
        new_mode = "taxi_solo"
        _shift_home(pkg, lg)
    else:
        line = {"name": "귀가 N버스", "list": NIGHT_BUS_WON, "package": NIGHT_BUS_WON, "funded_by": ""}
        new_mode = "night_bus"
    hp.update({"mode": new_mode, "station": None, "last_train": None, "leave_by": None, "switched_from": "subway", "switch_reason": reason, "live": True,
               "next_trains": r["next_trains"],
               "alternatives": [{"mode": "night_bus", "desc": "N버스(심야버스) 2,500원"},
                                {"mode": "taxi_solo", "desc": "단독 택시"}]})
    pkg["home_plan"] = hp
    pkg["after_last_train"] = True
    carplan._reprice(pkg, line)
    carplan._explain(pkg, [reason + (". 택시로 귀가해요." if new_mode == "taxi_solo" else ". N버스로 귀가해요.")])
