"""퇴장 파동 보조 역 레버(#252): 기본 꺼짐(출력 동일), 4만 명에서 귀가 완료 시각 단축, 같은 호선 이중 계산 방지."""
import unittest

from engine import data, exitwave, geo


def _station(name):
    return next(s for s in data.subway() if s.get("name") == name)


class TestAltStation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base40 = exitwave.plan_exit_waves("POI109", event_id="ev-002", attendance=40000)
        # 실제 출구(#348) 기준으로는 봉은사가 1.2km 밖이라 자동 후보에 잠실새내(같은 2호선)만 남는다 → 9호선 봉은사를 직접 준다
        cls.alt40 = exitwave.plan_exit_waves("POI109", event_id="ev-002", attendance=40000, alt_share_max=0.4,
                                             alt_station="봉은사")

    def test_default_unchanged(self):
        r = exitwave.plan_exit_waves("POI109", event_id="ev-002")
        self.assertNotIn("alt_station", r)
        self.assertEqual(r, exitwave.plan_exit_waves("POI109", event_id="ev-002", alt_share_max=0.0))
        # 레버를 켜도 기존 키들은 그대로이고 alt_station 만 더해진다
        self.assertEqual({k: v for k, v in self.alt40.items() if k != "alt_station"}, self.base40)

    def test_single_station_waves_do_not_cut_clear_time(self):
        # 한 역: 파동은 최대 줄을 줄이지만 완료 시각은 처리용량 하한 근처에 머문다(레버가 필요한 이유)
        b = self.base40
        self.assertLess(b["waves"]["queue_max"], b["all_at_once"]["queue_max"])
        self.assertGreaterEqual(b["waves"]["clear_min"], b["feasibility"]["min_clear_min_at_capacity"] - 1)
        self.assertGreaterEqual(b["all_at_once"]["clear_min"], b["feasibility"]["min_clear_min_at_capacity"] - 1)

    def test_lever_cuts_clear_time_at_40k(self):
        a = self.alt40["alt_station"]
        self.assertTrue(a["applied"])
        self.assertLessEqual(a["share"], exitwave.ALT_SHARE_CAP)
        self.assertGreater(a["share"], 0)
        self.assertEqual(a["capacity_mode"], "line_aware")
        self.assertLess(a["all_at_once"]["clear_min"], a["without_lever"]["all_at_once_clear_min"])
        self.assertLess(a["waves"]["clear_min"], a["without_lever"]["waves_clear_min"])
        self.assertLess(a["min_clear_min_at_capacity"], a["without_lever"]["min_clear_min_at_capacity"])
        self.assertEqual(len(a["waves"]["release_offset_min"]), self.alt40["n_sections"])

    def test_same_line_neighbour_adds_no_train_room(self):
        # 잠실새내(2호선)는 종합운동장과 같은 2호선 열차 빈자리를 나눠 쓴다 → line_aware 용량 ≈ 0
        st, alt = _station("종합운동장"), _station("잠실새내")
        t = geo.parse_iso("2026-12-12T21:30:00+09:00")
        la = exitwave.alt_capacity_profile(alt, st, t, 30, "line_aware")
        ind = exitwave.alt_capacity_profile(alt, st, t, 30, "independent")
        self.assertLess(max(la), 1.0)
        self.assertGreater(min(ind), 100.0)
        # 9호선 봉은사는 종합운동장이 9호선을 4%만 써서 빈자리가 남는다
        bo = exitwave.alt_capacity_profile(_station("봉은사"), st, t, 30, "line_aware")
        self.assertGreater(min(bo), 50.0)

    def test_independent_is_upper_bound(self):
        r = exitwave.plan_exit_waves("POI109", event_id="ev-002", attendance=40000, alt_share_max=0.4,
                                     alt_capacity_mode="independent")
        self.assertLessEqual(r["alt_station"]["all_at_once"]["clear_min"],
                             self.alt40["alt_station"]["all_at_once"]["clear_min"])

    def test_forced_station_and_bad_mode(self):
        r = exitwave.plan_exit_waves("POI109", event_id="ev-002", attendance=40000, alt_station="봉은사")
        self.assertEqual(r["alt_station"]["station"]["name"], "봉은사")
        self.assertLessEqual(r["alt_station"]["share"], exitwave.ALT_SHARE_CAP)
        with self.assertRaises(ValueError):
            exitwave.plan_exit_waves("POI109", event_id="ev-002", alt_share_max=0.2, alt_capacity_mode="x")
        with self.assertRaises(KeyError):
            exitwave.plan_exit_waves("POI109", event_id="ev-002", alt_station="없는역")


if __name__ == "__main__":
    unittest.main()
