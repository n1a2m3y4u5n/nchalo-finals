"""시뮬레이션, 러닝 코스, 플로깅 인증·쓰레기 지도, 자연어 파서, 모델 목록."""
import io
import unittest
from datetime import timedelta
from unittest import mock

from engine import capacity, data, exitwave, geo, homeplan, hooks_h, nlp, plogging, registry, running, simulate


def _ev():
    return sorted(data.events("jamsil"), key=lambda e: -e["expected_attendance"])[0]


class TestSimulate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev = _ev()
        # 배정 동작(분산·동승) 검사라 골목 좌석 정원은 끈다(정원 효과는 test_seat_capacity_never_oversold).
        # fixture 의 가장 큰 행사(4.5만 명)는 근처 합성 골목 좌석보다 구매자가 많아 대부분 돌려보내진다.
        cls.r = simulate.simulate("jamsil", cls.ev["id"], n_users=500, seed=7, seat_capacity=False)

    def test_nchalo_beats_baseline(self):
        b, n = self.r["baseline"], self.r["nchalo"]
        self.assertLess(n["anchor_peak"], b["anchor_peak"])
        self.assertLess(n["station_peak_15min"], b["station_peak_15min"])
        self.assertLess(n["alley_gini"], b["alley_gini"])
        self.assertGreater(len(n["alley_visits"]), len(b["alley_visits"]))
        self.assertEqual(b["ride_match_rate"], 0.0)
        self.assertGreater(n["ride_match_rate"], 0.05)
        self.assertGreater(n["avg_saving_won"], 0)
        self.assertLess(self.r["delta"]["anchor_peak"], 0)

    def test_metrics_shape_and_determinism(self):
        for m in (self.r["baseline"], self.r["nchalo"]):
            for k in ("anchor_peak", "station_peak_15min", "alley_visits", "alley_gini", "ride_match_rate",
                      "avg_saving_won", "timeline"):
                self.assertIn(k, m)
            ts = [geo.parse_iso(x["t"]) for x in m["timeline"]]
            self.assertTrue(all(geo.minutes_between(a, b) == 5 for a, b in zip(ts, ts[1:])))
        again = simulate.simulate("jamsil", self.ev["id"], n_users=500, seed=7, seat_capacity=False)
        self.assertEqual(again["delta"], self.r["delta"])

    def test_adoption_zero_equals_baseline(self):
        r = simulate.simulate("jamsil", self.ev["id"], n_users=200, seed=3, adoption=0.0)
        self.assertEqual(r["nchalo"]["anchor_peak"], r["baseline"]["anchor_peak"])
        self.assertEqual(r["nchalo"]["ride_match_rate"], 0.0)


def _evening_ev():
    """막차 전에 끝나는 저녁 행사 중 가장 큰 것(실제 문화행사 목록이 바뀌어도 고를 수 있게 조건으로 고른다)."""
    evs = [e for e in data.events("jamsil") if 19 <= geo.parse_iso(e["end"]).hour <= 22]
    return max(evs, key=lambda e: (e.get("expected_attendance") or 0, e["id"])) if evs else _ev()


def _rel_min(t_end, agents, station):
    return sorted(geo.minutes_between(t_end, a["station_t"]) for a in agents
                  if a.get("station") == station and a.get("station_t") is not None)


def _peak_share(xs, w=15.0):
    j = 0
    best = 0
    for i in range(len(xs)):
        while xs[j] < xs[i] - w:
            j += 1
        best = max(best, i - j + 1)
    return best / len(xs)


class TestSimulateCalibrationAndLastTrain(unittest.TestCase):
    """E2 검증 반영: 실측 보정 퇴장 분포(기본), 순응률, 동승 미성사 구매자의 막차 가드레일."""

    @classmethod
    def setUpClass(cls):
        cls.ev = _evening_ev()
        cls.t_end = geo.parse_iso(cls.ev["end"])
        cls.tr = hooks_h.traced_simulate("jamsil", cls.ev["id"], n_users=3000, seed=2, adoption=0.3)
        cls.r = cls.tr["result"]

    def test_fitted_exit_profile_matches_observed(self):
        st = self.r["params"]["venue_station"]
        # 기본값은 행사 종류로: 공연·축제 → fitted-concert(E2 §8), 스포츠·모름 → fitted-2023-25
        self.assertEqual(self.r["params"]["calibration"], simulate.default_calibration(self.ev))
        self.assertEqual(simulate.default_calibration({"kind": "concert"}), "fitted-concert")
        self.assertEqual(simulate.default_calibration({"kind": "festival"}), "fitted-concert")
        self.assertEqual(simulate.default_calibration({"kind": "sports"}), "fitted-2023-25")
        self.assertEqual(simulate.default_calibration({}), "fitted-2023-25")
        con = hooks_h.traced_simulate("jamsil", self.ev["id"], n_users=3000, seed=2, adoption=0.0,
                                      calibration="fitted-concert")
        cs = _rel_min(self.t_end, con["baseline_agents"], st)
        self.assertTrue(0.33 <= _peak_share(cs) <= 0.46, _peak_share(cs))            # 공연형 38.8%
        early_c = sum(1 for x in cs if x < 0) / len(cs)
        self.assertTrue(0.02 <= early_c <= 0.07, early_c)                             # 종료 전 4.3%
        base = hooks_h.traced_simulate("jamsil", self.ev["id"], n_users=3000, seed=2, adoption=0.0,
                                       calibration="fitted-2023-25")
        xs = _rel_min(self.t_end, base["baseline_agents"], st)
        self.assertGreater(len(xs), 1000)
        self.assertTrue(0.30 <= _peak_share(xs) <= 0.42, _peak_share(xs))            # 야구 실측 맞춤 36%
        early = sum(1 for x in xs if x < 0) / len(xs)
        self.assertTrue(0.06 <= early <= 0.12, early)                                 # 종료 전 퇴장 9%
        leg = hooks_h.traced_simulate("jamsil", self.ev["id"], n_users=3000, seed=2, adoption=0.0,
                                      calibration="legacy")
        ys = _rel_min(self.t_end, leg["baseline_agents"], st)
        self.assertGreaterEqual(_peak_share(ys), 0.75)                                # 이전 엔진: 83%
        self.assertEqual(sum(1 for y in ys if y < 0), 0)
        with self.assertRaises(ValueError):
            simulate.simulate("jamsil", self.ev["id"], n_users=50, calibration="nope")

    def test_compliance(self):
        p, n, b = self.r["params"], self.r["nchalo"], self.r["baseline"]
        self.assertEqual(p["compliance"], simulate.DEFAULT_COMPLIANCE)
        self.assertTrue(0.6 <= p["compliance_realized"] <= 0.9, p["compliance_realized"])
        self.assertGreater(n["n_buyers"], n["n_adopters"])
        self.assertGreater(n["n_adopters"], 0)
        base = {a["id"]: a for a in self.tr["baseline_agents"]}
        skip = [a for a in self.tr["nchalo_agents"] if a.get("complied") is False]
        self.assertTrue(skip)
        for a in skip:                                   # 사고도 따르지 않은 일행 = 기존과 같은 행동
            self.assertEqual((a["anchor"], a["station_t"], a["station"]),
                             (base[a["id"]]["anchor"], base[a["id"]]["station_t"], base[a["id"]]["station"]))
            self.assertFalse(a.get("adopter"))
        r0 = simulate.simulate("jamsil", self.ev["id"], n_users=600, seed=3, adoption=0.3, compliance=0.0)
        self.assertEqual(r0["nchalo"]["n_adopters"], 0)
        self.assertEqual(r0["nchalo"]["station_peak_15min"], r0["baseline"]["station_peak_15min"])
        hi = simulate.simulate("jamsil", self.ev["id"], n_users=600, seed=3, adoption=0.3, compliance=1.0)
        lo = simulate.simulate("jamsil", self.ev["id"], n_users=600, seed=3, adoption=0.3,
                               compliance=simulate.COMPLIANCE_LOW_KOBE)
        self.assertLess(hi["delta"]["station_peak_15min"], lo["delta"]["station_peak_15min"])

    def test_unmatched_buyers_board_before_last_train(self):
        self.assertTrue(self.r["params"]["last_train_guard"])
        n = self.r["nchalo"]
        self.assertEqual(n["after_last_train_share"], 0.0)
        homes = {b["id"]: b["home"] for rec in self.tr["dispatch"] for b in rec["buyers"]}
        st_by = {s["name"]: s for s in data.subway("jamsil", margin_km=1.0)}
        um = [a for a in self.tr["nchalo_agents"] if a.get("adopter") and not a.get("matched")]
        self.assertTrue(um)
        for a in um:                                     # 독립 확인: 그 역·집 방향 막차보다 먼저 승차
            self.assertIsNotNone(a["station_t"], a["id"])
            st = st_by[a["station"]]
            deps, _ = homeplan.station_departures(st, self.t_end)
            h = homes[a["id"]]
            lt = min(t for _, t in homeplan._home_dirs(st, deps, (h["lat"], h["lng"])))
            self.assertLessEqual(a["station_t"], lt, a["id"])
            for (_, s0, s1) in a["alley_stays"]:
                self.assertLessEqual(s1, a["station_t"])
        self.assertEqual(n["n_retimed_last_train"], sum(1 for a in um if a.get("retimed")))

    def test_late_event_is_counted_not_hidden(self):
        # 막차 이후(00:30)에 끝나는 행사: 가드레일이 불가능 → 막차 이후 승차로 센다(숨기지 않음)
        orig = data.event
        end = self.t_end.replace(hour=0, minute=30) + timedelta(days=1)
        late = dict(self.ev, start=geo.iso(end - timedelta(hours=3)), end=geo.iso(end))
        with mock.patch.object(data, "event", lambda i: late if i == self.ev["id"] else orig(i)):
            r = simulate.simulate("jamsil", self.ev["id"], n_users=600, seed=1, adoption=0.3)
        self.assertFalse(r["params"]["last_train_guard"])
        self.assertGreater(r["nchalo"]["after_last_train_share"], 0.5)

    def test_district_scope(self):
        p = self.r["params"]
        self.assertEqual(p["district_scope"], "same_gu")                  # 행사 기본
        gu_of = {str(a["code"]): a.get("district") for a in data.alleys("jamsil")}
        pk = [rec["pkg"] for rec in self.tr["dispatch"]]
        self.assertTrue(any(not x["meta"]["district_fallback"] for x in pk))
        for x in pk:                                   # 이웃 구는 같은 구 좌석이 모자란(fallback) 패키지에만
            if not x["meta"]["district_fallback"]:
                self.assertTrue(all(gu_of.get(str(s_["alley_code"])) == p["district"]
                                    for s_ in x["stops"] if s_.get("alley_code")), x["title"])
        self.assertIn(p["district"], self.r["nchalo"]["alley_visits_by_district"])
        r = simulate.simulate("jamsil", self.ev["id"], n_users=400, seed=2, adoption=0.3, district_scope="any")
        self.assertEqual(r["params"]["district_scope"], "any")

    def test_seat_capacity_never_oversold(self):
        # 좌석 정원을 작게 잡으면(빈 좌석 2%) 정원을 넘는 구매자는 돌려보내고(기존 행동), 어느 골목·슬롯도 넘지 않는다
        from unittest import mock as _m
        with _m.patch.object(capacity, "FREE_SEAT_SHARE", 0.02):
            tr = hooks_h.traced_simulate("jamsil", self.ev["id"], n_users=2000, seed=4, adoption=0.3)
        r = tr["result"]
        n, sc = r["nchalo"], r["params"]["seat_capacity"]
        self.assertTrue(sc["enforced"])
        self.assertGreater(n["turned_away_share"], 0.0)
        self.assertLessEqual(max(sc["peak_load"].values(), default=0.0), 1.0 + 1e-6)
        base = {a["id"]: a for a in tr["baseline_agents"]}
        away = [a for a in tr["nchalo_agents"] if a.get("turned_away")]
        self.assertEqual(len(away), n["n_turned_away"])
        for a in away:
            self.assertFalse(a.get("adopter"))
            self.assertEqual((a["anchor"], a["station_t"], a["alley_stays"]),
                             (base[a["id"]]["anchor"], base[a["id"]]["station_t"], base[a["id"]]["alley_stays"]))
        # 실제 체류(따른 구매자)로 다시 세어도 정원 안
        scale = r["params"]["scale_people_per_agent"]
        with _m.patch.object(capacity, "FREE_SEAT_SHARE", 0.02):
            L = capacity.SeatLedger("jamsil")
            for a in tr["nchalo_agents"]:
                if a.get("adopter"):
                    L.book(a["alley_stays"], scale)
            self.assertLessEqual(max(L.peak_load().values(), default=0.0), 1.0 + 0.02)
        vis = n["adopter_alley_visits"]                                   # E1 가중치: 따른 구매자 골목 방문
        self.assertEqual(sum(vis.values()), sum(len(a["alley_stays"]) for a in tr["nchalo_agents"] if a.get("adopter")))
        self.assertTrue(n["night_ticket_won"] is None or n["night_ticket_won"] > 0)
        self.assertTrue(0.0 <= n["night_ticket_coverage"] <= 1.0)
        self.assertTrue(all(capacity.night_status(data.alley(c))[0] for c in vis))   # 밤에 닫힌 골목으로 보내지 않음
        off = simulate.simulate("jamsil", self.ev["id"], n_users=600, seed=4, adoption=0.3, seat_capacity=False)
        self.assertFalse(off["params"]["seat_capacity"]["enforced"])
        self.assertEqual(off["nchalo"]["n_turned_away"], 0)

    def test_headline_tracks_adoption_times_compliance(self):
        # E2: 역 15분 피크 감소 ≈ 채택률 × 순응률 (몬테카를로 −2.2% @3%, −19% @30%; 엔진엔 골목 정원 제한이 없어 a·c 쪽)
        # (E2 값은 골목 정원 제한 없이 a·c 로 읽은 것 → 같은 조건(seat_capacity=False)으로 비교)
        r = simulate.simulate("jamsil", self.ev["id"], n_users=5000, seed=1, adoption=0.3, seat_capacity=False)
        self.assertTrue(-0.30 <= r["delta"]["station_peak_15min_pct"] <= -0.15, r["delta"]["station_peak_15min_pct"])
        on = simulate.simulate("jamsil", self.ev["id"], n_users=5000, seed=1, adoption=0.3)
        # 정원을 지키면 효과는 같거나 작다(돌려보낸 구매자는 기존처럼 역으로 간다)
        self.assertLessEqual(on["delta"]["station_peak_15min_pct"], 0.0)
        self.assertGreaterEqual(on["delta"]["station_peak_15min_pct"], r["delta"]["station_peak_15min_pct"] - 0.02)
        if on["nchalo"]["turned_away_share"] == 0:
            self.assertAlmostEqual(on["delta"]["station_peak_15min_pct"], r["delta"]["station_peak_15min_pct"], delta=0.02)


class TestCapacityAndQueueAvoid(unittest.TestCase):
    def test_night_evidence(self):
        # 밤 영업 근거: 21~24시 외식 매출이 하한 미만이면 후보에서 빠지고 좌석 0, 점포 수만 많아도 소용없다
        shut = {"night_stores": 20, "bar_stores": 0, "food_sales_total": 1.3e8, "food_night_sales_share": 0.0}
        ok, why = capacity.night_status(shut)
        self.assertFalse(ok)
        self.assertIn("21~24시", why)
        self.assertEqual(capacity.free_seats(shut), 0.0)
        live = {"night_stores": 100, "bar_stores": 10, "food_sales_total": 1e10, "food_night_sales_share": 0.13}
        self.assertTrue(capacity.night_status(live)[0])
        self.assertAlmostEqual(capacity.night_open_stores(live), 10 + 90 * 0.13 / capacity.FOOD_NIGHT_SHARE_FULL)
        full = dict(live, food_night_sales_share=0.4)
        self.assertAlmostEqual(capacity.night_open_stores(full), 100)                # 상한: 전체 외식 점포
        fb = {"night_stores": 30, "sales_21_24": 5e7, "night_sales_share": 0.26}      # 외식 자료 없음 → 전체 업종
        self.assertTrue(capacity.night_status(fb)[0])
        self.assertIn("전체 업종", capacity.night_evidence(fb)[2])
        self.assertTrue(capacity.night_status({})[0])                                 # 근거 자료 자체가 없으면 거르지 않음

    def test_ledger(self):
        a = next(x for x in data.alleys("jamsil") if capacity.night_status(x)[0] and capacity.free_seats(x) > 0)
        self.assertAlmostEqual(capacity.free_seats(a), capacity.night_open_stores(a) * capacity.SEATS_PER_STORE
                               * capacity.PARTNER_SHARE * capacity.FREE_SEAT_SHARE)
        t = geo.parse_iso("2026-12-12T21:20:00+09:00")
        ov = capacity._overlaps(t, t + timedelta(minutes=50))
        self.assertEqual([round(m) for _, m in ov], [10, 15, 15, 10])
        L = capacity.SeatLedger("jamsil")
        cap = L.cap_seats(a["code"])
        st = [(a["code"], t, t + timedelta(minutes=45))]
        self.assertTrue(L.try_book(st, cap))                     # 꽉 채우면
        self.assertFalse(L.fits(st, 1))                          # 한 명도 더 못 앉는다
        self.assertAlmostEqual(L.peak_load()[str(a["code"])], 1.0, places=6)
        self.assertTrue(L.fits([(a["code"], t + timedelta(minutes=60), t + timedelta(minutes=90))], cap))

    def test_avoid_congested_venue_station(self):
        t = geo.parse_iso("2026-12-12T22:00:00+09:00")
        win = {"station": "A", "start": t - timedelta(minutes=10), "end": t + timedelta(minutes=40)}
        A = {"station": "A", "walk_min": 5.0, "leave_by": t + timedelta(minutes=90)}
        B = {"station": "B", "walk_min": 12.0, "leave_by": t + timedelta(minutes=60)}
        r = homeplan._avoid_queue([A, B], A, t, win)
        self.assertEqual((r["station"], r["avoided"]), ("B", "A"))          # 걸어갈 수 있는 다른 역
        r = homeplan._avoid_queue([A], A, t, win)
        self.assertEqual(r["station"], "A")
        self.assertEqual(r["depart"], win["end"] - timedelta(minutes=5))   # 줄이 빠진 뒤 출발
        self.assertLessEqual(r["depart"], A["leave_by"])
        tight = dict(A, leave_by=t + timedelta(minutes=10))
        r = homeplan._avoid_queue([tight], tight, t, win)
        self.assertTrue(r["queue"])                                         # 막차 보장 우선
        self.assertEqual(r["depart"], t)
        late = homeplan._avoid_queue([A, B], A, t + timedelta(minutes=60), win)
        self.assertEqual(late["station"], "A")                              # 줄 구간 밖이면 그대로

    def test_queue_window_and_per_line_capacity(self):
        st = next(s for s in data.subway() if s["name"] == "올림픽공원")
        t = geo.parse_iso("2026-12-12T21:30:00+09:00")
        per = {l: exitwave.line_capacity_per_min(l, t) for l in st["lines"]}
        self.assertAlmostEqual(exitwave.station_capacity_per_min(st, t), per["9"] / 0.72, places=6)  # 9호선이 먼저 막힘
        self.assertLess(exitwave.station_capacity_per_min(st, t), sum(per.values()))
        t0 = t - timedelta(minutes=10)
        cap = exitwave.capacity_profile(st, t0, 120)["net"]
        arr = [0.0] * 120
        for i in range(10, 25):
            arr[i] = cap[i] * 4                                             # 15분 동안 처리용량의 4배
        w = homeplan.queue_window(st, arr, t0)
        self.assertIsNotNone(w)
        self.assertEqual(w["station"], "올림픽공원")
        self.assertLess(w["start"], w["end"])
        self.assertIsNone(homeplan.queue_window(st, [c * 0.5 for c in cap], t0))


class TestRunning(unittest.TestCase):
    def test_course(self):
        p = data.places("jamsil")
        lake = next((x for x in p if "호수" in x["name"]), p[0])
        c = running.run_course("jamsil", {"lat": lake["lat"], "lng": lake["lng"]}, 5.0, True,
                               "2026-12-15T20:00:00+09:00")
        self.assertTrue(c["approximate"])
        self.assertGreater(len(c["line"]), 5)
        self.assertTrue(3.75 <= c["distance_km"] <= 6.25, c["distance_km"])
        self.assertTrue(0 <= c["lit_ratio"] <= 1)
        self.assertTrue(0 <= c["safety_score"] <= 100)
        self.assertTrue(c["drop_points"])
        self.assertTrue(all(d["reward_won"] == 3000 for d in c["drop_points"]))
        self.assertTrue(any("소규모" in n for n in c["notes"]))
        for k in ("bins_near", "toilets", "water"):
            self.assertIsInstance(c[k], list)
        c2 = running.run_course("jamsil", {"lat": lake["lat"], "lng": lake["lng"]}, 5.0, False)
        self.assertTrue(all(d["reward_won"] == 0 for d in c2["drop_points"]))


def _png(fill=True, size=400, shade=40):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (size, size), (235, 235, 230))
    if fill:
        d = ImageDraw.Draw(im)
        d.rectangle([size * 0.15, size * 0.12, size * 0.85, size * 0.9], fill=(shade, 90 + shade, 60))
        for i in range(0, size, 23):
            d.line([(size * 0.2, i), (size * 0.8, (i * 7) % size)], fill=(200, shade, 30), width=3)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


class TestPlogging(unittest.TestCase):
    def setUp(self):
        plogging.reset_cache()

    def test_accept_then_duplicate(self):
        now = "2026-12-15T21:00:00+09:00"
        img = _png(shade=40)
        r = plogging.verify(img, {"ts": "2026-12-15T20:30:00+09:00", "now": now, "bag_qr": "QR-1"})
        self.assertTrue(r["accepted"], r["reasons"])
        self.assertEqual(r["reward_won"], 3000)
        self.assertGreaterEqual(r["fill_ratio"], 0.35)
        self.assertEqual(r["model"], "heuristic-v0")
        r2 = plogging.verify(img, {"ts": "2026-12-15T20:40:00+09:00", "now": now, "bag_qr": "QR-2"})
        self.assertFalse(r2["accepted"])
        self.assertEqual(r2["reward_won"], 0)

    def test_rejections(self):
        now = "2026-12-15T21:00:00+09:00"
        self.assertFalse(plogging.verify(_png(fill=False), {"now": now})["accepted"])          # 빈 봉투
        self.assertFalse(plogging.verify(_png(size=100, shade=90), {"now": now})["accepted"])  # 너무 작음
        old = plogging.verify(_png(shade=120), {"ts": "2026-12-15T17:00:00+09:00", "now": now})
        self.assertFalse(old["accepted"])                                                     # 2시간 초과
        self.assertFalse(plogging.verify(b"not an image", {})["accepted"])
        ok = plogging.verify(_png(shade=10), {"now": now, "bag_qr": "QR-9"})
        self.assertTrue(ok["accepted"])
        reuse = plogging.verify(_png(shade=200), {"now": now, "bag_qr": "QR-9"})
        self.assertFalse(reuse["accepted"])                                                   # QR 1회용

    def test_location_check(self):
        p = data.places("jamsil")[0]
        c = running.run_course("jamsil", {"lat": p["lat"], "lng": p["lng"]}, 3.0, True)
        lat, lng = c["line"][3]
        near = plogging.verify(_png(shade=60), {"course_id": c["course_id"], "lat": lat, "lng": lng})
        self.assertTrue(near["accepted"], near["reasons"])
        far = plogging.verify(_png(shade=150), {"course_id": c["course_id"], "lat": lat + 0.05, "lng": lng})
        self.assertFalse(far["accepted"])

    def test_hotspots(self):
        h = plogging.trash_hotspots("jamsil")
        self.assertTrue(h)
        self.assertTrue(all(0 <= x["risk"] <= 1 and x["why"] for x in h))
        self.assertEqual([x["risk"] for x in h], sorted((x["risk"] for x in h), reverse=True))


class TestNLP(unittest.TestCase):
    NOW = {"now": "2026-12-01T12:00:00+09:00"}

    def test_concert_example(self):
        r = nlp.parse_request("잠실 콘서트 끝나고 둘이서 3시간 1인 5만원 마곡 귀가", self.NOW)
        self.assertEqual(r["area"], "jamsil")
        self.assertEqual(r["mode"], "event")
        self.assertIsNotNone(r["event_id"])
        self.assertEqual(data.event(r["event_id"])["kind"], "concert")
        self.assertEqual(r["party_size"], 2)
        self.assertEqual(r["duration_min"], 180)
        self.assertEqual(r["budget_per_person"], 50000)
        self.assertEqual(r["home"]["name"], "마곡")
        self.assertAlmostEqual(r["home"]["lng"], 126.825, places=2)
        self.assertEqual(r["start"], data.event(r["event_id"])["end"])

    def test_running_example(self):
        r = nlp.parse_request("석촌호수에서 5km 플로깅 러닝", self.NOW)
        self.assertEqual(r["mode"], "running")
        self.assertEqual(r["area"], "jamsil")
        self.assertEqual(r["distance_km"], 5.0)
        self.assertTrue(r["plogging"])
        self.assertIn("호수", r["start_point"]["name"])

    def test_other_patterns(self):
        r = nlp.parse_request("여자 셋이 홍대에서 밤 9시부터 두 시간 반, 인당 3만 원, 조용한 카페랑 디저트, 집은 성수",
                              self.NOW)
        self.assertEqual((r["area"], r["party_size"], r["duration_min"], r["budget_per_person"], r["gender"]),
                         ("mapo", 3, 150, 30000, "F"))
        self.assertEqual(set(r["prefs"]), {"조용", "카페", "디저트"})
        self.assertEqual(r["home"]["name"], "성수")
        self.assertTrue(r["start"].startswith("2026-12-01T21:00"))
        r = nlp.parse_request("연남동 노포에서 술 한잔, 둘이 총 10만원, 강서구로 귀가", self.NOW)
        self.assertEqual(r["budget_per_person"], 50000)
        self.assertIn("노포", r["prefs"])
        self.assertIn("술", r["prefs"])
        r = nlp.parse_request("Night view in Yeouido for 2 people, 40,000 KRW per person", self.NOW)
        self.assertEqual((r["area"], r["mode"], r["lang"], r["budget_per_person"]), ("yeouido", "foreign", "en", 40000))

    def test_home_destination_not_event_area(self):
        for text in ("마곡 귀가", "마곡까지 막차 타고 갈래요", "마곡으로 갈래요", "마곡 가는 막차 알려줘"):
            r = nlp.parse_request(text, {"area": "yeouido", **self.NOW})
            self.assertEqual(r["home"]["name"], "마곡", text)
            self.assertNotIn("area", r["parsed"]["matched"], text)
            self.assertEqual(r["parsed"]["area_source"], "default")
        r = nlp.parse_request("여의도 불꽃 끝나고 마곡까지 막차 타고 갈래요", self.NOW)
        self.assertEqual((r["area"], r["home"]["name"]), ("yeouido", "마곡"))
        r = nlp.parse_request("I live in Gangnam, night view in Yeouido", self.NOW)
        self.assertEqual(r["home_name"], "강남구")

    def test_eval_set_no_regression(self):
        from engine import nlp_eval
        self.assertGreaterEqual(nlp_eval.run()["case_accuracy"], 0.61)

    def test_router_accepts_parsed(self):
        from engine import router
        r = nlp.parse_request("잠실 콘서트 끝나고 둘이서 3시간 1인 5만원 마곡 귀가", self.NOW)
        p = router.plan_packages(r, k=1)
        self.assertEqual(p[0]["mode"], "event")


class TestRegistry(unittest.TestCase):
    def test_models(self):
        ms = registry.models()
        self.assertGreaterEqual(len(ms), 10)
        for m in ms:
            for k in ("id", "name", "purpose", "type", "status", "inputs"):
                self.assertIn(k, m)
            self.assertIn(m["status"], ("implemented", "heuristic", "planned"))
        self.assertIn("planned", {m["status"] for m in ms})
        by = {m["id"]: m for m in ms}
        self.assertEqual(len(by), len(ms))             # id 중복 없음
        for mid in ("ml-predict", "ml-prefer", "ml-ride-match", "ml-exit-total"):
            self.assertTrue(by[mid]["wired"], mid)
            self.assertTrue(by[mid]["wired_at"], mid)
        self.assertFalse(by["ml-correct"]["wired"])  # 학습됐지만 어느 경로에서도 부르지 않는다
        for mid in ("realtime-reorder", "station-demand-gbm"):
            self.assertEqual(by[mid]["status"], "planned")
            self.assertFalse(by[mid]["wired"])
            self.assertIsNone(by[mid]["module"])


if __name__ == "__main__":
    unittest.main()
