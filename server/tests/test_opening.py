"""#275: 컨시어지 첫 턴 오프닝(오늘 밤 카드·시작 제안·규칙 경로 문장)과 리뷰 링크(review_url)·리뷰 요약 프롬프트. 네트워크 없음."""
from __future__ import annotations

import datetime as dt
import json
import unittest
from types import SimpleNamespace

from server import places
from server.ai import AiService
from server.cards import plan_cards, places_card, review_url_of
from server.schemas import ConciergeRequest
from server.slots import SlotState
from server.tests.helpers import Env
from server.tests.test_ai import USER_MSG, install, msg, text
from server.tests.test_ai_web import cited_text, server_tool_use, ws_result
from server.tonight import hhmm, is_opening, opener_text, starter_suggestions, tonight_card

KST = dt.timezone(dt.timedelta(hours=9))
RAIN_ROW = {"t": "2026-12-12T21:00:00+09:00", "tmp": 3.0, "feels": 1.0, "pop": 70, "pty": 1, "pcp_mm": 2}
ALERT = {"kind": "rain", "t": RAIN_ROW["t"], "tmp": 3.0, "feels": 1.0}
HOME = {"lat": 37.5604, "lng": 126.8254}


def last_ride(area, point, home, t_ref, *a, **k):
    last_ride.calls.append((area, point, home, t_ref))
    return {"station": "잠실", "lines": ["2"], "direction": "신도림", "last_train": dt.datetime(2026, 12, 13, 0, 44, tzinfo=KST)}


last_ride.calls = []


def rain_weather(area, center, **kw):
    return {"area": area, "fallback": False, "now": None, "hours": [RAIN_ROW]}


def body_of(content="안녕", **kw):
    return ConciergeRequest(messages=[{"role": "user", "content": content}], area="jamsil", **kw)


class OpeningBase(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        self.env.engine._modules["homeplan"] = SimpleNamespace(last_ride=last_ride)  # 막차 계산(엔진) 가짜
        last_ride.calls.clear()

    def tearDown(self):
        self.env.close()

    def post(self, **body):
        return self.c.post("/api/concierge", json={"messages": [{"role": "user", "content": "안녕"}], "area": "jamsil",
                                                    **body})

    def no_key(self, weather=None):
        self.env.app.state.ai = AiService(env={})  # 키 없음 → 규칙 기반
        ext = self.env.app.state.external
        if weather:
            ext.weather = weather


class RuleOpeningTests(OpeningBase):
    def test_fallback_opener_is_deterministic_and_has_card_and_suggestions(self):
        self.no_key(rain_weather)
        req = dict(event_id="ev-001", home=HOME, home_name="마곡", arrive_by="23:50")
        a, b = self.post(**req).json(), self.post(**req).json()
        self.assertEqual(a["reply"], b["reply"])
        self.assertTrue(a["fallback"])
        question = a["ask"]["question"]
        # 카드가 오늘 밤 요약을 보여 주니 글은 한 줄 + 질문만(#294), 질문에는 알약과 같은 예시가 없다
        self.assertEqual(a["reply"], "탑승권 보고 오늘 밤을 미리 살펴봤어요. " + question)
        self.assertNotIn("처럼", question)
        self.assertEqual(a["ask"]["slot"], "indoor")  # 비: 날씨 질문이 먼저(질문 하나)
        self.assertIn("비 예보", question)
        card = a["cards"][0]
        self.assertEqual(card, {
            "type": "tonight",
            "event": {"name": "겨울 콘서트", "end": "2026-12-12T21:30:00+09:00"},
            "weather": {"kind": "rain", "label": "비 예보", "t": RAIN_ROW["t"], "temp_c": 3.0, "feels_c": 1.0},
            "last_train": {"station": "잠실", "line": "2", "direction": "신도림", "time": "00:44"},
            "crowd": {"level": "crowded", "label": "붐빔"}})
        self.assertEqual(a["ask"]["suggestions"], ["비 안 맞는 실내 코스", "막차 여유 있게 짧게", "붐비는 곳 피해서 한잔"])
        self.assertEqual(a["ask"]["options"], ["실내 위주로", "상관없어요"])  # 이 질문의 빠른 답은 그대로
        # 귀가지를 앱이 알려 줬으니 막차는 행사 종료 시각 기준으로 계산하고 home 은 묻지 않는다
        self.assertEqual(last_ride.calls[0][2], HOME)
        self.assertNotIn("home", a["ask"]["missing"])

    def test_party_question_has_own_pills_besides_suggestions(self):
        self.no_key()  # 날씨 예보 없음
        b = self.post(event_id="ev-001").json()
        self.assertEqual(b["ask"]["slot"], "party")
        self.assertEqual(b["ask"]["options"], ["혼자", "둘이", "3명", "4명 이상"])  # 인원 알약(#294), 제안은 따로
        self.assertEqual(b["ask"]["recommended"], 1)
        self.assertEqual(b["ask"]["question"], "몇 분이서 가시나요?")
        self.assertEqual(b["reply"], "탑승권 보고 오늘 밤을 미리 살펴봤어요. " + b["ask"]["question"])
        self.assertTrue(2 <= len(b["ask"]["suggestions"]) <= 3)
        self.assertEqual(b["cards"][0]["event"]["name"], "겨울 콘서트")
        self.assertIsNone(b["cards"][0]["weather"])
        self.assertIsNone(b["cards"][0]["last_train"])  # 귀가지를 모르면 막차 칸은 비운다

    def test_nothing_known_greets_and_asks_show_without_card(self):
        self.no_key()
        b = self.post().json()
        self.assertEqual(b["cards"], [])
        self.assertTrue(b["reply"].startswith("안녕하세요, 오늘 밤 계획을 같이 짜 볼게요. 오늘 공연이나 경기를 보고 나서 노시나요"))
        self.assertEqual(b["ask"]["slot"], "show")
        self.assertEqual(len(b["ask"]["suggestions"]), 2)  # 날씨·막차·붐빔 근거가 없으면 기본 둘

    def test_second_turn_is_not_an_opening(self):
        self.no_key(rain_weather)
        r = self.c.post("/api/concierge", json={"messages": [
            {"role": "user", "content": "안녕"}, {"role": "assistant", "content": "질문"},
            {"role": "user", "content": "비 안 맞는 실내 코스"}], "area": "jamsil", "event_id": "ev-001"}).json()
        self.assertNotIn("tonight", [c["type"] for c in r["cards"]])
        self.assertNotIn("suggestions", r["ask"])
        self.assertEqual(r["ask"]["slot"], "party")  # '실내 코스'도 indoor 답으로 읽는다

    def test_full_request_skips_opening(self):
        self.no_key()  # 날씨가 괜찮고 조건이 한 문장에 다 있으면 바로 계획한다
        b = self.c.post("/api/concierge", json={"messages": USER_MSG, "area": "jamsil"}).json()
        self.assertNotIn("tonight", [c["type"] for c in b["cards"]])

    def test_old_clients_unaffected_fields_optional(self):
        self.no_key()
        r = self.c.post("/api/concierge", json={"messages": USER_MSG})
        self.assertEqual(r.status_code, 200)

    def test_english_opener(self):
        self.no_key()
        b = self.post(lang="en", event_id="ev-001").json()
        self.assertTrue(b["reply"].startswith("I checked your ticket and looked at tonight ahead. How many of you are going?"))
        self.assertNotIn("For example", b["reply"])
        self.assertEqual(b["ask"]["suggestions"][-2:], ["A quiet bar for two", "An easy food route"])


class TonightUnitTests(unittest.TestCase):
    def deps(self, engine_call):
        ev = {"id": "e1", "title": "공연", "venue_code": "POI109", "venue_name": "잠실주경기장", "area": "jamsil",
              "lat": 37.51, "lng": 127.07, "end": "2026-12-12T21:30:00+09:00"}
        return SimpleNamespace(st=SimpleNamespace(store={"events": [ev]}, engine=SimpleNamespace(call=engine_call)),
                               booking_store=None, area_center=lambda a: {"lat": 37.5, "lng": 127.1})

    def test_card_built_from_mocked_weather_last_train_and_crowd(self):
        def call(mod, fn, *a):
            if (mod, fn) == ("homeplan", "last_ride"):
                return {"station": "잠실", "lines": ["2", "8"], "direction": "신도림",
                        "last_train": dt.datetime(2026, 12, 13, 0, 44, tzinfo=KST)}
            return {"level": "약간 붐빔", "index": 0.55}
        state = SlotState(missing=["party"], weather=ALERT)
        body = body_of(event_id="e1", home=HOME, home_name="마곡")
        self.assertTrue(is_opening(body, state))
        card = tonight_card(self.deps(call), body, state)
        self.assertEqual(card["last_train"], {"station": "잠실", "line": "2,8", "direction": "신도림", "time": "00:44"})
        self.assertEqual(card["crowd"], {"level": "busy", "label": "약간 붐빔"})
        self.assertEqual(card["weather"]["kind"], "rain")
        self.assertEqual(starter_suggestions(card, state, body),
                         ["비 안 맞는 실내 코스", "막차 여유 있게 짧게", "붐비는 곳 피해서 한잔"])

    def test_engine_failure_leaves_only_that_cell_empty(self):
        def call(mod, fn, *a):
            raise RuntimeError("down")
        state = SlotState(missing=["party"])
        card = tonight_card(self.deps(call), body_of(event_id="e1", home=HOME), state)
        self.assertEqual((card["last_train"], card["crowd"]), (None, None))
        self.assertEqual(card["event"]["name"], "공연")

    def test_no_known_context_no_card(self):
        self.assertIsNone(tonight_card(self.deps(lambda *a: None), body_of(), SlotState(missing=["show"])))

    def test_hhmm_and_opener_text_stable(self):
        self.assertEqual((hhmm("2026-12-12T21:30:00+09:00"), hhmm("9:05"), hhmm("zz")), ("21:30", "09:05", None))
        state = SlotState(missing=["party"])
        a = opener_text(None, state, body_of(), "몇 분이서 가시나요?")
        self.assertEqual(a, "안녕하세요, 오늘 밤 계획을 같이 짜 볼게요. 몇 분이서 가시나요?")


class LlmOpeningTests(OpeningBase):
    def test_context_block_prompt_blocks_card_and_ask(self):
        client = install(self.env, [msg([text("안녕하세요. 오늘 21:30에 끝나요.")])])
        self.env.app.state.external.weather = rain_weather
        b = self.post(event_id="ev-001", home=HOME, home_name="마곡", arrive_by="23:50").json()
        self.assertFalse(b["fallback"], b)
        call = client.messages.calls[0]
        sys_text = "\n".join(b["text"] for b in call["system"])  # 기본 프롬프트 + 오프닝·리뷰 블록(따로 둔 블록)
        self.assertEqual(call["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertIn("Opening turn", sys_text)
        self.assertIn("Shop reviews from the web", sys_text)
        self.assertIn("collect before planning", sys_text.lower())  # 기존 블록은 그대로
        ctx = call["messages"][-1]["content"][0]["text"]
        for needle in ("opening_turn: true", "tonight_card:", "starter_suggestions:", "known_context:", "마곡", "23:50",
                       '"type":"tonight"', "next_slot: indoor"):
            self.assertIn(needle, ctx)
        self.assertEqual(b["cards"][0]["type"], "tonight")
        self.assertEqual(b["cards"][0]["last_train"]["time"], "00:44")
        self.assertEqual(b["ask"]["suggestions"][0], "비 안 맞는 실내 코스")
        self.assertNotIn("plan_packages", [t.get("name") for t in call["tools"]])

    def test_later_turn_has_no_opening_context(self):
        client = install(self.env, [msg([text("네")])])
        self.c.post("/api/concierge", json={"messages": [
            {"role": "user", "content": "안녕"}, {"role": "assistant", "content": "질문"},
            {"role": "user", "content": "둘이요"}], "area": "jamsil", "event_id": "ev-001"})
        ctx = client.messages.calls[0]["messages"][-1]["content"][0]["text"]
        self.assertNotIn("opening_turn", ctx)

    def test_model_failure_falls_back_to_same_opener(self):
        install(self.env, [TimeoutError("boom")])
        b = self.post(event_id="ev-001").json()
        self.assertTrue(b["fallback"])
        self.assertEqual(b["cards"][0]["type"], "tonight")
        self.assertTrue(b["reply"].startswith("탑승권 보고 오늘 밤을 미리 살펴봤어요."))


class ReviewTests(OpeningBase):
    def test_review_url_in_plan_and_places_cards(self):
        pk = [{"id": "pkg-1", "title": "야경", "price": {}, "stops": [
            {"name": "가게 A", "kind": "alley", "lat": 37.5, "lng": 127.1, "arrive": "2026-12-12T21:50:00+09:00",
             "real_place": {"place_url": "https://place.map.kakao.com/123", "source": "kakao"}},
            {"name": "가게 B", "kind": "alley", "lat": 37.5, "lng": 127.1, "arrive": "2026-12-12T22:50:00+09:00",
             "real_place": {"place_url": None, "source": "license"}},
            {"name": "가게 C", "kind": "alley", "real_place": {"place_url": "javascript:alert(1)"}}]}]
        stops = plan_cards(pk, None)[0]["stops"]
        self.assertEqual(stops[0]["review_url"], "https://place.map.kakao.com/123")
        self.assertNotIn("review_url", stops[1])
        self.assertNotIn("review_url", stops[2])
        self.assertIsNone(review_url_of({"real_place": None}))
        pc = places_card([{"name": "송리단길", "type": "골목", "lat": 37.5, "lng": 127.1, "code": "1",
                           "review_url": "https://place.map.kakao.com/9"}])
        self.assertEqual(pc["items"][0]["review_url"], "https://place.map.kakao.com/9")

    def test_attach_real_places_sets_review_url(self):
        pk = [{"id": "p", "stops": [{"kind": "alley", "ref": "r1"}, {"kind": "alley", "ref": "r2"}]}]
        real = places.lookup_many
        places.lookup_many = lambda refs: {"r1": {"place_url": "https://place.map.kakao.com/1", "source": "kakao"},
                                           "r2": {"place_url": None, "source": "license"}}
        try:
            out = places.attach_real_places(pk)
        finally:
            places.lookup_many = real
        s = out[0]["stops"]
        self.assertEqual(s[0]["review_url"], "https://place.map.kakao.com/1")
        self.assertNotIn("review_url", s[1])
        self.assertEqual(s[0]["real_place"]["place_url"], "https://place.map.kakao.com/1")

    def test_review_question_uses_web_search_with_sources_card(self):
        client = install(self.env, [msg([
            server_tool_use("s1", "송리단길 가게 후기"),
            ws_result("s1", [("블로그", "https://blog.example.com/a"), ("후기", "https://review.example.com/b")]),
            cited_text("블로그에서는 국물이 진하다는 평이 많아요. ", "https://blog.example.com/a", "블로그"),
            text("웨이팅은 주말에 길다는 후기가 있어요.")])])
        b = self.c.post("/api/concierge", json={"messages": USER_MSG + [
            {"role": "assistant", "content": "추천해요"}, {"role": "user", "content": "첫 번째 가게 후기 어때요?"}],
            "area": "jamsil"}).json()
        self.assertFalse(b["fallback"], b)
        call = client.messages.calls[0]
        self.assertIn("web_search", [t.get("name") for t in call["tools"]])
        self.assertIn("never invent ratings", "\n".join(x["text"] for x in call["system"]))
        self.assertIn("국물이 진하다", b["reply"])
        src = [c for c in b["cards"] if c["type"] == "sources"][0]
        self.assertEqual(src["items"], [{"title": "블로그", "url": "https://blog.example.com/a"}])
        self.assertNotIn("encrypted", json.dumps(b))

    def test_web_search_off_keeps_prompt_but_no_tool(self):
        client = install(self.env, [msg([text("후기는 따로 찾지 못했어요.")])], {"NCHALO_WEB_SEARCH": "0"})
        self.post()
        self.assertNotIn("web_search", [t.get("name") for t in client.messages.calls[0]["tools"]])


if __name__ == "__main__":
    unittest.main()
