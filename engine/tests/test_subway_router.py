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
        self.assertTrue(lines <= {"수도권 5호선", "수도권 9호선", "공항철도"}, lines)   # 공덕 → 공항철도 마곡나루도 실제 경로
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
                self.assertGreaterEqual(len(s["path"]), s["stations"] + 1)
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


class RealRoutes(unittest.TestCase):
    """카카오 대중교통 응답(2026-12-18)과 맞춰 본 경로(#495)."""

    def test_direction_is_terminal_not_next_station(self):
        d = subway_router.direction
        self.assertEqual(d("9호선", ["종합운동장", "봉은사", "여의도"]), "개화")
        self.assertEqual(d("9호선(급행)", ["종합운동장", "신논현", "마곡나루(서울식물원)"]), "개화")   # 급행: 이웃 아닌 역
        self.assertEqual(d("1호선(급행)", ["구일", "신도림", "창동"]), "소요산")
        self.assertEqual(d("1호선", ["녹천", "창동"]), "소요산")
        self.assertEqual(d("1호선", ["신길", "영등포", "신도림", "구로", "구일"]), "인천")
        self.assertEqual(d("4호선", ["혜화", "한성대입구(삼선교)", "성신여대입구(돈암)"]), "진접")
        self.assertEqual(d("5호선", ["여의나루", "마포"]), "하남검단산")
        self.assertEqual(d("2호선", ["홍대입구", "합정"]), "합정")                                  # 고리: 다음 역
        self.assertEqual(d("2호선", ["왕십리", "상왕십리", "신당"]), "상왕십리")

    def test_line2_branch_needs_transfer(self):
        """2호선 신정지선(까치산)·성수지선은 본선과 따로 다닌다."""
        res = subway_router.route((37.5153, 127.0730), (37.5413, 126.8467))      # 종합운동장 → 까치산 근처
        r = rides(res)
        if any(x[2] == "까치산" for x in r):
            self.assertIn(("수도권 2호선(신정지선)", "신도림", "까치산"), r)

    def test_eungam_loop_only_runs_forward(self):
        co = subway_router.graph()["coords"]
        for start, end, stops in [("응암", "구산", 5), ("역촌", "새절", 6), ("구산", "응암", 1)]:
            with self.subTest(start=start, end=end):
                p = subway_router.route(co[start], co[end])["paths"][0]
                self.assertEqual(p["subway_transfers"], 0)
                s = p["sections"][1]
                self.assertEqual((s["start"], s["end"], s["stations"]), (start, end, stops))

    def test_switching_branches_requires_transfer(self):
        co = subway_router.graph()["coords"]
        for line, a, junction, b in [("수도권 1호선", "구일", "구로", "독산"),
                                     ("수도권 1호선", "광명", "금천구청", "석수"),
                                     ("수도권 5호선", "굽은다리", "강동", "올림픽공원")]:
            for start, end in [(a, b), (b, a)]:
                with self.subTest(start=start, end=end):
                    res = subway_router.route(co[start], co[end])
                    self.assertEqual(rides(res), [(line, start, junction), (line, junction, end)])
                    p = res["paths"][0]
                    self.assertEqual(p["subway_transfers"], 1)
                    self.assertEqual(p["sections"][2]["minutes"], subway_router.TRANSFER_WALK_MIN)
                    self.assertEqual(p["total_min"], round(sum(s["minutes"] for s in p["sections"])
                                                            + subway_router.TRANSFER_WAIT_MIN))
        res = subway_router.route(co["홍대입구"], co["서울"])
        self.assertIn([("경의중앙선", "홍대입구", "가좌"), ("경의중앙선", "가좌", "서울")],
                      [rides(res, i) for i in range(len(res["paths"]))])

    def test_through_trains_and_junction_stops_stay_direct(self):
        co = subway_router.graph()["coords"]
        for a, b in [("천호", "올림픽공원"), ("굽은다리", "천호"), ("강동", "올림픽공원"),
                     ("구일", "영등포"), ("독산", "영등포"), ("광명", "금천구청"), ("화전", "서울")]:
            with self.subTest(a=a, b=b):
                p = subway_router.route(co[a], co[b])["paths"][0]
                self.assertEqual((p["first"], p["last"], p["subway_transfers"]), (a, b, 0))

    def test_jayang_renamed(self):
        g = subway_router.graph()
        self.assertIn("자양", g["lines"])
        self.assertIn("석남", g["lines"])

    def test_times_match_kakao_regular_trains(self):
        """일반열차 구간 시간(카카오): 2호선 홍대입구→강남 17정거장 39.5분, 9호선 종합운동장→마곡나루 25정거장 56.7분."""
        res = subway_router.route((37.5547, 126.9217), (37.4979, 127.0276))
        s = next(x for x in res["paths"][0]["sections"] if x["mode"] == "subway")
        self.assertEqual((s["start"], s["end"], s["stations"]), ("홍대입구", "강남", 17))
        self.assertAlmostEqual(s["minutes"], 39.5, delta=4)
        self.assertEqual(s["direction"], "합정")

    def test_alternatives_are_other_lines_not_long_walks(self):
        """블루스퀘어→정자: 6→3→신분당 다음 대안이 '미금에서 내려 30분 걷기'가 아니라 다른 노선."""
        res = subway_router.route((37.5408, 127.0020), (37.3670, 127.1080))
        self.assertEqual([x[0] for x in rides(res)], ["수도권 6호선", "수도권 3호선", "신분당선"])
        for p in res["paths"]:
            self.assertLessEqual(p["sections"][-1]["minutes"], 15)
            self.assertLessEqual(p["sections"][0]["minutes"], 15)
        self.assertGreater(len(res["paths"]), 1)
