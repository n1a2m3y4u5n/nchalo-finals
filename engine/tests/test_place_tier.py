"""장소 활성 등급(핫플·숨은 핫플·보통), 섞기 규칙, 등급별 할인과 재원 합계(#651)."""
import os
import unittest
from datetime import date, timedelta
from unittest import mock

from engine import alley_score, data, externality, geo, place_tier, router


def _row(code, ff, sales, *, lat=37.51, lng=127.10, close=0.02, food=5e9, share=0.2, stores=40, night=20, bars=5):
    return {"code": code, "name": code, "type": "골목상권", "lat": lat, "lng": lng, "area_m2": 100000,
            "footfall_21_24": ff, "sales_21_24": sales, "close_rate": close, "food_sales_total": food,
            "food_night_sales_share": share, "stores": stores, "night_stores": night, "bar_stores": bars}


class Classify(unittest.TestCase):
    """기준 분포를 고정 표(fixture)로 바꿔 등급 경계를 본다."""

    def setUp(self):
        rows = [_row(f"A{i}", ff=1000 * (i + 1), sales=1e7 * (i + 1), lng=127.10 + i * 0.001) for i in range(10)]
        rows.append(_row("CLOSED", ff=1500, sales=1.5e7, close=0.2))
        rows.append(_row("DARK", ff=1500, sales=1.5e7, food=1.0, share=0.0001))
        place_tier.reset()
        dist = {"night_footfall_density": sorted(r["footfall_21_24"] / 1e5 for r in rows),
                "night_sales_density": sorted(r["sales_21_24"] / 1e5 for r in rows)}
        place_tier._ref = {"rows": rows, "by_code": {r["code"]: r for r in rows}, "dist": dist}
        place_tier._median["fx"] = place_tier.busy_score(rows[5])
        self.today = date(2026, 12, 18)

    def tearDown(self):
        place_tier.reset()

    def t(self, code, poi=None, anchor=False):
        return place_tier.classify("fx", {"alley_code": code}, poi or {}, anchor=anchor, today=self.today)

    def test_score_is_monotone_percentile(self):
        s = [place_tier.busy_score(place_tier._ref["by_code"][f"A{i}"]) for i in range(10)]
        self.assertEqual(s, sorted(s))
        self.assertTrue(all(0 <= v <= 1 for v in s))

    def test_hot_top_band_and_anchor(self):
        self.assertEqual(self.t("A9")["tier"], "hot")
        self.assertEqual(self.t("A5", anchor=True)["tier"], "hot")   # 이미 밤 상권(앵커)

    def test_hidden_below_area_median_with_quality(self):
        r = self.t("A1", {"since": "2019-01-01"})
        self.assertEqual(r["tier"], "hidden")
        self.assertIn("덜 알려진", r["why"])

    def test_never_hidden_when_closed_dark_new_or_unknown(self):
        self.assertEqual(self.t("CLOSED")["tier"], "normal")                # 폐업률 높음
        self.assertEqual(self.t("DARK")["tier"], "normal")                  # 밤 영업 근거 없음
        self.assertEqual(self.t("A1", {"since": "2026-10-01"})["tier"], "normal")   # 영업 1년 미만
        self.assertEqual(self.t("NOPE")["tier"], "normal")                  # 자료 없음 → 평점을 지어내지 않는다
        self.assertEqual(self.t("A6")["tier"], "normal")                    # 중앙값 위, 상위 20% 아래

    def test_labels(self):
        self.assertEqual(place_tier.label("hidden"), "숨은 핫플")
        self.assertEqual(place_tier.label("hot"), "핫플")
        self.assertIsNone(place_tier.label("normal"))


class DiscountMath(unittest.TestCase):
    def test_hidden_band(self):
        self.assertEqual(place_tier.stop_discount(0.05, "hidden", True), (0.2, 0.05))
        self.assertEqual(place_tier.stop_discount(0.25, "hidden", True), (0.25, 0.25))
        self.assertEqual(place_tier.stop_discount(0.3, "hidden", False), (0.3, 0.3))

    def test_hot_is_the_trade(self):
        self.assertEqual(place_tier.stop_discount(0.2, "hot", True), (0.1, 0.05))   # 숨은 핫플이 있어 10%
        self.assertEqual(place_tier.stop_discount(0.2, "hot", False), (0.05, 0.05))  # 없으면 5%
        self.assertEqual(place_tier.stop_discount(0.0, "hot", True), (0.1, 0.0))

    def test_normal_unchanged(self):
        self.assertEqual(place_tier.stop_discount(0.15, "normal", True), (0.15, 0.15))
        self.assertEqual(place_tier.stop_discount(0.3, None, False, activity_cap=0.2), (0.2, 0.2))


def _event():
    evs = [e for e in data.events("jamsil") if (e.get("expected_attendance") or 0) >= 5000
           and geo.parse_iso(e["end"]).hour >= 19]
    return sorted(evs, key=lambda e: (e["start"], e["id"]))[0]


class MixRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.base = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "duration_min": 180,
                    "party_size": 2}
        cls.reqs = [dict(cls.base, prefs=p) for p in ([], ["술"], ["맛집"], ["카페"])]
        with mock.patch.dict(os.environ, {"NCHALO_MIX_RULE": "0"}):
            cls.before = [p for r in cls.reqs for p in router.plan_packages(r, k=3)]
        cls.after = [p for r in cls.reqs for p in router.plan_packages(r, k=3)]

    @staticmethod
    def rate(pk):
        return sum(1 for p in pk if p["tier_mix"]["mixed"]) / len(pk)

    def test_mix_rate_rises(self):
        # 이른 종료 공연·막차 가드에서는 섞을 수 없는 안도 있다(가드를 풀지 않는다). 섞인 비율은 늘어야 한다
        self.assertGreater(self.rate(self.after), self.rate(self.before))

    def test_tier_on_paid_stops(self):
        for p in self.after:
            for s in p["stops"]:
                if s.get("item"):
                    self.assertIn(s.get("tier"), ("hot", "hidden", "normal"))

    def test_guards_hold(self):
        for p in self.after:
            m = p["meta"]
            last = [s for s in p["stops"] if s.get("kind") != "home"][-1]
            self.assertLessEqual(geo.parse_iso(last["depart"]), geo.parse_iso(m["t_limit"]) + timedelta(minutes=5))
            kinds = [s.get("poi_kind") for s in p["stops"][1:] if s.get("role") in ("poi", "spot")]
            self.assertEqual(len(kinds), len(set(kinds)))           # 종류 겹침 없음

    def test_minor_party_ends_by_22(self):
        req = {"area": "jamsil", "mode": "daily", "start": "2026-12-19T19:00:00+09:00", "duration_min": 240,
               "party_ages": {"adult": 1, "teen": 0, "child": 1}, "party_size": 2}
        for p in router.plan_packages(req, k=3):
            for s in p["stops"]:
                if s.get("item"):
                    self.assertLessEqual(s["depart"][11:16], "22:05", s["name"])   # 어린이 동행은 22시 전에 끝
                    self.assertNotEqual(s.get("poi_kind"), "bar")

    def test_prices_follow_tiers_and_funding_adds_up(self):
        for p in self.after:
            mixed = p["tier_mix"]["hidden"] > 0
            for s in p["stops"]:
                it = s.get("item")
                if not it:
                    continue
                if s["tier"] == "hidden":
                    self.assertTrue(0.2 <= it["discount_rate"] <= 0.3)
                if s["tier"] == "hot":
                    self.assertEqual(it["discount_rate"], 0.1 if mixed else min(it["discount_rate"], 0.05))
                self.assertEqual(it["split"]["shop"] + it["split"]["partner"], it["list"] - it["package"])
                # 콘솔 현행 할인 예산(externality)과 같은 규칙
                ci = (s.get("congestion") or {}).get("index", 0.4)
                self.assertEqual(place_tier.item_discount(s, ci, s.get("tier_mixed"))[0], it["discount_rate"])
            rows = [r for r in p["price"]["breakdown"] if r.get("split")]
            self.assertEqual(sum(r["split"]["shop"] + r["split"]["partner"] for r in rows),
                             sum(r["list"] - r["package"] for r in rows))

    def test_tier_line_plain(self):
        lines = [p["price"]["tier_line"] for p in self.after if p["price"].get("tier_line")]
        self.assertTrue(lines)
        for ln in lines:
            self.assertTrue(ln.startswith("숨은 핫플 "))
            self.assertIn("도 10% 싸게", ln)
            for bad in ("활성화되지 않은", "비활성", "죽은", "가상"):
                self.assertNotIn(bad, ln)

    def test_externality_uses_same_rule(self):
        import inspect
        self.assertIn("place_tier.item_discount", inspect.getsource(externality._heuristic_reward))


if __name__ == "__main__":
    unittest.main()
