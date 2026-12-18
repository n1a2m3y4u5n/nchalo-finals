"""확인 10 · 예약 탑승권: 예약에 집(도착지), 실제 상호와 업종, 취소 시각, 막차 방면. 네트워크 없음."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import booking  # noqa: E402
from server.main import create_app  # noqa: E402

MAGOK = {"lat": 37.56, "lng": 126.825}


@pytest.fixture(scope="module")
def app():
    return create_app()


def _book(app, home=None, home_name=None, plan_home=None):
    c = TestClient(app)
    c.post("/api/session", json={})
    o = TestClient(app)
    o.post("/api/organizer/login", json={"code": "test-org"})
    eid = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()["event_id"]
    req = {"area": "jamsil", "mode": "event", "event_id": eid, "party_size": 2}
    if plan_home:
        req["home"] = plan_home
    plan = c.post("/api/plan", json=req).json()
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    body = {"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 2, "nickname": "심사"}
    if home:
        body["home"] = home
    if home_name:
        body["home_name"] = home_name
    r = c.post("/api/bookings", json=body)
    assert r.status_code == 201, r.text
    b = c.post(f"/api/bookings/{r.json()['booking_id']}/pay", json={}).json()
    return c, b


def test_booking_stores_home_from_booking_request(app):
    _, b = _book(app, home=MAGOK, home_name="마곡")
    h = b["package"]["home"]
    assert h["name"] == "마곡" and h["label"] == "집"
    assert h["lat"] == MAGOK["lat"] and h["lng"] == MAGOK["lng"]
    assert h.get("station")  # 집 가까운 역(마곡나루 등)
    assert h["arrive"] and h["arrive_iso"]
    # 집 도착은 계획이 집 정거장에 적은 시각 하나다(막차 시각에서 다시 셈하지 않는다)


def test_booking_home_arrival_equals_plan_home_stop(app):
    """#1: 비교표(계획 집 정거장 arrive)와 예약·결제 완료의 집 도착 시각이 같은 값이다."""
    c = TestClient(app)
    c.post("/api/session", json={})
    o = TestClient(app)
    o.post("/api/organizer/login", json={"code": "test-org"})
    eid = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()["event_id"]
    req = {"area": "jamsil", "mode": "event", "event_id": eid, "party_size": 2, "home": MAGOK, "home_name": "마곡"}
    plan = c.post("/api/plan", json=req).json()
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "home" for s in p["stops"]))
    plan_home = next(s for s in pkg["stops"] if s.get("kind") == "home")
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 2, "nickname": "심사",
                                       "home": MAGOK, "home_name": "마곡"})
    assert r.status_code == 201, r.text
    b = c.post(f"/api/bookings/{r.json()['booking_id']}/pay", json={}).json()
    h = b["package"]["home"]
    assert booking.parse_t(h["arrive_iso"]) == booking.parse_t(plan_home["arrive"])
    # 막차 표시도 한 값: home_plan, detail, binding 이 같은 HH:MM
    hp = b["package"]["home_plan"]
    if hp.get("binding") and hp.get("last_train"):
        assert hp["binding"]["last_train"] == hp["last_train"] == hp["detail"]["last_train"]


def test_booking_home_from_plan_request(app):
    _, b = _book(app, plan_home=MAGOK)
    h = b["package"]["home"]
    assert h["lat"] == MAGOK["lat"] and h["label"] == "집" and h["name"]


def test_booking_without_home_has_no_destination(app):
    _, b = _book(app)
    assert "home" not in b["package"]  # 막차 역을 도착지로 지어내지 않는다


def test_stops_carry_real_names_and_category(app):
    _, b = _book(app, home=MAGOK)
    for s in b["package"]["stops"]:
        assert not booking._FALLBACK_NAME.match(s["name"]), s["name"]
        assert s.get("category"), s


def test_cancel_records_cancelled_at(app):
    c, b = _book(app, home=MAGOK)
    assert b["cancelled_at"] is None
    r = c.post(f"/api/bookings/{b['booking_id']}/cancel").json()
    assert r["status"] == "cancelled" and r["cancelled_at"]
    me = c.get("/api/bookings/me").json()["bookings"][0]
    assert me["cancelled_at"] == r["cancelled_at"]


def test_home_plan_detail_direction_when_timetable_has_it(app):
    _, b = _book(app, home=MAGOK)
    d = b["package"]["home_plan"].get("detail") or {}
    if d:
        assert "direction" in d  # 시간표에 방면이 있으면 종착역 이름, 없으면 None


def test_real_stop_name_prefers_poi_name():
    booking.poi_of("x")  # 색인 로드
    idx = booking._POI_IDX or {}
    if not idx:
        pytest.skip("data/pois.json 없음")
    ref, p = next(iter(idx.items()))
    stop = {"ref": ref, "name": "", "alley_name": "봉은사역 골목", "poi_kind": "cafe"}
    assert booking.real_stop_name(stop) == booking.clean_name(p["name"])
    assert booking.real_stop_name({**stop, "name": "봉은사역 카페 36호"}) == booking.clean_name(p["name"])
    assert booking.real_stop_name({"ref": "none", "name": "", "alley_name": "봉은사역 골목", "poi_kind": "cafe"}).endswith("호")


def test_stop_category():
    assert booking.stop_category({"biz": "커피숍", "poi_kind": "cafe"}) == "커피숍"
    assert booking.stop_category({"biz": "기타 휴게음식점", "poi_kind": "cafe"}) == "카페"
    assert booking.stop_category({"real_place": {"category": "음식점 > 한식"}, "poi_kind": "restaurant"}) == "한식"


def test_home_of_arrive_from_last_train():
    """집 정거장이 없을 때만 막차 기준으로 추정한다."""
    pkg = {"stops": [], "home_plan": {"mode": "subway", "detail": {
        "last_train_iso": "2026-12-17T00:54:00+09:00", "lat": 37.5145, "lng": 127.0603, "direction": "김포공항"}}}
    h = booking.home_of(pkg, {}, MAGOK, "마곡")
    assert h["name"] == "마곡" and h["arrive_iso"] > "2026-12-17T00:54"
    assert booking.home_of({"stops": []}, {}, None, None) is None


def test_home_of_uses_plan_home_stop_arrival():
    """#1: 계획의 집 정거장 도착(22:32)이 있으면 막차(00:51)에서 다시 셈한 01:10이 아니라 그 값을 쓴다."""
    pkg = {"stops": [{"kind": "home", "name": "집", "lat": MAGOK["lat"], "lng": MAGOK["lng"], "arrive": "2026-12-17T22:32:00+09:00"}],
           "home_plan": {"mode": "subway", "detail": {"last_train_iso": "2026-12-18T00:51:00+09:00", "lat": 37.5145, "lng": 127.0603}}}
    h = booking.home_of(pkg, {}, MAGOK, "마곡")
    assert h["arrive"] == "22:32" and h["arrive_iso"].startswith("2026-12-17T22:32")
    # 예약한 집이 계획의 집과 3km 넘게 다르면 막차 기준 추정
    far = booking.home_of(pkg, {}, {"lat": 37.30, "lng": 127.0}, "수원")
    assert far["arrive_iso"] > "2026-12-18T00:51"


def test_home_of_uses_home_options_arrival_and_last_walk():
    """귀가 선택지(home_options)가 있으면 도착 시각과 마지막 도보 구간(역·분·거리)을 쓰고, 택시·자차면 역 도보를 붙이지 않는다."""
    seongsu = {"lat": 37.543, "lng": 127.051}
    pkg = {
        "stops": [{"kind": "home", "name": "성수", "lat": seongsu["lat"], "lng": seongsu["lng"], "arrive": "2026-12-18T22:27:36+09:00"}],
        "home_plan": {
            "mode": "subway",
            "home_options": [
                {"kind": "fastest", "default": True, "depart_at": "2026-12-18T21:55:00+09:00", "arrive_at": "2026-12-18T22:28:00+09:00",
                 "sections": [
                     {"mode": "subway", "line": "수인분당선", "from_name": "선정릉", "to_name": "서울숲", "minutes": 7.0},
                     {"mode": "walk", "minutes": 5.4, "distance_m": 440, "from_name": "서울숲", "to_name": "집"},
                 ]},
                {"kind": "car", "default": False, "depart_at": "2026-12-18T21:55:00+09:00", "arrive_at": "2026-12-18T22:15:00+09:00",
                 "sections": [{"mode": "car", "minutes": 20, "from_name": "가게", "to_name": "집"}]},
            ],
        },
    }
    h = booking.home_of(pkg, {}, seongsu, "성수")
    assert h["arrive"] == "22:28" and h["arrive_iso"] == "2026-12-18T22:28:00+09:00"
    assert h["station"] == "서울숲" and h["walk_min"] == 5 and h["walk_m"] == 440

    # 자차를 고른 경우: 도착 시각은 자차 도착, 역 도보는 붙이지 않는다
    car_pkg = {**pkg, "home_choice": {"index": 1, "kind": "car", "mode": "car"},
               "home_plan": {"mode": "subway", "home_options": [
                   {**pkg["home_plan"]["home_options"][0], "default": False},
                   {**pkg["home_plan"]["home_options"][1], "default": True},
               ]}}
    hc = booking.home_of(car_pkg, {}, seongsu, "성수")
    assert hc["arrive"] == "22:15" and "walk_min" not in hc

    # 출발 배정 시각이 10분 늦어지면 home.arrive_iso 와 home_options.arrive_at 이 함께 10분 밀린다
    shifted = booking.shift_to_departure(
        {"leave_at": "2026-12-18T20:20:00+09:00", "stops": [{"eta": "2026-12-18T20:30:00+09:00"}],
         "home": h, "home_plan": pkg["home_plan"]},
        "2026-12-18T20:30:00+09:00",
    )
    assert shifted["home"]["arrive"] == "22:38"
    assert shifted["home_plan"]["home_options"][0]["arrive_at"] == "2026-12-18T22:38:00+09:00"
