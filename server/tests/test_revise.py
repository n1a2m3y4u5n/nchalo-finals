"""POST /api/plan/revise (#641). Claude 는 가짜 클라이언트라 네트워크 없이 본다. 엔진은 진짜다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai import AiService  # noqa: E402
from server.main import create_app  # noqa: E402
from server.revise import delta_text, josa, reply_for  # noqa: E402
from server.tests.test_ai import FakeClient, msg, text, tool_use  # noqa: E402

KEY = "sk-ant-TEST-SECRET-123"
PATH = "/api/plan/revise"
REQ = {"area": "jamsil", "mode": "event", "party_size": 2, "budget_per_person": 50000,
       "home": {"lat": 37.56, "lng": 126.825, "name": "마곡"}}


@pytest.fixture(scope="module")
def app():
    mp = pytest.MonkeyPatch()
    mp.setenv("NCHALO_DB_PATH", ":memory:")
    mp.setenv("REVISE_RATE_PER_MIN", "1000")
    mp.delenv("ANTHROPIC_API_KEY", raising=False)
    a = create_app()
    yield a
    mp.undo()


@pytest.fixture()
def no_ai(app):
    app.state.ai = AiService(env={})
    return app


def fake_ai(app, script, env=None):
    client = FakeClient(script)
    app.state.ai = AiService(env={"ANTHROPIC_API_KEY": KEY, **(env or {})}, client_factory=lambda **kw: client)
    return client


def planned(app, with_activity=False):
    """첫 코스. 놀거리 자료가 늘어도 같은 코스가 나오게 기본은 놀거리를 뺀다(with_activity=True 면 놀거리가 든 코스)."""
    c = TestClient(app)
    d = c.post("/api/plan", json={**REQ, **({} if with_activity else {"taste": {"avoid": ["activity"]}})}).json()
    d = d.get("data", d)
    pkgs = d["packages"]
    pkg = next((p for p in pkgs if any(s.get("activity") for s in p["stops"])), pkgs[0]) if with_activity else pkgs[0]
    return c, d["plan_id"], pkg


def go(c, pid, pkg, message, **kw):
    r = c.post(PATH, json={"plan_id": pid, "package_id": pkg["id"], "message": message, **kw})
    assert r.status_code == 200, r.text
    d = r.json()
    return d.get("data", d)


# ---------------------------------------------------------------- 규칙 경로(AI 없음)
def test_rule_replace_returns_new_plan_and_reply(no_ai):
    c, pid, pkg = planned(no_ai)
    d = go(c, pid, pkg, "2차는 술집 말고 카페로")
    assert d["changed"] is True and d["mode"] == "rule"
    assert d["plan_id"] != pid and d["package"]["id"] != pkg["id"]
    assert d["reply"].startswith("2차를 ") and "바꿨어요." in d["reply"] and "1인" in d["reply"]
    ch = d["changes"][0]
    assert ch["action"] == "replaced" and ch["from"]["name"] in d["reply"] and ch["to"]["name"] in d["reply"]
    assert d["delta"]["price_each"] is not None
    # 새 plan 에 고친 패키지가 저장돼 있고 다시 불러올 수 있다(예약은 이 plan_id 를 쓴다)
    got = c.get(f"/api/plans/{d['plan_id']}").json()
    got = got.get("data", got)
    assert any(p["id"] == d["package"]["id"] for p in got["packages"])
    assert all(p["id"] != pkg["id"] for p in got["packages"])
    # 이전 plan 도 그대로 있어 되돌릴 수 있다
    old = c.get(f"/api/plans/{pid}").json()
    old = old.get("data", old)
    assert any(p["id"] == pkg["id"] for p in old["packages"])


def test_booking_uses_the_revised_package(no_ai):
    c, pid, pkg = planned(no_ai)
    d = go(c, pid, pkg, "2차는 카페로 바꿔 줘")
    assert d["changed"]
    c.post("/api/session", json={"nickname": "테스터"})
    r = c.post("/api/bookings", json={"plan_id": d["plan_id"], "package_id": d["package"]["id"], "party_size": 2, "nickname": "테스터"})
    assert r.status_code == 201, r.text
    book = r.json().get("data", r.json())
    names = [x["name"] for x in book["package"]["stops"]]
    assert d["changes"][0]["to"]["name"] in names          # 예약에 들어간 가게는 고친 코스의 가게
    assert d["changes"][0]["from"]["name"] not in names
    assert book["package"]["package_id"] == d["package"]["id"]


def test_unfit_request_keeps_original_with_a_sentence(no_ai):
    c, pid, pkg = planned(no_ai, with_activity=True)
    d = go(c, pid, pkg, "노래방 하나 넣어 줘")   # 이 코스에는 놀거리가 이미 있다
    assert d["changed"] is False and d["plan_id"] == pid and d["package"]["id"] == pkg["id"]
    assert d["reply"].endswith("그대로 두었어요.") and d["code"] == "one_activity"


def test_unclear_message_asks_instead_of_guessing(no_ai):
    c, pid, pkg = planned(no_ai)
    d = go(c, pid, pkg, "안녕")
    assert d["changed"] is False and d["code"] == "ask" and "2차는 카페로" in d["reply"]


def test_follow_up_excludes_previous_shop(no_ai):
    c, pid, pkg = planned(no_ai)
    d1 = go(c, pid, pkg, "3차는 디저트 가게로 바꿔 줘")
    assert d1["changed"] and d1["replaced_refs"] and d1["last_order"]
    d2 = go(c, d1["plan_id"], d1["package"], "아니 그거 말고 다른 데", last_order=d1["last_order"], avoid_refs=d1["replaced_refs"])
    if d2["changed"]:
        now = [s["ref"] for s in d2["package"]["stops"] if s.get("kind") != "home"]
        assert not set(now) & set(d1["replaced_refs"])         # 앞에서 바꿔 내보낸 가게는 다시 오지 않는다
        assert d2["changes"][0]["from"]["ref"] == d1["changes"][0]["to"]["ref"]   # '그거'가 가리킨 가게를 바꾼다
    else:
        assert d2["plan_id"] == d1["plan_id"] and d2["reply"].endswith("그대로 두었어요.")


def test_unknown_ids(no_ai):
    c = TestClient(no_ai)
    r = c.post(PATH, json={"plan_id": "p_nope", "package_id": "x", "message": "2차는 카페로"})
    assert r.status_code == 404
    c2, pid, pkg = planned(no_ai)
    r = c2.post(PATH, json={"plan_id": pid, "package_id": "pkg-nope", "message": "2차는 카페로"})
    assert r.status_code == 404


def test_message_length_is_bounded(no_ai):
    c, pid, pkg = planned(no_ai)
    r = c.post(PATH, json={"plan_id": pid, "package_id": pkg["id"], "message": "가" * 301})
    assert r.status_code == 422


# ---------------------------------------------------------------- AI 경로(가짜 클라이언트)
def test_ai_tool_calls_become_ops(app):
    c, pid, pkg = planned(app)
    client = fake_ai(app, [msg([tool_use("t1", "replace_stop", {"order": 2, "kind": "cafe"}),
                                tool_use("t2", "keep", {"order": 3})], stop="tool_use", model="claude-haiku-5-5")])
    d = go(c, pid, pkg, "2차는 카페로 하고 3차는 그대로")
    assert d["mode"] == "ai" and d["changed"] is True
    assert [o["op"] for o in d["ops"]] == ["replace_stop", "keep"]
    call = client.messages.calls[0]
    assert {t["name"] for t in call["tools"]} >= {"replace_stop", "remove_stop", "add_stop", "budget", "end_by", "less_walking", "home_mode", "keep"}
    assert "2차" in call["messages"][-1]["content"] and call["model"].startswith("claude-haiku")
    # 답 문장은 엔진 값으로만 만든다(AI 글은 쓰지 않는다)
    assert d["changes"][0]["to"]["name"] in d["reply"]


def test_ai_ask_user_returns_question_without_change(app):
    c, pid, pkg = planned(app)
    fake_ai(app, [msg([tool_use("t1", "ask_user", {"question": "몇 차를 바꿀까요?"})], stop="tool_use")])
    d = go(c, pid, pkg, "그냥 좀 바꿔 줘")
    assert d["changed"] is False and d["reply"] == "몇 차를 바꿀까요?" and d["mode"] == "ai"


def test_ai_error_falls_back_to_rules(app):
    c, pid, pkg = planned(app)
    fake_ai(app, [RuntimeError("boom")])
    d = go(c, pid, pkg, "2차는 카페로 바꿔 줘")
    assert d["mode"] == "rule" and d["changed"] is True


def test_ai_budget_exhausted_falls_back_to_rules(app):
    c, pid, pkg = planned(app)
    client = fake_ai(app, [msg([tool_use("t1", "less_walking", {})], stop="tool_use")], env={"NCHALO_AI_DAILY_BUDGET_WON": "0.0001"})
    app.state.ai.budget.charge("claude-sonnet-5-5", type("U", (), {"input_tokens": 10 ** 7, "output_tokens": 10 ** 6, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0})())
    d = go(c, pid, pkg, "2차는 카페로 바꿔 줘")
    assert d["mode"] == "rule" and client.messages.calls == []


def test_ai_text_only_answer_is_not_trusted(app):
    c, pid, pkg = planned(app)
    fake_ai(app, [msg([text("2차를 환상의 카페로 바꿨어요. 1원이에요.")])])
    d = go(c, pid, pkg, "2차는 카페로 바꿔 줘")
    assert d["mode"] == "rule"                        # 도구 호출이 없으면 규칙 해석으로
    assert "환상의 카페" not in d["reply"]


def test_rule_only_flag_never_calls_ai(app):
    c, pid, pkg = planned(app)
    client = fake_ai(app, [msg([tool_use("t1", "less_walking", {})], stop="tool_use")])
    d = go(c, pid, pkg, "2차는 카페로 바꿔 줘", rule_only=True)
    assert d["mode"] == "rule" and client.messages.calls == []


# ---------------------------------------------------------------- 사용자별 호출 제한
def test_rate_limited_per_user(monkeypatch):
    monkeypatch.setenv("REVISE_RATE_PER_MIN", "1")
    monkeypatch.setenv("NCHALO_DB_PATH", ":memory:")
    monkeypatch.setenv("RATE_LIMIT_BURST", "1000")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "100000")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    a = create_app()
    c, pid, pkg = planned(a)
    codes = []
    for _ in range(10):
        r = c.post(PATH, json={"plan_id": pid, "package_id": pkg["id"], "message": "안녕"})
        codes.append(r.status_code)
        if r.status_code == 429:
            assert r.headers.get("retry-after")
            assert "너무 빨리" in r.json()["error"]
            break
    assert 429 in codes and codes[0] == 200


# ---------------------------------------------------------------- 문장
def test_josa_and_delta_text():
    assert josa("카페", "으로") == "카페로" and josa("술집", "으로") == "술집으로" and josa("서울", "으로") == "서울로"
    assert josa("노래방", "을를") == "노래방을" and josa("카페", "을를") == "카페를"
    assert delta_text({"price_each": -2300, "arrive_min": -5, "arrive_is_home": True}) == "1인 2,300원 내려가고 집 도착은 5분 빨라져요."
    assert delta_text({"price_each": 0, "arrive_min": 12, "arrive_is_home": True}) == "1인 가격은 그대로이고 집 도착은 12분 늦어져요."
    assert delta_text({"price_each": 500, "arrive_min": None}) == "1인 500원 올라가요."
    assert delta_text({"price_each": None, "arrive_min": 0, "arrive_is_home": False}) == "끝나는 시각은 그대로예요."


def test_reply_for_matches_the_example_wording():
    ch = [{"action": "replaced", "order": 2, "from": {"name": "양양집"}, "to": {"name": "달빛카페"}}]
    r = reply_for(ch, [], {"price_each": -2300, "arrive_min": -5, "arrive_is_home": True}, False)
    assert r == "2차를 양양집에서 달빛카페로 바꿨어요. 1인 2,300원 내려가고 집 도착은 5분 빨라져요."
