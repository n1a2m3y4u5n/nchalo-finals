"""컨시어지 여행 중 도움(#276): 예약 소유 검사, 도구 → 카드, 막차 여유, 규칙 기반 대체. 네트워크 없이 가짜 Anthropic 클라이언트로."""
from __future__ import annotations

import datetime as dt
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from engine import carplan
from engine import replan as engine_replan
from engine import transit_route as engine_route
from server import trip as trip_mod
from server.ai import AiService
from server.tests.helpers import Env
from server.tests.test_ai import install, msg, text, tool_use

KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime(2026, 12, 18, 22, 30, tzinfo=KST)     # 금요일 밤(평일 시간표)
MSG = [{"role": "user", "content": "차가 막혀요"}]
POS = {"lat": 37.5115, "lng": 127.1146}                 # 송리단길
HOME = {"lat": 37.56, "lng": 126.826, "name": "마곡역"}

STOPS = [
    {"index": 0, "shop_id": "s_a", "name": "송리단 식당", "item": "1인 식사 세트", "eta": "2026-12-18T22:10:00+09:00",
     "lat": 37.5118, "lng": 127.1150, "alley_name": "송리단길", "discount_won": 3000},
    {"index": 1, "shop_id": "s_b", "name": "송리단 디저트", "item": "디저트 세트", "eta": "2026-12-18T23:10:00+09:00",
     "lat": 37.5110, "lng": 127.1140, "alley_name": "송리단길", "discount_won": 1500},
]
PACKAGE = {"package_id": "pkg-0", "title": "송리단 야식", "area": "jamsil", "stops": STOPS,
           "leave_at": "2026-12-18T21:50:00+09:00",
           "home": {"name": "마곡역", "arrive": "01:55", "arrive_iso": "2026-12-19T01:55:00+09:00"},
           "home_plan": {"mode": "subway", "station": "잠실새내", "last_train": "00:54",
                         "leave_by": "2026-12-19T00:05:00+09:00", "direction": "신도림", "walk_min": 3.0,
                         "detail": {"station": "잠실새내", "lines": ["2"], "buffer_min": 30, "transfer_margin_min": 15,
                                    "walk_min": 3.0, "lat": 37.5114, "lng": 127.0861}}}


def seed_booking(env: Env, client: TestClient, bid="b_test0001", checkin_first=False, with_session_booking=True) -> str:
    """세션을 만들고(쿠키는 client 에 남는다) 예약 한 건을 DB 에 직접 넣는다."""
    r = client.post("/api/session", json={})
    sid = client.cookies.get("nc_sid")
    assert r.status_code in (200, 201) and sid, r.text
    store = env.app.state.booking_store
    store.x("INSERT OR REPLACE INTO plans(id, session_id, request_json, packages_json, created_at, expires_at) "
            "VALUES(?,?,?,?,?,?)", ("p_t", sid, json.dumps({"home": HOME, "area": "jamsil"}), "[]",
                                    "2026-12-18T20:00:00+09:00", "2026-12-18T22:00:00+09:00"))
    store.x("INSERT INTO bookings(id, code, session_id, event_id, plan_id, package_id, package_json, party_size, nickname,"
            " price_json, status, paid_at, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (bid, "C" + bid[-5:].upper(), sid, "ev-x", "p_t", "pkg-0", json.dumps(PACKAGE, ensure_ascii=False), 2, "윤수",
             json.dumps({"package_total": 1}), "confirmed", "2026-12-18T20:05:00+09:00", "2026-12-18T20:00:00+09:00",
             "2026-12-18T20:05:00+09:00"))
    if with_session_booking:
        store.x("INSERT INTO booking_sessions(booking_id, session_id) VALUES(?,?)", (bid, sid))
    if checkin_first:
        store.x("INSERT INTO checkins(booking_id, shop_id, stop_index, at, discount_won) VALUES(?,?,?,?,?)",
                (bid, "s_a", 0, "2026-12-18T22:15:00+09:00", 3000))
    return bid


class TripBase(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        # 길찾기 훅은 꺼 둔다(네트워크 없음): 거리 근사로 계산된다
        self._saved = (carplan._directions, carplan._parking, engine_route._fetch)
        carplan.set_fetchers(None, None)
        engine_route.set_fetcher(None)
        self.env.engine._modules["replan"] = SimpleNamespace(replan=engine_replan.replan,
                                                             compare_modes=engine_replan.compare_modes)
        p = mock.patch.object(trip_mod, "_now", lambda: NOW)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        carplan.set_fetchers(self._saved[0], self._saved[1])
        engine_route.set_fetcher(self._saved[2])
        self.env.close()

    def post(self, client=None, **body):
        return (client or self.c).post("/api/concierge", json={"messages": MSG, "area": "jamsil", **body})


class OwnershipTests(TripBase):
    def test_other_session_cannot_use_my_booking(self):
        bid = seed_booking(self.env, self.c)
        other = TestClient(self.env.app, raise_server_exceptions=False)
        other.post("/api/session", json={})
        r = self.post(other, booking_id=bid, position=POS)
        self.assertEqual(r.status_code, 404, r.text)
        self.assertNotIn("송리단", r.text)
        self.assertEqual(self.post(booking_id=bid, position=POS).status_code, 200)   # 주인은 된다

    def test_no_session_and_unknown_booking(self):
        bid = seed_booking(self.env, self.c)
        anon = TestClient(self.env.app, raise_server_exceptions=False)
        self.assertEqual(self.post(anon, booking_id=bid).status_code, 401)
        self.assertEqual(self.post(booking_id="b_nope").status_code, 404)

    def test_booking_without_link_is_not_mine(self):
        bid = seed_booking(self.env, self.c, with_session_booking=False)  # booking_sessions 연결 없음
        self.assertEqual(self.post(booking_id=bid).status_code, 404)

    def test_position_out_of_range_rejected(self):
        bid = seed_booking(self.env, self.c)
        self.assertEqual(self.post(booking_id=bid, position={"lat": 0, "lng": 0}).status_code, 422)

    def test_without_booking_id_nothing_changes(self):
        r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["cards"], [])


class FallbackTests(TripBase):
    """ANTHROPIC_API_KEY 가 없는 기본 AiService: 규칙 기반."""

    def setUp(self):
        super().setUp()
        self.env.app.state.ai = AiService(env={})
        self.bid = seed_booking(self.env, self.c)

    def test_traffic_jam_returns_modes_card_and_korean_reply(self):
        b = self.post(booking_id=self.bid, position=POS).json()
        self.assertTrue(b["fallback"])
        self.assertEqual(b["fallback_reason"], "no_key")
        cards = [c for c in b["cards"] if c["type"] == "modes"]
        self.assertEqual(len(cards), 1, b)
        c = cards[0]
        self.assertEqual(c["to"], "송리단 식당")
        modes = {i["mode"]: i for i in c["items"]}
        self.assertIn("walk", modes)
        self.assertIn("taxi", modes)
        self.assertTrue(all(i["approx"] for i in c["items"]))                    # 훅 없음: 모두 근사
        self.assertEqual(c["items"], sorted(c["items"], key=lambda i: i["minutes"]))
        self.assertIsNotNone(modes["taxi"].get("fare_won"))
        self.assertIsInstance(c["items"][0]["last_train_margin_min"], int)       # 막차 여유가 붙는다
        self.assertIn("분", b["reply"])
        self.assertIn("막차", b["reply"])
        self.assertIsNone(b["packages"])
        self.assertEqual([t["name"] for t in b["tool_calls"]], ["compare_modes"])

    def test_late_and_walk_keywords(self):
        for words in ("늦을 것 같아요", "그냥 걸어갈까요"):
            b = self.post(booking_id=self.bid, position=POS, messages=[{"role": "user", "content": words}]).json()
            self.assertEqual([c["type"] for c in b["cards"]], ["modes"], words)

    def test_swap_and_add_requests_return_replan_card(self):
        b = self.post(booking_id=self.bid, position=POS,
                      messages=[{"role": "user", "content": "디저트 말고 술집 한 곳 더"}]).json()
        card = next(c for c in b["cards"] if c["type"] == "replan")
        o = card["options"][0]
        self.assertEqual(o["changes"][0]["from"], "송리단 디저트")        # 디저트 거점(1번)이 술집으로
        self.assertEqual(o["stops"][1]["kind"], "bar")
        self.assertIn("예약은 바뀌지 않았어요", b["reply"])
        self.assertIn("막차", b["reply"])
        b2 = self.post(booking_id=self.bid, position=POS,
                       messages=[{"role": "user", "content": "술집 한 곳 더 가고 싶어"}]).json()
        self.assertEqual(len(next(c for c in b2["cards"] if c["type"] == "replan")["options"][0]["stops"]), 3)

    def test_missing_position_uses_last_checkin_or_asks(self):
        b = self.post(booking_id=self.bid).json()          # 위치 없음, 체크인 없음 → 출발지(origin)도 없다
        self.assertEqual(b["cards"], [])
        self.assertIn("위치", b["reply"])

    def test_why_question_explains_last_train_numbers(self):
        b = self.post(booking_id=self.bid, position=POS,
                      messages=[{"role": "user", "content": "왜 이 시간에 나가야 해?"}]).json()
        self.assertIn("00:54", b["reply"])
        self.assertIn("30분", b["reply"])
        self.assertIn("00:05", b["reply"])

    def test_checkin_moves_next_stop(self):
        bid = seed_booking(self.env, self.c, bid="b_test0002", checkin_first=True)
        b = self.post(booking_id=bid).json()               # 위치 생략: 마지막 체크인 거점 좌표를 쓴다
        self.assertEqual(b["cards"][0]["to"], "송리단 디저트")


class ToolTests(TripBase):
    def setUp(self):
        super().setUp()
        self.bid = seed_booking(self.env, self.c)

    def run_tools(self, calls, final="안내드렸어요", **body):
        script = [msg([tool_use(f"t{i}", n, a) for i, (n, a) in enumerate(calls)], "tool_use"), msg([text(final)])]
        client = install(self.env, script)
        r = self.post(booking_id=self.bid, position=POS, **body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json(), client

    def result_of(self, client, i=0):
        last = client.messages.calls[1]["messages"][-1]
        self.assertEqual(last["role"], "user")
        return last["content"][i]

    def test_tools_offered_only_with_booking_and_no_planning(self):
        _, client = self.run_tools([("get_my_itinerary", {})])
        call = client.messages.calls[0]
        names = [t["name"] for t in call["tools"]]
        self.assertTrue({"get_my_itinerary", "replan_remaining", "compare_modes"} <= set(names))
        self.assertNotIn("plan_packages", names)
        self.assertEqual(len(call["system"]), 2)                                   # 기본 + 여행 중 블록
        self.assertIn("In-trip help", call["system"][1]["text"])
        ctx = call["messages"][0]["content"][0]["text"]
        self.assertIn("<trip>", ctx)
        self.assertNotIn("slots_missing", ctx)                                       # 조건 질문 단계 없음
        plain = install(self.env, [msg([text("안녕하세요")])])
        self.post()
        names = [t["name"] for t in plain.messages.calls[0]["tools"]]
        self.assertNotIn("get_my_itinerary", names)
        self.assertEqual(len(plain.messages.calls[0]["system"]), 1)

    def test_itinerary_tool(self):
        b, client = self.run_tools([("get_my_itinerary", {})])
        self.assertEqual(b["cards"], [])
        res = json.loads(self.result_of(client)["content"])
        self.assertEqual(res["progress"], {"done": 0, "total": 2, "next_index": 0})
        self.assertEqual([s["status"] for s in res["stops"]], ["next", "upcoming"])
        hp = res["home_plan"]
        self.assertEqual((hp["last_train"], hp["leave_by"], hp["buffer_min"], hp["walk_min"]), ("00:54", "00:05", 30, 3.0))
        self.assertEqual(hp["minutes_until_leave_by"], 95)
        self.assertIn("막차 00:54 − 역 도착 여유 30분 − 환승 여유 15분 − 역까지 도보 3.0분 = 00:05", hp["why_leave_by"])
        self.assertEqual(res["position"]["source"], "client")

    def test_replan_card_and_last_train_margin(self):
        b, client = self.run_tools([("replan_remaining", {"add_stop_kind": "bar"})])
        card = next(c for c in b["cards"] if c["type"] == "replan")
        self.assertTrue(card["advisory"])
        self.assertTrue(1 <= len(card["options"]) <= 2)
        for o in card["options"]:
            self.assertEqual(o["changes"][0]["from"], None)
            self.assertEqual(len(o["stops"]), 3)                                      # 남은 2 + 추가 1
            self.assertEqual(o["stops"][-1]["kind"], "bar")
            self.assertEqual(o["changes"][0]["to"], o["stops"][-1]["name"])
            self.assertIsInstance(o["last_train_margin_min"], int)
            self.assertGreaterEqual(o["last_train_margin_min"], engine_replan.MIN_MARGIN_MIN)  # 막차를 탈 수 있는 안만
            self.assertEqual(o["last_train"], "00:54")                                  # 실제 시간표(잠실새내 평일)
            self.assertRegex(o["arrive_home"], r"^\d\d:\d\d$")
            self.assertTrue(o["approx"])
        # 모델에게 간 결과에도 같은 값
        res = json.loads(self.result_of(client)["content"])
        self.assertEqual(res["options"][0]["last_train_margin_min"], card["options"][0]["last_train_margin_min"])
        self.assertIn("current", card)
        self.assertEqual(card["current"]["last_train"], "00:54")

    def test_replace_kind_changes_only_that_stop(self):
        b, _ = self.run_tools([("replan_remaining", {"replace_stop_kind": "bar", "replace_index": 1})])
        card = next(c for c in b["cards"] if c["type"] == "replan")
        o = card["options"][0]
        self.assertEqual(o["changes"][0]["from"], "송리단 디저트")
        self.assertEqual(o["stops"][0]["name"], "송리단 식당")                          # 첫 곳은 그대로
        self.assertEqual(o["stops"][1]["kind"], "bar")

    def test_compare_modes_to_home_and_next(self):
        b, client = self.run_tools([("compare_modes", {}), ("compare_modes", {"to": "home"})])
        cards = [c for c in b["cards"] if c["type"] == "modes"]
        self.assertEqual([c["to"] for c in cards], ["송리단 식당", "마곡역"])
        home = {i["mode"]: i for i in cards[1]["items"]}
        self.assertIn("last_train_margin_min", home["subway"])
        self.assertIsNotNone(home["taxi"]["fare_won"])
        nxt = {i["mode"]: i for i in cards[0]["items"]}
        self.assertIn("last_train_ok", nxt["walk"])
        self.assertNotIn("따릉이", json.dumps(cards[0], ensure_ascii=False)) if "bike" not in nxt else None

    def test_odsay_and_kakao_used_when_available_and_not_approx(self):
        carplan.set_fetchers(lambda a, b: {"distance_m": 1200, "duration_s": 300, "taxi_won": 4800, "toll_won": 0}, None)
        engine_route.set_fetcher(lambda a, b, d: {"paths": [{"total_min": 14, "fare_won": 1550, "sections": [
            {"mode": "subway", "minutes": 10, "lines": ["2호선"], "start": "잠실새내", "end": "종합운동장"}]}]})
        b, _ = self.run_tools([("compare_modes", {})])
        items = {i["mode"]: i for i in next(c for c in b["cards"] if c["type"] == "modes")["items"]}
        self.assertFalse(items["taxi"]["approx"])
        self.assertEqual(items["taxi"]["fare_won"], 4800)
        self.assertFalse(items["subway"]["approx"])
        self.assertEqual(items["subway"]["fare_won"], 1550)
        self.assertTrue(items["walk"]["approx"])

    def test_late_night_no_option_makes_last_train(self):
        later = dt.datetime(2026, 12, 19, 0, 35, tzinfo=KST)                 # 막차 00:54 전 19분: 한 곳 더는 불가
        with mock.patch.object(trip_mod, "_now", lambda: later):
            b, client = self.run_tools([("replan_remaining", {"add_stop_kind": "bar"})])
        self.assertFalse([c for c in b["cards"] if c["type"] == "replan"])        # 안이 없으면 카드도 없다
        res = json.loads(self.result_of(client)["content"])
        self.assertEqual(res["options"], [])
        self.assertTrue(any("막차" in n for n in res["notes"]))

    def test_tool_error_without_position(self):
        install(self.env, [msg([tool_use("t", "compare_modes", {})], "tool_use"), msg([text("위치를 알려 주세요")])])
        r = self.post(booking_id=self.bid)                                       # 위치·체크인·출발지 모두 없음
        self.assertFalse(r.json()["tool_calls"][0]["ok"])

    def test_trip_answers_are_not_cached(self):
        client = install(self.env, [msg([text("하나")]), msg([text("둘")])])
        for _ in range(2):
            self.assertEqual(self.post(booking_id=self.bid, position=POS).status_code, 200)
        self.assertEqual(len(client.messages.calls), 2)


class CardShapeTests(unittest.TestCase):
    def test_cards_drop_extras_and_empty(self):
        from server.cards import modes_card, replan_card
        self.assertIsNone(replan_card({"options": []}))
        self.assertIsNone(modes_card({"items": []}))
        c = replan_card({"options": [{"label": "L", "changes": [{"from": None, "to": "X", "secret": 1}], "approx": False,
                                      "stops": [{"name": "X", "kind": "bar", "lat": 1.0, "lng": 2.0, "time": "23:10",
                                                 "huge": "x" * 999}],
                                      "arrive_home": "01:50", "last_train_margin_min": 14.7, "x": 1}] * 3})
        self.assertEqual(len(c["options"]), 2)
        o = c["options"][0]
        self.assertEqual(o["changes"], [{"from": None, "to": "X"}])
        self.assertEqual(o["stops"][0].keys(), {"name", "kind", "lat", "lng", "time"})
        self.assertEqual((o["last_train_margin_min"], o["approx"]), (14, False))
        self.assertNotIn("x", o)


if __name__ == "__main__":
    unittest.main()


class ProactiveRuleTests(TripBase):
    """확인 15: 막차 여유 알림의 25초 대체 경로(rule_only)와 '남은 일정을 다시 짜 줘' 규칙 답."""

    ASK = [{"role": "user", "content": "막차 여유가 14분으로 줄었어요. 막차를 탈 수 있게 남은 일정을 줄여서 다시 짜 줘."}]

    def setUp(self):
        super().setUp()
        self.bid = seed_booking(self.env, self.c, checkin_first=True)

    def test_rule_only_never_calls_claude(self):
        client = install(self.env, [])   # 부르면 스크립트가 비어 실패한다
        b = self.post(booking_id=self.bid, position=POS, rule_only=True, messages=self.ASK).json()
        self.assertTrue(b["fallback"])
        self.assertEqual(b["fallback_reason"], "rule_only")
        self.assertEqual(client.made, [])                                   # 클라이언트를 만들지도 않았다
        self.assertEqual([c["name"] for c in b["tool_calls"]], ["replan_remaining"])
        self.assertTrue(all(c["ms"] == 0 for c in b["tool_calls"]))          # 화면은 '규칙으로 계산했어요'로 보인다

    def test_replan_words_give_replan_not_modes(self):
        self.env.app.state.ai = AiService(env={})
        b = self.post(booking_id=self.bid, position=POS, messages=self.ASK).json()
        names = [c["name"] for c in b["tool_calls"]]
        self.assertEqual(names, ["replan_remaining"])
        self.assertNotIn("modes", [c["type"] for c in b["cards"]])
