"""가상 거점 정원(#148): 골목 정원 공식(engine/capacity, 가정치)에서 도출하고, 환경변수가 이기며, 기존 DB 는 그대로 둔다."""
from __future__ import annotations

import sqlite3
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from engine import capacity  # noqa: E402
from server.booking import DEFAULT_SHOP_CAPACITY, Store, shop_capacity_for  # noqa: E402
from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def demo_shops(app):
    o = TestClient(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    eid = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()["event_id"]
    return app.state.booking_store.q("SELECT * FROM shops WHERE event_id=?", (eid,))


def test_shop_capacity_comes_from_alley_formula(app, monkeypatch):
    monkeypatch.delenv("NCHALO_SHOP_CAPACITY", raising=False)
    rows = demo_shops(app)
    assert rows
    formula_rows = 0
    for r in rows:
        want = capacity.shop_capacity(r["alley_code"])
        if want is None:
            assert r["capacity"] == DEFAULT_SHOP_CAPACITY
            continue
        formula_rows += 1
        assert r["capacity"] == want["capacity"] >= capacity.SHOP_MIN_SEATS
        assert r["capacity_basis"].startswith("가정(실측 아님)")
    assert formula_rows


def test_env_override_wins(app, monkeypatch):
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "7")
    rows = demo_shops(app)
    assert rows and {r["capacity"] for r in rows} == {7}
    assert all("NCHALO_SHOP_CAPACITY" in r["capacity_basis"] for r in rows)
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "0")     # 0 이하는 제한 없음
    rows = demo_shops(app)
    assert rows and {r["capacity"] for r in rows} == {None}


def test_non_numeric_env_is_ignored(monkeypatch):
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "abc")
    cap, _ = shop_capacity_for({"alley_code": None})
    assert cap == DEFAULT_SHOP_CAPACITY


def test_formula_divides_by_shops_and_has_floor():
    from engine import data
    rich = max(data.alleys("jamsil"), key=capacity.free_seats)
    one = capacity.shop_capacity(rich["code"], n_shops=1)
    ten = capacity.shop_capacity(rich["code"], n_shops=10)
    assert one["capacity"] == round(capacity.free_seats(rich))
    assert ten["capacity"] == round(capacity.free_seats(rich) / 10) and ten["capacity"] < one["capacity"]
    dead = next(a for a in data.alleys("jamsil") if capacity.free_seats(a) == 0)
    assert capacity.shop_capacity(dead["code"], n_shops=3)["capacity"] == capacity.SHOP_MIN_SEATS
    assert capacity.shop_capacity("no-such-alley") is None


def test_existing_db_keeps_stored_capacity(tmp_path):
    path = str(tmp_path / "old.db")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE shops(id TEXT PRIMARY KEY, event_id TEXT, ref TEXT, name TEXT, alley_code TEXT, "
               "alley_name TEXT, lat REAL, lng REAL, pin TEXT, closed_at TEXT, capacity INTEGER, UNIQUE(event_id, ref))")
    db.execute("INSERT INTO shops(id, event_id, ref, name, capacity) VALUES('sh_old','e1','r1','옛 거점',40)")
    db.commit()
    db.close()
    store = Store(path)
    row = store.one("SELECT * FROM shops WHERE id='sh_old'")
    assert row["capacity"] == 40 and row["capacity_basis"] is None
