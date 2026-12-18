"""#755: 0분·가게 없는 안과 귀가 마감을 넘기는 안 거르기(사용성 시험 N02·N04)."""
import pytest

from server import plan_guard
from server.errors import ApiError


def pkg(shops, home=None):
    stops = [{"kind": "anchor", "arrive": "2026-12-19T21:00:00+09:00", "depart": "2026-12-19T21:30:00+09:00"}]
    stops += [{"kind": "alley", "arrive": a, "depart": d} for a, d in shops]
    if home:
        stops.append({"kind": "home", "arrive": home, "depart": home})
    return {"stops": stops}


OK = ("2026-12-19T21:40:00+09:00", "2026-12-19T22:20:00+09:00")


def test_drops_anchor_only_and_zero_stay():
    only_anchor = pkg([])
    zero = pkg([("2026-12-19T22:00:00+09:00", "2026-12-19T22:00:00+09:00")])
    good = pkg([OK])
    assert plan_guard.guard([only_anchor, zero, good], {}) == [good]


def test_all_without_shops_is_422():
    with pytest.raises(ApiError) as e:
        plan_guard.guard([pkg([])], {})
    assert e.value.extra["code"] == "no_open_shops"


def test_home_by_keeps_only_on_time():
    late = pkg([OK], home="2026-12-19T23:21:00+09:00")
    on_time = pkg([OK], home="2026-12-19T22:50:00+09:00")
    got = plan_guard.guard([late, on_time], {"home_by": "2026-12-19T23:00:00+09:00"})
    assert got == [on_time]


def test_home_by_recomputes_shorter_then_explains():
    late = pkg([OK], home="2026-12-19T23:21:00+09:00")
    seen = []

    def again(r):
        seen.append(r["duration_min"])
        return [pkg([OK], home="2026-12-19T22:55:00+09:00")]

    got = plan_guard.guard([late], {"home_by": "2026-12-19T23:00:00+09:00", "duration_min": 90}, recompute=again)
    assert seen == [90 - 21 - 10] and len(got) == 1
    with pytest.raises(ApiError) as e:
        plan_guard.guard([late], {"home_by": "2026-12-19T23:00:00+09:00", "duration_min": 90}, recompute=lambda r: [late])
    assert e.value.extra["code"] == "home_by_unreachable" and "23:21" in e.value.error


def test_not_a_list_passes_through():
    assert plan_guard.guard(None, {}) is None


def test_deadline_is_exact_and_reports_the_best_recalculated_arrival():
    req = {"home_by": "2026-12-19T23:00:00+09:00", "duration_min": 90}
    at_limit = pkg([OK], home=req["home_by"])
    late = pkg([OK], home="2026-12-19T23:00:59+09:00")
    closer = pkg([OK], home="2026-12-19T23:00:01+09:00")
    assert plan_guard.guard([late, at_limit], req) == [at_limit]
    durations = []

    def again(r):
        durations.append(r["duration_min"])
        return [closer]

    with pytest.raises(ApiError) as exc:
        plan_guard.guard([late], req, recompute=again)
    assert durations == [79]
    assert exc.value.extra["earliest"] == "2026-12-19T23:00:01+09:00"


def test_recheck_at_minimum_duration_before_declaring_a_route_unreachable():
    req = {"home_by": "2026-12-19T23:20:00+09:00", "duration_min": 90}
    late = pkg([OK], home="2026-12-20T00:13:00+09:00")
    good = pkg([OK], home="2026-12-19T23:16:00+09:00")
    seen = []

    def check(r):
        seen.append(r["duration_min"])
        return [good]

    assert plan_guard.guard([late], req, recompute=check) == [good]
    with pytest.raises(ApiError):
        plan_guard.guard([late], dict(req, duration_min=30), recompute=check)
    assert seen == [30]
