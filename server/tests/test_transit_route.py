"""server/transit_route.py(#258): ODsay 응답 해석·캐시·키 보호. 네트워크 없이 _http_get 을 바꿔 끼운다."""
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
