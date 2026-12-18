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
    hp = b["package"]["home_plan"]
    if hp.get("mode") == "subway" and (hp.get("detail") or {}).get("last_train_iso"):
        assert h["arrive"] and h["arrive_iso"] > hp["detail"]["last_train_iso"]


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
    pkg = {"stops": [], "home_plan": {"mode": "subway", "detail": {
        "last_train_iso": "2026-12-17T00:54:00+09:00", "lat": 37.5145, "lng": 127.0603, "direction": "김포공항"}}}
    h = booking.home_of(pkg, {}, MAGOK, "마곡")
    assert h["name"] == "마곡" and h["arrive_iso"] > "2026-12-17T00:54"
    assert booking.home_of({"stops": []}, {}, None, None) is None
