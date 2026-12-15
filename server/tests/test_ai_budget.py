"""AI 원화 예산(server/ai_budget.py): 가격 계산, 머신별 몫, 파일 보존, 수집기 공유 카운터(MockTransport)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import httpx

from server.ai_budget import (PRICES_USD_PER_MTOK, REMOTE_BACKOFF_SEC, UNKNOWN_MODEL_PRICE, AiBudget, cost_usd,
                              machine_count)

USAGE = {"input_tokens": 1200, "output_tokens": 80, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0}


class CostTests(unittest.TestCase):
    def test_sonnet_cost(self):
        p = PRICES_USD_PER_MTOK["claude-sonnet-5-5"]
        expect = (1200 * p["input"] + 80 * p["output"] + 900 * p["cache_read"]) / 1e6
        self.assertAlmostEqual(cost_usd("claude-sonnet-5-5", USAGE), expect)
        self.assertAlmostEqual(cost_usd("claude-sonnet-5-5", SimpleNamespace(**USAGE)), expect)  # SDK 객체도

    def test_cache_write_ttl_split(self):
        u = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1000,
             "cache_creation": {"ephemeral_5m_input_tokens": 600, "ephemeral_1h_input_tokens": 400}}
        p = PRICES_USD_PER_MTOK["claude-sonnet-5-5"]
        self.assertAlmostEqual(cost_usd("claude-sonnet-5-5", u), (600 * p["cache_write_5m"] + 400 * p["cache_write_1h"]) / 1e6)

    def test_unknown_model_is_conservative(self):
        self.assertAlmostEqual(cost_usd("claude-something-new", {"output_tokens": 1_000_000}), UNKNOWN_MODEL_PRICE["output"])
        self.assertGreater(cost_usd("x", USAGE), cost_usd("claude-opus-5-5", USAGE))

    def test_haiku_long_prompt(self):
        short = cost_usd("claude-haiku-5-5", {"input_tokens": 1000, "output_tokens": 100})
        long_ = cost_usd("claude-haiku-5-5", {"input_tokens": 100_001, "output_tokens": 100})
        self.assertAlmostEqual(long_, (100_001 * 0.50 + 100 * 2.50) / 1e6)
        self.assertLess(short, long_)

    def test_machine_count(self):
        self.assertEqual(machine_count({}), 1)
        self.assertEqual(machine_count({"FLY_APP_NAME": "nchalo-seoul-night"}), 2)  # fly deploy 기본 2대
        self.assertEqual(machine_count({"FLY_APP_NAME": "x", "FLY_MACHINE_COUNT": "3"}), 3)
        self.assertEqual(machine_count({"FLY_MACHINE_COUNT": "0"}), 1)
        b = AiBudget(env={"NCHALO_AI_DAILY_BUDGET_WON": "3000", "FLY_MACHINE_COUNT": "2", "WEB_CONCURRENCY": "3"})
        self.assertEqual(b.local_limit_won, 500.0)  # 워커 프로세스마다 따로 세므로 2대 × 3워커로 나눈다


class LocalBudgetTests(unittest.TestCase):
    def test_per_machine_share(self):
        b = AiBudget(env={"NCHALO_AI_DAILY_BUDGET_WON": "10", "FLY_MACHINE_COUNT": "2", "NCHALO_USD_KRW": "1000000"})
        self.assertEqual(b.local_limit_won, 5.0)
        self.assertTrue(b.allow())
        b.charge("claude-sonnet-5-5", {"output_tokens": 1})  # 10달러/MTok × 1 × 1e6원 = 10원
        self.assertFalse(b.allow())
        s = b.status()
        self.assertEqual((s["mode"], s["exhausted"], s["limit_won"], s["machines"]), ("local", True, 5.0, 2))
        self.assertEqual(s["this_machine"]["calls"], 1)

    def test_zero_budget_blocks(self):
        self.assertFalse(AiBudget(env={"NCHALO_AI_DAILY_BUDGET_WON": "0"}).allow())

    def test_day_rollover(self):
        day = ["2026-12-18"]
        b = AiBudget(env={"NCHALO_AI_DAILY_BUDGET_WON": "1", "NCHALO_USD_KRW": "1000000"}, today=lambda: day[0])
        b.charge("claude-sonnet-5-5", {"output_tokens": 1})
        self.assertFalse(b.allow())
        day[0] = "2026-12-19"
        self.assertTrue(b.allow())
        self.assertEqual(b.status()["spent_today_won"], 0)

    def test_file_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "sub" / "ledger.json")
            env = {"NCHALO_AI_LEDGER_PATH": path, "NCHALO_USD_KRW": "1500"}
            a = AiBudget(env=env, today=lambda: "2026-12-18")
            won = a.charge("claude-sonnet-5-5", USAGE)
            b = AiBudget(env=env, today=lambda: "2026-12-18")  # 프로세스 재시작
            self.assertAlmostEqual(b.status()["spent_today_won"], round(won, 1))
            c = AiBudget(env=env, today=lambda: "2026-12-19")  # 다음 날은 0
            self.assertEqual(c.status()["spent_today_won"], 0)
            Path(path).write_text("{broken", encoding="utf-8")
            self.assertEqual(AiBudget(env=env, today=lambda: "2026-12-18").status()["spent_today_won"], 0)

    def test_unwritable_file_does_not_raise(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / "file"
            blocker.write_text("x", encoding="utf-8")
            b = AiBudget(env={"NCHALO_AI_LEDGER_PATH": str(blocker / "ledger.json")})  # 상위가 파일이라 저장 불가
            b.charge("claude-sonnet-5-5", USAGE)
            self.assertFalse(b.status()["ledger"]["file_ok"])


class Collector:
    """수집기 /internal/counters/{name} 흉내."""

    def __init__(self):
        self.values: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.down = False
        self.headers: list[dict] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        self.headers.append(dict(req.headers))
        if self.down:
            raise httpx.ConnectError("down", request=req)
        name = req.url.path.rsplit("/", 1)[-1]
        cur = self.values.setdefault(name, {})
        if req.method == "POST":
            for k, v in (json.loads(req.content).get("add") or {}).items():
                cur[k] = cur.get(k, 0) + v
        return httpx.Response(200, json={"name": name, "values": cur})


class SharedBudgetTests(unittest.TestCase):
    def setUp(self):
        self.col = Collector()
        self.t = [0.0]
        self.env = {"NCHALO_AI_LEDGER_URL": "http://nchalo-collector.internal:8080/", "NCHALO_AI_DAILY_BUDGET_WON": "10",
                    "NCHALO_USD_KRW": "100000", "FLY_MACHINE_COUNT": "2", "NCHALO_INTERNAL_TOKEN": "tok-SECRET"}

    def make(self):
        return AiBudget(env=self.env, clock=lambda: self.t[0], transport=httpx.MockTransport(self.col.handler),
                        today=lambda: "2026-12-18")

    def test_two_machines_share_one_total(self):
        a, b = self.make(), self.make()
        self.assertTrue(a.allow())
        a.charge("claude-sonnet-5-5", {"output_tokens": 6})  # 출력 1토큰 = 1원(환율 10만) → 6원
        self.assertEqual(self.col.values["ai-budget-2026-12-18"]["won"], 6.0)
        self.assertEqual(self.col.calls[-1], ("POST", "/internal/counters/ai-budget-2026-12-18"))
        self.assertEqual(self.col.headers[-1].get("x-internal-token"), "tok-SECRET")
        self.assertTrue(b.allow())                  # 6 < 10 (공유 모드는 전체 예산)
        self.assertEqual(b.status()["mode"], "shared")
        b.charge("claude-sonnet-5-5", {"output_tokens": 5})  # 합계 11원
        self.t[0] += 31                             # 다시 읽을 주기
        self.assertFalse(a.allow())
        s = a.status()
        self.assertEqual((s["mode"], s["exhausted"], s["spent_today_won"]), ("shared", True, 11.0))
        self.assertNotIn("tok-SECRET", json.dumps(s))
        self.assertNotIn("collector", json.dumps(s))

    def test_collector_down_falls_back_to_machine_share(self):
        self.col.down = True
        a = self.make()
        self.assertTrue(a.allow())
        a.charge("claude-sonnet-5-5", {"output_tokens": 6})  # 출력 1토큰 = 1원(환율 10만) → 6원 > 머신 몫 5원
        self.assertFalse(a.allow())
        s = a.status()
        self.assertEqual((s["mode"], s["limit_won"]), ("local-fallback", 5.0))
        self.assertEqual(s["ledger"]["last_error"], "network")
        n = len(self.col.calls)
        a.allow()
        a.charge("claude-sonnet-5-5", {"output_tokens": 1})
        self.assertEqual(len(self.col.calls), n)    # 실패 뒤 30초는 다시 부르지 않는다
        # 복구되면 밀린 몫(7원)을 한 번에 보낸다
        self.col.down = False
        self.t[0] += REMOTE_BACKOFF_SEC + 1
        a.allow()
        self.assertAlmostEqual(self.col.values["ai-budget-2026-12-18"]["won"], 7.0)
        self.assertEqual(self.col.values["ai-budget-2026-12-18"]["calls"], 2)
        self.assertEqual(a.status()["mode"], "shared")

    def test_stale_shared_total_is_not_trusted(self):
        a = self.make()
        a.allow()
        self.col.down = True
        self.t[0] += 200                            # 마지막 성공이 오래됨
        a.allow()
        self.assertEqual(a.status()["mode"], "local-fallback")

    def test_bad_collector_payload(self):
        a = AiBudget(env=self.env, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[1, 2])),
                     today=lambda: "2026-12-18")
        self.assertTrue(a.allow())
        self.assertEqual(a.status()["ledger"]["last_error"], "bad_format")
        a = AiBudget(env=self.env, transport=httpx.MockTransport(lambda r: httpx.Response(404)),
                     today=lambda: "2026-12-18")
        a.allow()
        self.assertEqual(a.status()["ledger"]["last_error"], "http_404")


if __name__ == "__main__":
    unittest.main()
