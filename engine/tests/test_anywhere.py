"""서울 어디서나 동선(#226) 지역 판정·카카오 후보: 카카오 응답은 가짜로 바꿔 끼운다(네트워크·키 없음)."""
import unittest

from engine import anywhere, data

GANGNAM = {"lat": 37.4979, "lng": 127.0276, "name": "강남역"}
NOWON = {"lat": 37.6542, "lng": 127.0568, "name": "노원역"}
HONGDAE = {"lat": 37.5563, "lng": 126.9220, "name": "홍대입구역"}     # 마포 지역 bbox 안 → 핵심 흐름
JAMSIL = {"lat": 37.5133, "lng": 127.1001}

_CATS = {"FD6": ["음식점 > 한식 > 육류,고기 > 삼겹살", "음식점 > 술집 > 호프,요리주점", "음식점 > 일식 > 초밥,롤",
                 "음식점 > 한식 > 국밥", "음식점 > 술집 > 이자카야"],
         "CE7": ["음식점 > 카페 > 커피전문점", "음식점 > 카페 > 테마카페 > 디저트카페"]}
_DONG = {"FD6": "서울 {gu} {dong} 1-1", "CE7": "서울 {gu} {dong} 2-3"}


def fake_http(count=15, calls=None, fail=False):
    """카테고리·페이지마다 count 곳. 좌표는 요청 중심 둘레 1km 안에 고르게(결정적)."""
    def get(url, params, key, timeout):
        if calls is not None:
            calls.append((url, dict(params)))
        if fail:
            raise TimeoutError("fake")
        if "keyword" in url:
            q = params["query"]
            if q == "없는곳":
                return {"documents": []}
            return {"documents": [{"place_name": q, "x": str(GANGNAM["lng"]), "y": str(GANGNAM["lat"])}]}
        grp, page = params["category_group_code"], int(params["page"])
        lat, lng = float(params["y"]), float(params["x"])
        gu, dong = ("강남구", "역삼동") if lat < 37.6 else ("노원구", "상계동")
        docs = []
        for i in range(count):
            n = page * 100 + i
            dlat = ((n * 37) % 17 - 8) * 0.0009
            dlng = ((n * 53) % 19 - 9) * 0.0010
            docs.append({"id": f"{grp}{n}", "place_name": f"{'카페' if grp == 'CE7' else '가게'}{grp}-{n}",
                         "category_name": _CATS[grp][n % len(_CATS[grp])], "x": f"{lng + dlng:.6f}",
                         "y": f"{lat + dlat:.6f}", "phone": "02-000-0000",
                         "address_name": _DONG[grp].format(gu=gu, dong=dong),
                         "place_url": f"http://place.map.kakao.com/{n}"})
        return {"documents": docs, "meta": {"is_end": page >= 3}}
    return get


STATIONS = [
    {"name": "강남", "lines": ["2"], "lat": 37.497414, "lng": 127.028008, "last_train": "00:54",
     "last_train_weekend": "23:55", "last_trains": [{"to": "삼성", "time": "00:54"}]},
    {"name": "노원", "lines": ["4", "7"], "lat": 37.655553, "lng": 127.061869, "last_train": "01:00",
     "last_train_weekend": "00:05", "last_trains": [{"to": "당고개", "time": "01:00"}]},
]


class _Base(unittest.TestCase):
    def setUp(self):
        anywhere.clear_cache()
        self._http, self._key, self._st = anywhere._http_get, anywhere._api_key, data.seoul_stations
        anywhere._http_get = fake_http()
        anywhere._api_key = lambda: "test-key"
        data.seoul_stations = lambda: list(STATIONS)

    def tearDown(self):
        anywhere._http_get, anywhere._api_key, data.seoul_stations = self._http, self._key, self._st
        anywhere.clear_cache()

    def req(self, center, **kw):
        r = {"area": "auto", "center": center, "mode": "daily", "start": "2026-12-15T19:00:00+09:00",
             "duration_min": 180, "party_size": 2, "budget_per_person": 60000, "prefs": [], "lang": "ko"}
        r.update(kw)
        return r


class TestResolve(_Base):
    def test_core_and_temp(self):
        self.assertEqual(anywhere.resolve(self.req(JAMSIL))["area"], "jamsil")
        self.assertEqual(anywhere.resolve(self.req(HONGDAE))["area"], "mapo")
        r = anywhere.resolve(self.req(GANGNAM))
        self.assertEqual(r["area"], "g_37498_127028")
        self.assertEqual(r["analysis_scope"], "basic")
        self.assertTrue(data.is_temp(r["area"]))
        self.assertAlmostEqual(data.area(r["area"])["bbox"][1] - data.area(r["area"])["bbox"][0], 0.06)
        with self.assertRaises(anywhere.PlanUnavailable) as cm:
            anywhere.resolve(self.req({"lat": 39.03, "lng": 125.75}))   # 평양: 국외
        self.assertEqual(cm.exception.code, "outside_korea")
        self.assertTrue(data.is_temp(anywhere.resolve(self.req({"lat": 37.30, "lng": 127.00}))["area"]))   # 수원

    def test_place_query_geocoded(self):
        r = anywhere.resolve({"area": "auto", "place_query": "강남역"})
        self.assertEqual(r["area"], "g_37498_127028")
        self.assertEqual(r["center"]["name"], "강남역")
        with self.assertRaises(anywhere.PlanUnavailable) as cm:
            anywhere.resolve({"area": "auto", "place_query": "없는곳"})
        self.assertEqual(cm.exception.code, "bad_center")

    def test_kind_mapping(self):
        self.assertEqual(anywhere.kind_of("음식점 > 술집 > 호프,요리주점"), "bar")
        self.assertEqual(anywhere.kind_of("음식점 > 카페 > 테마카페 > 디저트카페", "CE7"), "dessert")
        self.assertEqual(anywhere.kind_of("음식점 > 카페 > 커피전문점", "CE7"), "cafe")
        self.assertEqual(anywhere.kind_of("음식점 > 한식 > 국밥", "FD6"), "restaurant")

    def test_fetch_cached_and_concurrent_pages(self):
        calls = []
        anywhere._http_get = fake_http(calls=calls)
        a = anywhere.fetch_pois(GANGNAM["lat"], GANGNAM["lng"])
        b = anywhere.fetch_pois(GANGNAM["lat"] + 0.001, GANGNAM["lng"])       # 같은 0.005° 격자
        self.assertIs(a, b)
        self.assertEqual(len(calls), 5)                                          # FD6 3쪽 + CE7 2쪽
        self.assertEqual({c[1]["radius"] for c in calls}, {anywhere.RADIUS_M})

    def test_no_key_or_failure(self):
        anywhere._api_key = lambda: ""
        with self.assertRaises(anywhere.PlanUnavailable) as cm:
            anywhere.resolve(self.req(NOWON))
        self.assertEqual(cm.exception.code, "places_unavailable")
        anywhere._api_key = lambda: "k"
        anywhere._http_get = fake_http(fail=True)
        with self.assertRaises(anywhere.PlanUnavailable) as cm:
            anywhere.resolve(self.req(NOWON))
        self.assertEqual(cm.exception.code, "places_unavailable")


class TestNationwide(_Base):
    """#375: 서울 밖(부산 서면·대전 둔산) 출발도 기본 모드로 동선을 만들고, 막차는 지어내지 않는다."""
    SEOMYEON = {"lat": 35.1578, "lng": 129.0590, "name": "서면역"}
    DUNSAN = {"lat": 36.3504, "lng": 127.3845, "name": "대전시청"}

    def plan(self, center, **kw):
        from engine import router, transit_route
        transit_route.set_fetcher(lambda o, d, dep: None)   # ODsay 호출 없음
        try:
            return router.plan_packages(self.req(center, **kw), k=2)
        finally:
            transit_route.set_fetcher(None)

    def test_busan_start_local_home_taxi_no_fake_last_train(self):
        pk = self.plan(self.SEOMYEON, home={"lat": 35.1631, "lng": 129.1635, "name": "해운대"})
        self.assertTrue(pk)
        p = pk[0]
        self.assertTrue(p["meta"]["area"].startswith("g_"))
        self.assertTrue(any(s.get("role") == "poi" or s.get("kind") == "poi" for s in p["stops"]))
        hp = p["home_plan"]
        self.assertEqual(hp["mode"], "taxi_solo")
        self.assertTrue(hp["last_train_unknown"])
        self.assertIsNone(hp["last_train"])
        self.assertFalse(p["last_train_known"])
        self.assertEqual(hp["home_region"], "local")
        self.assertFalse(hp["taxi"]["out_of_city_surcharge"])
        self.assertNotIn("N버스", str(hp["alternatives"]))
        self.assertEqual(p["stops"][-1]["kind"], "home")

    def test_daejeon_start_seoul_home_is_long_haul(self):
        p = self.plan(self.DUNSAN, home={"lat": 37.5133, "lng": 127.1001, "name": "잠실"})[0]
        hp = p["home_plan"]
        self.assertEqual(hp["mode"], "long_haul")
        self.assertIsNone(hp["long_haul"]["last_departure"])
        self.assertIn("코레일", hp["long_haul"]["message"])
        self.assertNotEqual(p["stops"][-1]["kind"], "home")
        self.assertNotIn("intercity", hp)

    def test_jeju_ok_abroad_not(self):
        self.assertTrue(anywhere.in_korea(33.4996, 126.5312))     # 제주시청
        self.assertTrue(anywhere.in_korea(37.4844, 130.9057))     # 울릉
        self.assertFalse(anywhere.in_korea(34.69, 135.50))       # 오사카


if __name__ == "__main__":
    unittest.main()
