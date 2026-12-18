"""운영자 콘솔 AI 상담(POST /api/console/ask). Claude 는 가짜 클라이언트로 바꿔 네트워크 없이 본다.

운영자 코드는 테스트 안에서만 쓰는 가짜 값이다.
"""
from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai import AiService  # noqa: E402
from server.main import create_app  # noqa: E402
from server.tests.test_ai import FakeClient, msg, text, tool_use  # noqa: E402

FAKE_CODE = "local-test-1234"
KEY = "sk-ant-TEST-SECRET-123"
ASK = "/api/console/ask"


@pytest.fixture(scope="module")
def app():
    mp = pytest.MonkeyPatch()
    mp.setenv("NCHALO_ORG_CODE", FAKE_CODE)
    mp.setenv("NCHALO_DB_PATH", ":memory:")
    mp.setenv("CONSOLE_AI_RATE_PER_MIN", "1000")
    mp.delenv("ANTHROPIC_API_KEY", raising=False)
    a = create_app()
    yield a
    mp.undo()


@pytest.fixture()
def no_ai(app):
    app.state.ai = AiService(env={})
    return app


def org(app):
    c = TestClient(app)
    assert c.post("/api/organizer/login", json={"code": FAKE_CODE}).status_code == 200
    return c


def demo(app):
    c = TestClient(app)
    assert c.post("/api/demo/org").status_code == 200
    return c


def fake_ai(app, script):
    client = FakeClient(script)
    app.state.ai = AiService(env={"ANTHROPIC_API_KEY": KEY}, client_factory=lambda **kw: client)
    return client


def final(d):
    return msg([text(json.dumps(d, ensure_ascii=False))])


# ---------------------------------------------------------------- 인증
def test_auth_required(no_ai):
    r = TestClient(no_ai).post(ASK, json={"question": "지금 어느 출구에 인력을 더 둬야 해?"})
    assert r.status_code == 403


def test_demo_allowed_read_only(no_ai):
    r = demo(no_ai).post(ASK, json={"question": "지금 어느 출구에 인력을 더 둬야 해?"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["demo"] is True and d["mode"] == "rule"
    assert d["table"]["cols"] == ["출구", "몰리는 시각", "인원"]
    assert d["links"][0]["hash"] == "#/dashboard/exit"
    assert {s["name"] for s in d["sources"]} >= {"행사 자료", "퇴장 계산"}
    assert all(s["as_of"] and ":" in s["as_of"] for s in d["sources"])


def test_org_code_allowed(no_ai):
    d = org(no_ai).post(ASK, json={"question": "막차 언제야?"}).json()
    assert d["demo"] is False and d["table"]["cols"] == ["방향", "막차"]


# ---------------------------------------------------------------- 답 규칙
def test_coupon_percent_is_corrected(no_ai):
    d = demo(no_ai).post(ASK, json={"question": "역혼잡 할인 20%면 몇 명이 골목으로 가?"}).json()
    assert d["answer_ko"].startswith("할인은 비율이 아니라 금액으로 계산해요.")
    assert "원" in d["answer_ko"] and "20%" not in d["answer_ko"]
    assert d["bar"]["left"] > 0 and d["bar"]["right"] > 0


def test_no_data_declines_and_points_to_screens(no_ai):
    d = demo(no_ai).post(ASK, json={"question": "지금 종합운동장역 승강장에 실제로 몇 명 있어?"}).json()
    assert d["declined"] is True
    assert "답할 수 없어요" in d["answer_ko"]
    assert not any(ch.isdigit() for ch in d["answer_ko"])
    assert {i["hash"] for i in d["instead"]} == {"#/dashboard/exit", "#/dashboard/live"}


def test_weather_declines(no_ai):
    d = demo(no_ai).post(ASK, json={"question": "오늘 밤 비 와?"}).json()
    assert d["declined"] is True and "날씨" in d["answer_ko"]


# ---------------------------------------------------------------- Claude 경로(가짜)
def test_tool_routing_with_llm(app):
    client = fake_ai(app, [
        msg([tool_use("t1", "exit_plan", {})], stop="tool_use"),
        final({"answer_ko": "남쪽 출입구예요. 20:30에 2,334명이 이 출구로 나가요.", "table_from": "exit_plan",
               "screens": ["exit"], "declined": False}),
    ])
    d = demo(app).post(ASK, json={"question": "인력 어디 둘까?"}).json()
    assert d["mode"] == "ai", d
    assert d["tools"] == ["exit_plan"]
    assert d["table"]["rows"][0][0] == "남쪽 출입구"
    assert d["links"] == [{"label": "퇴장 파동 화면으로 보기", "hash": "#/dashboard/exit"}]
    calls = client.messages.calls
    assert len(calls) == 2 and calls[0]["max_tokens"] <= 2000
    assert {t["name"] for t in calls[0]["tools"]} >= {"exit_plan", "coupon_effect", "last_trains", "busiest_places",
                                                      "realtime_place", "event_info", "data_status"}
    res = calls[1]["messages"][-1]["content"][0]
    assert res["type"] == "tool_result" and json.loads(res["content"])["exits"][0]["people"] == 2334
    assert KEY not in json.dumps(d, ensure_ascii=False)


def test_invented_number_falls_back_to_rule(app):
    fake_ai(app, [
        msg([tool_use("t1", "exit_plan", {})], stop="tool_use"),
        final({"answer_ko": "남쪽 출입구에 9,876명이 몰려요.", "table_from": "exit_plan", "screens": ["exit"]}),
    ])
    d = demo(app).post(ASK, json={"question": "지금 어느 출구에 인력을 더 둬야 해?"}).json()
    assert d["mode"] == "rule" and "9,876" not in d["answer_ko"]


def test_action_claim_falls_back(app):
    fake_ai(app, [final({"answer_ko": "1구역에 출발 알림을 보냈어요.", "screens": []})])
    d = demo(app).post(ASK, json={"question": "지금 어느 출구에 인력을 더 둬야 해?"}).json()
    assert d["mode"] == "rule" and "보냈" not in d["answer_ko"]


def test_llm_error_falls_back(app):
    fake_ai(app, [RuntimeError("boom")])
    d = demo(app).post(ASK, json={"question": "막차 언제야?"}).json()
    assert d["mode"] == "rule" and d["table"]


def test_stream_sends_steps(no_ai):
    r = demo(no_ai).post(ASK + "?stream=1", json={"question": "쿠폰 2,000원이면 몇 명이 골목으로 가?"})
    evs = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert any(e["type"] == "step" for e in evs)
    assert evs[-1]["type"] == "answer" and "1,330" in evs[-1]["data"]["answer_ko"]


# ---------------------------------------------------------------- 요청 제한
def test_rate_limit(monkeypatch):
    monkeypatch.setenv("NCHALO_ORG_CODE", FAKE_CODE)
    monkeypatch.setenv("NCHALO_DB_PATH", ":memory:")
    monkeypatch.setenv("CONSOLE_AI_RATE_PER_MIN", "2")
    a = create_app()
    a.state.ai = AiService(env={})
    c = demo(a)
    codes = [c.post(ASK, json={"question": "막차 언제야?"}).status_code for _ in range(3)]
    assert codes[:2] == [200, 200] and codes[2] == 429


# ---------------------------------------------------------------- 쉼표
def test_commas_on_counts_only():
    from server.console_ai import commas
    assert commas("1·2구역 2334명이 20:30에 나가요.") == "1·2구역 2,334명이 20:30에 나가요."
    assert commas("예상 지출 2667000원, 2667 만원, 1330 명") == "예상 지출 2,667,000원, 2,667 만원, 1,330 명"
    assert commas("2026년 POI1090곳 2,334명 123명 00:46") == "2026년 POI1090곳 2,334명 123명 00:46"
    assert commas("3500개 1200건 1500곳 2000대 4000석") == "3,500개 1,200건 1,500곳 2,000대 4,000석"


def test_llm_answer_gets_commas(app):
    fake_ai(app, [
        msg([tool_use("t1", "exit_plan", {})], stop="tool_use"),
        final({"answer_ko": "남쪽 출입구에 1·2구역 2334명이 20:30에 나가요.", "table_from": "exit_plan", "screens": ["exit"]}),
    ])
    d = demo(app).post(ASK, json={"question": "인력 어디 둘까?"}).json()
    assert d["mode"] == "ai" and "2,334명" in d["answer_ko"] and "20:30" in d["answer_ko"]
