"""/api/history · /api/forecast-score · /api/collection (server/history.py). 네트워크 없이 돈다.

fixtures/history/: 로컬 수집기 형식(app/pipeline/collect_citydata.py) 2일치. 11-24 파일 끝에는 쓰는 중인 잘린 줄이 있다.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from server.history import DEFAULT_INTERNAL_URL, HistoryService
from server.tests.helpers import FIXTURES, Env

HIST = FIXTURES / "history"
URL = "http://collector.test:8080"


class LocalFilesTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.env.app.state.history = HistoryService(None, HIST)
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_history_default_fields(self):
        r = self.c.get("/api/history", params={"code": "POI001", "from": "2026-11-24", "to": "2026-11-24"})
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        self.assertEqual(b["source"], "local-files")
        self.assertIs(b["fallback"], False)
        self.assertEqual(b["count"], 4)  # 잘린 마지막 줄 무시, 11-25 행은 범위 밖
        self.assertNotIn("fcst", b["rows"][0])
        self.assertEqual(b["rows"][0]["src"], "local")
        self.assertEqual(b["from"], "2026-11-24T00:00:00+09:00")
        self.assertEqual(b["to"], "2026-11-24T23:59:59+09:00")
        self.assertIn("OA-21285", b["attribution"])

    def test_history_fields_dedupe_and_gz(self):
        r = self.c.get("/api/history", params={"code": "poi001", "from": "2026-11-24T12:00", "to": "2026-11-25",
                                               "fields": "congest,ppltn_min,fcst", "dedupe": "true"})
        b = r.json()
        self.assertEqual(b["count"], 4)  # 13:00 중복 제거 + 11-25 gz 파일 1행
        self.assertEqual(set(b["rows"][0]), {"code", "fetched_at", "ppltn_time", "src", "congest", "ppltn_min", "fcst"})
        self.assertEqual(b["rows"][0]["fcst"][1], {"h": 2, "t": "2026-11-24 15:00", "lvl": "붐빔",
                                                   "min": 3000.0, "max": 3200.0})
        self.assertEqual(b["rows"][-1]["ppltn_time"], "2026-11-25 09:00")

    def test_forecast_score_all(self):
        r = self.c.get("/api/forecast-score", params={"days": 7})
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        h1, h2 = b["by_horizon"][0], b["by_horizon"][1]
        # h1: POI001 13:00→14:00(관측 14:05 보통 1300, 예측 보통 1100), 14:05→15:00(관측 15:10 2100, 예측 2100)
        self.assertEqual(h1["n"], 2)
        self.assertEqual(h1["level_acc"], 1.0)
        self.assertEqual(h1["mae"], 100.0)
        self.assertEqual(h1["bias"], -100.0)
        self.assertEqual(h1["persistence_mae"], 600.0)
        self.assertEqual(h1["persistence_acc"], 0.0)
        self.assertEqual(h1["skill_mae_vs_persistence"], 0.8333)
        # h2: 붐빔 3100 vs 약간 붐빔 2100
        self.assertEqual((h2["n"], h2["level_acc"], h2["level_within1"], h2["mae"]), (1, 0.0, 1.0, 1000.0))
        self.assertEqual(b["n_pairs"], 3)
        self.assertEqual(b["unmatched_pairs"], 1)  # POI002 14:00 은 ±15분 안 관측 없음
        self.assertEqual(b["pending_pairs"], 1)    # POI002 11-25 03:00 은 아직 관측 전
        self.assertEqual(b["window"]["to"], "2026-11-25 09:00")
        self.assertEqual(len(b["by_horizon"]), 12)

    def test_forecast_score_one_place(self):
        b = self.c.get("/api/forecast-score", params={"code": "POI002", "days": 3}).json()
        self.assertEqual(b["n_pairs"], 0)
        self.assertEqual(b["code"], "POI002")

    def test_collection(self):
        r = self.c.get("/api/collection")
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        self.assertEqual(b["rows"], 7)
        self.assertEqual(b["period"]["from"], "2026-11-24T13:05:00+09:00")
        self.assertEqual(b["period"]["to"], "2026-11-25T09:00:00+09:00")
        self.assertEqual(b["distinct_snapshots"], 6)
        self.assertEqual(b["summary"]["places"], 2)
        self.assertTrue(b["summary"]["label"].startswith("2026-11-24 13:05 ~ 2026-11-25 09:00 (KST)"))
        self.assertEqual(b["gaps"]["count"], 3)  # 13:15→14:05, 14:30→15:10, 15:10→다음 날 09:00 (30분 이상)
        self.assertEqual(b["gaps"]["list"][0], {"from": "2026-11-24T13:15", "to": "2026-11-24T14:05", "minutes": 50})
        self.assertEqual([d["date"] for d in b["per_day"]], ["2026-11-24", "2026-11-25"])

    def test_validation(self):
        self.assertEqual(self.c.get("/api/history").status_code, 422)
        self.assertEqual(self.c.get("/api/history", params={"code": "X1"}).status_code, 422)
        r = self.c.get("/api/history", params={"code": "POI001", "from": "어제"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["field"], "from")
        self.assertEqual(self.c.get("/api/history", params={"code": "POI001", "from": "2026-11-25",
                                                            "to": "2026-11-24"}).status_code, 422)
        self.assertEqual(self.c.get("/api/forecast-score", params={"days": 100}).status_code, 422)
        self.assertEqual(self.c.get("/api/forecast-score", params={"code": "bad"}).status_code, 422)

    def test_no_data_503(self):
        with tempfile.TemporaryDirectory() as d:
            self.env.app.state.history = HistoryService(None, Path(d))
            r = self.c.get("/api/collection")
            self.assertEqual(r.status_code, 503)
            self.assertIn("error", r.json())


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        self.seen: list[httpx.Request] = []

    def tearDown(self):
        self.env.close()

    def use(self, handler, local=HIST):
        def wrapped(req: httpx.Request):
            self.seen.append(req)
            return handler(req)
        svc = HistoryService(URL, local, transport=httpx.MockTransport(wrapped))
        self.env.app.state.history = svc
        return svc

    def test_history_proxied_and_cached(self):
        body = {"code": "POI109", "count": 1, "rows": [{"code": "POI109", "fetched_at": "2026-11-24T14:00:00+09:00",
                                                        "congest": "여유", "src": "fly"}]}
        svc = self.use(lambda req: httpx.Response(200, json=body))
        q = {"code": "POI109", "from": "2026-11-24T13:00", "to": "2026-11-24T15:00", "fields": "congest"}
        b = self.c.get("/api/history", params=q).json()
        self.assertEqual(b["source"], "collector")
        self.assertIs(b["fallback"], False)
        self.assertEqual(b["cache"], "miss")
        self.assertEqual(b["rows"][0]["src"], "fly")
        req = self.seen[0]
        self.assertEqual(req.url.path, "/history")
        self.assertEqual(req.url.params["from"], "2026-11-24T13:00:00+09:00")
        self.assertEqual(req.url.params["to"], "2026-11-24T15:00:00+09:00")
        self.assertEqual(req.url.params["fields"], "congest")
        self.assertNotIn("dedupe", req.url.params)
        b2 = self.c.get("/api/history", params=q).json()
        self.assertEqual(b2["cache"], "hit")
        self.assertEqual(svc.calls, 1)

    def test_forecast_score_and_collection_paths(self):
        def handler(req):
            if req.url.path == "/forecast-score":
                return httpx.Response(200, json={"n_pairs": 10, "by_horizon": [], "days": 7})
            return httpx.Response(200, json={"period": {"from": "2026-11-24T13:45:30+09:00",
                                                        "to": "2026-11-25T13:45:00+09:00", "days": 1.0},
                                             "rows": 12000, "label": "2026-11-24 13:45 ~ 2026-11-25 13:45 (KST), ...",
                                             "by_source": [{"src": "fly", "places": 121}, {"src": "local", "places": 121}]})
        self.use(handler)
        b = self.c.get("/api/forecast-score", params={"code": "POI009", "days": 3}).json()
        self.assertEqual(b["n_pairs"], 10)
        self.assertEqual(self.seen[-1].url.params["days"], "3")
        self.assertEqual(self.seen[-1].url.params["code"], "POI009")
        c = self.c.get("/api/collection").json()
        self.assertEqual(self.seen[-1].url.path, "/coverage")
        self.assertEqual(c["summary"]["places"], 121)
        self.assertEqual(c["summary"]["rows"], 12000)
        self.assertEqual(c["source"], "collector")

    def test_fallback_to_local_files_on_connect_error(self):
        def down(req):
            raise httpx.ConnectError("connection refused", request=req)
        self.use(down)
        b = self.c.get("/api/collection").json()
        self.assertEqual(b["source"], "local-files")
        self.assertIs(b["fallback"], True)
        self.assertIn("ConnectError", b["fallback_reason"])
        self.assertEqual(b["rows"], 7)

    def test_fallback_on_5xx(self):
        self.use(lambda req: httpx.Response(500, json={"error": "서버 오류"}))
        b = self.c.get("/api/history", params={"code": "POI001", "from": "2026-11-24", "to": "2026-11-24"}).json()
        self.assertEqual(b["source"], "local-files")
        self.assertEqual(b["count"], 4)

    def test_down_without_local_is_503(self):
        def down(req):
            raise httpx.ReadTimeout("timeout", request=req)
        with tempfile.TemporaryDirectory() as d:
            self.use(down, local=Path(d))
            r = self.c.get("/api/forecast-score")
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.json()["detail"]["collector"], URL)

    def test_collector_422_is_passed_through(self):
        self.use(lambda req: httpx.Response(422, json={"error": "code 는 POI000 형식이어야 합니다", "detail": {"field": "code"}}))
        r = self.c.get("/api/history", params={"code": "POI001"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("수집기 요청 오류", r.json()["error"])


class EnvConfigTests(unittest.TestCase):
    def test_from_env(self):
        with mock.patch.dict(os.environ, {"FLY_APP_NAME": "nchalo-seoul-night"}, clear=False):
            os.environ.pop("COLLECTOR_URL", None)
            self.assertEqual(HistoryService.from_env().base_url, DEFAULT_INTERNAL_URL)
        with mock.patch.dict(os.environ, {"COLLECTOR_URL": "off", "FLY_APP_NAME": "x"}):
            self.assertIsNone(HistoryService.from_env().base_url)
        with mock.patch.dict(os.environ, {"COLLECTOR_URL": "https://nchalo-collector.fly.dev/"}):
            self.assertEqual(HistoryService.from_env().base_url, "https://nchalo-collector.fly.dev")
        env = {k: v for k, v in os.environ.items() if k not in ("COLLECTOR_URL", "FLY_APP_NAME")}
        with mock.patch.dict(os.environ, env, clear=True):
            s = HistoryService.from_env()
            self.assertIsNone(s.base_url)
            self.assertTrue(str(s.local.root).endswith(os.path.join("collect", "citydata")))

    def test_routes_registered_before_catch_all(self):
        e = Env()
        try:
            e.app.state.history = HistoryService(None, HIST)
            r = e.client.get("/api/collection")
            self.assertEqual(r.status_code, 200)  # /api/{rest:path} 404 에 먹히지 않는다
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
