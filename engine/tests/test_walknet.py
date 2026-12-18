"""O7 실제 보행 네트워크(OSM): 그래프 파일, A* 최단경로, 연결 함수(hooks_walknet)."""
import json
import os
import random
import time
import unittest
from unittest import mock

from engine import data, geo, hooks_walknet, router, walknet

STADIUM = {"lat": 37.5152, "lng": 127.0730}      # 잠실종합운동장
SAMJEON = {"lat": 37.5048, "lng": 127.0886}      # 삼전역 일대
LAKE = {"lat": 37.5112, "lng": 127.1028}         # 석촌호수 서호
AREAS = ("jamsil", "mapo", "yeouido")
HAS_GRAPH = all(walknet._path(a).is_file() for a in AREAS)


@unittest.skipUnless(HAS_GRAPH, "data/walknet_<area>.json 없음 (python -P app/pipeline/build_walknet.py)")
class TestGraphFiles(unittest.TestCase):
    def test_files_small_and_attributed(self):
        for a in AREAS:
            p = walknet._path(a)
            self.assertLessEqual(p.stat().st_size, 5 * 1024 * 1024, p.name)
            obj = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(obj["area"], a)
            self.assertIn("OpenStreetMap", obj["attribution"])
            E = obj["edges"]
            self.assertGreater(len(obj["nodes"]), 1000)
            for k in ("u", "v", "len", "kind", "hw", "lit", "safe", "park", "river", "geom"):
                self.assertEqual(len(E[k]), len(E["u"]), k)
            self.assertTrue(all(0.0 <= x <= 1.0 for x in E["lit"]))
            self.assertTrue(all(x > 0 for x in E["len"]))

    def test_sources_v2_has_osm_attribution(self):
        rows = json.loads((data.data_dir() / "sources_v2.json").read_text(encoding="utf-8"))
        files = {r["file"]: r for r in rows}
        for a in AREAS:
            ds = files[f"walknet_{a}.json"]["datasets"]
            self.assertTrue(any(d.get("attribution") == "© OpenStreetMap contributors (ODbL)" for d in ds))

    def test_info(self):
        i = walknet.info("jamsil")
        self.assertGreater(i["edges"], 1000)
        self.assertEqual(i["attribution"], walknet.ATTRIBUTION)


@unittest.skipUnless(HAS_GRAPH, "보행 네트워크 없음")
class TestShortestPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.walk = walknet.shortest_path("jamsil", STADIUM, SAMJEON, "walk")
        cls.night = walknet.shortest_path("jamsil", STADIUM, SAMJEON, "night_safe")

    def test_path_plausible_vs_straight_line(self):
        r = self.walk
        straight = geo.dist_km(STADIUM, SAMJEON)
        self.assertGreaterEqual(r["distance_km"], 1.1 * straight)
        self.assertLessEqual(r["distance_km"], 1.8 * straight)
        self.assertEqual(r["line"][0], [STADIUM["lat"], STADIUM["lng"]])
        self.assertEqual(r["line"][-1], [SAMJEON["lat"], SAMJEON["lng"]])
        self.assertGreater(len(r["line"]), 5)
        # 선 길이 = 보고 거리(단순화 오차 2% 이내), 4.5 km/h
        self.assertAlmostEqual(geo.line_length_km(r["line"]) / r["distance_km"], 1.0, delta=0.02)
        self.assertAlmostEqual(r["minutes"], r["distance_km"] / geo.WALK_KMH * 60, delta=0.2)
        self.assertFalse(r["approximate"])
        self.assertEqual(r["mode"], "walk")
        self.assertTrue(0.0 <= r["lit_ratio"] <= 1.0)

    def test_night_safe_is_at_least_as_lit(self):
        self.assertGreaterEqual(self.night["lit_ratio"], self.walk["lit_ratio"])
        self.assertGreaterEqual(self.night["distance_km"], self.walk["distance_km"] - 1e-6)

    def test_astar_matches_dijkstra_tree(self):
        R = random.Random(3)
        for area in AREAS:
            b = data.area(area)["bbox"]
            for _ in range(6):
                a = (R.uniform(b[0], b[1]), R.uniform(b[2], b[3]))
                c = (R.uniform(b[0], b[1]), R.uniform(b[2], b[3]))
                for mode in walknet.PUBLIC_MODES:
                    x = walknet.shortest_path(area, a, c, mode)
                    y = walknet.route_many(area, a, [c], mode)[0]
                    self.assertAlmostEqual(x["cost"], y["cost"], delta=max(0.5, 0.002 * x["cost"]))
                    self.assertAlmostEqual(x["distance_km"], y["distance_km"], delta=0.02)

    def test_symmetry_and_same_point(self):
        back = walknet.shortest_path("jamsil", SAMJEON, STADIUM, "walk")
        self.assertAlmostEqual(back["distance_km"], self.walk["distance_km"], delta=0.01)
        for same in (walknet.shortest_path("jamsil", LAKE, LAKE), walknet.route_many("jamsil", LAKE, [LAKE])[0]):
            self.assertEqual(same["distance_km"], 0)
            self.assertEqual(same["minutes"], 0)
            self.assertEqual(geo.line_length_km(same["line"]), 0)

    def test_snap_on_an_edge_in_dense_network(self):
        # 긴 간선 중간의 점. 주변 골목 끝점 표본 10개가 이 간선의 가장 가까운 표본보다 가깝다.
        p = (37.559418, 126.924837)
        snapped = walknet.snap("mapo", p)
        self.assertEqual(snapped["dist_m"], 0)
        self.assertEqual(geo.latlng(snapped), p)

    def test_errors(self):
        with self.assertRaises(ValueError):
            walknet.shortest_path("jamsil", STADIUM, SAMJEON, "fly")
        with self.assertRaises(ValueError):
            walknet.shortest_path("jamsil", STADIUM, {"lat": 37.60, "lng": 127.30}, "walk")   # 지역 밖 먼 곳
        with self.assertRaises(walknet.WalknetUnavailable):
            walknet.shortest_path("busan", STADIUM, SAMJEON)

    def test_performance_per_query(self):
        R = random.Random(11)
        b = data.area("jamsil")["bbox"]
        worst = 0.0
        for _ in range(20):
            a = (R.uniform(b[0], b[1]), R.uniform(b[2], b[3]))
            c = (R.uniform(b[0], b[1]), R.uniform(b[2], b[3]))
            for mode in walknet.PUBLIC_MODES:
                t = time.perf_counter()
                walknet.shortest_path("jamsil", a, c, mode)
                worst = max(worst, time.perf_counter() - t)
        self.assertLess(worst, 0.3)


@unittest.skipUnless(HAS_GRAPH, "보행 네트워크 없음")
class TestHooks(unittest.TestCase):
    def tearDown(self):
        hooks_walknet.uninstall()

    def test_leg_cache_uses_actual_endpoints_and_enabled_graph(self):
        nearby = (LAKE["lat"] + 0.000004, LAKE["lng"])
        hooks_walknet.walk_leg("jamsil", LAKE, SAMJEON)
        leg = hooks_walknet.walk_leg("jamsil", nearby, SAMJEON)
        self.assertEqual(leg["line"][0], list(nearby))
        with mock.patch.dict(os.environ, {"NCHALO_WALKNET_DISABLE": "1"}):
            self.assertIsNone(hooks_walknet.walk_leg("jamsil", LAKE, SAMJEON))

    def test_leg_between_routes_walk_legs(self):
        a, b = {"lat": 37.5133, "lng": 127.1000}, {"lat": 37.5080, "lng": 127.1060}
        base = router.leg_between("jamsil", a, b)
        r = hooks_walknet.leg_between("jamsil", a, b)
        self.assertEqual(base["mode"], "walk")
        self.assertEqual(r["mode"], "walk")
        self.assertTrue(r["routed"])
        self.assertGreater(len(r["line"]), 2)
        self.assertLess(r["distance_km"], 2.0 * geo.dist_km(a, b))
        for k in ("mode", "minutes", "distance_km", "line"):
            self.assertIn(k, r)

    def test_long_legs_keep_router_mode(self):
        a, b = STADIUM, {"lat": 37.5260, "lng": 127.1260}
        base = router.leg_between("jamsil", a, b)
        r = hooks_walknet.leg_between("jamsil", a, b)
        self.assertNotEqual(base["mode"], "walk")
        self.assertEqual(r, base)

    def test_fallback_when_graph_missing(self):
        with mock.patch.dict(os.environ, {"NCHALO_WALKNET_DISABLE": "1"}):
            self.assertFalse(hooks_walknet.available("jamsil"))
            a, b = {"lat": 37.5133, "lng": 127.1000}, {"lat": 37.5080, "lng": 127.1060}
            r = hooks_walknet.leg_between("jamsil", a, b)
            self.assertFalse(r["routed"])
            self.assertEqual(len(r["line"]), 2)
            fb = hooks_walknet.route({"area": "jamsil", "a": STADIUM, "b": SAMJEON})
            self.assertTrue(fb["fallback"])
            self.assertTrue(fb["approximate"])
        with mock.patch.object(walknet, "_path", lambda area: data.data_dir() / "no_such_walknet.json"):
            self.assertIsNone(hooks_walknet.walk_leg("jamsil", STADIUM, SAMJEON))

    def test_route_endpoint_helper(self):
        r = hooks_walknet.route({"area": "jamsil", "from": STADIUM, "to": SAMJEON, "mode": "night_safe"})
        self.assertFalse(r["fallback"])
        self.assertEqual(r["mode"], "night_safe")
        with self.assertRaises(ValueError):
            hooks_walknet.route({"area": "jamsil", "a": STADIUM})
        with self.assertRaises(ValueError):
            hooks_walknet.route({"area": "jamsil", "a": STADIUM, "b": SAMJEON, "mode": "drive"})
        with self.assertRaises(KeyError):
            hooks_walknet.route({"area": "busan", "a": STADIUM, "b": SAMJEON})

    def test_install_uninstall_and_plan(self):
        o_leg = router.leg_between
        st = hooks_walknet.install()
        self.assertTrue(st["leg_between"])
        hooks_walknet.install()                                   # 두 번 설치해도 원래 함수를 잃지 않는다
        ev = sorted(data.events("jamsil"), key=lambda e: -e["expected_attendance"])[0]
        pk = router.plan_packages({"area": "jamsil", "mode": "event", "event_id": ev["id"], "party_size": 2}, k=3)
        walk = [lg for p in pk for lg in p["legs"] if lg["mode"] == "walk"]
        if not walk:
            # 막차 가드레일로 짧아진 동선(특히 fixture)은 따릉이 한 구간뿐일 수 있다 → 짧은 도보 구간을 직접 확인
            walk = [router.leg_between("jamsil", STADIUM, {"lat": STADIUM["lat"] + 0.004, "lng": STADIUM["lng"]})]
        self.assertTrue(walk and all(lg["mode"] == "walk" and lg.get("routed") for lg in walk))
        self.assertTrue(all(len(lg["line"]) > 2 for lg in walk))     # 직선 2점이 아니라 OSM 선형
        st = hooks_walknet.uninstall()
        self.assertFalse(st["leg_between"])
        self.assertIs(router.leg_between, o_leg)


if __name__ == "__main__":
    unittest.main()
