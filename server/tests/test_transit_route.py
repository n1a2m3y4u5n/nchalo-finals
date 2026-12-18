"""server/transit_route.py(#258): ODsay 응답 해석·캐시·키 보호. 네트워크 없이 _http_get 을 바꿔 끼운다."""
import json
import logging
import os
import unittest
from unittest import mock

from server import transit_route as tr

KEY = "ab+cd/ef=gh"

RESP = {"result": {"searchType": 0, "path": [{"pathType": 1, "info": {
    "totalTime": 58, "payment": 1550, "busTransitCount": 0, "subwayTransitCount": 2,
    "firstStartStation": "방이", "lastEndStation": "마곡나루"}, "subPath": [
    {"trafficType": 3, "distance": 350, "sectionTime": 5},
    {"trafficType": 1, "distance": 1100, "sectionTime": 2, "stationCount": 1, "startName": "방이",
     "endName": "올림픽공원", "lane": [{"name": "수도권 5호선", "subwayCode": 5}],
     "passStopList": {"stations": [{"stationName": "방이", "x": "127.126133", "y": "37.508857"},
                                   {"stationName": "올림픽공원", "x": "127.130", "y": "37.516"}]}},
    {"trafficType": 3, "distance": 200, "sectionTime": 3},
    {"trafficType": 1, "distance": 30000, "sectionTime": 44, "stationCount": 14, "startName": "올림픽공원",
     "endName": "마곡나루", "lane": [{"name": "수도권 9호선(급행)", "subwayCode": 109}],
     "startX": 127.130, "startY": 37.516, "endX": 126.827, "endY": 37.566},
    {"trafficType": 3, "distance": 300, "sectionTime": 4}]}]}}


class Odsay(unittest.TestCase):
    def setUp(self):
        tr.clear_cache()

    def tearDown(self):
        tr.clear_cache()

    def run_search(self, resp, env=None):
        seen = []

        def fake(url, headers=None, timeout=None):
            seen.append((url, headers, timeout))
            if isinstance(resp, Exception):
                raise resp
            return resp
        with mock.patch.dict(os.environ, env if env is not None else {"ODSAY_API_KEY": KEY}, clear=False), \
                mock.patch.object(tr, "_http_get", fake):
            out = tr.search((37.5089, 127.1261), (37.5602, 126.8254), "2026-12-18T23:47:00+09:00")
        return out, seen

    def test_parse_transfer_path(self):
        out, seen = self.run_search(RESP)
        p = out["paths"][0]
        self.assertEqual((p["total_min"], p["fare_won"]), (58.0, 1550))
        rides = [s for s in p["sections"] if s["mode"] != "walk"]
        self.assertEqual([s["lines"] for s in rides], [["수도권 5호선"], ["수도권 9호선(급행)"]])
        self.assertEqual(rides[0]["path"], [[37.508857, 127.126133], [37.516, 127.13]])
        self.assertEqual(rides[1]["path"], [[37.516, 127.13], [37.566, 126.827]])   # passStopList 없으면 양끝
        url, headers, timeout = seen[0]
        self.assertIn("apiKey=ab%2Bcd%2Fef%3Dgh", url)
        self.assertNotIn(KEY, url)
        self.assertIn("SX=127.126000&SY=37.509000&EX=126.825000&EY=37.560000", url)
        self.assertEqual(headers, {"Referer": "https://nchalo-seoul-night.fly.dev"})
        self.assertEqual(timeout, 3.0)

    def test_bus_type_kept_for_line_color(self):
        bus = {"result": {"path": [{"info": {"totalTime": 30}, "subPath": [
            {"trafficType": 2, "sectionTime": 25, "stationCount": 9, "startName": "A", "endName": "B",
             "lane": [{"busNo": "3216", "type": 12}], "startX": 127.1, "startY": 37.5, "endX": 127.2, "endY": 37.6}]}]}}
        sec = tr.parse(bus)["paths"][0]["sections"][0]
        self.assertEqual((sec["lines"], sec["bus_type"]), (["3216"], 12))

    def test_cache_key_and_reuse(self):
        k = tr.cache_key((37.50891, 127.12612), (37.56021, 126.82544), "2026-12-18T23:47:00+09:00")
        self.assertEqual(k, ("odsay", (37.509, 127.126), (37.56, 126.825), "2026-12-18T23:40"))
        self.run_search(RESP)
        with mock.patch.dict(os.environ, {"ODSAY_API_KEY": KEY}), \
                mock.patch.object(tr, "_http_get", side_effect=AssertionError("cache miss")):
            self.assertIsNotNone(tr.search((37.50889, 127.12608), (37.5602, 126.8254), "2026-12-18T23:41:00+09:00"))

    def test_error_and_failure_cached_none(self):
        for resp in ({"error": {"code": "500", "msg": "서버 오류"}},
                     {"error": [{"code": "-98", "message": "검색 결과 없음"}]},
                     {"error": {"code": "ApiKeyAuthFailed", "msg": "bad"}}, {"result": {"path": []}}):
            tr.clear_cache()
            out, _ = self.run_search(resp)
            self.assertIsNone(out)
        out, seen = self.run_search(RESP)               # 실패도 5분 캐시 → 다시 부르지 않음
        self.assertIsNone(out)
        self.assertEqual(seen, [])

    def test_key_never_logged_or_raised(self):
        err = RuntimeError(f"boom https://api.odsay.com/?apiKey={KEY}")
        with self.assertLogs("nchalo.server", level=logging.WARNING) as cm:
            out, _ = self.run_search(err)
        self.assertIsNone(out)
        text = "\n".join(cm.output)
        self.assertNotIn(KEY, text)
        self.assertNotIn("ab%2Bcd", text)
        tr.clear_cache()
        with self.assertLogs("nchalo.server", level=logging.WARNING) as cm:
            self.run_search({"error": {"code": "ApiKeyAuthFailed", "msg": KEY}})
        self.assertNotIn(KEY, "\n".join(cm.output))

    def test_no_key_no_call(self):
        with mock.patch.dict(os.environ, {"ODSAY_API_KEY": ""}):
            out, seen = self.run_search(RESP, env={"ODSAY_API_KEY": ""})
        self.assertIsNone(out)
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()


class OdsayBreaker(unittest.TestCase):
    """한도에 걸려도 호출을 멈추고 근사(None)로 넘어가는지(#268)."""
    def setUp(self):
        tr.clear_cache()
        p = mock.patch.object(tr, "_sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        tr.clear_cache()

    def call(self, fake, i=0, env=None):
        e = {"ODSAY_API_KEY": KEY, **(env or {})}
        with mock.patch.dict(os.environ, e, clear=False), mock.patch.object(tr, "_http_get", fake):
            return tr.search((37.50 + i * 0.01, 127.12), (37.56, 126.82), "2026-12-18T23:47:00+09:00")

    def test_quota_error_stops_calls_until_midnight(self):
        calls = []

        def fake(url, headers=None, timeout=None):
            calls.append(1)
            return {"error": [{"code": "LimitExceeded", "message": "over"}]}
        self.assertIsNone(self.call(fake, 0))
        for i in range(1, 5):
            self.assertIsNone(self.call(fake, i))
        self.assertEqual(len(calls), 1)
        st = tr.status()
        self.assertTrue(st["blocked"])
        self.assertEqual(st["blocked_reason"], "quota")
        self.assertTrue(st["blocked_until"].endswith("T00:00:00+09:00"))

    def test_http_429_and_auth(self):
        import urllib.error
        for code, reason in ((429, "rate"), (403, "auth")):
            tr.clear_cache()

            def fake(url, headers=None, timeout=None, code=code):
                raise urllib.error.HTTPError("https://api.odsay.com/x", code, "x", {}, None)
            self.assertIsNone(self.call(fake))
            self.assertEqual(tr.status()["blocked_reason"], reason)
            self.assertNotIn(KEY, json.dumps(tr.status()))

    def test_daily_limit(self):
        calls = []

        def fake(url, headers=None, timeout=None):
            calls.append(1)
            return RESP
        for i in range(4):
            self.call(fake, i, {"ODSAY_DAILY_LIMIT": "2"})
        self.assertEqual(len(calls), 2)
        self.assertEqual(tr.status()["blocked_reason"], "daily_limit")

    def test_three_timeouts_open_breaker_then_recover(self):
        calls = []

        def boom(url, headers=None, timeout=None):
            calls.append(1)
            raise TimeoutError()
        for i in range(5):
            self.assertIsNone(self.call(boom, i))
        self.assertEqual(len(calls), 3)
        self.assertEqual(tr.status()["blocked_reason"], "streak")
        with mock.patch.object(tr.time, "time", return_value=tr.time.time() + tr.STREAK_BREAK_S + 1):
            self.assertIsNotNone(self.call(lambda *a, **k: RESP, 9))

    def test_no_result_error_does_not_trip(self):
        def fake(url, headers=None, timeout=None):
            return {"error": {"code": "-98", "msg": "no result"}}
        for i in range(5):
            self.assertIsNone(self.call(fake, i))
        self.assertFalse(tr.status()["blocked"])


class OdsayRateLimit(unittest.TestCase):
    """#318: 본문 error.code 429(초당 제한)는 하루 한도가 아니다 → 한 번 다시 묻고, 안 되면 잠깐만 쉰다."""
    def setUp(self):
        tr.clear_cache()
        self.slept = []
        p = mock.patch.object(tr, "_sleep", self.slept.append)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(tr.clear_cache)

    def call(self, fake, i=0):
        with mock.patch.dict(os.environ, {"ODSAY_API_KEY": KEY}, clear=False), mock.patch.object(tr, "_http_get", fake):
            return tr.search((37.50 + i * 0.01, 127.12), (37.49, 126.72), "2026-12-19T22:55:00+09:00")

    def test_body_429_retries_once_then_succeeds(self):
        seq = [{"error": [{"code": "429", "message": "Too Many Requests"}]}, RESP]
        out = self.call(lambda *a, **k: seq.pop(0))
        self.assertIsNotNone(out)
        self.assertIn(tr.RETRY_S, self.slept)
        self.assertFalse(tr.status()["blocked"])

    def test_body_429_twice_short_break_not_midnight(self):
        calls = []

        def fake(*a, **k):
            calls.append(1)
            return {"error": {"code": "429", "msg": "Too Many Requests"}}
        self.assertIsNone(self.call(fake))
        self.assertEqual(len(calls), 2)
        st = tr.status()
        self.assertEqual(st["blocked_reason"], "rate")
        self.assertFalse(st["blocked_until"].endswith("T00:00:00+09:00"))
        # 쉬는 시간이 지나면 다시 묻고, 성공하면 바로 정상(캐시에 실패로 남지 않았다)
        with mock.patch.object(tr.time, "time", return_value=tr.time.time() + tr.RATE_BREAK_S + 1):
            self.assertIsNotNone(self.call(lambda *a, **k: RESP))
            self.assertFalse(tr.status()["blocked"])

    def test_repeated_rate_breaks_become_quota(self):
        t = [tr.time.time()]

        def fake(*a, **k):
            return {"error": {"code": "429"}}
        with mock.patch.object(tr.time, "time", side_effect=lambda: t[0]):
            for i in range(tr.RATE_TRIPS_QUOTA):
                self.call(fake, i)
                t[0] += tr.RATE_BREAK_S + 1
        self.assertEqual(tr.status()["blocked_reason"], "quota")

    def test_calls_are_spaced(self):
        for i in range(3):
            self.call(lambda *a, **k: RESP, i)
        self.assertTrue(any(0 < s <= tr.MIN_GAP_S for s in self.slept))

    def test_intercity_sections_parsed(self):
        resp = {"result": {"searchType": 1, "path": [{"pathType": 11, "info": {"totalTime": 120, "payment": 23700},
                "subPath": [{"trafficType": 4, "sectionTime": 60, "distance": 160000, "startName": "서울",
                             "endName": "대전", "startX": 126.97, "startY": 37.55, "endX": 127.43, "endY": 36.33}]}]}}
        out = tr.parse(resp)
        sec = out["paths"][0]["sections"][0]
        self.assertEqual((sec["mode"], sec["start"], sec["end"]), ("train", "서울", "대전"))


# ODsay 는 운영에서 끔(12-19, server/transit_route.enabled). 이 파일은 클라이언트 자체를 시험하므로 켜고 돈다.
_ODSAY_OLD = None


def setUpModule():
    global _ODSAY_OLD
    import os
    _ODSAY_OLD = os.environ.get("NCHALO_ODSAY")
    os.environ["NCHALO_ODSAY"] = "1"


def tearDownModule():
    import os
    if _ODSAY_OLD is None:
        os.environ.pop("NCHALO_ODSAY", None)
    else:
        os.environ["NCHALO_ODSAY"] = _ODSAY_OLD
