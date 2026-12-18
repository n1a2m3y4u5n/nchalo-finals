"""예약 뒤 시간 변경 요청 (#670): 손님 요청 → 사장님 목록 → 수락·거절, 다른 손님·체크인·잘못된 분은 막는다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402

from server.tests.test_booking import app, book, client, demo  # noqa: E402,F401


def shop_of(app, o, eid, shop_id):
    pins = {s["shop_id"]: s["pin"] for s in o.get(f"/api/organizer/live?event_id={eid}").json()["shops"]}
    c = client(app)
    assert c.post("/api/shop/login", json={"shop_id": shop_id, "pin": pins[shop_id]}).status_code == 200
    return c


@pytest.fixture(scope="module")
def setup(app):
    o, d = demo(app)
    c, b = book(app, d["event_id"])
    stop = next(s for s in b["package"]["stops"] if s.get("shop_id"))
    return o, d["event_id"], c, b, stop


def test_ask_then_shop_accepts(app, setup):
    o, eid, c, b, stop = setup
    r = c.post(f"/api/bookings/{b['booking_id']}/change-requests", json={"stop_index": stop["index"], "minutes": 30, "note": "공연이 늦게 끝나요"})
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["status"] == "pending" and q["minutes"] == 30 and q["shop_id"] == stop["shop_id"]
    if q["eta"]:
        assert q["want_at"] > q["eta"]
    shop = shop_of(app, o, eid, stop["shop_id"])
    got = shop.get("/api/shop/change-requests").json()["requests"]
    mine = next(x for x in got if x["request_id"] == q["request_id"])
    assert mine["code"] == b["code"] and mine["party_size"] == 2 and mine["note"] == "공연이 늦게 끝나요"
    a = shop.post(f"/api/shop/change-requests/{q['request_id']}", json={"accept": True})
    assert a.status_code == 200 and a.json()["status"] == "accepted"
    again = shop.post(f"/api/shop/change-requests/{q['request_id']}", json={"accept": False})
    assert again.status_code == 409
    lst = c.get(f"/api/bookings/{b['booking_id']}/change-requests").json()["requests"]
    assert lst[0]["status"] == "accepted"


def test_new_request_replaces_pending_and_decline(app, setup):
    o, eid, c, b, stop = setup
    first = c.post(f"/api/bookings/{b['booking_id']}/change-requests", json={"stop_index": stop["index"], "minutes": 15}).json()
    second = c.post(f"/api/bookings/{b['booking_id']}/change-requests", json={"stop_index": stop["index"], "minutes": -15}).json()
    lst = {x["request_id"]: x["status"] for x in c.get(f"/api/bookings/{b['booking_id']}/change-requests").json()["requests"]}
    assert lst[first["request_id"]] == "replaced" and lst[second["request_id"]] == "pending"
    shop = shop_of(app, o, eid, stop["shop_id"])
    ids = [x["request_id"] for x in shop.get("/api/shop/change-requests").json()["requests"]]
    assert first["request_id"] not in ids
    assert shop.post(f"/api/shop/change-requests/{first['request_id']}", json={"accept": True}).status_code == 404
    d = shop.post(f"/api/shop/change-requests/{second['request_id']}", json={"accept": False})
    assert d.json()["status"] == "declined"


def test_guards(app, setup):
    o, eid, c, b, stop = setup
    url = f"/api/bookings/{b['booking_id']}/change-requests"
    assert c.post(url, json={"stop_index": stop["index"], "minutes": 0}).status_code == 400
    assert c.post(url, json={"stop_index": stop["index"], "minutes": 7}).status_code == 400
    assert c.post(url, json={"stop_index": stop["index"], "minutes": 300}).status_code == 422
    home = next((s for s in b["package"]["stops"] if not s.get("shop_id")), None)
    if home is not None:
        assert c.post(url, json={"stop_index": home["index"], "minutes": 30}).status_code == 404
    other = client(app)
    other.post("/api/session", json={})
    assert other.post(url, json={"stop_index": stop["index"], "minutes": 30}).status_code in (401, 404)
    assert other.get(url).status_code in (401, 404)
    # 다른 가게 사장님은 이 요청에 답할 수 없다
    q = c.post(url, json={"stop_index": stop["index"], "minutes": 20}).json()
    others = [s for s in b["package"]["stops"] if s.get("shop_id") and s["shop_id"] != stop["shop_id"]]
    if others:
        sh2 = shop_of(app, o, eid, others[0]["shop_id"])
        assert sh2.post(f"/api/shop/change-requests/{q['request_id']}", json={"accept": True}).status_code == 404
    # 체크인한 가게는 더 묻지 않는다
    shop = shop_of(app, o, eid, stop["shop_id"])
    assert shop.post("/api/checkins", json={"code": b["code"]}).status_code == 200
    r = c.post(url, json={"stop_index": stop["index"], "minutes": 30})
    assert r.status_code == 409 and r.json().get("code", r.json().get("detail", {}).get("code")) in ("already_checked_in", None)


def test_no_session_reason():
    """세션이 없을 때 원인(쿠키 없음 / 모르는 세션)을 detail.reason 에 담는다(#728)."""
    from fastapi.testclient import TestClient
    from server.main import create_app
    c = TestClient(create_app())
    r = c.get("/api/bookings/me")
    assert r.status_code == 401 and r.json()["detail"]["reason"] == "no_cookie"
    c.cookies.set("nc_sid", "s_nope")
    r = c.get("/api/bookings/me")
    assert r.status_code == 401 and r.json()["detail"]["reason"] == "unknown_session"
