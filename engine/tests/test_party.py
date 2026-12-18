"""일행 연령 구성(#379): 청소년·어린이가 있으면 술 중심 가게 제외, 어린이는 일찍 끝내기, 연령별 교통카드 요금."""
import unittest

from engine import party, router

BASE = {"area": "mapo", "mode": "daily", "start": "2026-12-18T19:30:00+09:00", "duration_min": 240,
        "prefs": ["술"], "home": {"lat": 37.60, "lng": 127.03, "name": "집"}}


def plan(ages=None, **kw):
    r = dict(BASE, **kw)
    if ages is not None:
        r["party_ages"] = ages
    return router.plan_packages(r, k=5)


def kinds(pk):
    return {s.get("poi_kind") for p in pk for s in p["stops"]}


def subway_each(p):
    return next(b["package"] for b in p["price"]["breakdown"] if b["name"].startswith("귀가 지하철"))


class PartyAges(unittest.TestCase):
    def test_total_compat(self):
        a = party.normalize(None, 3)
        self.assertEqual(a, {"adult": 3, "teen": 0, "child": 0})
        pk = plan(party_size=3)
        self.assertEqual(pk[0]["meta"]["party_size"], 3)
        self.assertEqual(pk[0]["meta"]["party_ages"], {"adult": 3, "teen": 0, "child": 0})
        # party_ages 가 있으면 합계가 party_size 를 이긴다
        pk = plan({"adult": 2, "teen": 1, "child": 0}, party_size=5)
        self.assertEqual(pk[0]["meta"]["party_size"], 3)

    def test_adults_only_unchanged(self):
        a, b = plan(), plan({"adult": 2, "teen": 0, "child": 0})
        self.assertEqual([p["stops"] for p in a], [p["stops"] for p in b])
        self.assertIn("bar", kinds(a))                      # 기준: 어른끼리 술 취향이면 술집이 들어간다
        self.assertNotIn("party_rules", a[0]["meta"])

    def test_teen_has_no_bars(self):
        pk = plan({"adult": 2, "teen": 1, "child": 0})
        self.assertTrue(pk)
        self.assertNotIn("bar", kinds(pk))
        self.assertIn("no_bars", pk[0]["meta"]["party_rules"])
        self.assertTrue(any("술 중심 가게" in x and "청소년보호법" in x for x in pk[0]["explain"]))
        # 어린이만 있어도(보호자 동행) 같다
        self.assertNotIn("bar", kinds(plan({"adult": 1, "teen": 0, "child": 1})))

    def test_alcohol_words_on_restaurants(self):
        self.assertTrue(party.is_alcohol_centred({"kind": "restaurant", "name": "목포 포차"}))
        self.assertTrue(party.is_alcohol_centred({"kind": "bar", "name": "가게"}))
        self.assertFalse(party.is_alcohol_centred({"kind": "cafe", "name": "카페"}))

    def test_child_finishes_earlier(self):
        base_end = max(p["meta"]["natural_end"] for p in plan({"adult": 2, "teen": 0, "child": 0}))
        pk = plan({"adult": 2, "teen": 0, "child": 1})
        self.assertGreater(base_end[11:16], "22:30")
        for p in pk:
            self.assertLessEqual(p["meta"]["natural_end"][11:16], "22:05")   # 22:00 + 허용 5분
        self.assertIn("child_early_end", pk[0]["meta"]["party_rules"])
        self.assertTrue(any("22:30" in x and "가정" in x for x in pk[0]["explain"]))
        # 청소년만 있으면 늦은 종료는 그대로(어린이 규칙만 시각을 당긴다)
        self.assertGreater(max(p["meta"]["natural_end"] for p in plan({"adult": 2, "teen": 1, "child": 0}))[11:16], "22:30")

    def test_child_late_start_keeps_90_min(self):
        pk = plan({"adult": 1, "teen": 0, "child": 1}, start="2026-12-18T22:30:00+09:00")
        for p in pk:
            self.assertEqual(p["meta"]["t_limit"][11:16], "00:00")          # 22:30 + 90분

    def test_transit_fares_by_age(self):
        f = party.fares({"adult": 2, "teen": 1, "child": 1}, 1550)
        self.assertEqual((f["adult"], f["teen"], f["child"]), (1550, 1000, 600))
        self.assertEqual(f["total"], 1550 * 2 + 1000 + 600)
        pk = plan({"adult": 2, "teen": 1, "child": 1})
        p = next(p for p in pk if (p.get("home_plan") or {}).get("mode") == "subway")
        self.assertEqual(p["meta"]["transit_fare"]["total"], 4700)
        # 1인 가격 × 인원 = 합계(10원 반올림 범위)
        self.assertLessEqual(abs(subway_each(p) * 4 - 4700), 20)
        self.assertTrue(any("교통카드 기준 성인 1,550원" in x for x in p["explain"]))
        # 어른만이면 성인 요금 그대로
        a = next(p for p in plan() if (p.get("home_plan") or {}).get("mode") == "subway")
        self.assertEqual(subway_each(a), 1550)


if __name__ == "__main__":
    unittest.main()
