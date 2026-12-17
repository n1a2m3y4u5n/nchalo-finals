"""서울 어디서나 기본 모드(basicplan)에도 자차 귀가가 붙는다(#233, #230)."""
from engine import router
from engine.tests.test_anywhere import NOWON, _Base


class BasicCar(_Base):
    def test_car_home_in_basic_mode(self):
        pk = router.plan_packages(dict(self.req(NOWON, home={"lat": 37.60, "lng": 127.03, "name": "집"}),
                                       home_mode="car"), k=1)
        p = pk[0]
        self.assertEqual([s["kind"] for s in p["stops"][-2:]], ["car", "home"])
        self.assertEqual(p["home_plan"]["mode"], "designated")
        self.assertTrue(p["legs"][-1]["approx"])        # 키 없음 → 직선×1.35 근사
        self.assertIn("대리운전", [b["name"] for b in p["price"]["breakdown"]])
