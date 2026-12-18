"""보안 기본기(#667): 등급별 요청 제한, 동시 실행 상한, 비상 잠금, 보안 헤더·CORS. SQL 주입은 test_sql_injection.py."""
from __future__ import annotations

import asyncio
import os
import unittest
from pathlib import Path
from unittest import mock

from server import security as sec
from server.guards import RateLimitConfig
from server.tests.helpers import Env

CID = "client-aaaaaaaaaaaaaaaa"



def classes(**over) -> dict:
    out = dict(sec.DEFAULT_CLASS_LIMITS)
    out.update(over)
    return out


class ClassifyTests(unittest.TestCase):
    def test_classes(self):
        c = sec.endpoint_class
        self.assertEqual(c("/api/plan", "POST"), "heavy")
        self.assertEqual(c("/api/plan/revise", "POST"), "ai")
        self.assertEqual(c("/api/concierge/stream", "POST"), "ai")
        self.assertEqual(c("/api/bookings/lookup", "GET"), "lookup")
        self.assertEqual(c("/api/shop/login", "POST"), "auth")
        self.assertEqual(c("/api/geo/search", "GET"), "search")
        self.assertEqual(c("/api/plans/p1/packages/a/home-route", "POST"), "heavy")
        self.assertEqual(c("/api/areas", "GET"), "read")
        self.assertEqual(c("/api/bookings", "POST"), "write")
        self.assertTrue(sec.is_gated("/api/plan"))
        self.assertFalse(sec.is_gated("/api/bookings"))

    def test_env_overrides(self):
        lim = sec.class_limits_from_env({"RATE_HEAVY_PER_MIN": "40", "RATE_AI_IP_PER_MIN": "bad"})
        self.assertEqual(lim["heavy"][0], 40.0)
        self.assertEqual(lim["ai"][2], sec.DEFAULT_CLASS_LIMITS["ai"][2])

    def test_from_env_has_classes(self):
        self.assertEqual(RateLimitConfig.from_env({}).class_limits, sec.DEFAULT_CLASS_LIMITS)


class ClassLimitTests(unittest.TestCase):
    def _env(self, **over):
        return Env(rate=RateLimitConfig(capacity=10_000, refill_per_sec=1000, class_limits=classes(**over)))

    def test_lookup_enumeration_limited(self):
        env = self._env(lookup=(0.06, 3.0, 600.0, 100.0))
        try:
            h = {"X-Client-Id": CID}
            codes = [env.client.get(f"/api/bookings/lookup?code=AAAA{i:02d}", headers=h).status_code for i in range(4)]
            self.assertEqual(codes, [404, 404, 404, 429])
            r = env.client.get("/api/bookings/lookup?code=ZZZZZZ", headers=h)
            self.assertEqual(r.status_code, 429)
            self.assertIn("예약 번호 조회", r.json()["error"])
            self.assertGreaterEqual(int(r.headers["retry-after"]), 1)
            self.assertEqual(r.json()["detail"]["class"], "lookup")
        finally:
            env.close()

    def test_lookup_ip_ceiling_across_sessions(self):
        env = self._env(lookup=(600.0, 100.0, 0.06, 3.0))
        try:
            codes = [env.client.get("/api/bookings/lookup?code=ABCDEF",
                                    headers={"X-Client-Id": f"client-{i:016d}"}).status_code for i in range(4)]
            self.assertEqual(codes, [404, 404, 404, 429])
        finally:
            env.close()

    def test_heavy_per_session_but_others_fine(self):
        env = self._env(heavy=(0.06, 2.0, 600.0, 100.0))
        try:
            post = lambda cid: env.client.post("/api/parse", json={"text": "잠실"}, headers={"X-Client-Id": cid})  # noqa: E731
            self.assertEqual([post(CID).status_code for _ in range(3)], [200, 200, 429])
            self.assertEqual(post("client-bbbbbbbbbbbbbbbb").status_code, 200)  # 같은 IP 의 다른 심사위원
            self.assertEqual(env.client.get("/api/areas", headers={"X-Client-Id": CID}).status_code, 200)
        finally:
            env.close()

    def test_get_read_limited(self):
        env = self._env(read=(0.06, 3.0, 600.0, 100.0))
        try:
            codes = [env.client.get("/api/areas").status_code for _ in range(4)]
            self.assertEqual(codes, [200, 200, 200, 429])
            self.assertEqual(env.client.get("/").status_code, 200)  # 정적 화면은 제한 밖
        finally:
            env.close()


class GateTests(unittest.TestCase):
    def test_gate_unit(self):
        async def run():
            g = sec.ConcurrencyGate(max_active=1, max_queue=1, max_wait=0.2, poll=0.01)
            self.assertTrue(await g.acquire())
            t = asyncio.ensure_future(g.acquire())   # 줄에서 기다림
            await asyncio.sleep(0.02)
            self.assertFalse(await g.acquire())      # 줄이 꽉 참
            g.release()
            self.assertTrue(await t)
            self.assertFalse(await g.acquire())      # 0.2초 안에 자리가 나지 않음
            return g.rejected
        self.assertEqual(asyncio.run(run()), 2)

    def test_busy_503(self):
        env = Env()
        try:
            gate = env.app.state.security.gate
            gate.max_queue, gate.active = 0, gate.max_active   # 자리가 모두 찬 상태
            r = env.client.post("/api/plan", json={"area": "jamsil"})
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.headers["retry-after"], "3")
            self.assertIn("잠시 뒤 다시", r.json()["error"])
            self.assertEqual(env.client.get("/api/areas").status_code, 200)  # 가벼운 요청은 그대로
            gate.active = 0
            self.assertNotEqual(env.client.post("/api/plan", json={"area": "jamsil"}).status_code, 503)
        finally:
            env.close()


class LockdownTests(unittest.TestCase):
    def test_lockdown(self):
        env = Env()
        try:
            with mock.patch.dict(os.environ, {"NCHALO_LOCKDOWN": "1"}):
                r = env.client.post("/api/plan", json={"area": "jamsil"})
                self.assertEqual(r.status_code, 503)
                self.assertIn("잠시 혼잡해요", r.json()["error"])
                self.assertEqual(r.headers["retry-after"], "30")
                self.assertEqual(env.client.post("/api/concierge", json={"message": "hi"}).status_code, 503)
                self.assertEqual(env.client.get("/").status_code, 200)
                self.assertEqual(env.client.get("/api/areas").status_code, 200)
                self.assertEqual(env.client.get("/api/bookings/lookup?code=ABCDEF").status_code, 404)  # 예약 조회는 된다
                self.assertNotEqual(env.client.post("/api/session", json={}).status_code, 503)
            self.assertNotEqual(env.client.post("/api/plan", json={"area": "jamsil"}).status_code, 503)
        finally:
            env.close()

    def test_lockdown_file(self):
        env = Env()
        try:
            flag = Path(env.tmp.name) / "LOCKDOWN"
            with mock.patch.dict(os.environ, {"NCHALO_LOCKDOWN_FILE": str(flag)}):
                env.app.state.security.lockdown.ttl = 0
                self.assertNotEqual(env.client.post("/api/parse", json={"text": "a"}).status_code, 503)
                flag.write_text("on")
                self.assertEqual(env.client.post("/api/parse", json={"text": "a"}).status_code, 503)
        finally:
            env.close()


class HeaderTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()

    def tearDown(self):
        self.env.close()

    def test_security_headers(self):
        for path in ("/", "/api/health", "/api/areas"):
            h = self.env.client.get(path).headers
            self.assertEqual(h["x-content-type-options"], "nosniff")
            self.assertEqual(h["x-frame-options"], "DENY")
            self.assertEqual(h["referrer-policy"], "strict-origin-when-cross-origin")
            self.assertIn("microphone=()", h["permissions-policy"])
            self.assertIn("geolocation=(self)", h["permissions-policy"])
            csp = h["content-security-policy-report-only"]
            for src in ("https://dapi.kakao.com", "https://cdn.jsdelivr.net", "https://fonts.gstatic.com",
                        "frame-ancestors 'none'"):
                self.assertIn(src, csp)
            self.assertNotIn("content-security-policy", {k for k in h.keys() if k == "content-security-policy"})

    def test_cors(self):
        c = self.env.client
        ok = c.get("/api/areas", headers={"Origin": "https://nchalo.com"})
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "https://nchalo.com")
        dev = c.get("/api/areas", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(dev.headers.get("access-control-allow-origin"), "http://localhost:5173")
        bad = c.get("/api/areas", headers={"Origin": "https://evil.example"})
        self.assertIsNone(bad.headers.get("access-control-allow-origin"))

    def test_json_body_64kb(self):
        r = self.env.client.post("/api/plan", json={"area": "jamsil", "x": "y" * 70_000})
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.json()["detail"]["max_bytes"], sec.JSON_BODY_LIMIT)

    def test_500_has_no_trace(self):
        with mock.patch.object(self.env.engine, "call", side_effect=RuntimeError("secret-key-ABC /path/x.py")):
            r = self.env.client.post("/api/parse", json={"text": "a"})
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret-key", r.text)
        self.assertNotIn("Traceback", r.text)


if __name__ == "__main__":
    unittest.main()
