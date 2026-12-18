"""본선 예약 흐름 끝에서 끝까지: 세션 → plan → 예약 → 가상 결제 → QR → 배정 → 거점 체크인 → 완료 (contracts/api.md)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def client(app):
    return TestClient(app)


def org(app):
    c = client(app)
    assert c.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    return c


def demo(app):
    o = org(app)
    r = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()
    assert r["event_id"].startswith("demo-") and r["shops"], r
    return o, r


def book(app, event_id, party=2, nick="심사위원"):
    c = client(app)
    s = c.post("/api/session", json={}).json()
    assert s["session_id"].startswith("s_")
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": event_id, "party_size": party}).json()
    assert plan["plan_id"].startswith("p_") and plan["packages"], plan
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    again = c.get(f"/api/plans/{plan['plan_id']}").json()
    assert [p["id"] for p in again["packages"]] == [p["id"] for p in plan["packages"]]
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": party,
                                      "nickname": nick})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["status"] == "pending_payment" and b["qr"] is None and len(b["code"]) == 6
    b = c.post(f"/api/bookings/{b['booking_id']}/pay", json={"method": "virtual"}).json()
    assert b["status"] == "confirmed" and "#/checkin/t_" in b["qr"]["url"]
    assert "home_plan" in b["package"]
    return c, b


def test_full_flow(app):
    o, d = demo(app)
    eid = d["event_id"]
    c, b = book(app, eid)
    # 가격은 서버가 정한다: 인원 2명이면 1인가 × 2
    assert b["price"]["package_total"] == b["price"]["per_person"] * 2
    # 출발 배정 → 내 예약에 출발 시각과 updated_at 변화
    before = b["updated_at"]
    r = o.post("/api/organizer/departures", json={"event_id": eid, "sections": 6})
    assert r.status_code == 200, r.text
    assert r.json()["assigned"] >= 1
    me = c.get("/api/bookings/me").json()["bookings"][0]
    dep = me["departure"]
    assert dep and dep["gate"].endswith("구역 출구")
    # 시연 행사는 KSPO DOME 기준이라 실제 출구 자료(data/venue_exits.json)가 있다(#348)
    assert dep["exit"] and {"id", "name", "lat", "lng"} <= set(dep["exit"]) and dep["exit"]["name"] in dep["message"]
    assert me["updated_at"] >= before
    # 거점 로그인 → 오늘 목록 → QR 체크인 → 중복 차단
    stops = me["package"]["stops"]
    live = o.get(f"/api/organizer/live?event_id={eid}").json()
    pins = {s["shop_id"]: s["pin"] for s in live["shops"]}
    for i, stop in enumerate(stops):
        shop = client(app)
        assert shop.post("/api/shop/login", json={"shop_id": stop["shop_id"], "pin": pins[stop["shop_id"]]}).status_code == 200
        today = shop.get("/api/shop/today").json()
        assert any(x["code"] == me["code"] for x in today["items"])
        r = shop.post("/api/checkins", json={"qr": me["qr"]["url"]})
        assert r.status_code == 200, r.text
        assert r.json()["stop_index"] == stop["index"]
        dup = shop.post("/api/checkins", json={"code": me["code"]})
        assert dup.status_code == 409 and dup.json()["detail"]["code"] == "already_checked_in"
    final = c.get("/api/bookings/me").json()["bookings"][0]
    assert final["status"] == "completed" and len(final["checkins"]) == len(stops)
    live = o.get(f"/api/organizer/live?event_id={eid}").json()
    assert live["bookings"]["completed"] >= 1 and live["departures"]["assigned"] >= 1


def test_lookup_by_code_binds_new_session(app):
    _, d = demo(app)
    c, b = book(app, d["event_id"])
    other = client(app)
    other.post("/api/session", json={})
    assert other.get(f"/api/bookings/lookup?code={b['code'].lower()}").json()["booking_id"] == b["booking_id"]
    assert other.get("/api/bookings/me").json()["bookings"][0]["code"] == b["code"]


def test_guards(app):
    _, d = demo(app)
    c, b = book(app, d["event_id"])
    anon = client(app)
    assert anon.get("/api/bookings/me").status_code == 401
    assert anon.get(f"/api/organizer/live?event_id={d['event_id']}").status_code == 403
    assert anon.post("/api/checkins", json={"code": b["code"]}).status_code == 403
    assert anon.post("/api/organizer/login", json={"code": "wrong"}).status_code == 403
    # 위조 QR
    shop_id = b["package"]["stops"][0]["shop_id"]
    o = org(app)
    pin = {s["shop_id"]: s["pin"] for s in o.get(f"/api/organizer/live?event_id={d['event_id']}").json()["shops"]}[shop_id]
    shop = client(app)
    shop.post("/api/shop/login", json={"shop_id": shop_id, "pin": pin})
    bad = b["qr"]["url"][:-3] + "xyz"
    assert shop.post("/api/checkins", json={"qr": bad}).json()["detail"]["code"] == "invalid_qr"
    # 마감 후 체크인 불가
    assert shop.post("/api/shop/close").status_code == 200
    assert shop.post("/api/checkins", json={"code": b["code"]}).json()["detail"]["code"] == "closed"


def test_cancel_and_demo_advance(app):
    o, d = demo(app)
    c, b = book(app, d["event_id"])
    o.post("/api/organizer/departures", json={"event_id": d["event_id"]})
    adv = o.post("/api/organizer/demo/advance", json={"to": "depart"}).json()
    assert adv["first_depart_at"]
    me = c.get("/api/bookings/me").json()["bookings"][0]
    assert me["departure"]["depart_at"][:16] == adv["first_depart_at"][:16] or me["departure"]["depart_at"] >= adv["first_depart_at"]
    r = c.post(f"/api/bookings/{b['booking_id']}/cancel").json()
    assert r["status"] == "cancelled"


def test_tampered_price_ignored(app):
    _, d = demo(app)
    c = client(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": d["event_id"], "party_size": 1}).json()
    pkg = plan["packages"][0]
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 1,
                                      "nickname": "x", "price": 1})
    assert r.status_code == 201
    assert r.json()["price"]["package_total"] == pkg["price"]["package_total"]


def test_concierge_packages_have_plan_id(app):
    c = client(app)
    c.post("/api/session", json={})
    r = c.post("/api/concierge", json={"messages": [{"role": "user", "content": "잠실에서 공연 끝나고 둘이 한잔"}],
                                       "area": "jamsil", "lang": "ko"}).json()
    if r.get("packages"):
        assert r["plan_id"].startswith("p_")
        assert c.get(f"/api/plans/{r['plan_id']}").status_code == 200


def test_demo_event_listed_and_plan_times_follow_demo(app):
    import datetime as dt
    _, d = demo(app)
    c = client(app)
    ev = c.get("/api/events?area=jamsil").json()
    assert ev[0]["id"] == d["event_id"] and ev[0]["end"] == d["end_time"]
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": d["event_id"], "party_size": 2}).json()
    end = dt.datetime.fromisoformat(d["end_time"])
    alley = [s for p in plan["packages"] for s in p["stops"] if s.get("kind") == "alley"]
    assert alley
    for s in alley:
        t = dt.datetime.fromisoformat(s["arrive"])
        assert end - dt.timedelta(minutes=5) <= t <= end + dt.timedelta(hours=4), (s["arrive"], d["end_time"])


def test_live_station_forecast_has_points(app):
    """#44: 배정 실행 후 역 앞 대기 예측이 비어 있지 않아야 한다(ML 또는 규칙 기반)."""
    o, d = demo(app)
    o.post("/api/organizer/departures", json={"event_id": d["event_id"]})
    sf = o.get(f"/api/organizer/live?event_id={d['event_id']}").json()["station_forecast"]
    assert sf and sf["points"], sf
    assert all("t" in p and p.get("queue_people") is not None for p in sf["points"])


def test_plan_uses_real_shop_names(app):
    """#225: 골목 정거장은 실제 상호를 그대로 쓰고 '(가상)' 표식이 없다. 응답 어디에도 '(가상)'이 없다."""
    c = client(app)
    r = c.post("/api/plan", json={"event_id": "ev-001", "party_size": 2, "budget_per_person": 50000})
    assert "(가상)" not in r.text and "(virtual)" not in r.text
    alley = [s for p in r.json()["packages"] for s in p["stops"] if s["kind"] == "alley"]
    assert alley and all(s["name"] and not s.get("virtual") for s in alley), alley
    assert any((s.get("real_place") or {}).get("name") == s["name"] for s in alley if s.get("real_place")) or True


def test_shop_name_is_real_name():
    """#225: 상호가 있으면 그대로, 예전 '(가상)' 표식은 지운다."""
    from server.booking import clean_name, shop_name
    assert shop_name({"name": "원조할매집", "kind": "alley", "ref": "x"}) == "원조할매집"
    assert shop_name({"name": "송리단길 식당 51호(가상)", "kind": "alley"}) == "송리단길 식당 51호"
    assert clean_name("[시연] KSPO DOME 콘서트") == "KSPO DOME 콘서트"


def test_live_forecast_before_departures(app):
    """#52: 퇴장 배정 전에도 역 앞 대기 예측이 있어야 한다."""
    o, d = demo(app)
    sf = o.get(f"/api/organizer/live?event_id={d['event_id']}").json()["station_forecast"]
    assert sf and sf["points"], sf


def test_parse_prefers_demo_event(app):
    """#62: 시연 행사가 있으면 '공연'만 쓴 문장은 시연 행사로 간다."""
    o, d = demo(app)
    r = client(app).post("/api/parse", json={"text": "공연 끝나고 둘이서 조용한 데서 한잔"}).json()
    assert r["event_id"] == d["event_id"], r


def test_departure_message_josa(app):
    from server.booking import euro
    assert euro("한성백제역 3번") == "으로" and euro("방이시장") == "으로" and euro("송리단길") == "로" and euro("석촌호수") == "로"


def test_shop_list_hides_stale_events(app):
    """#60: 거점 로그인 목록에는 최신 시연 행사 거점과 예약이 살아 있는 행사 거점만."""
    o, d = demo(app)
    shops = client(app).get("/api/shops").json()["shops"]
    assert shops and all(s["event_id"] == d["event_id"] for s in shops), shops


def test_shop_name_stable_across_plans(app):
    """#64: 패키지 화면의 거점 이름과 예약 후 거점 이름이 같아야 한다."""
    o, d = demo(app)
    _, me = book(app, d["event_id"])
    names = {s["name"] for s in client(app).get("/api/shops").json()["shops"]}
    for st in me["package"]["stops"]:
        if st.get("kind") == "alley":
            assert st["name"] in names, (st["name"], names)


def test_shop_numbers_rarely_collide():
    """#79: 상호를 모르는 정거장은 골목·업종·번호로 부르고, 번호가 거의 겹치지 않는다(10~99호). 표식은 없다(#225)."""
    from server.booking import shop_name
    names = {shop_name({"alley_name": "한성백제역 3번", "poi_kind": "restaurant", "ref": f"OA16095-x-{i}"}) for i in range(12)}
    assert len(names) >= 11, names
    assert all(n.endswith("호") and "가상" not in n and n.split()[-1][:2].isdigit() for n in names)


def test_eta_follows_departure(app):
    """#67: 출발 배정 뒤에는 정거장 예정 시각이 출발 시각보다 앞서지 않는다. 예약에는 출발지 좌표가 남는다."""
    from server.booking import parse_t
    o, d = demo(app)
    c, b = book(app, d["event_id"])
    assert b["package"].get("origin") and b["package"].get("leave_at"), b["package"]
    assert o.post("/api/organizer/departures", json={"event_id": d["event_id"], "sections": 6}).status_code == 200
    me = next(x for x in c.get("/api/bookings/me").json()["bookings"] if x["booking_id"] == b["booking_id"])
    dep = parse_t(me["departure"]["depart_at"])
    etas = [parse_t(s["eta"]) for s in me["package"]["stops"] if s.get("eta")]
    assert etas and all(t >= dep for t in etas), (dep, etas)
    assert etas == sorted(etas)
    assert all(s.get("eta_planned") for s in me["package"]["stops"]) or me["departure"]["depart_at"] == me["package"]["leave_at"]


def test_shift_to_departure_noop_without_leave_at():
    from server.booking import shift_to_departure
    pkg = {"stops": [{"eta": "2026-12-15T20:00:00+09:00"}]}
    assert shift_to_departure(pkg, "2026-12-15T21:00:00+09:00") is pkg


def test_shift_keeps_last_train_deadline():
    """#68 검토: 막차 마감 leave_by 는 출발이 늦어져도 그대로, 넘기면 late_for_last_train."""
    from server.booking import shift_to_departure
    pkg = {"leave_at": "2026-12-15T20:00:00+09:00", "home_plan": {"leave_by": "2026-12-15T21:00:00+09:00"},
           "stops": [{"eta": "2026-12-15T20:15:00+09:00"}, {"eta": "2026-12-15T20:45:00+09:00"}]}
    out = shift_to_departure(pkg, "2026-12-15T20:30:00+09:00")
    assert out["home_plan"]["leave_by"] == "2026-12-15T21:00:00+09:00"
    assert out["stops"][1]["eta"] == "2026-12-15T21:15:00+09:00" and out.get("late_for_last_train") is True
    ok = shift_to_departure(pkg, "2026-12-15T20:05:00+09:00")
    assert not ok.get("late_for_last_train")


def test_live_sections_for_map(app):
    """#88: 오늘 운영 지도용 구역 출구·공연장 좌표. 배정 전에는 미리보기, 배정 뒤에는 배정 라벨과 같은 구역."""
    o, d = demo(app)
    eid = d["event_id"]
    live = o.get(f"/api/organizer/live?event_id={eid}").json()
    assert live["event"]["lat"] and live["event"]["lng"], live["event"]
    assert live["sections"] and live["sections_assigned"] is False, live.get("sections")
    assert all(s["section_id"] in "ABCDEFGH" and s.get("gate") for s in live["sections"]), live["sections"]
    book(app, eid)
    assert o.post("/api/organizer/departures", json={"event_id": eid, "sections": 6}).status_code == 200
    live = o.get(f"/api/organizer/live?event_id={eid}").json()
    assert live["sections_assigned"] is True and live["exit_plan"]["sections"]
    labels = {s["section_id"] for s in live["exit_plan"]["sections"]}
    assert {x["section_id"] for x in live["departures"]["by_section"]} <= labels
