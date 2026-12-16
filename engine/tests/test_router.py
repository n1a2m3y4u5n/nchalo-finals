"""패키지 동선(plan_packages)과 귀가 그룹 우선 분산(assign_dispersion)."""
import time
import unittest
from datetime import timedelta
from unittest import mock

from engine import alley_score, data, geo, router

LEG_MODES = {"walk", "bike", "run", "bus", "taxi_share", "subway", "taxi"}
STOP_KINDS = {"anchor", "alley", "run", "home"}


def _event():
    """가장 이른 '큰 저녁 행사'(관객 5,000명 이상, 19시 이후 종료)."""
    evs = [e for e in data.events("jamsil") if (e.get("expected_attendance") or 0) >= 5000
           and geo.parse_iso(e["end"]).hour >= 19]
    return sorted(evs, key=lambda e: (e["start"], e["id"]))[0]


class TestPlanPackages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")   # 모델·점수 캐시 데우기
        cls.ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": cls.ev["id"], "start": cls.ev["end"],
                   "duration_min": 180, "party_size": 2, "budget_per_person": 50000, "prefs": ["술"],
                   "home": {"lat": 37.5600, "lng": 126.8250}, "gender": "F", "lang": "ko"}
        t = time.perf_counter()
        cls.pk = router.plan_packages(cls.req, k=3)
        cls.elapsed = time.perf_counter() - t

    def test_speed(self):
        t = time.perf_counter()
        router.plan_packages(dict(self.req, prefs=["디저트"]), k=3)
        self.assertLess(min(self.elapsed, time.perf_counter() - t), 1.5)

    def test_schema(self):
        self.assertEqual(len(self.pk), 3)
        for p in self.pk:
            for k in ("id", "title", "mode", "area", "stops", "legs", "price", "ride_home", "dispersion",
                      "explain", "data_sources"):
                self.assertIn(k, p)
            for k in ("list_total", "package_total", "saving", "saving_rate", "breakdown"):
                self.assertIn(k, p["price"])
            for k in ("slot", "start_offset_min", "why"):
                self.assertIn(k, p["dispersion"])
            for k in ("group_size", "vehicle", "depart", "fare_solo", "fare_each", "end_alley"):
                self.assertIn(k, p["ride_home"])
            for i, s in enumerate(p["stops"]):
                self.assertEqual(s["order"], i + 1)
                self.assertIn(s["kind"], STOP_KINDS)
                for k in ("ref", "name", "lat", "lng", "arrive", "depart"):
                    self.assertIn(k, s)
            for lg in p["legs"]:
                self.assertIn(lg["mode"], LEG_MODES)
                self.assertEqual(lg["to"], lg["from"] + 1)
            self.assertEqual(len(p["legs"]), len(p["stops"]) - 1)
            self.assertTrue(p["data_sources"])
            self.assertTrue(p["explain"])

    def test_constraints(self):
        alleys = {str(a["code"]): a for a in alley_score.scored_alleys("jamsil")}
        end = geo.parse_iso(self.ev["end"])
        for p in self.pk:
            st = p["stops"]
            self.assertEqual(st[0]["ref"], self.ev["venue_code"])
            self.assertGreaterEqual(geo.parse_iso(st[0]["depart"]), end)
            disp = [s for s in st if s["kind"] == "alley"]
            self.assertTrue(disp)
            self.assertTrue(all(alleys[str(s["alley_code"])]["role"] == "dispersal" for s in disp))
            self.assertLessEqual(len({s["alley_code"] for s in disp}), 2)
            for a, b in zip(st, st[1:]):
                self.assertLessEqual(geo.parse_iso(a["depart"]), geo.parse_iso(b["arrive"]))
            for s in disp:
                if s.get("close_by"):
                    self.assertLessEqual(geo.parse_iso(s["depart"]).hour if geo.parse_iso(s["depart"]).hour >= 12
                                         else 24, 23)
            self.assertEqual(st[-1]["kind"], "home")
            self.assertGreater(p["price"]["saving"], 0)
            self.assertLessEqual(p["price"]["package_total"], p["price"]["list_total"])
            for e in p["explain"]:
                self.assertNotIn("경기장 옆", e)
            if p["ride_home"]["fare_each"] is not None:
                self.assertLessEqual(p["ride_home"]["fare_each"], p["ride_home"]["fare_solo"])

    def test_ride_share_saving_and_gender(self):
        # 성별(F)을 알면 같은 성별 중형 동승을 찾고, 동승이면 일행별 20% 이상 절감
        matched = [p for p in self.pk if p["ride_home"]["matched"]]
        self.assertTrue(matched)
        for p in matched:
            r = p["ride_home"]
            self.assertEqual(r["vehicle"], "중형")
            self.assertGreaterEqual(r["saving_rate"], 0.2 - 0.01)
            self.assertFalse(r["needs_gender"])
            self.assertEqual(r["driver_premium"], 0.2)
        # 성별 미상이면 needs_gender, 2인 일행은 4팀 이상 대형이 아니면 일행끼리 탄다
        pk = router.plan_packages(dict(self.req, gender=None), k=3)
        for p in pk:
            r = p["ride_home"]
            self.assertTrue(r["needs_gender"])
            if r["matched"]:
                self.assertEqual(r["vehicle"], "대형")
            self.assertTrue(any("성별" in e for e in p["explain"]))

    def test_diverse_and_deterministic(self):
        sets = [tuple(sorted({s["ref"] for s in p["stops"] if s["kind"] == "alley"})) for p in self.pk]
        self.assertEqual(len(set(sets)), 3)
        again = router.plan_packages(self.req, k=3)
        self.assertEqual([p["id"] for p in again], [p["id"] for p in self.pk])
        self.assertEqual(again[0]["stops"], self.pk[0]["stops"])

    def test_dispersion_plan(self):
        for p in self.pk:
            d = p["dispersion"]
            plan = d["plan"]
            self.assertGreater(plan["n_buyers"], 10)
            self.assertLessEqual(plan["peak_after"], plan["peak_before"])
            self.assertTrue(set(d["slot"].replace("→", "")) <= set("ABCDEFGH"))
            self.assertIn(d["start_offset_min"], (0, 10, 20, 30, 40))


class TestDistrictScope(unittest.TestCase):
    """district_scope: 행사 패키지는 기본으로 행사장과 같은 자치구의 골목만(정원이 모자랄 때만 이웃 구)."""

    @classmethod
    def setUpClass(cls):
        cls.ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": cls.ev["id"], "start": cls.ev["end"], "party_size": 2}
        cls.gu_of = {str(a["code"]): a.get("district") for a in data.alleys("jamsil")}
        cls.same = router.plan_packages(dict(cls.req), k=3)
        cls.any = router.plan_packages(dict(cls.req, district_scope="any"), k=3)

    def _gus(self, pkg):
        return {self.gu_of.get(str(s["alley_code"])) for s in pkg["stops"] if s.get("alley_code")}

    def test_event_default_is_same_gu(self):
        venue = data.place(self.ev["venue_code"]) or self.ev
        gu = router.anchor_district("jamsil", venue, self.ev)
        self.assertIsNotNone(gu)
        for p in self.same:
            m = p["meta"]
            self.assertEqual(m["district_scope"], "same_gu")
            self.assertEqual(m["district"], gu)
            self.assertFalse(m["district_fallback"])
            self.assertEqual(self._gus(p), {gu}, p["title"])          # 모든 골목이 행사장 자치구 안
            self.assertEqual(m["alley_districts"], [gu])
        for p in self.any:
            self.assertEqual(p["meta"]["district_scope"], "any")
            self.assertIsNone(p["meta"]["district"])
        daily = router.plan_packages({"area": "jamsil", "mode": "daily", "start": self.ev["end"]}, k=1)
        self.assertEqual(daily[0]["meta"]["district_scope"], "any")
        with self.assertRaises(ValueError):
            router.plan_packages(dict(self.req, district_scope="seoul"), k=1)

    def test_fallback_only_when_same_gu_runs_out(self):
        # 같은 구 후보를 모두 '이미 쓴' 것으로 보게 하면(정원 소진) 이웃 구 골목이 효용 감점을 받고 들어온다
        with mock.patch.object(router, "SCOPE_MIN_FREE_ALLEYS", 10 ** 6):
            pk = router.plan_packages(dict(self.req), k=3)
        self.assertTrue(all(p["meta"]["district_scope"] == "same_gu" for p in pk))
        for p in pk:
            out = {g for g in self._gus(p) if g != p["meta"]["district"]}
            self.assertEqual(bool(out), p["meta"]["district_fallback"], p["title"])
        # 같은 구에 골목이 하나도 없는 앵커: 이웃 구로만 짠다(빈 패키지가 아니다)
        with mock.patch.object(router, "anchor_district", lambda *a, **k: "없는구"):
            pk = router.plan_packages(dict(self.req), k=2)
        self.assertTrue(all(p["meta"]["district_fallback"] for p in pk))
        self.assertTrue(all(any(s.get("alley_code") for s in p["stops"]) for p in pk))


class TestSeatCapacity(unittest.TestCase):
    """골목 좌석 장부: 찬 골목은 피하고(같은 구 다음 골목 → 이웃 구), 모두 차면 sold_out_reason."""

    def test_full_alley_moves_on_then_sold_out(self):
        from engine import capacity
        ev = _event()
        req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "party_size": 2}
        first = router.plan_packages(dict(req), k=3)
        self.assertTrue(all(p["sold_out_reason"] is None for p in first))
        used = {str(s["alley_code"]) for p in first for s in p["stops"] if s.get("alley_code")}
        for p in first:
            for code, sc in p["meta"]["seat_capacity"].items():
                self.assertEqual(sc["free_seats"], int(capacity.free_seats(data.alley(code))))
        L = capacity.SeatLedger("jamsil")
        t0 = geo.parse_iso(ev["end"]) - timedelta(hours=1)
        for code in used:                                     # 처음 고른 골목을 행사 밤 내내 꽉 채운다
            L.book([(code, t0, t0 + timedelta(hours=8))], L.cap_seats(code))
        again = router.plan_packages(dict(req), k=3, ledger=L)
        got = {str(s["alley_code"]) for p in again for s in p["stops"] if s.get("alley_code")}
        self.assertTrue(got)
        self.assertFalse(got & used)                          # 찬 골목은 다시 팔지 않는다
        gu = first[0]["meta"]["district"]
        if gu:
            gu_of = {str(a["code"]): a.get("district") for a in data.alleys("jamsil")}
            for p in again:
                if not p["meta"]["district_fallback"]:
                    self.assertTrue(all(gu_of.get(c) == gu for c in
                                        {str(s["alley_code"]) for s in p["stops"] if s.get("alley_code")}))

        # 밤 영업 근거가 없는 골목은 어느 패키지에도 없고, 뺀 이유가 남는다
        for p in first + again:
            for s in p["stops"]:
                if s.get("alley_code"):
                    self.assertTrue(capacity.night_status(data.alley(str(s["alley_code"])))[0], s["alley_code"])
            for x in p["meta"]["excluded_alleys"]:
                self.assertTrue(x["reason"])
                self.assertFalse(any(str(s.get("alley_code")) == x["code"] for s in p["stops"]))

        class Zero(capacity.SeatLedger):
            def cap_seats(self, code):
                return 0.0
        none = router.plan_packages(dict(req), k=2, ledger=Zero("jamsil"))
        for p in none:
            self.assertTrue(p["sold_out_reason"])
            self.assertFalse(any(s.get("alley_code") for s in p["stops"]))


class TestModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")

    def test_daily_no_home_last_train(self):
        p = router.plan_packages({"area": "jamsil", "mode": "daily", "start": "2026-12-15T20:00:00+09:00",
                                  "duration_min": 180, "party_size": 2, "prefs": ["야경"], "home": None})
        self.assertTrue(p)
        for x in p:
            self.assertNotEqual(x["stops"][-1]["kind"], "home")
            self.assertFalse(x["ride_home"]["matched"])
            self.assertIn("last_train", x["ride_home"])
            self.assertTrue(any(s["kind"] == "alley" for s in x["stops"]))

    def test_running(self):
        p = router.plan_packages({"area": "jamsil", "mode": "running", "start": "2026-12-15T20:00:00+09:00",
                                  "duration_min": 150, "party_size": 2, "distance_km": 5, "plogging": True,
                                  "home": {"lat": 37.5385, "lng": 127.0823}, "gender": "F"}, k=2)
        self.assertEqual(len(p), 2)
        for x in p:
            kinds = [s["kind"] for s in x["stops"]]
            self.assertEqual(kinds[1], "run")
            self.assertIn("run", [lg["mode"] for lg in x["legs"]])
            names = [b["name"] for b in x["price"]["breakdown"]]
            self.assertIn("플로깅 반납 보상", names)
            self.assertNotEqual(x["stops"][2].get("poi_kind"), "bar")   # 술은 식사 뒤에만
            self.assertTrue(x["course"]["approximate"])

    def test_foreign_english(self):
        p = router.plan_packages({"area": "jamsil", "mode": "foreign", "start": "2026-12-15T20:00:00+09:00",
                                  "party_size": 2, "prefs": ["야경"], "lang": "en"}, k=2)
        for x in p:
            self.assertTrue(all(ord(ch) < 0x3130 or ch in "·→" for ch in x["title"]), x["title"])
            self.assertTrue(any("KRW" in e for e in x["explain"]))

    def test_bad_input(self):
        with self.assertRaises(KeyError):
            router.plan_packages({"area": "nowhere"})
        with self.assertRaises(KeyError):
            router.plan_packages({"area": "jamsil", "mode": "event", "event_id": "ev-nope"})


class TestRideProbability(unittest.TestCase):
    """ride_home.p_match·p_low·p_basis (#134): ml.ride_match 가 있을 때만 들어가고, 없거나 실패하면 생략."""

    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")
        ev = _event()
        cls.req = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"],
                   "duration_min": 180, "party_size": 2, "budget_per_person": 50000, "prefs": ["술"],
                   "home": {"lat": 37.5600, "lng": 126.8250}, "gender": "F", "lang": "ko"}

    def test_ride_probability_fields_added_when_ml_present(self):
        seen = []

        def fake(req):
            seen.append(req)
            return {"p_match": 0.31, "p_low": 0.2, "basis": "simulation", "model": "fake"}

        with mock.patch.object(router, "_RIDE_MATCH", [fake]):
            pk = router.plan_packages(self.req, k=2)
        self.assertTrue(seen)
        q = seen[0]
        self.assertEqual((q["area"], q["gender"], q["party_size"]), ("jamsil", "F", 2))
        self.assertEqual(q["home"], self.req["home"])
        self.assertGreaterEqual(q["n_buyers"], 10)
        self.assertGreater(q["end_window"], 0)
        for p in pk:
            r = p["ride_home"]
            self.assertEqual((r["p_match"], r["p_low"], r["p_basis"]), (0.31, 0.2, "simulation"))

    def test_ride_probability_omitted_when_ml_absent_or_failing_or_no_home(self):
        def boom(req):
            raise RuntimeError("x")

        for fn in (None, boom, lambda r: {"error": {"code": "internal", "message": "x"}}):
            with mock.patch.object(router, "_RIDE_MATCH", [fn]):
                for p in router.plan_packages(self.req, k=2):
                    self.assertFalse({"p_match", "p_low", "p_basis"} & set(p["ride_home"]))
        with mock.patch.object(router, "_RIDE_MATCH", [lambda r: {"p_match": 0.5, "p_low": 0.4, "basis": "simulation"}]):
            for p in router.plan_packages(dict(self.req, home=None), k=2):
                self.assertNotIn("p_match", p["ride_home"])   # 귀가지가 없으면 확률도 없다

    def test_ride_probability_real_model_if_available(self):
        try:
            import ml  # noqa: F401
            has = callable(getattr(ml, "ride_match", None))
        except Exception:
            has = False
        if not has:
            self.skipTest("ml.ride_match 없음")
        with mock.patch.object(router, "_RIDE_MATCH", []):
            pk = router.plan_packages(self.req, k=2)
        for p in pk:
            r = p["ride_home"]
            self.assertTrue(0.0 <= r["p_low"] <= r["p_match"] <= 1.0)
            self.assertEqual(r["p_basis"], "simulation")


if __name__ == "__main__":
    unittest.main()
