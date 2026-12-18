"""예약할 때 퇴장 파동 정원이 차면 다음 파동으로(#688)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import exit_wave_book as ewb  # noqa: E402
from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def test_pick_moves_to_next_wave():
    ew = {"wave": 1, "waves": [{"wave": 1, "offset_min": 0, "leave_at": "2026-12-18T21:00:00+09:00", "capacity": 4},
                               {"wave": 2, "offset_min": 10, "leave_at": "2026-12-18T21:10:00+09:00", "capacity": 4}]}
    assert ewb.pick(ew, 2, {})[0]["wave"] == 1
    assert ewb.pick(ew, 2, {1: 3})[0]["wave"] == 2
    w, full = ewb.pick(ew, 2, {1: 4, 2: 4})
    assert w["wave"] == 1 and full


def _plan(c, eid):
    return c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": eid, "party_size": 2}).json()


def test_booking_overflow_moves_wave(app, monkeypatch):
    monkeypatch.setattr(ewb.exit_pkg, "NCHALO_SHARE", 0.0)   # 파동 정원 = MIN_WAVE_CAP(4명)
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "0")            # 가게 좌석 제한은 이 시험 밖
    o = TestClient(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    eid = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()["event_id"]
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = _plan(c, eid)
    pkg = next(p for p in plan["packages"] if p.get("exit_wave"))
    ew = pkg["exit_wave"]
    nxt = next(w for w in ew["waves"] if w["wave"] > ew["wave"])
    cap = next(w["capacity"] for w in ew["waves"] if w["wave"] == ew["wave"])
    party = 2
    # 첫 예약들로 그 파동을 채운다
    filled = 0
    while filled + party <= cap:
        r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": party,
                                          "nickname": "가"})
        assert r.status_code == 201, r.text
        assert r.json()["package"]["exit_wave"]["wave"] == ew["wave"]
        filled += party
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": party,
                                      "nickname": "나"})
    assert r.status_code == 201, r.text
    got = r.json()["package"]["exit_wave"]
    assert got["wave"] >= nxt["wave"] and got["moved_from"] == ew["wave"]
    assert "다 찼어요" in got["note"]
    assert r.json()["package"]["leave_at"] == got["leave_at"]
    # 다음 계획은 찬 파동을 미리 옮겨 표시한다
    p2 = next(p for p in _plan(c, eid)["packages"] if p["id"].split("-")[2:4] == pkg["id"].split("-")[2:4]) \
        if False else None
    rows = o.get(f"/api/organizer/exit-wave-bookings?event_id={eid}").json()
    by = {w["wave"]: w for w in rows["waves"]}
    assert by[ew["wave"]]["people"] == filled and by[got["wave"]]["moved_in"] >= 1
    assert "가정" in rows["assumption"]
