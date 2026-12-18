"""걷는 길이 눈에 띄게 돌아가지 않게(#710): 끊긴 길 끝 잇기, 밤길 가중 경로 상한, 못 받은 임시 지역의 이웃 보행망 쓰기.

그래프는 가짜 OSM 요소로 만든다(네트워크 없음). 좌표는 임시 지역 중심에서 동쪽 x m, 북쪽 y m.
"""
import json
import math
import os
import tempfile
import unittest
from unittest import mock

from engine import hooks_walknet, localwalk, walknet

AREA = "g_37573_126976"
NEAR_AREA = "g_37574_126977"       # AREA 와 겹치는 이웃 임시 지역(보행망 파일 없음)
LAT0, LNG0 = 37.573, 126.976
M_LAT = 111195.0
M_LNG = M_LAT * math.cos(math.radians(LAT0))


def ll(x, y):
    return (LAT0 + y / M_LAT, LNG0 + x / M_LNG)


class Osm:
    def __init__(self):
        self.els, self.ids, self.wid = [], {}, 1000

    def node(self, x, y):
        if (x, y) not in self.ids:
            self.ids[(x, y)] = len(self.ids) + 1
            la, ln = ll(x, y)
            self.els.append({"type": "node", "id": self.ids[(x, y)], "lat": la, "lon": ln})
        return self.ids[(x, y)]

    def way(self, pts, hw, **tags):
        self.wid += 1
        self.els.append({"type": "way", "id": self.wid, "nodes": [self.node(*p) for p in pts], "tags": {"highway": hw, **tags}})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"NCHALO_LOCALWALK_DISABLE": "1", "NCHALO_EXTROUTE_DISABLE": "1",
                                                "NCHALO_WALKNET_CACHE": self.tmp.name})
        self.env.start()
        localwalk.reset()
        walknet.reset_cache()

    def tearDown(self):
        self.env.stop()
        walknet.reset_cache()
        localwalk.reset()
        self.tmp.cleanup()

    def write(self, osm: Osm, area=AREA):
        obj = localwalk.graph_from_osm(area, localwalk.bbox_of(area), osm.els)
        localwalk.path_of(area).parent.mkdir(parents=True, exist_ok=True)
        localwalk.path_of(area).write_text(json.dumps(obj), encoding="utf-8")
        walknet.reset_cache()


def gap_osm(primary_between: bool) -> Osm:
    """막다른 골목 D 의 끝 (200,100) 이 다른 길 S2 의 시작 (210,100) 과 10 m 떨어져 있다. 둘은 멀리 돌아야만 이어진다."""
    o = Osm()
    o.way([(0, 0), (200, 0)], "residential")
    o.way([(200, 0), (200, 100)], "service")                          # D: 끝이 막혔다
    o.way([(210, 100), (400, 100)], "residential")                    # S2
    o.way([(0, 0), (0, 300), (205, 300), (400, 300), (400, 100)], "residential")
    if primary_between:                                               # D 끝과 S2 사이를 지나는 큰길(횡단보도 없음)
        o.way([(205, 300), (205, 40)], "primary")
    return o


class BridgeGaps(Base):
    def test_bridge_uses_final_endpoints(self):
        # (200,100)에서 바로 북쪽 투영점 대신 2 m 동쪽의 기존 끝점에 잇는다.
        o = Osm()
        o.way([(0, 0), (200, 0)], "residential")
        o.way([(200, 0), (200, 100)], "service")
        o.way([(202, 102), (0, 102)], "residential")
        o.way([(0, 102), (0, 0)], "footway")
        graph = localwalk.graph_from_osm(AREA, localwalk.bbox_of(AREA), o.els)
        bridged, count = walknet.bridge_gaps(graph)
        self.assertEqual(count, 1)
        self.assertEqual(bridged["edges"]["len"][-1], 2.8)  # 대각선 실거리
        self.assertEqual(walknet.bridge_gaps(graph, max_m=2.5)[1], 0)
        o.way([(200, 0), (201, 0), (201, 130)], "primary")  # 대각선만 큰길을 가로지른다
        graph = localwalk.graph_from_osm(AREA, localwalk.bbox_of(AREA), o.els)
        self.assertEqual(walknet.bridge_gaps(graph)[1], 0)

    def test_short_gap_is_bridged(self):
        self.write(gap_osm(False))
        r = walknet.shortest_path(AREA, ll(200, 90), ll(300, 100), "walk")
        self.assertLess(r["distance_km"], 0.15)                       # 잇지 않으면 (0,0)·(0,300) 으로 1 km 넘게 돈다
        self.assertGreaterEqual(walknet.info(AREA)["bridged_gaps"], 1)

    def test_no_bridge_across_major_road(self):
        self.write(gap_osm(True))
        r = walknet.shortest_path(AREA, ll(200, 90), ll(300, 100), "walk")
        self.assertGreater(r["distance_km"], 0.5)                     # 큰길을 무단횡단하는 지름길은 만들지 않는다

    def test_far_ends_stay_apart(self):
        o = gap_osm(False)
        self.write(o)
        obj, n = walknet.bridge_gaps(json.loads(localwalk.path_of(AREA).read_text(encoding="utf-8")), max_m=5.0)
        self.assertEqual(n, 0)                                        # 10 m 틈은 5 m 기준이면 잇지 않는다


def lit_detour_osm(height: float) -> Osm:
    """A(0,0)→B(400,0) 가 어두운 골목 400 m. 밝은 큰길로는 위로 height m 올라 돌아간다."""
    o = Osm()
    o.way([(0, 0), (400, 0)], "residential")
    o.way([(0, 0), (0, height), (400, height), (400, 0)], "primary")
    return o


class DetourCap(Base):
    def test_shortest_does_not_skip_cheaper_parallel_edge(self):
        # 좌표를 반올림한 뒤의 직선거리 7.12 m가 기록된 두 길이 7.1 m와 7.0 m보다 길다.
        o = Osm()
        o.way([(0, 0.05), (0.45, 3.57), (0, 7.09)], "footway")
        o.way([(0, 0.05), (0, 7.09)], "residential")
        self.write(o)
        a, b = ll(0, 0), ll(0, 7.12)
        single = walknet.shortest_path(AREA, a, b, walknet.SHORTEST)
        batch = walknet.route_many(AREA, a, [b], walknet.SHORTEST)[0]
        self.assertEqual(single["cost"], 7.0)
        self.assertEqual(single["cost"], batch["cost"])

    def test_lit_detour_over_cap_falls_back_to_shortest(self):
        self.write(lit_detour_osm(300))                               # 밝은 길 1,000 m vs 어두운 길 400 m
        r = walknet.shortest_path(AREA, ll(0, 0), ll(400, 0), "night_safe")
        self.assertLess(r["distance_km"], 0.45)
        self.assertTrue(r["detour_capped"])
        self.assertEqual(r["mode"], "night_safe")
        self.assertGreater(r["preferred_km"], 0.9)
        many = walknet.route_many(AREA, ll(0, 0), [ll(400, 0)], "night_safe")[0]
        self.assertLess(many["distance_km"], 0.45)                    # 라우터 도보 구간(route_many)도 같은 상한

    def test_small_lit_detour_is_kept(self):
        self.write(lit_detour_osm(30))                                # 밝은 길 460 m(+60 m) 는 그대로 고른다
        r = walknet.shortest_path(AREA, ll(0, 0), ll(400, 0), "night_safe")
        self.assertGreater(r["distance_km"], 0.45)
        self.assertNotIn("detour_capped", r)
        self.assertGreater(r["lit_ratio"], 0.8)

    def test_walk_mode_unchanged_when_no_detour(self):
        self.write(lit_detour_osm(300))
        r = walknet.shortest_path(AREA, ll(0, 0), ll(400, 0), "walk")
        self.assertLess(r["distance_km"], 0.45)


class NeighbourGraph(Base):
    def test_missing_temp_area_uses_ready_neighbour_graph(self):
        self.write(gap_osm(False))
        a, b = ll(0, 0), ll(400, 300)
        r = hooks_walknet.route({"area": NEAR_AREA, "a": {"lat": a[0], "lng": a[1]}, "b": {"lat": b[0], "lng": b[1]}})
        self.assertFalse(r["approximate"])                            # 예전에는 외부 라우터가 없으면 직선 근사였다
        self.assertFalse(r["fallback"])
        self.assertEqual(r["source"], "osm-local")
        self.assertEqual(r["area"], AREA)
        self.assertGreater(len(r["line"]), 2)

    def test_no_graph_anywhere_is_still_straight_fallback(self):
        a, b = ll(0, 0), ll(400, 300)
        r = hooks_walknet.route({"area": NEAR_AREA, "a": {"lat": a[0], "lng": a[1]}, "b": {"lat": b[0], "lng": b[1]}})
        self.assertTrue(r["approximate"])


if __name__ == "__main__":
    unittest.main()
