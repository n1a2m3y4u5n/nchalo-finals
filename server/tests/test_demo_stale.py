"""#604: 사흘 전 시연 초기화로 남은 시연 행사(demo-1215)가 '오늘 잠실 콘서트' 요청을 가로채지 않는다."""
import datetime as dt
from types import SimpleNamespace

from server import demo_event
from server.booking import iso

KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime(2026, 12, 18, 20, 0, tzinfo=KST)
BASE = {"id": "ev-001", "title": "연말 K-POP 단독 콘서트", "area": "jamsil", "start": "2026-12-05T18:00:00+09:00",
        "end": "2026-12-05T21:00:00+09:00", "expected_attendance": 15000}
REAL = {"id": "ev-004", "title": "e스포츠 연말 결승전", "area": "jamsil", "start": "2026-12-19T15:00:00+09:00",
        "end": "2026-12-19T20:30:00+09:00"}


class FakeStore:
    def __init__(self, rows):
        self.rows = rows

    def q(self, sql, args=()):
        return list(self.rows)


def demo_row(eid, end):
    return {"id": eid, "title": "KSPO DOME 콘서트", "end_time": iso(end), "attendance": 15000}


def st():
    return SimpleNamespace(store={"events": [BASE, REAL]})


def parsed():
    return {"mode": "event", "event_id": "ev-004", "start": REAL["end"], "area": "jamsil",
            "parsed": {"matched": {"event_id": "ev-004"}}}


def test_stale_demo_is_ignored(monkeypatch):
    monkeypatch.setattr(demo_event, "app_now", lambda: NOW)
    store = FakeStore([demo_row("demo-1215", dt.datetime(2026, 12, 15, 14, 18, tzinfo=KST))])
    out = demo_event.prefer_demo_event(st(), store, parsed(), "오늘 잠실 콘서트 끝나고 둘이서 3시간")
    assert out["event_id"] == "ev-004" and out["start"].startswith("2026-12-19")


def test_fresh_demo_still_wins(monkeypatch):
    monkeypatch.setattr(demo_event, "app_now", lambda: NOW)
    store = FakeStore([demo_row("demo-1218", NOW + dt.timedelta(minutes=20))])
    out = demo_event.prefer_demo_event(st(), store, parsed(), "오늘 잠실 콘서트 끝나고 둘이서 3시간")
    assert out["event_id"] == "demo-1218"


def test_demo_ended_within_three_hours_still_counts(monkeypatch):
    monkeypatch.setattr(demo_event, "app_now", lambda: NOW)
    rows = [demo_row("demo-1218", NOW - dt.timedelta(hours=2)), demo_row("demo-1215", NOW - dt.timedelta(days=3))]
    assert [e["id"] for e in demo_event.active_demos(FakeStore(rows), [BASE], NOW)] == ["demo-1218"]
