"""예약 무결성(#98): 정원 확인이 쓰기 트랜잭션 안에서 일어나는지, Idempotency-Key 재전송이 같은 예약을 돌려주는지."""
from __future__ import annotations

import threading
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def fresh_event(app):
    o = TestClient(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    r = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()
    return o, r["event_id"]


def new_plan(app, eid, party=1):
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": eid, "party_size": party}).json()
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    return plan["plan_id"], pkg["id"]


def body(plan_id, pkg_id, party=1, nick="손님"):
    return {"plan_id": plan_id, "package_id": pkg_id, "party_size": party, "nickname": nick}


def set_capacity(app, eid, cap):
    store = app.state.booking_store
    store.x("UPDATE shops SET capacity=? WHERE event_id=?", (cap, eid))


def seed_shops(app, eid, plan_id, pkg_id):
    """첫 예약이 거점을 만든다. 이 예약이 자리 1을 쓴다."""
    c = TestClient(app)
    c.post("/api/session", json={})
    r = c.post("/api/bookings", json=body(plan_id, pkg_id))
    assert r.status_code == 201, r.text
    return c, r.json()


def test_concurrent_bookings_never_exceed_capacity(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    seed_shops(app, eid, plan_id, pkg_id)          # 자리 1 사용
    set_capacity(app, eid, 5)                       # 남은 자리 4
    results: list[int] = []
    codes: list[str | None] = []
    gate = threading.Barrier(10)

    def worker():
        c = TestClient(app)
        c.post("/api/session", json={})
        gate.wait()
        r = c.post("/api/bookings", json=body(plan_id, pkg_id))
        results.append(r.status_code)
        codes.append((r.json().get("detail") or {}).get("code") if r.status_code == 409 else None)

    ts = [threading.Thread(target=worker) for _ in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count(201) == 4, results
    assert results.count(409) == 6, results
    assert set(c for c in codes if c) == {"sold_out"}
    # 거점마다 합계가 정원을 넘지 않는다
    store = app.state.booking_store
    n = store.one("SELECT COUNT(*) n FROM bookings WHERE event_id=?", (eid,))["n"]
    assert n == 5


def test_party_larger_than_remaining_is_sold_out_and_cancel_frees(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    seed_shops(app, eid, plan_id, pkg_id)
    set_capacity(app, eid, 4)                       # 남은 자리 3
    c = TestClient(app)
    c.post("/api/session", json={})
    r = c.post("/api/bookings", json=body(plan_id, pkg_id, party=4))
    assert r.status_code == 409, r.text
    d = r.json()
    assert d["detail"]["code"] == "sold_out" and d["detail"]["remaining"] == 3
    assert "자리" in d["error"]
    ok3 = c.post("/api/bookings", json=body(plan_id, pkg_id, party=3))
    assert ok3.status_code == 201, ok3.text
    assert c.post("/api/bookings", json=body(plan_id, pkg_id, party=1)).status_code == 409
    # 취소하면 자리가 돌아온다
    assert c.post(f"/api/bookings/{ok3.json()['booking_id']}/cancel").status_code == 200
    assert c.post("/api/bookings", json=body(plan_id, pkg_id, party=3)).status_code == 201


def test_capacity_null_is_unlimited(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    seed_shops(app, eid, plan_id, pkg_id)
    set_capacity(app, eid, None)
    c = TestClient(app)
    c.post("/api/session", json={})
    for _ in range(3):
        assert c.post("/api/bookings", json=body(plan_id, pkg_id, party=8)).status_code == 201


def test_closed_shop_blocks_new_booking_only(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    c, first = seed_shops(app, eid, plan_id, pkg_id)
    store = app.state.booking_store
    store.x("UPDATE shops SET closed_at='2026-12-16T23:00:00+09:00' WHERE event_id=?", (eid,))
    r = c.post("/api/bookings", json=body(plan_id, pkg_id))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "closed", r.text
    # 이미 만든 예약은 그대로 읽힌다
    got = c.get("/api/bookings/me").json()["bookings"]
    assert [b["booking_id"] for b in got] == [first["booking_id"]]


def test_idempotency_key_returns_same_booking(app, monkeypatch):
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "0")   # 정원과 무관한 시험: 고른 골목 정원(공식 추정)이 작아도 매진되지 않게
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    c = TestClient(app)
    c.post("/api/session", json={})
    h = {"Idempotency-Key": "req-abc-123"}
    r1 = c.post("/api/bookings", json=body(plan_id, pkg_id, party=2), headers=h)
    r2 = c.post("/api/bookings", json=body(plan_id, pkg_id, party=2), headers=h)
    assert r1.status_code == 201 and r2.status_code == 200, (r1.text, r2.text)
    assert r1.json()["booking_id"] == r2.json()["booking_id"]
    assert r1.json()["code"] == r2.json()["code"]
    assert len(c.get("/api/bookings/me").json()["bookings"]) == 1
    # 키가 없으면 매번 새 예약
    a = c.post("/api/bookings", json=body(plan_id, pkg_id))
    b = c.post("/api/bookings", json=body(plan_id, pkg_id))
    assert a.status_code == b.status_code == 201 and a.json()["booking_id"] != b.json()["booking_id"]
    # 다른 키는 새 예약
    r3 = c.post("/api/bookings", json=body(plan_id, pkg_id, party=2), headers={"Idempotency-Key": "req-other"})
    assert r3.status_code == 201 and r3.json()["booking_id"] != r1.json()["booking_id"]


def test_idempotency_key_scoped_to_session(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    h = {"Idempotency-Key": "same-key"}
    ids = []
    for _ in range(2):
        c = TestClient(app)
        c.post("/api/session", json={})
        r = c.post("/api/bookings", json=body(plan_id, pkg_id), headers=h)
        assert r.status_code == 201
        ids.append(r.json()["booking_id"])
    assert ids[0] != ids[1]


def test_idempotency_conflict_on_different_body(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    c = TestClient(app)
    c.post("/api/session", json={})
    h = {"Idempotency-Key": "k-1"}
    assert c.post("/api/bookings", json=body(plan_id, pkg_id, party=2), headers=h).status_code == 201
    r = c.post("/api/bookings", json=body(plan_id, pkg_id, party=3), headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "idempotency_conflict", r.text
    r = c.post("/api/bookings", json=body(plan_id, pkg_id, party=2, nick="다른이름"), headers=h)
    assert r.status_code == 409
    assert len(c.get("/api/bookings/me").json()["bookings"]) == 1


def test_idempotency_key_length_limit(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    c = TestClient(app)
    c.post("/api/session", json={})
    assert c.post("/api/bookings", json=body(plan_id, pkg_id), headers={"Idempotency-Key": "k" * 81}).status_code == 422
    assert c.post("/api/bookings", json=body(plan_id, pkg_id), headers={"Idempotency-Key": "k" * 80}).status_code == 201


def test_concurrent_same_key_creates_one_booking(app):
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    c0 = TestClient(app)
    c0.post("/api/session", json={})
    cookies = dict(c0.cookies)
    out: list[tuple[int, str]] = []
    gate = threading.Barrier(6)

    def worker():
        c = TestClient(app, cookies=cookies)
        gate.wait()
        r = c.post("/api/bookings", json=body(plan_id, pkg_id), headers={"Idempotency-Key": "double-click"})
        out.append((r.status_code, r.json().get("booking_id")))

    ts = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(s for s, _ in out).count(201) == 1 and all(s in (200, 201) for s, _ in out), out
    assert len({b for _, b in out}) == 1


def test_plan_seats_marks_packages_short_of_seats(app):
    """#649: 409 뒤 '다른 동선 보기'는 같은 인원이 그대로 예약되는 코스만 가려 낸다."""
    _, eid = fresh_event(app)
    plan_id, pkg_id = new_plan(app, eid)
    seed_shops(app, eid, plan_id, pkg_id)
    set_capacity(app, eid, 4)                       # 남은 자리 3
    c = TestClient(app)
    c.post("/api/session", json={})
    got = c.get(f"/api/plans/{plan_id}/seats?party_size=4").json()
    row = next(x for x in got["packages"] if x["package_id"] == pkg_id)
    assert got["party_size"] == 4 and row["bookable"] is False
    assert row["short"] and row["short"][0]["remaining"] == 3
    ok3 = c.get(f"/api/plans/{plan_id}/seats?party_size=3").json()
    assert next(x for x in ok3["packages"] if x["package_id"] == pkg_id)["bookable"] is True
    assert c.get("/api/plans/p_nope/seats?party_size=2").status_code == 404
