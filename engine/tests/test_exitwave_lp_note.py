"""퇴장 파동 LP 하한 라벨: lp_bound.queue_max 가 관리형 계획보다 작을 수 있는 이유(연속 완화)를 응답에 적는다.

ev-002(잠실종합운동장 11,000명)에서 LP 는 줄 0, 관리형 계획은 최대 대기 412명이다. 버그가 아니라 LP 가 구역을
분 단위로 쪼개 조금씩 내보낼 수 있다고 본 완화이기 때문이다. LP 는 목적함수의 하한이어야 한다."""
from __future__ import annotations

import unittest

from engine import exitwave


class LpBoundLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = exitwave.plan_exit_waves("POI109", event_id="ev-002")

    def test_lp_is_objective_lower_bound(self):
        lp = self.r["lp_bound"]
        self.assertIsNotNone(lp)
        self.assertEqual(lp["kind"], "fluid_lp_relaxation")
        self.assertEqual(lp["bounds"], "objective")
        self.assertLessEqual(lp["objective"], lp["objective_managed"] + 1e-6)
        self.assertLessEqual(lp["queue_max"], self.r["waves"]["queue_max"])
        self.assertEqual(lp["gap_queue_max_vs_managed"], self.r["waves"]["queue_max"] - lp["queue_max"])

    def test_labels_for_console(self):
        lp = self.r["lp_bound"]
        self.assertIn("연속 완화", lp["note"])
        self.assertIn(f"{self.r['waves']['queue_max']:,}", lp["note"])
        self.assertIn("relaxation", lp["note_en"])
        self.assertTrue(lp["label"] and lp["label_en"])


if __name__ == "__main__":
    unittest.main()
