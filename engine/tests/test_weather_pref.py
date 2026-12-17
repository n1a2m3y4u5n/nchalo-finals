"""날씨 → 실내 선호(#231): 제안 규칙과 indoor=true 동선."""
import unittest

from engine import alley_score, data, geo, router, weather_pref

T0 = "2026-12-18T19:00:00+09:00"


def _event():
    evs = [e for e in data.events("jamsil") if (e.get("expected_attendance") or 0) >= 5000
           and geo.parse_iso(e["end"]).hour >= 19]
    return sorted(evs, key=lambda e: (e["start"], e["id"]))[0]


def _fc(now=None, hours=()):
    return {"now": now, "hours": list(hours)}


def _h(hh, tmp=5.0, feels=None, pop=10, pty=0):
    return {"t": f"2026-12-18T{hh:02d}:00:00+09:00", "tmp": tmp, "feels": tmp if feels is None else feels,
            "pop": pop, "pty": pty, "pcp_mm": 0.0}


class SuggestRule(unittest.TestCase):
    def test_rain_probability(self):
        hint = weather_pref.indoor_hint(_fc(hours=[_h(20), _h(21, pop=70)]))
        self.assertEqual(hint, {"suggest_indoor": True, "suggest_reason": "21시부터 비 70%"})

    def test_precip_type_now(self):
        now = dict(_h(19), pop=None, pty=3)
        self.assertEqual(weather_pref.indoor_hint(_fc(now=now))["suggest_reason"], "지금 눈")

    def test_cold_and_hot(self):
        self.assertTrue(weather_pref.should_suggest_indoor(_fc(hours=[_h(22, tmp=-1, feels=-5)])))
        self.assertFalse(weather_pref.should_suggest_indoor(_fc(hours=[_h(22, tmp=-1, feels=-4.9)])))
        self.assertTrue(weather_pref.should_suggest_indoor(_fc(hours=[_h(14, tmp=33)])))
        self.assertFalse(weather_pref.should_suggest_indoor(_fc(hours=[_h(14, tmp=32, pop=59)])))

    def test_no_data(self):
        self.assertFalse(weather_pref.should_suggest_indoor(None))
        self.assertFalse(weather_pref.should_suggest_indoor({"hours": [], "now": None}))


class IndoorPlans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.reqs = [{"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                     "home": {"lat": 37.56, "lng": 126.825}},
                    {"area": "jamsil", "mode": "daily", "start": T0},
                    {"area": "mapo", "mode": "daily", "start": T0, "prefs": ["야경"]}]

    def test_indoor_no_outdoor_and_walk_cap(self):
        cap_km = weather_pref.WALK_CAP_M / 1000.0
        for req in self.reqs:
            for p in router.plan_packages(dict(req, indoor=True), k=3):
                self.assertTrue(p["meta"]["indoor"])
                paid = [s for s in p["stops"][1:] if s["kind"] == "alley"]
                self.assertTrue(paid, p["title"])
                for s in paid:
                    self.assertIn(s["poi_kind"], weather_pref.INDOOR_KINDS)
                    self.assertFalse(weather_pref.is_outdoor({"name": s["name_ko"], "poi_kind": s["poi_kind"]}))
                for lg in p["legs"]:
                    self.assertNotEqual(lg["mode"], "bike")
                    if lg["mode"] == "walk":
                        self.assertLessEqual(lg["distance_km"], cap_km + 1e-9)
                    if lg.get("replaced"):
                        self.assertEqual(lg["mode"], "taxi")
                        self.assertGreater(lg["fare_taxi_won"], 0)

    def test_defaults_unchanged(self):
        for req in self.reqs:
            base = router.plan_packages(req, k=3)
            same = router.plan_packages(dict(req, indoor=False, home_mode="transit", drink=True, car_from=None), k=3)
            self.assertEqual(base, same)
            self.assertNotIn("indoor", base[0]["meta"])


if __name__ == "__main__":
    unittest.main()
