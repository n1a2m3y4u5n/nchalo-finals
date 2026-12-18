"""SPEC-v2 §3 라우트(linger·frontier·externality·exit-waves·bench·route), /api/models·/api/sources 확장,
보행 네트워크 시작 연결. 네트워크 없이 가짜 엔진으로 돈다(마지막 클래스만 실제 엔진·데이터가 있을 때)."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from server.tests import fake_v2
from server.tests.helpers import Env
from server.v2 import OSM_ATTRIBUTION, install_walknet, warm_walknet

APP_DIR = Path(__file__).resolve().parents[2]


class V2Base(unittest.TestCase):
    drop: tuple[str, ...] = ()

    def setUp(self):
        self.env = Env()
        self.env.engine._modules.update(fake_v2.make_modules(self.drop))
        self.c = self.env.client
        self.st = self.env.app.state.nchalo

    def tearDown(self):
        self.env.close()

    def assertError(self, r, status, contains=None):
        self.assertEqual(r.status_code, status, r.text)
        body = r.json()
        self.assertEqual(set(body), {"error", "detail"}, body)
        self.assertRegex(body["error"], r"[가-힣]")
        if contains:
            self.assertIn(contains, body["error"] + json.dumps(body["detail"], ensure_ascii=False))
        return body


class LingerTests(V2Base):
    def test_overview_and_cache(self):
        r = self.c.get("/api/linger")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body), {"table", "model", "venues"})
        self.assertEqual(body["table"][0]["eli"], 0.0367)
        self.assertEqual(body["model"]["id"], "linger-eli-v1")
        self.assertEqual(len(body["venues"]), 2)
        self.c.get("/api/linger")
        self.assertEqual(fake_v2.CALLS["linger.eli_table"], 1)  # 5분 캐시

    def test_venue_by_code_slug_korean(self):
        r = self.c.get("/api/linger/POI109?year=2025")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["eli"]["period"], 2025)
        self.assertEqual(self.c.get("/api/linger/olympic-park").json()["venue"]["code"], "POI127")
        r = self.c.get("/api/linger/" + quote("잠실종합운동장"))
        self.assertEqual(r.json()["venue"]["code"], "POI109")
        self.c.get("/api/linger/POI109?year=2025")
        self.assertEqual(fake_v2.CALLS["linger.venue_report"], 3)  # 같은 (venue, year) 는 캐시

    def test_venue_errors(self):
        self.assertError(self.c.get("/api/linger/nowhere"), 404, "nowhere")
        self.assertError(self.c.get("/api/linger/POI109?year=2099"), 400, "기간")
        self.assertError(self.c.get("/api/linger/POI109?year=1800"), 422)
        self.assertError(self.c.get("/api/linger/POI109?year=abc"), 422)


class HModuleTests(V2Base):
    def test_frontier_payload(self):
        r = self.c.get("/api/frontier?area=jamsil")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body), {"area", "alleys", "model", "data_sources", "fallback", "role_source"})
        self.assertEqual([x["code"] for x in body["alleys"]], ["3110001"])
        self.assertEqual(body["model"]["id"], "frontier-qgbm-v1")
        self.assertEqual(len(self.c.get("/api/frontier").json()["alleys"]), 2)  # area 없으면 전체
        self.assertError(self.c.get("/api/frontier?area=busan"), 422, "지역")
        self.c.get("/api/frontier?area=jamsil")
        self.assertEqual(fake_v2.CALLS["frontier.api_payload"], 2)  # jamsil·전체, jamsil 2회째는 캐시

    def test_externality_payload(self):
        r = self.c.get("/api/externality?area=jamsil&event_id=ev-002")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["event_id"], "ev-002")
        self.assertEqual(body["table"][0]["discount_won"], 600)
        self.assertEqual(body["budget"], {"pigouvian": 1})
        self.c.get("/api/externality?area=jamsil&event_id=ev-002")
        self.assertEqual(fake_v2.CALLS["externality.api_payload"], 1)  # 인자별 캐시
        self.c.get("/api/externality?area=jamsil")
        self.assertEqual(fake_v2.CALLS["externality.api_payload"], 2)
        self.assertError(self.c.get("/api/externality?event_id=ev-nope"), 404, "ev-nope")
        self.assertError(self.c.get("/api/externality?area=busan"), 422, "지역")

    def test_exit_waves(self):
        body = {"venue_code": "POI109", "attendance": 30000, "end_time": "2026-12-12T21:30", "sections": 6}
        r = self.c.post("/api/exit-waves", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()
        self.assertEqual(out["end_time"], "2026-12-12T21:30:00+09:00")  # 시간대 보정
        self.assertEqual(out["kwargs"], {})
        self.c.post("/api/exit-waves", json=body)
        self.assertEqual(fake_v2.CALLS["exitwave.plan_exit_waves"], 1)
        r = self.c.post("/api/exit-waves", json={"event_id": "ev-002", "max_hold_min": 30})
        self.assertEqual(r.json()["kwargs"], {"event_id": "ev-002", "max_hold_min": 30})
        self.assertIsNone(r.json()["attendance"])
        self.assertError(self.c.post("/api/exit-waves", json={"venue_code": "POI999"}), 404, "POI999")
        self.assertError(self.c.post("/api/exit-waves", json={"sections": 9}), 422)
        self.assertError(self.c.post("/api/exit-waves", json={"attendance": 10}), 422)
        self.assertError(self.c.post("/api/exit-waves", json={"end_time": "공연 끝나고"}), 422)

    def _write_bench(self):
        doc = {"params": dict(fake_v2.BENCH_DEFAULT), "summary": {"gfbr": {"ride_match_rate": {"mean": 0.211}},
                                                                   "independent_posthoc": {"ride_match_rate": {"mean": 0.119}},
                                                                   "realtime_pooling": {"ride_match_rate": {"mean": 0.087}}}}
        (self.env.data_dir / "scores").mkdir(exist_ok=True)
        (self.env.data_dir / "scores" / "gfbr_benchmark.json").write_text(json.dumps(doc), encoding="utf-8")

    def test_bench_default_uses_cache(self):
        self._write_bench()
        r = self.c.post("/api/bench")  # 본문 없이 = 저장된 기본 조건
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()
        self.assertIs(out["cached"], True)
        self.assertEqual(out["params"]["seeds"], list(range(1, 21)))
        self.assertNotIn("live", out)
        self.assertIs(self.c.post("/api/bench", json={"area": "jamsil", "event_id": "ev-002"}).json()["cached"], True)

    def test_bench_live_is_capped(self):
        self._write_bench()
        out = self.c.post("/api/bench", json={"event_id": "ev-001", "n_users": 2000}).json()
        self.assertIs(out["live"], True)
        self.assertIs(out["capped"], True)
        self.assertEqual(out["params"]["seeds"], [1, 2, 3, 4, 5])  # 시드 20개 → 5개
        self.assertEqual(out["params"]["n_users"], 1000)
        self.assertEqual(out["requested"]["n_users"], 2000)
        self.assertIn("note", out)
        out = self.c.post("/api/bench", json={"event_id": "ev-001", "seeds": [3, 4]}).json()
        self.assertIs(out["capped"], False)
        self.assertEqual(out["params"]["seeds"], [3, 4])
        n = fake_v2.CALLS["bench.run_benchmark"]
        self.c.post("/api/bench", json={"event_id": "ev-001", "seeds": [3, 4]})
        self.assertEqual(fake_v2.CALLS["bench.run_benchmark"], n)  # 인자별 캐시

    def test_bench_without_cache_file_never_runs_20_seeds(self):
        out = self.c.post("/api/bench", json={}).json()
        self.assertEqual(len(out["params"]["seeds"]), 5)
        self.assertIs(out["live"], True)

    def test_bench_errors(self):
        self.assertError(self.c.post("/api/bench", json={"n_users": 1}), 422)
        self.assertError(self.c.post("/api/bench", json={"seeds": list(range(30))}), 422)
        self.assertError(self.c.post("/api/bench", json={"area": "busan"}), 422, "지역")
        self.assertError(self.c.post("/api/bench", json={"event_id": "ev-nope"}), 404, "ev-nope")


class RouteTests(V2Base):
    def test_route_forms(self):
        r = self.c.post("/api/route", json={"area": "jamsil", "a": {"lat": 37.511, "lng": 127.098},
                                            "b": {"lat": 37.513, "lng": 127.100}, "mode": "night_safe"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["echo"], {"area": "jamsil", "a": {"lat": 37.511, "lng": 127.098},
                                            "b": {"lat": 37.513, "lng": 127.1}, "mode": "night_safe"})
        r = self.c.post("/api/route", json={"from": [37.511, 127.098], "to": [37.513, 127.1]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["echo"]["mode"], "walk")
        self.assertEqual(r.json()["echo"]["a"], {"lat": 37.511, "lng": 127.098})

    def test_route_accepts_temp_area_and_auto(self):
        """임시 지역(g_…)과 auto 는 지역 목록에 없어도 길찾기를 받는다(#377). 모르는 일반 id 는 그대로 422."""
        for area in ("g_37498_127028", "auto"):
            r = self.c.post("/api/route", json={"area": area, "a": [37.4979, 127.0276], "b": [37.5005, 127.036]})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["echo"]["area"], area)
        self.assertError(self.c.post("/api/route", json={"area": "g_abc", "a": [37.5, 127.0], "b": [37.5, 127.0]}), 422, "지역")

    def test_route_accepts_car_and_taxi_mode(self):
        """택시 구간 도로 경로(#404): mode car·taxi 는 auto 지역으로 받는다."""
        for mode in ("car", "taxi"):
            r = self.c.post("/api/route", json={"area": "auto", "a": [37.5665, 126.978], "b": [37.5133, 127.1001], "mode": mode})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["echo"]["mode"], mode)

    def test_route_errors(self):
        self.assertError(self.c.post("/api/route", json={"a": {"lat": 37.5, "lng": 127.0}}), 422, "도착")
        self.assertError(self.c.post("/api/route", json={"a": [37.5, 127.0], "b": [37.5, 127.0],
                                                         "mode": "drive"}), 422)
        self.assertError(self.c.post("/api/route", json={"area": "busan", "a": [37.5, 127.0],
                                                         "b": [37.5, 127.0]}), 422, "지역")
        self.assertError(self.c.post("/api/route", json={"a": [0, 0], "b": [37.5, 127.0]}), 422, "서울")
        self.assertError(self.c.post("/api/route", json={"a": [37.0, 127.0], "b": [37.5, 127.0]}), 400, "너무 멉니다")


class ModelsSourcesTests(V2Base):
    def test_models_extended(self):
        rows = self.c.get("/api/models").json()
        ids = [r["id"] for r in rows]
        self.assertEqual(ids[0], "alley_potential")  # B(가짜) 목록이 먼저, 그대로
        for mid in ("linger-eli-v1", "linger-detect-v1", "linger-forecast-v1", "frontier-qgbm-v1",
                    "pigouvian-mec-v1", "exitwave-lp-v1", "walknet-astar-v1", "gfbr-bench-v1",
                    "claude-concierge-v1", "claude-vision-verify-v1", "night-momentum-v1"):
            self.assertIn(mid, ids)
        self.assertEqual(len(ids), len(set(ids)))
        by = {r["id"]: r for r in rows}
        fc = by["linger-forecast-v1"]["metrics"]
        self.assertEqual(fc["annual_logit"]["auc"], 0.8404)
        self.assertEqual(fc["naive_weekday_season_freq"]["auc"], 0.8581)
        self.assertIn("넘지 못해", fc["honest_note"])
        self.assertIn("기준선", fc["honest_note"])
        for r in rows[1:]:
            self.assertIn(r["status"], ("implemented", "heuristic", "planned"))
            self.assertIsInstance(r["inputs"], list)
        self.assertFalse(by["gfbr-bench-v1"]["available"])  # 벤치마크 파일 없음
        self.assertIn("분산 보상", by["pigouvian-mec-v1"]["router"])
        self.assertIn("연결 안 함", by["frontier-qgbm-v1"]["router"])
        self.assertIn("−95%", by["exitwave-lp-v1"]["headline"][0])
        self.assertIn("−23.4%", by["pigouvian-mec-v1"]["headline"][0])
        self.assertTrue(by["claude-concierge-v1"]["fallback"])  # 키 없음

    def test_models_bench_headline(self):
        HModuleTests._write_bench(self)
        by = {r["id"]: r for r in self.c.get("/api/models").json()}
        self.assertTrue(by["gfbr-bench-v1"]["available"])
        self.assertIn("GFBR 0.211", by["gfbr-bench-v1"]["headline"][0])
        self.assertIn("0.119", by["gfbr-bench-v1"]["headline"][0])
        with mock.patch.dict(os.environ, {"NCHALO_PIGOUVIAN": "0"}):
            by = {r["id"]: r for r in self.c.get("/api/models").json()}
        self.assertIn("꺼짐", by["pigouvian-mec-v1"]["router"])

    def test_models_without_v2_modules(self):
        for m in ("linger", "frontier", "externality", "exitwave", "bench", "hooks_walknet"):
            self.env.engine._modules.pop(m)
        rows = self.c.get("/api/models").json()
        by = {r["id"]: r for r in rows}
        self.assertFalse(by["linger-eli-v1"]["available"])
        self.assertFalse(by["walknet-astar-v1"]["available"])

    def test_sources_merge_osm(self):
        before = self.c.get("/api/sources").json()
        self.assertNotIn(OSM_ATTRIBUTION, before["attributions"])
        v2 = [{"file": "walknet_jamsil.json", "datasets": [{"id": "OSM", "license": "ODbL 1.0",
                                                            "attribution": "© OpenStreetMap contributors (ODbL)"}]}]
        (self.env.data_dir / "sources_v2.json").write_text(json.dumps(v2, ensure_ascii=False), encoding="utf-8")
        self.env.app.state.nchalo.store.clear()
        body = self.c.get("/api/sources").json()
        self.assertEqual(set(body), set(before))  # 응답 모양은 그대로
        self.assertEqual(len(body["sources"]), len(before["sources"]) + 1)
        self.assertIn(OSM_ATTRIBUTION, body["attributions"])
        self.assertEqual(body["attributions"][0], "출처: 서울 열린데이터광장")


class WalknetStartupTests(V2Base):
    def test_install_and_warm(self):
        self.assertEqual(install_walknet(self.st)["installed"], True)
        self.assertEqual(fake_v2.CALLS["hooks_walknet.install"], 1)
        self.assertEqual(warm_walknet(self.st), {"jamsil": True, "mapo": True, "yeouido": False})
        by = {r["id"]: r for r in self.c.get("/api/models").json()}
        self.assertTrue(by["walknet-astar-v1"]["installed"])

    def test_disable_env(self):
        with mock.patch.dict(os.environ, {"NCHALO_WALKNET_DISABLE": "1"}):
            self.assertEqual(install_walknet(self.st), {"installed": False, "reason": "NCHALO_WALKNET_DISABLE"})
            self.assertEqual(warm_walknet(self.st), {})
        self.assertEqual(fake_v2.CALLS["hooks_walknet.install"], 0)
        self.assertEqual(fake_v2.CALLS["hooks_walknet.warm"], 0)

    def test_missing_module_is_tolerated(self):
        self.env.engine._modules.pop("hooks_walknet")
        out = install_walknet(self.st)
        self.assertFalse(out["installed"])
        self.assertEqual(warm_walknet(self.st), {})

    def test_health_detail_reports_walknet(self):
        self.st.walknet = install_walknet(self.st)
        d = self.c.get("/api/health?detail=1").json()
        self.assertTrue(d["walknet"]["installed"])


class MissingV2Tests(V2Base):
    drop = ("linger", "frontier", "externality", "exitwave", "bench", "hooks_walknet")

    def test_503(self):
        cases = [("get", "/api/linger", {}, "linger.eli_table"),
                 ("get", "/api/linger/POI109", {}, "linger.venue_report"),
                 ("get", "/api/frontier?area=jamsil", {}, "frontier.api_payload"),
                 ("get", "/api/externality?area=jamsil", {}, "externality.api_payload"),
                 ("post", "/api/bench", {"json": {}}, "bench.run_benchmark"),
                 ("post", "/api/exit-waves", {"json": {}}, "exitwave.plan_exit_waves"),
                 ("post", "/api/route", {"json": {"a": [37.5, 127.0], "b": [37.51, 127.01]}}, "hooks_walknet.route")]
        for method, path, kw, name in cases:
            with self.subTest(path=path):
                body = self.assertError(getattr(self.c, method)(path, **kw), 503)
                self.assertIn(name, body["error"])


@unittest.skipUnless((APP_DIR / "data" / "walknet_jamsil.json").is_file() and (APP_DIR / "engine" / "hooks_walknet.py").is_file(),
                     "실제 보행 네트워크 데이터가 없음")
class RealRouterAssumptionTests(unittest.TestCase):
    """engine/router.py 의 가정 문구: 보행 네트워크가 설치되면 '직선거리×1.3' 대신 OSM 실제 경로를 말한다."""

    def test_assumption_text_follows_walknet(self):
        os.environ.pop("NCHALO_WALKNET_DISABLE", None)
        from engine import hooks_walknet, router
        req = {"area": "mapo", "mode": "daily", "start": "2026-12-05T20:00:00+09:00", "lang": "ko"}
        hooks_walknet.uninstall()
        try:
            plain = router.plan_packages(dict(req), k=1)[0]["assumptions"]
            self.assertIn("이동 시간은 직선거리×1.3 근사", plain)
            hooks_walknet.install()
            pkg = router.plan_packages(dict(req), k=1)[0]
            if any(lg.get("routed") for lg in pkg["legs"]):
                self.assertTrue(any("OpenStreetMap 실제 보행 경로" in a for a in pkg["assumptions"]), pkg["assumptions"])
            else:  # 도보 구간이 없으면 기존 문구
                self.assertIn("이동 시간은 직선거리×1.3 근사", pkg["assumptions"])
        finally:
            hooks_walknet.uninstall()


class ConsoleGapTests(V2Base):
    """콘솔(W2) 요청: simulate adoption·사람 단위 환산, models headline 목록, frontier role, bench 노트."""

    def setUp(self):
        super().setUp()
        self.sim_calls: list[dict] = []

        def simulate(area, event_id, n_users=500, seed=7, **kw):
            self.sim_calls.append(kw)
            m = {"anchor_peak": 100, "station_peak_15min": 50, "n_adopters": 0, "alley_visits": {"3110001": 10, "x": 2},
                 "timeline": [{"t": "2026-12-12T21:30:00+09:00", "anchor": 10, "alleys": 3, "station": 4}]}
            n = {**m, "anchor_peak": 70, "n_adopters": 150}
            return {"baseline": m, "nchalo": n,
                    "delta": {"anchor_peak": -30, "station_peak_15min": 0, "alley_visits_total": 5,
                              "people_anchor_peak": -660},
                    "params": {"area": area, "n_users": n_users, "adoption": kw.get("adoption", 0.3),
                               "scale_people_per_agent": 22.0}}

        self.env.engine._modules["simulate"] = fake_v2.SimpleNamespace(simulate=simulate)

    def test_simulate_adoption_and_cache_key(self):
        r = self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.sim_calls, [{}])  # 기본값은 엔진에 맡긴다(0.3)
        self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001"})
        self.assertEqual(len(self.sim_calls), 1)
        r = self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001", "adoption": 0.6})
        self.assertEqual(self.sim_calls[-1], {"adoption": 0.6})
        self.assertEqual(r.json()["params"]["adoption"], 0.6)
        self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001", "adoption": 0.6})
        self.assertEqual(len(self.sim_calls), 2)  # adoption 별 캐시
        self.assertError(self.c.post("/api/simulate", json={"adoption": 0.001}), 422)
        self.assertError(self.c.post("/api/simulate", json={"adoption": 1.5}), 422)

    def test_simulate_compliance_calibration_passthrough(self):
        body = {"area": "jamsil", "event_id": "ev-001", "compliance": 0.43, "calibration": "legacy"}
        r = self.c.post("/api/simulate", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.sim_calls[-1], {"compliance": 0.43, "calibration": "legacy"})
        self.c.post("/api/simulate", json=body)
        self.assertEqual(len(self.sim_calls), 1)                      # 같은 값이면 캐시
        self.c.post("/api/simulate", json=dict(body, compliance=0.75))
        self.c.post("/api/simulate", json=dict(body, calibration="fitted-2023-25"))
        self.assertEqual(len(self.sim_calls), 3)                      # compliance·calibration 별 캐시
        self.assertError(self.c.post("/api/simulate", json={"compliance": 1.2}), 422)
        self.assertError(self.c.post("/api/simulate", json={"calibration": "made-up"}), 422)
        self.c.post("/api/simulate", json=dict(body, calibration="fitted-concert"))
        self.assertEqual(self.sim_calls[-1]["calibration"], "fitted-concert")

    def test_district_scope_passthrough(self):
        self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001", "district_scope": "any"})
        self.assertEqual(self.sim_calls[-1], {"district_scope": "any"})
        self.c.post("/api/simulate", json={"area": "jamsil", "event_id": "ev-001", "district_scope": "same_gu"})
        self.assertEqual(len(self.sim_calls), 2)                      # district_scope 별 캐시
        self.assertError(self.c.post("/api/simulate", json={"district_scope": "seoul"}), 422)
        self.assertError(self.c.post("/api/plan", json={"area": "jamsil", "district_scope": "seoul"}), 422)
        r = self.c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": "ev-001",
                                           "district_scope": "any"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["request"]["district_scope"], "any")

    def test_simulate_people_fields(self):
        body = self.c.post("/api/simulate", json={"area": "jamsil"}).json()
        b, n, d = body["baseline"], body["nchalo"], body["delta"]
        self.assertEqual(b["anchor_peak"], 100)                 # 원래 지표는 그대로
        self.assertEqual(b["anchor_peak_people"], 2200)
        self.assertEqual(n["anchor_peak_people"], 1540)
        self.assertEqual(n["n_adopters_people"], 3300)
        self.assertEqual(b["station_peak_15min_people"], 1100)
        self.assertEqual(b["alley_visits_total"], 12)
        self.assertEqual(b["alley_visits_total_people"], 264)
        self.assertEqual(b["alley_visits_people"]["3110001"], 220)
        self.assertEqual(b["timeline"][0]["anchor"], 10)
        self.assertEqual(b["timeline"][0]["anchor_people"], 220)
        self.assertEqual(b["timeline"][0]["station_people"], 88)
        self.assertEqual(d["anchor_peak_people"], -660)          # 엔진의 people_* 값을 따른다
        self.assertEqual(d["alley_visits_total_people"], 110)
        self.assertEqual(body["people_scale"]["per_agent"], 22.0)

    def test_models_headline_always_list_of_strings(self):
        rows = self.c.get("/api/models").json()
        for r in rows:
            self.assertIsInstance(r["headline"], list, r["id"])
            self.assertTrue(all(isinstance(h, str) for h in r["headline"]), r["id"])
        by = {r["id"]: r for r in rows}
        self.assertEqual(by["alley_potential"]["headline"], [])           # B 의 행(headline 없음)
        eli = by["linger-eli-v1"]
        self.assertEqual(eli["headline"], ["POI109 ELI 0.037"])           # dict → 문자열
        self.assertEqual(eli["headline_data"], [{"venue_code": "POI109", "eli": 0.0367}])
        self.assertEqual(len(by["exitwave-lp-v1"]["headline"]), 1)

    def test_frontier_role_join(self):
        self.env.engine._modules["alley_score"].scored_alleys = (
            lambda a: [{"code": "3110001", "area": "jamsil", "role": "dispersal"}] if a == "jamsil" else [])
        body = self.c.get("/api/frontier").json()
        roles = {r["code"]: r["role"] for r in body["alleys"]}
        self.assertEqual(roles, {"3110001": "dispersal", "3110002": None})  # 점수 없는 상권은 null
        self.assertIn("anchor", body["role_source"])

    def test_bench_peak_note(self):
        HModuleTests._write_bench(self)
        notes = self.c.post("/api/bench").json()["notes"]
        self.assertEqual(notes[0], "이용자 에이전트 시뮬레이션.")  # 엔진 노트는 그대로, 뒤에 덧붙인다
        self.assertTrue(any("설계상" in x and "동승" in x for x in notes))
        live = self.c.post("/api/bench", json={"event_id": "ev-001"}).json()
        self.assertTrue(any("설계상" in x for x in live["notes"]))
        self.assertEqual(len(live["notes_en"]), 1)


if __name__ == "__main__":
    unittest.main()
