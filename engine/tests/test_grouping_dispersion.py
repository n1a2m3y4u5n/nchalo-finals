"""귀가 동승 그룹(성별·크기·우회율·요금 분담·종료 시각 엇갈림)과 분산 배정."""
import unittest
from collections import defaultdict
from datetime import timedelta

from engine import dispersion, geo, grouping, router

W0 = geo.parse_iso("2026-12-12T23:00:00+09:00")
W1 = geo.parse_iso("2026-12-13T00:30:00+09:00")


def _buyers(n, seed=5):
    return router.synth_buyers("jamsil", n, seed, (W0, W1))


class TestGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buyers = _buyers(80)
        cls.groups = grouping.form_groups(cls.buyers)
        cls.gender = {b["id"]: grouping.norm_gender(b["gender"]) for b in cls.buyers}
        cls.party = {b["id"]: b["party_id"] for b in cls.buyers}

    def test_everyone_once(self):
        ids = [m for g in self.groups for m in g["members"]]
        self.assertEqual(sorted(ids), sorted(b["id"] for b in self.buyers))

    def test_same_gender_for_midsize(self):
        for g in self.groups:
            genders = {self.gender[m] for m in g["members"]}
            parties = {self.party[m] for m in g["members"]}
            if g["vehicle"] == "중형":
                self.assertLessEqual(g["size"], 4)
                if len(parties) > 1:      # 서로 모르는 사람끼리 중형 합승은 같은 성별만
                    self.assertEqual(len(genders), 1, g)
            else:
                self.assertEqual(g["vehicle"], "대형")
                self.assertLessEqual(g["size"], 6)
            if len(genders) > 1 and len(parties) > 1:
                self.assertEqual(g["vehicle"], "대형")

    def test_parties_stay_together(self):
        where = {}
        for g in self.groups:
            for m in g["members"]:
                where[m] = g["group_id"]
        by_party = defaultdict(set)
        for b in self.buyers:
            by_party[b["party_id"]].add(where[b["id"]])
        self.assertTrue(all(len(v) == 1 for v in by_party.values()))

    def test_detour_and_fare_split(self):
        # 청구액 = 합승 경로 미터 요금 × (1+기사 프리미엄 20%), 단독 거리 비례 분담, 일행마다 단독 대비 20% 이상 절감
        for g in self.groups:
            self.assertLessEqual(g["detour_ratio"], grouping.MAX_DETOUR + 1e-9)
            if g["matched"]:
                self.assertAlmostEqual(g["fare_charged"], g["fare_total"] * (1 + grouping.DRIVER_PREMIUM), delta=1)
                collected = sum(g["fare_share_each"].values())
                self.assertGreaterEqual(collected, g["fare_charged"])
                self.assertLess(collected, g["fare_charged"] + 100 * g["size"])      # 100원 올림 범위만 더 걷는다
                for m in g["members"]:
                    self.assertLessEqual(g["fare_share_each"][m],
                                         (1 - grouping.MIN_SAVING) * g["fare_solo_each"][m] + 100)
                self.assertGreaterEqual(g["min_party_saving"], grouping.MIN_SAVING)
            else:
                self.assertEqual(g["fare_share_each"], g["fare_solo_each"])
            for k in ("group_id", "members", "vehicle", "end_alley", "end_time", "bearing_deg",
                      "fare_solo_each", "fare_share_each", "detour_ratio"):
                self.assertIn(k, g)
        self.assertGreater(grouping.summary(self.groups)["match_rate"], 0.3)

    def test_unknown_gender_rule(self):
        # 성별 미상 일행은 자기 일행끼리, 또는 4팀 이상 대형 그룹에서만 합승
        win = [geo.iso(W0), geo.iso(W1)]
        bs = [dict(b, gender=None) for b in _buyers(40, seed=3)]
        for g in grouping.form_groups(bs):
            parties = {b["party_id"] for b in bs if b["id"] in g["members"]}
            if len(parties) > 1:
                self.assertEqual(g["vehicle"], "대형")
                self.assertGreaterEqual(len(parties), grouping.MIN_PARTIES_UNKNOWN)
                self.assertGreaterEqual(g["min_party_saving"], grouping.MIN_SAVING)
        two = [{"id": f"x{i}", "gender": None, "home": {"lat": 37.56, "lng": 126.83 + i * 0.002}, "end_window": win,
                "area": "jamsil"} for i in range(2)]
        g = grouping.form_groups(two)
        self.assertEqual(len(g), 2)
        self.assertTrue(all(not x["matched"] for x in g))

    def test_end_time_staggering(self):
        # 같은 마지막 골목에서는 그룹끼리 종료 시각이 10~20분씩 엇갈린다
        groups = grouping.form_groups(_buyers(40, seed=11))
        by_alley = defaultdict(list)
        for g in groups:
            by_alley[g["end_alley"]].append(geo.parse_iso(g["end_time"]))
        self.assertGreater(len(by_alley), 1)
        for ts in by_alley.values():
            ts.sort()
            for a, b in zip(ts, ts[1:]):
                gap = geo.minutes_between(a, b)
                self.assertGreaterEqual(gap, 10)
                self.assertLessEqual(gap, 20)
        self.assertFalse(any(g["window_violation"] for g in groups))

    def test_waves_when_crowded(self):
        # 구매자가 많아 시간창 안 회차가 모자라면 회차당 여러 대, 회차 간격은 그대로 10~20분
        by_alley = defaultdict(lambda: defaultdict(int))
        for g in self.groups:
            by_alley[g["end_alley"]][g["end_time"]] += 1
        slots = int(geo.minutes_between(W0, W1) // grouping.STAGGER_MIN) + 1
        for waves in by_alley.values():
            ts = sorted(geo.parse_iso(t) for t in waves)
            for a, b in zip(ts, ts[1:]):
                self.assertTrue(10 <= geo.minutes_between(a, b) <= 20)
            n = sum(waves.values())
            self.assertLessEqual(max(waves.values()), -(-n // slots))
        self.assertFalse(any(g["window_violation"] for g in self.groups))

    def test_mixed_couple_rides_alone_in_midsize(self):
        win = [geo.iso(W0), geo.iso(W1)]
        bs = [{"id": "a", "gender": "F", "home": {"lat": 37.56, "lng": 126.83}, "end_window": win, "area": "jamsil",
               "party_id": "p"},
              {"id": "b", "gender": "M", "home": {"lat": 37.56, "lng": 126.83}, "end_window": win, "area": "jamsil",
               "party_id": "p"}]
        g = grouping.form_groups(bs)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["vehicle"], "중형")
        self.assertFalse(g[0]["matched"])


class TestDispersion(unittest.TestCase):
    def test_assign_spreads_load(self):
        t0 = geo.parse_iso("2026-12-12T21:30:00+09:00")
        nodes = {"__start__": {"lat": 37.515, "lng": 127.073, "dwell": 0, "min_dwell": 0, "max_dwell": 0, "close": None},
                 "A": {"lat": 37.507, "lng": 127.085, "dwell": 60, "min_dwell": 40, "max_dwell": 130, "close": None},
                 "B": {"lat": 37.506, "lng": 127.083, "dwell": 40, "min_dwell": 25, "max_dwell": 90, "close": None}}
        keys = ["A", "B"]

        def travel(a, b):
            return router.leg_between("jamsil", nodes[a], nodes[b])["minutes"]

        groups, parties = [], {}
        for i in range(10):
            mem = [f"u{i}a", f"u{i}b"]
            groups.append({"group_id": f"G{i:02d}", "members": mem,
                           "end_time": geo.iso(t0 + timedelta(minutes=130 + 15 * (i % 3))), "end_alley": "X"})
            parties[f"p{i}a"] = [mem[0]]
            parties[f"p{i}b"] = [mem[1]]
        cap = {"A": 6, "B": 6}
        res = dispersion.assign(nodes, keys, [], groups, parties, t0, travel, "__start__", cap,
                                lambda g: ["A", "B"])
        naive = dispersion.naive_peak(nodes, keys, [], groups, parties, t0, travel, "__start__", lambda g: ["A", "B"])
        after = max(max(v.values()) for v in res["load"].values() if v)
        self.assertLess(after, max(naive.values()))
        self.assertEqual(len(res["by_buyer"]), 20)
        # 같은 그룹 두 사람은 앞 거점 순서가 다르다(중간은 흩어지고 끝은 모인다)
        diff = sum(1 for g in groups if res["by_buyer"][g["members"][0]]["slot"] != res["by_buyer"][g["members"][1]]["slot"])
        self.assertGreaterEqual(diff, 5)
        for g in groups:
            for m in g["members"]:
                a = res["by_buyer"][m]
                self.assertEqual(a["late_min"], 0.0)
                self.assertEqual(a["end_time"], g["end_time"])


if __name__ == "__main__":
    unittest.main()
