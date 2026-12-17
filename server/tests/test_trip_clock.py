"""여행 중 도움(#276)·컨시어지·오늘 밤 목록이 앱 공용 시계(server.booking.now)를 쓰는지(#281).
시연 시각은 booking.now 를 바꿔 끼우는 것으로 정하므로, 그 값이 있으면 남은 일정·막차 여유·이동 수단 도착 시각이
모두 그 시각 기준이고, 없으면 실제 KST 다."""
from __future__ import annotations

import datetime as dt
import json
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from engine import carplan
from engine import replan as engine_replan
from engine import transit_route as engine_route
from server import booking, multi_event
from server.tests.helpers import Env
from server.tests.test_ai import install, msg, text, tool_use
from server.tests.test_trip import KST, MSG, POS, seed_booking

DEMO_NOW = dt.datetime(2026, 12, 18, 22, 26, tzinfo=KST)   # 행사 날짜 22:26


class ClockBase(unittest.TestCase):
    clock: dt.datetime | None = DEMO_NOW

    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        self._saved = (carplan._directions, carplan._parking, engine_route._fetch)
        carplan.set_fetchers(None, None)
        engine_route.set_fetcher(None)
        self.env.engine._modules["replan"] = SimpleNamespace(replan=engine_replan.replan,
                                                             compare_modes=engine_replan.compare_modes)
        if self.clock is not None:
            p = mock.patch.object(booking, "now", lambda: self.clock)   # trip._now 는 건드리지 않는다
            p.start()
            self.addCleanup(p.stop)
        self.bid = seed_booking(self.env, self.c)

    def tearDown(self):
        carplan.set_fetchers(self._saved[0], self._saved[1])
        engine_route.set_fetcher(self._saved[2])
        self.env.close()

    def run_tools(self, calls):
        script = [msg([tool_use(f"t{i}", n, a) for i, (n, a) in enumerate(calls)], "tool_use"), msg([text("ok")])]
        client = install(self.env, script)
        r = self.c.post("/api/concierge", json={"messages": MSG, "area": "jamsil", "booking_id": self.bid, "position": POS})
        self.assertEqual(r.status_code, 200, r.text)
        last = client.messages.calls[1]["messages"][-1]["content"]
        return r.json(), client, [json.loads(x["content"]) for x in last]


class DemoClockTests(ClockBase):
    def test_itinerary_margin_relative_to_demo_clock(self):
        _, client, (res,) = self.run_tools([("get_my_itinerary", {})])
        self.assertEqual(res["now"], "22:26")
        self.assertEqual(res["home_plan"]["minutes_until_leave_by"], 99)      # 00:05 - 22:26
        ctx = client.messages.calls[0]["messages"][0]["content"][0]["text"]
        self.assertIn("minutes_until_leave_by 99", ctx)
        self.assertIn("now: 2026-12-18T22:26:00+09:00", ctx)                    # 컨시어지 컨텍스트 시계도 같다

    def test_replan_and_compare_use_demo_clock(self):
        _, _, (rp, cm) = self.run_tools([("replan_remaining", {"add_stop_kind": "bar"}), ("compare_modes", {"to": "home"})])
        self.assertTrue(rp["now"].startswith("2026-12-18T22:26"), rp["now"])
        self.assertTrue(cm["now"].startswith("2026-12-18T22:26"), cm["now"])
        for it in cm["items"]:                                                 # 도착 = 22:26 + 소요 시간
            want = (DEMO_NOW + dt.timedelta(minutes=it["minutes"])).strftime("%H:%M")
            self.assertEqual(re.sub(r"^.*T", "", str(it["arrive"]))[:5], want, it)

    def test_margin_shifts_with_clock(self):
        """시계가 30분 늦으면 같은 상황의 막차 여유가 30분 줄어든다(실제 시계로는 설명이 안 되는 값)."""
        _, _, (cm1,) = self.run_tools([("compare_modes", {"to": "home"})])
        sub1 = next(i for i in cm1["items"] if i["mode"] == "subway")
        with mock.patch.object(booking, "now", lambda: DEMO_NOW + dt.timedelta(minutes=30)):
            _, _, (cm2,) = self.run_tools([("compare_modes", {"to": "home"})])
        sub2 = next(i for i in cm2["items"] if i["mode"] == "subway")
        self.assertEqual(sub1["last_train_margin_min"] - sub2["last_train_margin_min"], 30)

    def test_tonight_list_uses_demo_clock(self):
        seen = []
        with mock.patch.object(multi_event, "tonight", lambda st, store, area, now: seen.append(now) or []):
            self.assertEqual(self.c.get("/api/events?when=tonight").status_code, 200)
        self.assertEqual(seen, [DEMO_NOW])


class RealClockTests(ClockBase):
    clock = None

    def test_without_demo_clock_real_kst_is_used(self):
        t0 = dt.datetime.now(KST)
        _, _, (res,) = self.run_tools([("get_my_itinerary", {})])
        t1 = dt.datetime.now(KST)
        self.assertIn(res["now"], {t0.strftime("%H:%M"), t1.strftime("%H:%M")})
        leave = dt.datetime(2026, 12, 19, 0, 5, tzinfo=KST)
        mins = res["home_plan"]["minutes_until_leave_by"]
        self.assertTrue((leave - t1).total_seconds() // 60 - 1 <= mins <= (leave - t0).total_seconds() // 60 + 1, mins)


if __name__ == "__main__":
    unittest.main()
