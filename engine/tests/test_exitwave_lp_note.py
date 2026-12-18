"""퇴장 파동 LP 비교값 라벨: lp_bound.queue_max 가 관리형 계획과 다를 수 있는 이유(연속 완화)를 응답에 적는다.

LP 는 구역을 분 단위로 쪼개 조금씩 내보낼 수 있다고 본 완화(참고값)다. 최대 줄·목적함수의 하한이라고 보장하지
않으므로 '이론 하한'이라고 부르지 않는다(#104-3)."""
from __future__ import annotations

import unittest

from engine import exitwave


class LpBoundLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = exitwave.plan_exit_waves("POI109", event_id="ev-002")

    def test_lp_is_relaxation_reference(self):
        lp = self.r["lp_bound"]
        self.assertIsNotNone(lp)
        self.assertEqual(lp["kind"], "fluid_lp_relaxation")
        self.assertEqual(lp["bounds"], "reference_only")
        self.assertFalse(lp["is_guaranteed_lower_bound"])
        self.assertEqual(lp["gap_queue_max_vs_managed"], self.r["waves"]["queue_max"] - lp["queue_max"])

    def test_labels_for_console(self):
        lp = self.r["lp_bound"]
        self.assertEqual(lp["label"], "연속 완화 비교값")
        self.assertNotIn("하한", lp["label"])
        self.assertIn("연속 완화", lp["note"])
        self.assertIn(f"{self.r['waves']['queue_max']:,}", lp["note"])
        self.assertIn("relaxation", lp["note_en"])
        self.assertTrue(lp["label"] and lp["label_en"])

    def test_stress_label_and_uptake_sensitivity(self):
        self.assertIn("스트레스 시험 입력", self.r["all_at_once"]["label"])
        sens = self.r["waves_expected_compliance"]["no_reward_uptake_sensitivity"]
        self.assertEqual(sens["base_uptake_no_reward"], 1.0)
        self.assertEqual(sens["alt_uptake_no_reward"], 0.04)
        self.assertGreaterEqual(sens["queue_max_alt"], sens["queue_max_base"])
        self.assertTrue(any("무보상 수용률" in a for a in self.r["assumptions"]))

    def test_assumptions_have_no_raw_identifiers(self):
        forbidden = (
            "transit.json",
            "last_trains",
            "all_at_once",
            "lp_bound",
            "uptake_sensitivity",
            "expected_compliance",
            "exp(",
            "min(",
            "linger v2",
            "OA-12921",
        )
        for line in self.r["assumptions"]:
            for token in forbidden:
                self.assertNotIn(token, line, f"raw token {token!r} exposed in assumption: {line}")


if __name__ == "__main__":
    unittest.main()

