"""데모로 둘러보기(#데모 입구): 코드 없이 거점·콘솔을 여는 세션은 실제 상태를 바꾸지 못한다.

코드는 테스트 안에서만 쓰는 가짜 값이다(NCHALO_ORG_CODE=test-code-123).
"""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402

FAKE_CODE = "test-code-123"


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("NCHALO_ORG_CODE", FAKE_CODE)
    monkeypatch.setenv("NCHALO_DB_PATH", ":memory:")
    return create_app()


def real_org(app):
    c = TestClient(app)
    assert c.post("/api/organizer/login", json={"code": FAKE_CODE}).status_code == 200
    return c


def book(app, event_id):
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": event_id, "party_size": 2}).json()
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 2, "nickname": "손님"})
    assert r.status_code == 201, r.text
    b = c.post(f"/api/bookings/{r.json()['booking_id']}/pay", json={"method": "virtual"}).json()
    assert b["status"] == "confirmed"
    return b


def fake_real_booking(app, from_id):
    """시연이 아닌 행사(ev-001)의 확정 예약을 DB에 바로 만든다. 정거장은 시연 예약 것을 그대로 써서
    데모 거점이 들어 있는 최악의 경우를 본다. QR 표(ticket)도 진짜 서명으로 만든다."""
    from server.booking import qr_sig
    store = app.state.booking_store
    src = dict(store.one("SELECT * FROM bookings WHERE id=?", (from_id,)))
    bid, code, tid = "b_realtest", "RL2345", "t_realtest"
    src.update(id=bid, code=code, event_id="ev-001", status="confirmed", idem_key=None)
    cols = ",".join(src)
    store.x(f"INSERT INTO bookings({cols}) VALUES({','.join('?' * len(src))})", tuple(src.values()))
    store.x("INSERT INTO tickets(id, booking_id, sig, created_at) VALUES(?,?,?,?)", (tid, bid, qr_sig(store, tid), "x"))
    return {"booking_id": bid, "code": code, "qr": {"url": f"https://x/#/checkin/{tid}.{qr_sig(store, tid)}"}}


@pytest.fixture()
def demo_ready(app):
    o = real_org(app)
    d = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()
    assert d["event_id"].startswith("demo-") and d["shops"]
    return o, d


# ---------------------------------------------------------------- 실제 코드 경로는 그대로
def test_real_code_login_unchanged(app):
    c = TestClient(app)
    assert c.post("/api/organizer/login", json={"code": "wrong"}).status_code == 403
    r = c.post("/api/organizer/login", json={"code": FAKE_CODE})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert c.get("/api/demo/whoami").json() == {"shop_demo": False, "org_demo": False, "org": True, "shop": False}
    # 코드 로그인은 쓰기 동작도 된다
    assert c.post("/api/organizer/demo/reset", json={"end_in_min": 20}).status_code == 200
    live = c.get("/api/organizer/live").json()
    assert live["demo"] is False and all(s["pin"] for s in live["shops"])


def test_real_shop_pin_login_unchanged(app, demo_ready):
    _, d = demo_ready
    s = d["shops"][0]
    c = TestClient(app)
    assert c.post("/api/shop/login", json={"shop_id": s["shop_id"], "pin": "000000" if s["pin"] != "000000" else "111111"}).status_code == 403
    assert c.get("/api/demo/whoami").json()["shop"] is False
    assert c.post("/api/shop/login", json={"shop_id": s["shop_id"], "pin": s["pin"]}).status_code == 200
    assert c.get("/api/demo/whoami").json()["shop"] is True
    assert c.get("/api/shop/today").json()["shop"]["demo"] is False


def test_no_secret_in_demo_responses(app, demo_ready):
    c = TestClient(app)
    for r in (c.post("/api/demo/org"), c.get("/api/demo/shops"), c.post("/api/demo/shop", json={})):
        assert FAKE_CODE not in r.text and '"pin"' not in r.text


# ---------------------------------------------------------------- 데모 콘솔: 보기만
def test_demo_org_reads_but_cannot_mutate(app, demo_ready):
    c = TestClient(app)
    assert c.get("/api/organizer/live").status_code == 403  # 데모 입구를 거치기 전에는 막힌다
    r = c.post("/api/demo/org")
    assert r.status_code == 200 and r.json()["demo"] is True
    assert c.get("/api/demo/whoami").json()["org_demo"] is True
    live = c.get("/api/organizer/live")
    assert live.status_code == 200
    assert live.json()["demo"] is True and all(s["pin"] is None for s in live.json()["shops"])
    assert c.get("/api/organizer/events").status_code == 200
    for path, body in (("/api/organizer/departures", {}), ("/api/organizer/demo/reset", {"end_in_min": 20}),
                       ("/api/organizer/demo/advance", {"to": "end"}), ("/api/demo/preference-seed", {}),
                       ("/api/demo/preference-party", {"party": "dessert"})):
        r = c.post(path, json=body)
        assert r.status_code == 403, (path, r.text)
        assert r.json()["detail"]["code"] == "demo_readonly"
        assert r.json()["error"] == "데모에서는 실제로 보내지 않아요"


def test_demo_org_departures_leave_bookings_untouched(app, demo_ready):
    o, d = demo_ready
    b = book(app, d["event_id"])
    c = TestClient(app)
    c.post("/api/demo/org")
    assert c.post("/api/organizer/departures", json={"event_id": d["event_id"]}).status_code == 403
    assert o.get("/api/organizer/live", params={"event_id": d["event_id"]}).json()["departures"]["assigned"] == 0
    assert b["departure"] is None


def test_demo_exit_and_expiry(app, demo_ready):
    c = TestClient(app)
    c.post("/api/demo/org")
    assert c.post("/api/demo/exit", json={"kind": "org"}).json()["ended"] is True
    assert c.get("/api/organizer/live").status_code == 403
    # 2시간이 지난 데모 세션은 받지 않는다
    c.post("/api/demo/org")
    store = app.state.booking_store
    store.x("UPDATE auth SET expires_at='2000-01-01T00:00:00+09:00' WHERE role='org_demo'")
    assert c.get("/api/organizer/live").status_code == 403
    # 코드로 들어온 세션은 demo/exit 로 끝나지 않는다
    o = real_org(app)
    assert o.post("/api/demo/exit", json={"kind": "org"}).json()["ended"] is False
    assert o.get("/api/organizer/live").status_code == 200


# ---------------------------------------------------------------- 데모 거점: 시연 행사 예약만
def test_demo_shop_only_demo_event(app, demo_ready):
    o, d = demo_ready
    shops = TestClient(app).get("/api/demo/shops").json()["shops"]
    assert shops and all(s["event_id"] == d["event_id"] for s in shops)
    # 시연 거점이 아닌 가게는 고를 수 없다
    assert TestClient(app).post("/api/demo/shop", json={"shop_id": "nope"}).status_code == 404

    demo_b = book(app, d["event_id"])
    stop = next(s for s in demo_b["package"]["stops"] if s.get("shop_id"))
    real = fake_real_booking(app, demo_b["booking_id"])  # 같은 가게가 들어 있지만 시연이 아닌 행사의 예약
    c = TestClient(app)
    r = c.post("/api/demo/shop", json={"shop_id": stop["shop_id"]})
    assert r.status_code == 200 and r.json()["demo"] is True
    today = c.get("/api/shop/today").json()
    assert today["shop"]["demo"] is True and today["shop"]["event_id"] == d["event_id"]

    # 실제 예약: 번호로도 QR로도 못 건드리고, 있는지도 알 수 없다
    r = c.post("/api/checkins", json={"code": real["code"]})
    assert r.status_code == 404 and "stops" not in r.json()["detail"]
    r = c.post("/api/checkins", json={"qr": real["qr"]["url"]})
    assert r.status_code == 404
    store = app.state.booking_store
    assert not store.one("SELECT 1 FROM checkins WHERE booking_id=?", (real["booking_id"],))

    # 시연 행사 예약은 체크인된다
    r = c.post("/api/checkins", json={"code": demo_b["code"]})
    assert r.status_code == 200, r.text
    # 마감은 데모에서 막는다
    r = c.post("/api/shop/close")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "demo_readonly"
    assert not store.one("SELECT closed_at FROM shops WHERE id=?", (stop["shop_id"],))["closed_at"]


def test_demo_rate_limit(app, demo_ready):
    c = TestClient(app)
    codes = [c.post("/api/demo/org").status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429
