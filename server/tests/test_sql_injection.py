"""SQL 주입 방어(#667): 주입 문자열을 DB 를 읽고 쓰는 엔드포인트에 넣고, 동적 SQL 모양을 정적으로 막는다."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from urllib.parse import quote

from server.tests.helpers import Env

ROOT = Path(__file__).resolve().parents[2]

SQLI = [
    "' OR 1=1 --",
    "'; DROP TABLE bookings; --",
    "\" OR \"\"=\"",
    "1; DELETE FROM sessions",
    "ʼ OR ʼ1ʼ=ʼ1",           # 유니코드 따옴표
    "＇ OR 1=1 --",            # 전각 따옴표
    "%' OR '%'='",
    "\\'; SELECT * FROM auth --",
    "x' UNION SELECT token, kind, ref FROM auth --",
]


class SqlInjectionTests(unittest.TestCase):
    """SQL 주입 문자열을 DB 를 읽고 쓰는 모든 엔드포인트에 넣는다: 500 이 없고, 표가 그대로 있어야 한다."""

    def setUp(self):
        self.env = Env()
        self.c = self.env.client
        self.store = self.env.app.state.booking_store
        self.c.post("/api/session", json={"nickname": "tester"})

    def tearDown(self):
        self.env.close()

    def _tables(self) -> set[str]:
        return {r["name"] for r in self.store.q("SELECT name FROM sqlite_master WHERE type='table'")}

    def _counts(self) -> dict:
        return {t: self.store.one(f"SELECT COUNT(*) n FROM {t}")["n"]  # noqa: S608 - 이름은 sqlite_master 에서
                for t in ("sessions", "bookings", "auth", "shops")}

    def test_payloads(self):
        before_tables, before = self._tables(), self._counts()
        self.assertIn("bookings", before_tables)
        for p in SQLI:
            q = quote(p, safe="")
            calls = [
                ("GET", f"/api/bookings/lookup?code={q}", None),
                ("POST", "/api/shop/login", {"shop_id": p, "pin": "1234"}),
                ("POST", "/api/shop/login", {"shop_id": "x", "pin": p[:8].ljust(4, "x")}),
                ("POST", "/api/organizer/login", {"code": p}),
                ("POST", "/api/session", {"nickname": p[:20]}),
                ("GET", f"/api/plans/{q}", None),
                ("POST", "/api/bookings", {"plan_id": p, "package_id": p, "party_size": 2, "nickname": p[:20]}),
                ("POST", f"/api/bookings/{q}/pay", {"method": p}),
                ("POST", f"/api/bookings/{q}/cancel", None),
                ("POST", f"/api/plans/{q}/none", None),
                ("POST", f"/api/preference/choice/{q}/undo", None),
                ("GET", f"/api/preference/explain?plan_id={q}", None),
                ("POST", "/api/reviews", {"booking_id": p, "stop_index": 0, "liked": True}),
                ("POST", "/api/checkins", {"code": p}),
                ("POST", "/api/checkins", {"qr": f"nchalo:t1.{p}"}),
                ("POST", "/api/demo/shop", {"shop_id": p[:80]}),
                ("GET", f"/api/shops?event_id={q}", None),
                ("GET", f"/api/realtime/{q}", None),
                ("GET", f"/api/history?code={q}", None),
                ("GET", f"/api/organizer/live?event_id={q}", None),
                ("POST", "/api/parse", {"text": p}),
            ]
            for method, path, body in calls:
                r = self.c.request(method, path, json=body)
                self.assertLess(r.status_code, 500, f"{method} {path} -> {r.status_code} {r.text[:200]}")
                self.assertNotIn("sqlite", r.text.lower(), path)
                self.assertNotIn("syntax error", r.text.lower(), path)
        self.assertEqual(self._tables(), before_tables)
        after = self._counts()
        self.assertEqual(after["bookings"], before["bookings"])
        self.assertEqual(after["shops"], before["shops"])
        self.assertGreaterEqual(after["sessions"], 1)
        # 로그인이 하나도 통과되지 않았다(주입으로 인증 우회 없음)
        self.assertEqual(self.store.one("SELECT COUNT(*) n FROM auth")["n"], before["auth"])


SQL_CALLS = {"execute", "executemany", "executescript", "q", "one", "x"}
# f-string 으로 넣어도 되는 이름: 코드 안의 상수 튜플에서만 오는 표·칸 이름과 "?,?,?" 자리표시.
SAFE_NAMES = {"tbl", "col", "typ", "marks", "t"}
SQL_WORDS = ("SELECT", "INSERT", "UPDATE", "DELETE", "PRAGMA", "ALTER", "CREATE", "DROP", "WHERE")


class SqlLintTests(unittest.TestCase):
    """요청 값이 SQL 문자열에 끼어들 수 있는 모양(f-string·%·.format)을 막는다. 값은 ? 자리표시로만 넘긴다."""

    def test_no_dynamic_sql(self):
        bad = []
        for top in ("server", "engine", "pipeline", "collector"):
            for f in (ROOT / top).rglob("*.py"):
                if "tests" in f.parts or ".venv" in f.parts:
                    continue
                tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
                for node in ast.walk(tree):
                    if not (isinstance(node, ast.Call) and node.args):
                        continue
                    fn = node.func
                    name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                    if name not in SQL_CALLS:
                        continue
                    arg = node.args[0]
                    src = ast.unparse(arg)
                    if not any(w in src.upper() for w in SQL_WORDS):
                        continue
                    where = f"{f.relative_to(ROOT)}:{node.lineno}"
                    if isinstance(arg, ast.JoinedStr):
                        names = {ast.unparse(v.value) for v in arg.values if isinstance(v, ast.FormattedValue)}
                        if not names <= SAFE_NAMES:
                            bad.append(f"{where} f-string {sorted(names - SAFE_NAMES)}")
                    elif isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Mod):
                        bad.append(f"{where} %-format")
                    elif isinstance(arg, ast.Call) and getattr(arg.func, "attr", "") == "format":
                        bad.append(f"{where} .format()")
        self.assertEqual(bad, [], "SQL 은 ? 자리표시로 값을 넘긴다")


if __name__ == "__main__":
    unittest.main()
