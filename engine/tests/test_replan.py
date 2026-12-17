"""engine.replan: 여행 중 재계획과 이동 수단 비교 (#276). 네트워크 없음(길찾기 훅은 끄거나 가짜)."""
from __future__ import annotations

import math
import unittest
from datetime import datetime, timedelta

from engine import carplan, geo, homeplan, replan
from engine import transit_route as route_hook

NOW = "2026-12-18T22:30:00+09:00"      # 금요일 밤(평일 시간표)
POS = {"lat": 37.5115, "lng": 127.1146}
HOME = {"lat": 37.56, "lng": 126.826, "name": "마곡역"}
REM = [{"name": "A식당", "kind": "restaurant", "lat": 37.5118, "lng": 127.1150},
       {"name": "B디저트", "kind": "dessert", "lat": 37.5110, "lng": 127.1140}]
BASE = {"area": "jamsil", "now": NOW, "position": POS, "remaining": REM, "home": HOME}


class ReplanBase(unittest.TestCase):
    def setUp(self):
        self._hooks = (carplan._directions, carplan._parking, route_hook._fetch)
        carplan.set_fetchers(None, None)
        route_hook.set_fetcher(None)

    def tearDown(self):
        carplan.set_fetchers(self._hooks[0], self._hooks[1])
        route_hook.set_fetcher(self._hooks[2])


class ReplanTests(ReplanBase):
    def test_current_plan_margin_matches_homeplan(self):
        r = replan.replan({**BASE, "options": {}})
        cur = r["current"]
        # 남은 일정 끝(마지막 가게 떠나는 시각)에서 homeplan 이 고른 역·막차로 직접 계산한 값과 같다
        # 도착·머묾(router.DWELL)·이동을 차례로 더해 마지막 가게를 떠나는 시각을 직접 구한다
        t = datetime.fromisoformat(NOW)
        cur_pt = POS
        from engine import router
        for s in REM:
            t += timedelta(minutes=math.ceil(geo.walk_minutes(cur_pt, s)))
            t += timedelta(minutes=router.DWELL[s["kind"]])
            cur_pt = s
        lr = homeplan.last_ride("jamsil", cur_pt, HOME, t)
        want = int(math.floor(geo.minutes_between(t + timedelta(minutes=lr["walk_min"]), lr["last_train"])))
        self.assertEqual(cur["last_train_margin_min"], want)
        self.assertEqual(cur["last_train"], geo.hhmm(lr["last_train"]))
        self.assertIsNotNone(cur["arrive_home"])

    def test_add_stop_keeps_last_train_and_reports_margin(self):
        r = replan.replan({**BASE, "options": {"add_stop_kind": "bar"}})
        self.assertTrue(1 <= len(r["options"]) <= 2)
        base_margin = r["current"]["last_train_margin_min"]
        for o in r["options"]:
            self.assertEqual(len(o["stops"]), 3)
            self.assertEqual(o["stops"][-1]["kind"], "bar")
            self.assertGreaterEqual(o["last_train_margin_min"], replan.MIN_MARGIN_MIN)
            self.assertLessEqual(o["last_train_margin_min"], base_margin)       # 한 곳 더 가면 여유는 줄어든다
            self.assertEqual(o["changes"], [{"from": None, "to": o["stops"][-1]["name"]}])
            self.assertTrue(o["approx"])
        self.assertTrue(any("예약" in n for n in r["notes"]))                     # 제안일 뿐 안내

    def test_replace_dessert_with_bar(self):
        r = replan.replan({**BASE, "options": {"replace_stop_kind": "bar", "replace_index": 1}})
        o = r["options"][0]
        self.assertEqual([s["name"] for s in o["stops"]][0], "A식당")
        self.assertEqual(o["stops"][1]["kind"], "bar")
        self.assertEqual(o["changes"][0]["from"], "B디저트")

    def test_walk_only_options_are_walkable(self):
        r = replan.replan({**BASE, "options": {"walk_only": True}})
        self.assertGreaterEqual(len(r["options"]), 1)
        for o in r["options"]:
            self.assertTrue(all(leg["mode"] == "walk" for leg in o["legs"]))

    def test_no_option_after_last_train_window(self):
        late = {**BASE, "now": "2026-12-19T00:35:00+09:00", "options": {"add_stop_kind": "bar"}}   # 막차 00:54 전 19분
        r = replan.replan(late)
        self.assertEqual(r["options"], [])
        self.assertTrue(any("막차" in n for n in r["notes"]))

    def test_taxi_home_has_no_last_train_margin(self):
        r = replan.replan({**BASE, "options": {"home_mode": "taxi"}})
        o = r["options"][0]
        self.assertEqual(o["home_mode"], "taxi")
        self.assertIsNone(o["last_train_margin_min"])
        self.assertIsNotNone(o["home_fare_won"])

    def test_requires_position(self):
        with self.assertRaises(ValueError):
            replan.replan({**BASE, "position": None})


class CompareModesTests(ReplanBase):
    def test_modes_sorted_and_approx_without_hooks(self):
        r = replan.compare_modes({**BASE, "to": {"name": "A식당", "kind": "restaurant", "lat": 37.52, "lng": 127.125},
                                  "after": REM[1:]})
        mins = [i["minutes"] for i in r["items"]]
        self.assertEqual(mins, sorted(mins))
        modes = {i["mode"] for i in r["items"]}
        self.assertTrue({"walk", "taxi", "subway"} <= modes)
        self.assertTrue(all(i["approx"] for i in r["items"]))
        walk = next(i for i in r["items"] if i["mode"] == "walk")
        self.assertEqual(walk["minutes"], math.ceil(geo.walk_minutes(POS, {"lat": 37.52, "lng": 127.125})))
        for i in r["items"]:
            self.assertIn("last_train_margin_min", i)
        self.assertGreater(next(i for i in r["items"] if i["mode"] == "taxi")["fare_won"], 0)

    def test_slower_arrival_shrinks_margin(self):
        r = replan.compare_modes({**BASE, "to": {"name": "A식당", "kind": "restaurant", "lat": 37.52, "lng": 127.125},
                                  "after": REM[1:]})
        by = {i["mode"]: i for i in r["items"]}
        gap = by["walk"]["minutes"] - by["taxi"]["minutes"]
        self.assertGreater(gap, 0)
        self.assertEqual(by["taxi"]["last_train_margin_min"] - by["walk"]["last_train_margin_min"], gap)

    def test_hooks_make_values_exact(self):
        carplan.set_fetchers(lambda a, b: {"distance_m": 2000, "duration_s": 600, "taxi_won": 5000, "toll_won": 0}, None)
        route_hook.set_fetcher(lambda a, b, d: {"paths": [{"total_min": 20, "fare_won": 1550, "sections": [
            {"mode": "subway", "minutes": 15, "lines": ["2호선"], "start": "잠실새내", "end": "선릉"}]}]})
        r = replan.compare_modes({**BASE, "to": {"name": "집", "kind": "home", **HOME}})
        by = {i["mode"]: i for i in r["items"]}
        self.assertFalse(by["taxi"]["approx"])
        self.assertEqual((by["taxi"]["minutes"], by["taxi"]["fare_won"]), (13, 5000))     # 10분 + 승차 3분
        self.assertFalse(by["subway"]["approx"])
        self.assertEqual(by["subway"]["fare_won"], 1550)

    def test_failing_hooks_fall_back_to_approx(self):
        def boom(*a, **k):
            raise RuntimeError("down")
        carplan.set_fetchers(boom, None)
        route_hook.set_fetcher(boom)
        r = replan.compare_modes({**BASE, "to": {"name": "집", "kind": "home", **HOME}})
        self.assertTrue(all(i["approx"] for i in r["items"]))

    def test_bike_only_when_stations_nearby(self):
        r = replan.compare_modes({**BASE, "to": {"name": "A식당", "kind": "restaurant", "lat": 37.52, "lng": 127.125},
                                  "after": []})
        for i in r["items"]:
            if i["mode"] == "bike":
                self.assertEqual(i["fare_won"], replan.BIKE_PASS_WON)
                self.assertTrue(i["approx"])


if __name__ == "__main__":
    unittest.main()
