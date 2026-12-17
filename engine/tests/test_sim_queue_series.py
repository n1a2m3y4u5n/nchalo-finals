"""simulate: 역 앞 줄 곡선(station_queue_series)·개찰 분포 분위(exit_quantile) (#283)."""
import unittest

from engine import simulate


class QueueSeriesTests(unittest.TestCase):
    def test_series_shifts_to_event_end_and_trims(self):
        Q = [0.0] * 70 + [0, 5, 10, 3, 0] + [0.0] * 50   # t0 = 종료 70분 전
        s = simulate._queue_series(Q, -70)
        self.assertEqual(s[0]["min"], -10)
        self.assertEqual(max(p["queue"] for p in s), 10)
        self.assertEqual(next(p for p in s if p["queue"] == 10)["min"], 2)
        self.assertLessEqual(s[-1]["min"], 3 + 10)

    def test_exit_quantile_matches_pipeline_compare(self):
        self.assertEqual(simulate.exit_quantile("fitted-concert", 0.9), 70.8)
        self.assertEqual(simulate.exit_quantile("fitted-2023-25", 0.9), 55.3)
        self.assertLess(simulate.exit_quantile("fitted-concert", 0.01), 0)


if __name__ == "__main__":
    unittest.main()
