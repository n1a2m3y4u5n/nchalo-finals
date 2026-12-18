"""예약에 금액권 액면과 낸 값이 남는다(#698). 고른 액면은 서버가 같은 규칙으로 다시 센다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402

PLAN = {"area": "mapo", "mode": "daily", "start": "2026-12-18T19:30:00+09:00", "duration_min": 240, "prefs": ["맛집"],
        "home": {"lat": 37.60, "lng": 127.03}}


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest.mark.skipif(not __import__('engine.router', fromlist=['VOUCHERS']).VOUCHERS, reason='금액권을 끈 동안(12-19)')
def test_booking_keeps_voucher_face_and_paid(app, monkeypatch):
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "0")
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=2", json=PLAN).json()
    pk = next(p for p in plan["packages"] if any((s.get("item") or {}).get("voucher") for s in p["stops"]))
    vs = [s for s in pk["stops"] if (s.get("item") or {}).get("voucher") and s.get("kind") == "alley"]   # 체크인 정거장
    base = {"plan_id": plan["plan_id"], "package_id": pk["id"], "party_size": 1, "nickname": "금액권"}

    r = c.post("/api/bookings", json=base)
    assert r.status_code == 201, r.text
    stops = [s for s in r.json()["package"]["stops"] if s.get("voucher_face")]
    assert [s["voucher_face"] for s in stops] == [s["item"]["voucher"]["face"] for s in vs]
    assert [s["paid_won"] for s in stops] == [s["item"]["package"] for s in vs]

    top = {str(s["order"]): s["item"]["voucher"]["options"][-1] for s in vs}
    r2 = c.post("/api/bookings", json=dict(base, nickname="큰 금액권", vouchers=top))
    assert r2.status_code == 201, r2.text
    b2 = r2.json()
    assert [s["voucher_face"] for s in b2["package"]["stops"] if s.get("voucher_face")] == list(top.values())
    assert b2["price"]["package_total"] >= r.json()["price"]["package_total"]

    # 선택지에 없는 액면은 무시(기본 액면 그대로)
    r3 = c.post("/api/bookings", json=dict(base, nickname="엉뚱", vouchers={k: 12345 for k in top}))
    assert r3.status_code == 201
    assert r3.json()["price"]["package_total"] == r.json()["price"]["package_total"]
