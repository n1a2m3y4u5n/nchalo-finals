"""기본 모드 동선(#226): 3개 지역 밖 임시 지역에서 카카오 가게로 동선. 카카오 응답은 가짜(test_anywhere.fake_http)."""
import json
import unittest

from engine import anywhere, basicplan, data, router
from engine.tests.test_anywhere import GANGNAM, JAMSIL, NOWON, _Base, fake_http


class TestBasicPlan(_Base):
    def _check(self, center):
        pk = router.plan_packages(self.req(center), k=3)
        self.assertGreaterEqual(len(pk), 1)
        for p in pk:
            self.assertEqual(p["analysis_scope"], "basic")
            self.assertIn("last_train_known", p)
            self.assertTrue(all("approx" in lg for lg in p["legs"]))
            pois = [s for s in p["stops"] if s.get("role") == "poi" and not s.get("activity") and s.get("biz") != "LP·재즈바"]   # 놀거리는 activities.json 실제 장소
            self.assertTrue(pois)
            for s in pois:
                self.assertEqual(s["real_place"]["source"], "kakao")
                self.assertTrue(s["name"].startswith(("가게", "카페")))      # 카카오 실제 상호 그대로
            self.assertIsNone(p["dispersion"])
            self.assertIn(center["name"], p["title"])
            text = json.dumps(p, ensure_ascii=False)
            self.assertNotIn("잠재력", text)
        return pk

    def test_gangnam(self):
        pk = self._check(GANGNAM)
        self.assertTrue(pk[0]["last_train_known"])
        self.assertEqual(pk[0]["home_plan"]["station"], "강남")
        # 강남역 도시데이터 장소(1.5km 안) → 혼잡 표시가 붙는다
        st = [s for s in pk[0]["stops"] if s.get("role") == "poi" and not s.get("activity") and s.get("biz") != "LP·재즈바"][0]
        self.assertIsNotNone(st["congestion"])
        self.assertTrue(st["cong_code"])

    def test_nowon_with_home(self):
        pk = router.plan_packages(self.req(NOWON, home={"lat": 37.60, "lng": 127.03, "name": "집"}), k=2)
        self.assertTrue(pk)
        self.assertEqual(pk[0]["stops"][-1]["kind"], "home")
        self._check(NOWON)

    def test_congestion_null_far_from_citydata(self):
        far = {"lat": 37.6700, "lng": 127.1000, "name": "먼 곳"}              # 도시데이터 121곳에서 1.5km 밖
        pl, d = basicplan._nearest_place(far)
        self.assertGreater(d, 1.5)
        pk = self._check(far)
        for s in pk[0]["stops"]:
            if s.get("role") == "poi":
                self.assertIsNone(s["congestion"])
                self.assertIsNone(s["cong_code"])

    def test_unknown_last_train(self):
        data.seoul_stations = lambda: []
        pk = self._check(NOWON)
        self.assertFalse(pk[0]["last_train_known"])

    def test_deterministic(self):
        a = router.plan_packages(self.req(GANGNAM), k=3)
        anywhere.clear_cache()
        b = router.plan_packages(self.req(GANGNAM), k=3)
        self.assertEqual(json.dumps(a, sort_keys=True, default=str), json.dumps(b, sort_keys=True, default=str))

    def test_zero_candidates(self):
        anywhere._http_get = fake_http(count=0)
        with self.assertRaises(anywhere.PlanUnavailable) as cm:
            router.plan_packages(self.req(NOWON))
        self.assertEqual(cm.exception.code, "no_candidates")
        self.assertIn("찾지 못했어요", cm.exception.message)

    def test_core_identical(self):
        base = {"area": "jamsil", "mode": "daily", "start": "2026-12-15T19:00:00+09:00", "duration_min": 180,
                "party_size": 2, "budget_per_person": 60000, "prefs": [], "lang": "ko"}
        # 같은 지점을 직접 지정하든 자동 지역 판정을 거치든 동일한 핵심 지역 동선이어야 한다.
        a = router.plan_packages({**base, "start_point": JAMSIL}, k=2)
        b = router.plan_packages({**base, "area": "auto", "center": JAMSIL}, k=2)
        self.assertEqual(json.dumps(a, sort_keys=True, default=str), json.dumps(b, sort_keys=True, default=str))
        for p in b:
            self.assertEqual({k: p["stops"][0][k] for k in ("lat", "lng")}, JAMSIL)
        self.assertNotIn("analysis_scope", a[0])


if __name__ == "__main__":
    unittest.main()
