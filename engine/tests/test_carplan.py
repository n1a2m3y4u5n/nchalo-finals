"""자차·대리·택시 귀가(#232). 길찾기·주차장은 가짜 함수로 꽂아 네트워크 없이 검사한다."""
import unittest

from engine import alley_score, carplan, data, geo, router

HOME = {"lat": 37.56, "lng": 126.825}
CAR = {"lat": 37.5150, "lng": 127.1020}


def _event():
    evs = [e for e in data.events("jamsil") if (e.get("expected_attendance") or 0) >= 5000
           and geo.parse_iso(e["end"]).hour >= 19]
    return sorted(evs, key=lambda e: (e["start"], e["id"]))[0]


def fake_directions(o, d):
    return {"distance_m": 21000.0, "duration_s": 1800.0, "taxi_won": 24000, "toll_won": 0}


def fake_parking(lat, lng):
    return [{"name": "먼 주차장", "lat": lat + 0.05, "lng": lng, "capacity": 100, "available": 5, "fee_text": "5분 100원"},
            {"name": "가까운 주차장", "lat": lat + 0.001, "lng": lng, "capacity": 50, "available": 12,
             "fee_text": "5분 150원"},
            {"name": "옆 주차장", "lat": lat + 0.003, "lng": lng, "capacity": 30, "available": None, "fee_text": None}]


class CarPlans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        carplan.set_fetchers(directions=fake_directions, parking=fake_parking)

    @classmethod
    def tearDownClass(cls):
        carplan.set_fetchers()

    def test_car_no_guard_walk_to_car_then_drive(self):
        for p in router.plan_packages(dict(self.req, home_mode="car", car_from=CAR, drink=False), k=3):
            self.assertFalse(p["meta"]["guard"])
            self.assertIsNone(p["meta"]["late_reason"])
            self.assertFalse(p["after_last_train"])
            self.assertEqual([s["kind"] for s in p["stops"][-2:]], ["car", "home"])
            walk, drive = p["legs"][-2:]
            self.assertEqual((walk["mode"], walk["to_car"]), ("walk", True))
            self.assertEqual((drive["mode"], drive["driver"], drive["approx"]), ("car", "self", False))
            self.assertEqual(drive["distance_km"], 21.0)
            self.assertEqual(p["stops"][-2]["lat"], CAR["lat"])
            hp = p["home_plan"]
            self.assertEqual(hp["mode"], "car")
            self.assertNotIn("last_train", hp)
            self.assertEqual([x["name"] for x in hp["parking"]], ["가까운 주차장", "옆 주차장"])
            self.assertEqual(hp["parking"][0]["available"], 12)
            names = [b["name"] for b in p["price"]["breakdown"]]
            self.assertFalse(any(n.startswith(("귀가", "대리")) for n in names))
            self.assertFalse(any("막차 가드레일" in x for x in p["explain"]))

    def test_car_without_drink_has_no_bar(self):
        for p in router.plan_packages(dict(self.req, home_mode="car", drink=False), k=3):
            self.assertFalse([s for s in p["stops"] if s.get("poi_kind") == "bar"], p["title"])
            self.assertTrue(any(s["kind"] == "alley" for s in p["stops"]))

    def test_car_with_drink_has_designated_line(self):
        for p in router.plan_packages(dict(self.req, home_mode="car"), k=3):
            self.assertEqual(p["home_plan"]["mode"], "designated")
            self.assertEqual(p["legs"][-1]["driver"], "designated")
            won = carplan.designated_won(21.0)
            self.assertEqual(won, 36000)
            self.assertEqual(p["home_plan"]["designated"]["won"], won)
            line = [b for b in p["price"]["breakdown"] if b["name"] == "대리운전"]
            self.assertEqual(len(line), 1)
            self.assertEqual(line[0]["package"], won // 2)
            self.assertEqual(p["price"]["package_total"], sum(b["package"] for b in p["price"]["breakdown"]))

    def test_taxi_uses_directions_fare(self):
        for p in router.plan_packages(dict(self.req, home_mode="taxi"), k=2):
            self.assertEqual(p["home_plan"]["mode"], "taxi")
            leg = p["legs"][-1]
            self.assertEqual((leg["mode"], leg["fare_taxi_won"], leg["approx"]), ("taxi", 24000, False))
            line = [b for b in p["price"]["breakdown"] if b["name"].startswith("귀가")]
            self.assertEqual([(b["name"], b["package"]) for b in line], [("귀가 택시", 12000)])

    def test_fallback_approx(self):
        carplan.set_fetchers()
        try:
            dv = carplan.drive(CAR, HOME, "2026-12-18T23:00:00+09:00")
        finally:
            carplan.set_fetchers(directions=fake_directions, parking=fake_parking)
        km = geo.dist_km(CAR, HOME) * 1.35
        self.assertTrue(dv["approx"])
        self.assertAlmostEqual(dv["distance_km"], round(km, 2), places=2)
        self.assertAlmostEqual(dv["minutes"], round(km / 25 * 60, 1), places=1)

    def test_designated_formula(self):
        self.assertEqual(carplan.designated_won(0), 15000)
        self.assertEqual(carplan.designated_won(10.2), 26000)
        self.assertEqual(carplan.designated_won(200), carplan.DESIGNATED_CAP_WON)


if __name__ == "__main__":
    unittest.main()
