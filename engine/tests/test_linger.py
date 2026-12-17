"""O1·O2 linger: 합성 시계열(심은 행사·알려진 ELI)과 실제 data/linger.json 스모크 테스트."""
import datetime as dt
import json
import math
import unittest

import numpy as np

from engine import data, linger as L

YEAR = 2025
DATES = [dt.date(YEAR, 1, 1) + dt.timedelta(days=i) for i in range(365)]
WD_FACTOR = np.array([1.0, 1.02, 1.0, 1.05, 1.15, 0.9, 0.75])
MONTH_FACTOR = {m: f for m, f in zip(range(1, 13), [0.8, 0.85, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.1, 1.0, 0.95, 0.9])}


def _normal(level, rng, sigma=0.06):
    """요일 × 월 곱셈형 계절성 + 로그정규 잡음."""
    g = L.day_groups(DATES)
    base = np.array([level * WD_FACTOR[k] * MONTH_FACTOR[d.month] for k, d in zip(g, DATES)])
    return base, base * np.exp(rng.normal(0, sigma, len(DATES)))


def _event_idx(rng, n=30, weekend_share=0.6):
    g = L.day_groups(DATES)
    wk = np.where(g >= 4)[0]
    wd = np.where(g < 4)[0]
    k = int(round(n * weekend_share))
    return np.sort(np.concatenate([rng.choice(wk, k, replace=False), rng.choice(wd, n - k, replace=False)]))


class TestAlgorithms(unittest.TestCase):
    def test_day_groups_holiday_is_sunday(self):
        g = L.day_groups([dt.date(2025, 8, 15), dt.date(2025, 8, 14), dt.date(2025, 8, 17)])
        self.assertEqual(list(g), [6, 3, 6])     # 광복절(금) → 일요일 묶음

    def test_median_polish_recovers_effects(self):
        g = L.day_groups(DATES)
        m = np.array([d.month for d in DATES])
        v = 5.0 + np.log(WD_FACTOR)[g] + np.log([MONTH_FACTOR[x] for x in m])
        mu, w, mo = L.median_polish(v, g, m, np.ones(len(v), bool))
        fit = mu + w[g] + mo[m]
        self.assertLess(np.max(np.abs(fit - v)), 1e-6)

    def test_event_posterior_monotone(self):
        rng = np.random.default_rng(0)
        z = np.concatenate([rng.normal(0, 1, 330), rng.uniform(5, 30, 35)])
        p, mix = L.event_posterior(z)
        grid = np.linspace(-3, 30, 200)
        order = np.argsort(z)
        self.assertTrue(np.all(np.diff(p[order][z[order] > 0.5]) >= -1e-9))   # z>0.5 구간 단조
        self.assertLess(p[np.argmin(np.abs(z))], 0.01)
        self.assertGreater(float(p[np.argmax(z)]), 0.99)
        self.assertTrue(mix["em"])
        self.assertTrue(2.0 <= mix["z_at_p50"] <= 4.5, mix)
        self.assertEqual(len(grid), 200)

    def test_detect_injected_events(self):
        rng = np.random.default_rng(1)
        _, y = _normal(400, rng)
        ev = _event_idx(rng, 30)
        y[ev] *= rng.uniform(3, 20, len(ev))
        det = L.detect(y, DATES)
        found = set(np.where(det["flag"])[0])
        self.assertTrue(set(ev) <= found, f"놓친 행사 {sorted(set(ev) - found)}")
        self.assertLessEqual(len(found - set(ev)), 3)

    def test_detect_tracks_weekday_month_seasonality(self):
        rng = np.random.default_rng(2)
        true, y = _normal(2000, rng, sigma=0.04)
        det = L.detect(y, DATES)
        rel = np.abs(np.log(det["baseline"] / true))
        self.assertLess(float(np.median(rel)), 0.04)
        self.assertLessEqual(int(det["flag"].sum()), 3)     # 계절성만 있는 해에는 행사가 거의 없다

    def test_detect_event_dense_saturdays(self):
        """KSPO돔처럼 토요일 밤 70%가 공연이어도 공연이 기준선에 흡수되지 않는다."""
        rng = np.random.default_rng(3)
        true, y = _normal(250, rng)
        sat = np.array([i for i, d in enumerate(DATES) if d.weekday() == 5 and not L.is_holiday(d)])
        ev = np.sort(rng.choice(sat, int(0.7 * len(sat)), replace=False))
        y[ev] *= rng.uniform(4, 12, len(ev))
        det = L.detect(y, DATES)
        recall = det["flag"][ev].mean()
        self.assertGreaterEqual(recall, 0.95)
        normal_sat = np.setdiff1d(sat, ev)
        self.assertLess(float(np.median(np.abs(np.log(det["baseline"][normal_sat] / true[normal_sat])))), 0.15)

    def test_season_rule_for_league_venue(self):
        """야구장처럼 3~10월 화~일 밤 85%가 경기: 시즌 규칙(요일·월)으로 빼도, 규칙 없이 하위 분위수 시작만으로도 잡는다."""
        rng = np.random.default_rng(4)
        true, y = _normal(350, rng)
        g = L.day_groups(DATES)
        cand = np.array([i for i, d in enumerate(DATES) if 3 <= d.month <= 10 and g[i] in (1, 2, 3, 4, 5, 6)])
        ev = np.sort(rng.choice(cand, int(0.85 * len(cand)), replace=False))
        y[ev] *= rng.uniform(10, 35, len(ev))
        season = L.VENUES[0]["season_exclude"]
        det = L.detect(y, DATES, season_exclude=season)
        self.assertGreaterEqual(det["flag"][ev].mean(), 0.97)
        self.assertLessEqual(int(det["flag"].sum()) - int(det["flag"][ev].sum()), 4)
        self.assertGreaterEqual(L.detect(y, DATES)["flag"][ev].mean(), 0.97)   # 달력 규칙 없이도
        # 중앙값 시작(옛 방식)은 경기가 기준선에 흡수되어 대부분 놓친다
        fb = L.fit_baseline(y, DATES, low_start=False)
        p, _ = L.event_posterior(fb["z"])
        self.assertLess((p >= 0.5)[ev].mean(), 0.5)

    def _venue_world(self, rho_a, rho_b, seed=5):
        rng = np.random.default_rng(seed)
        _, venue = _normal(300, rng)
        ev = _event_idx(rng, 40)
        E = rng.uniform(3000, 9000, len(ev))
        venue[ev] += E
        _, ctrl_a = _normal(2000, rng, sigma=0.05)
        _, ctrl_b = _normal(1000, rng, sigma=0.05)
        late_a = ctrl_a * 0.3 * np.exp(rng.normal(0, 0.05, 365))
        late_b = ctrl_b * 0.4 * np.exp(rng.normal(0, 0.05, 365))
        late_a[ev] += rho_a * E
        late_b[ev] += rho_b * E
        res = L.venue_night_analysis(DATES, {"V(1)": venue}, {"A(1)": late_a, "B(1)": late_b}, "V(1)",
                                     nb_control={"A(1)": ctrl_a, "B(1)": ctrl_b}, B=200, seed=1)
        return res, ev, E

    def test_eli_recovers_known_linger(self):
        res, ev, E = self._venue_world(0.02, 0.01)      # 참 ELI = 0.03
        self.assertEqual(set(res["idx"]), set(ev) - {i for i in ev if L.is_special_night(DATES[i])})
        out = L.pooled_eli(res["nb_excess"], res["venue_excess"], rep_nb=res["rep_nb"], rep_venue=res["rep_venue"])
        self.assertAlmostEqual(out["eli"], 0.03, delta=0.005)
        lo, hi = out["ci"]
        self.assertTrue(lo <= out["eli"] <= hi)
        self.assertTrue(lo <= 0.03 <= hi, out)
        a = res["by_station"]["A(1)"].sum() / res["venue_excess"].sum()
        self.assertAlmostEqual(a, 0.02, delta=0.004)

    def test_eli_zero_without_linger(self):
        res, _, _ = self._venue_world(0.0, 0.0, seed=6)
        out = L.pooled_eli(res["nb_excess"], res["venue_excess"], rep_nb=res["rep_nb"], rep_venue=res["rep_venue"])
        self.assertLess(abs(out["eli"]), 0.004)
        self.assertTrue(out["ci"][0] <= 0 <= out["ci"][1], out)

    def test_eli_counts_second_line_at_venue(self):
        """v2 원리: 행사장 퇴장이 두 노선(2호선·9호선)으로 나뉘면 한 노선만 센 v1 ELI는 과대, 둘 다 세면 참값."""
        rng = np.random.default_rng(8)
        _, a = _normal(300, rng)
        _, b = _normal(150, rng)
        ev = _event_idx(rng, 40)
        E = rng.uniform(4000, 9000, len(ev))
        a[ev] += 0.3 * E                                  # 2호선 30%
        b[ev] += 0.7 * E                                  # 9호선 70% (올림픽공원처럼)
        _, ctrl = _normal(2000, rng, sigma=0.05)
        late = ctrl * 0.3 * np.exp(rng.normal(0, 0.05, 365))
        late[ev] += 0.01 * E                              # 참 ELI = 0.01 (전체 퇴장 대비)
        nb, ctl = {"N(1)": late}, {"N(1)": ctrl}
        v1 = L.venue_night_analysis(DATES, {"A(2)": a}, nb, "A(2)", nb_control=ctl)
        v2 = L.venue_night_analysis(DATES, {"A(2)": a, "B(9)": b}, nb, "A(2)", nb_control=ctl)
        self.assertTrue(np.array_equal(v1["idx"], v2["idx"]))        # 같은 행사 밤(대표 역 감지)
        e1 = L.ratio(v1["nb_excess"], v1["venue_excess"])
        e2 = L.ratio(v2["nb_excess"], v2["venue_excess"])
        self.assertAlmostEqual(e2, 0.01, delta=0.002)
        self.assertAlmostEqual(e1, 0.01 / 0.3, delta=0.006)           # 9호선을 빼면 3배 이상 과대
        share9 = v2["by_station"]["B(9)"].sum() / v2["venue_excess"].sum()
        self.assertAlmostEqual(share9, 0.7, delta=0.03)

    def test_station_sets_v1_v2(self):
        jam = next(v for v in L.VENUES if v["code"] == "POI109")
        kspo = next(v for v in L.VENUES if v["code"] == "POI127")
        yeo = next(v for v in L.VENUES if v["code"] == "POI105")
        self.assertIn(("9호선", "종합운동장"), L.station_sets(jam, 2)[0])
        self.assertNotIn(("9호선", "종합운동장"), L.station_sets(jam, 1)[0])
        self.assertTrue({("9호선", "올림픽공원"), ("9호선", "한성백제")} <= set(L.station_sets(kspo, 2)[0]))
        self.assertEqual(L.station_sets(kspo, 1)[0], kspo["v1_venue_stations"])
        self.assertEqual(L.station_sets(jam, 2)[1], jam["neighbours"])                     # 헤드라인 인근 역은 그대로
        self.assertIn(("9호선", "송파나루"), L.station_sets(jam, 2, line9_neighbours=True)[1])
        self.assertEqual(L.station_sets(yeo, 1), L.station_sets(yeo, 2))                   # 여의도 9호선은 1단계: 자료 없음
        self.assertTrue(yeo["missing"])
        for v in L.VENUES:
            self.assertEqual(L.station_label(*v["primary"]), L.station_label(*L.station_sets(v, 1)[0][0]))
            self.assertIn(v["primary"], L.station_sets(v, 2)[0])
        self.assertEqual(L.station_label("9호선", "한성백제"), "한성백제(9)")

    def test_return_boarding_ratio_and_power(self):
        """귀가 승차 비율 RR = 18~25시 승차 ÷ 15~21시 하차. 하차가 너무 적은 밤은 nan, 필요 밤 수는 E2 공식."""
        rr = L.return_boarding_ratio([800, 300, 10], [1000, 600, 20])
        self.assertAlmostEqual(rr[0], 0.8)
        self.assertAlmostEqual(rr[1], 0.5)
        self.assertTrue(np.isnan(rr[2]))                                  # 하차 20명 < 50명
        rng = np.random.default_rng(9)
        x = 0.78 * np.exp(rng.normal(0, 0.062, 4000))
        st = L.rr_stats(np.concatenate([x, [np.nan, -1.0]]))
        self.assertEqual(st["n"], 4000)                                   # nan·음수는 버린다
        self.assertAlmostEqual(st["sd_log"], 0.062, delta=0.003)
        self.assertAlmostEqual(st["median"], 0.78, delta=0.01)
        self.assertTrue(20 <= st["nights_per_arm"] <= 27, st)             # σ 0.062, −5% → 군당 23밤 (E2 §4-3)
        mask = np.zeros(4002, bool)
        mask[:2] = True
        self.assertEqual(L.rr_stats(np.concatenate([x, [np.nan, 1.0]]), mask)["n"], 2)

    def test_station_sets_ext(self):
        jam = next(v for v in L.VENUES if v["code"] == "POI109")
        _, nb = L.station_sets(jam, 2, ext=True)
        self.assertEqual(nb[:3], jam["neighbours"])                       # v2 인근 역 + 확산 골목 쪽 역
        self.assertIn(("2호선", "삼성(무역센터)"), nb)
        self.assertIn(("9호선", "봉은사"), nb)
        self.assertEqual(L.station_label("2호선", "삼성(무역센터)"), "삼성(2)")
        self.assertEqual(L.station_sets(jam, 2)[1], jam["neighbours"])    # 헤드라인 v2 는 그대로
        other = next(v for v in L.VENUES if v["code"] == "POI106")
        self.assertEqual(L.station_sets(other, 2, ext=True), L.station_sets(other, 2))

    def test_pooled_eli_ratio_of_sums_and_subsets(self):
        nb = np.array([10.0, 20.0, 30.0, 40.0])
        ve = np.array([1000.0, 1000.0, 1000.0, 1000.0])
        out = L.pooled_eli(nb, ve, B=500, seed=3)
        self.assertAlmostEqual(out["eli"], 0.025)
        self.assertEqual(out["n_nights"], 4)
        sub = L.pooled_eli(nb, ve, mask=np.array([True, True, False, False]), B=500)
        self.assertAlmostEqual(sub["eli"], 0.015)

    def test_features_use_only_past_years(self):
        codes = [v["code"] for v in L.VENUES]
        d = dt.date(2025, 7, 16)                        # 수요일
        aligned = d - dt.timedelta(days=364)            # 2024-07-17, 같은 수요일
        flags = {2024: {aligned}}
        f, meta = L.features_for("POI109", d, flags, codes)
        self.assertEqual(meta["lag_year"], 2024)
        self.assertEqual(f["ly_same"], 1.0)
        self.assertEqual(f["v_POI109"], 1.0)
        self.assertEqual(f["season_POI109"], 1.0)
        f2, _ = L.features_for("POI109", d, {2024: set(), 2025: {d}}, codes)
        self.assertEqual(f2["ly_same"], 0.0)            # 같은 해 감지는 annual 특징에 안 들어간다

    def test_logit_predict(self):
        model = {"features": ["a", "b"], "mean": [0.0, 1.0], "scale": [1.0, 2.0], "coef": [1.0, -2.0], "intercept": 0.5}
        p, contrib = L.logit_predict(model, {"a": 1.0, "b": 3.0})
        self.assertAlmostEqual(p, 1 / (1 + math.exp(-(0.5 + 1.0 - 2.0))))
        self.assertEqual([c[0] for c in contrib], ["a", "b"])


@unittest.skipUnless(data.path_of("linger") is not None and data.source_of("linger") == "data",
                     "data/linger.json 없음 (python -P pipeline/build_linger.py)")
class TestRealLinger(unittest.TestCase):
    def test_file_size_and_schema(self):
        p = data.path_of("linger")
        self.assertLess(p.stat().st_size, 3_000_000)
        s = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(set(s["venues"]), {v["code"] for v in L.VENUES})
        for v in s["venues"].values():
            self.assertTrue(v["eli"] and v["nights"] and v["daily"])

    def test_eli_headline(self):
        for code in ("POI109", "POI106", "POI127", "POI105"):
            e = L.eli(code)
            self.assertFalse(e["fallback"])
            self.assertEqual(e["period_type"], "all")
            self.assertIn("OA-12921", e["data_sources"])
            lo, hi = e["ci"]
            self.assertTrue(lo <= e["eli"] <= hi, e)
            self.assertTrue(-0.05 < e["eli"] < 0.2, e)
        j = L.eli("POI109")
        self.assertGreater(j["n_nights"], 300)
        self.assertGreater(j["ci"][0], 0.0)              # 잠실 체류는 0보다 크다
        self.assertLess(j["eli"], 0.1)                    # 그래도 대부분은 바로 귀가

    def test_eli_periods(self):
        self.assertEqual(L.eli("POI109", 2025)["period"], "2025")
        self.assertEqual(L.eli("jamsil-sports", "07")["period_type"], "month")
        self.assertEqual(L.eli("POI109", "토")["period"], "sat")
        self.assertEqual(L.eli("POI109", "season")["period"], "season")
        c = L.eli("POI109", "2025-05-01..2025-06-30")
        self.assertFalse(c["precomputed"])
        self.assertGreater(c["n_nights"], 20)
        with self.assertRaises(ValueError):
            L.eli("POI109", "nonsense-period")
        with self.assertRaises(KeyError):
            L.eli("POI999")

    def test_eli_table(self):
        rows = L.eli_table()
        self.assertEqual({r["venue_code"] for r in rows}, {"POI109", "POI106", "POI127", "POI105"})
        types = {r["period_type"] for r in rows}
        self.assertTrue({"all", "year", "month", "weekday", "year_month", "season"} <= types)
        self.assertTrue(all(r["period_type"] == "month" for r in L.eli_table("month")))

    def test_detected_events(self):
        ev = L.detected_events("POI109", 2025)
        self.assertGreater(len(ev), 100)
        self.assertEqual([e["date"] for e in ev], sorted(e["date"] for e in ev))
        for k in ("date", "weekday", "z", "p_event", "venue_excess", "neighbour_excess", "lift"):
            self.assertIn(k, ev[0])
        self.assertTrue(all(e["p_event"] >= 0.5 for e in ev))
        wc = {e["date"] for e in L.detected_events("worldcup", 2025)}
        self.assertIn("2025-07-31", wc)                  # F 근거 ①④: 2025-07-31 월드컵경기장역 77배
        self.assertIn("2025-09-27", {e["date"] for e in L.detected_events("POI105", 2025)})   # 불꽃축제
        self.assertEqual(len(L.detected_events("POI109")), sum(len(L.detected_events("POI109", y)) for y in (2023, 2024, 2025)))

    def test_event_probability(self):
        summer = L.event_probability("POI109", "2026-07-15")      # 시즌 수요일
        winter = L.event_probability("POI109", "2026-01-13")      # 비시즌 화요일
        self.assertGreater(summer["probability"], winter["probability"])
        self.assertGreater(summer["probability"], 0.5)
        for k in ("probability", "level", "model", "drivers", "observed", "lag_year"):
            self.assertIn(k, summer)
        self.assertEqual(summer["lag_year"], 2025)
        self.assertIsNone(summer["observed"])
        obs = L.event_probability("worldcup", "2025-07-31T20:00:00+09:00")
        self.assertTrue(obs["observed"]["detected"])
        self.assertTrue(0.0 <= obs["probability"] <= 1.0)
        dec = L.event_probability("POI127", dt.date(2026, 12, 5))   # events.json 샘플 공연일(토)
        self.assertIn(dec["level"], ("낮음", "보통", "높음"))

    def test_annual_forecast_serves_baseline_when_logit_loses(self):
        """2025 검증에서 연간 로지스틱이 기준선보다 나쁘면(AUC 낮고 Brier 높음) 연간 예측은 기준선(#104-5)."""
        v = L.model_card()["forecaster"]["validation"]["annual"]
        lg = next(m for k, m in v.items() if k.startswith("logit"))
        bl = v["baseline_weekday_season_freq_2024"]
        from unittest import mock
        with mock.patch.object(L, "_hier_forecast", return_value=None):   # 계층 모델(#274)이 없을 때의 경로
            p = L.event_probability("POI109", "2026-07-15")      # 7일 밖 = 연간
        self.assertEqual(p["horizon"], "annual")
        if bl["auc"] >= lg["auc"] and bl["brier"] <= lg["brier"]:
            self.assertEqual(p["model"], L.BASELINE_ID)
            self.assertEqual(p["served_model"]["name"], "baseline")
            self.assertIn("probability_logit_reference", p)
            self.assertEqual(L.model_card()["forecaster"]["served"]["annual"], L.BASELINE_ID)
        self.assertIn("AUC", p["served_model"]["note"])

    def test_detector_use_note(self):
        d = L.model_card()["detector"]
        self.assertIn("사전 운영", d["use_note"])
        self.assertIn("당일 판정용", d["use_note"])

    def test_venue_report_and_json_serialisable(self):
        r = L.venue_report("POI109", 2025)
        self.assertEqual(r["eli"]["period"], "2025")
        self.assertEqual(len(r["eli_by_month"]), 12)
        self.assertTrue(r["events"])
        r["events"][0]["date"] = "mutated"
        self.assertNotEqual(L.detected_events("POI109", 2025)[0]["date"], "mutated")   # 캐시 보호
        json.dumps({"table": L.eli_table(), "model": L.model_card(), "report": r,
                    "p": L.event_probability("POI106", "2026-12-05")}, ensure_ascii=False)

    def test_v2_line9_and_v1_comparison(self):
        """ELI v2: 9호선 2·3단계(OA-22441)를 행사장 역에 더하고 v1 수치를 같이 보관한다."""
        s = json.loads(data.path_of("linger").read_text(encoding="utf-8"))
        self.assertEqual(s["version"], 2)
        jam, kspo, wc, yeo = (s["venues"][c] for c in ("POI109", "POI127", "POI106", "POI105"))
        self.assertIn("종합운동장(9)", jam["venue_stations"])
        self.assertNotIn("종합운동장(9)", jam["v1_venue_stations"])
        self.assertTrue({"올림픽공원(9)", "한성백제(9)"} <= set(kspo["venue_stations"]))
        self.assertEqual(jam["missing_stations"], [])
        self.assertTrue(yeo["missing_stations"])                       # 여의도(9)·샛강: 1단계라 여전히 없음
        self.assertIsNone(jam["coverage"])                             # 직접 세므로 월별 보정 없음
        self.assertIsNotNone(yeo["coverage"])
        for v in (jam, kspo, wc, yeo):
            cmp_ = v["comparison"]
            a1 = next(r for r in v["eli_v1"] if r["period_type"] == "all")
            a2 = next(r for r in v["eli"] if r["period_type"] == "all")
            self.assertEqual(a1["n_nights"], a2["n_nights"])           # 같은 행사 밤
            self.assertEqual(cmp_["v1"]["eli"], a1["eli"])
            self.assertEqual(cmp_["v2"]["eli"], a2["eli"])
            self.assertGreaterEqual(a2["venue_excess"], a1["venue_excess"] * 0.99)   # 9호선은 퇴장을 더할 뿐
            lo, hi = cmp_["delta"]["ci"]
            self.assertTrue(lo <= cmp_["delta"]["eli"] <= hi, cmp_)
        self.assertEqual(wc["comparison"]["delta"]["eli"], 0.0)       # 9호선 역이 없는 행사장은 그대로
        # 올림픽공원: KSPO돔 퇴장의 절반 이상이 9호선(올림픽공원·한성백제)
        self.assertGreater(kspo["comparison"]["line9_share_of_venue_excess"], 0.5)
        self.assertLess(kspo["comparison"]["v2"]["eli"], kspo["comparison"]["v1"]["eli"])
        self.assertLess(kspo["comparison"]["delta"]["ci"][1], 0)       # 감소는 구간상으로도 0보다 작다
        self.assertIn("line9_neighbours", jam["comparison"])
        n0 = kspo["nights"][0]
        self.assertTrue({"올림픽공원(9)", "한성백제(9)"} <= set(n0["venue_excess_by_station"]))

    def test_eli_api_v2_fields(self):
        e = L.eli("POI127")
        self.assertEqual(e["version"], 2)
        self.assertIn("OA-22441", e["data_sources"])
        self.assertIn("올림픽공원(9)", e["stations"]["venue"])
        self.assertIsNotNone(e["v1"])
        self.assertGreater(e["v1"]["eli"], e["eli"])
        self.assertIsNone(e["coverage_adjusted"])
        self.assertIsNotNone(L.eli("POI105")["coverage_adjusted"])
        self.assertEqual(L.eli("POI109", 2025)["v1"]["n_nights"], L.eli("POI109", 2025)["n_nights"])
        vs = {v["code"]: v for v in L.venues()}
        self.assertIn("종합운동장(9)", vs["POI109"]["venue_stations"])
        self.assertEqual(vs["POI109"]["v1_venue_stations"], ["종합운동장(2)"])
        self.assertEqual(L.model_card()["id"], "linger-eli-v2")

    def test_eli_ext_jamsil(self):
        """eli_ext(잠실새내·잠실 + 삼성(2)·봉은사(9)): v2 헤드라인은 그대로, 추가 필드로만 나온다."""
        s = json.loads(data.path_of("linger").read_text(encoding="utf-8"))
        jam = s["venues"]["POI109"]
        if not jam.get("eli_ext_meta"):
            self.skipTest("linger.json 에 eli_ext 없음 (python -P pipeline/build_linger.py)")
        meta = jam["eli_ext_meta"]
        self.assertEqual(meta["added_stations"], ["삼성(2)", "봉은사(9)"])
        a2 = next(r for r in jam["eli"] if r["period_type"] == "all")
        ax = next(r for r in jam["eli_ext"] if r["period_type"] == "all")
        self.assertEqual(ax["n_nights"], a2["n_nights"])                  # 같은 행사 밤
        self.assertEqual(meta["v2_eli"], a2["eli"])
        self.assertEqual(jam["comparison"]["v2"]["eli"], a2["eli"])       # v2 헤드라인 불변
        self.assertTrue(ax["ci"][0] <= ax["eli"] <= ax["ci"][1])
        lo, hi = meta["delta_vs_v2"]["ci"]
        self.assertTrue(lo <= meta["delta_vs_v2"]["eli"] <= hi)
        self.assertIn("placebo_eli", meta["placebo"])
        self.assertTrue({"삼성(2)", "봉은사(9)"} <= set(ax["by_station"]))
        e = L.eli_ext("POI109")
        self.assertEqual(e["eli"], ax["eli"])
        self.assertEqual(e["v2_eli"], L.eli("POI109")["eli"])
        self.assertIsNone(L.eli_ext("POI106"))                             # 다른 행사장은 없음
        rows = L.eli_table("year")
        jam_rows = [r for r in rows if r["venue_code"] == "POI109"]
        self.assertTrue(jam_rows and all("eli_ext" in r and "eli_ext_ci" in r for r in jam_rows))
        self.assertFalse(any("eli_ext" in r for r in rows if r["venue_code"] != "POI109"))
        rep = L.venue_report("POI109", 2025)
        self.assertEqual(rep["eli_ext"]["period"], "2025")
        self.assertEqual(len(rep["eli_ext_by_year"]), 3)
        self.assertEqual(rep["eli"]["eli"], L.eli("POI109", 2025)["eli"])

    def test_eli_dest(self):
        """eli_dest: 인근 역 = 엔진 확산 골목의 귀가 승차 역(derive_dest_stations.py). v2 헤드라인은 그대로."""
        s = json.loads(data.path_of("linger").read_text(encoding="utf-8"))
        jam = s["venues"]["POI109"]
        if not jam.get("eli_dest_meta"):
            self.skipTest("linger.json 에 eli_dest 없음 (derive_dest_stations.py → build_linger.py)")
        meta = jam["eli_dest_meta"]
        own = set(jam["venue_stations"])
        self.assertTrue(meta["neighbour_stations"])
        self.assertFalse(own & set(meta["neighbour_stations"]))            # 행사장 역은 분모라 뺀다
        self.assertGreater(meta["share_covered"], 0.9)                      # 잠실: 엔진 귀가 역 가중의 90% 이상
        self.assertLessEqual(sum(w for w in meta["station_weights"].values() if w), 1.0 + 1e-6)
        a2 = next(r for r in jam["eli"] if r["period_type"] == "all")
        ad = next(r for r in jam["eli_dest"] if r["period_type"] == "all")
        self.assertEqual(ad["n_nights"], a2["n_nights"])
        self.assertEqual(meta["v2_eli"], a2["eli"])
        self.assertTrue(ad["ci"][0] <= ad["eli"] <= ad["ci"][1])
        sd = meta["per_night_sd"]["sd"]
        for k, d in (("+1pp", 0.01), ("+2pp", 0.02), ("+3pp", 0.03)):     # 2·(z+z)²·σ²/δ²
            self.assertEqual(meta["nights_per_arm"]["sd"][k], math.ceil(2 * L.Z_POWER ** 2 * sd * sd / (d * d)))
        self.assertGreater(meta["nights_per_arm"]["sd"]["+1pp"], meta["nights_per_arm"]["sd"]["+3pp"])
        self.assertIn("placebo_eli", meta["placebo"])
        self.assertEqual(meta["period"], "2023-01-01..2025-12-31")
        e = L.eli_dest("POI109")
        self.assertEqual(e["eli"], ad["eli"])
        self.assertEqual(e["neighbour_stations"], meta["neighbour_stations"])
        self.assertEqual(L.eli("POI109")["eli"], a2["eli"])
        rows = [r for r in L.eli_table("year") if r["venue_code"] == "POI109"]
        self.assertTrue(rows and all("eli_dest" in r and "eli_dest_ci" in r for r in rows))
        rep = L.venue_report("POI109", 2025)
        self.assertEqual(rep["eli_dest"]["period"], "2025")
        self.assertEqual(len(rep["eli_dest_by_year"]), 3)
        json.dumps(rep, ensure_ascii=False)

    def test_return_boarding_real(self):
        """귀가 승차 비율 RR: 행사장별 요약, 층별 밤 사이 변동, 밤별 값(detected_events 의 rr)."""
        rb = L.return_boarding("POI109")
        if rb is None:
            self.skipTest("linger.json 에 return_boarding 없음")
        st = rb["strata"]
        self.assertEqual(rb["stations"]["primary"], "종합운동장(2)")
        for k in ("event_all", "event_tue_fri_apr_sep", "event_weekend_holiday", "non_event_control"):
            self.assertIn(k, st)
            self.assertGreater(st[k]["primary"]["n"], 50)
        # 행사 밤은 도착 대비 귀가 승차가 많다(무행사 밤 대비), 평일 시즌 밤은 변동이 가장 작다
        self.assertGreater(st["event_all"]["primary"]["median"], st["non_event_control"]["primary"]["median"])
        self.assertLess(st["event_tue_fri_apr_sep"]["primary"]["sd_log"], st["event_all"]["primary"]["sd_log"])
        self.assertLess(st["event_tue_fri_apr_sep"]["primary"]["nights_per_arm"], 100)
        self.assertTrue(0.4 < st["event_tue_fri_apr_sep"]["primary"]["median"] < 1.2)
        ev = L.detected_events("POI109", 2025)
        self.assertTrue(all("rr" in e for e in ev))
        self.assertTrue(any(e["rr"] and e["rr"]["primary"] for e in ev))
        for code in ("POI106", "POI127", "POI105"):
            self.assertIn("event_all", L.return_boarding(code)["strata"])
        self.assertIn("올림픽공원(9)", L.return_boarding("POI127")["stations"]["venue_all"])
        self.assertIsNotNone(L.venue_report("POI127")["return_boarding"])

    def test_stadium_calendar_check(self):
        """감지 밤 ↔ 서울시 체육시설 공연행사 일정(OA-15497) 대조: 원본이 있으면 재현율이 높아야 한다."""
        chk = L.model_card()["detector"].get("stadium_calendar_check") or {}
        if not chk.get("available"):
            self.skipTest("OA-15497 원본 없음")
        self.assertGreater(chk["summary"]["calendar_nights"], 300)
        self.assertGreater(chk["summary"]["recall"], 0.7)
        self.assertGreater(chk["recall_by_type"]["잠실야구장·프로경기"]["recall"], 0.85)

    def test_model_card(self):
        mc = L.model_card()
        self.assertFalse(mc["fallback"])
        v = mc["forecaster"]["validation"]["annual"]
        best = mc["forecaster"]["selection"]["annual"]["best_logistic"]
        self.assertGreater(v[best]["auc"], 0.75)
        self.assertIsNotNone(v[best]["precision"])
        self.assertIsNotNone(v[best]["recall"])
        self.assertIn("agreement_with_F", mc["detector"])
        self.assertEqual(len(mc["eli"]["headline"]), 4)
        self.assertTrue(any("9호선" in x for x in mc["limitations"]))


if __name__ == "__main__":
    unittest.main()
