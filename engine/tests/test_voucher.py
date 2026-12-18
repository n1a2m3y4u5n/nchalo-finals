"""금액권 모델(#698): 기본 액면, 액면 바꾸기 계산, 엔진 패키지에 금액권이 붙는지, 예약에 액면이 남는지."""
import json
import unittest

from engine import router, voucher
from engine.tests.test_revise import REQ


class Defaults(unittest.TestCase):
    def test_options_by_kind(self):
        self.assertEqual(voucher.options("restaurant"), [10000, 15000, 20000])
        self.assertEqual(voucher.options("bar"), [15000, 20000, 30000])
        self.assertEqual(voucher.options("cafe"), [5000, 8000, 10000])
        self.assertEqual(voucher.options("dessert"), [5000, 8000, 10000])
        self.assertEqual(voucher.options("escape_room"), [])

    def test_default_follows_budget(self):
        self.assertEqual(voucher.default_face("restaurant", 50000), 15000)
        self.assertEqual(voucher.default_face("restaurant", 20000), 10000)
        self.assertEqual(voucher.default_face("restaurant", 90000), 20000)
        self.assertEqual(voucher.default_face("bar", 50000), 20000)
        self.assertEqual(voucher.default_face("cafe", 50000), 5000)
        self.assertEqual(voucher.default_face("cafe", 20000), 5000)

    def test_label(self):
        self.assertEqual(voucher.label(15000), "금액권 1.5만 원")
        self.assertEqual(voucher.label(20000), "금액권 2만 원")
        self.assertEqual(voucher.label(8000), "금액권 8,000원")

    def test_source_is_recorded(self):
        doc = json.loads(voucher.DATA.read_text(encoding="utf-8"))
        self.assertIn("참가격", doc["source"])
        self.assertTrue(all(m.get("month") and m.get("won") for m in doc["menus"]))


class InPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkgs = router.plan_packages(dict(REQ), 3)

    @unittest.skipUnless(router.VOUCHERS, '금액권을 끈 동안(12-19)')
    def test_food_stops_get_a_voucher_activities_do_not(self):
        n = 0
        for p in self.pkgs:
            for s in p["stops"]:
                it = s.get("item")
                if not it:
                    continue
                if voucher.is_voucher_kind(s.get("poi_kind")):
                    n += 1
                    v = it["voucher"]
                    self.assertIn(v["face"], v["options"])
                    self.assertEqual(it["list"], v["face"])
                    self.assertTrue(it["name"].startswith("금액권"))
                    self.assertNotIn("세트", it["name"])
                    self.assertEqual(v["line"], "금액권 · 메뉴는 가게에서 자유롭게 골라요")
                else:
                    self.assertNotIn("voucher", it)
        self.assertGreater(n, 0)

    def test_discount_is_on_face_value(self):
        for p in self.pkgs:
            for s in p["stops"]:
                it = s.get("item") or {}
                if it.get("voucher"):
                    self.assertEqual(it["package"], voucher.pay_of(it["list"], it["discount_rate"]))
                    self.assertEqual(it["split"]["shop"] + it["split"]["partner"], it["list"] - it["package"])

    def test_apply_faces_updates_rows_and_totals(self):
        p = self.pkgs[0]
        faces = {s["order"]: s["item"]["voucher"]["options"][-1] for s in p["stops"]
                 if (s.get("item") or {}).get("voucher")}
        q = voucher.apply_faces(p, faces)
        pr = q["price"]
        self.assertEqual(pr["list_total"], sum(b["list"] for b in pr["breakdown"]))
        self.assertEqual(pr["package_total"], sum(b["package"] for b in pr["breakdown"]))
        self.assertGreaterEqual(pr["package_total"], p["price"]["package_total"])
        for s in q["stops"]:
            v = (s.get("item") or {}).get("voucher")
            if v:
                self.assertEqual(s["item"]["list"], v["face"])
                self.assertEqual(v["face"], faces[s["order"]])
        # 원본은 그대로, 선택지에 없는 값은 무시
        self.assertEqual(voucher.apply_faces(p, {k: 12345 for k in faces})["price"], p["price"])


if __name__ == "__main__":
    unittest.main()
