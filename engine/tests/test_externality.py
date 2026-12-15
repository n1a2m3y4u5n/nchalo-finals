"""O4 역혼잡통행료 할인: 유체 대기행렬 MEC, 표·견적, 예산 비교, hooks_h 가격 연결 함수."""
import copy
import time
import unittest

import numpy as np

from engine import externality as X
from engine import data, geo, hooks_h, router


_BUDGET: dict = {}


def _busy():
    """역에 줄이 서는 잠실 밤: 지금 데이터와 같은 캐시 행사 중 예산 비교가 있고 기존 시나리오 역 비용이 가장 큰 것,
    캐시가 지금 데이터와 다르면(fixture 모드) 가장 큰 저녁 행사.

    처리용량을 실측 최대 승차 이상(19,200명/시)으로 올리고 퇴장 분포를 실측 보정(E2)한 뒤에는 1.1만 명 밤(ev-002)에
    역 줄이 거의 없다 → 외부비용·피구 할인 검사는 줄이 서는 큰 밤에서 한다. 행사 id 를 고정하지 않는다."""
    cached = X._cache_doc().get("events") or {}
    evs = []
    for e in data.events("jamsil"):
        v = cached.get(e["id"])
        if v and v.get("budget") and v.get("end") == e["end"] and v.get("attendance") == e.get("expected_attendance"):
            evs.append((v["reference"]["baseline"]["social_cost_won"]["station"], e["id"]))
    if evs:
        return max(evs)[1]
    ev = [e for e in data.events("jamsil") if 19 <= geo.parse_iso(e["end"]).hour <= 22]
    return max(ev, key=lambda e: (e.get("expected_attendance") or 0, e["id"]))["id"]


def _budget(ev):
    b = X._event_doc("jamsil", ev).get("budget")
    if b is None:                                   # fixture 모드: 캐시 없음 → 한 번 계산
        if ev not in _BUDGET:
            _BUDGET[ev] = {k: v for k, v in X.budget_comparison("jamsil", ev).items() if k != "curves"}
        b = _BUDGET[ev]
    return b


def _peak_station_row(ev):
    # 운행 중인 슬롯만(막차 뒤 슬롯의 외부비용은 줄이 아니라 '끊긴 뒤 도착'의 이탈 비용이다)
    st = [r for r in X.externality_table("jamsil", ev, "baseline") if r["kind"] == "station" and r.get("capacity", 0) > 0]
    return max(st, key=lambda r: r["mec_won"])


def _toy(mu=10.0, M=60):
    """역 하나짜리 최소 모형(처리용량 mu 명/분, 평소 승차 0)."""
    m = X.Model.__new__(X.Model)
    m.M = M
    m.st_names = ["X"]
    m.st_rows = {"X": {"gross": np.full(M, mu), "bg": np.zeros(M), "station": None}}
    return m


class TestQueueMEC(unittest.TestCase):
    def test_marginal_matches_finite_difference(self):
        m = _toy()
        A = np.zeros(m.M)
        A[:10] = 20.0                                   # 10분 동안 200명, 처리 10명/분 → 19분에 줄이 빈다
        r = m._station_mec(A, 0)
        self.assertEqual(float(r["mec"][30]), 0.0)      # 줄 없을 때 0
        self.assertGreater(float(r["mec"][0]), 0.0)
        # 총비용 도함수 = 자기 몫 + 외부 몫 ≈ 유한차분
        for t in (0, 4, 9):
            d = 1e-3
            A2 = A.copy()
            A2[t] += d
            fd = (m._station_mec(A2, 0)["cost"] - r["cost"]) / d
            Q = r["Q"]
            own = X.V_WAIT * sum(1.0 + X.KAPPA_QUEUE * Q[k] / X.Q_DENSE for k in range(t, t + int(r["wait"][t])))
            self.assertAlmostEqual(fd, float(r["mec"][t]) + own, delta=0.02 * fd + 50)
        # 바쁜 구간에서는 일찍 온 사람이 더 많은 사람을 늦춘다
        self.assertGreater(float(r["mec"][0]), float(r["mec"][9]))

    def test_balking_bounds_mec(self):
        m = _toy(mu=5.0, M=200)
        A = np.zeros(m.M)
        A[:60] = 50.0                                   # 처리용량의 10배 → 30분 상한에서 이탈
        r = m._station_mec(A, 0)
        self.assertGreater(float(r["diverted"].sum()), 0.0)
        bound = X.V_WAIT * (2 * X.W_BALK) * (1 + 2 * X.KAPPA_QUEUE * float(r["Q"].max()) / X.Q_DENSE)
        self.assertLess(float(r["mec"].max()), bound)
        self.assertTrue(np.all(r["Q"] <= 5.0 * X.W_BALK + 1e-6))


class TestTable(unittest.TestCase):
    def test_schema_and_speed(self):
        ev = _busy()
        X._event_doc("jamsil", ev)                       # fixture 모드면 여기서 한 번 계산(캐시 읽기 속도만 잰다)
        t = time.time()
        rows = X.externality_table("jamsil", ev)
        self.assertLess(time.time() - t, 2.0)
        kinds = {r["kind"] for r in rows}
        self.assertTrue({"station", "anchor", "alley"} <= kinds)
        self.assertEqual({r["scenario"] for r in rows}, {"baseline", "nchalo"})
        for r in rows:
            self.assertGreaterEqual(r["mec_won"], 0)
            self.assertLessEqual(r["discount_won"], X.CAP_WON)
            self.assertEqual(r["discount_won"] % 100, 0)
        peak = _peak_station_row(ev)
        self.assertGreater(peak["queue_avg"], 0)          # 외부비용 최대 슬롯은 줄이 선 슬롯
        self.assertEqual(peak["discount_won"], 0)         # 피크 역에 가는 것은 할인 없음

    def test_reference_falls_with_nchalo(self):
        # 줄이 서는 밤: 역 줄 비용은 N차로에서 준다.
        # - 총 사회적 비용은 큰 밤에 골목 혼잡 비용 때문에 오히려 커질 수 있다(라우터에 골목 정원 제한이 없음, E2 §1-4 #4).
        # - 기본 동선 1명의 외부비용(E_ref)은 자료에 따라 오를 수도 있다: 동승이 안 된 구매자가 늦게 같은 행사장 역으로
        #   돌아오면 줄이 짧아져도 오래 간다(fixture ev-001 27,500 → 28,100원, 실데이터 ev-005 23,600 → 6,800원).
        ref = X._event_doc("jamsil", _busy())["reference"]
        self.assertLess(ref["nchalo"]["social_cost_won"]["station"], ref["baseline"]["social_cost_won"]["station"])
        self.assertGreater(ref["baseline"]["E_ref_won"], 0)


class TestDiscount(unittest.TestCase):
    def test_rule(self):
        ev = _busy()
        rows = [r for r in X.externality_table("jamsil", ev, "nchalo") if r["kind"] == "alley"]
        quotes = [X.pigouvian_discount("jamsil", ev, r["stop_ref"], r["slot_start"]) for r in rows]
        best = max(quotes, key=lambda q: (q["relief_won"], q["stop_ref"], q["slot_start"]))
        self.assertGreater(best["relief_won"], 0)                # 줄이 서는 밤에는 골목으로 빠지면 덜어 주는 몫이 있다
        code, slot = best["stop_ref"], best["slot_start"]
        q = X.pigouvian_discount("jamsil", ev, code, slot, list_price=20000)
        relief = max(0, q["reference_mec_won"] - q["mec_won"] - q["onward_mec_won"])
        self.assertEqual(q["relief_won"], X._r100(relief))
        self.assertEqual(q["discount_won"], min(q["cap_won"], X._r100(q["refund_rate"] * relief)))
        self.assertAlmostEqual(q["discount_rate"], q["discount_won"] / 20000, places=3)
        self.assertFalse(q["fallback"])
        hi = X.pigouvian_discount("jamsil", ev, code, slot, refund_rate=1e6)
        self.assertEqual(hi["discount_won"], X.CAP_WON)   # 상한

    def test_peak_station_gets_nothing_and_poi_maps_to_alley(self):
        ev = _busy()
        pk = _peak_station_row(ev)
        q = X.pigouvian_discount("jamsil", ev, pk["stop_ref"], pk["slot_start"])
        self.assertEqual(q["discount_won"], 0)
        u = X.pigouvian_discount("jamsil", "ev-002", "nowhere-123", "2026-12-12T21:20:00+09:00")
        self.assertTrue(u["fallback"])


class TestBudget(unittest.TestCase):
    def test_cached_budget_comparison(self):
        b = _budget(_busy())
        p = b["primary"]
        if not (p["heuristic"] and p["pigouvian"]) and                 b["heuristic_as_is"]["station_peak_15min"] > p["target_station_peak_15min"]:
            # 골목 좌석 정원 때문에 모두에게 보상을 줘도 목표에 닿지 않는 밤(fixture 합성 골목은 4.5만 명 행사를 못 받는다)
            self.skipTest("좌석 정원으로 목표 피크에 닿을 수 없는 행사(fixture)")
        self.assertTrue(p["heuristic"] and p["pigouvian"])
        for k in ("heuristic", "pigouvian", "flat"):
            if p.get(k):
                self.assertLessEqual(p[k]["station_peak_15min"], p["target_station_peak_15min"])
        # 현행 휴리스틱 그대로(α=1)는 과잉 분산: 사회적 비용이 기본 피구 설정보다 크다
        self.assertGreater(b["heuristic_as_is"]["social_cost_won"], b["pigouvian_default"]["social_cost_won"])
        self.assertGreater(b["heuristic_as_is"]["budget_won"], b["pigouvian_default"]["budget_won"])

    def test_quiet_night_pays_little(self):
        # 줄이 거의 없는 1.1만 명 밤(ev-002): 피구 할인은 덜어 줄 외부비용만큼만 → 휴리스틱(그대로)보다 훨씬 적다
        d = (X._cache_doc().get("events") or {}).get("ev-002")
        if not (d and d.get("budget")):
            self.skipTest("ev-002 예산 캐시 없음")
        b = d["budget"]
        self.assertLess(b["pigouvian_default"]["budget_won"], 0.1 * b["heuristic_as_is"]["budget_won"])

    def test_wta_and_decide(self):
        parties = [f"p{i}" for i in range(4000)]
        w = X._wta(parties, 7)
        self.assertEqual(w, X._wta(parties, 7))           # 결정적
        zero = sum(1 for v in w.values() if v == 0) / len(w)
        self.assertAlmostEqual(zero, 0.04, delta=0.015)
        acc = sum(1 for v in w.values() if v <= 4600) / len(w)
        self.assertAlmostEqual(acc, 0.65, delta=0.03)      # 고베 보정
        d = X._decide(np.array([5000.0, 0.0, 100.0]), ["a", "a", "b"], {"a": 2000.0, "b": 200.0})
        self.assertEqual(d, {"a": True, "b": False})


class TestPricingHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-002", "start": "2026-12-12T21:00:00+09:00",
               "duration_min": 180, "party_size": 2, "budget_per_person": 50000, "prefs": [],
               "home": {"lat": 37.55, "lng": 127.15}, "gender": "F"}
        cls.pkgs = router.plan_packages(req, k=2)

    def test_apply_pigouvian_replace_and_add(self):
        for p in self.pkgs:
            orig = copy.deepcopy(p)
            q = hooks_h.apply_pigouvian(p)
            self.assertEqual(p, orig)                       # 원본 불변
            pg = q["pigouvian"]
            self.assertFalse(pg["fallback"])
            self.assertLessEqual(pg["discount_won"], X.CAP_WON)
            got = sum((s.get("item") or {}).get("pigouvian_won", 0) for s in q["stops"])
            self.assertEqual(got, pg["discount_won"])
            br = q["price"]["breakdown"]
            self.assertEqual(q["price"]["package_total"], sum(b["package"] for b in br))
            self.assertEqual(len(br), len(p["price"]["breakdown"]))
            a = hooks_h.apply_pigouvian(p, mode="add")
            self.assertLessEqual(a["price"]["package_total"], p["price"]["package_total"])

    def test_non_event_fallback_and_dynamic_drop_in(self):
        p = copy.deepcopy(self.pkgs[0])
        p["mode"] = "daily"
        q = hooks_h.apply_pigouvian(p)
        self.assertTrue(q["pigouvian"]["fallback"])
        self.assertEqual(q["price"], p["price"])
        from engine import pricing
        self.assertEqual(hooks_h.pigouvian_dynamic_discount(0.4, 60), pricing.dynamic_discount(0.4, 60))
        r = hooks_h.pigouvian_dynamic_discount(0.4, 60, area="jamsil", event_id="ev-002", stop_ref="3120221",
                                               slot_start="2026-12-12T21:30:00+09:00", list_price=20000)
        self.assertTrue(0.0 <= r <= 0.5)

    def test_traced_simulate_matches_simulate(self):
        from engine import simulate
        tr = hooks_h.traced_simulate("jamsil", "ev-002", n_users=150, seed=11)
        plain = simulate.simulate("jamsil", "ev-002", n_users=150, seed=11)
        self.assertEqual(tr["result"]["nchalo"]["station_peak_15min"], plain["nchalo"]["station_peak_15min"])
        self.assertEqual(len(tr["baseline_agents"]), len(tr["nchalo_agents"]))
        self.assertIs(simulate._metrics.__name__, "_metrics")      # 감시 래퍼가 풀렸다
        self.assertTrue(all(r["buyers"][0]["id"].startswith("a") for r in tr["dispatch"]))


if __name__ == "__main__":
    unittest.main()
