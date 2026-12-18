"""구간 좌표 길 따라 채우기(#302): 네트워크 없이 가짜 경로와 레포의 walknet 그래프로 검사한다."""
import unittest
from unittest import mock

from engine import hooks_walknet, leg_geometry, walknet

A = {"order": 1, "kind": "anchor", "lat": 37.5194, "lng": 127.1224}
B = {"order": 2, "kind": "alley", "lat": 37.5148, "lng": 127.1189}
C = {"order": 3, "kind": "alley", "lat": 37.5110, "lng": 127.1100}
HOME = {"order": 4, "kind": "home", "lat": 37.5602, "lng": 126.8254}
DOCK_A = [37.5190, 127.1220]
DOCK_B = [37.5112, 127.1104]


def fake_road(area, a, b):
    """a→b 를 ㄱ자로 꺾는 가짜 도로 경로(중간점 + 직선 위 중복점 몇 개)."""
    mid = [a[0], b[1]]
    return [list(a), [a[0], (a[1] + b[1]) / 2], mid, [(a[0] + b[0]) / 2, b[1]], list(b)]


def pkg(legs, stops=(A, B, C, HOME), home_plan=None):
    return {"area": "jamsil", "stops": [dict(s) for s in stops], "legs": legs, "home_plan": home_plan or {}}


class Simplify(unittest.TestCase):
    def test_rounds_dedupes_and_drops_collinear(self):
        line = [[37.1234567, 127.1234567], [37.1234567, 127.1234567], [37.1240, 127.1234567], [37.1250, 127.1234567]]
        out = leg_geometry.simplify(line)
        self.assertEqual(out, [[37.12346, 127.12346], [37.125, 127.12346]])

    def test_keeps_corners(self):
        out = leg_geometry.simplify([[37.5, 127.0], [37.5, 127.01], [37.51, 127.01]])
        self.assertEqual(len(out), 3)


class Legs(unittest.TestCase):
    def apply(self, p, road=True):
        with mock.patch.object(leg_geometry, "_road", side_effect=fake_road):
            return leg_geometry.apply(p, road=road)

    def test_bike_leg_split_into_walk_bike_walk_on_roads(self):
        line = [[A["lat"], A["lng"]], DOCK_A, DOCK_B, [C["lat"], C["lng"]]]
        p = self.apply(pkg([{"from": 1, "to": 3, "mode": "bike", "line": line}], stops=(A, B, C)))
        lg = p["legs"][0]
        self.assertEqual(lg["geometry"], "road")
        self.assertFalse(lg["line_approx"])
        self.assertEqual([x["mode"] for x in lg["parts"]], ["walk", "bike", "walk"])
        self.assertGreater(len(lg["line"]), 4)
        # 조각 범위는 line 을 빈틈없이 덮고, 조각 끝점이 대여소·반납소다
        self.assertEqual(lg["parts"][0]["i"][0], 0)
        self.assertEqual(lg["parts"][-1]["i"][1], len(lg["line"]) - 1)
        for x, y in zip(lg["parts"], lg["parts"][1:]):
            self.assertEqual(x["i"][1], y["i"][0])
        bike = lg["parts"][1]
        self.assertEqual(lg["line"][bike["i"][0]], DOCK_A)
        self.assertEqual(lg["line"][bike["i"][1]], DOCK_B)
        for pt in lg["line"]:
            self.assertEqual(pt, [round(pt[0], 5), round(pt[1], 5)])

    def test_bike_leg_without_graph_is_marked_approx(self):
        line = [[A["lat"], A["lng"]], DOCK_A, DOCK_B, [C["lat"], C["lng"]]]
        lg = self.apply(pkg([{"from": 1, "to": 3, "mode": "bike", "line": line}], stops=(A, B, C)), road=False)["legs"][0]
        self.assertTrue(lg["line_approx"])
        self.assertEqual(lg["geometry"], "straight")
        self.assertTrue(all(x["approx"] for x in lg["parts"]))

    def test_routed_walk_kept_and_simplified(self):
        real = fake_road("jamsil", [A["lat"], A["lng"]], [B["lat"], B["lng"]])
        lg = self.apply(pkg([{"from": 1, "to": 2, "mode": "walk", "line": real, "routed": True, "source": "osm"}]))["legs"][0]
        self.assertEqual(lg["geometry"], "road")
        self.assertFalse(lg["line_approx"])
        self.assertNotIn("parts", lg)
        self.assertEqual(len(lg["line"]), 3)      # ㄱ자: 양 끝 + 꺾이는 점

    def test_unrouted_walk_gets_road_or_approx(self):
        straight = [[A["lat"], A["lng"]], [B["lat"], B["lng"]]]
        lg = self.apply(pkg([{"from": 1, "to": 2, "mode": "walk", "line": list(straight), "routed": False}]))["legs"][0]
        self.assertEqual((lg["geometry"], lg["line_approx"]), ("road", False))
        lg = self.apply(pkg([{"from": 1, "to": 2, "mode": "walk", "line": list(straight), "routed": False}]), road=False)["legs"][0]
        self.assertEqual((lg["geometry"], lg["line_approx"], len(lg["line"])), ("straight", True, 2))

    def test_home_subway_uses_odsay_sections(self):
        secs = [{"mode": "walk", "minutes": 5.0},
                {"mode": "subway", "minutes": 2.0, "path": [[37.5089, 127.1261], [37.5162, 127.1309]]},
                {"mode": "walk", "minutes": 3.0},
                {"mode": "subway", "minutes": 44.0, "path": [[37.5162, 127.1309], [37.5667, 126.8272]]},
                {"mode": "walk", "minutes": 4.0}]
        hp = {"route": {"source": "odsay", "approx": False, "sections": secs}}
        leg = {"from": 3, "to": 4, "mode": "subway", "line": [[C["lat"], C["lng"]], [37.5089, 127.1261], [HOME["lat"], HOME["lng"]]]}
        lg = self.apply(pkg([leg], home_plan=hp))["legs"][0]
        modes = [x["mode"] for x in lg["parts"]]
        self.assertEqual(modes, ["walk", "subway", "walk"])
        ride = lg["parts"][1]
        self.assertFalse(ride["approx"])
        self.assertEqual(lg["line"][ride["i"][0]:ride["i"][1] + 1],
                         [[37.5089, 127.1261], [37.5162, 127.1309], [37.5667, 126.8272]])
        self.assertEqual(lg["geometry"], "mixed")   # 도보(도로) + 지하철(ODsay)
        self.assertFalse(lg["line_approx"])

    def test_home_subway_without_odsay_walks_to_station_then_approx(self):
        leg = {"from": 3, "to": 4, "mode": "subway", "line": [[C["lat"], C["lng"]], [37.5089, 127.1261], [HOME["lat"], HOME["lng"]]]}
        lg = self.apply(pkg([leg], home_plan={"route": {"source": "approx", "approx": True, "sections": None}}))["legs"][0]
        self.assertEqual([(x["mode"], x["approx"]) for x in lg["parts"]], [("walk", False), ("subway", True)])
        self.assertTrue(lg["line_approx"])
        self.assertEqual(lg["line"][-1], [HOME["lat"], HOME["lng"]])

    def test_taxi_is_straight_approx(self):
        leg = {"from": 3, "to": 4, "mode": "taxi", "line": [[C["lat"], C["lng"]], [HOME["lat"], HOME["lng"]]]}
        lg = self.apply(pkg([leg]))["legs"][0]
        self.assertEqual((lg["geometry"], lg["line_approx"], len(lg["line"])), ("straight", True, 2))


@unittest.skipUnless(walknet.available("jamsil"), "walknet_jamsil.json 없음")
class RealGraph(unittest.TestCase):
    """레포의 OSM 보행망(data/walknet_jamsil.json)으로 따릉이 구간이 실제로 길을 따라가는지."""

    def test_bike_leg_follows_streets(self):
        hooks_walknet._leg_cache.clear()
        line = [[A["lat"], A["lng"]], DOCK_A, DOCK_B, [C["lat"], C["lng"]]]
        lg = leg_geometry.apply(pkg([{"from": 1, "to": 3, "mode": "bike", "line": line}], stops=(A, B, C)), road=True)["legs"][0]
        self.assertFalse(lg["line_approx"])
        bike = lg["parts"][[x["mode"] for x in lg["parts"]].index("bike")]
        self.assertGreater(bike["i"][1] - bike["i"][0], 3)    # 직선(2점)이 아니라 길 모양
        self.assertLess(len(lg["line"]), 200)                  # 단순화로 작게


if __name__ == "__main__":
    unittest.main()
