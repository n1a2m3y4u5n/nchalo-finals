"""서울 어디서나 공연 동선(#309): 공연 id 하나로 종료 시각·공연장 좌표를 채워 /api/plan 요청을 만든다.

- 공연은 두 곳에서 온다: events.json(+시연 행사, 핵심 3개 지역) 과 서울시 문화행사 정보(scl-…, KOPIS 는 kopis-…) 회차 사전
  (ExternalService.kopis_events, /api/external/events 를 부를 때 채워진다).
- scl-/kopis- 회차는 엔진 행사 목록에 없다. 컨시어지와 같은 규칙으로 '공연 끝나는 시각에 공연장에서 시작하는 데일리 계획'으로 바꾼다
  (mode=daily, start=공연 끝, start_point=공연장). 핵심 지역 밖(area=auto)이면 engine.anywhere.resolve 가 기본 모드 동선을 만든다.
- 웹이 area=auto 로 보낼 때 center·start 를 같이 주면 이 모듈은 아무것도 채우지 않는다(주어진 값이 우선).
"""
from __future__ import annotations

from typing import Any

LIVE_PREFIXES = ("kopis-", "scl-")


def is_live_id(event_id: Any) -> bool:
    return str(event_id or "").startswith(LIVE_PREFIXES)


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def lookup(st: Any, external: Any, event_id: str | None) -> dict | None:
    """events.json 행사 또는 최근 받은 서울시 문화행사·KOPIS 회차. 없으면 None."""
    if not event_id:
        return None
    for e in st.store.get("events") or []:
        if isinstance(e, dict) and e.get("id") == event_id:
            return e
    return ((getattr(external, "kopis_events", None) or {}).get(event_id)) if external is not None else None


def daily_from_live(req: dict, ev: dict | None) -> dict:
    """scl-/kopis- 회차 요청을 데일리 계획 요청으로. 회차를 못 찾아도(서버 재시작 직후) 웹이 준 start·center 로 계속한다."""
    out = dict(req, mode="daily", source_event_id=req.get("event_id"), event_id=None)
    if ev is not None:
        out["start"] = req.get("start") or ev.get("end")
        out["kopis_event"] = {k: ev.get(k) for k in ("id", "title", "venue_name", "start", "end", "source")}
        if _num(ev.get("lat")) and _num(ev.get("lng")) and not req.get("start_point"):
            out["start_point"] = {"lat": ev["lat"], "lng": ev["lng"], "name": ev.get("venue_name")}
    if out.get("area") != "auto" and not out.get("start_point") and isinstance(out.get("center"), dict):
        out["start_point"] = {k: out["center"].get(k) for k in ("lat", "lng", "name") if out["center"].get(k) is not None}
    return out


def prepare_plan(st: Any, external: Any, req: dict) -> dict:
    """/api/plan 요청(dict)에서 mode=event 이고 event_id 가 있으면 빠진 start·center 를 공연에서 채운다. 그 밖은 그대로."""
    ev_id = req.get("event_id")
    if req.get("mode") != "event" or not ev_id or str(ev_id).startswith("demo-"):
        return req
    ev = lookup(st, external, ev_id)
    r = dict(req)
    if ev is not None:
        if not r.get("start") and ev.get("end"):
            r["start"] = ev["end"]
        if r.get("area") == "auto" and not r.get("center") and _num(ev.get("lat")) and _num(ev.get("lng")):
            r["center"] = {"lat": ev["lat"], "lng": ev["lng"], "name": ev.get("venue_name")}
    if is_live_id(ev_id):
        r = daily_from_live(r, ev)
    return r
