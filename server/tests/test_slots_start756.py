"""#756 사용성 시험 N01·N02: 앱이 고른 날짜·시작 시각, 지난 시각 빠른 답."""
from __future__ import annotations

import datetime as dt
from unittest import mock

from server import slots
from server.tests.test_slots import app, deps, msgs  # noqa: F401  (fixture)

KST = dt.timezone(dt.timedelta(hours=9))


def test_app_start_is_kept_and_not_asked(deps):  # noqa: F811
    st = slots.slot_state(deps, msgs("공연 없이 둘이서 1인 3만원"), area="jamsil", mode="daily",
                          app_start="2026-12-24T20:00:00+09:00")
    assert st.req["start"].startswith("2026-12-24T20:00") and "start" in st.time_parts


def test_spoken_time_moves_to_app_day(deps):  # noqa: F811
    st = slots.slot_state(deps, msgs("공연 없이 둘이서 10시부터 2시간"), area="jamsil", mode="daily",
                          app_start="2026-12-24T20:00:00+09:00")
    assert st.req["start"].startswith("2026-12-24T22:00")


def test_past_start_is_clamped_to_now(deps):  # noqa: F811
    now = dt.datetime(2026, 12, 18, 23, 40, tzinfo=KST)
    with mock.patch("server.clock.app_now", return_value=now):
        st = slots.slot_state(deps, msgs("공연 없이 둘이서 10시부터 2시간"), area="jamsil", mode="daily",
                              app_start="2026-12-18T21:00:00+09:00")
    assert dt.datetime.fromisoformat(st.req["start"]) >= now


def test_past_time_options_dropped():
    now = dt.datetime(2026, 12, 18, 23, 40, tzinfo=KST)
    with mock.patch("server.clock.app_now", return_value=now):
        got = slots._future_options(["지금부터 3시간", "10시부터 2시간", "11시 전에 집에 가요"], "ko", None)
        later = slots._future_options(["8시", "9시 반", "10시"], "ko", "2026-12-20T20:00:00+09:00")
    assert got == ["지금부터 3시간", "지금부터 2시간"]
    assert later == ["8시", "9시 반", "10시"]
