"""골목 잠재력 모델, 혼잡 예측."""
import unittest
from datetime import timedelta

from engine import alley_score, congestion, data, geo


class TestAlleyScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = alley_score.scored_alleys("jamsil")

    def test_train_metrics(self):
        m = alley_score.train(data.load("alley_features_all"), save=False)
        for k in ("cv_r2_mean", "cv_mae_mean", "n_samples", "fold_r2", "top_features", "trained_on"):
            self.assertIn(k, m)
        self.assertEqual(m["cv_folds"], 5)
        self.assertGreater(m["cv_r2_mean"], 0.2)
        self.assertLess(m["cv_mae_mean"], m["baseline_mae_mean_predictor"])
        for leak in ("sales_21_24", "sales_00_06", "night_sales_share_prev_year"):
            self.assertNotIn(leak, m["features"])

    def test_scores_shape(self):
        self.assertGreaterEqual(len(self.rows), 20)
        for a in self.rows:
            self.assertTrue(0 <= a["potential"] <= 100)
            self.assertIn(a["role"], ("anchor", "dispersal"))
            self.assertTrue(a["reasons"])
            for r in a["reasons"]:
                self.assertNotIn("경기장 옆", r)
        pots = [a["potential"] for a in self.rows]
        self.assertEqual(pots, sorted(pots, reverse=True))

    def test_hot_alleys_are_anchors(self):
        for a in self.rows:
            if a.get("night_share_pct") is not None and a["night_share_pct"] > alley_score.ANCHOR_PCT + 0.001:
                self.assertEqual(a["role"], "anchor", a["name"])
                self.assertLessEqual(a["potential"], alley_score.ANCHOR_CAP)
        hot = [a for a in self.rows if "방이동먹자골목" in a["name"].replace(" ", "")]
        self.assertTrue(hot)
        self.assertEqual(hot[0]["role"], "anchor")
        self.assertTrue(alley_score.dispersal_alleys("jamsil"))

    def test_type_percentile(self):
        self.assertLess(alley_score.type_percentile(0.0, "골목상권"), 0.2)
        self.assertGreater(alley_score.type_percentile(0.5, "골목상권"), 0.9)


class TestCongestion(unittest.TestCase):
    def setUp(self):
        self.ev = sorted(data.events("jamsil"), key=lambda e: -e["expected_attendance"])[0]
        self.code = self.ev["venue_code"]
        self.end = geo.parse_iso(self.ev["end"])

    def test_forecast_shape(self):
        f = congestion.forecast(self.code, self.ev["end"])
        self.assertIn(f["level"], ("여유", "보통", "약간 붐빔", "붐빔"))
        self.assertTrue(0 <= f["index"] <= 1)
        self.assertIsInstance(f["people_est"], int)
        self.assertTrue(f["drivers"])

    def test_event_effect_and_decay(self):
        at_end = congestion.forecast(self.code, geo.iso(self.end))["index"]
        no_ev = congestion.forecast(self.code, geo.iso(self.end), events=[])["index"]
        later = congestion.forecast(self.code, geo.iso(self.end + timedelta(minutes=120)))["index"]
        self.assertGreater(at_end, no_ev)
        self.assertGreater(at_end, later)
        d = congestion.forecast(self.code, geo.iso(self.end + timedelta(minutes=15)))["drivers"]
        self.assertIn("퇴장", " ".join(d))

    def test_levels_and_timeline(self):
        self.assertEqual(congestion.level_of(0.1), "여유")
        self.assertEqual(congestion.level_of(0.4), "보통")
        self.assertEqual(congestion.level_of(0.7), "약간 붐빔")
        self.assertEqual(congestion.level_of(0.9), "붐빔")
        tl = congestion.timeline(self.code, self.ev["start"], hours=6)
        self.assertEqual(len(tl), 25)
        self.assertTrue(all("t" in x and "index" in x for x in tl))

    def test_alley_code_and_unknown(self):
        a = alley_score.scored_alleys("jamsil")[0]
        self.assertIn("level", congestion.forecast(a["code"], "2026-12-15T21:00:00+09:00"))
        with self.assertRaises(KeyError):
            congestion.forecast("POI_NOPE", "2026-12-15T21:00:00+09:00")


if __name__ == "__main__":
    unittest.main()
