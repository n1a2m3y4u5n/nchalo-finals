"""O3 야간 상권 효율 프론티어(분위수 GBM) + hooks_h 라우터 연결 함수."""
import copy
import time
import unittest

from engine import alley_score, data, frontier, hooks_h, router


class TestPinball(unittest.TestCase):
    def test_known_values(self):
        self.assertAlmostEqual(frontier.pinball([1.0, 2.0], [1.0, 1.0], 0.9), 0.45)
        self.assertAlmostEqual(frontier.pinball([1.0, 2.0], [1.0, 1.0], 0.1), 0.05)
        self.assertAlmostEqual(frontier.pinball([0.0], [1.0], 0.9), 0.1)      # 과대 예측은 (1−q) 벌점

    def test_conformal_offset_order_statistic(self):
        r = list(range(1, 11))                       # n=10, level .9 → ceil(11*.9)=10 번째 = 10
        self.assertEqual(frontier._conformal_offset(r, 0.9), 10.0)
        self.assertEqual(frontier._conformal_offset(r, 0.5), 6.0)


class TestLeakFree(unittest.TestCase):
    def test_same_period_night_sales_do_not_change_features(self):
        rows = data.load("alley_features_all")
        cat = alley_score.choose_cat_keys(rows[:200])
        r = dict(rows[0])
        f0 = alley_score.featurize(r, cat)
        for k in alley_score.LEAK_FIELDS:
            r[k] = 12345678.0 if not k.endswith("share") else 0.99
        f1 = alley_score.featurize(r, cat)
        self.assertEqual([x for x in f0 if x == x], [x for x in f1 if x == x])


class TestTrainSmall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = [r for r in data.load("alley_features_all") if r.get("code")]
        cls.sub = rows[::4][:420]
        cls.m = frontier.train_frontier(copy.deepcopy(cls.sub), save=False, folds=5)

    def test_metrics_shape(self):
        cv = self.m["cv"]
        for q in ("q10", "q50", "q90"):
            self.assertIn("pinball", cv[q])
            self.assertLess(cv[q]["pinball"], cv[q]["pinball_constant_baseline"] * 1.05)
        self.assertTrue(0.6 <= cv["coverage_q90_raw"] <= 1.0)
        self.assertTrue(0.8 <= cv["coverage_q90_calibrated"] <= 1.0)
        self.assertEqual(self.m["excluded_leak_fields"], list(alley_score.LEAK_FIELDS))
        self.assertFalse(any(k in f for f in self.m["features"] for k in ("sales_21_24", "sales_00_06")))

    def test_subset_does_not_touch_cache(self):
        # 부분 학습은 캐시를 바꾸지 않는다 → 전체 점수의 상권 수가 부분 표본보다 훨씬 많다
        self.assertIn("_scores", self.m)
        self.assertGreater(len(frontier.frontier_scores(None)), len(self.sub))


class TestScores(unittest.TestCase):
    def test_schema_and_identities(self):
        t = time.time()
        rows = frontier.frontier_scores("jamsil")
        self.assertLess(time.time() - t, 2.0)
        self.assertGreaterEqual(len(rows), 30)       # fixture 는 잠실 상권이 정확히 30곳(실데이터 64)
        gaps = [r["gap"] for r in rows]
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        for r in rows:
            for k in ("code", "actual", "q50", "q90", "gap", "efficiency", "interval"):
                self.assertIn(k, r)
            self.assertLessEqual(r["q10"], r["q50"] + 1e-9)
            self.assertLessEqual(r["q50"], r["q90"] + 1e-9)
            self.assertAlmostEqual(r["gap"], r["q90"] - r["actual"], places=3)
            if r["q90"] > 0:
                self.assertAlmostEqual(r["efficiency"], r["actual"] / r["q90"], places=3)
            self.assertEqual(r["area"], "jamsil")
        with self.assertRaises(KeyError):
            frontier.frontier_scores("nowhere")

    def test_metrics_and_comparison(self):
        m = frontier.frontier_metrics()
        self.assertIsNotNone(m)
        cv = m["cv"]
        self.assertTrue(0.85 <= cv["coverage_q90_calibrated"] <= 0.95, cv["coverage_q90_calibrated"])
        c = m["comparison_jamsil"]
        for k in ("spearman_gap_vs_potential", "top10_overlap", "largest_rank_differences", "explanation"):
            self.assertIn(k, c)
        self.assertTrue(-1.0 <= c["spearman_gap_vs_potential"] <= 1.0)
        self.assertTrue(all(d["why"] for d in c["largest_rank_differences"]))

    def test_api_payload(self):
        p = frontier.api_payload("jamsil")
        self.assertFalse(p["fallback"])
        self.assertTrue(p["alleys"])
        self.assertIn("coverage_q90_calibrated", p["model"])


class TestRouterHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 점수 문서를 먼저 준비한다(fixture 모드에서는 data/scores 의 실데이터 캐시 지문이 달라 한 번 학습).
        frontier.frontier_scores(None)

    def test_apply_frontier_only_touches_alley_pois(self):
        cands = [{"role": "poi", "alley_code": "3120221", "util": 1.0, "key": "a"},
                 {"role": "spot", "util": 0.5, "key": "b"},
                 {"role": "poi", "alley_code": "no-such-code", "util": 0.7, "key": "c"}]
        orig = copy.deepcopy(cands)
        out = hooks_h.apply_frontier(cands, "jamsil")
        self.assertEqual(cands, orig)                       # 원본 불변
        fb = hooks_h.frontier_bonus("3120221")
        self.assertFalse(fb["fallback"])
        self.assertAlmostEqual(out[0]["util"], 1.0 + fb["bonus"], places=4)
        self.assertEqual(out[1]["util"], 0.5)
        self.assertEqual(out[2]["util"], 0.7)
        self.assertTrue(out[2]["frontier"]["fallback"])

    def test_bonus_bounds(self):
        for r in frontier.frontier_scores("jamsil")[:10]:
            b = hooks_h.frontier_bonus(r["code"])["bonus"]
            self.assertLessEqual(b, hooks_h.FRONTIER_WEIGHT + 1e-9)
            self.assertGreaterEqual(b, -0.3 * hooks_h.FRONTIER_WEIGHT - 1e-9)

    def test_patched_is_temporary(self):
        oc = router._candidates
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-002", "start": "2026-12-12T21:00:00+09:00",
               "duration_min": 180, "party_size": 2, "budget_per_person": 50000, "prefs": [], "home": None}
        with hooks_h.patched(frontier=True):
            self.assertIsNot(router._candidates, oc)
            pk = router.plan_packages(req, k=2)
        self.assertIs(router._candidates, oc)
        self.assertEqual(len(pk), 2)
        self.assertTrue(all(any(s.get("alley_code") for s in p["stops"]) for p in pk))


if __name__ == "__main__":
    unittest.main()
