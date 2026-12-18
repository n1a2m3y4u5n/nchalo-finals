"""홈 인기 동선 미리 계산 캐시(server/home_routes.py)."""
from __future__ import annotations

import datetime as dt
import json
import tempfile
import time
import unittest
from pathlib import Path

from server import home_routes as hr
from server.tests import fake_engine
from server.tests.helpers import Env

NOW = dt.datetime(2026, 12, 18, 20, 0, tzinfo=hr.KST)
PKG = [{"id": "p1", "area": "jamsil", "stops": [
    {"order": 0, "kind": "origin", "lat": 37.5150, "lng": 127.0730},
    {"order": 1, "kind": "poi", "lat": 37.5110, "lng": 127.0800},
    {"order": 2, "kind": "home", "lat": 37.5600, "lng": 126.8250}],
    "legs": [{"from": 0, "to": 1, "mode": "walk", "line": [[37.5150, 127.0730], [37.5110, 127.0800]]},
             {"from": 1, "to": 2, "mode": "subway", "line": [[37.5110, 127.0800], [37.5600, 126.8250]]}]}]


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "c"
        self.c = hr.HomeRouteCache(self.dir, lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def test_put_get_returns_copy_and_survives_restart(self):
        req = {"area": "jamsil", "start": "2026-12-19T21:00:00+09:00"}
        k = hr.key_of(req, 5)
        self.assertIsNone(self.c.get(k))
        self.c.put(k, req, PKG)
        got, fresh = self.c.get(k)
        self.assertTrue(fresh)
        self.assertEqual(got, PKG)
        got[0]["id"] = "changed"   # 꺼낸 것을 고쳐도 캐시는 그대로
        self.assertEqual(self.c.get(k)[0][0]["id"], "p1")
        again = hr.HomeRouteCache(self.dir, lambda: NOW)   # 서버를 다시 켜도 디스크에서 읽는다
        self.assertEqual(again.get(k)[0], PKG)

    def test_key_depends_on_request_and_k(self):
        a = {"area": "jamsil", "event_id": "ev-1", "home": {"lat": 37.56, "lng": 126.825}}
        self.assertEqual(hr.key_of(a, 5), hr.key_of(dict(reversed(list(a.items()))), 5))
        self.assertNotEqual(hr.key_of(a, 5), hr.key_of(a, 3))
        self.assertNotEqual(hr.key_of(a, 5), hr.key_of({**a, "home": {"lat": 37.5, "lng": 127.0}}, 5))

    def test_stale_then_expired(self):
        req = {"start": "2026-12-18T21:00:00+09:00"}   # 24시간 안: 1시간 신선
        k = hr.key_of(req, 5)
        self.c.put(k, req, PKG, saved=time.time() - 2 * 3600)
        self.assertEqual(self.c.get(k)[1], False)   # 오래됐어도 하루 안이면 내준다(뒤에서 다시 계산)
        self.c.put(k, req, PKG, saved=time.time() - 25 * 3600)
        self.assertIsNone(self.c.get(k))

    def test_ttl_far_dates_longer(self):
        self.assertEqual(hr.ttl_for({"start": "2026-12-18T22:00:00+09:00"}, NOW), hr.NEAR_TTL_S)
        self.assertEqual(hr.ttl_for({"start": "2026-12-24T22:00:00+09:00"}, NOW), hr.FAR_TTL_S)

    def test_empty_not_stored(self):
        k = hr.key_of({"x": 1}, 5)
        self.c.put(k, {"x": 1}, [])
        self.assertIsNone(self.c.get(k))


class FillLinesTest(unittest.TestCase):
    def test_rough_walk_leg_gets_line_and_transit_untouched(self):
        pk = json.loads(json.dumps(PKG))
        seen = []

        def route(r):
            seen.append(r["mode"])
            a, b = r["a"], r["b"]
            return {"line": [[a["lat"], a["lng"]], [37.513, 127.076], [37.512, 127.078], [37.5115, 127.079],
                             [b["lat"], b["lng"]]], "fallback": False}

        self.assertEqual(hr.fill_lines(pk, route, "jamsil"), 1)
        self.assertEqual(seen, ["night_safe"])
        self.assertEqual(len(pk[0]["legs"][0]["line"]), 5)
        self.assertIs(pk[0]["legs"][0]["line_approx"], False)
        self.assertEqual(len(pk[0]["legs"][1]["line"]), 2)   # 지하철·귀가 구간은 그대로

    def test_fallback_or_detour_not_used(self):
        pk = json.loads(json.dumps(PKG))
        self.assertEqual(hr.fill_lines(pk, lambda r: {"line": [[0, 0], [1, 1]], "fallback": True}, "jamsil"), 0)
        far = lambda r: {"line": [[37.515, 127.073], [37.60, 127.20], [37.511, 127.080]], "fallback": False}  # noqa: E731
        self.assertEqual(hr.fill_lines(pk, far, "jamsil"), 0)
        self.assertEqual(len(pk[0]["legs"][0]["line"]), 2)


class WarmerTest(unittest.TestCase):
    EVS = [{"id": "past", "area": "jamsil", "end": "2026-12-17T22:00:00+09:00"},
           {"id": "far", "area": "jamsil", "end": "2027-02-01T22:00:00+09:00"},
           {"id": "ev-b", "area": "mapo", "end": "2026-12-20T22:00:00+09:00"},
           {"id": "ev-a", "area": "jamsil", "end": "2026-12-18T22:00:00+09:00"},
           {"id": "auto", "area": "auto", "lat": 37.6, "lng": 127.0, "venue_name": "어느 홀",
            "end": "2026-12-19T22:00:00+09:00"}]

    def test_bodies_cover_upcoming_events_and_days_nearest_first(self):
        c = hr.HomeRouteCache(None, lambda: NOW)
        w = hr.HomeRouteWarmer(c, list_events=lambda: self.EVS, prepare=dict, compute=lambda r, k: PKG,
                               route_fn=None, now=lambda: NOW)
        bodies = w.bodies()
        ids = [b["event_id"] for b in bodies if b["mode"] == "event"]
        self.assertEqual(ids[:3], ["ev-a"] * 3)
        self.assertEqual(set(ids), {"ev-a", "ev-b", "auto"})   # 지난 공연·2주 넘는 공연은 뺀다
        auto = next(b for b in bodies if b["event_id"] == "auto")
        self.assertEqual(auto["area"], "auto")
        self.assertEqual(auto["center"]["name"], "어느 홀")
        daily = [b for b in bodies if b["mode"] == "daily"]
        self.assertEqual(len(daily), (hr.HORIZON_DAYS - 1) * 3)   # 오늘은 '지금' 기준이라 뺀다
        self.assertEqual({(tuple(b["prefs"]), b["budget_per_person"]) for b in daily},
                         {(tuple(v["prefs"]), v["budget_per_person"]) for v in hr.VARIANTS})
        w.saw_home({"lat": 37.5, "lng": 127.03})
        homes = {(b["home"]["lat"], b["home"]["lng"]) for b in w.bodies() if b.get("event_id") == "ev-a"}
        self.assertEqual(homes, {(37.56, 126.825), (37.5, 127.03)})   # 최근 집은 가까운 이틀만
        far = {(b["home"]["lat"], b["home"]["lng"]) for b in w.bodies() if b.get("event_id") == "ev-b"}
        self.assertEqual(far, {(37.56, 126.825)})

    def test_round_computes_once_then_fresh(self):
        c = hr.HomeRouteCache(None, lambda: NOW)
        calls = []
        evs = [{"id": "ev-a", "area": "jamsil", "end": "2026-12-18T22:00:00+09:00"}]
        w = hr.HomeRouteWarmer(c, list_events=lambda: evs, prepare=dict, compute=lambda r, k: calls.append(r) or PKG,
                               route_fn=None, now=lambda: NOW, gap_s=0)
        w.bodies = lambda: [b for b in hr.HomeRouteWarmer.bodies(w) if b["mode"] == "event"]
        self.assertEqual(w.run_round()["computed"], 3)
        self.assertEqual(w.run_round()["fresh"], 3)
        self.assertEqual(len(calls), 3)


class PlanEndpointCacheTest(unittest.TestCase):
    BODY = {"area": "jamsil", "mode": "daily", "start": "2026-12-24T21:00:00+09:00", "party_size": 2,
            "home": {"lat": 37.56, "lng": 126.825}, "prefs": ["디저트"], "budget_per_person": 30000}

    def test_second_same_request_skips_engine_but_gets_own_plan_id(self):
        env = Env(home_cache=True)
        try:
            r1 = env.client.post("/api/plan?k=5", json=self.BODY)
            self.assertEqual(r1.status_code, 200, r1.text)
            n = fake_engine.CALLS["router.plan_packages"]
            r2 = env.client.post("/api/plan?k=5", json=self.BODY)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(fake_engine.CALLS["router.plan_packages"], n)   # 엔진을 다시 부르지 않았다
            self.assertEqual([p["id"] for p in r1.json()["packages"]], [p["id"] for p in r2.json()["packages"]])
            self.assertNotEqual(r1.json()["plan_id"], r2.json()["plan_id"])   # 예약용 plan_id 는 요청마다
            env.client.post("/api/plan?k=5", json={**self.BODY, "prefs": ["야경"]})
            self.assertEqual(fake_engine.CALLS["router.plan_packages"], n + 1)   # 다른 요청은 따로 계산
            self.assertTrue(any((env.data_dir / "home_routes_cache").glob("*.json")))
        finally:
            env.close()

    def test_off_by_default_in_tests(self):
        env = Env()
        try:
            env.client.post("/api/plan?k=5", json=self.BODY)
            n = fake_engine.CALLS["router.plan_packages"]
            env.client.post("/api/plan?k=5", json=self.BODY)
            self.assertEqual(fake_engine.CALLS["router.plan_packages"], n + 1)
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
