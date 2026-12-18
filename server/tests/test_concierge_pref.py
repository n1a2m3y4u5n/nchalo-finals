"""AI 상담(/api/concierge)도 /api/plan 과 같이 취향 순서·노출 기록·preference 를 쓴다(#127).

규칙 대체(키 없음)와 가짜 Anthropic 클라이언트(도구 plan_packages) 두 길을 모두 본다. 실제 API 는 부르지 않는다.
"""
from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import preference as pref_mod  # noqa: E402
from server.ai import AiService  # noqa: E402
from server.main import create_app  # noqa: E402
from server.tests.test_ai import FakeClient, msg, text, tool_use  # noqa: E402
from server.tests.test_preference import StubPrefer, book_pay  # noqa: E402

TEXT = "KSPO DOME 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가, 야경 보고 싶어"  # 조건 모두(#224)


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest.fixture()
def stub(app):
    s = StubPrefer()
    app.state.preference.prefer_fn = s
    saved = app.state.ai
    yield s
    app.state.preference.prefer_fn = None
    app.state.ai = saved


def demo(app):
    o = TestClient(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    return o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()


def ask(c, **extra):
    r = c.post("/api/concierge", json={"messages": [{"role": "user", "content": TEXT}], "area": "jamsil", "lang": "ko", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def ids(out):
    return [p["id"] for p in out["packages"]]


def liking_last(app, c, sid, engine_out):
    """엔진 마지막 후보에만 있는 업종을 크게 좋아하게 → 순서가 바뀐다."""
    eng = ids(engine_out)
    last = pref_mod.kinds_of_raw(next(p for p in engine_out["packages"] if p["id"] == eng[-1]))
    first = pref_mod.kinds_of_raw(next(p for p in engine_out["packages"] if p["id"] == eng[0]))
    liked = next((k for k in last if k not in first), None)
    if not liked:   # 따릉이를 끈 뒤(12-19) 이 요청의 후보 업종 구성이 바뀌어 전제가 없을 수 있다
        pytest.skip("시험 전제 없음: 마지막 후보에만 있는 업종")
    app.state.preference.put_user(sid, {"model_version": "stub-1", "mu": {liked: 9.0}, "n_choices": 0, "n_reviews": 0})


def test_rule_concierge_reorders_records_and_learns(app, stub):
    demo(app)
    base = ask(TestClient(app))  # 세션 없음 → 엔진 순서, 노출 기록 없음
    assert base["fallback"] is True and base["preference"]["applied"] is False
    assert base["preference"]["reason"] == "no_session"
    assert not app.state.booking_store.one("SELECT 1 FROM pref_exposures WHERE request_id=?", (base["plan_id"],))
    eng = ids(base)
    assert len(eng) >= 2

    c = TestClient(app)
    sid = c.post("/api/session", json={}).json()["session_id"]
    liking_last(app, c, sid, base)
    out = ask(c)
    assert sorted(ids(out)) == sorted(eng) and ids(out) != eng       # 순서만 바뀐다
    pf = out["preference"]
    assert pf["applied"] and pf["order_changed"] and pf["request_id"] == out["plan_id"]
    assert all(p["preference"] == pf for p in out["packages"])     # 확인 → 목록·자세히 화면이 그대로 쓴다
    # 채팅 plan 카드·답 문장 번호도 같은 순서
    assert [x["package_id"] for x in out["cards"] if x["type"] == "plan"] == ids(out)
    titles = [p["title"] for p in out["packages"]]
    lines = [ln for ln in out["reply"].splitlines() if ln[:2] in ("1)", "2)", "3)")]
    assert len(lines) == len(titles)
    # 저장된 plan·노출 기록도 보여 준 순서
    assert ids(c.get(f"/api/plans/{out['plan_id']}").json()) == ids(out)
    row = app.state.booking_store.one("SELECT * FROM pref_exposures WHERE request_id=?", (out["plan_id"],))
    assert row["party_key"] == sid and json.loads(row["shown_order"]) == ids(out)
    assert json.loads(row["feasible_ids"]) == eng
    # 예약 확정 → 선택 학습(노출 기록이 있어야 일어난다)
    book_pay(c, out, out["packages"][1]["id"])
    ch = stub.ops("choice")
    assert len(ch) == 1 and ch[0]["chosen"] == 1 and [x["id"] for x in ch[0]["courses"]] == ids(out)


def test_ai_concierge_model_sees_ranked_order(app, stub):
    demo(app)
    base = ask(TestClient(app))
    c = TestClient(app)
    sid = c.post("/api/session", json={}).json()["session_id"]
    liking_last(app, c, sid, base)
    fake = FakeClient([
        msg([tool_use("t1", "plan_packages", {"area": "jamsil", "mode": "event", "event_id": base["request"]["event_id"],
                                              "party_size": 2, "duration_min": 180, "budget_per_person": 50000})],
            "tool_use"),
        msg([text("첫 번째 동선을 추천해요.")]),
    ])
    app.state.ai = AiService(env={"ANTHROPIC_API_KEY": "sk-ant-TEST", "NCHALO_CONCIERGE_CACHE_SEC": "0"},
                             client_factory=lambda **kw: fake)
    out = ask(c)
    assert out["fallback"] is False and out["preference"]["applied"] and ids(out) != ids(base)
    # 모델이 본 도구 결과의 순서 = 화면 순서("첫 번째 동선"이 같은 것을 가리킨다)
    res = fake.messages.calls[1]["messages"][-1]["content"][0]
    seen = json.loads(res["content"] if isinstance(res["content"], str) else res["content"][0]["text"])
    assert [p["id"] for p in seen["packages"]] == ids(out)
    assert [x["package_id"] for x in out["cards"] if x["type"] == "plan"] == ids(out)
    assert app.state.booking_store.one("SELECT 1 FROM pref_exposures WHERE request_id=? AND party_key=?",
                                       (out["plan_id"], sid))


def test_cache_key_differs_per_party():
    from server.schemas import ConciergeRequest
    svc = AiService(env={})
    body = ConciergeRequest(messages=[{"role": "user", "content": TEXT}], area="jamsil")
    assert svc.concierge_key(body, "", "s_a") != svc.concierge_key(body, "", "s_b")
    assert svc.concierge_key(body, "", None) == svc.concierge_key(body)


def test_without_preference_model_unchanged(app, monkeypatch):
    """ml.prefer 가 없으면 preference=null, 엔진 순서 그대로(/api/plan 과 같다)."""
    monkeypatch.setattr(pref_mod, "load_prefer", lambda: None)
    app.state.preference.prefer_fn = None
    demo(app)
    c = TestClient(app)
    c.post("/api/session", json={})
    out = ask(c)
    assert out["packages"] and out["preference"] is None
    assert not app.state.booking_store.one("SELECT 1 FROM pref_exposures WHERE request_id=?", (out["plan_id"],))
