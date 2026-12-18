"""#378 AI 채팅 실시간 진행: /api/concierge/stream 의 사건 순서를 가짜 Anthropic 클라이언트로 검사한다."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from server.ai_live import STREAM_HEADERS, thinking_excerpt, tool_summary
from server.tests.helpers import Env
from server.tests.test_ai import KEY, USER_MSG, install, msg, text, tool_use


def events(r) -> list[dict]:
    out = []
    for chunk in r.text.split("\n\n"):
        line = chunk.strip()
        if line.startswith("data: "):
            out.append(json.loads(line[6:]))
    return out


def think(t):
    return SimpleNamespace(type="thinking", thinking=t, signature="sig")


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def stream(self, **body):
        return self.c.post("/api/concierge/stream", json={"messages": USER_MSG, **body})

    def test_ai_event_sequence(self):
        client = install(self.env, [
            msg([think("관객 두 명, 마곡 귀가. 먼저 조건을 읽어 볼게요."),
                 tool_use("t1", "parse_request", {"text": "잠실 콘서트 끝나고 둘이서"})], "tool_use"),
            msg([text("이제 동선을 짜 볼게요."), tool_use("t2", "plan_packages", {"area": "jamsil", "mode": "event", "event_id": "ev-001",
                                                  "party_size": 2})], "tool_use"),
            msg([think("I will answer now in English thoughts."), text("'테스트 0' 패키지를 추천해요.")]),
        ])
        r = self.stream(area="jamsil", lang="ko")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.headers["content-type"].startswith("text/event-stream"))
        for k, v in STREAM_HEADERS.items():
            if k != "Connection":
                self.assertEqual(r.headers.get(k), v)
        evs = events(r)
        kinds = [(e["type"], e.get("name")) for e in evs]
        self.assertEqual(kinds, [
            ("tool_start", "model"), ("tool_done", "model"), ("thinking", None),
            ("tool_start", "parse_request"), ("tool_done", "parse_request"),
            ("tool_start", "model_more"), ("tool_done", "model_more"), ("thinking", None),
            ("tool_start", "plan_packages"), ("tool_done", "plan_packages"),
            ("tool_start", "model_more"), ("tool_done", "model_more"),  # 영어 생각은 보내지 않는다
            ("answer", None)])
        self.assertIn("조건을 읽어", evs[2]["text"])
        plan_done = evs[9]
        self.assertEqual((plan_done["label"], plan_done["summary"], plan_done["ok"]), ("동선을 짰어요", "후보 3개", True))
        self.assertEqual(evs[3]["label"], "요청을 읽는 중")
        starts = [e["id"] for e in evs if e["type"] == "tool_start"]
        self.assertEqual(len(set(starts)), len(starts))
        ans = evs[-1]["data"]
        self.assertFalse(ans["fallback"])
        self.assertIn("테스트 0", ans["reply"])
        self.assertEqual([t["name"] for t in ans["tool_calls"]], ["parse_request", "plan_packages"])
        self.assertTrue(ans.get("plan_id"))
        self.assertNotIn(KEY, r.text)
        # 스트림일 때만 생각 요약을 켠다(비스트림 요청은 그대로)
        first = client.messages.calls[0]
        self.assertEqual(first["thinking"], {"type": "adaptive", "display": "updates"})
        self.assertEqual(first["betas"], ["thinking-display-updates-2026-08-18", "server-side-fallback-2026-07-01"])

    def test_same_answer_as_plain_endpoint(self):
        install(self.env, [])
        plain = self.c.post("/api/concierge", json={"messages": USER_MSG, "area": "jamsil", "lang": "ko",
                                                    "rule_only": True}).json()
        evs = events(self.stream(area="jamsil", lang="ko", rule_only=True))
        ans = evs[-1]["data"]
        self.assertEqual(ans["reply"], plain["reply"])
        self.assertEqual(ans["fallback_reason"], "rule_only")
        self.assertNotIn("thinking", client_calls(self.env))

    def test_rule_path_emits_steps(self):  # 키 없음: 규칙 경로도 단계를 보낸다(시연)
        from server.ai import AiService
        from server.external import ExternalService
        self.env.app.state.ai = AiService(env={})
        self.env.app.state.external = ExternalService(env={})
        evs = events(self.stream(area="jamsil", lang="ko"))
        kinds = [(e["type"], e.get("name")) for e in evs]
        self.assertEqual(kinds, [("tool_start", "parse_request"), ("tool_done", "parse_request"),
                                 ("tool_start", "plan_packages"), ("tool_done", "plan_packages"), ("answer", None)])
        self.assertTrue(evs[-1]["data"]["fallback"])

    def test_error_event(self):  # 비용 상한 429 는 error 사건으로
        from server.errors import ApiError

        install(self.env, [])

        def boom(*a, **k):
            raise ApiError(429, "AI 기능 요청이 너무 많습니다.", {"retry_after_sec": 3}, headers={"Retry-After": "3"})
        self.env.app.state.ai.concierge = boom
        evs = events(self.stream(area="jamsil", lang="ko"))
        self.assertEqual(evs[-1]["type"], "error")
        self.assertEqual((evs[-1]["status"], evs[-1]["retry_after"]), (429, "3"))

    def test_helpers(self):
        self.assertEqual(thinking_excerpt(["Plan the route first."]), "")
        self.assertEqual(thinking_excerpt(['{"a": 1}\n막차가 빠듯해서 가까운 곳부터 볼게요.']), "막차가 빠듯해서 가까운 곳부터 볼게요.")
        self.assertLessEqual(len(thinking_excerpt(["가" * 400])), 120)
        self.assertEqual(tool_summary("plan_packages", [{}, {}]), "후보 2개")
        self.assertEqual(tool_summary("subway_arrivals", {"last_train": "23:48:00"}), "막차 23:48")
        self.assertEqual(tool_summary("unknown", {"x": 1}), "")


def client_calls(env) -> str:
    c = env.app.state.ai._client
    return json.dumps([list(k) for k in (c.messages.calls if c else [])])


if __name__ == "__main__":
    unittest.main()
