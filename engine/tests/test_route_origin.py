"""사용자가 지정한 출발지와 실제 첫 이동 구간이 어긋나지 않는지 검증한다."""
from datetime import timedelta

from engine import anywhere, capacity, data, geo, router


def test_auto_uses_selected_origin_for_every_alternative():
    base = dict(area="auto", mode="daily", start="2026-12-18T19:00:00+09:00", duration_min=180)
    places = [dict(name="합정역", lat=37.549575, lng=126.913992),
              dict(name="홍대입구역", lat=37.5563, lng=126.922)]
    ids = set()
    for point in places:
        packages = router.plan_packages(dict(base, center=point), k=3)
        assert len(packages) == 3
        for pkg in packages:
            origin = pkg["stops"][0]
            assert origin["name"] == point["name"]
            assert geo.dist_km(origin, point) < 0.001
            assert origin["arrive"] == base["start"]
            assert any(s["kind"] == "alley" and s["dwell_min"] > 0 for s in pkg["stops"])
            first = pkg["legs"][0]
            assert (first["from"], first["to"]) == (1, 2)
            assert geo.dist_km(first["line"][0], point) < 0.001
            assert pkg["id"] not in ids
            ids.add(pkg["id"])


def test_live_venue_starts_at_the_venue_without_an_extra_meal():
    point = dict(name="롯데콘서트홀", lat=37.5137, lng=127.1044)
    req = dict(area="jamsil", mode="daily", start="2026-12-18T21:30:00+09:00",
               start_point=point, duration_min=60)
    packages = router.plan_packages(req, k=2)
    assert packages
    for pkg in packages:
        start = pkg["stops"][0]
        assert start["name_ko"] == point["name"]
        assert start["list_price"] == 0
        assert start["item"] is None
        assert any(s["kind"] == "alley" for s in pkg["stops"])


def test_resolved_center_survives_recalculation_and_event_keeps_venue():
    point = dict(lat=37.5133, lng=127.1001)
    req = anywhere.resolve(dict(area="auto", center=point, mode="daily", start="2026-12-18T20:00:00+09:00"))
    pkg = router.plan_packages(dict(req, party_size=3), k=1)[0]
    assert geo.dist_km(pkg["stops"][0], point) < 0.001
    event = router._norm_req(dict(req, mode="event", event_id="ev-002"))
    node, _ = router._start_node(event, [], 0)
    assert node["ref"] == event["event"]["venue_code"]


def test_short_visit_respects_requested_window():
    for minutes in (30, 45):
        req = dict(area="auto", center=dict(lat=37.549575, lng=126.913992, name="합정역"),
                   mode="daily", start="2026-12-18T22:00:00+09:00", duration_min=minutes)
        packages = router.plan_packages(req, k=2)
        assert packages
        for pkg in packages:
            start = geo.parse_iso(req["start"])
            assert geo.minutes_between(start, geo.parse_iso(pkg["meta"]["t_limit"])) == minutes
            assert geo.minutes_between(start, geo.parse_iso(pkg["stops"][-1]["depart"])) <= minutes
            assert any(s["kind"] == "alley" for s in pkg["stops"])


def test_optional_sight_does_not_block_the_only_feasible_shop():
    # 두 곳을 모두 넣을 시간은 없다. 높은 점수의 산책지를 빼면 카페 방문이 가능하다.
    q = router._norm_req(dict(area="mapo", start="2026-12-18T19:00:00+09:00", duration_min=60))
    ctx = router._Ctx(q)
    ctx.guard = False
    ctx.ride_est = 0
    start = dict(key="origin", role="spot", lat=37.55, lng=126.92)
    sight = dict(start, key="park", dwell=40, poi_kind="spot", util=20)
    shop = dict(start, key="cafe", dwell=35, poi_kind="cafe", role="poi", alley_code="A", util=1)
    route, _ = router._orienteer(ctx, start, q["t0"], [sight, shop], router.THEMES[0], {}, max_stops=1)
    assert route == [start, shop]


def test_full_last_slot_does_not_block_an_earlier_visit():
    req = dict(area="auto", center=dict(lat=37.549575, lng=126.913992, name="합정역"),
               mode="daily", start="2026-12-18T22:00:00+09:00", duration_min=90)
    time = geo.parse_iso(req["start"])
    ledger = capacity.SeatLedger("mapo")
    full = time + timedelta(minutes=75)
    for a in data.alleys("mapo"):
        ledger.book([(a["code"], full, full + timedelta(minutes=15))], ledger.cap_seats(a["code"]))
    pkg = router.plan_packages(req, k=1, ledger=ledger)[0]
    assert not pkg["sold_out_reason"]
    visits = [s for s in pkg["stops"] if s["kind"] == "alley"]
    assert visits and all(geo.parse_iso(s["depart"]) <= full for s in visits)


def test_short_area_only_request_does_not_spend_the_whole_window_at_the_anchor():
    for area in ("mapo", "jamsil", "yeouido"):
        req = dict(area=area, mode="daily", start="2026-12-18T19:00:00+09:00", duration_min=30)
        for pkg in router.plan_packages(req):
            assert any(s["kind"] == "alley" for s in pkg["stops"])
            assert geo.parse_iso(pkg["stops"][-1]["depart"]) <= geo.parse_iso(pkg["meta"]["t_limit"])


def test_missed_pickup_does_not_extend_or_reverse_the_route():
    req = dict(area="auto", center=dict(lat=37.5137, lng=127.1044, name="롯데콘서트홀"),
               start="2026-12-18T19:00:00+09:00", duration_min=120, party_size=2,
               home=dict(name="마곡", lat=37.56, lng=126.825))
    for pkg in router.plan_packages(req):
        last = pkg["stops"][-2]["depart"]
        assert pkg["dispersion"]["end_time"] == last == pkg["home_plan"]["depart"]
        assert geo.parse_iso(last) <= geo.parse_iso(pkg["meta"]["t_limit"])
        assert geo.parse_iso(last) <= geo.parse_iso(pkg["stops"][-1]["arrive"])


def test_reordered_visit_must_still_be_open():
    start = geo.parse_iso("2026-12-18T22:00:00+09:00")
    end = start + timedelta(minutes=30)
    mine = dict(times=[("shop", start, end)], end_time=geo.iso(end))
    shop = dict(opens=geo.iso(start), last_entry=geo.iso(start))
    dispatch = dict(by_key={"shop": shop}, nodes={"shop": {"close": end}})
    assert router._slot_ok(mine, dispatch, end, None, 2)
    shop["opens"] = geo.iso(start + timedelta(minutes=1))
    assert not router._slot_ok(mine, dispatch, end, None, 2)
    shop["opens"] = None
    dispatch["nodes"]["shop"]["close"] = end - timedelta(minutes=1)
    assert not router._slot_ok(mine, dispatch, end, None, 2)
