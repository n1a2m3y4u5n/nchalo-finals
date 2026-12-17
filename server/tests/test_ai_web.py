"""컨시어지 웹 검색(server_tool_use / web_search_tool_result)과 응답 cards (#272). 네트워크 없이 가짜 Anthropic 클라이언트로 검사한다."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from server.ai import AiService
from server.ai_budget import cost_usd
from server.cards import plan_cards
from server.external import ExternalService
from server.tests.helpers import Env
from server.tests.test_ai import KEY, USER_MSG, install, msg, text, thinking, tool_use

WS_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 3,
           "user_location": {"type": "approximate", "city": "Seoul", "region": "Seoul", "country": "KR",
                             "timezone": "Asia/Seoul"}}


def server_tool_use(sid, query):
    return SimpleNamespace(type="server_tool_use", id=sid, name="web_search", input={"query": query})


def ws_result(sid, items, error=False):
    content = ({"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"} if error else
               [SimpleNamespace(type="web_search_result", url=u, title=t, encrypted_content="ENC-SECRET-BLOB",
                                page_age="1 day ago") for t, u in items])
    return SimpleNamespace(type="web_search_tool_result", tool_use_id=sid, content=content)


def cited_text(t, url, title):
    return SimpleNamespace(type="text", text=t, citations=[SimpleNamespace(
        type="web_search_result_location", url=url, title=title, cited_text="PAGE-BODY-SECRET", encrypted_index="x")])


class WebSearchCardsTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def post(self, **body):
        return self.c.post("/api/concierge", json={"messages": USER_MSG, "area": "jamsil", **body})

    def test_web_search_tool_on_by_default(self):
        client = install(self.env, [msg([text("안녕하세요")])])
        b = self.post().json()
        tools = client.messages.calls[0]["tools"]
        self.assertEqual([t for t in tools if t.get("name") == "web_search"], [WS_TOOL])
        self.assertEqual(b["cards"], [])  # 도구를 안 쓴 응답: 항상 빈 리스트

    def test_web_search_off_by_env(self):
        for off in ("0", "false", "off"):
            env = Env()
            try:
                client = install(env, [msg([text("안녕하세요")])], {"NCHALO_WEB_SEARCH": off})
                r = env.client.post("/api/concierge", json={"messages": USER_MSG, "area": "jamsil"})
                self.assertEqual(r.status_code, 200)
                names = [t.get("name") for t in client.messages.calls[0]["tools"]]
                self.assertNotIn("web_search", names)
                self.assertIn("plan_packages", names)
            finally:
                env.close()

    def test_server_tool_blocks_survive_loop_and_sources_card(self):
        first = [thinking(), server_tool_use("srvtoolu_1", "잠실 롯데월드몰 오늘 영업시간"),
                 ws_result("srvtoolu_1", [("롯데월드몰", "https://example.com/a"), ("뉴스", "https://example.com/b"),
                                          ("나쁜", "javascript:alert(1)")]),
                 text("검색해 볼게요."), tool_use("t1", "list_events", {"area": "jamsil"})]
        client = install(self.env, [
            msg(first, "tool_use"),
            msg([text("한 번 더 찾아볼게요. "), server_tool_use("srvtoolu_2", "x"), ws_result("srvtoolu_2", [], error=True),
                 cited_text("오늘은 22시까지 열어요. ", "https://example.com/a", "롯데월드몰"),
                 text("대기는 짧아요.")]),
        ])
        b = self.post().json()
        self.assertFalse(b["fallback"], b)
        self.assertEqual(b["reply"], "오늘은 22시까지 열어요. 대기는 짧아요.")  # 마지막 검색 결과 뒤 문장만, 이어 붙임
        second = client.messages.calls[1]["messages"]
        asst = second[-2]
        self.assertEqual(asst["role"], "assistant")
        self.assertEqual([x.type for x in asst["content"]],  # 서버 도구 블록을 그대로 되돌려 보낸다
                         ["thinking", "server_tool_use", "web_search_tool_result", "text", "tool_use"])
        self.assertIs(asst["content"][1], first[1])
        self.assertIs(asst["content"][2], first[2])
        self.assertEqual([r["tool_use_id"] for r in second[-1]["content"]], ["t1"])  # 우리 도구 결과만 user 턴에
        sources = [c for c in b["cards"] if c["type"] == "sources"]
        self.assertEqual(sources, [{"type": "sources", "items": [{"title": "롯데월드몰", "url": "https://example.com/a"}]}])
        self.assertEqual([t["name"] for t in b["tool_calls"]], ["web_search", "list_events", "web_search"])
        self.assertEqual([t["ok"] for t in b["tool_calls"]], [True, True, False])
        raw = json.dumps(b, ensure_ascii=False)
        for leak in ("ENC-SECRET-BLOB", "PAGE-BODY-SECRET", "page_age", "encrypted", "javascript:"):
            self.assertNotIn(leak, raw)

    def test_sources_fall_back_to_results_when_nothing_cited(self):
        install(self.env, [msg([server_tool_use("s", "q"),
                                ws_result("s", [("A", "https://a.kr/1"), ("A again", "https://a.kr/1"),
                                                ("B", "https://b.kr/2")]), text("출처는 아래예요.")])])
        b = self.post().json()
        self.assertEqual(b["cards"], [{"type": "sources", "items": [{"title": "A", "url": "https://a.kr/1"},
                                                                     {"title": "B", "url": "https://b.kr/2"}]}])

    def test_plan_card_from_plan_packages(self):
        install(self.env, [
            msg([tool_use("p", "plan_packages", {"area": "jamsil", "mode": "event", "event_id": "ev-001"})], "tool_use"),
            msg([text("추천해요")])])
        b = self.post().json()
        plans = [c for c in b["cards"] if c["type"] == "plan"]
        self.assertEqual([c["package_id"] for c in plans], ["pkg-0", "pkg-1", "pkg-2"])
        self.assertEqual((plans[0]["index"], plans[0]["title"], plans[0]["stops"]), (0, "테스트 0", []))
        self.assertEqual(plans[0]["price"], {"package_total": 41700, "list_total": 69000, "saving": 27300})
        self.assertEqual(len(b["packages"]), 3)  # 기존 필드는 그대로
        self.assertIn("tool_calls", b)

    def test_plan_cards_shape(self):
        pk = [{"id": "pkg-9", "title": "야경", "title_en": "Night",
               "price": {"package_total": 1, "list_total": 2, "saving": 1},
               "stops": [{"name": "송리단길 가게", "kind": "poi", "lat": 37.5, "lng": 127.1,
                          "arrive": "2026-12-12T21:50:00+09:00", "item": {"huge": "x" * 500}}]}]
        c = plan_cards(pk, {"home": {"lat": 37.56, "lng": 126.825}, "home_name": "마곡"}, "ko")[0]
        self.assertEqual(c["stops"], [{"name": "송리단길 가게", "kind": "poi", "lat": 37.5, "lng": 127.1, "time": "21:50"}])
        self.assertEqual(c["home"], {"name": "마곡", "lat": 37.56, "lng": 126.825})
        self.assertEqual(plan_cards(pk, None, "en")[0]["title"], "Night")
        self.assertIsNone(plan_cards(pk, None, "en")[0]["home"])
        self.assertEqual(plan_cards(None, None), [])

    def test_last_train_and_weather_cards(self):
        client = install(self.env, [
            msg([tool_use("a", "subway_arrivals", {"station": "잠실새내"}),
                 tool_use("b", "get_weather", {"area": "jamsil"})], "tool_use"),
            msg([text("막차는 00시 44분이에요")])])
        ext = self.env.app.state.external
        ext.subway = lambda station, transit=None: {
            "station": station, "trains": [], "fallback": True, "timetable": {
                "lines": ["2"], "last_trains": [{"to": "성수", "time": "00:32"}, {"to": "신도림", "time": "00:44"}]}}
        ext.weather = lambda area, center, **kw: {
            "area": area, "flags": {"rain": False, "snow": False, "cold": False, "severe_cold": False, "wind": False},
            "reasons": ["맑음"], "indoor_recommended": False, "now": {"tmp": 3.0, "feels": 0.5}, "hours": [],
            "huge_raw": "x" * 5000}
        b = self.post().json()
        self.assertFalse(b["fallback"], b)
        lt = [c for c in b["cards"] if c["type"] == "last_train"]
        self.assertEqual([(c["station"], c["line"], c["direction"], c["time"]) for c in lt],
                         [("잠실새내", "2", "성수", "00:32"), ("잠실새내", "2", "신도림", "00:44")])
        w = [c for c in b["cards"] if c["type"] == "weather"][0]
        self.assertEqual((w["temp_c"], w["feels_c"], w["flags"]["rain"], w["indoor_recommended"]),
                         (3.0, 0.5, False, False))
        self.assertNotIn("huge_raw", json.dumps(b["cards"]))
        self.assertEqual(len(client.messages.calls), 2)

    def test_places_card_from_alleys(self):
        install(self.env, [msg([tool_use("a", "list_alleys", {"area": "jamsil"})], "tool_use"), msg([text("골목이에요")])])
        b = self.post().json()
        pl = [c for c in b["cards"] if c["type"] == "places"]
        self.assertEqual(len(pl), 1)
        self.assertEqual(pl[0]["items"][0]["name"], "송리단길")
        self.assertEqual(set(pl[0]["items"][0]), {"name", "category", "lat", "lng", "code"})

    def test_rule_fallback_has_cards_list(self):
        self.env.app.state.ai = AiService(env={})  # 키 없음 → 규칙 기반
        b = self.post().json()
        self.assertTrue(b["fallback"])
        self.assertEqual([c["type"] for c in b["cards"]], ["plan"] * len(b["packages"] or []))

    def test_midturn_failure_keeps_collected_cards(self):
        install(self.env, [msg([tool_use("a", "list_alleys", {"area": "jamsil"})], "tool_use"),
                           TimeoutError("boom")])
        b = self.post().json()
        self.assertTrue(b["fallback"])
        self.assertIn("places", [c["type"] for c in b["cards"]])

    def test_pause_turn_continues_and_cost_counts_searches(self):
        client = install(self.env, [msg([server_tool_use("s", "q")], "pause_turn"), msg([text("끝났어요")])])
        b = self.post().json()
        self.assertFalse(b["fallback"])
        self.assertEqual(len(client.messages.calls), 2)
        self.assertEqual(client.messages.calls[1]["messages"][-1]["role"], "assistant")
        u = SimpleNamespace(input_tokens=0, output_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=3))
        self.assertAlmostEqual(cost_usd("claude-sonnet-5-5", u), 0.03)


class WebSearchWireTests(unittest.TestCase):
    def test_server_tool_blocks_echoed_through_real_sdk(self):
        try:
            import anthropic
            import httpx2
        except ImportError:
            self.skipTest("anthropic SDK 없음")
        bodies = []
        asst = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "잠실 영업시간"}},
                {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                    {"type": "web_search_result", "url": "https://example.com/a", "title": "A",
                     "encrypted_content": "ENC", "page_age": "1 day ago"}]},
                {"type": "text", "text": "열려 있어요.", "citations": [
                    {"type": "web_search_result_location", "url": "https://example.com/a", "title": "A",
                     "cited_text": "x", "encrypted_index": "idx"}]},
                {"type": "tool_use", "id": "toolu_1", "name": "list_events", "input": {"area": "jamsil"}}]
        replies = [
            {"id": "m1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": asst,
             "stop_reason": "tool_use", "stop_sequence": None,
             "usage": {"input_tokens": 10, "output_tokens": 5, "server_tool_use": {"web_search_requests": 1}}},
            {"id": "m2", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
             "content": [{"type": "text", "text": "정리했어요."}], "stop_reason": "end_turn", "stop_sequence": None,
             "usage": {"input_tokens": 20, "output_tokens": 7}}]

        def handler(request):
            bodies.append(json.loads(request.content))
            return httpx2.Response(200, json=replies[len(bodies) - 1])

        def factory(api_key, timeout, max_retries):
            return anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=timeout,
                                       http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))

        env = Env()
        try:
            env.app.state.ai = AiService(env={"ANTHROPIC_API_KEY": KEY}, client_factory=factory)
            env.app.state.external = ExternalService(env={})
            b = env.client.post("/api/concierge", json={"messages": USER_MSG, "area": "jamsil"}).json()
        finally:
            env.close()
        self.assertFalse(b["fallback"], b)
        first, second = bodies
        self.assertIn(WS_TOOL, first["tools"])
        echoed = second["messages"][1]["content"]
        self.assertEqual([x["type"] for x in echoed], ["server_tool_use", "web_search_tool_result", "text", "tool_use"])
        self.assertEqual(echoed[1]["content"][0]["encrypted_content"], "ENC")  # 서버 도구 블록은 바꾸지 않고 돌려준다
        self.assertEqual(echoed[2]["citations"][0]["encrypted_index"], "idx")
        self.assertEqual(b["cards"], [{"type": "sources", "items": [{"title": "A", "url": "https://example.com/a"}]}])
        self.assertNotIn("ENC", json.dumps(b))
