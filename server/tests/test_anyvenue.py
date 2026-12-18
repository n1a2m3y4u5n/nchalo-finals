"""서울 어디서나 공연(#309): 공연 목록 25개 구, area=auto 공연 동선, 컨시어지 area=auto. 네트워크·실제 키 없음(카카오·서울시 응답은 가짜)."""
from __future__ import annotations

import unittest
from unittest import mock

from engine import anywhere, data, farhome, subway_router
from engine.tests.test_anywhere import STATIONS, fake_http
from server import anyvenue, culture
from server.external import ExternalService
from server.tests.helpers import Env
from server.tests.test_culture import KEY, NOW, THU, Fake, row

GANGNAM = {"lat": 37.4979, "lng": 127.0276}
GANGNAM_ROW = dict(row(place="코엑스 아티움", gu="강남구", pro="19:30", title="강남 공연"), LAT="37.4979", LOT="127.0276")
NO_COORD_ROW = dict(row(place="어딘가", gu="노원구", pro="20:00", title="좌표 없는 공연"), LAT="", LOT="")
OUT_ROW = dict(row(place="수원 어딘가", gu="수원시", pro="20:00", title="서울 밖 공연"))
LIVE_EV = {"id": "scl-test-202612171930", "title": "강남 공연", "venue_name": "코엑스 아티움", "area": "auto", "lat": 37.4979,
           "lng": 127.0276, "start": "2026-12-17T19:30:00+09:00", "end": "2026-12-17T21:30:00+09:00", "source": "seoul-culture"}


def all_rows():
    return Fake({"콘서트": [row(), GANGNAM_ROW, NO_COORD_ROW, OUT_ROW], "연극": [row("연극", "홍대 소극장", gu="마포구", title="마포 연극")]})


class CultureAllAreas(unittest.TestCase):
    def setUp(self):
        culture._cache.clear()

    def test_every_gu_and_auto(self):
        svc = ExternalService(env={"SEOUL_API_KEY": KEY})
        with mock.patch.object(culture, "_http_get", all_rows()):
            for area in (None, "all", ""):
                out = svc.events(area, [], now=NOW)
                self.assertEqual(out["area"], "all")
                got = {e["title"]: e["area"] for e in out["events"]}
                self.assertEqual(got, {"신년음악회": "jamsil", "강남 공연": "auto", "마포 연극": "mapo"})   # 좌표 없는 공연·서울 밖은 뺀다
        gn = next(e for e in out["events"] if e["area"] == "auto")
        self.assertEqual((gn["lat"], gn["lng"], gn["source"]), (37.4979, 127.0276, "seoul-culture"))
        self.assertIn(gn["id"], svc.kopis_events)                                   # 컨시어지·동선이 id 로 다시 찾는다

    def test_single_area_unchanged(self):
        svc = ExternalService(env={"SEOUL_API_KEY": KEY})
        with mock.patch.object(culture, "_http_get", all_rows()):
            out = svc.events("jamsil", [], now=NOW)
        self.assertEqual((out["area"], [e["title"] for e in out["events"]]), ("jamsil", ["신년음악회"]))

    def test_gu_table(self):
        self.assertEqual(len(culture.SEOUL_GU), 25)
        self.assertEqual([culture.area_of_gu(g) for g in ("송파구", "마포구", "영등포구", "강남구", "수원시", None)],
                         ["jamsil", "mapo", "yeouido", "auto", None, None])

    def test_api_without_area(self):
        env = Env()
        try:
            env.app.state.external = ExternalService(env={"SEOUL_API_KEY": KEY})
            with mock.patch.object(culture, "_http_get", all_rows()), mock.patch("server.external.now_kst", return_value=NOW):
                for q in ("", "?area=all"):
                    d = env.client.get(f"/api/external/events{q}").json()
                    self.assertIn("auto", {e["area"] for e in d["events"]}, q)
                    self.assertEqual(d["area"], "all")
                d = env.client.get("/api/external/events?area=mapo").json()
                self.assertEqual({e["area"] for e in d["events"]}, {"mapo"})
                self.assertEqual(env.client.get("/api/external/events?area=nowhere").status_code, 422)
            self.assertEqual(env.client.get("/api/events?area=all").status_code, 200)
            self.assertEqual(env.client.get("/api/events?area=nowhere").status_code, 422)
        finally:
            env.close()


class AnyVenueHelpers(unittest.TestCase):
    def test_prepare_fills_start_and_center_from_cached_event(self):
        ext = ExternalService(env={})
        ext.kopis_events[LIVE_EV["id"]] = LIVE_EV
        st = mock.Mock()
        st.store = {"events": []}
        r = anyvenue.prepare_plan(st, ext, {"area": "auto", "mode": "event", "event_id": LIVE_EV["id"]})
        self.assertEqual((r["mode"], r["event_id"], r["source_event_id"], r["start"]), ("daily", None, LIVE_EV["id"], LIVE_EV["end"]))
        self.assertEqual((r["center"]["lat"], r["start_point"]["name"]), (37.4979, "코엑스 아티움"))
        given = {"area": "auto", "mode": "event", "event_id": LIVE_EV["id"], "start": "2026-12-17T22:00:00+09:00", "center": {"lat": 37.5, "lng": 127.0}}
        r = anyvenue.prepare_plan(st, ext, given)
        self.assertEqual((r["start"], r["center"]["lat"]), ("2026-12-17T22:00:00+09:00", 37.5))   # 웹이 준 값이 우선
        for same in ({"mode": "daily", "event_id": "scl-x"}, {"mode": "event", "event_id": "demo-1215"}, {"mode": "event", "event_id": None}):
            self.assertEqual(anyvenue.prepare_plan(st, ext, dict(same)), same)

    def test_static_event_is_untouched_except_start(self):
        st = mock.Mock()
        st.store = {"events": [{"id": "ev-002", "end": "2026-12-12T21:00:00+09:00", "lat": 37.5, "lng": 127.07}]}
        r = anyvenue.prepare_plan(st, None, {"area": "jamsil", "mode": "event", "event_id": "ev-002"})
        self.assertEqual((r["mode"], r["event_id"], r["start"]), ("event", "ev-002", "2026-12-12T21:00:00+09:00"))


class PlanAndConcierge(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.env.engine._modules = None          # 실제 engine 패키지
        self.c = self.env.client
        anywhere.clear_cache()
        self._saved = (anywhere._http_get, anywhere._api_key, data.seoul_stations)
        anywhere._http_get = fake_http()
        anywhere._api_key = lambda: "test-key"
        # 테스트용 역 목록으로 만든 그래프와 시간표가 다음 테스트로 넘어가지 않게 한다.
        self.enterContext(mock.patch.object(subway_router, "_G", {}))
        self.enterContext(mock.patch.object(farhome, "_ST", {}))
        data.seoul_stations = lambda: list(STATIONS)
        self.env.app.state.external.kopis_events[LIVE_EV["id"]] = dict(LIVE_EV)

    def tearDown(self):
        anywhere._http_get, anywhere._api_key, data.seoul_stations = self._saved
        anywhere.clear_cache()
        self.env.close()

    def test_plan_event_auto_from_venue_at_event_end(self):
        self.c.post("/api/session", json={})
        for body in ({"area": "auto", "mode": "event", "event_id": LIVE_EV["id"], "party_size": 2},                      # 공연 id 만
                     {"area": "auto", "mode": "event", "event_id": LIVE_EV["id"], "party_size": 2, "center": GANGNAM,    # 웹이 center·start 를 줌
                      "start": LIVE_EV["end"]}):
            r = self.c.post("/api/plan?k=2", json=body)
            self.assertEqual(r.status_code, 200, r.text)
            d = r.json()
            self.assertTrue(d["request"]["area"].startswith("g_"))
            self.assertEqual((d["request"]["start"], d["request"]["source_event_id"]), (LIVE_EV["end"], LIVE_EV["id"]))
            p = d["packages"][0]
            self.assertEqual(p["analysis_scope"], "basic")
            self.assertEqual(p["stops"][0]["name"], "코엑스 아티움")                # 공연장에서 출발
            self.assertTrue(p["stops"][0]["depart"].startswith("2026-12-17T21:3"))  # 공연 끝나는 시각 이후

    def test_plan_core_area_live_event_becomes_daily_from_venue(self):
        ev = {**LIVE_EV, "id": "scl-jamsil-202612171930", "area": "jamsil", "venue_name": "롯데콘서트홀", "lat": 37.5137, "lng": 127.1044}
        self.env.app.state.external.kopis_events[ev["id"]] = ev
        r = self.c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "event", "event_id": ev["id"], "party_size": 2})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["request"]["mode"], r.json()["request"]["start"]), ("daily", ev["end"]))

    def test_plan_demo_event_flow_unchanged(self):
        r = self.c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "event", "event_id": "ev-002", "party_size": 2})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["request"]["mode"], r.json()["request"]["event_id"]), ("event", "ev-002"))

    def test_concierge_accepts_auto(self):
        body = {"messages": [{"role": "user", "content": "오늘 밤 계획을 같이 정해 줘"}], "area": "auto", "lang": "ko",
                "event_id": LIVE_EV["id"], "center": GANGNAM, "home": {"lat": 37.6542, "lng": 127.0568}, "home_name": "노원"}
        r = self.c.post("/api/concierge", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        cards = {c["type"]: c for c in r.json()["cards"]}
        self.assertEqual(cards["tonight"]["event"]["name"], "강남 공연")
        self.assertEqual(cards["tonight"]["event"]["end"], LIVE_EV["end"])
        self.assertIn("last_train", cards["tonight"])
        self.assertEqual(self.c.post("/api/concierge", json={**body, "area": "nowhere"}).status_code, 422)
        full = {**body, "messages": [{"role": "user", "content": "공연 끝나고 둘이서 3시간, 1인 5만원, 노원 귀가, 야경 보고 싶어"}]}
        r = self.c.post("/api/concierge", json=full)
        self.assertEqual(r.status_code, 200, r.text)
        pk = r.json().get("packages") or []
        self.assertTrue(pk, r.text[:400])
        self.assertEqual(pk[0]["analysis_scope"], "basic")


if __name__ == "__main__":
    unittest.main()
