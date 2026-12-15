"""collector.py 오프라인 테스트(네트워크 없음).

실행(저장소 루트에서): python -P -m unittest discover -s collector/tests -t collector
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import collector as C  # noqa: E402


def row(code, fetched, ppl, lvl, pmin, pmax, fcst=()):
    return {"code": code, "name": "테스트", "ppltn_time": ppl, "congest": lvl, "ppltn_min": pmin, "ppltn_max": pmax,
            "fcst": [{"t": t, "lvl": fl, "min": a, "max": b} for t, fl, a, b in fcst],
            "sub_10_on": [1.0, 2.0], "cmrcl_lvl": "보통", "fetched_at": fetched}


ROWS = [
    # 13:00 발행: 14:00 보통 1000~1200(h1), 15:00 붐빔 3000~3200(h2)
    row("POI001", "2026-11-24T13:05:00+09:00", "2026-11-24 13:00", "여유", 800, 1000,
        [("2026-11-24 14:00", "보통", 1000, 1200), ("2026-11-24 15:00", "붐빔", 3000, 3200)]),
    row("POI001", "2026-11-24T13:15:00+09:00", "2026-11-24 13:00", "여유", 800, 1000),   # 같은 PPLTN_TIME 중복
    row("POI001", "2026-11-24T14:05:00+09:00", "2026-11-24 14:05", "보통", 1200, 1400),  # 14:00 ±15분 관측
    row("POI001", "2026-11-24T15:10:00+09:00", "2026-11-24 15:10", "약간 붐빔", 2000, 2200),
    row("POI002", "2026-11-24T13:05:00+09:00", "2026-11-24 13:00", "보통", 100, 200,
        [("2026-11-24 14:00", "보통", 100, 200), ("2026-11-25 03:00", "여유", 0, 50)]),      # 두 번째는 아직 미래
    row("POI002", "2026-11-24T14:30:00+09:00", "2026-11-24 14:30", "보통", 150, 250),     # 14:00 에서 30분: 짝 없음
]


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        C.set_data_dir(self.tmp.name)
        C.init_db()
        self.res = C.import_lines([json.dumps(r, ensure_ascii=False) for r in ROWS], "local")

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_idempotent(self):
        self.assertEqual(self.res["added"], 6)
        again = C.import_lines([json.dumps(r, ensure_ascii=False) for r in ROWS], "local")
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["skipped_existing"], 6)

    def test_forecast_score(self):
        con = C.connect()
        s = C.q_forecast_score(con, None, 7)
        h1, h2 = s["by_horizon"][0], s["by_horizon"][1]
        # h1: POI001 예측 보통·1100 vs 관측 보통·1300 / POI002 14:00 은 관측 짝 없음
        self.assertEqual(h1["n"], 1)
        self.assertEqual(h1["level_acc"], 1.0)
        self.assertEqual(h1["mae"], 200.0)
        self.assertEqual(h1["bias"], -200.0)
        self.assertEqual(h1["persistence_mae"], 400.0)  # 발행 시 900 → 관측 1300
        self.assertEqual(h1["persistence_acc"], 0.0)
        self.assertEqual(h1["skill_mae_vs_persistence"], 0.5)
        # h2: 붐빔·3100 vs 약간 붐빔·2100 (15:10, ±15분 안)
        self.assertEqual(h2["n"], 1)
        self.assertEqual(h2["level_acc"], 0.0)
        self.assertEqual(h2["level_within1"], 1.0)
        self.assertEqual(h2["mae"], 1000.0)
        self.assertEqual(s["n_pairs"], 2)
        self.assertEqual(s["unmatched_pairs"], 1)
        self.assertEqual(s["pending_pairs"], 1)
        one = C.q_forecast_score(con, "POI002", 7)
        self.assertEqual(one["n_pairs"], 0)
        con.close()

    def test_history_and_coverage(self):
        con = C.connect()
        t0 = C.parse_when("2026-11-24")
        t1 = C.parse_when("2026-11-24", end=True)
        h = C.q_history(con, "POI001", t0, t1, ["congest", "fcst"], dedupe=True)
        self.assertEqual(h["count"], 3)  # 13:00 중복 제거
        self.assertEqual(set(h["rows"][0]), {"code", "fetched_at", "ppltn_time", "src", "congest", "fcst"})
        self.assertEqual(len(h["rows"][0]["fcst"]), 2)
        full = C.q_history(con, "POI001", t0, t1, None)
        self.assertEqual(full["count"], 4)
        self.assertNotIn("fcst", full["rows"][0])
        cov = C.q_coverage(con, {}, gap_min=30)
        self.assertEqual(cov["rows"], 6)
        self.assertEqual(cov["by_source"][0]["src"], "local")
        self.assertEqual(cov["period"]["from"], "2026-11-24T13:05:00+09:00")
        self.assertGreaterEqual(cov["gaps"]["count"], 1)
        con.close()

    def test_parse_when_plus_as_space(self):
        a = C.parse_when("2026-11-24T13:00:00 09:00")  # 쿼리스트링에서 + 가 공백이 된 경우
        self.assertEqual(C.iso(a), "2026-11-24T13:00:00+09:00")
        self.assertEqual(C.iso(C.parse_when("2026-11-24T04:00:00Z")), "2026-11-24T13:00:00+09:00")

    def test_compress_and_iter(self):
        C.append_line("raw", "2026-11-20", {"code": "POI001", "fetched_at": "x"})
        C.append_line("summary", "2026-11-20", {"code": "POI001"})
        done = C.compress_old("2026-11-24")
        self.assertEqual(len(done), 2)
        C.append_line("raw", "2026-11-20", {"code": "POI001", "fetched_at": "y"})
        C.compress_old("2026-11-24")  # 기존 .gz 뒤에 멤버 추가
        lines = list(C.iter_archive("raw", "2026-11-20"))
        self.assertEqual(len(lines), 2)
        with gzip.open(C.archive_path("raw", "2026-11-20", gz=True), "rt", encoding="utf-8") as fh:
            self.assertEqual(len(fh.read().splitlines()), 2)

    def test_classify(self):
        self.assertEqual(C.classify(200, "ERROR-337", "일별 트래픽 제한을 넘은 호출입니다"), "limit")
        self.assertEqual(C.classify(200, "INFO-100", "인증키가 유효하지 않습니다"), "auth")
        self.assertEqual(C.classify(503, None, ""), "server")
        self.assertEqual(C.classify(200, "INFO-200", "해당하는 데이터가 없습니다"), "error")

    def test_summarize_sample(self):
        sample = Path(__file__).resolve().parents[2] / "app" / "server" / "tests" / "fixtures" / "sample_citydata.json"
        if not sample.exists():
            self.skipTest("sample fixture 없음")
        d = json.loads(sample.read_text(encoding="utf-8"))
        s = C.summarize("POI009", d)
        self.assertEqual(s["ppltn_time"], "2026-11-24 09:55")
        self.assertEqual(len(s["fcst"]), 12)
        raw = C.extract_raw("POI009", d)
        self.assertEqual(set(raw), set(C.RAW_BLOCKS))
        self.assertTrue(raw["prk"] and "CUR_PRK_CNT" in raw["prk"][0])
        self.assertNotIn("CHARGER_STTS", json.dumps(raw))

    def test_counters_functions(self):
        con = C.connect()
        self.assertEqual(C.counter_get(con, "ai-budget-2026-11-24"), {"name": "ai-budget-2026-11-24", "values": {}})
        out = C.counter_add(con, "ai-budget-2026-11-24", C.validate_add({"won": 12.5, "calls": 1}), "m1")
        out = C.counter_add(con, "ai-budget-2026-11-24", C.validate_add({"won": 7.5, "calls": 2}), "m2")
        self.assertEqual(out, {"name": "ai-budget-2026-11-24", "values": {"calls": 3, "won": 20}})
        for bad in ({}, {"won": "1"}, {"won": True}, {"bad key": 1}, {"won": float("inf")}, [1]):
            with self.assertRaises(ValueError):
                C.validate_add(bad)
        con.close()

    def test_counters_http(self):
        srv = C.DualStackServer("127.0.0.1", 0)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}/internal/counters/ai-budget-2026-11-24"

        def call(method, url=base, body=None, token="t0ken", headers=None):
            h = {"Content-Type": "application/json", **(headers or {})}
            if token:
                h["X-Internal-Token"] = token
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                         method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        old = os.environ.get("NCHALO_INTERNAL_TOKEN")
        try:
            os.environ.pop("NCHALO_INTERNAL_TOKEN", None)
            self.assertEqual(call("GET")[0], 503)          # 토큰 미설정이면 꺼져 있다
            os.environ["NCHALO_INTERNAL_TOKEN"] = "t0ken"
            self.assertEqual(call("GET", token=None)[0], 401)
            self.assertEqual(call("GET", token="wrong")[0], 401)
            self.assertEqual(call("GET", headers={"Fly-Client-IP": "1.2.3.4"})[0], 404)  # 공개 프록시 경유
            self.assertEqual(call("GET"), (200, {"name": "ai-budget-2026-11-24", "values": {}}))
            # ai_budget.py 와 같은 본문 {"add": {...}, "machine": id}, 스레드 8개 × 25회 동시 덧셈
            errors = []

            def worker(i):
                for _ in range(25):
                    st, _b = call("POST", body={"add": {"won": 1.5, "calls": 1}, "machine": f"m{i}"})
                    if st != 200:
                        errors.append(st)
            ths = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
            [t.start() for t in ths]
            [t.join() for t in ths]
            self.assertEqual(errors, [])
            st, body = call("GET")
            self.assertEqual(body["values"], {"calls": 200, "won": 300})
            self.assertEqual(call("POST", body={"add": {"bad key": 1}})[0], 422)
            self.assertEqual(call("POST", body={"nope": 1})[0], 422)
            self.assertEqual(call("GET", url=base.replace("ai-budget-2026-11-24", "x" * 65))[0], 422)
            self.assertEqual(call("POST", url=f"http://127.0.0.1:{port}/history", body={"add": {"a": 1}})[0], 405)
        finally:
            if old is None:
                os.environ.pop("NCHALO_INTERNAL_TOKEN", None)
            else:
                os.environ["NCHALO_INTERNAL_TOKEN"] = old
            srv.shutdown()
            srv.server_close()

    def test_http(self):
        C.TIERS = {}
        srv = C.DualStackServer("127.0.0.1", 0)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            def get(path):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
                    return r.status, json.loads(r.read())
            st, body = get("/health")
            self.assertEqual(st, 200)
            self.assertIn("collector", body)
            st, body = get("/history?code=POI001&from=2026-11-24&to=2026-11-24&fields=congest")
            self.assertEqual(body["count"], 4)
            st, body = get("/forecast-score?days=3")
            self.assertEqual(body["n_pairs"], 2)
            st, body = get("/coverage")
            self.assertEqual(body["rows"], 6)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                get("/history?code=bad")
            self.assertEqual(cm.exception.code, 422)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
