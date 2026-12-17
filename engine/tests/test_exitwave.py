"""O6 퇴장 파동 스케줄러: 처리용량·유체 대기행렬·구역 일정·쿠폰."""
import time
import unittest
from datetime import timedelta

from engine import data, exitwave, geo


def _station(name):
    return next(s for s in data.subway() if s.get("name") == name)


class TestCapacity(unittest.TestCase):
    def test_line2_calibration(self):
        t = geo.parse_iso("2026-12-12T21:30:00+09:00")
        per_h = exitwave.line_capacity_per_min("2", t) * 60
        self.assertAlmostEqual(per_h, 19200, delta=1)          # 2방향 × 12편 × 1,600명 × 0.50
        for obs in exitwave.OBSERVED_PEAK_BOARDING_PER_H["종합운동장"]:   # 실측 최대 승차 이상(그만큼 실제로 탔다)
            self.assertGreaterEqual(per_h, obs["boardings"], obs["date"])
        late = exitwave.line_capacity_per_min("2", geo.parse_iso("2026-12-12T23:30:00+09:00"))
        self.assertAlmostEqual(late * 1.4, per_h / 60, delta=0.01)
        self.assertEqual(exitwave.line_capacity_per_min("GTX-A", t), 0.0)

    def test_last_trains_close_capacity(self):
        st = _station("종합운동장")
        t0 = geo.parse_iso("2026-12-12T23:30:00+09:00")
        prof = exitwave.capacity_profile(st, t0, 120)          # 23:30 ~ 01:30
        self.assertGreater(prof["gross"][0], 0)
        self.assertEqual(prof["gross"][-1], 0.0)                # 막차(00:58) 이후 0
        self.assertTrue(all(n <= g + 1e-9 for n, g in zip(prof["net"], prof["gross"])))


class TestQueue(unittest.TestCase):
    def test_conservation_and_little(self):
        arr = [20.0] * 10 + [0.0] * 30
        cap = [10.0] * 40
        r = exitwave.queue_sim(arr, cap)
        self.assertAlmostEqual(sum(r["served"]) + r["Q"][-1], sum(arr), places=6)
        self.assertAlmostEqual(r["queue_max"], 100.0)
        self.assertEqual(r["clear_min"], 19)
        self.assertAlmostEqual(r["avg_wait_min"], sum(r["Q"]) / 200.0)
        self.assertGreaterEqual(r["max_wait_min"], 9)

    def test_zero_capacity_after_last_train_is_unserved(self):
        """#121: 막차 뒤 처리용량 0이면 최대 대기는 수치가 아니라 None(처리 불가)."""
        r = exitwave.queue_sim([30.0] * 5 + [0.0] * 5, [10.0] * 5 + [0.0] * 5)
        self.assertIsNone(r["max_wait_min"])
        self.assertGreater(r["unserved_end"], 0)
        self.assertIsNone(exitwave._stats(r, 5)["max_wait_min"])

    def test_under_capacity_no_queue(self):
        r = exitwave.queue_sim([5.0] * 30, [10.0] * 30)
        self.assertEqual(r["queue_max"], 0.0)
        self.assertEqual(r["avg_wait_min"], 0.0)


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = time.time()
        cls.r = exitwave.plan_exit_waves("POI109", event_id="ev-002", sections=6)
        cls.elapsed = time.time() - t

    def test_fast(self):
        self.assertLess(self.elapsed, 2.0)

    def test_sections_and_grid(self):
        r = self.r
        self.assertEqual(r["station"]["name"], "종합운동장")
        self.assertEqual(len(r["sections"]), 6)
        self.assertEqual(sum(s["size"] for s in r["sections"]), r["attendance"])
        for s in r["sections"]:
            self.assertEqual(s["release_offset_min"] % 5, 0)
            self.assertLessEqual(s["release_offset_min"], 60)
            if s["release_offset_min"] >= exitwave.COUPON_FROM_MIN:
                self.assertIsNotNone(s["coupon"])
                self.assertIn(s["coupon"]["value_won"], exitwave.COUPON_LEVELS)
                self.assertTrue(s["coupon"]["alley_code"])
            else:
                self.assertIsNone(s["coupon"])

    def test_coupon_outlives_walk_to_alley(self):
        """#104-2: 쿠폰은 안내대로 걸어 골목에 도착한 뒤에도 쓸 수 있어야 한다."""
        n = 0
        for s in self.r["sections"]:
            c = s["coupon"]
            if not c:
                continue
            n += 1
            rel = geo.parse_iso(s["release_time"])
            walk = c["walk_min_from_gate"] or exitwave.COUPON_DEFAULT_WALK_MIN
            until = geo.parse_iso(c["valid_until"])
            self.assertGreaterEqual(until, rel + timedelta(minutes=walk))
            self.assertGreaterEqual(until, geo.parse_iso(c["arrive_by"]) + timedelta(minutes=exitwave.COUPON_USE_MARGIN_MIN))
            self.assertGreaterEqual(geo.parse_iso(c["arrive_by"]), rel + timedelta(minutes=walk) - timedelta(seconds=1))
        self.assertGreater(n, 0)

    def test_waves_beat_all_at_once(self):
        r = self.r
        self.assertLess(r["waves"]["queue_max"], r["all_at_once"]["queue_max"])
        self.assertLess(r["waves"]["avg_wait_min"], r["all_at_once"]["avg_wait_min"])
        self.assertGreater(r["reduction"]["queue_max_pct"], 0.5)
        self.assertLessEqual(r["waves"]["queue_max"], r["waves_expected_compliance"]["queue_max"])
        self.assertLessEqual(r["lp_bound"]["queue_max"], r["waves"]["queue_max"])
        self.assertTrue(r["feasibility"]["queue_free_possible"])
        self.assertTrue(r["assumptions"])

    def test_clamps_and_errors(self):
        r = exitwave.plan_exit_waves("POI109", attendance=8000, end_time="2026-12-12T21:00:00+09:00", sections=12)
        self.assertEqual(r["n_sections"], 8)
        r = exitwave.plan_exit_waves("POI109", attendance=8000, end_time="2026-12-12T21:00:00+09:00", sections=2)
        self.assertEqual(r["n_sections"], 4)
        with self.assertRaises(KeyError):
            exitwave.plan_exit_waves("POI999", attendance=1000, end_time="2026-12-12T21:00:00+09:00")

    def test_bigger_crowd_longer_queue(self):
        end = "2026-12-12T21:00:00+09:00"
        a = exitwave.plan_exit_waves("POI109", attendance=8000, end_time=end)
        b = exitwave.plan_exit_waves("POI109", attendance=30000, end_time=end)
        self.assertGreater(b["all_at_once"]["queue_max"], a["all_at_once"]["queue_max"])


class TestAccept(unittest.TestCase):
    def test_kobe_calibration(self):
        self.assertAlmostEqual(exitwave.accept_prob(exitwave.KOBE_REWARD_WON), 0.65, places=6)
        self.assertAlmostEqual(exitwave.accept_prob(0), exitwave.NATURAL_LINGER)
        self.assertLess(exitwave.accept_prob(2000), exitwave.accept_prob(5000))


class TestAvailabilityMorning(unittest.TestCase):
    """05:30 첫차 이후 낮 12시 전은 운행 중(가용 1.0). 막차 로직은 12:00~05:30 에만 쓴다."""
    ST = {"name": "x", "last_trains": [{"time": "00:30"}, {"time": "23:30"}]}

    def av(self, hhmm):
        return exitwave._availability(self.ST, geo.parse_iso(f"2026-12-17T{hhmm}:00+09:00"))

    def test_morning_runs(self):
        self.assertEqual(self.av("10:00"), 1.0)
        self.assertEqual(self.av("05:30"), 1.0)
        self.assertEqual(self.av("11:59"), 1.0)

    def test_after_last_trains_zero(self):
        self.assertEqual(self.av("02:00"), 0.0)
        self.assertEqual(self.av("05:29"), 0.0)

    def test_evening_unchanged(self):
        self.assertEqual(self.av("21:00"), 1.0)
        self.assertEqual(self.av("23:45"), 0.5)   # 23:30 막차만 지남, 00:30 은 남음


if __name__ == "__main__":
    unittest.main()
