"""#245: 공연을 고르지 않고 "콘서트"라고만 하면 지난 행사를 고르지 않는다(오늘 → 가장 가까운 앞으로의 행사 → 행사 없이)."""
from __future__ import annotations

import unittest
from unittest import mock

from engine import data, nlp


def ev(eid, day, start="19:00", end="21:30", kind="concert", area="jamsil", att=10000):
    return {"id": eid, "area": area, "kind": kind, "venue_code": "POI127", "title": eid,
            "start": f"{day}T{start}:00+09:00", "end": f"{day}T{end}:00+09:00", "expected_attendance": att}


PAST = ev("past", "2026-11-26", att=50000)
TODAY = ev("today", "2026-12-17")
SOON = ev("soon", "2026-12-20")
LATER = ev("later", "2026-12-28")
NOW = {"now": "2026-12-17T13:00:00+09:00"}  # 날짜 주입


def parse(events, text="콘서트 끝나고 둘이서"):
    with mock.patch.object(data, "events", lambda area=None: [e for e in events if area in (None, e["area"])]), \
            mock.patch.object(data, "event", lambda eid: next(e for e in events if e["id"] == eid)):
        return nlp.parse_request(text, dict(NOW))


class EventDateTests(unittest.TestCase):
    def test_only_past_events_means_no_event(self):
        r = parse([PAST])
        self.assertEqual((r["mode"], r["event_id"]), ("daily", None))

    def test_today_event_wins_over_past_and_future(self):
        r = parse([PAST, LATER, TODAY, SOON])
        self.assertEqual((r["mode"], r["event_id"]), ("event", "today"))
        self.assertEqual(r["start"], TODAY["end"])

    def test_nearest_future_when_none_today(self):
        r = parse([PAST, LATER, SOON])
        self.assertEqual(r["event_id"], "soon")


if __name__ == "__main__":
    unittest.main()
