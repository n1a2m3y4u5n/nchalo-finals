"""#406: home_plan.car(자차 비교), 버스만 있는 귀가 경로, 문 앞 구간(역 자료 밖·지방 집). 네트워크 없음."""
import unittest

from engine import carplan, homecar, lastmile, transit_route
from engine.tests.test_lastmile import pkg as lm_pkg

SUWON = (37.2636, 127.0286)
BUSAN = (35.1798, 129.0750)


def _pkg(home):
    p = lm_pkg(home, real=False)
    p["stops"][0]["name"] = "가게"
    return p


class Car(unittest.TestCase):
    def setUp(self):
        self._saved = carplan._directions
        carplan.set_fetchers(None, None)
        homecar._memo.clear()

    def tearDown(self):
        carplan._directions = self._saved

    def test_estimate_fields(self):
        p = homecar.apply(_pkg(SUWON), {"home": {"lat": SUWON[0], "lng": SUWON[1]}})
        c = p["home_plan"]["car"]
        for k in ("minutes", "distance_km", "toll_won", "fuel_won", "source", "geometry"):
            self.assertIn(k, c)
        self.assertEqual(c["source"], "estimate")
        self.assertGreater(c["fuel_won"], 0)

    def test_long_haul_highway_and_toll(self):
        p = homecar.apply(_pkg(SUWON), {"home": {"lat": 37.5, "lng": 127.0},
                                        "home_final": {"lat": BUSAN[0], "lng": BUSAN[1]}})
        c = p["home_plan"]["car"]
        self.assertLess(c["minutes"], 8 * 60)
        self.assertTrue(c["toll_approx"])
        self.assertGreater(c["toll_won"], 0)

    def test_kakao_once_per_pair(self):
        calls = []
        carplan.set_fetchers(lambda a, b: calls.append(1) or {"distance_m": 30000, "duration_s": 2400,
                                                               "toll_won": 1000}, None)
        for _ in range(3):
            p = homecar.apply(_pkg(SUWON), {"home": {"lat": SUWON[0], "lng": SUWON[1]}})
        self.assertEqual(len(calls), 1)
        self.assertEqual(p["home_plan"]["car"]["source"], "kakao")
        self.assertEqual(p["home_plan"]["car"]["minutes"], 40)


class LastMile406(unittest.TestCase):
    def test_suwon_approx_uses_hub(self):
        p = lastmile.apply(_pkg(SUWON), {"home": {"lat": SUWON[0], "lng": SUWON[1]}})
        lm = p["home_plan"]["last_mile"]
        self.assertIsNotNone(lm)
        self.assertEqual(lm["from"], "수원시청역")
        self.assertEqual(len(lm["geometry"]), 2)

    def test_intercity_from_arrival_station(self):
        q = {"home": {"lat": 37.5547, "lng": 126.9707}, "home_final": {"lat": BUSAN[0], "lng": BUSAN[1]},
             "intercity": {"kind": "KTX"}}
        p = lastmile.apply(_pkg((37.5547, 126.9707)), q)
        lm = p["home_plan"]["last_mile"]
        self.assertEqual(lm["from"], "부산역")
        self.assertEqual(lm["mode"], "taxi")


class BusOnly(unittest.TestCase):
    def test_bus_only_path_is_picked_with_bus_no(self):
        from engine import geo
        res = {"paths": [{"total_min": 60, "fare_won": 2800, "sections": [
            {"mode": "walk", "minutes": 3},
            {"mode": "bus", "minutes": 50, "lines": ["3000"], "start": "A", "end": "수원시청",
             "path": [[37.51, 127.1], [37.2636, 127.0286]]},
            {"mode": "walk", "minutes": 4}]}]}
        got = transit_route.pick_home_path(res, "jamsil", geo.parse_iso("2026-12-18T22:00:00+09:00"), SUWON)
        self.assertIsNotNone(got)
        secs = transit_route.route_sections(got[0])
        self.assertEqual(secs[1]["bus_no"], "3000")


if __name__ == "__main__":
    unittest.main()
