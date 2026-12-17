"""도보 30분 초과 구간에 대중교통 제안(hooks_walknet.transit_hint, POST /api/route 의 선택 필드 transit)."""
import unittest

from engine import data, geo, hooks_walknet

OLYMPIC = {"lat": 37.519408, "lng": 127.122411}   # 올림픽공원(시연 행사 거점)
FAR = {"lat": 37.4980, "lng": 127.0600}           # 삼성·선릉 쪽, 걸어서 한 시간 넘는 거리
NEAR = {"lat": 37.5128, "lng": 127.1195}


class TestTransitThreshold(unittest.TestCase):
    def test_30_min_or_less_has_no_hint(self):
        for m in (0, 5, 29.9, 30, 30.0):
            self.assertIsNone(hooks_walknet.transit_hint("jamsil", OLYMPIC, FAR, m), m)

    def test_over_30_has_hint_with_estimate_flag(self):
        t = hooks_walknet.transit_hint("jamsil", OLYMPIC, FAR, 86.0)
        self.assertIsNotNone(t)
        self.assertTrue(t["recommended"])
        self.assertTrue(t["estimated"])
        self.assertEqual(t["threshold_min"], 30)
        self.assertEqual(t["walk_min"], 86)
        self.assertLess(t["minutes"], 86)
        self.assertGreater(t["minutes"], 0)

    def test_31_boundary(self):
        t = hooks_walknet.transit_hint("jamsil", OLYMPIC, FAR, 30.1)
        # 30.1분이면 제안하되, 대중교통 추정이 더 길면 제안하지 않는다(걷는 편이 낫다)
        if t is not None:
            self.assertLess(t["minutes"], 30.1)

    def test_stations_come_from_repo_data(self):
        t = hooks_walknet.transit_hint("jamsil", OLYMPIC, FAR, 86.0)
        names = {s.get("name") for s in data.subway()}
        if t["from_station"] is not None:
            self.assertIn(t["from_station"]["name"], names)
            self.assertIn(t["to_station"]["name"], names)
            self.assertNotEqual(t["from_station"]["name"], t["to_station"]["name"])
            for k in ("from_station", "to_station"):
                self.assertLessEqual(geo.dist_km(OLYMPIC if k == "from_station" else FAR, t[k]),
                                     hooks_walknet.TRANSIT_STATION_KM + 1e-6)
        else:
            self.assertIn("버스", t["basis"])

    def test_no_station_falls_back_to_bus_estimate_without_names(self):
        sea = {"lat": 37.0, "lng": 126.0}
        sea2 = {"lat": 37.3, "lng": 126.3}
        t = hooks_walknet.transit_hint("jamsil", sea, sea2, 400.0)
        self.assertIsNone(t["from_station"])
        self.assertIsNone(t["to_station"])
        self.assertTrue(t["estimated"])

    def test_route_adds_transit_only_over_threshold(self):
        long = hooks_walknet.route({"area": "jamsil", "a": OLYMPIC, "b": FAR})
        self.assertGreater(long["minutes"], 30)
        self.assertIn("transit", long)
        self.assertIn("line", long)                       # 기존 필드는 그대로
        short = hooks_walknet.route({"area": "jamsil", "a": OLYMPIC, "b": NEAR})
        self.assertLessEqual(short["minutes"], 30)
        self.assertNotIn("transit", short)

    def test_run_mode_never_gets_transit(self):
        r = hooks_walknet.route({"area": "jamsil", "a": OLYMPIC, "b": FAR, "mode": "run"})
        self.assertNotIn("transit", r)


if __name__ == "__main__":
    unittest.main()
