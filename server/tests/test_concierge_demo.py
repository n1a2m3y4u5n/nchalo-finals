"""#83: AI 상담(/api/concierge)도 /api/parse 와 같이 시연 행사를 우선한다(#62)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402

TEXT = "KSPO DOME 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가, 야경 보고 싶어"  # 조건 6개 모두(#224)
REST = " 3시간, 1인 5만원, 마곡 귀가, 야경 보고 싶어"


@pytest.fixture(scope="module")
def app():
    return create_app()


def demo(app):
    o = TestClient(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    return o, o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()


def ask(app, text=TEXT, **extra):
    r = TestClient(app).post("/api/concierge", json={"messages": [{"role": "user", "content": text}], "area": "jamsil", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_concierge_uses_demo_event_like_parse(app):
    o, d = demo(app)
    parse = TestClient(app).post("/api/parse", json={"text": TEXT}).json()
    out = ask(app)
    assert parse["event_id"] == d["event_id"]
    assert out["request"]["event_id"] == d["event_id"], out["request"]
    assert out["packages"] and out["plan_id"].startswith("p_")
    assert out["request"]["start"] == d["end_time"]


def test_concierge_demo_packages_are_bookable(app):
    """컨시어지 패키지로 예약해도 시연 거점과 맞는다(wrong_shop 이 아니다)."""
    o, d = demo(app)
    out = ask(app)
    c = TestClient(app)
    c.post("/api/session", json={})
    pkg = next(p for p in out["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    r = c.post("/api/bookings", json={"plan_id": out["plan_id"], "package_id": pkg["id"], "party_size": 2, "nickname": "상담"})
    assert r.status_code == 201, r.text
    assert r.json()["event_id"] == d["event_id"]


def test_concierge_named_other_event_is_respected(app):
    """문장이 다른 행사 이름을 콕 집으면 시연 행사로 바꾸지 않는다(/api/parse 와 같은 규칙)."""
    demo(app)
    text = "석촌호수 크리스마스 빛축제 끝나고 둘이서" + REST
    parse = TestClient(app).post("/api/parse", json={"text": text}).json()
    out = ask(app, text)
    assert out["request"]["event_id"] == parse["event_id"]


def test_concierge_chosen_event_wins(app):
    """관객이 고른 행사(event_id)가 있으면 그 행사로 계획한다."""
    o, d = demo(app)
    out = ask(app, "공연 끝나고 둘이서" + REST, event_id="ev-002")
    assert out["request"]["event_id"] == "ev-002"


def test_concierge_cache_not_stale_after_demo_reset(app):
    o, d1 = demo(app)
    a = ask(app)
    o, d2 = demo(app)
    b = ask(app)
    assert b["request"]["event_id"] == d2["event_id"]
    assert b["request"]["start"] == d2["end_time"]
    assert a["request"]["start"] == d1["end_time"]
