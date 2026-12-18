"""막차 가드레일·귀가 계획(J02): 토요일 vs 평일, 동승 확정 vs 미확정, 늦은 귀가 선택, 반딧불이버스 안내."""
import unittest
from datetime import timedelta

from engine import alley_score, data, geo, homeplan, nlp, router

MAGOK = {"lat": 37.5600, "lng": 126.8250, "name": "마곡"}


def _event(weekend: bool):
    """해당 요일(주말/평일)의 저녁 행사. 큰 행사(5,000명 이상)를 먼저, 없으면 아무 저녁 행사."""
    evs = [e for e in sorted(data.events("jamsil"), key=lambda e: (e["start"], e["id"]))
           if homeplan.is_weekend_service(geo.parse_iso(e["end"])) == weekend and geo.parse_iso(e["end"]).hour >= 19]
    big = [e for e in evs if (e.get("expected_attendance") or 0) >= 5000]
    if big or evs:
        return (big or evs)[0]
    raise unittest.SkipTest("해당 요일 행사 없음")


def _req(ev, **kw):
    r = {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "duration_min": 180,
         "party_size": 2, "budget_per_person": 50000, "prefs": [], "home": MAGOK, "gender": None, "lang": "ko"}
    r.update(kw)
    return r


def _last_depart(p):
    return geo.parse_iso([s for s in p["stops"] if s["kind"] != "home"][-1]["depart"])


class TestLastTrainData(unittest.TestCase):
    def test_weekend_earlier_than_weekday(self):
        p = data.place(_event(True)["venue_code"])
        sat = homeplan.last_ride("jamsil", p, None, "2026-12-12T21:00:00+09:00")    # 토
        tue = homeplan.last_ride("jamsil", p, None, "2026-12-15T21:00:00+09:00")    # 화
        self.assertEqual(sat["schedule"], "weekend")
        self.assertEqual(tue["schedule"], "weekday")
        gap = geo.minutes_between(sat["last_train"] - timedelta(days=-3), tue["last_train"])
        self.assertGreaterEqual(gap, 30)          # 주말 막차가 평일보다 30분 이상 이르다
        self.assertGreaterEqual(geo.minutes_between(sat["leave_by"], sat["last_train"]), homeplan.BUFFER_MIN)
        far = homeplan.last_ride("jamsil", p, MAGOK, "2026-12-12T21:00:00+09:00")
        self.assertLessEqual(far["leave_by"], sat["leave_by"])     # 먼 집은 환승 여유만큼 더 이르다
        self.assertTrue(homeplan.is_weekend_service(geo.parse_iso("2026-12-13T00:30:00+09:00")))   # 토요일 밤
        self.assertFalse(homeplan.is_weekend_service(geo.parse_iso("2026-12-12T00:30:00+09:00")))  # 금요일 밤
        self.assertTrue(homeplan.is_weekend_service(geo.parse_iso("2026-12-25T21:00:00+09:00")))   # 성탄절

    def test_bandi_note(self):
        self.assertIn("지나지 않아요", homeplan.bandi_note("jamsil"))
        self.assertIn("홍대입구", homeplan.bandi_note("mapo"))


class TestGuardrail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        alley_score.scored_alleys("jamsil")

    def _check_guarded(self, pk, latest_hhmm, has_home=True):
        for p in pk:
            hp = p["home_plan"]
            self.assertIn(hp["mode"], ("subway", "taxi_share"), p["title"])
            self.assertFalse(p["after_last_train"])
            lb = geo.parse_iso(hp["leave_by"])
            lt = geo.parse_iso(hp["detail"]["last_train_iso"])
            self.assertGreaterEqual(geo.minutes_between(lb, lt), homeplan.BUFFER_MIN)
            if hp["mode"] == "subway":
                self.assertLessEqual(_last_depart(p), lb)
                self.assertTrue(any("막차 가드레일" in e for e in p["explain"]))
                if has_home:
                    self.assertEqual(p["stops"][-1]["kind"], "home")
                    self.assertEqual(p["legs"][-1]["mode"], "subway")
            ref = lb.replace(hour=int(latest_hhmm[:2]), minute=int(latest_hhmm[3:]))
            if ref.hour < 12 and lb.hour >= 12:
                ref += timedelta(days=1)
            self.assertLessEqual(lb, ref)
            self.assertTrue(any("반딧불이버스" in e for e in p["explain"]))

    def test_saturday_unmatched_ends_before_last_train(self):
        # 회귀(J02): 토요일 잠실 공연 2인·성별 미상(동승 미확정) → 모든 패키지가 막차 30분 전 역 도착, 출발 ≤ 23:30
        ev = _event(True)
        pk = router.plan_packages(_req(ev), k=3)
        self.assertEqual(len(pk), 3)
        for p in pk:
            self.assertEqual(p["home_plan"]["schedule"], "주말·공휴일")
        self._check_guarded(pk, "23:30")
        nohome = router.plan_packages(_req(ev, home=None), k=2)
        self._check_guarded(nohome, "23:30", has_home=False)

    def test_weekday_allows_later(self):
        ev = _event(False)
        pk = router.plan_packages(_req(ev), k=2)
        for p in pk:
            self.assertEqual(p["home_plan"]["schedule"], "평일")
        self._check_guarded(pk, "00:30")

    @unittest.skipUnless(router.SHARE_RIDES, '동승을 끈 동안(12-19)은 성사된 동승이 없다')
    def test_matched_ride_has_fallback(self):
        found = []
        for ev in (_event(True), _event(False)):
            for gender, home in (("F", MAGOK), ("F", {"lat": 37.5301, "lng": 127.1238}), ("M", {"lat": 37.5172, "lng": 127.0473}),
                                 ("F", {"lat": 37.5048, "lng": 127.1144})):
                for p in router.plan_packages(_req(ev, gender=gender, home=home), k=3):
                    if p["ride_home"]["matched"]:
                        found.append(p)
                if found:
                    break
            if found:
                break
        self.assertTrue(found, "동승이 성사된 패키지를 찾지 못함")
        for p in found:
            hp = p["home_plan"]
            self.assertEqual(hp["mode"], "taxi_share")
            self.assertGreaterEqual(p["ride_home"]["saving_rate"], 0.195)
            self.assertIsNotNone(hp["fallback"])
            if hp["fallback"].get("mode") == "subway":
                self.assertTrue(any("동승이 취소되면" in e for e in p["explain"]))
            self.assertEqual(p["legs"][-1]["mode"], "taxi_share")

    def test_late_only_when_chosen(self):
        ev = _event(True)
        late = router.plan_packages(_req(ev, late_ok=True), k=2)
        for p in late:
            if p["after_last_train"]:
                self.assertIn(p["home_plan"]["mode"], ("taxi_solo", "night_bus"))
                self.assertTrue(p["home_plan"]["alternatives"])
                self.assertTrue(any("막차 이후" in e for e in p["explain"]))
        guarded = router.plan_packages(_req(ev), k=3)
        self.assertFalse(any(p["home_plan"]["mode"] == "taxi_solo" for p in guarded))

    def test_parser_late_ok(self):
        r = nlp.parse_request("12/12 잠실 공연 둘이서, 마곡 귀가, 막차 상관없어", {"now": "2026-12-01T12:00:00+09:00"})
        self.assertTrue(r.get("late_ok"))
        r = nlp.parse_request("12/12 잠실 공연 둘이서, 마곡 귀가", {"now": "2026-12-01T12:00:00+09:00"})
        self.assertFalse(r.get("late_ok", False))


if __name__ == "__main__":
    unittest.main()
