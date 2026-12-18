"""실시간 도시데이터 파서(저장된 실제 응답)와 /api/realtime/{code} 동작."""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

import httpx

from server.realtime import RealtimeError, RealtimeService, parse_citydata
from server.tests.helpers import Env, load_sample


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.s = parse_citydata(load_sample())

    def test_core(self):
        s = self.s
        self.assertEqual(s["code"], "POI009")
        self.assertEqual(s["name"], "광화문·덕수궁")
        self.assertIs(s["simulated"], False)
        self.assertEqual(s["congestion"]["level"], "보통")
        self.assertTrue(s["congestion"]["message"].startswith("사람이 몰려있을 수 있지만"))
        self.assertEqual(s["congestion"]["time"], "2026-11-24T09:55:00+09:00")
        self.assertEqual((s["population"]["min"], s["population"]["max"]), (42000, 44000))
        self.assertEqual(s["population"]["age_rates"]["30"], 25.5)

    def test_forecast_12h(self):
        f = self.s["forecast"]
        self.assertEqual(len(f), 12)
        self.assertEqual(f[0], {"time": "2026-11-24T11:00:00+09:00", "level": "약간 붐빔",
                                "people_min": 42000, "people_max": 44000})

    def test_transit(self):
        sub, bus = self.s["transit"]["subway"], self.s["transit"]["bus"]
        self.assertEqual(sub["5min"]["board"], {"min": 150, "max": 200})
        self.assertEqual(sub["10min"]["alight"], {"min": 2500, "max": 2600})
        self.assertEqual(sub["30min"]["board"], {"min": 1000, "max": 1100})
        self.assertEqual(sub["today"]["alight"], {"min": 83100, "max": 83200})
        self.assertEqual(sub["stations"], 4)
        self.assertEqual(sub["nearby"][0]["name"], "경복궁")
        self.assertEqual(bus["5min"]["board"], {"min": 90, "max": 100})
        self.assertEqual(bus["30min"]["alight"], {"min": 1200, "max": 1300})
        self.assertEqual(bus["stations"], 41)

    def test_weather_air(self):
        w = self.s["weather"]
        self.assertEqual(w["temp_c"], 0.0)
        self.assertIsNone(w["precipitation"])  # '-' → None
        self.assertEqual(w["air"]["level"], "좋음")
        self.assertEqual(w["air"]["pm10"], 23)
        self.assertEqual(w["air"]["pm25_level"], "좋음")
        self.assertEqual(len(w["next_hours"]), 12)
        self.assertEqual(w["next_hours"][0]["time"], "2026-11-24T11:00:00+09:00")

    def test_events_commerce_road(self):
        self.assertEqual(len(self.s["events"]), 4)
        e = self.s["events"][0]
        self.assertIn("서울탐험대", e["name"])
        self.assertAlmostEqual(e["lat"], 37.5663, places=3)
        c = self.s["commerce"]
        self.assertEqual(c["level"], "한산한")
        self.assertEqual(c["payment_count"], 78)
        self.assertEqual(c["payment_amount"], {"min": 850000, "max": 900000})
        self.assertEqual(c["time"], "2026-11-24T10:10:00+09:00")
        self.assertEqual(c["categories"][0]["mid"], "제과/커피/패스트푸드")
        self.assertEqual(self.s["road"]["level"], "서행")

    def test_compact_and_json_safe(self):
        text = json.dumps(self.s, ensure_ascii=False, allow_nan=False)
        self.assertLess(len(text.encode("utf-8")), 15_000)  # 원본 150KB → 요약

    def test_errors(self):
        with self.assertRaises(RealtimeError):
            parse_citydata({"RESULT": {"RESULT.CODE": "ERROR-500", "RESULT.MESSAGE": "서버 오류"}})
        with self.assertRaises(RealtimeError):
            parse_citydata({"CITYDATA": {"AREA_CD": "POI001", "LIVE_PPLTN_STTS": []}})
        with self.assertRaises(RealtimeError):
            parse_citydata([1, 2])
        # 일부 블록이 비어도 동작
        raw = load_sample()
        for k in ("WEATHER_STTS", "LIVE_CMRCL_STTS", "LIVE_SUB_PPLTN", "EVENT_STTS", "ROAD_TRAFFIC_STTS"):
            raw["CITYDATA"].pop(k)
        s = parse_citydata(raw)
        self.assertIsNone(s["weather"])
        self.assertIsNone(s["commerce"])
        self.assertIsNone(s["transit"]["subway"])
        self.assertEqual(s["events"], [])


class EndpointTests(unittest.TestCase):
    def make(self, handler):
        self.seen: list[str] = []

        def wrapped(request: httpx.Request):
            self.seen.append(str(request.url))
            return handler(request)

        self.svc = RealtimeService(transport=httpx.MockTransport(wrapped))
        self.env = Env(realtime=self.svc)
        return self.env.client

    def tearDown(self):
        if hasattr(self, "env"):
            self.env.close()

    def sample_ok(self, request):
        return httpx.Response(200, json=load_sample())

    @mock.patch.dict(os.environ, {"SEOUL_API_KEY": ""})
    def test_sample_key_for_poi009_and_cache(self):
        c = self.make(self.sample_ok)
        r = c.get("/api/realtime/POI009")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertIs(body["simulated"], False)
        self.assertEqual(body["key"], "sample")
        self.assertEqual(body["cache"], "miss")
        self.assertEqual(body["population"]["max"], 44000)
        self.assertIn("서울 열린데이터광장", body["attribution"])
        self.assertEqual(self.seen, ["http://openapi.seoul.go.kr:8088/sample/json/citydata/1/5/POI009"])
        r2 = c.get("/api/realtime/poi009")  # 소문자도 허용, 60초 캐시
        self.assertEqual(r2.json()["cache"], "hit")
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(r.headers["cache-control"], "no-store")

    @mock.patch.dict(os.environ, {"SEOUL_API_KEY": ""})
    def test_simulated_without_key(self):
        c = self.make(self.sample_ok)
        r = c.get("/api/realtime/POI109")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertIs(body["simulated"], True)
        self.assertEqual(body["congestion"]["level"], "붐빔")
        self.assertEqual(body["population"]["estimate"], 30000)
        self.assertEqual(len(body["forecast"]), 12)
        self.assertEqual(body["events"][0]["name"], "겨울 콘서트")
        self.assertIn("SEOUL_API_KEY", body["fallback_reason"])
        self.assertEqual(self.seen, [])  # 외부 호출 없음

    @mock.patch.dict(os.environ, {"SEOUL_API_KEY": "SECRETKEY123"})
    def test_source_model_skips_live_key(self):
        c = self.make(self.sample_ok)
        body = c.get("/api/realtime/POI109?source=model").json()
        self.assertIs(body["simulated"], True)  # 키가 있어도 예측 모델 값(콘솔 거점 목록과 같은 기준)
        self.assertEqual(self.seen, [])
        self.assertEqual(c.get("/api/realtime/POI109?source=x").status_code, 422)

    @mock.patch.dict(os.environ, {"SEOUL_API_KEY": "SECRETKEY123"})
    def test_env_key_used_for_any_code(self):
        c = self.make(self.sample_ok)
        body = c.get("/api/realtime/POI109").json()
        self.assertIs(body["simulated"], False)
        self.assertEqual(body["key"], "env")
        self.assertEqual(self.seen, ["http://openapi.seoul.go.kr:8088/SECRETKEY123/json/citydata/1/5/POI109"])
        self.assertNotIn("SECRETKEY123", json.dumps(body, ensure_ascii=False))

    @mock.patch.dict(os.environ, {"SEOUL_API_KEY": "SECRETKEY123"})
    def test_fallback_on_timeout_and_bad_payload(self):
        def boom(request):
            raise httpx.ConnectTimeout(f"timed out {request.url}")

        c = self.make(boom)
        body = c.get("/api/realtime/POI109").json()
        self.assertIs(body["simulated"], True)
        self.assertIn("ConnectTimeout", body["fallback_reason"])
        self.assertNotIn("SECRETKEY123", body["fallback_reason"])
        self.env.close()

        c = self.make(lambda req: httpx.Response(200, json={"RESULT": {"CODE": "INFO-100",
                                                                        "MESSAGE": "인증키가 유효하지 않습니다."}}))
        body = c.get("/api/realtime/POI106").json()
        self.assertIs(body["simulated"], True)
        self.assertIn("INFO-100", body["fallback_reason"])
        self.env.close()

        c = self.make(lambda req: httpx.Response(502, text="bad gateway"))
        body = c.get("/api/realtime/POI106").json()
        self.assertIn("HTTP 502", body["fallback_reason"])

    def test_code_validation(self):
        c = self.make(self.sample_ok)
        r = c.get("/api/realtime/DROP%20TABLE")
        self.assertEqual(r.status_code, 422)
        r = c.get("/api/realtime/POI999")  # 121곳(가짜 places)에 없음
        self.assertEqual(r.status_code, 404)
        self.assertIn("POI999", r.json()["error"])


if __name__ == "__main__":
    unittest.main()
