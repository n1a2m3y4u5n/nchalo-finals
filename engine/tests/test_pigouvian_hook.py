"""router 의 역혼잡통행료(피구세형) 분산 보상 연결: 행사 패키지에 별도 가격 항목, 가게 할인 유지, 합계 일관성,
NCHALO_PIGOUVIAN=0 이면 꺼짐, 행사 외 모드는 그대로."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from engine import data, geo, router


def _busy_evening():
    """줄이 서는 큰 저녁 행사(19~22시 종료, 관객 최대). 처리용량·퇴장 분포 실측 보정 뒤 1.1만 명 밤(ev-002)은 역 줄이
    거의 없어 피구 할인이 0 이 된다(덜어 줄 외부비용이 없음) — 그래서 행사 id 를 고정하지 않고 큰 밤으로 검사한다."""
    evs = [e for e in data.events("jamsil") if 19 <= geo.parse_iso(e["end"]).hour <= 22]
    return max(evs, key=lambda e: (e.get("expected_attendance") or 0, e["id"]))


_EV = _busy_evening()
REQ = {"area": "jamsil", "mode": "event", "event_id": _EV["id"], "start": _EV["end"],
       "duration_min": 180, "party_size": 2, "budget_per_person": 50000, "prefs": [],
       "home": {"lat": 37.55, "lng": 127.15}, "gender": "F"}


def _line(pkg):
    return [b for b in pkg["price"]["breakdown"] if b["name"] == router.PIGOUVIAN_LINE["ko"]]


class PigouvianHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with mock.patch.dict(os.environ, {"NCHALO_PIGOUVIAN": "1"}):
            cls.on = router.plan_packages(dict(REQ), k=2)
        with mock.patch.dict(os.environ, {"NCHALO_PIGOUVIAN": "0"}):
            cls.off = router.plan_packages(dict(REQ), k=2)

    def test_separate_line_and_totals(self):
        applied = [p for p in self.on if (p.get("pigouvian") or {}).get("applied")]
        self.assertTrue(applied, [p.get("pigouvian") for p in self.on])
        for p in applied:
            pr, pg = p["price"], p["pigouvian"]
            lines = _line(p)
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0], {"name": "분산 보상 (역혼잡통행료)", "list": 0, "package": -pg["discount_won"],
                                        "funded_by": "행사 주최·서울시 (분산 보상)"})
            self.assertGreater(pg["discount_won"], 0)
            self.assertLessEqual(pg["discount_won"], pg["cap_won"])
            self.assertEqual(pr["package_total"], sum(b["package"] for b in pr["breakdown"]))
            self.assertEqual(pr["list_total"], sum(b["list"] for b in pr["breakdown"]))
            self.assertEqual(pr["saving"], pr["list_total"] - pr["package_total"])
            self.assertAlmostEqual(pr["saving_rate"], round(pr["saving"] / pr["list_total"], 3))
            # 귀가 항목(동승 택시 또는 막차 가드레일의 지하철)은 맨 끝 (B: 귀가 계획 도입으로 '귀가' 접두로 완화)
            self.assertTrue(pr["breakdown"][-1]["name"].startswith("귀가") or not p.get("ride_home"))
            self.assertTrue(any("분산 보상" in e and "역혼잡통행료" in e for e in p["explain"]))
            self.assertIn(f"패키지 {pr['package_total']:,}원", p["explain"][-1])  # 마지막 가격 설명이 새 합계

    def test_store_discount_kept_and_off_switch(self):
        by_id = {p["id"]: p for p in self.off}
        for p in self.on:
            q = by_id[p["id"]]                       # 같은 동선(결정적), 가격만 다르다
            self.assertEqual(_line(q), [])
            self.assertNotIn("pigouvian", q)
            self.assertEqual([s.get("item") for s in p["stops"]], [s.get("item") for s in q["stops"]])
            self.assertTrue(any((s.get("item") or {}).get("funded_by", "").startswith("가게") for s in p["stops"]))
            won = (p.get("pigouvian") or {}).get("discount_won", 0) if p["pigouvian"].get("applied") else 0
            self.assertEqual(q["price"]["package_total"] - p["price"]["package_total"], won)

    def test_non_event_untouched(self):
        with mock.patch.dict(os.environ, {"NCHALO_PIGOUVIAN": "1"}):
            p = router.plan_packages({"area": "mapo", "mode": "daily", "start": "2026-12-05T20:00:00+09:00"}, k=1)[0]
        self.assertEqual(_line(p), [])
        self.assertNotIn("pigouvian", p)

    def test_reentrancy_guard(self):
        router._PIG_TLS.busy = True
        try:
            p = router.plan_packages(dict(REQ), k=1)[0]
        finally:
            router._PIG_TLS.busy = False
        self.assertEqual(_line(p), [])


if __name__ == "__main__":
    unittest.main()
