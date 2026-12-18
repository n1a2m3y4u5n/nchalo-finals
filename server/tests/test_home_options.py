"""귀가 선택지(home_plan.home_options): 받은 ODsay·서울시 응답(fixtures)만으로 종류별 경로를 고르고 중복을 없앤다. 네트워크 없음."""
import json
import unittest
from pathlib import Path

from engine import alley_score, geo, home_options as ho, live_transit, router, transit_route
from engine.tests.test_live_transit import HOME, _event
from engine.tests.test_transit_route import bang_i_magok
from server import seoul_path, transit_route as odsay

FX = Path(__file__).parent / "fixtures"
A = {"lat": 37.5822, "lng": 127.0019, "name": "대학로 가게"}
B = {"lat": 37.6047, "lng": 127.0099, "kind": "home"}


def _load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def _ranked(res):
    return [(p, {}) for p in sorted(res["paths"], key=lambda p: p["total_min"])]


class Build(unittest.TestCase):
    def test_odsay_kinds_and_details(self):
        res = odsay.parse(_load("odsay_home_daehakro_jeongneung.json"))
        t = geo.parse_iso("2026-12-18T23:40:00+09:00")
        ranked = [(p, {}) for p in res["paths"]]           # 첫째(지하철+버스 31분)가 기본 경로
        opts = ho.transit_options(ranked, A, B, t, 3.0)
        kinds = [o["kind"] for o in opts]
        # 143 버스가 가장 빠르고 환승도 가장 적다(같은 경로라 fewest_transfers 는 빠짐), 기본 경로는 어느 종류도 아니라 추천
        self.assertEqual(kinds, ["recommended", "fastest", "subway_only", "night_bus"])
        self.assertTrue(opts[0]["default"] and sum(o["default"] for o in opts) == 1)
        self.assertLessEqual(len(opts), ho.MAX_TRANSIT)
        by = {o["kind"]: o for o in opts}
        self.assertEqual(by["fastest"]["total_min"], 31)           # 28분 버스(143)가 가장 빠르다 + 대기 3분
        self.assertEqual(by["fastest"]["sections"][1]["bus_no"], "143")
        self.assertEqual(by["fastest"]["sections"][1]["line_color"], "#3D5BAB")
        sub = by["subway_only"]["sections"]
        self.assertEqual([s["mode"] for s in sub], ["walk", "subway", "walk", "subway", "walk"])
        self.assertEqual((sub[1]["line"], sub[1]["direction"], sub[1]["stops"], sub[1]["line_color"]),
                         ("4호선", "한성대입구", 2, "#00A5DE"))
        self.assertEqual(sub[1]["start_point"], [37.58234, 127.00184])
        self.assertEqual(sub[2]["from_name"], "성신여대입구")
        self.assertEqual(sub[-1]["to_name"], "집")
        self.assertEqual(by["night_bus"]["sections"][1]["bus_no"], "N16")
        d = opts[0]
        self.assertEqual(d["sections"][1]["start_exit_no"], "1")
        self.assertEqual(d["sections"][2]["exit_no"], "6")
        self.assertEqual((d["source"], d["fare_won"], d["transfers"]), ("odsay", 1550, 2))
        self.assertEqual((d["depart_at"], d["arrive_at"], d["total_min"]),
                         ("2026-12-18T23:40:00+09:00", "2026-12-19T00:14:00+09:00", 34))
        self.assertNotIn("fare_approx", d)

    def test_daytime_has_no_night_bus_and_dedupe(self):
        res = odsay.parse(_load("odsay_home_daehakro_jeongneung.json"))
        res["paths"].append(dict(res["paths"][1]))         # 같은 경로가 두 번 와도 한 번만
        opts = ho.transit_options(_ranked(res), A, B, geo.parse_iso("2026-12-18T21:00:00+09:00"), 3.0)
        self.assertNotIn("night_bus", [o["kind"] for o in opts])
        sigs = [tuple((s["mode"], s.get("line"), s.get("from_name")) for s in o["sections"] if s["mode"] != "walk")
                for o in opts]
        self.assertEqual(len(sigs), len(set(sigs)))
        self.assertEqual(opts[0]["kind"], "fastest")

    def test_seoul_options_omit_unknown_fields(self):
        res = seoul_path.parse(_load("seoul_path_home_daehakro_jeongneung.json"), (A["lat"], A["lng"]), (B["lat"], B["lng"]))
        self.assertEqual(len(res["paths"]), 3)
        opts = ho.transit_options(_ranked(res), A, B, geo.parse_iso("2026-12-18T23:00:00+09:00"), 3.0)
        self.assertEqual([o["kind"] for o in opts], ["fastest", "subway_only"])   # 같은 143 경로 둘은 하나로
        for o in opts:
            self.assertEqual(o["source"], "seoul")
            self.assertTrue(o["fare_approx"])
            for s in o["sections"]:
                self.assertNotIn("stops", s)                 # 서울시 응답에는 정거장 수·방면이 없다
                self.assertNotIn("direction", s)

    def test_local_router_direction_and_stops(self):
        res = transit_route.subway_router.route((37.5822, 127.0019), (37.6047, 127.0099))
        self.assertTrue(res and res["paths"])
        sub = next(s for s in res["paths"][0]["sections"] if s["mode"] == "subway")
        self.assertTrue(sub["direction"])
        opts = ho.transit_options(_ranked(res), A, B, geo.parse_iso("2026-12-18T23:00:00+09:00"), 3.0)
        s = next(x for x in opts[0]["sections"] if x["mode"] == "subway")
        self.assertEqual(s["stops"], sub["stations"])
        self.assertEqual(opts[0]["source"], "local")

    def test_single_path_plus_taxi(self):
        res = odsay.parse(_load("odsay_home_daehakro_jeongneung.json"))
        res["paths"] = res["paths"][:1]
        opts = ho.transit_options(_ranked(res), A, B, geo.parse_iso("2026-12-18T23:00:00+09:00"), 3.0)
        self.assertEqual(len(opts), 1)
        pkg = {"stops": [dict(A, depart="2026-12-18T23:00:00+09:00"), B],
               "home_plan": {"route": {"source": "odsay"}, "home_options": opts,
                             "car": {"source": "kakao", "minutes": 12, "distance_km": 4.1, "taxi_won": 9800, "toll_won": 0},
                             "taxi": {"fare_won": 11000, "minutes": 14, "distance_km": 4.5}}}
        ho.finish(pkg, {})
        o = pkg["home_plan"]["home_options"]
        self.assertEqual([x["kind"] for x in o], ["fastest", "taxi"])
        self.assertEqual((o[1]["label"], o[1]["fare_won"], o[1]["source"], o[1]["total_min"]), ("택시", 9800, "kakao_navi", 12))
        pkg["home_plan"]["car"] = {"source": "estimate"}
        pkg["home_plan"]["home_options"] = opts
        ho.finish(pkg, {})
        self.assertEqual(pkg["home_plan"]["home_options"][-1]["source"], "estimate")


class Plan(unittest.TestCase):
    """plan 전체: 기존 home_plan.route 는 그대로, 기본 선택지가 그 경로."""

    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
                   "home": HOME, "party_size": 2}
        live_transit.set_fetcher()

    def tearDown(self):
        transit_route.set_fetcher()

    def test_plan_has_options_and_default_matches_route(self):
        transit_route.set_fetcher(lambda o, d, dep: bang_i_magok())
        p = router.plan_packages(self.req, k=1)[0]
        hp = p["home_plan"]
        opts = hp["home_options"]
        self.assertLessEqual(len(opts), ho.MAX_OPTIONS)
        d = next(o for o in opts if o["default"])
        self.assertEqual(opts[0], d)
        lines = [s["line"] for s in hp["route"]["sections"] if s["mode"] == "subway"]
        self.assertEqual([s["line"] for s in d["sections"] if s["mode"] == "subway"], lines)
        self.assertEqual(d["total_min"], round(p["legs"][-1]["minutes"]))
        self.assertEqual(opts[-1]["kind"], "taxi")
        ft = next(o for o in opts if o["kind"] == "fewest_transfers")      # 버스 한 번(3216)이 환승 적은 길
        self.assertEqual([s.get("bus_no") for s in ft["sections"] if s["mode"] == "bus"], ["3216"])

    def test_no_fetcher_no_options(self):
        transit_route.set_fetcher()
        prev = transit_route._local
        transit_route.set_local(False)
        try:
            p = router.plan_packages(self.req, k=1)[0]
        finally:
            transit_route._local = prev
        self.assertNotIn("home_options", p["home_plan"])
