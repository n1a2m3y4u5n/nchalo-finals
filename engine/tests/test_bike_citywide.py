"""따릉이 서울 전역 대여소 + 실시간 대수 캐시·대체 규칙. 실시간 호출은 가짜 fetcher 로 바꿔 끼운다(네트워크·키 없음)."""
import re
import time
import unittest
from datetime import timedelta

from engine import bike_live, data, geo, router

HYEHWA = (37.5822, 127.0019)      # 대학로(혜화역 앞)
CITYHALL = (37.5720, 126.9769)    # 광화문 쪽, 약 2.3km
TEMP = "g_test_bike"
TEMP_AREA = {"id": TEMP, "name": "t", "center": list(HYEHWA), "bbox": [37.56, 37.60, 126.97, 127.03]}


def _clean(name: str) -> bool:
    return bool(name) and not re.search(r"[\ud800-\udfff�\x00-\x1f]", name) and bool(re.search(r"[가-힣A-Za-z0-9]", name))


def _rows(counts: dict) -> list:
    return [{"stationName": f"{n}. 가짜 대여소", "parkingBikeTotCnt": str(c)} for n, c in counts.items()]


@unittest.skipUnless(router.BIKES, "따릉이를 끈 동안(12-19)")
class TestCitywideDocks(unittest.TestCase):
    def test_file_is_citywide_and_clean(self):
        docks = data.bike_docks()
        self.assertGreaterEqual(len(docks), 2500)
        self.assertEqual(len({d["id"] for d in docks}), len(docks))
        for d in docks:
            self.assertTrue(37.3 < d["lat"] < 37.8 and 126.6 < d["lng"] < 127.3, d)
            self.assertTrue(_clean(d["name"]), d)
            self.assertIn("racks", d)

    def test_bike_station_names(self):
        """기본 3개 지역 대여소 이름도 깨지지 않았다(한글로 읽힌다)."""
        rows = data.transit()["bike"]
        self.assertGreater(len(rows), 400)
        for b in rows:
            self.assertTrue(_clean(b["name"]), b)
        self.assertTrue(any("망원" in b["name"] for b in rows))

    def test_grid_matches_brute_force(self):
        docks = data.bike_docks()
        for p in (HYEHWA, CITYHALL, (37.5133, 127.1001), (37.4979, 127.0276), (37.66, 127.06)):
            want = sorted((geo.dist_km(p, b), b["id"]) for b in docks if geo.dist_km(p, b) <= 0.7)[:6]
            got = [(d, b["id"]) for d, b in data.bike_docks_near(p, 0.7, 6)]
            self.assertEqual([x[1] for x in got], [x[1] for x in want])

    def test_temp_area_uses_citywide_docks(self):
        data.register_temp_area(dict(TEMP_AREA), [], [])
        self.assertGreater(len(data.bikes(TEMP)), 100)
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL)
        self.assertEqual(lg["mode"], "bike")
        self.assertTrue(_clean(lg["bike_from"]) and "혜화" in lg["bike_from"])
        self.assertTrue(lg["bike_from_id"].startswith("OA13252-"))
        self.assertNotIn("bike_from_avail", lg)            # 실시간 없이 계획하면 대수는 붙지 않는다

    def test_base_area_unchanged(self):
        ids = {b["id"] for b in data.transit()["bike"]}
        self.assertTrue({b["id"] for b in data.bikes("mapo")} <= ids)
        near = data.bikes_near("mapo", (37.5557, 126.9106), 0.3)
        self.assertTrue(near and "망원" in near[0][1]["name"])


@unittest.skipUnless(router.BIKES, "따릉이를 끈 동안(12-19)")
class TestBikeLive(unittest.TestCase):
    def setUp(self):
        data.register_temp_area(dict(TEMP_AREA), [], [])
        self.calls = []
        self.counts = {}
        self.fail = False

        def fetch(a, b):
            self.calls.append((a, b))
            if self.fail:
                raise TimeoutError("boom")
            return _rows(self.counts) if a == 1 else []
        bike_live.set_fetcher(fetch)
        self.near = [(d, b, bike_live.dock_no(b)) for d, b in data.bike_docks_near(HYEHWA, 0.6, 8)]

    def tearDown(self):
        bike_live.set_fetcher(None)

    def soon(self, minutes=10):
        return "live:" + geo.iso(geo.now_kst() + timedelta(minutes=minutes))

    def test_count_shown_when_known_and_soon(self):
        self.counts = {n: 7 for _, _, n in self.near}
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon())
        self.assertEqual(lg["mode"], "bike")
        self.assertEqual(lg["bike_from_avail"], 7)
        self.assertIsNotNone(geo.parse_iso(lg["as_of"]).tzinfo)

    def test_zero_falls_back_to_next_nearest_with_bikes(self):
        self.counts = {n: 5 for _, _, n in self.near}
        self.counts[self.near[0][2]] = 0
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon())
        self.assertEqual(lg["mode"], "bike")
        self.assertNotEqual(lg["bike_from_id"], self.near[0][1]["id"])
        self.assertEqual(lg["bike_from_id"], self.near[1][1]["id"])
        self.assertEqual(lg["bike_from_avail"], 5)

    def test_all_zero_means_no_bike(self):
        self.counts = {n: 0 for _, _, n in self.near}
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon())
        self.assertNotEqual(lg["mode"], "bike")
        self.assertNotIn("bike_from_avail", lg)

    def test_far_future_start_is_unknown_and_plans_normally(self):
        self.counts = {n: 0 for _, _, n in self.near}
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon(minutes=180))
        self.assertEqual(lg["mode"], "bike")
        self.assertEqual(lg["bike_from_id"], self.near[0][1]["id"])
        self.assertNotIn("bike_from_avail", lg)
        self.assertEqual(self.calls, [])                    # 멀리 앞선 계획은 실시간을 부르지도 않는다
        self.assertIsNone(router._live_hint(geo.now_kst() + timedelta(minutes=180)))
        self.assertTrue(router._live_hint(geo.now_kst() + timedelta(minutes=30)).startswith("live:"))

    def test_failure_degrades_silently(self):
        self.fail = True
        lg = router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon())
        self.assertEqual(lg["mode"], "bike")
        self.assertEqual(lg["bike_from_id"], self.near[0][1]["id"])
        self.assertNotIn("bike_from_avail", lg)
        n = len(self.calls)
        router.leg_between(TEMP, HYEHWA, CITYHALL, self.soon())   # 실패 직후엔 다시 부르지 않는다(60초 쉼)
        self.assertEqual(len(self.calls), n)

    def test_cache_ttl_and_page_budget(self):
        self.counts = {n: 3 for _, _, n in self.near}
        d = self.near[0][1]
        self.assertEqual(bike_live.avail(d)[0], 3)
        self.assertEqual(len(self.calls), 1)                 # 첫 쪽이 1000 미만이라 한 번으로 끝
        self.counts[bike_live.dock_no(d)] = 9
        self.assertEqual(bike_live.avail(d)[0], 3)           # TTL 안에서는 다시 받지 않는다
        self.assertEqual(len(self.calls), 1)
        bike_live._state["at"] -= bike_live.TTL_S + 1        # 만료 -> 이전 값(3)을 바로 주고 뒤에서 새로 받는다(스레드가 빠르면 9)
        self.assertIn(bike_live.avail(d)[0], (3, 9))
        for _ in range(100):
            if len(self.calls) == 2 and not bike_live._state["busy"]:
                break
            time.sleep(0.02)
        self.assertEqual(bike_live.avail(d)[0], 9)
        self.assertEqual(len(self.calls), 2)

    def test_three_pages_at_most(self):
        pages = []

        def fetch(a, b):
            pages.append((a, b))
            return [{"stationName": f"{a + i}. x", "parkingBikeTotCnt": "1"} for i in range(1000)]
        bike_live.set_fetcher(fetch)
        bike_live.avail({"id": "OA13252-5"})
        self.assertEqual(pages, [(1, 1000), (1001, 2000), (2001, 3000)])

    def test_stale_over_15_min_is_unknown(self):
        self.counts = {n: 3 for _, _, n in self.near}
        d = self.near[0][1]
        self.assertEqual(bike_live.avail(d)[0], 3)
        self.fail = True
        bike_live._state["at"] -= bike_live.STALE_MAX_S + 1
        self.assertEqual(bike_live.avail(d), (None, None))

    def test_parse(self):
        self.assertEqual(bike_live.parse([{"stationName": "102. 망원역 1번출구 앞", "parkingBikeTotCnt": "17"},
                                          {"stationName": "이름만", "parkingBikeTotCnt": "1"},
                                          {"stationName": "103. x", "parkingBikeTotCnt": "?"}]), {102: 17})


class TestDisabledInTests(unittest.TestCase):
    def test_no_network_without_fetcher(self):
        bike_live.set_fetcher(None)
        self.assertFalse(bike_live.enabled())
        self.assertEqual(bike_live.avail({"id": "OA13252-102"}), (None, None))


if __name__ == "__main__":
    unittest.main()
