"""실시간 지하철 도착(#233): 가짜 도착정보·시계로 네트워크 없이 결정적으로 검사한다."""
import unittest

from engine import alley_score, data, geo, live_transit, router

HOME = {"lat": 37.56, "lng": 126.825}


def _event():
    evs = [e for e in data.events("jamsil") if (e.get("expected_attendance") or 0) >= 5000
           and geo.parse_iso(e["end"]).hour >= 19]
    return sorted(evs, key=lambda e: (e["start"], e["id"]))[0]


class LiveSubway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        live_transit.set_fetcher()
        cls.base = router.plan_packages(cls.req, k=1)[0]
        cls.leg = cls.base["legs"][-1]
        assert cls.leg["mode"] == "subway", cls.leg
        cls.dep = geo.parse_iso(cls.base["stops"][-2]["depart"])
        cls.walk_s = cls.leg["walk_min"] * 60

    def tearDown(self):
        live_transit.set_fetcher()

    def plan(self, fn, clock):
        live_transit.set_fetcher(fn, clock=lambda: clock)
        return router.plan_packages(self.req, k=1)[0]

    def test_no_fetcher_unchanged(self):
        self.assertNotIn("live", self.leg)

    def test_live_wait_replaces_assumed(self):
        feed = {"fallback": False, "trains": [
            {"line": "2호선", "destination": None, "seconds": int(self.walk_s) - 60, "is_last_train": False},
            {"line": "2호선", "destination": None, "seconds": int(self.walk_s) + 240, "is_last_train": False}]}
        p = self.plan(lambda st: feed, self.dep)
        lg = p["legs"][-1]
        self.assertTrue(lg["live"])
        self.assertEqual(lg["wait_min"], 4.0)
        self.assertAlmostEqual(lg["minutes"], round(self.leg["minutes"] - live_transit.ASSUMED_WAIT_MIN + 4.0, 1), 1)
        self.assertEqual([t["arrive_in_s"] for t in lg["next_trains"]],
                         [int(self.walk_s) - 60, int(self.walk_s) + 240])
        self.assertEqual(set(lg["next_trains"][0]), {"line", "dest", "arrive_in_s"})
        self.assertTrue(p["home_plan"]["live"])
        self.assertEqual(p["stops"][-1]["arrive"],
                         geo.iso(geo.parse_iso(p["stops"][-2]["depart"]) + __import__("datetime").timedelta(
                             minutes=lg["minutes"])))

    def test_future_plan_keeps_timetable(self):
        p = self.plan(lambda st: self.fail("부르면 안 됨"), self.dep - __import__("datetime").timedelta(hours=2))
        lg = p["legs"][-1]
        self.assertFalse(lg["live"])
        self.assertEqual(lg["minutes"], self.leg["minutes"])

    def test_last_train_gone_switches_to_taxi(self):
        gone = {"fallback": False, "trains": [{"line": "2호선", "destination": None, "seconds": 30,
                                               "is_last_train": True}]}
        p = self.plan(lambda st: gone, self.dep)
        hp = p["home_plan"]
        self.assertEqual((hp["mode"], hp["switched_from"]), ("taxi_solo", "subway"))
        self.assertIn("막차가 이미 떠났어요", hp["switch_reason"])
        self.assertEqual(p["legs"][-1]["mode"], "taxi")
        self.assertTrue(p["after_last_train"])
        names = [b["name"] for b in p["price"]["breakdown"]]
        self.assertIn("귀가 택시", names)
        self.assertFalse(any(n.startswith("귀가 지하철") for n in names))

    def test_gone_prefers_other_station_with_real_train(self):
        primary = self.leg["station"]
        ok = {"fallback": False, "trains": [{"line": "8호선", "destination": None, "seconds": 1500,
                                             "is_last_train": False}]}
        gone = {"fallback": False, "trains": []}
        p = self.plan(lambda st: gone if st == primary else ok, self.dep)
        lg = p["legs"][-1]
        self.assertEqual(lg["mode"], "subway")   # 걸어갈 수 있는 다른 역(실제 열차 있음)으로 바꾼다
        self.assertNotEqual(lg["station"], primary)
        self.assertTrue(lg["live"])
        self.assertEqual(p["home_plan"]["station"], lg["station"])
        self.assertNotIn("switched_from", p["home_plan"])

    def test_long_wait_is_not_a_real_train(self):
        far = {"fallback": False, "trains": [{"line": "2호선", "destination": None, "seconds": 7200,
                                              "is_last_train": True}]}
        p = self.plan(lambda st: far, self.dep)
        self.assertEqual(p["legs"][-1]["mode"], "subway")   # 막차가 아직 안 떠났고 피드가 멀리까지 안 보임 → 시간표
        self.assertFalse(p["legs"][-1]["live"])

    def test_fallback_feed_ignored(self):
        p = self.plan(lambda st: {"fallback": True, "trains": []}, self.dep)
        self.assertEqual(p["legs"][-1]["mode"], "subway")
        self.assertFalse(p["legs"][-1]["live"])


if __name__ == "__main__":
    unittest.main()
