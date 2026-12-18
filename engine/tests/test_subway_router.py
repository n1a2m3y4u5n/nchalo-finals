"""자체 지하철 라우터(#324): 네트워크 없이 역 그래프로 귀가 경로를 낸다."""
import unittest

from engine import alley_score, live_transit, router, subway_router, transit_route
from engine.tests.test_live_transit import HOME, _event
from engine.tests.test_transit_route import bang_i_magok

KSPO = (37.5194, 127.1273)
MAGOK = (37.5602, 126.8254)
BUPYEONG = (37.4895, 126.7245)


def rides(res, i=0):
    return [(s["lines"][0], s["start"], s["end"]) for s in res["paths"][i]["sections"] if s["mode"] == "subway"]


class Graph(unittest.TestCase):
    def test_coverage_all_lines_have_coords(self):
        c = subway_router.coverage()
        self.assertEqual(c["missing"], [])
        for n in range(1, 10):
            self.assertGreater(c["lines"][f"수도권 {n}호선"], 20)
        for ln in ("경의중앙선", "공항철도", "수인분당선", "신분당선", "우이신설선"):
            self.assertGreater(c["lines"][ln], 5)

    def test_suwon_city_hall_is_routable(self):
        """수원(1호선·수인분당선)까지 이어져야 수원 집이 근사로 떨어지지 않는다(#433)."""
        res = subway_router.route((37.5133, 127.1028), (37.2636, 127.0286))      # 잠실 → 수원시청
        self.assertIsNotNone(res)
        self.assertEqual(rides(res)[-1][0], "수인분당선")
        self.assertEqual(rides(res)[-1][2], "수원시청")
        self.assertLess(res["paths"][0]["total_min"], 110)
        res = subway_router.route((37.5133, 127.1028), (37.2661, 127.0001))      # 잠실 → 수원역
        self.assertIsNotNone(res)

    def test_olympic_park_to_magok_uses_5_or_9(self):
        res = subway_router.route((37.5088, 127.1263), MAGOK)        # 방이역 앞
        lines = {r[0] for p in range(len(res["paths"])) for r in rides(res, p)}
        self.assertTrue(lines <= {"수도권 5호선", "수도권 9호선"}, lines)
        self.assertEqual(res["paths"][0]["source"], "local")

    def test_sports_complex_to_hongdae_line2(self):
        res = subway_router.route((37.5112, 127.0736), (37.5571, 126.9245))
        self.assertEqual(rides(res), [("수도권 2호선", "종합운동장", "홍대입구")])
        self.assertEqual(res["paths"][0]["subway_transfers"], 0)

    def test_kspo_to_bupyeong_line1(self):
        res = subway_router.route(KSPO, BUPYEONG)
        self.assertEqual(rides(res)[-1][0], "수도권 1호선")
        self.assertEqual(rides(res)[-1][2], "부평")

    def test_section_shape_matches_odsay_parse(self):
        p = subway_router.route(KSPO, MAGOK)["paths"][0]
        self.assertEqual(p["sections"][0]["mode"], "walk")
        self.assertEqual(p["sections"][-1]["mode"], "walk")
        for s in p["sections"]:
            if s["mode"] == "subway":
                self.assertEqual(len(s["path"]), s["stations"] + 1)
                self.assertTrue(all(len(x) == 2 for x in s["path"]))
        self.assertGreaterEqual(p["fare_won"], subway_router.BASE_FARE)
        self.assertEqual(p["subway_transfers"], sum(1 for s in p["sections"] if s["mode"] == "subway") - 1)

    def test_no_station_near_home_or_walkable(self):
        self.assertIsNone(subway_router.route(KSPO, (37.2, 127.6)))        # 역 없는 곳
        self.assertIsNone(subway_router.route(KSPO, (37.5200, 127.1280)))  # 걸어갈 거리

    def test_fare(self):
        self.assertEqual(subway_router.fare(8), 1550)
        self.assertEqual(subway_router.fare(12), 1650)
        self.assertEqual(subway_router.fare(55), 1550 + 800 + 100)


class FallbackOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        live_transit.set_fetcher()

    def tearDown(self):
        transit_route.set_fetcher()
        transit_route.set_local(False)

    def plan(self, fetch, local=True, k=1):
        transit_route.set_fetcher(fetch)
        transit_route.set_local(local)
        return router.plan_packages(self.req, k=k)

    def test_odsay_first(self):
        p = self.plan(lambda o, d, dep: bang_i_magok())[0]
        self.assertEqual(p["home_plan"]["route"]["source"], "odsay")

    def test_blocked_odsay_falls_to_local(self):
        calls = []

        def blocked(o, d, dep):
            calls.append(o)
            return None                                    # server.transit_route.search: 막힘 → 바로 None
        p = self.plan(blocked, k=3)[0]
        r = p["home_plan"]["route"]
        self.assertEqual((r["source"], r["approx"]), ("local", False))
        self.assertTrue(any(s["mode"] == "subway" and len(s["path"]) >= 2 for s in r["sections"]))
        self.assertLessEqual(len(calls), 1)                # 한 plan 에 ODsay 1번
        self.assertIn("binding", p["home_plan"])           # 환승 사슬 막차(#318)도 자체 구간으로
        self.assertEqual(p["legs"][-1]["source"], "local")

    def test_no_key_uses_local(self):
        p = self.plan(None)[0]
        self.assertEqual(p["home_plan"]["route"]["source"], "local")

    def test_local_off_and_no_key_unchanged(self):
        p = self.plan(None, local=False)[0]
        self.assertNotIn("route", p["home_plan"])

    def test_local_fails_marks_approx(self):
        transit_route.set_fetcher(lambda o, d, dep: None)
        transit_route._local = lambda o, d, dep: None
        try:
            p = router.plan_packages(self.req, k=1)[0]
        finally:
            transit_route.set_local(False)
        self.assertEqual(p["home_plan"]["route"], {"source": "approx", "approx": True, "sections": None})


if __name__ == "__main__":
    unittest.main()
