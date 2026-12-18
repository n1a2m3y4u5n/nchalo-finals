"""콘솔 실시간 현황 상대 지수(#550): /api/places?scale=area_night. scale 이 없으면 기존 응답 그대로."""
from __future__ import annotations

import unittest

from engine import congestion
from server.tests.helpers import Env


class ConsoleScaleTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        ns = self.env.engine._modules["congestion"]
        ns.night_reference = lambda codes, when, events=None: 60000.0   # 가짜 people_est=30000 → 0.5
        ns.rescale = congestion.rescale

    def tearDown(self):
        self.env.close()

    def test_default_is_unchanged(self):
        rows = {p["code"]: p["congestion"] for p in self.c.get("/api/places").json() if p["congestion"]}
        self.assertEqual(rows["POI109"]["index"], 0.8)
        self.assertEqual(rows["POI109"]["level"], "붐빔")
        for cg in rows.values():
            self.assertNotIn("index_own", cg)
            self.assertNotIn("scale", cg)

    def test_scale_param_uses_people_over_reference(self):
        rows = {p["code"]: p["congestion"] for p in self.c.get("/api/places?scale=area_night").json() if p["congestion"]}
        cg = rows["POI109"]
        self.assertEqual(cg["index"], 0.5)
        self.assertEqual(cg["index_own"], 0.8)
        self.assertEqual(cg["level"], "보통")
        self.assertEqual(cg["scale"], "area-night-max")
        self.assertEqual(cg["people_est"], 30000)
        # 기본 호출은 캐시가 섞이지 않는다
        again = {p["code"]: p["congestion"] for p in self.c.get("/api/places").json() if p["congestion"]}
        self.assertEqual(again["POI109"]["index"], 0.8)

    def test_scale_without_engine_support_falls_back(self):
        env = Env()
        try:
            rows = {p["code"]: p["congestion"] for p in env.client.get("/api/places?scale=area_night").json() if p["congestion"]}
            self.assertEqual(rows["POI109"]["index"], 0.8)
        finally:
            env.close()

    def test_bad_scale(self):
        self.assertEqual(self.c.get("/api/places?scale=nope").status_code, 422)


if __name__ == "__main__":
    unittest.main()
