"""#379: 일행 연령 구성 party_ages — API 검증, plan 결과, 예약 호환, AI 컨시어지 맥락."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai import context_block  # noqa: E402
from server.main import create_app  # noqa: E402
from server.schemas import ConciergeRequest, PartyAges  # noqa: E402
from server.slots import slot_state  # noqa: E402

PLAN = {"area": "mapo", "mode": "daily", "start": "2026-12-18T19:30:00+09:00", "duration_min": 240, "prefs": ["술"],
        "home": {"lat": 37.60, "lng": 127.03}}


@pytest.fixture(scope="module")
def app():
    return create_app()


def test_plan_total_and_no_bars(app):
    c = TestClient(app)
    r = c.post("/api/plan?k=3", json=dict(PLAN, party_size=9, party_ages={"adult": 2, "teen": 1, "child": 0}))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["request"]["party_size"] == 3                      # 합계가 party_size 를 정한다
    assert body["request"]["party_ages"] == {"adult": 2, "teen": 1, "child": 0}
    for p in body["packages"]:
        assert p["meta"]["party_size"] == 3
        assert all(s.get("poi_kind") != "bar" for s in p["stops"])


def test_plan_without_ages_is_unchanged(app):
    r = TestClient(app).post("/api/plan?k=2", json=dict(PLAN, party_size=2))
    assert r.status_code == 200, r.text
    assert r.json()["packages"][0]["meta"]["party_ages"] == {"adult": 2, "teen": 0, "child": 0}


def test_child_needs_guardian(app):
    c = TestClient(app)
    assert c.post("/api/plan", json=dict(PLAN, party_ages={"adult": 0, "teen": 0, "child": 2})).status_code == 422
    assert c.post("/api/plan", json=dict(PLAN, party_ages={"adult": 0, "teen": 0, "child": 0})).status_code == 422
    assert c.post("/api/plan", json=dict(PLAN, party_ages={"adult": 0, "teen": 2, "child": 0})).status_code == 200
    with pytest.raises(ValueError):
        PartyAges(adult=0, child=1)


def test_booking_keeps_total_and_ages(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=3", json=dict(PLAN, party_ages={"adult": 2, "teen": 1, "child": 0})).json()
    pkg = plan["packages"][0]
    bad = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 2,
                                        "party_ages": {"adult": 2, "teen": 1, "child": 0}, "nickname": "가족"})
    assert bad.status_code == 422
    ok = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 3,
                                       "party_ages": {"adult": 2, "teen": 1, "child": 0}, "nickname": "가족"})
    assert ok.status_code == 201, ok.text
    assert ok.json()["party_size"] == 3
    legacy = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": plan["packages"][1]["id"],
                                           "party_size": 2, "nickname": "둘이"})
    assert legacy.status_code == 201, legacy.text


def test_concierge_context_and_slots(app):
    msg = [{"role": "user", "content": "오늘 밤 놀 거 추천해줘"}]
    body = ConciergeRequest(messages=msg, area="mapo", party_ages={"adult": 2, "teen": 0, "child": 1})
    ctx = context_block(_deps(app), body)
    assert "children(12 and under) 1" in ctx and "22:30" in ctx and "alcohol-centred" in ctx
    adults = ConciergeRequest(messages=msg, area="mapo", party_ages={"adult": 3})
    assert "adults only" in context_block(_deps(app), adults)
    assert "party:" not in context_block(_deps(app), ConciergeRequest(messages=msg, area="mapo"))
    st = slot_state(_deps(app), msg, area="mapo", party_ages={"adult": 2, "teen": 1, "child": 0})
    assert "party" not in st.missing and st.req["party_size"] == 3 and st.req["party_ages"]["teen"] == 1
    said = slot_state(_deps(app), msg + [{"role": "assistant", "content": "q"}, {"role": "user", "content": "아니 5명이야"}],
                      area="mapo", party_ages={"adult": 2, "teen": 1, "child": 0})
    assert "party_ages" not in said.req                              # 말로 인원을 바꾸면 연령 구성은 버린다


def _deps(app):
    from types import SimpleNamespace
    return SimpleNamespace(st=app.state.nchalo, booking_store=getattr(app.state, "booking_store", None))
