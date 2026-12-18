"""택시 귀가 선택지의 도로 선(home_options[i].path): 카카오모빌리티 길찾기 응답(녹화 fixture)으로만. 네트워크 없음."""
import copy
import json
import os
from datetime import datetime, timedelta
import unittest
from pathlib import Path
from unittest import mock

from engine import alley_score, carplan, homecar, live_transit, router, transit_route
from engine.tests.test_live_transit import HOME, _event
from engine.tests.test_transit_route import bang_i_magok
from server import mobility

FX = json.loads((Path(__file__).parent / "fixtures" / "kakao_navi_daehakro_magok.json").read_text(encoding="utf-8"))
ENV = {"KAKAO_REST_API_KEY": "fake-kakao", "NCHALO_DB_PATH": ":memory:"}


class Parse(unittest.TestCase):
    def test_path_is_simplified_lat_lng(self):
        raw = sum(len(r["vertexes"]) // 2 for s in FX["routes"][0]["sections"] for r in s["roads"])
        got = mobility.parse_directions(FX)
        self.assertGreater(raw, 300)
        path = got["path"]
        self.assertLessEqual(len(path), 300)
        self.assertGreater(len(path), 50)
        lat, lng = path[0]
        self.assertTrue(37 < lat < 38 and 126 < lng < 128)           # [lat, lng] 순서
        self.assertAlmostEqual(path[0][0], 37.58259, delta=0.002)       # 대학로 출발점
        self.assertAlmostEqual(path[-1][1], 126.833, delta=0.002)       # 마곡 도착점
        self.assertEqual((got["distance_m"], got["duration_s"], got["taxi_won"]), (22799.0, 4879.0, 28100))

    def test_no_roads_no_path(self):
        j = {"routes": [{"result_code": 0, "summary": {"distance": 1000, "duration": 300, "fare": {"taxi": 4800}}}]}
        self.assertNotIn("path", mobility.parse_directions(j))


class Cache(unittest.TestCase):
    def setUp(self):
        mobility.clear_cache()

    def test_cache_hit_within_50m_and_hour(self):
        calls = []

        def fake(url, headers=None, timeout=None):
            calls.append(timeout)
            return FX
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", fake):
            a = mobility.directions((37.5826, 127.0027), (37.5600, 126.8330))
            b = mobility.directions((37.58262, 127.00272), (37.56003, 126.83302))   # 몇 m 옆
            c = mobility.directions((37.5926, 127.0027), (37.5600, 126.8330))        # 1km 옆은 새 호출
        self.assertEqual(a, b)
        self.assertTrue(a["path"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], 2.5)
        self.assertTrue(c["path"])

    def test_disk_cache_survives_memory_clear(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            env = dict(ENV, NCHALO_DB_PATH=str(Path(d) / "x.db"))
            n = []
            with mock.patch.dict(os.environ, env), mock.patch.object(mobility, "_http_get",
                                                                      lambda *a, **k: n.append(1) or FX):
                mobility.directions((37.5826, 127.0027), (37.56, 126.833))
                mobility.clear_cache()
                got = mobility.directions((37.5826, 127.0027), (37.56, 126.833))
            self.assertEqual(len(n), 1)
            self.assertTrue(got["path"])


class Future(unittest.TestCase):
    """출발이 먼 미래면 미래 길찾기(departure_time, KST)를 먼저 묻고, 안 되면 현재 길찾기 + 밤 소요 시간 상한."""
    A, B = (37.5133, 127.1002), (37.5600, 126.8330)          # 잠실 → 마곡

    def setUp(self):
        mobility.clear_cache()
        self.dep = (datetime.now(mobility.KST) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)

    def test_future_endpoint_with_departure_time(self):
        urls = []
        slow = copy.deepcopy(FX)
        slow["routes"][0]["summary"]["duration"] = 3000          # 미래 길찾기 값은 그대로 쓴다(상한 없음)

        def fake(url, headers=None, timeout=None):
            urls.append(url)
            return slow
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", fake):
            got = mobility.directions(self.A, self.B, self.dep.isoformat())
        self.assertEqual(len(urls), 1)
        self.assertIn("/v1/future/directions?", urls[0])
        self.assertIn("departure_time=" + self.dep.strftime("%Y%m%d%H%M"), urls[0])
        self.assertEqual(got["duration_s"], 3000.0)

    def test_fallback_to_current_and_cap(self):
        urls = []

        def fake(url, headers=None, timeout=None):
            urls.append(url)
            if "/future/" in url:
                raise PermissionError("not_approved")
            return FX                                             # 현재 교통: 4879초(81분)
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", fake),                 self.assertLogs("nchalo.server", "WARNING"):
            got = mobility.directions(self.A, self.B, self.dep.isoformat())
        self.assertEqual(len(urls), 2)
        self.assertNotIn("/future/", urls[1])
        cap = mobility._night_cap_s(self.A, self.B)
        self.assertLess(got["duration_s"], 4879)
        self.assertAlmostEqual(got["duration_s"], cap, delta=1)
        self.assertTrue(got["path"])

    def test_soon_departure_uses_current_endpoint_uncapped(self):
        urls = []
        soon = (datetime.now(mobility.KST) + timedelta(minutes=2)).isoformat()

        def fake(url, headers=None, timeout=None):
            urls.append(url)
            return FX
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", fake):
            got = mobility.directions(self.A, self.B, soon)
            none = mobility.directions((37.4, 127.0), self.B)
        self.assertTrue(all("/future/" not in u for u in urls))
        self.assertEqual((got["duration_s"], none["duration_s"]), (4879.0, 4879.0))

    def test_hour_in_cache_key(self):
        n = []
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", lambda *a, **k: n.append(1) or FX):
            mobility.directions(self.A, self.B, self.dep.isoformat())
            mobility.directions(self.A, self.B, (self.dep + timedelta(minutes=20)).isoformat())   # 같은 시 → 적중
            mobility.directions(self.A, self.B, (self.dep + timedelta(hours=1)).isoformat())      # 다음 시 → 새 호출
        self.assertEqual(len(n), 2)


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        live_transit.set_fetcher()

    def setUp(self):
        mobility.clear_cache()
        homecar._memo.clear()
        transit_route.set_fetcher(lambda o, d, dep: bang_i_magok())

    def tearDown(self):
        transit_route.set_fetcher()
        carplan.set_fetchers()
        homecar._memo.clear()

    def _taxi(self, http):
        carplan.set_fetchers(directions=mobility.directions)
        with mock.patch.dict(os.environ, ENV), mock.patch.object(mobility, "_http_get", http):
            p = router.plan_packages(self.req, k=1)[0]
        hp = p["home_plan"]
        self.assertNotIn("_taxi_path", hp)                       # 임시 값은 응답에 남지 않는다
        self.assertIsNone(hp["car"].get("geometry"))
        self.assertNotIn("path", hp["car"])
        return next(o for o in hp["home_options"] if o["kind"] == "taxi")

    def test_taxi_option_has_road_path(self):
        o = self._taxi(lambda url, headers=None, timeout=None: FX)
        self.assertEqual(o["source"], "kakao_navi")
        self.assertEqual(o["fare_won"], 28100)
        self.assertEqual(o["total_min"], 81)                       # 4879초
        self.assertGreater(len(o["path"]), 50)
        self.assertLessEqual(len(o["path"]), 300)
        self.assertEqual(o["sections"][0]["path"], o["path"])
        self.assertNotIn("fare_approx", o)

    def test_failure_falls_back_to_estimate_without_path(self):
        def boom(url, headers=None, timeout=None):
            raise TimeoutError()
        with self.assertLogs("nchalo.server", "WARNING"):
            o = self._taxi(boom)
        self.assertEqual(o["source"], "estimate")
        self.assertNotIn("path", o)
        self.assertNotIn("path", o["sections"][0])
        self.assertTrue(o["fare_approx"])

    def test_no_key_never_calls(self):
        carplan.set_fetchers(directions=mobility.directions)
        with mock.patch.dict(os.environ, dict(ENV, KAKAO_REST_API_KEY="")), \
                mock.patch.object(mobility, "_http_get", side_effect=AssertionError("호출하면 안 됨")):
            p = router.plan_packages(self.req, k=1)[0]
        self.assertEqual(p["home_plan"]["home_options"][-1]["source"], "estimate")
