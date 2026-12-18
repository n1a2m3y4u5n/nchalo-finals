"""취향 설문(확인 14 · 2차, #368): 설문 저장이 세션을 만들고 첫 추천부터 순서에 쓰인다. 진짜 ml.prefer 를 쓴다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402

from server.booking import SID_COOKIE  # noqa: E402
from server.main import create_app  # noqa: E402
from server.tests.test_booking import client, demo  # noqa: E402
from server.tests.test_preference import book_pay, plan_body  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def test_survey_creates_session_and_first_plan_is_personalised(app):
    o, d = demo(app)
    eid = d["event_id"]
    c = client(app)
    assert c.get("/api/preference/prefs").json()["survey"] is None
    r = c.post("/api/preference/prefs", json={"prefs": ["조용", "디저트", "카페"], "budget_per_person": 30000, "walk": "lots"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["seeded"] is True and out["session_id"].startswith("s_") and c.cookies.get(SID_COOKIE) == out["session_id"]
    assert {f["feature"] for f in out["top_features"]} & {"cafe", "dessert"}
    got = c.get("/api/preference/prefs").json()
    assert got["survey"]["prefs"] == ["조용", "디저트", "카페"] and got["learned"] is True

    plan = c.post("/api/plan?k=3", json=plan_body(eid)).json()       # 예약 전 첫 추천: 세션은 설문이 만들었다
    pf = plan["preference"]
    assert pf["applied"] is True and pf["learned"] is True and pf["survey"] is True
    assert sorted(pf["baseline_ids"]) == sorted(p["id"] for p in plan["packages"])
    assert pf["shown_ids"] == [p["id"] for p in plan["packages"]]
    assert pf["order_changed"] == (pf["baseline_ids"] != pf["shown_ids"])
    ex = c.get(f"/api/preference/explain?plan_id={plan['plan_id']}").json()
    assert ex["party"]["survey"]["budget_per_person"] == 30000

    # 설문 없이 처음 온 사람: 세션이 없어 순서를 바꾸지 않는다(로더의 취향 단계도 없다)
    fresh = client(app).post("/api/plan?k=3", json=plan_body(eid)).json()
    assert fresh["preference"]["applied"] is False and fresh["preference"]["reason"] == "no_session"


def test_survey_rejects_unknown_words_and_budget(app):
    c = client(app)
    assert c.post("/api/preference/prefs", json={"prefs": ["낚시"]}).status_code == 422
    assert c.post("/api/preference/prefs", json={"prefs": ["술"], "budget_per_person": 42000}).status_code == 422


def test_redo_survey_keeps_learning_and_undo_choice(app):
    o, d = demo(app)
    eid = d["event_id"]
    c = client(app)
    c.post("/api/preference/prefs", json={"prefs": ["술"]})
    plan = c.post("/api/plan?k=3", json=plan_body(eid)).json()
    svc = app.state.preference
    book_pay(c, plan, plan["packages"][1]["id"])
    after = c.get("/api/preference/prefs").json()
    assert after["n_choices"] == 1
    # 취소: 방금 배운 선택을 되돌린다. 두 번째는 기록이 없어 404
    u = c.post(f"/api/preference/choice/{plan['plan_id']}/undo")
    assert u.status_code == 200 and u.json()["undone"] is True
    assert c.get("/api/preference/prefs").json()["n_choices"] == 0
    assert c.post(f"/api/preference/choice/{plan['plan_id']}/undo").status_code == 404
    # 설문 다시 하기: 사전평균만 바뀐다
    c.post("/api/preference/prefs", json={"prefs": ["디저트"]})
    user = svc.get_user(c.cookies.get(SID_COOKIE))
    assert user["prefs"] == ["디저트"] and user["mu"]["bar"] == pytest.approx(0.0) and user["mu"]["dessert"] == pytest.approx(1.0)


def test_concierge_uses_seeded_session(app):
    """설문으로 만든 세션은 AI 상담 길(규칙 대체, 키 없음)에서도 같은 취향 순서와 baseline_ids 를 쓴다."""
    from server.tests.test_concierge_pref import ask
    from server.tests.test_concierge_pref import demo as cdemo
    cdemo(app)
    c = client(app)
    c.post("/api/preference/prefs", json={"prefs": ["야경", "산책"]})
    out = ask(c)
    pf = out["preference"]
    assert pf["applied"] is True and pf["learned"] is True and pf["survey"] is True
    assert sorted(pf["baseline_ids"]) == sorted(p["id"] for p in out["packages"]) and pf["shown_ids"] == [p["id"] for p in out["packages"]]


def test_concierge_does_not_ask_tastes_again_after_survey(app):
    """설문에서 고른 취향이 있으면 AI 상담(규칙 대체 길)은 취향을 다시 묻지 않고, 다른 조건은 그대로 묻는다."""
    cdemo = demo
    cdemo(app)
    c = client(app)
    turns = ["공연 없이 놀아요", "둘이요", "5만원", "8시부터 3시간", "마곡, 지하철"]
    msgs = [m for i, t in enumerate(turns) for m in ([{"role": "assistant", "content": "질문"}] if i else []) + [{"role": "user", "content": t}]]
    body = {"messages": msgs, "area": "jamsil", "lang": "ko"}
    first = c.post("/api/concierge", json=body).json()
    assert first["ask"]["slot"] == "prefs"          # 설문 전: 취향을 묻는다
    r = c.post("/api/preference/prefs", json={"prefs": [], "mood": ["quiet", "talk"], "drink": ["light"]})
    assert r.status_code == 200, r.text
    out = c.post("/api/concierge", json=body).json()
    assert not out.get("ask") and out["packages"]    # 설문 뒤: 바로 코스를 낸다
    other = c.post("/api/concierge", json={**body, "messages": [{"role": "user", "content": "공연 없이 둘이서 놀래요"}]}).json()
    assert other["ask"]["slot"] == "budget"          # 빠진 다른 조건은 여전히 묻는다
