"""임시 지역 로컬 보행망(#404): Overpass 는 전부 가짜(네트워크 없음)."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from engine import hooks_walknet, localwalk, walknet

AREA = "g_37582_127002"            # 대학로 근처
LAT0, LNG0 = 37.5822, 127.0019
A = {"lat": LAT0 - 0.002, "lng": LNG0 - 0.0025}
B = {"lat": LAT0 + 0.002, "lng": LNG0 + 0.0025}


def grid_osm():
    """3×3 격자 도로(동서 3줄은 residential, 남북 3줄은 보도), 대각선 하나는 보행 불가(foot=no)."""
    els, nid = [], 1
    node = {}
    for i in range(3):
        for j in range(3):
            node[(i, j)] = nid
            els.append({"type": "node", "id": nid, "lat": LAT0 + (i - 1) * 0.002, "lon": LNG0 + (j - 1) * 0.0025})
            nid += 1
    wid = 100
    for i in range(3):
        els.append({"type": "way", "id": wid, "nodes": [node[(i, j)] for j in range(3)], "tags": {"highway": "residential", "name": f"가로{i}"}})
        wid += 1
    for j in range(3):
        els.append({"type": "way", "id": wid, "nodes": [node[(i, j)] for i in range(3)], "tags": {"highway": "footway", "footway": "sidewalk"}})
        wid += 1
    els.append({"type": "way", "id": wid, "nodes": [node[(0, 0)], node[(2, 2)]], "tags": {"highway": "residential", "foot": "no"}})
    return {"osm3s": {"timestamp_osm_base": "2026-12-18T00:00:00Z"}, "elements": els}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"NCHALO_LOCALWALK_DISABLE": "0", "NCHALO_WALKNET_CACHE": self.tmp.name})
        self.env.start()
        localwalk.reset()
        walknet.reset_cache()
        self.posts = []

        def fake(endpoint, query, timeout):
            self.posts.append((endpoint, query))
            return json.dumps(grid_osm())
        self.http = mock.patch.object(localwalk, "_http_post", fake)
        self.http.start()
        self.gap = mock.patch.object(localwalk, "GAP_S", 0.0)
        self.gap.start()

    def tearDown(self):
        self.gap.stop()
        self.http.stop()
        self.env.stop()
        walknet.reset_cache()
        localwalk.reset()
        self.tmp.cleanup()

    def wait_ready(self, area, secs=10.0):
        t = time.time()
        while time.time() - t < secs and not localwalk.ready(area):
            time.sleep(0.05)


class Build(Base):
    def test_build_makes_walknet_file_and_walknet_routes_on_it(self):
        out = localwalk.build_now(AREA)
        self.assertEqual(out.parent, localwalk.cache_dir())
        self.assertEqual(len(self.posts), 1)                      # 지역당 Overpass 질의 1개
        self.assertIn("highway", self.posts[0][1])
        obj = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(obj["area"], AREA)
        self.assertEqual(obj["stats"]["source"], "localwalk")
        r = walknet.shortest_path(AREA, (A["lat"], A["lng"]), (B["lat"], B["lng"]))
        self.assertFalse(r["approximate"])
        self.assertGreater(len(r["line"]), 2)
        self.assertGreater(r["distance_km"], 0.55)               # 격자 길을 따라가므로 직선(약 0.5km)보다 길다
        self.assertEqual(localwalk.find_ready((A["lat"], A["lng"]), (B["lat"], B["lng"])), AREA)

    def test_second_build_does_not_ask_overpass_again(self):
        localwalk.build_now(AREA)
        localwalk.build_now(AREA)
        self.assertEqual(len(self.posts), 1)

    def test_mirror_fallback_one_attempt_each(self):
        calls = []

        def fake(endpoint, query, timeout):
            calls.append(endpoint)
            if len(calls) == 1:
                raise TimeoutError("slow")
            return json.dumps(grid_osm())
        with mock.patch.object(localwalk, "_http_post", fake):
            localwalk.build_now(AREA)
        self.assertEqual(calls, localwalk.ENDPOINTS[:2])

    def test_all_mirrors_failing_raises_after_one_try_each(self):
        calls = []

        def boom(endpoint, query, timeout):
            calls.append(endpoint)
            raise OSError("down")
        with mock.patch.object(localwalk, "_http_post", boom):
            with self.assertRaises(RuntimeError):
                localwalk.build_now(AREA)
        self.assertEqual(calls, localwalk.ENDPOINTS)
        self.assertFalse(localwalk.ready(AREA))

    def test_no_walkable_ways_is_error(self):
        els = [{"type": "node", "id": 1, "lat": 37.5, "lon": 127.0}, {"type": "node", "id": 2, "lat": 37.5, "lon": 127.001},
               {"type": "way", "id": 3, "nodes": [1, 2], "tags": {"highway": "residential", "access": "private"}}]
        with self.assertRaises(ValueError):
            localwalk.graph_from_osm(AREA, localwalk.bbox_of(AREA), els)

    def test_bbox_and_ids(self):
        b = localwalk.bbox_of(AREA)
        self.assertAlmostEqual((b[0] + b[1]) / 2, 37.582, places=4)
        self.assertIsNone(localwalk.bbox_of("jamsil"))
        self.assertEqual(localwalk.temp_id(LAT0, LNG0), AREA)

    def test_cache_dir_defaults_next_to_db(self):
        with mock.patch.dict(os.environ, {"NCHALO_WALKNET_CACHE": "", "NCHALO_DB_PATH": os.path.join(self.tmp.name, "x", "nchalo.db")}):
            self.assertEqual(localwalk.cache_dir().name, "walknet_cache")
            self.assertEqual(localwalk.cache_dir().parent.name, "x")


class Async(Base):
    def test_request_build_runs_in_background_once(self):
        self.assertEqual(localwalk.request_build(AREA), "queued")
        self.assertIn(localwalk.request_build(AREA), ("queued", "building", "ready"))
        self.wait_ready(AREA)
        self.assertTrue(localwalk.ready(AREA))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(localwalk.request_build(AREA), "ready")

    def test_failure_cools_down_instead_of_retrying(self):
        with mock.patch.object(localwalk, "_http_post", side_effect=OSError("down")) as m:
            localwalk.request_build(AREA)
            t = time.time()
            while time.time() - t < 10 and localwalk.status(AREA) != "failed":
                time.sleep(0.05)
            n = m.call_count
            self.assertEqual(localwalk.request_build(AREA), "cooldown")
            self.assertEqual(m.call_count, n)

    def test_disabled_and_bad_ids(self):
        with mock.patch.dict(os.environ, {"NCHALO_LOCALWALK_DISABLE": "1"}):
            self.assertEqual(localwalk.request_build(AREA), "disabled")
        self.assertEqual(localwalk.request_build("jamsil"), "bad")
        self.assertEqual(self.posts, [])

    def test_walknet_missing_file_for_temp_area_requests_build(self):
        with self.assertRaises(walknet.WalknetUnavailable):
            walknet.shortest_path(AREA, (LAT0, LNG0), (LAT0 + 0.001, LNG0))
        self.wait_ready(AREA)
        self.assertTrue(localwalk.ready(AREA))


class RouteHook(Base):
    def test_route_temp_area_straight_first_then_local_net(self):
        r = hooks_walknet.route({"area": AREA, "a": A, "b": B})          # 첫 호출: 아직 없음 -> 직선 근사 + 빌드 예약
        self.assertTrue(r["fallback"])
        self.wait_ready(AREA)
        r = hooks_walknet.route({"area": AREA, "a": A, "b": B})
        self.assertFalse(r["fallback"])
        self.assertEqual(r["source"], "osm-local")
        self.assertGreater(len(r["line"]), 2)

    def test_route_auto_finds_ready_net_covering_both_points(self):
        localwalk.build_now(AREA)
        r = hooks_walknet.route({"area": "auto", "a": A, "b": B})
        self.assertFalse(r["fallback"])
        self.assertEqual(r["source"], "osm-local")

    def test_walk_leg_for_temp_area_gets_routed_leg(self):
        localwalk.build_now(AREA)
        leg = hooks_walknet.walk_leg(AREA, (A["lat"], A["lng"]), (B["lat"], B["lng"]))
        self.assertTrue(leg["routed"])
        self.assertGreater(len(leg["line"]), 2)


if __name__ == "__main__":
    unittest.main()
