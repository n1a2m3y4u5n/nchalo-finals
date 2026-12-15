"""data 로더, 요금·가격·동적 할인."""
import unittest

from engine import data, pricing


class TestData(unittest.TestCase):
    def test_load_all_files(self):
        for n in ["areas", "places", "alleys", "alley_features_all", "pois", "transit", "safety",
                  "hourly_profiles", "events", "od_demand", "sources"]:
            v = data.load(n)
            self.assertTrue(v, n)
            self.assertIn(data.source_of(n), ("data", "fixture"))

    def test_schema_jamsil(self):
        self.assertTrue((data.fixtures_dir() / "_meta.json").is_file())
        a = data.alleys("jamsil")
        self.assertGreaterEqual(len(a), 20)
        for k in ("code", "name", "type", "lat", "lng", "stores", "night_stores", "night_sales_share",
                  "category_sales", "residential_ratio"):
            self.assertIn(k, a[0])
        t = data.transit()
        self.assertEqual(len(t["subway"][0]["hourly"]["weekday"]), 24)
        for e in data.events():
            self.assertIn("source", e)          # sample(가상) 또는 실제 문화행사 출처

    def test_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            data.load("no_such_file_xyz")
        with self.assertRaises(KeyError):
            data.event("ev-nope")


class TestPricing(unittest.TestCase):
    def test_taxi_2330_30km(self):
        # 30km·55분·23:30(할증 40%): 저속 12.5분 중 기본거리 몫을 뺀 11.8분 → 24×100,
        # 거리 30 − 저속 1.58 − 기본 1.6 = 26.8km → 205×100. (4,800 + 20,500 + 2,400) × 1.4 = 38,780 → 38,800원
        fare = pricing.taxi_fare(30.0, 55.0, "2026-12-12T23:30:00+09:00")
        self.assertEqual(fare, 38800)
        self.assertTrue(37000 <= fare <= 40000)   # concept §7: 약 39,000원

    def test_base_and_surcharge(self):
        self.assertEqual(pricing.taxi_fare(1.0, 3.0, "2026-12-12T14:00:00+09:00"), 4800)
        self.assertEqual(pricing.taxi_fare(1.0, 3.0, "2026-12-12T22:30:00+09:00"), 5800)   # 20%
        self.assertEqual(pricing.taxi_fare(1.0, 3.0, "2026-12-13T00:30:00+09:00"), 6700)   # 40%
        self.assertEqual(pricing.night_surcharge("2026-12-13T02:30:00+09:00"), 0.2)
        self.assertEqual(pricing.night_surcharge("2026-12-13T04:30:00+09:00"), 0.0)
        self.assertEqual(pricing.night_surcharge("2026-12-12T21:59:00+09:00"), 0.0)

    def test_monotone_and_large(self):
        t = "2026-12-12T14:00:00+09:00"
        fares = [pricing.taxi_fare(km, km / 30 * 60, t) for km in (2, 5, 10, 20)]
        self.assertEqual(fares, sorted(fares))
        self.assertGreater(pricing.taxi_fare(10, 25, t, "대형"), pricing.taxi_fare(10, 25, t, "중형"))
        self.assertTrue(pricing.FARES["대형"]["assumption"])
        self.assertGreater(pricing.taxi_fare(5, 40, t), pricing.taxi_fare(5, 8, t))   # 저속 시간요금

    def test_price_package_concept_example(self):
        items = [{"name": "골목 주점 1인 세트", "list": 22000, "package": 17600, "funded_by": "가게 20%"},
                 {"name": "골목 디저트 카페", "list": 7000, "package": 5600, "funded_by": "가게 20%"},
                 {"name": "따릉이 1시간권", "list": 1000, "package": 0, "funded_by": "제휴·정책 지원"},
                 {"name": "서비스 이용료", "list": 0, "package": 1500, "funded_by": ""}]
        p = pricing.price_package(items, {"fare_solo": 39000, "fare_each": 17000, "group_size": 3})
        self.assertEqual(p["list_total"], 69000)
        self.assertEqual(p["package_total"], 41700)
        self.assertEqual(p["saving"], 27300)
        self.assertAlmostEqual(p["saving_rate"], 0.396, places=3)
        self.assertEqual(len(p["breakdown"]), 5)

    def test_dynamic_discount(self):
        self.assertEqual(pricing.dynamic_discount(0.5, 60), 0.2)
        vals = [pricing.dynamic_discount(ci, 50) for ci in (0.0, 0.3, 0.6, 0.9, 1.0)]
        self.assertEqual(vals, sorted(vals, reverse=True))
        self.assertLessEqual(pricing.dynamic_discount(0.0, 100), 0.3)
        self.assertGreaterEqual(pricing.dynamic_discount(1.0, 0), 0.0)
        self.assertGreaterEqual(pricing.dynamic_discount(0.4, 90), pricing.dynamic_discount(0.4, 10))


if __name__ == "__main__":
    unittest.main()
