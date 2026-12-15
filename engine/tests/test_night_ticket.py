"""골목 야간 객단가(food_ticket_21_24, E1 정의)와 simulate 의 night_ticket_won."""
import unittest

from engine import data, simulate


def _real_alleys() -> bool:
    return data.source_of("alleys") == "data" and any("food_ticket_21_24" in a for a in data.alleys("jamsil"))


@unittest.skipUnless(_real_alleys(), "실제 alleys.json(food_ticket_21_24 포함) 없음 (fixture 모드)")
class TestNightTicket(unittest.TestCase):
    def test_fields_and_definition(self):
        al = {a["code"]: a for a in data.alleys("jamsil")}
        with_ticket = [a for a in al.values() if a.get("food_ticket_21_24")]
        self.assertGreater(len(with_ticket), 40)
        for a in with_ticket:
            self.assertGreater(a["food_tx_21_24"], 0)                       # 금액 ÷ 건수, 건수 0 이면 null
            self.assertTrue(3_000 <= a["food_ticket_21_24"] <= 500_000, a["code"])
        # E1 research/impact/econ/out/avg_ticket.json 대상 골목(최근 4개 분기 합산)과 같은 값
        self.assertEqual(al["3111004"]["food_ticket_21_24_4q"], 53684)      # 삼전역 1번
        self.assertEqual(al["3120225"]["food_ticket_21_24_4q"], 49264)      # 잠실새내역(신천)
        self.assertEqual(al["3111004"]["quarter"], "20262")

    def test_simulate_reports_night_ticket(self):
        r = simulate.simulate("jamsil", "ev-002", n_users=300, seed=7)
        n = r["nchalo"]
        self.assertIsNotNone(n["night_ticket_won"])
        self.assertGreater(n["night_ticket_coverage"], 0.8)
        self.assertTrue(20_000 <= n["night_ticket_won"] <= 120_000, n["night_ticket_won"])


if __name__ == "__main__":
    unittest.main()
