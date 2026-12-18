"""요청 제한(토큰 버킷)과 본문 크기 제한."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from server.guards import (CLIENT_COOKIE, NETWORK_429, RateLimitConfig, TokenBucketLimiter, cache_policy,
                           make_client_cookie, verify_client_cookie)
from server.tests.helpers import Env

CID_A = "client-aaaaaaaaaaaaaaaa"
CID_B = "client-bbbbbbbbbbbbbbbb"


class TokenBucketTests(unittest.TestCase):
    def test_refill(self):
        t = [0.0]
        lim = TokenBucketLimiter(RateLimitConfig(capacity=2, refill_per_sec=1.0), clock=lambda: t[0])
        self.assertTrue(lim.take("a")[0])
        self.assertTrue(lim.take("a")[0])
        ok, retry = lim.take("a")
        self.assertFalse(ok)
        self.assertAlmostEqual(retry, 1.0)
        self.assertTrue(lim.take("b")[0])  # IP 별로 따로
        t[0] = 1.0
        self.assertTrue(lim.take("a")[0])
        self.assertFalse(lim.take("a", cost=3)[0])  # 버킷보다 큰 비용

    def test_prune(self):
        t = [0.0]
        lim = TokenBucketLimiter(RateLimitConfig(capacity=1, refill_per_sec=1.0, max_clients=10), clock=lambda: t[0])
        for i in range(10):
            lim.take(f"ip{i}")
        t[0] = 100.0
        lim.take("new")
        self.assertLessEqual(len(lim._buckets), 10)

    def test_from_env(self):
        with mock.patch.dict(os.environ, {"RATE_LIMIT_PER_MIN": "120", "RATE_LIMIT_BURST": "5"}):
            cfg = RateLimitConfig.from_env()
        self.assertEqual((cfg.capacity, cfg.refill_per_sec), (5.0, 2.0))
        ip = cfg.ip_config()  # IP 상한 기본값은 클라이언트 한도 × 10
        self.assertEqual((ip.capacity, ip.refill_per_sec), (50.0, 20.0))
        cfg = RateLimitConfig.from_env({"RATE_LIMIT_IP_PER_MIN": "900", "RATE_LIMIT_IP_BURST": "100"})
        self.assertEqual((cfg.ip_config().capacity, cfg.ip_config().refill_per_sec), (100.0, 15.0))
        self.assertFalse(cfg.event_mode)

    def test_event_mode_raises_floors(self):
        # fly.toml 이 RATE_LIMIT_PER_MIN=60·BURST=30 을 박아 두어도 행사 모드는 하한으로 올린다
        cfg = RateLimitConfig.from_env({"NCHALO_EVENT_MODE": "1", "RATE_LIMIT_PER_MIN": "60", "RATE_LIMIT_BURST": "30"})
        self.assertTrue(cfg.event_mode)
        self.assertEqual((cfg.capacity, cfg.refill_per_sec * 60), (60.0, 120.0))
        self.assertEqual((cfg.ip_config().capacity, cfg.ip_config().refill_per_sec * 60), (3000.0, 6000.0))
        big = RateLimitConfig.from_env({"NCHALO_EVENT_MODE": "on", "RATE_LIMIT_BURST": "500"})
        self.assertEqual(big.capacity, 500.0)  # 더 큰 설정값은 그대로

    def test_two_layer_take(self):
        t = [0.0]
        lim = TokenBucketLimiter(RateLimitConfig(capacity=3, refill_per_sec=0.001, ip_capacity=4,
                                                 ip_refill_per_sec=0.001), clock=lambda: t[0])
        self.assertEqual([lim.take_client("a", "ip1")[0] for _ in range(4)], [True, True, True, False])
        ok, _, which = lim.take_client("a", "ip1")
        self.assertEqual((ok, which), (False, "client"))
        self.assertTrue(lim.take_client("b", "ip1")[0])        # IP 에 1 남음
        ok, retry, which = lim.take_client("b", "ip1")
        self.assertEqual((ok, which), (False, "network"))
        self.assertGreater(retry, 0)
        self.assertTrue(lim.take_client("b", "ip2")[0])        # 다른 IP 는 따로, b 의 개인 버킷은 환불됨
        self.assertTrue(lim.take_client("b", "ip2")[0])

    def test_hall_of_100_on_one_ip(self):
        """본선장: 100명이 같은 IP 에서 동시에 parse(1)+plan(2)+simulate(3)."""
        def run(env):
            lim = TokenBucketLimiter(RateLimitConfig.from_env(env), clock=lambda: 0.0)
            return sum(not lim.take_client(f"c{i}", "hall", cost)[0] for i in range(100) for cost in (1, 2, 3))
        self.assertEqual(run({"NCHALO_EVENT_MODE": "1"}), 0)
        self.assertGreater(run({}), 0)  # 평소 설정은 같은 순간 50명(300) 넘으면 IP 상한이 막는다(충전 분당 600)

    def test_cookie_signature(self):
        v = make_client_cookie("abcdefghijklmnopqrstuv")
        self.assertEqual(verify_client_cookie(v), "abcdefghijklmnopqrstuv")
        self.assertIsNone(verify_client_cookie(v[:-1] + ("A" if v[-1] != "A" else "B")))
        self.assertIsNone(verify_client_cookie("v1.abcdefghijklmnopqrstuv.short"))
        self.assertIsNone(verify_client_cookie("garbage"))
        self.assertIsNone(verify_client_cookie(None))
        with mock.patch.dict(os.environ, {"NCHALO_CLIENT_SECRET": "other-secret"}):
            self.assertIsNone(verify_client_cookie(v))  # 다른 키로 서명한 쿠키는 받지 않는다

    def test_cache_policy(self):
        self.assertEqual(cache_policy("/api/plan", "POST", 200), "no-store")
        self.assertEqual(cache_policy("/api/areas", "GET", 200), "public, max-age=300")
        self.assertEqual(cache_policy("/api/areas", "GET", 503), "no-store")
        self.assertEqual(cache_policy("/index.html", "GET", 200), "no-cache")
        self.assertEqual(cache_policy("/assets/a.webp", "GET", 200), "no-cache")
        self.assertEqual(cache_policy("/js/main.js", "GET", 200), "no-cache")
        self.assertEqual(cache_policy("/mock/plan.json", "GET", 200), "no-cache")


class RateLimitEndpointTests(unittest.TestCase):
    def setUp(self):
        self.env = Env(rate=RateLimitConfig(capacity=3, refill_per_sec=0.001))
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_post_limited_get_not(self):
        for _ in range(3):
            self.assertEqual(self.c.post("/api/parse", json={"text": "잠실"}).status_code, 200)
        r = self.c.post("/api/parse", json={"text": "잠실"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("요청이 너무 많습니다", r.json()["error"])
        self.assertGreaterEqual(int(r.headers["retry-after"]), 1)
        self.assertEqual(r.json()["detail"]["retry_after_sec"], int(r.headers["retry-after"]))
        for _ in range(5):  # GET 은 이 버킷을 쓰지 않는다(등급 read 버킷만, 여기서는 꺼짐)
            self.assertEqual(self.c.get("/api/areas").status_code, 200)

    def test_heavy_endpoint_costs_more(self):
        self.assertEqual(self.c.post("/api/simulate", json={}).status_code, 200)  # 비용 3
        self.assertEqual(self.c.post("/api/parse", json={"text": "a"}).status_code, 429)

    def test_cookie_identifies_client(self):
        r = self.c.post("/api/parse", json={"text": "a"})
        sc = r.headers.get("set-cookie", "")
        self.assertIn(f"{CLIENT_COOKIE}=v1.", sc)
        for attr in ("HttpOnly", "SameSite=Lax", "Path=/", "Max-Age="):
            self.assertIn(attr, sc)
        self.assertNotIn("Secure", sc)  # http 테스트 서버. Fly(https, --proxy-headers)에서는 Secure 가 붙는다
        self.assertTrue(verify_client_cookie(self.c.cookies.get(CLIENT_COOKIE)))
        self.c.post("/api/parse", json={"text": "a"})
        r = self.c.post("/api/parse", json={"text": "a"})  # 같은 쿠키 → 같은 버킷(3개 소진)
        self.assertNotIn("set-cookie", r.headers)
        r = self.c.post("/api/parse", json={"text": "a"})
        self.assertEqual((r.status_code, r.json()["detail"]["scope"]), (429, "client"))
        self.c.cookies.clear()  # 같은 IP 의 다른 사람(새 쿠키)은 따로 센다
        self.assertEqual(self.c.post("/api/parse", json={"text": "a"}).status_code, 200)

    def test_forged_cookie_is_replaced(self):
        self.c.cookies.set(CLIENT_COOKIE, "v1.abcdefghijklmnopqrstuv.AAAAAAAAAAAAAAAAAAAAAA")
        r = self.c.post("/api/parse", json={"text": "a"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"{CLIENT_COOKIE}=v1.", r.headers.get("set-cookie", ""))

    def test_page_sets_cookie_api_get_does_not(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"{CLIENT_COOKIE}=", r.headers.get("set-cookie", ""))
        self.assertNotIn("set-cookie", self.c.get("/api/areas").headers)  # 공용 캐시 가능한 GET 에는 쿠키 없음
        self.assertNotIn("set-cookie", self.c.get("/").headers)  # 이미 있으면 다시 발급하지 않음

    def test_x_client_id_header(self):
        h = lambda cid: {"X-Client-Id": cid}  # noqa: E731
        for _ in range(3):
            self.assertEqual(self.c.post("/api/parse", json={"text": "a"}, headers=h(CID_A)).status_code, 200)
        self.assertEqual(self.c.post("/api/parse", json={"text": "a"}, headers=h(CID_A)).status_code, 429)
        self.assertEqual(self.c.post("/api/parse", json={"text": "a"}, headers=h(CID_B)).status_code, 200)
        r = self.c.post("/api/parse", json={"text": "a"}, headers={"X-Client-Id": "short"})  # 형식이 틀리면 쿠키로
        self.assertEqual(r.status_code, 200)

    def test_ip_ceiling_shared_wifi(self):
        env = Env(rate=RateLimitConfig(capacity=3, refill_per_sec=0.001, ip_capacity=5, ip_refill_per_sec=0.001))
        try:
            post = lambda cid: env.client.post("/api/parse", json={"text": "a"}, headers={"X-Client-Id": cid})  # noqa: E731
            self.assertEqual([post(CID_A).status_code for _ in range(3)], [200, 200, 200])
            self.assertEqual([post(CID_B).status_code for _ in range(2)], [200, 200])
            r = post("client-cccccccccccccccc")
            self.assertEqual(r.status_code, 429)
            self.assertEqual(r.json()["error"], NETWORK_429)
            self.assertIn("요청이 너무 많습니다", r.json()["error"])
            self.assertEqual(r.json()["detail"]["scope"], "network")
            self.assertGreaterEqual(int(r.headers["retry-after"]), 1)
        finally:
            env.close()

    def test_client_ip_header(self):
        env = Env(rate=RateLimitConfig(capacity=100, refill_per_sec=0.001, ip_capacity=3, ip_refill_per_sec=0.001))
        try:
            # 시험 클라이언트의 상대 주소("testclient")를 터널(믿는 프록시)로 본다
            with mock.patch.dict(os.environ, {"CLIENT_IP_HEADER": "Fly-Client-IP", "TRUSTED_PROXY_IPS": "testclient"}):
                post = lambda ip: env.client.post("/api/parse", json={"text": "a"},  # noqa: E731
                                                  headers={"Fly-Client-IP": ip})
                self.assertEqual([post("1.1.1.1").status_code for _ in range(4)], [200, 200, 200, 429])
                self.assertEqual(post("2.2.2.2").status_code, 200)
        finally:
            env.close()

    def test_ip_header_not_trusted_from_other_peers(self):
        # 상대 주소가 터널(127.0.0.1)이 아니면 CF-Connecting-IP 를 꾸며도 같은 IP 로 센다(#667)
        env = Env(rate=RateLimitConfig(capacity=100, refill_per_sec=0.001, ip_capacity=3, ip_refill_per_sec=0.001))
        try:
            post = lambda ip: env.client.post("/api/parse", json={"text": "a"},  # noqa: E731
                                              headers={"CF-Connecting-IP": ip})
            self.assertEqual([post(f"9.9.9.{i}").status_code for i in range(4)], [200, 200, 200, 429])
        finally:
            env.close()


class BodyLimitTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_json_body_limit(self):
        r = self.c.post("/api/parse", json={"text": "a" * 900, "defaults": {"x": "y" * 300_000}})
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.json()["error"], "요청 본문이 너무 큽니다.")

    def test_chunked_body_limit(self):
        def gen():
            for _ in range(40):
                yield b"x" * 10_000

        r = self.c.post("/api/parse", content=gen(), headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 413, r.text)


if __name__ == "__main__":
    unittest.main()
