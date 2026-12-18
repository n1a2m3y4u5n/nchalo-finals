"""코스 시트에서 고른 귀가 선택지(home_option)가 예약 가격·스냅숏에 반영된다(12-18 사장님: 택시를 골라도 '귀가 지하철 1,550원')."""
from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.booking import apply_home_option  # noqa: E402
from server.main import create_app  # noqa: E402

PLAN = {"area": "mapo", "mode": "daily", "start": "2026-12-18T19:30:00+09:00", "duration_min": 240, "prefs": ["술"],
        "home": {"lat": 37.60, "lng": 127.03}}

OPTS = [
    {"kind": "fastest", "default": True, "arrive_at": "2026-12-18T23:58:00+09:00",
     "sections": [{"mode": "subway", "line": "2호선", "path": [[37.55, 126.92], [37.56, 127.0]]}]},
    {"kind": "taxi", "default": False, "arrive_at": "2026-12-18T23:53:00+09:00", "fare_won": 19300, "source": "estimate",
     "path": [[37.55, 126.92], [37.58, 127.0], [37.60, 127.03]],
     "sections": [{"mode": "taxi", "minutes": 53, "start_point": [37.55, 126.92]}]},
]


def _pkg():
    return {"id": "pk1", "home_plan": {"mode": "subway", "home_options": json.loads(json.dumps(OPTS))},
            "price": {"list_total": 31550, "package_total": 26950, "saving": 4600, "per_person": True, "breakdown": [
                {"name": "가게 · 식사", "list": 16000, "package": 12800},
                {"name": "서비스 이용료", "list": 0, "package": 1500},
                {"name": "귀가 지하철 (막차 가드레일)", "list": 1550, "package": 1550}]}}


def test_taxi_removes_subway_fare_and_keeps_separate_line():
    out = apply_home_option(_pkg(), 1)
    pr = out["price"]
    names = [r["name"] for r in pr["breakdown"]]
    assert not any(n.startswith("귀가 지하철") for n in names)
    taxi = [r for r in pr["breakdown"] if r.get("separate_won")]
    assert taxi == [{"name": "귀가 택시 (따로 내요)", "list": 0, "package": 0, "separate_won": 19300, "approx": True, "funded_by": ""}]
    assert (pr["list_total"], pr["package_total"], pr["saving"]) == (30000, 25400, 4600)
    assert sum(r["package"] for r in pr["breakdown"]) == 12800 + 1500   # 따로 내는 줄은 합계에 들어가지 않는다
    assert [o["default"] for o in out["home_plan"]["home_options"]] == [False, True]
    assert out["home_choice"] == {"index": 1, "kind": "taxi", "mode": "taxi"}
    assert out["home_plan"]["home_options"][1]["path"][-1] == [37.60, 127.03]   # 택시 차 길은 스냅숏에 그대로


def test_subway_choice_keeps_price_and_bad_index_is_noop():
    src = _pkg()
    out = apply_home_option(src, 0)
    assert out["price"] == src["price"]
    assert out["home_choice"]["mode"] == "transit"
    assert apply_home_option(src, None) is src
    assert apply_home_option(src, 7) is src
    assert apply_home_option({"id": "x"}, 0) == {"id": "x"}
    assert src["home_plan"]["home_options"][1]["default"] is False   # 원본은 바꾸지 않는다


@pytest.fixture(scope="module")
def app():
    return create_app()


def test_booking_with_taxi_option_end_to_end(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=2", json=PLAN).json()
    store = app.state.booking_store
    row = store.one("SELECT packages_json FROM plans WHERE id=?", (plan["plan_id"],))
    pkgs = json.loads(row["packages_json"])
    pk = pkgs[0]
    pk.setdefault("home_plan", {})
    pk["home_plan"]["home_options"] = json.loads(json.dumps(OPTS))
    bd = pk["price"].setdefault("breakdown", [])
    subway = [r for r in bd if str(r.get("name", "")).startswith("귀가 지하철")]
    if not subway:   # 계획에 귀가 지하철 줄이 없으면 하나 넣어 합계와 맞춘다
        bd.append({"name": "귀가 지하철 (막차 가드레일)", "list": 1550, "package": 1550})
        pk["price"]["list_total"] += 1550
        pk["price"]["package_total"] += 1550
    fare = sum(int(r["package"]) for r in bd if str(r.get("name", "")).startswith("귀가 지하철"))
    store.x("UPDATE plans SET packages_json=? WHERE id=?", (json.dumps(pkgs, ensure_ascii=False), plan["plan_id"]))

    base = {"plan_id": plan["plan_id"], "package_id": pk["id"], "party_size": 2, "nickname": "택시"}
    r = c.post("/api/bookings", json=dict(base, home_option=1))
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["price"]["package_total"] == (pk["price"]["package_total"] - fare) * 2
    assert b["package"]["home_choice"]["mode"] == "taxi"
    assert b["package"]["home_plan"]["home_options"][1]["default"] is True
    assert b["package"]["home"]["arrive"] == "23:53"   # 집 도착은 택시 길의 도착
    # 같은 키로 다른 귀가를 보내면 다른 내용이다
    k = {"Idempotency-Key": "hk-1"}
    assert c.post("/api/bookings", json=dict(base, nickname="키", home_option=1), headers=k).status_code == 201
    assert c.post("/api/bookings", json=dict(base, nickname="키", home_option=0), headers=k).status_code == 409
    # 예전 요청(귀가 고르지 않음)은 가격이 그대로다
    r0 = c.post("/api/bookings", json=base)
    assert r0.status_code == 201 and r0.json()["price"]["package_total"] == pk["price"]["package_total"] * 2
    assert c.post("/api/bookings", json=dict(base, home_option=12)).status_code == 422
