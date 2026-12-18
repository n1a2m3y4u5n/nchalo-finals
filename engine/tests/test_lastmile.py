"""집 문 앞까지(#375): 내린 역 → 집 마지막 구간. 600m 면 도보, 3km 면 택시 근사로 바꾸고 도착 시각을 문 앞으로."""
import unittest

from engine import geo, lastmile

JAMSIL = (37.5133, 127.1001)          # 잠실역


def north(km):
    return (JAMSIL[0] + km / 111.0, JAMSIL[1])


def pkg(home, real=True):
    sections = [{"mode": "walk", "minutes": 4.0},
                {"mode": "subway", "minutes": 20.0, "line": "2호선", "start": "강남", "end": "잠실",
                 "path": [[37.4979, 127.0276], [JAMSIL[0], JAMSIL[1]]]},
                {"mode": "walk", "minutes": 9.0}]
    hp = {"mode": "subway", "station": "강남", "last_train": "00:30", "leave_by": "2026-12-18T23:50:00+09:00",
          "route": {"approx": False, "sections": sections} if real else {"approx": True, "sections": None}}
    stops = [{"kind": "alley", "lat": 37.4979, "lng": 127.0276, "depart": "2026-12-18T23:00:00+09:00"},
             {"kind": "home", "lat": home[0], "lng": home[1], "arrive": "2026-12-18T23:40:00+09:00",
              "depart": "2026-12-18T23:40:00+09:00"}]
    return {"stops": stops, "legs": [{"from": 1, "to": 2, "mode": "subway", "minutes": 40.0}], "home_plan": hp}


def q(home):
    return {"home": {"lat": home[0], "lng": home[1], "name": "우리 집"}, "home_name": "우리 집", "lang": "ko"}


class LastMile(unittest.TestCase):
    def test_600m_walk_keeps_route(self):
        h = north(0.6)
        p = lastmile.apply(pkg(h), q(h))
        lm = p["home_plan"]["last_mile"]
        self.assertEqual(lm["mode"], "walk")
        self.assertEqual(lm["from"], "잠실역")
        self.assertLess(lm["distance_km"], 1.2)
        self.assertEqual(p["stops"][-1]["arrive"], "2026-12-18T23:40:00+09:00")
        self.assertEqual(p["home_plan"]["route"]["sections"][-1]["mode"], "walk")

    def test_3km_becomes_taxi_and_door_arrival(self):
        h = north(3.0)
        p = lastmile.apply(pkg(h), q(h))
        hp = p["home_plan"]
        lm = hp["last_mile"]
        self.assertEqual(lm["mode"], "taxi")
        self.assertGreater(lm["fare_won"], 0)
        self.assertIn("심야버스", lm["note"])
        last = hp["route"]["sections"][-1]
        self.assertEqual(last["mode"], "taxi")
        self.assertEqual(last["path"][-1], [round(h[0], 5), round(h[1], 5)])
        door = geo.parse_iso(p["stops"][-1]["arrive"])
        self.assertAlmostEqual(geo.minutes_between(geo.parse_iso("2026-12-18T23:40:00+09:00"), door),
                               lm["minutes"] - 9.0, delta=0.6)
        self.assertEqual(hp["leave_by"], "2026-12-18T23:50:00+09:00")   # 막차 마감은 기차 기준 그대로

    def test_approx_route_uses_nearest_station(self):
        h = north(3.0)
        orig = lastmile._nearest_station
        lastmile._nearest_station = lambda home: {"name": "잠실", "lat": JAMSIL[0], "lng": JAMSIL[1]}
        try:
            p = lastmile.apply(pkg(h, real=False), q(h))
        finally:
            lastmile._nearest_station = orig
        lm = p["home_plan"]["last_mile"]
        self.assertEqual(lm["from"], "잠실역")
        self.assertEqual(lm["mode"], "taxi")
        self.assertTrue(lm["approx"])
        self.assertGreaterEqual(geo.parse_iso(p["stops"][-1]["arrive"]), geo.parse_iso("2026-12-18T23:40:00+09:00"))

    def test_real_station_data_near_home_walks(self):
        h = north(0.6)
        p = lastmile.apply(pkg(h, real=False), q(h))
        self.assertEqual(p["home_plan"]["last_mile"]["mode"], "walk")
        self.assertTrue(p["home_plan"]["last_mile"]["approx"])

    def test_skips_terminal_and_non_subway(self):
        h = north(3.0)
        p = pkg(h)
        p["home_plan"]["mode"] = "taxi_solo"
        self.assertNotIn("last_mile", lastmile.apply(p, q(h))["home_plan"])
        p = pkg(h)                                       # 지방 집(#406): 도착 역(부산역) → 집
        lm = lastmile.apply(p, dict(q(h), home_final={"lat": 35.1, "lng": 129.0}))["home_plan"]["last_mile"]
        self.assertEqual(lm["from"], "부산역")


if __name__ == "__main__":
    unittest.main()
