"""버스 구간이 직선으로 그려지던 문제(12-19 사용자 신고): 노선 좌표를 도로 모양으로. 네트워크 없음(기록한 응답만)."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from engine import extroute, leg_geometry

FIX = Path(__file__).parent / "fixtures"
KAKAO = Path(__file__).resolve().parents[2] / "server" / "tests" / "fixtures" / "kakao_transit_real.json"


def kakao_bus_143():
    """카카오 실제 응답(혜화→정릉, 간선 143): 5.3km 노선인데 좌표가 8개뿐이다."""
    j = json.loads(KAKAO.read_text(encoding="utf-8"))
    st = j["p2_hyehwa_jeongneung"]["routes"][2]["steps"][0]
    return [[y, x] for x, y in st["path"]["points"]], float(st["properties"]["distance"])


class BusShape(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"NCHALO_EXTROUTE_DISABLE": "0"})
        self.env.start()
        extroute.clear_cache()
        self.urls = []
        self.loop = json.loads((FIX / "osrm_car_via_bus143.json").read_text(encoding="utf-8"))   # 실제 기록: 경유점 8개 → 11.8km(크게 돎)
        self.via_doc = None

        def fake(url, timeout):
            self.urls.append(url)
            coords = [tuple(map(float, c.split(","))) for c in url.split("/driving/")[1].split("?")[0].split(";")]
            if len(coords) > 2:
                return self.via_doc or self.loop
            (x1, y1), (x2, y2) = coords                          # 두 점: 가운데를 조금 비튼 도로 모양
            mid = [(x1 + x2) / 2 + 0.0004, (y1 + y2) / 2]
            return {"code": "Ok", "routes": [{"distance": 0, "duration": 60,
                                              "geometry": {"coordinates": [[x1, y1], mid, [x2, y2]]}}]}
        self.http = mock.patch.object(extroute, "_http_get", fake)
        self.http.start()
        leg_geometry.set_bus_line(None)

    def tearDown(self):
        self.http.stop()
        self.env.stop()
        extroute.clear_cache()
        leg_geometry.set_bus_line(None)

    def test_sparse_kakao_bus_follows_roads(self):
        pts, dist = kakao_bus_143()
        self.assertEqual(len(pts), 8)
        dense = [[a[0] + (b[0] - a[0]) * k / 10, a[1] + (b[1] - a[1]) * k / 10 + 0.0001 * (k % 2)]
                 for a, b in zip(pts, pts[1:]) for k in range(10)] + [pts[-1]]
        self.via_doc = {"code": "Ok", "routes": [{"distance": 0, "duration": 900,
                                                  "geometry": {"coordinates": [[x, y] for y, x in dense]}}]}
        line = leg_geometry.shape_bus("jamsil", pts, dist, road=False)
        self.assertGreater(len(line), 40)                       # 8점 직선 → 도로 모양
        self.assertEqual(len(self.urls), 1)                     # 경유점 전부를 한 번에(OSRM 한 번)
        self.assertIn("routed-car", self.urls[0])
        leg_geometry.shape_bus("jamsil", pts, dist, road=False)
        self.assertEqual(len(self.urls), 1)                     # 캐시

    def test_looping_via_route_falls_back_to_pairs(self):
        pts, dist = kakao_bus_143()                             # 기록한 실제 응답은 11.8km 로 돌아 버린다
        line = leg_geometry.shape_bus("jamsil", pts, dist, road=False)
        self.assertGreater(len(line), len(pts))                 # 점 사이마다 따로 받은 도로 모양
        self.assertLess(leg_geometry._len_m(line), dist * 1.5)

    def test_two_point_seoul_bus_is_never_a_straight_line(self):
        pts, dist = kakao_bus_143()
        two = [pts[0], pts[-1]]                                 # 서울시 환승경로는 탄 곳·내린 곳 두 점뿐
        line = leg_geometry.shape_bus("jamsil", two, dist, road=False)
        self.assertGreater(len(line), 2)

    def test_real_seoul_line_hook_wins(self):
        pts, dist = kakao_bus_143()
        real = [[37.5811, 127.0022], [37.585, 127.004], [37.59, 127.01], [37.60, 127.02], [37.6055, 127.0115]]
        seen = []
        leg_geometry.set_bus_line(lambda no, p: seen.append(no) or real)
        line = leg_geometry.shape_bus("jamsil", pts, dist, road=False, bus_no="143번")
        self.assertEqual(seen, ["143번"])
        self.assertEqual(len(line), len(real))
        self.assertEqual(self.urls, [])                         # 실제 노선이 있으면 도로 근사를 묻지 않는다

    def test_all_routers_fail_keeps_given_points(self):
        pts, dist = kakao_bus_143()
        with mock.patch.object(extroute, "_http_get", side_effect=OSError("down")):
            extroute.clear_cache()
            self.assertEqual(len(leg_geometry.shape_bus("jamsil", pts, dist, road=False)), len(pts))

    def test_apply_shapes_home_sections_and_options(self):
        pts, dist = kakao_bus_143()
        sec = {"mode": "bus", "lines": ["143"], "bus_no": "143", "distance_m": dist, "path": [list(p) for p in pts]}
        opt = {"kind": "fastest", "sections": [{"mode": "bus", "bus_no": "143", "distance_m": dist, "path": [list(p) for p in pts]}]}
        pkg = {"area": "jamsil", "stops": [], "legs": [],
               "home_plan": {"route": {"sections": [{"mode": "walk"}, sec]}, "home_options": [opt]}}
        leg_geometry.apply(pkg, road=False)
        self.assertGreater(len(sec["path"]), len(pts))          # 귀갓길·귀가 선택지 버스 모두 도로 모양
        self.assertGreater(len(opt["sections"][0]["path"]), len(pts))
        self.assertTrue(sec["dense"])


if __name__ == "__main__":
    unittest.main()
