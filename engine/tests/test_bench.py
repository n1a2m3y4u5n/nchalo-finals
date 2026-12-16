"""O5 GFBR 벤치마크: 실시간 매칭 규칙, 시드 1개 일관성, 캐시 결과."""
import time
import unittest
from datetime import timedelta

from engine import bench, geo

T0 = geo.parse_iso("2026-12-12T23:00:00+09:00")
PICK = (37.5143, 127.0638)


def _setup(specs):
    """specs: [(party_id, gender, minute, pickup(lat,lng), home(lat,lng))] → routes, buyers, parties."""
    routes, buyers, parties = {}, {}, []
    for pid, g, minute, pt, home in specs:
        bid = f"{pid}-0"
        buyers[bid] = {"id": bid, "gender": g, "home": {"lat": home[0], "lng": home[1]}, "party_id": pid}
        routes[bid] = {"end_time": T0 + timedelta(minutes=minute), "end_pt": pt, "end_key": "k", "times": [],
                       "offset": 0}
        parties.append([bid])
    return routes, buyers, parties


class TestRealtimeRules(unittest.TestCase):
    NORTH = (37.62, 127.07)          # 약 12km 북쪽
    NORTH2 = (37.60, 127.072)

    def test_match_same_direction_same_gender(self):
        r = bench._realtime(*_setup([("p1", "F", 0, PICK, self.NORTH), ("p2", "F", 5, PICK, self.NORTH2)]))
        self.assertEqual(r["stats"]["matched_requests"], 2)
        self.assertTrue(r["by_buyer"]["p1-0"]["matched"])
        self.assertGreater(r["by_buyer"]["p1-0"]["saving"], 0)

    def test_constraints(self):
        cases = {
            "gender": [("p1", "F", 0, PICK, self.NORTH), ("p2", "M", 5, PICK, self.NORTH2)],
            "wait": [("p1", "F", 0, PICK, self.NORTH), ("p2", "F", 15, PICK, self.NORTH2)],
            "radius": [("p1", "F", 0, PICK, self.NORTH), ("p2", "F", 5, (37.5143, 127.09), self.NORTH2)],
            "overlap": [("p1", "F", 0, PICK, self.NORTH), ("p2", "F", 5, PICK, (37.41, 127.06))],
        }
        for name, spec in cases.items():
            r = bench._realtime(*_setup(spec))
            self.assertEqual(r["stats"]["matched_requests"], 0, name)

    def test_failure_reasons(self):
        r = bench._realtime(*_setup([("p1", "F", 0, PICK, self.NORTH)]))
        self.assertEqual(r["stats"]["no_partner"], 1)
        r = bench._realtime(*_setup([("p1", "F", 0, PICK, self.NORTH), ("p2", "M", 5, PICK, self.NORTH2)]))
        self.assertEqual(r["stats"]["failures"], 2)
        self.assertEqual(r["stats"]["no_partner"], 0)       # 상대는 있었지만 조건(성별) 불일치

    def test_overlap_measure(self):
        o = PICK
        on_way = bench._gromov_overlap(o, (37.56, 127.0638), (37.62, 127.0638))
        self.assertAlmostEqual(on_way[1], 1.0, places=3)     # 짧은 쪽 기준 100%
        opposite = bench._gromov_overlap(o, (37.56, 127.0638), (37.47, 127.0638))
        self.assertAlmostEqual(opposite[0], 0.0, places=3)


class TestSeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = bench.run_seed("jamsil", "ev-002", 200, 1)

    def test_gfbr_equals_simulate(self):
        g = self.r["metrics"]["gfbr"]
        for k, v in g["simulate_check"].items():
            self.assertEqual(g[k], v, k)

    def test_metric_ranges(self):
        for s in bench.STRATS:
            m = self.r["metrics"][s]
            self.assertTrue(0.0 <= m["ride_match_rate"] <= m["match_rate_requesters"] <= 1.0)
            self.assertTrue(0.0 <= m["alley_gini"] <= 1.0)
            self.assertGreaterEqual(m["compute_ms"], 0.0)
        b = self.r["metrics"]["baseline"]
        self.assertEqual(b["ride_match_rate"], 0.0)
        st = self.r["realtime_stats"]
        self.assertEqual(st["requests"], st["matched_requests"] + st["failures"])


class TestCached(unittest.TestCase):
    def test_cached_default_is_fast_and_complete(self):
        t = time.time()
        doc = bench.run_benchmark()
        self.assertLess(time.time() - t, 2.0)
        self.assertTrue(doc["cached"])
        self.assertEqual(len(doc["per_seed"]), 20)
        self.assertEqual(doc["comparison_basis"], {"compliance": 1.0, "seat_capacity": False})   # 배정 방식만 비교
        self.assertTrue(any("완전 순응" in n for n in doc["notes"]))
        s = doc["summary"]
        for k in bench.STRATS:
            for m in bench.METRICS:
                self.assertIn("mean", s[k][m])
                self.assertIn("sd", s[k][m])
        self.assertGreater(s["gfbr"]["match_rate_requesters"]["mean"], s["independent_posthoc"]["match_rate_requesters"]["mean"])
        self.assertGreater(s["gfbr"]["match_rate_requesters"]["mean"], s["realtime_pooling"]["match_rate_requesters"]["mean"])
        self.assertIn("verdict", doc["sanity_check"])
        self.assertEqual(len(bench.table(doc)), 4)


class TestPartyStudy(unittest.TestCase):
    def test_stored_party_study(self):
        doc = bench.run_benchmark()
        ps = doc.get("party_study")
        self.assertIsNotNone(ps)
        self.assertEqual(ps["label"], "모의, 실측 아님")
        self.assertEqual(len(ps["params"]["seeds"]), 30)
        self.assertEqual(ps["params"]["attendance"], 0.6)
        for sc in ("A", "A_recheck", "B_no_recheck", "B_recheck"):
            for s in bench.STRATS:
                r = ps["summary"][sc][s]["rate"]["mean"]
                self.assertTrue(0.0 <= r <= 1.0)
        # 재검사는 성사율을 늘리지 못한다
        for s in bench.STRATS:
            self.assertLessEqual(ps["summary"]["A_recheck"][s]["rate"]["mean"], ps["summary"]["A"][s]["rate"]["mean"] + 1e-9)
        self.assertTrue(any("전원 준수" in a for a in ps["assumptions"]))

    def test_seed_runs_and_recheck_is_monotone(self):
        r = bench.party_study_seed("jamsil", "ev-002", 500, 1)
        for s in bench.STRATS:
            self.assertLessEqual(r["A_recheck"][s]["matched_parties"], r["A"][s]["matched_parties"])
            self.assertLessEqual(r["B_recheck"][s]["rate"], r["B_no_recheck"][s]["rate"] + 1e-9)
        self.assertLess(r["attending_parties"], r["parties"])


if __name__ == "__main__":
    unittest.main()
