"""행사 여러 개 지원(#95): 오늘 밤 행사 목록, 같은 밤 함께 끝나는 행사, 주최사 행사 전환.

- all_events: data/events.json + DB의 시연 행사(is_demo=1)와 가상 동반 행사(is_demo=2)를 한 모양으로.
- tonight: 그날 밤(새벽 4시 기준)에 끝나는 행사. 없으면 가장 가까운 다음 밤의 행사(tonight_basis="nearest_upcoming").
- concurrent_for: 같은 지역에서 종료 시각이 ±60분 안인 다른 행사와, 그중 같은 역을 쓰는(합산에 반영되는) 행사.
- plan_inputs: engine.exitwave.plan_exit_waves 호출 인자(시연·동반 행사는 기준 행사·좌표로 바꿔 준다).

가상 동반 행사(companion)는 시연 초기화 때 함께 생기고 예약은 받지 않는다. 인원은 가정값이다.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .booking import DEMO_EVENT_BASE, KST, demo_events, iso, parse_t

NIGHT_CUTOFF_H = 4            # 새벽 4시 전까지는 전날 밤으로 본다
RECENT_END_H = 3              # 끝난 지 이만큼 지난 행사는 '오늘 밤 내 공연' 후보에서 뺀다
CONCURRENT_WINDOW_MIN = 60    # 같은 밤 함께 끝나는 행사: 종료 시각 차이(분) — 이슈 #95

# 시연 초기화 때 함께 만드는 가상 동반 행사. 종료 시각은 시연 행사 기준 오프셋(분). 인원은 시연용 가정값이다.
COMPANIONS = (
    {"suffix": "hall", "title": "[가상] 올림픽홀 공연", "venue_code": "POI127", "venue_name": "올림픽공원",
     "hall": "올림픽홀(올림픽공원)", "lat": 37.5206, "lng": 127.1262, "attendance": 2400, "end_offset_min": -10},
    {"suffix": "ballpark", "title": "[가상] 잠실야구장 경기", "venue_code": "POI109", "venue_name": "잠실종합운동장",
     "hall": "잠실야구장", "lat": 37.5122, "lng": 127.0719, "attendance": 24000, "end_offset_min": 20},
)

_STATION_CACHE: dict[tuple, str | None] = {}


def night_key(t: dt.datetime) -> dt.date:
    return (t.astimezone(KST) - dt.timedelta(hours=NIGHT_CUTOFF_H)).date()


def _end(e: dict) -> dt.datetime | None:
    try:
        return parse_t(e.get("end"))
    except ValueError:
        return None


def is_virtual(e: dict) -> bool:
    title = str(e.get("title") or "")
    return bool(e.get("is_demo") or e.get("source") in ("sample", "demo", "demo-companion")
                or title.startswith(("[샘플]", "[가상]", "[시연]")))


def companion_rows(store: Any, base: dict) -> list[dict]:
    out = []
    for r in store.q("SELECT * FROM events WHERE is_demo=2 ORDER BY end_time, id"):
        try:
            extra = json.loads(r["json"] or "{}")
        except ValueError:
            extra = {}
        end = parse_t(r["end_time"])
        out.append({**base, "id": r["id"], "title": r["title"], "venue_code": r["venue_code"], "venue_name": extra.get("venue_name") or r["venue_name"],
                    "hall": r["venue_name"], "lat": extra.get("lat"), "lng": extra.get("lng"), "area": r["area"],
                    "start": iso(end - dt.timedelta(hours=2)), "end": iso(end), "expected_attendance": r["attendance"],
                    "source": "demo-companion", "is_demo": True, "companion": True, "occurrences": [end.date().isoformat()],
                    "note": "시연용 가상 동반 행사(인원은 가정값). 예약은 받지 않고 같은 밤 합산 시연에만 쓴다."})
    return out


def shift_companions(store: Any, shift: dt.timedelta) -> None:
    """시연 행사 시각을 옮기면 가상 동반 행사도 같은 만큼 옮긴다."""
    for r in store.q("SELECT id, end_time FROM events WHERE is_demo=2"):
        store.x("UPDATE events SET end_time=? WHERE id=?", (iso(parse_t(r["end_time"]) + shift), r["id"]))


def make_companions(demo_id: str, base: dict, demo_end: dt.datetime) -> list[tuple[str, tuple]]:
    """demo_reset 이 한 트랜잭션에 넣을 SQL. 이전 동반 행사는 지운다."""
    stmts: list[tuple[str, tuple]] = [("DELETE FROM events WHERE is_demo=2", ())]
    for c in COMPANIONS:
        eid = f"vx-{demo_id[5:]}-{c['suffix']}"
        stmts.append(("INSERT OR REPLACE INTO events(id, title, venue_code, venue_name, area, end_time, attendance, is_demo, json) "
                      "VALUES(?,?,?,?,?,?,?,2,?)",
                      (eid, c["title"], c["venue_code"], c["hall"], base.get("area"),
                       iso(demo_end + dt.timedelta(minutes=c["end_offset_min"])), c["attendance"],
                       json.dumps({"companion": True, "lat": c["lat"], "lng": c["lng"], "venue_name": c["venue_name"],
                                   "attendance_basis": "시연용 가정값"}, ensure_ascii=False))))
    return stmts


def all_events(st: Any, store: Any) -> list[dict]:
    """events.json 행사 + 시연 행사 + 가상 동반 행사(원본 필드 그대로, id 로 중복 없음)."""
    raw = [e for e in (st.store.get("events") or []) if isinstance(e, dict)]
    base = next((e for e in raw if e.get("id") == DEMO_EVENT_BASE), {})
    out = demo_events(store, raw) + companion_rows(store, base) + raw if store is not None else raw
    seen: set = set()
    return [e for e in out if not (e.get("id") in seen or seen.add(e.get("id")))]


def station_of(st: Any, e: dict) -> str | None:
    """행사장에서 가장 가까운 역(퇴장 파동 엔진이 고르는 역과 같다). 좌표를 모르면 None."""
    lat, lng = e.get("lat"), e.get("lng")
    if lat is None or lng is None:
        return None
    key = (round(float(lat), 4), round(float(lng), 4))
    if key not in _STATION_CACHE:
        try:
            _STATION_CACHE[key] = st.engine.func("exitwave", "nearest_station")(float(lat), float(lng)).get("name")
        except Exception:  # 엔진이 없거나 실패하면 역 비교를 하지 않는다
            _STATION_CACHE[key] = None
    return _STATION_CACHE[key]


def picker_row(st: Any, e: dict) -> dict:
    """/api/events 한 줄에 더하는 필드(원본 필드는 그대로 둔다)."""
    return {**e, "name": e.get("title"), "venue": e.get("hall") or e.get("venue_name"),
            "attendance": e.get("expected_attendance"), "virtual": is_virtual(e), "station": station_of(st, e),
            "bookable": not e.get("companion")}


def tonight(st: Any, store: Any, area: str | None, now: dt.datetime) -> list[dict]:
    """그날 밤 끝나는 행사(예약 가능한 것만). 없으면 가장 가까운 다음 밤. 정렬: 시연 행사 먼저, 종료 시각, id."""
    rows = [e for e in all_events(st, store) if not e.get("companion") and (not area or e.get("area") == area)
            and _end(e) is not None]
    cur = [e for e in rows if night_key(_end(e)) == night_key(now) and _end(e) >= now - dt.timedelta(hours=RECENT_END_H)]
    basis = "tonight"
    if not cur:
        up = [e for e in rows if _end(e) >= now]
        if up:
            first = min(night_key(_end(e)) for e in up)
            cur, basis = [e for e in up if night_key(_end(e)) == first], "nearest_upcoming"
    primary = demo_primary_id(store, st)
    cur.sort(key=lambda e: (0 if e.get("id") == primary else 1, _end(e), str(e.get("id"))))
    return [{**picker_row(st, e), "tonight_basis": basis, "night": night_key(_end(e)).isoformat()} for e in cur]


def demo_primary_id(store: Any, st: Any) -> str | None:
    if store is None:
        return None
    demos = demo_events(store, st.store.get("events") or [])
    return demos[0]["id"] if demos else None


def find(st: Any, store: Any, event_id: str) -> dict | None:
    return next((e for e in all_events(st, store) if e.get("id") == event_id), None)


def concurrent_for(st: Any, store: Any, ev: dict) -> list[dict]:
    """같은 지역에서 종료 시각이 ±60분 안인 다른 행사(가상 동반 행사 포함). 반영 여부는 counted:
    같은 역을 쓰는 행사만 역 앞 대기·퇴장 파동 합산에 들어간다(역이 다르면 목록에만 둔다)."""
    end = _end(ev)
    if end is None:
        return []
    mine = station_of(st, ev)
    out = []
    for o in all_events(st, store):
        oe = _end(o)
        if o.get("id") == ev.get("id") or oe is None or o.get("area") != ev.get("area"):
            continue
        off = (oe - end).total_seconds() / 60.0
        if abs(off) > CONCURRENT_WINDOW_MIN:
            continue
        os_ = station_of(st, o)
        same = bool(mine and os_ and mine == os_)
        out.append({"id": o.get("id"), "name": o.get("title"), "end": iso(oe),
                    "attendance": o.get("expected_attendance"), "virtual": is_virtual(o),
                    "venue": o.get("hall") or o.get("venue_name"), "venue_code": o.get("venue_code"),
                    "lat": o.get("lat"), "lng": o.get("lng"),
                    "station": os_, "shared_station": same, "counted": same, "offset_min": round(off, 1)})
    out.sort(key=lambda x: (x["end"], str(x["id"])))
    return out


def public_concurrent(rows: list[dict]) -> list[dict]:
    """응답용: 좌표 같은 계산 입력은 빼고 화면이 쓰는 필드만."""
    return [{k: r[k] for k in ("id", "name", "end", "attendance", "virtual", "venue", "station", "shared_station",
                               "counted", "offset_min")} for r in rows]


def engine_concurrent(rows: list[dict]) -> list[dict]:
    """plan_exit_waves(concurrent=...) 입력. 같은 역을 쓰는 행사만."""
    return [{"id": r["id"], "title": r["name"], "venue_code": r["venue_code"], "attendance": r["attendance"],
             "end_time": r["end"], "lat": r["lat"], "lng": r["lng"]} for r in rows if r["counted"]]


def plan_inputs(ev: dict) -> dict:
    """plan_exit_waves 인자. 시연 행사는 기준 행사(ev-001) 중심으로, 가상 동반 행사는 좌표로 계산한다."""
    kw: dict[str, Any] = {"venue_code": ev.get("venue_code"), "attendance": int(ev.get("expected_attendance") or 10000),
                          "end_time": ev.get("end")}
    if ev.get("companion"):
        kw["event_id"] = None
        kw["center"] = (ev.get("lat"), ev.get("lng"))
    else:
        kw["event_id"] = DEMO_EVENT_BASE if ev.get("is_demo") else ev.get("id")
    return kw
