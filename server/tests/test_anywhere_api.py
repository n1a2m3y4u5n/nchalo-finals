"""/api/plan area=auto(서울 어디서나, #226): 실제 엔진 + 가짜 카카오 응답."""
import unittest
from unittest import mock

from engine import anywhere, data, farhome, subway_router
from engine.tests.test_anywhere import STATIONS, fake_http
from server.tests.helpers import Env

GANGNAM = {"lat": 37.4979, "lng": 127.0276}


class TestPlanAnywhere(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.env.engine._modules = None          # 이 테스트만 실제 engine 패키지를 쓴다
        self.c = self.env.client
        anywhere.clear_cache()
        self._saved = (anywhere._http_get, anywhere._api_key, data.seoul_stations)
        anywhere._http_get = fake_http()
        anywhere._api_key = lambda: "test-key"
        # 역 목록을 바꿀 때는 그 목록으로 생성한 캐시도 같은 테스트 안에서만 쓴다.
        self.enterContext(mock.patch.object(subway_router, "_G", {}))
        self.enterContext(mock.patch.object(farhome, "_ST", {}))
        data.seoul_stations = lambda: list(STATIONS)

    def tearDown(self):
        anywhere._http_get, anywhere._api_key, data.seoul_stations = self._saved
        anywhere.clear_cache()
        self.env.close()

    def _plan(self, **kw):
        body = {"area": "auto", "mode": "daily", "start": "2026-12-15T19:00:00+09:00", "party_size": 2}
        body.update(kw)
        return self.c.post("/api/plan?k=2", json=body)

    def test_auto_center_outside_core(self):
        self.c.post("/api/session", json={})
        r = self._plan(center=GANGNAM)
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["request"]["area"].startswith("g_"))
        p = d["packages"][0]
        self.assertEqual(p["analysis_scope"], "basic")
        self.assertIn("last_train_known", p)
        self.assertTrue(all("approx" in lg for lg in p["legs"]))
        poi = [s for s in p["stops"] if s.get("role") == "poi"][0]
        self.assertFalse(poi.get("virtual"))                       # 카카오 상호 그대로(가상 이름으로 바꾸지 않음)
        self.assertEqual(poi["real_place"]["source"], "kakao")
        b = self.c.post("/api/bookings", json={"plan_id": d["plan_id"], "package_id": p["id"], "party_size": 2,
                                               "nickname": "테스트"})
        self.assertEqual(b.status_code, 201, b.text)               # 기본 모드 패키지도 예약 흐름을 탄다

    def test_replan_with_returned_temp_area(self):
        """응답 request 의 임시 지역(g_…)을 그대로 다시 보내도(인원·성별·취향 다시 계산) 같은 지역으로 계산한다."""
        self.c.post("/api/session", json={})
        first = self._plan(center=GANGNAM).json()["request"]
        self.assertTrue(first["area"].startswith("g_"))
        again = self.c.post("/api/plan?k=2", json={**first, "party_size": 3})
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["request"]["area"], first["area"])
        self.assertEqual(again.json()["request"]["party_size"], 3)
        no_center = {k: v for k, v in first.items() if k != "center"}
        self.assertEqual(self.c.post("/api/plan?k=2", json=no_center).status_code, 200)  # center 가 없어도 g_ id 에서 좌표를 되살린다

    def test_auto_place_query_and_core(self):
        r = self._plan(place_query="강남역")
        self.assertEqual(r.status_code, 200, r.text)
        r = self._plan(center={"lat": 37.5133, "lng": 127.1001})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["request"]["area"], "jamsil")
        self.assertEqual(r.json()["packages"][0]["analysis_scope"], "core")

    def test_core_keeps_selected_start_and_duration_after_ride_assignment(self):
        from engine import geo
        data.seoul_stations = self._saved[2]    # 합정역과 마곡은 저장소의 전체 노선으로 확인한다.
        origin = {"name": "합정역", "lat": 37.549575, "lng": 126.913992}
        start = "2026-12-18T22:00:00+09:00"
        for minutes in (30, 45, 90):
            r = self._plan(center=origin, start=start, duration_min=minutes,
                           home={"name": "마곡", "lat": 37.56, "lng": 126.825})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(r.json()["packages"])
            for package in r.json()["packages"]:
                visits = [s for s in package["stops"] if s["kind"] != "home"]
                self.assertLess(geo.dist_km(visits[0], origin), 0.001)
                self.assertTrue(any(s["kind"] == "alley" for s in visits))
                end = geo.parse_iso(visits[-1]["depart"])
                self.assertLessEqual(geo.minutes_between(geo.parse_iso(start), end), minutes)

    def test_clear_reasons(self):
        r = self._plan()
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["code"], "bad_center")
        anywhere._http_get = fake_http(count=0)
        r = self._plan(center={"lat": 37.6542, "lng": 127.0568})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["code"], "no_candidates")

    def test_analytics_still_core_only(self):
        self.assertEqual(self.c.post("/api/simulate", json={"area": "auto"}).status_code, 422)
        self.assertEqual(self.c.post("/api/simulate", json={"area": "g_37498_127028"}).status_code, 422)
        self.assertEqual(self.c.get("/api/alleys?area=auto").status_code, 422)


if __name__ == "__main__":
    unittest.main()
