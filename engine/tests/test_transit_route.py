"""ODsay 대중교통 경로(#258): 가짜 길찾기 함수로 네트워크 없이 검사한다."""
import unittest

from engine import alley_score, live_transit, router, transit_route
from engine.tests.test_live_transit import HOME, _event


def bang_i_magok(walk1=5.0, fare=1550):
    """방이 → 마곡: 5호선 방이→올림픽공원, 9호선 올림픽공원→마곡나루 (서버 parse 결과 형식)."""
    return {"paths": [
        {"total_min": 71.0, "fare_won": 1650, "sections": [
            {"mode": "walk", "minutes": 3.0}, {"mode": "bus", "minutes": 60.0, "lines": ["3216"], "start": "A",
                                               "end": "B", "stations": 30, "path": [[37.5, 127.1]]},
            {"mode": "walk", "minutes": 8.0}]},
        {"total_min": 58.0, "fare_won": fare, "sections": [
            {"mode": "walk", "minutes": walk1},
            {"mode": "subway", "minutes": 2.0, "lines": ["수도권 5호선"], "start": "방이", "end": "올림픽공원",
             "stations": 1, "path": [[37.5089, 127.1261], [37.5162, 127.1309]]},
            {"mode": "walk", "minutes": 3.0},
            {"mode": "subway", "minutes": 44.0, "lines": ["수도권 9호선(급행)"], "start": "올림픽공원",
             "end": "마곡나루", "stations": 14, "path": [[37.5162, 127.1309], [37.5667, 126.8272]]},
            {"mode": "walk", "minutes": 4.0}]}]}


class OdsayHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        live_transit.set_fetcher()
        transit_route.set_fetcher()
        cls.base = router.plan_packages(cls.req, k=1)[0]

    def tearDown(self):
        transit_route.set_fetcher()

    def plan(self, fn, k=1):
        calls = []

        def f(o, d, dep):
            calls.append((o, d, dep))
            return fn(o, d, dep)
        transit_route.set_fetcher(f)
        return router.plan_packages(self.req, k=k), calls

    def test_no_fetcher_unchanged(self):
        lg = self.base["legs"][-1]
        self.assertEqual(lg["mode"], "subway")
        self.assertNotIn("routed", lg)
        self.assertNotIn("route", self.base["home_plan"])

    def test_transfer_path_fills_time_fare_transfers(self):
        pk, calls = self.plan(lambda o, d, dep: bang_i_magok())
        p = pk[0]
        lg = p["legs"][-1]
        self.assertTrue(lg["routed"])
        self.assertEqual((lg["source"], lg["approx"]), ("odsay", False))
        self.assertEqual(lg["transfer_text"], "5호선 → 9호선(급행) 환승 1회")
        self.assertEqual((lg["transfers"], lg["fare_won"], lg["route_minutes"]), (1, 1550, 58.0))
        self.assertEqual(lg["minutes"], 58.0 + live_transit.ASSUMED_WAIT_MIN)
        self.assertEqual((lg["station"], lg["walk_min"]), ("방이", 5.0))
        self.assertEqual([s["mode"] for s in lg["segments"]], ["walk", "subway", "walk", "subway", "walk"])
        self.assertEqual(lg["path"][0], [p["stops"][-2]["lat"], p["stops"][-2]["lng"]])
        self.assertGreaterEqual(len(lg["path"]), 6)
        hp = p["home_plan"]["route"]
        self.assertTrue(hp["last_train_checked"])
        subway_item = [b for b in p["price"]["breakdown"] if b["name"].startswith("귀가 지하철")][0]
        self.assertEqual(subway_item["list"], 1550)
        self.assertTrue(any("5호선 → 9호선" in x for x in p["explain"]))
        self.assertEqual(len(calls), 1)

    def test_route_sections_for_move_screen(self):
        """#296: 이동 화면이 노선색으로 그릴 구간이 home_plan.route.sections 로 예약까지 간다."""
        pk, _ = self.plan(lambda o, d, dep: bang_i_magok())
        r = pk[0]["home_plan"]["route"]
        self.assertFalse(r["approx"])
        secs = r["sections"]
        self.assertEqual([s["mode"] for s in secs], ["walk", "subway", "walk", "subway", "walk"])
        self.assertEqual([s.get("line") for s in secs if s["mode"] != "walk"], ["5호선", "9호선(급행)"])
        self.assertEqual((secs[1]["start"], secs[1]["end"], secs[1]["stations"]), ("방이", "올림픽공원", 1))
        self.assertGreaterEqual(len(secs[1]["path"]), 2)
        self.assertAlmostEqual(secs[1]["path"][0][0], 37.5089, delta=0.004)
        self.assertAlmostEqual(secs[1]["path"][-1][0], 37.5162, delta=0.004)
        self.assertNotIn("path", secs[0])

    def test_failed_route_marks_approx(self):
        pk, _ = self.plan(lambda o, d, dep: None)
        r = pk[0]["home_plan"]["route"]
        self.assertEqual((r["approx"], r["sections"]), (True, None))

    def test_board_after_last_train_falls_back_to_bus(self):
        pk, _ = self.plan(lambda o, d, dep: bang_i_magok(walk1=600.0))
        r = pk[0]["home_plan"]["route"]                    # 막차 뒤 지하철 경로는 버리고 버스만 경로를 쓴다(#406)
        self.assertFalse(r["approx"])
        self.assertIn("bus", [s["mode"] for s in r["sections"]])
        self.assertNotIn("subway", [s["mode"] for s in r["sections"]])
        self.assertEqual(r["board_station"], "A")

    def test_error_falls_back(self):
        def boom(o, d, dep):
            raise RuntimeError("x")
        for fn in (lambda o, d, dep: None, boom):
            pk, _ = self.plan(fn)
            lg = pk[0]["legs"][-1]
            self.assertNotIn("routed", lg)
            self.assertEqual(lg["minutes"], self.base["legs"][-1]["minutes"])

    def test_budget_and_memo(self):
        pk, calls = self.plan(lambda o, d, dep: None, k=3)
        self.assertLessEqual(len(calls), transit_route.CALL_BUDGET)
        self.assertEqual(len(set((c[0], c[1]) for c in calls)), len(calls))


class Pick(unittest.TestCase):
    def test_bus_stop_named_after_station_has_no_subway_cutoff(self):
        res = bang_i_magok()
        res["paths"][0]["sections"][1].update(start="잠실역", lines=["N13"])
        t = router.geo.parse_iso("2026-12-19T01:15:00+09:00")
        p, meta = transit_route.pick_home_path(res, "jamsil", t, None)
        self.assertEqual(p["sections"][1]["mode"], "bus")
        self.assertIsNone(meta["station"])
        self.assertIsNone(meta["last_train"])

    def test_missed_transfer_after_midnight_is_excluded_but_tight_one_is_kept(self):
        co = transit_route.subway_router.graph()["coords"]
        path = transit_route.subway_router.route(co["종합운동장"], co["목동"])["paths"][0]
        res = {"paths": [path, bang_i_magok()["paths"][0]]}
        for departure, expected in [("2026-12-18T23:45:00+09:00", "subway"), ("2026-12-19T00:26:00+09:00", "bus")]:
            with self.subTest(departure=departure):
                t = router.geo.parse_iso(departure)
                p, meta = transit_route.pick_home_path(res, "jamsil", t, co["목동"])
                self.assertEqual(p["sections"][1]["mode"], expected)
                if expected == "subway":
                    self.assertFalse(meta["binding"]["feasible"])

    def test_estimated_transfer_cutoff_is_only_a_warning(self):
        co = transit_route.subway_router.graph()["coords"]
        path = transit_route.subway_router.route(co["종합운동장"], co["정자"])["paths"][0]
        t = router.geo.parse_iso("2026-12-19T00:05:00+09:00")
        _, meta = transit_route.pick_home_path({"paths": [path]}, "jamsil", t, co["정자"])
        self.assertTrue(meta["binding"]["estimated"])
        self.assertFalse(meta["binding"]["feasible"])

    def test_bus_only_paths_used_last_and_names(self):
        self.assertEqual(transit_route.transfer_text([{"mode": "bus", "lines": ["3216"]}]), "3216번 한 번에")
        res = {"paths": [bang_i_magok()["paths"][0]]}
        self.assertIsNotNone(transit_route.pick_home_path(res, "jamsil", router.geo.parse_iso("2026-12-18T22:00:00+09:00"),
                                                       None))

    def test_bus_leg_routed_and_next_stop_shifted(self):
        st = [{"lat": 37.5, "lng": 127.0, "arrive": "2026-12-18T20:00:00+09:00", "depart": "2026-12-18T20:30:00+09:00"},
              {"lat": 37.52, "lng": 127.05, "arrive": "2026-12-18T20:50:00+09:00", "depart": "2026-12-18T21:00:00+09:00"},
              {"lat": 37.53, "lng": 127.06, "arrive": "2026-12-18T21:10:00+09:00", "depart": "2026-12-18T21:40:00+09:00"}]
        pkg = {"area": "jamsil", "stops": st, "legs": [{"from": 1, "to": 2, "mode": "bus", "minutes": 20.0,
                                                        "distance_km": 5.0}]}
        res = {"paths": [{"total_min": 33.0, "fare_won": 1500, "sections": [
            {"mode": "walk", "minutes": 4.0},
            {"mode": "bus", "minutes": 25.0, "lines": ["341"], "start": "A", "end": "B", "stations": 9,
             "path": [[37.501, 127.001], [37.519, 127.049]]}, {"mode": "walk", "minutes": 4.0}]}]}
        transit_route.set_fetcher(lambda o, d, dep: res)
        try:
            transit_route.apply([pkg], {"raw": {}})
        finally:
            transit_route.set_fetcher()
        lg = pkg["legs"][0]
        self.assertEqual((lg["minutes"], lg["transfer_text"], lg["approx"]), (38.0, "341번 한 번에", False))
        self.assertEqual(st[1]["arrive"], "2026-12-18T21:08:00+09:00")     # 20:30 + 38분 → 출발 21:00 넘음
        self.assertEqual((st[1]["depart"], st[2]["arrive"]), ("2026-12-18T21:08:00+09:00", "2026-12-18T21:18:00+09:00"))


if __name__ == "__main__":
    unittest.main()
