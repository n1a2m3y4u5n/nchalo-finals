"""시뮬레이터 귀가 완료 지표(#251): clear_T50·T90, 역별 최대 줄(queue_sim), 기존 vs N차로 delta."""
import unittest
from datetime import timedelta

from engine import data, exitwave, geo, simulate


class TestClearHelpers(unittest.TestCase):
    def test_pct_and_inf(self):
        self.assertEqual(simulate._pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9), 9)
        self.assertEqual(simulate._pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.5), 5)
        self.assertEqual(simulate._pct([-5, -1], 0.5), 0.0)             # 종료 전 퇴장은 0분
        self.assertIsNone(simulate._pct([1] * 8 + [float("inf")] * 2, 0.9))
        self.assertIsNone(simulate._pct([], 0.9))

    def test_fifo_wait_matches_queue(self):
        arr = [20.0] * 10 + [0.0] * 30
        sim = exitwave.queue_sim(arr, [10.0] * 40)
        w = simulate._fifo_wait(arr, sim["served"])
        self.assertEqual(w[0], 1)                                       # 첫 분 20명 중 10명만 그 분에 탄다
        self.assertGreater(w[9], w[0])                                  # 뒤에 온 사람이 더 기다린다
        self.assertLessEqual(w[9] + 9, sim["clear_min"] + 1)

    def test_clear_rules(self):
        st = next(s for s in data.subway() if s["name"] == "종합운동장")
        venue = (st["lat"] + 0.003, st["lng"])                          # 역에서 300m 남짓
        t_end = geo.parse_iso("2026-12-12T21:00:00+09:00")
        mk = lambda d: {"anchor": (t_end, t_end + timedelta(minutes=d)), "alley_stays": [],
                        "station": "종합운동장", "station_t": t_end + timedelta(minutes=d)}
        agents = [mk(d) for d in range(0, 100, 10)]
        m = simulate._clear_metrics(agents, venue, t_end, t_end - timedelta(minutes=10), scale=1.0)
        self.assertEqual(m["clear_T50_min"], 40)                         # 줄 없음: 역 도착 = 승차
        self.assertEqual(m["clear_T90_min"], 80)
        self.assertEqual(m["station_queue_max"], {"종합운동장": 0})
        big = simulate._clear_metrics(agents, venue, t_end, t_end - timedelta(minutes=10), scale=5000.0)
        self.assertGreater(big["station_queue_max"]["종합운동장"], 0)    # 1명 = 5천 명이면 줄이 생기고
        self.assertGreater(big["clear_T90_min"], m["clear_T90_min"])     # 승차가 늦어진다


class TestSimulateClear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # ev-001: KSPO 1.5만 명, 21시대 종료 → 올림픽공원역에 줄이 생긴다
        cls.r = simulate.simulate("jamsil", "ev-001", n_users=300, seed=7, seat_capacity=False)

    def test_metrics_and_delta(self):
        b, n, d = self.r["baseline"], self.r["nchalo"], self.r["delta"]
        for m in (b, n):
            self.assertIsNotNone(m["clear_T90_min"])
            self.assertLessEqual(m["clear_T50_min"], m["clear_T90_min"])
            self.assertIn(self.r["params"]["venue_station"], m["station_queue_max"])
            self.assertTrue(all(isinstance(v, int) and v >= 0 for v in m["station_queue_max"].values()))
        self.assertAlmostEqual(d["clear_T90_min"], round(n["clear_T90_min"] - b["clear_T90_min"], 1), places=1)
        vs = self.r["params"]["venue_station"]
        self.assertEqual(d["station_queue_max"][vs], n["station_queue_max"][vs] - b["station_queue_max"][vs])

    def test_queue_and_nchalo_lower_queue(self):
        vs = self.r["params"]["venue_station"]
        self.assertGreater(self.r["baseline"]["station_queue_max"][vs], 0)
        self.assertLessEqual(self.r["nchalo"]["station_queue_max"][vs], self.r["baseline"]["station_queue_max"][vs])

    def test_after_last_train_is_uncleared_not_hidden(self):
        # 자정 넘어 끝나는 행사(ev-006): 막차 뒤라 열차로 못 빠지는 사람이 많다 → T90 None, 비율로 드러낸다
        r = simulate.simulate("jamsil", "ev-006", n_users=100, seed=7, seat_capacity=False)
        self.assertGreater(r["baseline"]["clear_uncleared_share"], 0.1)
        self.assertIsNone(r["baseline"]["clear_T90_min"])
        self.assertIsNone(r["delta"]["clear_T90_min"])

    def test_same_seed_same_result(self):
        ev_id = self.r["params"]["event_id"]
        r2 = simulate.simulate("jamsil", ev_id, n_users=300, seed=7, seat_capacity=False)
        for k in ("clear_T50_min", "clear_T90_min", "station_queue_max"):
            self.assertEqual(r2["baseline"][k], self.r["baseline"][k])
            self.assertEqual(r2["nchalo"][k], self.r["nchalo"][k])


if __name__ == "__main__":
    unittest.main()
