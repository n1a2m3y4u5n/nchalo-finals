"""사용성 시험 N08: 공연 끝 시각을 말하면 시연 행사의 종료 시각(다음 날 20:30 등) 대신 그 시각으로 계산한다."""
from __future__ import annotations

import datetime as dt
from unittest import mock

from server import slots
from server.tests.test_slots import app, deps, msgs  # noqa: F401  (fixture)

KST = dt.timezone(dt.timedelta(hours=9))


def test_spoken_show_end_is_used(deps):  # noqa: F811
    now = dt.datetime(2026, 12, 18, 21, 40, tzinfo=KST)
    with mock.patch("server.clock.app_now", return_value=now):
        st = slots.slot_state(deps, msgs("올림픽공원 공연 끝나고 둘이 갈 곳, 공연은 22시에 끝나요"), area="jamsil")
    assert st.req.get("mode") == "event"
    assert st.req.get("start", "").startswith("2026-12-18T22:00")


def test_app_chosen_event_keeps_its_end(deps):  # noqa: F811
    st = slots.slot_state(deps, msgs("공연 끝나고 둘이 갈 곳, 10시에 끝나요"), area="jamsil", event_id="ev-004")
    assert "start" not in st.req
