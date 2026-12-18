"""시연 행사 규칙(#62)을 한 곳에: /api/parse, /api/plan, /api/concierge 가 같은 함수를 쓴다(#83).

- prefer_demo_event: 문장이 다른 행사 이름을 콕 집지 않으면 시연 행사로 바꾼다. chosen 이 있으면(관객이 고른 행사) 그것을 쓴다.
- plan_with_demo: 시연 행사(demo-*)는 기준 행사(ev-001)로 계산하고 시각을 시연 종료 시각으로 옮긴다.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .booking import DEMO_EVENT_BASE, demo_events, parse_t, shift_demo_times
from .clock import app_now
from .errors import ApiError
from . import plan_guard

_SKIP_WORDS = ("공연", "콘서트", "행사", "특별", "1일차", "2일차")


def _events(st: Any) -> list:
    return st.store.get("events") or []


# 시연 행사가 끝나고 이만큼 지나면 '지금 시연 중'으로 보지 않는다(#604). 코스가 공연 끝부터 3시간쯤이라 3시간.
DEMO_STALE_AFTER = dt.timedelta(hours=3)


def is_active_demo(e: dict, now: dt.datetime | None = None) -> bool:
    """시연 행사가 아직 쓸 만한가: 종료가 지금 - 3시간 이후. 종료 시각을 못 읽으면 쓰지 않는다."""
    end = parse_t(e.get("end")) if isinstance(e, dict) else None
    return bool(end and end >= (now or app_now()) - DEMO_STALE_AFTER)


def active_demos(store: Any, events: list, now: dt.datetime | None = None) -> list[dict]:
    """지난 시연 행사(예: 사흘 전 초기화로 만든 demo-1215)를 뺀 시연 행사들."""
    if store is None:
        return []
    return [e for e in demo_events(store, events) if is_active_demo(e, now)]


def primary_demo(st: Any, store: Any) -> dict | None:
    """가장 늦게 끝나는, 아직 지나지 않은 시연 행사(없으면 None). 지난 시연 행사로 관객 요청을 바꾸지 않는다(#604)."""
    demos = active_demos(store, _events(st))
    return demos[0] if demos else None


def demo_signature(st: Any, store: Any) -> str:
    """시연 행사가 바뀌면(초기화·시간 당기기) 캐시를 쓰지 않게 하는 표식."""
    d = primary_demo(st, store)
    return f"{d['id']}@{d.get('end')}" if d else ""


def prefer_demo_event(st: Any, store: Any, out: Any, text: str, chosen: str | None = None) -> Any:
    """파서 결과(mode=event)의 행사를 시연 행사로 바꾼다.

    chosen: 관객이 '내 공연'으로 고른 행사 id. 있으면 문장과 상관없이 그 행사를 쓴다(시연 행사든 일반 행사든).
    없으면 #62 규칙: 시연 행사가 있고, 문장이 파서가 고른 행사의 이름을 콕 집지 않으면 시연 행사."""
    if not isinstance(out, dict) or out.get("mode") != "event" or store is None:
        return out
    target: dict | None = None
    if chosen:
        target = next((e for e in demo_events(store, _events(st)) if e.get("id") == chosen), None) \
            or next((e for e in _events(st) if isinstance(e, dict) and e.get("id") == chosen), None)
        if target is None:
            return out
    else:
        demo = primary_demo(st, store)
        if not demo:
            return out
        picked = next((e for e in _events(st) if isinstance(e, dict) and e.get("id") == out.get("event_id")), None)
        title = str((picked or {}).get("title") or "")
        words = [w for w in re.split(r"[\s\[\]()·,'\"]+", title) if len(w) >= 2 and w not in _SKIP_WORDS]
        if picked and any(w in (text or "") for w in words):
            return out
        target = demo
    matched = dict((out.get("parsed") or {}).get("matched") or {})
    if "event_id" in matched:
        matched["event_id"] = target["id"]
    return {**out, "event_id": target["id"], "start": target.get("end") or out.get("start"),
            "area": target.get("area") or out.get("area"),
            "parsed": {**(out.get("parsed") or {}), "matched": matched}}


def plan_with_demo(st: Any, store: Any, req: dict, k: int = 3) -> tuple[Any, dict | None]:
    """router.plan_packages 호출. 시연 행사면 기준 행사로 계산하고 시각을 옮긴다. (패키지, 시연 행사 행 또는 None).
    req 는 제자리에서 start 가 채워질 수 있다."""
    demo = None
    engine_req = req
    if str(req.get("event_id") or "").startswith("demo-") and store is not None:
        demo = store.one("SELECT * FROM events WHERE id=?", (req["event_id"],))
        if demo is None:
            raise ApiError(404, "시연 행사를 찾을 수 없습니다.", {"code": "not_found"})
        req["start"] = req.get("start") or demo["end_time"]
        engine_req = {**req, "event_id": DEMO_EVENT_BASE}
    def run(r: dict) -> Any:
        out = st.engine.call("router", "plan_packages", r, k=k)
        return shift_demo_times(out, _events(st), demo["end_time"]) if demo is not None else out
    # 0분·가게 없는 안과 귀가 마감을 넘기는 안을 뺀다(#755). 모두 넘기면 코스를 줄여 한 번 더 계산한다
    packages = plan_guard.guard(run(engine_req), req, recompute=run)
    return packages, demo
