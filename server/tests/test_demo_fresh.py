"""데모 관객 입구(#demo-fresh): 들어올 때마다 새 세션, 이전 데모의 예약이 보이지 않고, 오래되거나 넘치는 데모 세션은 지운다."""
from __future__ import annotations

import datetime as dt
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import booking  # noqa: E402
from server.main import create_app  # noqa: E402


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("NCHALO_DB_PATH", ":memory:")
    return create_app()


def test_each_entry_gets_new_empty_session(app):
    c = TestClient(app)
    r1 = c.post("/api/demo/user", json={})
    assert r1.status_code == 200 and r1.json()["session_id"].startswith("sd_")
    sid1 = r1.json()["session_id"]
    assert c.get("/api/bookings/me").json()["bookings"] == []
    # 이전 데모의 예약이 있는 것처럼 묶어 둔다
    store = app.state.booking_store
    store.x("INSERT INTO booking_sessions(booking_id, session_id) VALUES(?,?)", ("b_x", sid1))
    r2 = c.post("/api/demo/user", json={})
    sid2 = r2.json()["session_id"]
    assert sid2 != sid1 and c.cookies.get("nc_sid") == sid2
    assert c.get("/api/bookings/me").json()["bookings"] == []
    # 보통 관객 세션(/api/session)은 그대로 이어진다
    assert c.post("/api/session", json={}).json()["session_id"] == sid2


def test_regular_session_unchanged(app):
    c = TestClient(app)
    s = c.post("/api/session", json={}).json()["session_id"]
    assert s.startswith("s_")
    assert c.post("/api/session", json={}).json()["session_id"] == s


def test_prune_expired_and_cap(app, monkeypatch):
    store = app.state.booking_store
    old = booking.iso(booking.now() - dt.timedelta(hours=booking.DEMO_USER_HOURS + 1))
    store.x("INSERT INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)", ("sd_old", None, old, old))
    store.x("INSERT INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)", ("s_real", None, old, old))
    store.x("INSERT INTO booking_sessions(booking_id, session_id) VALUES(?,?)", ("b_old", "sd_old"))
    monkeypatch.setattr(booking, "DEMO_USER_CAP", 3)
    c = TestClient(app)
    for _ in range(5):
        assert c.post("/api/demo/user", json={}).status_code == 200
    ids = [r["id"] for r in store.q("SELECT id FROM sessions")]
    assert "sd_old" not in ids and "s_real" in ids
    assert sum(1 for i in ids if i.startswith("sd_")) <= 3
    assert not store.q("SELECT 1 FROM booking_sessions WHERE session_id='sd_old'")


def test_rate_limited(app, monkeypatch):
    monkeypatch.setattr(booking, "DEMO_RATE_PER_MIN", 2)
    c = TestClient(app)
    codes = [c.post("/api/demo/user", json={}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
