"""모든 SPEC §5 엔드포인트를 가짜 엔진으로 검사한다.

실행(app/ 에서): python -m unittest discover -s server/tests -t . -v
"""
from __future__ import annotations

import io
import json
import unittest

from server.tests import fake_engine
from server.tests.helpers import Env


def jpeg_bytes(w=64, h=48) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (30, 120, 60)).save(buf, format="JPEG")
    return buf.getvalue()


class ErrorShape:
    def assertError(self, r, status, contains=None):
        self.assertEqual(r.status_code, status, r.text)
        body = r.json()
        self.assertEqual(set(body), {"error", "detail"}, body)
        self.assertIsInstance(body["error"], str)
        self.assertRegex(body["error"], r"[가-힣]")  # 한국어 메시지
        if contains:
            self.assertIn(contains, body["error"])
        return body


class ApiTests(unittest.TestCase, ErrorShape):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    # ------------------------------------------------------------------ GET
    def test_health(self):
        r = self.c.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIs(body["ok"], True)
        self.assertIn("version", body)
        self.assertEqual(r.headers["cache-control"], "no-store")
        d = self.c.get("/api/health?detail=1").json()
        self.assertIn("pricing.taxi_fare", d["engine"]["missing"])  # 가짜 엔진엔 pricing 이 없다
        self.assertNotIn("router.plan_packages", d["engine"]["missing"])

    def test_areas(self):
        r = self.c.get("/api/areas")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([a["id"] for a in r.json()], ["jamsil", "mapo", "yeouido"])
        self.assertEqual(r.headers["cache-control"], "public, max-age=300")
        self.assertTrue(r.headers["content-type"].startswith("application/json"))

    def test_places_with_congestion(self):
        r = self.c.get("/api/places")
        self.assertEqual(r.status_code, 200)
        rows = {p["code"]: p for p in r.json()}
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows["POI109"]["congestion"]["level"], "붐빔")
        self.assertEqual(rows["POI109"]["congestion"]["people_est"], 30000)  # numpy.int64 → int
        self.assertIsNone(rows["POI009"]["congestion"])  # 예측 실패는 null 로
        r = self.c.get("/api/places", params={"area": "mapo", "when": "2026-12-20T22:00"})
        self.assertEqual([p["code"] for p in r.json()], ["POI106"])

    def test_places_cache(self):
        self.c.get("/api/places?area=jamsil")
        n = fake_engine.CALLS["congestion.forecast"]
        self.c.get("/api/places?area=jamsil")
        self.assertEqual(fake_engine.CALLS["congestion.forecast"], n)

    def test_places_bad_params(self):
        self.assertError(self.c.get("/api/places?area=busan"), 422, "지역")
        self.assertError(self.c.get("/api/places?when=어제"), 422)

    def test_alleys_engine_scored(self):
        r = self.c.get("/api/alleys?area=jamsil")
        self.assertEqual(r.status_code, 200)
        rows = r.json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["potential"], 70.0)
        self.assertIn("reasons", rows[0])
        self.assertEqual(r.headers["x-score-source"], "engine.alley_score.score_alleys")
        self.c.get("/api/alleys")
        self.assertEqual(fake_engine.CALLS["alley_score.score_alleys"], 1)  # 한 번만 계산

    def test_events(self):
        r = self.c.get("/api/events?area=mapo")
        self.assertEqual([e["id"] for e in r.json()], ["ev-101"])
        self.assertEqual(len(self.c.get("/api/events").json()), 2)

    def test_trash_hotspots(self):
        r = self.c.get("/api/trash-hotspots?area=jamsil")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["risk"], 0.7)
        allrows = self.c.get("/api/trash-hotspots").json()
        self.assertEqual(sorted(x["area"] for x in allrows), ["jamsil", "mapo", "yeouido"])

    def test_models_sanitizes_inf(self):
        r = self.c.get("/api/models")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()[0]["score"])  # inf → null

    def test_sources(self):
        r = self.c.get("/api/sources")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(len(body["sources"]), 2)
        self.assertIn("출처: 서울 열린데이터광장", body["attributions"])
        self.assertIn("출처: 서울특별시·KT, 서울시 통신데이터", body["attributions"])
        self.assertIn("지도: © OpenStreetMap contributors", body["attributions"])
        self.assertNotIn("CARTO", json.dumps(body, ensure_ascii=False))
        self.assertEqual(body["map_tiles"]["attribution"], "© OpenStreetMap contributors")
        self.assertTrue(body["uses_kt_data"])

    # ------------------------------------------------------------------ POST
    def test_parse(self):
        r = self.c.post("/api/parse", json={"text": "잠실 콘서트 끝나고 둘이서 3시간"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["mode"], "event")
        self.assertError(self.c.post("/api/parse", json={"text": ""}), 422)
        self.assertError(self.c.post("/api/parse", json={}), 422)
        body = self.assertError(self.c.post("/api/parse", content=b"{not json",
                                            headers={"content-type": "application/json"}), 422)
        self.assertIsInstance(body["detail"], list)

    def test_plan(self):
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-001", "duration_min": 180, "party_size": 2,
               "budget_per_person": 50000, "prefs": ["야경"], "home": {"lat": 37.56, "lng": 126.83},
               "gender": None, "lang": "ko"}
        r = self.c.post("/api/plan?k=2", json=req)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(len(body["packages"]), 2)
        self.assertEqual(body["request"]["start"], "2026-12-12T21:30:00+09:00")  # 행사 종료 시각으로 채움
        self.assertIsNone(body["packages"][0]["nan_value"])  # NaN → null
        r = self.c.post("/api/plan", json={"area": "mapo", "mode": "daily", "start": "2026-12-01T20:00"})
        self.assertEqual(r.json()["request"]["start"], "2026-12-01T20:00:00+09:00")
        self.assertEqual(len(r.json()["packages"]), 3)

    def test_plan_passes_extra_fields(self):
        r = self.c.post("/api/plan", json={"area": "jamsil", "mode": "daily", "note": "추가 필드"})
        self.assertEqual(r.json()["request"]["note"], "추가 필드")

    def test_plan_validation(self):
        self.assertError(self.c.post("/api/plan", json={"mode": "flying"}), 422)
        self.assertError(self.c.post("/api/plan", json={"area": "busan"}), 422, "지역")
        self.assertError(self.c.post("/api/plan", json={"party_size": 0}), 422)
        self.assertError(self.c.post("/api/plan", json={"home": {"lat": 0, "lng": 0}}), 422)
        self.assertError(self.c.post("/api/plan", json={"start": "내일 저녁"}), 422)

    def test_engine_errors_mapped(self):
        body = self.assertError(self.c.post("/api/plan", json={"event_id": "ev-missing"}), 400)
        self.assertIn("ValueError", body["detail"]["reason"])
        self.assertError(self.c.post("/api/plan", json={"event_id": "ev-crash"}), 500, "엔진")

    def test_simulate(self):
        body = {"area": "jamsil", "event_id": "ev-001", "n_users": 300}
        r = self.c.post("/api/simulate", json=body)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["delta"]["anchor_peak"], -30)
        self.c.post("/api/simulate", json=body)
        self.assertEqual(fake_engine.CALLS["simulate.simulate"], 1)  # 같은 요청은 캐시
        self.assertError(self.c.post("/api/simulate", json={"n_users": 10 ** 6}), 422)

    def test_groups(self):
        buyers = [{"id": f"u{i}", "gender": "F", "home": {"lat": 37.56, "lng": 126.83},
                   "end_window": ["2026-12-12T22:30:00+09:00", "2026-12-12T23:00:00+09:00"], "area": "jamsil"}
                  for i in range(6)]
        r = self.c.post("/api/groups", json={"buyers": buyers})
        self.assertEqual(r.status_code, 200, r.text)
        groups = r.json()["groups"]
        self.assertEqual([len(g["members"]) for g in groups], [4, 2])
        dup = buyers[:2]
        dup[1] = {**dup[1], "id": "u0"}
        self.assertError(self.c.post("/api/groups", json={"buyers": dup}), 422)
        self.assertError(self.c.post("/api/groups", json={"buyers": []}), 422)
        bad = [{**buyers[0], "end_window": ["2026-12-12T22:30:00+09:00"]}]
        self.assertError(self.c.post("/api/groups", json={"buyers": bad}), 422)

    def test_run_course(self):
        r = self.c.post("/api/run-course", json={"area": "jamsil", "start": {"lat": 37.51, "lng": 127.1},
                                                 "distance_km": 5, "plogging": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["line"][0], [37.51, 127.1])
        r = self.c.post("/api/run-course", json={"area": "mapo"})  # 출발점 없으면 지역 중심
        self.assertEqual(r.json()["line"][0], [37.565, 126.91])
        self.assertError(self.c.post("/api/run-course", json={"distance_km": 100}), 422)

    def test_plogging_verify(self):
        img = jpeg_bytes()
        meta = json.dumps({"lat": 37.51, "lng": 127.1, "bag_qr": "BAG-1", "course_id": "c1"})
        r = self.c.post("/api/plogging/verify", files={"photo": ("bag.jpg", img, "image/jpeg")}, data={"meta": meta})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["accepted"])
        self.assertEqual(body["meta_echo"]["bag_qr"], "BAG-1")
        self.assertTrue(body["meta_echo"]["ts"])  # ts 가 없으면 서버가 채움
        self.assertEqual(body["image"], {"width": 64, "height": 48, "bytes": len(img)})

    def test_plogging_rejects(self):
        img = jpeg_bytes()
        up = lambda files, data=None: self.c.post("/api/plogging/verify", files=files, data=data or {})  # noqa: E731
        self.assertError(up({"photo": ("a.txt", b"hello", "text/plain")}), 415)
        self.assertError(up({"photo": ("a.jpg", b"not really an image", "image/jpeg")}), 415)
        self.assertError(up({"photo": ("a.jpg", b"", "image/jpeg")}), 400)
        self.assertError(up({"photo": ("a.jpg", img, "image/jpeg")}, {"meta": "{bad"}), 422, "meta")
        self.assertError(up({"photo": ("a.jpg", img, "image/jpeg")}, {"meta": '{"lat": 1}'}), 422, "meta")
        self.assertError(self.c.post("/api/plogging/verify", data={"meta": "{}"}), 422)  # photo 없음
        big = b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024)  # 5MB + 3바이트
        self.assertError(up({"photo": ("big.jpg", big, "image/jpeg")}), 413)
        self.assertEqual(fake_engine.CALLS["plogging.verify"], 0)

    # ------------------------------------------------------------------ 그 밖
    def test_unknown_api_is_json_404(self):
        self.assertError(self.c.get("/api/nope"), 404)

    def test_static_index(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("N차로", r.text)
        self.assertEqual(r.headers["cache-control"], "no-cache")
        self.assertTrue(r.headers["content-type"].startswith("text/html"))
        self.assertEqual(self.c.get("/logo.png").headers["cache-control"], "no-cache")
        r = self.c.get("/app.js", headers={"accept-encoding": "gzip"})
        self.assertEqual(r.headers["cache-control"], "no-cache")
        self.assertTrue(r.headers["content-type"].startswith("text/javascript"), r.headers["content-type"])
        self.assertEqual(r.headers.get("content-encoding"), "gzip")
        etag = r.headers.get("etag")
        self.assertTrue(etag)
        self.assertEqual(self.c.get("/app.js", headers={"if-none-match": etag}).status_code, 304)

    def test_cors_preflight(self):
        r = self.c.options("/api/plan", headers={"origin": "http://localhost:5173",
                                                 "access-control-request-method": "POST",
                                                 "access-control-request-headers": "content-type"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["access-control-allow-origin"], "http://localhost:5173")
        r = self.c.options("/api/plan", headers={"origin": "https://evil.example",
                                                 "access-control-request-method": "POST"})
        self.assertNotIn("access-control-allow-origin", r.headers)

    def test_openapi_lists_spec_paths(self):
        paths = set(self.c.get("/openapi.json").json()["paths"])
        for p in ["/api/health", "/api/areas", "/api/places", "/api/alleys", "/api/events", "/api/parse",
                  "/api/plan", "/api/simulate", "/api/groups", "/api/run-course", "/api/plogging/verify",
                  "/api/trash-hotspots", "/api/realtime/{code}", "/api/models", "/api/sources"]:
            self.assertIn(p, paths)


class PrecomputedAlleyTests(unittest.TestCase):
    def test_list_file(self):
        env = Env(alley_scores=[{"code": "x1", "area": "jamsil", "potential": 99}])
        try:
            r = env.client.get("/api/alleys?area=jamsil")
            self.assertEqual(r.json(), [{"code": "x1", "area": "jamsil", "potential": 99}])
            self.assertEqual(r.headers["x-score-source"], "data-scores-alley_scores.json")
            self.assertEqual(fake_engine.CALLS["alley_score.score_alleys"], 0)
        finally:
            env.close()

    def test_engine_area_helper_preferred(self):
        env = Env()
        try:
            env.engine._modules["alley_score"].scored_alleys = lambda a: [{"code": f"{a}-1", "potential": 50}]
            rows = env.client.get("/api/alleys?area=yeouido").json()
            self.assertEqual(rows, [{"code": "yeouido-1", "potential": 50, "area": "yeouido"}])
            self.assertEqual(len(env.client.get("/api/alleys").json()), 3)
            self.assertEqual(fake_engine.CALLS["alley_score.score_alleys"], 0)
        finally:
            env.close()

    def test_code_map_file_merges_alleys(self):
        env = Env(alley_scores={"3110002": {"potential": 55, "reasons": ["a"]}})
        try:
            rows = env.client.get("/api/alleys?area=mapo").json()
            self.assertEqual(rows[0]["name"], "망원동")
            self.assertEqual(rows[0]["potential"], 55)
        finally:
            env.close()


class MissingEngineTests(unittest.TestCase, ErrorShape):
    """엔진 함수가 없으면 503 + 한국어 메시지."""

    def setUp(self):
        self.env = Env(drop=("router", "simulate", "grouping", "running", "plogging", "nlp", "registry",
                             "alley_score", "congestion"))
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_503s(self):
        cases = [
            ("post", "/api/parse", {"json": {"text": "잠실"}}, "nlp.parse_request"),
            ("post", "/api/plan", {"json": {}}, "router.plan_packages"),
            ("post", "/api/simulate", {"json": {}}, "simulate.simulate"),
            ("post", "/api/groups", {"json": {"buyers": [{"id": "a", "home": {"lat": 37.5, "lng": 127},
                                                          "end_window": ["2026-12-12T22:00", "2026-12-12T23:00"],
                                                          "area": "jamsil"}]}}, "grouping.form_groups"),
            ("post", "/api/run-course", {"json": {}}, "running.run_course"),
            ("get", "/api/trash-hotspots?area=jamsil", {}, "plogging.trash_hotspots"),
            ("get", "/api/models", {}, "registry.models"),
            ("get", "/api/alleys", {}, "alley_score.score_alleys"),
            ("get", "/api/realtime/POI109", {}, "congestion.forecast"),
        ]
        for method, path, kw, name in cases:
            with self.subTest(path=path):
                body = self.assertError(getattr(self.c, method)(path, **kw), 503, "엔진")
                self.assertIn(name, body["error"])

    def test_plogging_503(self):
        r = self.c.post("/api/plogging/verify", files={"photo": ("a.jpg", jpeg_bytes(), "image/jpeg")})
        self.assertError(r, 503, "plogging.verify")

    def test_places_degrade_without_congestion(self):
        r = self.c.get("/api/places?area=jamsil")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()[0]["congestion"])
        self.assertEqual(r.headers["x-engine-degraded"], "congestion.forecast")

    def test_data_still_served(self):
        self.assertEqual(self.c.get("/api/areas").status_code, 200)
        self.assertEqual(self.c.get("/api/events").status_code, 200)
        self.assertEqual(self.c.get("/api/sources").status_code, 200)
        self.assertEqual(self.c.get("/api/health").status_code, 200)


class MissingDataTests(unittest.TestCase, ErrorShape):
    def test_data_503(self):
        env = Env(drop=("data",), with_web=False)
        try:
            self.assertError(env.client.get("/api/areas"), 503, "areas.json")
            # sources.json 이 없어도 필수 출처 문구는 나온다
            body = env.client.get("/api/sources").json()
            self.assertEqual(body["sources"], [])
            self.assertIn("출처: 서울 열린데이터광장", body["attributions"])
            r = env.client.get("/")  # web/ 이 없으면 안내 페이지
            self.assertEqual(r.status_code, 200)
            self.assertIn("web/", r.text)
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
