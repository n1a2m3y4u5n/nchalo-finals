"""외부 도보 라우터 대체(#377): HTTP 는 전부 가짜로 바꿔 끼운다(네트워크 없음)."""
import os
import re
import unittest
from unittest import mock

from engine import extroute, hooks_walknet, leg_geometry, walknet

A = (37.4979, 127.0276)       # 강남역 근처(핵심 3개 지역 밖)
B = (37.5005, 127.0360)
TEMP = "g_37498_127028"


def osrm_doc(coords, meters=700.0):
    return {"code": "Ok", "routes": [{"distance": meters, "duration": meters / 1.3,
                                      "geometry": {"type": "LineString", "coordinates": coords}}]}


def ok_http(calls):
    def fake(url, timeout):
        calls.append((url, timeout))
        return osrm_doc([[A[1], A[0]], [A[1], B[0]], [B[1], B[0]]])
    return fake


class Base(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"NCHALO_EXTROUTE_DISABLE": "0"})
        self.env.start()
        extroute.clear_cache()
        self.calls = []
        self.http = mock.patch.object(extroute, "_http_get", ok_http(self.calls))
        self.http.start()

    def tearDown(self):
        self.http.stop()
        self.env.stop()
        extroute.clear_cache()


def extroute_encode(points):
    """테스트용 Valhalla 폴리라인6 인코더."""
    out, plat, plng = [], 0, 0
    for lat, lng in points:
        la, ln = round(lat * 1e6), round(lng * 1e6)
        for v in (la - plat, ln - plng):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plng = la, ln
    return "".join(out)


class FootRoute(Base):
    def test_line_follows_router_and_keeps_endpoints(self):
        r = extroute.foot_route(A, B)
        self.assertEqual(r["source"], "osm-foot")
        self.assertEqual(r["line"][0], [round(A[0], 5), round(A[1], 5)])
        self.assertEqual(r["line"][-1], [round(B[0], 5), round(B[1], 5)])
        self.assertEqual(len(r["line"]), 3)
        self.assertAlmostEqual(r["distance_km"], 0.7)
        url, timeout = self.calls[0]
        self.assertEqual(timeout, extroute.TIMEOUT_S)
        self.assertIn("/routed-foot/route/v1/foot/127.027600,37.497900;127.036000,37.500500", url)
        self.assertIn("overview=full", url)
        self.assertIn("geometries=geojson", url)

    def test_user_agent_names_app_without_email(self):
        self.assertIn("nchalo", extroute.USER_AGENT)
        self.assertIsNone(re.search(r"\S+@\S+", extroute.USER_AGENT))

    def test_cached_second_call_does_not_hit_network(self):
        extroute.foot_route(A, B)
        extroute.foot_route({"lat": A[0], "lng": A[1]}, {"lat": B[0], "lng": B[1]})
        self.assertEqual(len(self.calls), 1)

    def test_failure_returns_none_and_is_cached(self):
        def boom(url, timeout):
            self.calls.append(url)
            raise TimeoutError("slow")
        with mock.patch.object(extroute, "_http_get", boom):
            self.assertIsNone(extroute.foot_route(A, B))
            self.assertIsNone(extroute.foot_route(A, B))
        self.assertEqual(len(self.calls), 2)       # 두 서버에 한 번씩(재시도는 클라이언트가 한다), 두 번째 호출은 캐시

    def test_no_route_answer_is_none(self):
        with mock.patch.object(extroute, "_http_get", lambda u, t: {"code": "NoRoute", "routes": []}):
            self.assertIsNone(extroute.foot_route(A, B))

    def test_breaker_stops_calling_after_repeated_failures(self):
        def boom(url, timeout):
            self.calls.append(url)
            raise OSError("down")
        with mock.patch.object(extroute, "_http_get", boom):
            for i in range(6):
                extroute.foot_route((37.4979 + i * 0.001, 127.0276), (37.5005, 127.0360))
        # OSRM 은 연속 3번, Valhalla 는 연속 2번 실패하면 쉰다
        self.assertEqual(len(self.calls), extroute.BREAK_AFTER + extroute.BREAK_AFTER_BY['valhalla'])

    def test_server_that_just_failed_is_asked_last(self):
        poly = extroute_encode([[37.4979, 127.0276], [37.5005, 127.0360]])
        urls = []

        def fake(url, timeout):
            urls.append(url)
            if "valhalla" not in url:
                raise TimeoutError("osrm down")
            return {"trip": {"summary": {"length": 0.5}, "legs": [{"shape": poly}]}}
        with mock.patch.object(extroute, "_http_get", fake):
            extroute.foot_route(A, B)
            urls.clear()
            extroute.foot_route((37.4981, 127.0276), B)
        self.assertEqual(len(urls), 1)
        self.assertIn("valhalla", urls[0])

    def test_valhalla_answers_when_fossgis_osrm_is_down(self):
        poly = extroute_encode([[37.4979, 127.0276], [37.4990, 127.0300], [37.5005, 127.0360]])

        def fake(url, timeout):
            self.calls.append(url)
            if "valhalla" not in url:
                raise TimeoutError("osrm down")
            return {"trip": {"summary": {"length": 0.55}, "legs": [{"shape": poly}]}}
        with mock.patch.object(extroute, "_http_get", fake):
            r = extroute.foot_route(A, B)
        self.assertEqual(r["source"], "osm-valhalla")
        self.assertEqual(r["line"][1], [37.499, 127.03])
        self.assertAlmostEqual(r["distance_km"], 0.55)
        self.assertEqual(len(self.calls), 2)
        self.assertIn("pedestrian", self.calls[1])

    def test_same_spot_needs_no_network(self):
        r = extroute.foot_route(A, (A[0] + 0.00001, A[1]))
        self.assertEqual(len(r["line"]), 2)
        self.assertEqual(self.calls, [])

    def test_concurrent_same_pair_asks_once(self):
        import threading
        out = []
        ts = [threading.Thread(target=lambda: out.append(extroute.foot_route(A, B))) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(out), 6)
        self.assertTrue(all(out))
        self.assertEqual(len(self.calls), 1)

    def test_too_far_and_disabled_skip_network(self):
        self.assertIsNone(extroute.foot_route(A, (37.30, 127.0)))
        with mock.patch.dict(os.environ, {"NCHALO_EXTROUTE_DISABLE": "1"}):
            self.assertIsNone(extroute.foot_route(A, B))
        self.assertEqual(self.calls, [])


CAR_A = (37.5665, 126.9780)
CAR_B = (37.5133, 127.1001)      # 약 8km


class CarRoute(Base):
    def test_car_uses_car_router_and_returns_road_time(self):
        calls = []

        def fake(url, timeout):
            calls.append((url, timeout))
            return {"code": "Ok", "routes": [{"distance": 9100.0, "duration": 1260.0,
                                              "geometry": {"type": "LineString", "coordinates": [[CAR_A[1], CAR_A[0]], [127.0, 37.55], [CAR_B[1], CAR_B[0]]]}}]}
        with mock.patch.object(extroute, "_http_get", fake):
            r = extroute.car_route(CAR_A, CAR_B)
            again = extroute.car_route(CAR_A, CAR_B)
        self.assertIn("/routed-car/route/v1/driving/126.978000,37.566500;127.100100,37.513300", calls[0][0])
        self.assertEqual(len(calls), 1)                      # 두 번째는 캐시
        self.assertEqual(r["source"], "osm-car")
        self.assertEqual(r["minutes"], 21.0)
        self.assertAlmostEqual(r["distance_km"], 9.1)
        self.assertEqual(r["line"][0], [round(CAR_A[0], 5), round(CAR_A[1], 5)])
        self.assertEqual(again["line"], r["line"])

    def test_car_and_foot_caches_are_separate(self):
        extroute.foot_route(A, B)
        n = len(self.calls)
        extroute.car_route(A, B)
        self.assertEqual(len(self.calls), n + 1)
        self.assertIn("routed-car", self.calls[-1][0])

    def test_car_allows_long_trips_but_not_beyond_limit(self):
        self.assertIsNone(extroute.foot_route(CAR_A, CAR_B))        # 도보는 6km 까지
        self.assertIsNotNone(extroute.car_route(CAR_A, CAR_B))
        self.assertIsNone(extroute.car_route(CAR_A, (37.0, 127.0)))  # 60km 넘음

    def test_car_valhalla_uses_auto_costing_when_osrm_down(self):
        poly = extroute_encode([list(CAR_A), [37.54, 127.0], list(CAR_B)])
        urls = []

        def fake(url, timeout):
            urls.append(url)
            if "valhalla" not in url:
                raise TimeoutError("down")
            return {"trip": {"summary": {"length": 9.0, "time": 900.0}, "legs": [{"shape": poly}]}}
        with mock.patch.object(extroute, "_http_get", fake):
            r = extroute.car_route(CAR_A, CAR_B)
        self.assertEqual(r["source"], "osm-valhalla-car")
        self.assertEqual(r["minutes"], 15.0)
        self.assertIn("%22costing%22%3A%22auto%22", urls[1])

    def test_car_hook_modes_car_and_taxi_and_straight_fallback(self):
        for mode in ("car", "taxi"):
            r = hooks_walknet.route({"area": "auto", "a": CAR_A, "b": CAR_B, "mode": mode})
            self.assertEqual(r["mode"], "car")
            self.assertFalse(r["fallback"])
            self.assertEqual(r["source"], "osm-car")
        extroute.clear_cache()
        with mock.patch.object(extroute, "_http_get", side_effect=OSError("down")):
            r = hooks_walknet.route({"area": "auto", "a": CAR_A, "b": CAR_B, "mode": "taxi"})
        self.assertTrue(r["fallback"] and r["approximate"])
        self.assertEqual(len(r["line"]), 2)
        self.assertGreater(r["minutes"], 0)


class Latency(Base):
    def test_dead_valhalla_only_costs_two_calls_then_is_skipped(self):
        """OSRM 이 가끔 실패하고 Valhalla 는 늘 죽어 있어도, 두 번 실패하면 Valhalla 를 건너뛴다(지연 방지)."""
        calls = []

        def fake(url, timeout):
            calls.append((("valhalla" if "valhalla" in url else "osrm"), timeout))
            raise TimeoutError("down")
        with mock.patch.object(extroute, "_http_get", fake):
            for i in range(3):
                extroute.foot_route((37.4979 + i * 0.001, 127.0276), B)
        self.assertEqual([c for c in calls if c[0] == "valhalla"].__len__(), 2)
        self.assertTrue(all(t == extroute.VALHALLA_TIMEOUT_S for n, t in calls if n == "valhalla"))
        self.assertTrue(all(t == extroute.TIMEOUT_S for n, t in calls if n == "osrm"))
        self.assertLess(extroute.VALHALLA_TIMEOUT_S, extroute.TIMEOUT_S)

    def test_failure_is_cached_only_briefly_so_client_retries_can_recover(self):
        with mock.patch.object(extroute, "_http_get", side_effect=OSError("down")):
            self.assertIsNone(extroute.foot_route(A, B))
        self.assertLessEqual(extroute.FAIL_TTL_S, 15)
        key = next(iter(extroute._cache))
        extroute._cache[key] = (0.0, None)                  # 실패 기록이 지났다고 치고
        self.assertIsNotNone(extroute.foot_route(A, B))     # 다시 물으면 받는다


class RouteHook(Base):
    def test_temp_area_gets_real_street_line(self):
        r = hooks_walknet.route({"area": TEMP, "a": {"lat": A[0], "lng": A[1]}, "b": {"lat": B[0], "lng": B[1]}})
        self.assertFalse(r["fallback"])
        self.assertFalse(r["approximate"])
        self.assertEqual(r["source"], "osm-foot")
        self.assertGreater(len(r["line"]), 2)

    def test_auto_uses_core_graph_when_points_inside(self):
        stadium = {"lat": 37.5194, "lng": 127.1224}
        samjeon = {"lat": 37.5148, "lng": 127.1189}
        r = hooks_walknet.route({"area": "auto", "a": stadium, "b": samjeon})
        self.assertFalse(r["fallback"])
        self.assertEqual(r["area"], "jamsil")
        self.assertEqual(self.calls, [])

    def test_all_routers_failing_gives_straight_flagged_fallback(self):
        with mock.patch.object(extroute, "_http_get", side_effect=OSError("down")):
            r = hooks_walknet.route({"area": TEMP, "a": A, "b": B})
        self.assertTrue(r["fallback"])
        self.assertTrue(r["approximate"])
        self.assertEqual(len(r["line"]), 2)

    def test_unknown_plain_area_still_key_error(self):
        with self.assertRaises(KeyError):
            hooks_walknet.route({"area": "busan", "a": A, "b": B})

    def test_far_point_from_core_graph_uses_external_router(self):
        r = hooks_walknet.route({"area": "jamsil", "a": A, "b": B})
        self.assertFalse(r["fallback"])
        self.assertEqual(r["source"], "osm-foot")


class LegGeometry(Base):
    def test_road_falls_back_to_external_router_when_no_graph(self):
        with mock.patch.object(hooks_walknet, "walk_leg", return_value=None):
            line = leg_geometry._road(TEMP, A, B)
        self.assertEqual(len(line), 3)

    def test_apply_marks_leg_as_road_not_approx(self):
        pkg = {"area": TEMP,
               "stops": [{"order": 1, "kind": "anchor", "lat": A[0], "lng": A[1]},
                         {"order": 2, "kind": "alley", "lat": B[0], "lng": B[1]}],
               "legs": [{"from": 1, "to": 2, "mode": "walk", "routed": False,
                         "line": [[A[0], A[1]], [B[0], B[1]]]}]}
        with mock.patch.object(hooks_walknet, "walk_leg", return_value=None):
            leg_geometry.apply(pkg, road=True)
        lg = pkg["legs"][0]
        self.assertFalse(lg["line_approx"])
        self.assertEqual(lg["geometry"], "road")
        self.assertGreater(len(lg["line"]), 2)


if __name__ == "__main__":
    unittest.main()
