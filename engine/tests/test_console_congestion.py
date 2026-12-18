"""콘솔 실시간 현황 상대 지수(#550): 거점끼리 견줄 수 있어야 하고, 소비자 경로(forecast)는 그대로여야 한다."""
import unittest

from engine import congestion, data, geo

T18 = "2026-12-18T18:00:00+09:00"
T22 = "2026-12-18T22:00:00+09:00"


def _codes(area="jamsil"):
    return [p["code"] for p in data.places() if p.get("area") == area]


def _rel(codes, when):
    ref = congestion.night_reference(codes, when, [])
    return {c: congestion.rescale(congestion.forecast(c, when, []), ref) for c in codes}, ref


class ConsoleRelativeIndex(unittest.TestCase):
    def test_ten_places_at_18_are_no_longer_saturated(self):
        codes = _codes()
        self.assertEqual(len(codes), 10)
        own = [congestion.forecast(c, T18, [])["index"] for c in codes]
        self.assertGreaterEqual(sum(1 for v in own if v > 0.95), 7)   # 고치기 전: 대부분 포화
        rel, ref = _rel(codes, T18)
        idx = [r["index"] for r in rel.values()]
        self.assertFalse(all(v > 0.95 for v in idx))
        self.assertLessEqual(sum(1 for v in idx if v > 0.95), 1)
        self.assertGreater(max(idx) - min(idx), 0.5)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in idx))
        self.assertGreaterEqual(len({r["level"] for r in rel.values()}), 3)   # 단계도 갈린다
        self.assertEqual(rel[max(rel, key=lambda c: rel[c]["people_est"])]["index"], max(idx))

    def test_index_is_monotone_in_people(self):
        for when in (T18, T22):
            rows = sorted(_rel(_codes(), when)[0].values(), key=lambda r: r["people_est"])
            idx = [r["index"] for r in rows]
            self.assertEqual(idx, sorted(idx))

    def test_formula_and_labels(self):
        rel, ref = _rel(_codes(), T22)
        for r in rel.values():
            self.assertAlmostEqual(r["index"], round(min(1.0, r["people_est"] / ref), 3), places=3)
            self.assertEqual(r["level"], congestion.level_of(r["index"]))
            self.assertEqual(r["message"], congestion.LEVEL_MSG[r["level"]])
            self.assertIn("index_own", r)

    def test_night_window(self):
        s, e = congestion.night_window(T22)
        self.assertEqual((s.day, s.hour, e.day, e.hour), (18, 18, 19, 6))
        s, e = congestion.night_window("2026-12-19T03:00:00+09:00")   # 새벽은 전날 밤
        self.assertEqual((s.day, s.hour), (18, 18))

    def test_rescale_passthrough_without_people(self):
        row = {"index": 0.9, "level": "붐빔"}
        self.assertEqual(congestion.rescale(row, 1000), row)
        self.assertEqual(congestion.rescale({"index": 0.9, "people_est": 5}, 0), {"index": 0.9, "people_est": 5})


class ConsumerPathUnchanged(unittest.TestCase):
    """forecast() 는 소비자 화면(홈·패키지·코스 상세)이 쓰는 경로다. 값이 바뀌면 안 된다(#550 이전 값 고정)."""
    GOLDEN = {  # (code, when) -> (index, people_est)
        ("POI001", T18): (1.0, 21863), ("POI001", T22): (0.263, 5750),
        ("POI005", T18): (1.0, 46070), ("POI005", T22): (0.563, 25937),
        ("POI093", T18): (0.772, 3490), ("POI093", T22): (0.224, 1013),
        ("POI119", T22): (0.492, 11878), ("POI120", T22): (0.57, 23290),
    }

    def test_forecast_values(self):
        for (code, when), (idx, est) in self.GOLDEN.items():
            f = congestion.forecast(code, when, [])
            self.assertEqual((f["index"], f["people_est"]), (idx, est), (code, when))
            self.assertNotIn("index_own", f)
            self.assertNotIn("scale", f)

    def test_timeline_and_index_at(self):
        tl = congestion.timeline("POI005", T18, 2, [])
        self.assertTrue(all(set(r) == {"t", "level", "index", "people_est"} for r in tl))
        self.assertEqual(tl[0]["index"], 1.0)
        self.assertEqual(congestion.index_at("POI005", geo.parse_iso(T22), []), 0.563)


if __name__ == "__main__":
    unittest.main()
