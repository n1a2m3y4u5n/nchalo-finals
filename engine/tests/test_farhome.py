"""서울 밖 집 귀가(#318): 환승 사슬 막차, 택시 대안, 지방 집 intercity. 가짜 ODsay 응답, 네트워크 없음."""
import unittest
from datetime import timedelta

from engine import farhome, geo, live_transit, router, transit_route

SAT = "2026-12-19T20:30:00+09:00"      # 토요일 밤(주말 시간표)
WED = "2026-12-16T20:30:00+09:00"

HOMES = {"suwon": (37.2664, 127.0001), "bupyeong": (37.4895, 126.7245), "ilsan": (37.6705, 126.7612),
         "bundang": (37.3850, 127.1233), "daejeon": (36.3324, 127.4345), "busan": (35.1151, 129.0415)}


def W(m):
    return {"mode": "walk", "minutes": m, "distance_m": m * 70}


def S(line, a, b, m, end):
    return {"mode": "subway", "minutes": m, "lines": [line], "start": a, "end": b, "stations": 5,
            "distance_m": m * 600, "path": [list(end)]}


ROUTES = {   # 실제 ODsay 응답을 server.transit_route.parse 한 모양(구간만 손으로 적음)
    "suwon": [W(7), S("수도권 2호선", "종합운동장", "사당", 18, (37.4766, 126.9816)), W(3),
              S("수도권 4호선", "사당", "금정", 20, (37.3722, 126.9434)), W(3),
              S("수도권 1호선", "금정", "수원", 17, (37.2664, 127.0001)), W(4)],
    "bupyeong": [W(6), S("수도권 2호선", "종합운동장", "신도림", 38, (37.5088, 126.8912)), W(3),
                 S("수도권 1호선", "신도림", "부평", 22, (37.4895, 126.7245)), W(5)],
    "ilsan": [W(6), S("수도권 2호선", "종합운동장", "교대", 12, (37.4934, 127.0140)), W(3),
              S("수도권 3호선", "교대", "주엽", 62, (37.6705, 126.7612)), W(6)],
    "bundang": [W(5), S("수도권 2호선", "종합운동장", "선릉", 6, (37.5045, 127.0490)), W(4),
                S("수인.분당선", "선릉", "서현", 26, (37.3850, 127.1233)), W(5)],
}


def fake_odsay(home_key):
    secs = ROUTES[home_key]
    total = sum(s["minutes"] for s in secs)
    return lambda o, d, dep: {"paths": [{"total_min": total, "fare_won": 2250, "sections": secs}]}


def plan(home_key, start=SAT, fetch=None):
    la, ln = HOMES[home_key]
    transit_route.set_fetcher(fetch)
    try:
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-004", "start": start, "party_size": 2,
               "home": {"lat": la, "lng": ln}}
        return router.plan_packages(req, k=1)[0]
    finally:
        transit_route.set_fetcher()


class Region(unittest.TestCase):
    def test_regions(self):
        self.assertEqual(farhome.region((37.5133, 127.1001)), "seoul")       # 잠실
        for k in ("suwon", "bupyeong", "ilsan", "bundang"):
            self.assertEqual(farhome.region(HOMES[k]), "capital", k)
        for k in ("daejeon", "busan"):
            self.assertEqual(farhome.region(HOMES[k]), "intercity", k)
        self.assertEqual(farhome.region((37.8813, 127.7298)), "intercity")  # 춘천
        for name, p in (("교동도", (37.785, 126.275)), ("석모도", (37.70, 126.36)), ("볼음도", (37.68, 126.19))):  # #748
            self.assertEqual(farhome.region(p), "capital", name)

    def test_terminal_by_direction(self):
        jamsil = (37.5133, 127.1001)
        mapo = (37.563, 126.912)
        self.assertEqual(farhome.pick_terminal(HOMES["daejeon"], jamsil)["terminal"], "수서역")
        self.assertEqual(farhome.pick_terminal(HOMES["busan"], mapo)["terminal"], "서울역")
        self.assertEqual(farhome.pick_terminal((35.1595, 126.8526), mapo)["terminal"], "용산역")      # 광주
        self.assertEqual(farhome.pick_terminal((37.7519, 128.8761), mapo)["terminal"], "동서울터미널")  # 강릉


class Chain(unittest.TestCase):
    def setUp(self):
        live_transit.set_fetcher()

    def test_binding_uses_transfer_station(self):
        b = farhome.chain_binding(ROUTES["suwon"], geo.parse_iso("2026-12-16T23:00:00+09:00"))
        self.assertEqual(len(b["chain"]), 3)
        self.assertEqual([c["estimated"] for c in b["chain"]], [False, False, True])   # 금정(1호선 경부)은 추정
        self.assertTrue(b["any_estimated"])
        # leave_by = binding 막차 − (그 역까지 시간) − 여유(환승역 10분·첫 역 30분)
        lb = geo.parse_iso(b["leave_by"])
        self.assertLessEqual(lb, geo.parse_iso(b["last_train_iso"]) - timedelta(minutes=farhome.TRANSFER_BUFFER_MIN))

    def test_non_timetabled_line_at_known_station_is_estimated(self):
        b = farhome.chain_binding(ROUTES["bundang"], geo.parse_iso("2026-12-16T23:00:00+09:00"))
        self.assertEqual(b["chain"][1]["station"], "선릉")
        self.assertTrue(b["chain"][1]["estimated"])          # 수인분당은 우리 시간표 밖

    def test_sinbundang_not_bundang(self):
        t = farhome.estimate_last("신분당선", geo.parse_iso("2026-12-16T23:00:00+09:00"))
        self.assertEqual((t.hour, t.minute), (23, 55))

    def test_weekend_estimate_earlier(self):
        wd = farhome.estimate_last("수인.분당선", geo.parse_iso("2026-12-16T23:00:00+09:00"))
        we = farhome.estimate_last("수인.분당선", geo.parse_iso("2026-12-19T23:00:00+09:00"))
        self.assertEqual((wd.hour, wd.minute), (0, 0))
        self.assertEqual((we.hour, we.minute), (23, 40))


class CapitalHomes(unittest.TestCase):
    def setUp(self):
        live_transit.set_fetcher()

    def test_sections_and_binding_for_capital_homes(self):
        for k in ("suwon", "bupyeong", "ilsan", "bundang"):
            p = plan(k, WED, fake_odsay(k))
            hp = p["home_plan"]
            self.assertEqual(hp["home_region"], "capital", k)
            self.assertEqual(hp["route"]["source"], "odsay", k)
            self.assertTrue(hp["route"]["sections"], k)
            b = hp["binding"]
            self.assertTrue(b["chain"], k)
            if b["feasible"]:
                self.assertLessEqual(geo.parse_iso(hp["leave_by"]), geo.parse_iso(b["leave_by"]), k)
            else:
                self.assertTrue(any("귀가 주의" in str(x) for x in p.get("explain") or []), k)
            self.assertGreater(hp["taxi"]["fare_won"], 15000, k)
            self.assertGreater(hp["taxi"]["minutes"], 20, k)
            self.assertTrue(hp["taxi"]["out_of_city_surcharge"], k)
            self.assertEqual(hp["mode"], "subway", k)          # 기존 모드·필드 그대로

    def test_no_route_fallback_marks_estimated(self):
        hp = plan("bupyeong")["home_plan"]
        self.assertTrue(hp["binding"]["estimated"])
        self.assertEqual(hp["binding"]["source"], "approx")
        self.assertIn("fare_won", hp["taxi"])

    def test_seoul_home_has_taxi_no_surcharge(self):
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-004", "start": WED, "party_size": 2,
               "home": {"lat": 37.5665, "lng": 126.9780}}
        hp = router.plan_packages(req, k=1)[0]["home_plan"]
        self.assertEqual(hp["home_region"], "seoul")
        self.assertFalse(hp["taxi"]["out_of_city_surcharge"])
        self.assertNotIn("binding", hp)


class Intercity(unittest.TestCase):
    def setUp(self):
        live_transit.set_fetcher()

    def test_daejeon_never_empty(self):
        p = plan("daejeon")
        hp = p["home_plan"]
        self.assertEqual(hp["mode"], "intercity")
        self.assertEqual(hp["intercity"]["terminal"], "서울역")          # 고속철도 시간표로 고른 출발역(#628)
        self.assertEqual(hp["intercity"]["last_departure"], "23:28")    # 토요일 서울역 → 대전 막차(KTX 139)
        self.assertTrue(hp["intercity"]["last_departure_known"])
        self.assertIn("막차", hp["intercity"]["message"])
        self.assertTrue(any(s.get("kind") == "poi" or s.get("role") == "poi" for s in p["stops"]))
        home = p["stops"][-1]
        self.assertEqual(home["kind"], "home")
        self.assertTrue(home.get("terminal"))
        self.assertLess(geo.dist_km(home, (37.5541, 126.9707)), 0.2)
        self.assertLess(p["legs"][-1]["minutes"], 90)          # 터미널까지(집까지 몇 시간짜리 지하철이 아님)
        self.assertEqual(hp["taxi"]["to"], "서울역")

    def test_daejeon_trip_total_is_one_value(self):
        """대중교통 카드·귀가 선택지·집 도착 시각이 같은 전체 시간(역까지 + 대기 + 열차 + 집 앞)을 쓴다(#665)."""
        p = plan("daejeon")
        hp = p["home_plan"]
        trip = hp["intercity"]["hsr"]["trip"]
        parts = trip["parts"]
        self.assertEqual(trip["total_min"], parts["to_station_min"] + parts["wait_min"] + parts["ride_min"] + parts["last_leg_min"])
        self.assertEqual(parts["ride_min"], 69)                        # 서울 → 대전 KTX 139 (23:28 → 00:37)
        self.assertGreater(trip["total_min"], parts["ride_min"] + 30)  # 역까지 31분이 아니라 전체
        opt = hp["home_options"][0]
        self.assertTrue(opt["default"])
        self.assertEqual(opt["total_min"], trip["total_min"])
        self.assertEqual(opt["arrive_at"], trip["arrive_iso"])
        self.assertEqual(p["stops"][-1]["arrive"], trip["arrive_iso"])   # 타임라인의 집 도착 시각도 같은 값
        self.assertEqual([x["mode"] for x in opt["sections"]][-2:], ["train", "walk"])
        self.assertEqual(trip["ktx_fare_won"], 21600)

    def test_busan_routes_odsay_to_terminal(self):
        calls = []

        def f(o, d, dep):
            calls.append(d)
            return None
        p = plan("busan", WED, f)
        hp = p["home_plan"]
        self.assertEqual(hp["mode"], "intercity")
        # 마지막 가게가 터미널 가까이라 택시로 붙는 경우(숨은 핫플 섞기로 동선이 바뀜, #651)는 길찾기를 부르지 않는다
        self.assertTrue(calls or p["legs"][-1].get("mode") == "taxi")
        self.assertTrue(all(abs(d[0] - 37.4855) < 0.01 for d in calls[:1]))   # 길찾기 목적지 = 수서역(부산행 수요일 막차가 늦은 출발역)


if __name__ == "__main__":
    unittest.main()
