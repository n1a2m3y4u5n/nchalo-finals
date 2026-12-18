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
    assert taxi == [{"name": "귀가 택시 (따로 내요)", "kind": "taxi", "list": 0, "package": 0, "separate_won": 19300, "approx": True, "funded_by": ""}]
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


def test_booking_with_taxi_option_end_to_end(app, monkeypatch):
    monkeypatch.setenv("NCHALO_SHOP_CAPACITY", "0")   # 귀가 선택 시험: 같은 코스를 네 번 예약해도 정원에 막히지 않게(#698)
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


def _car_pkg():
    pkg = _pkg()
    pkg["stops"] = [{"kind": "shop", "name": "마지막 가게", "lat": 37.55, "lng": 126.92, "depart": "2026-12-18T22:50:00+09:00"},
                    {"kind": "home", "name": "집", "arrive": "2026-12-18T23:58:00+09:00"}]
    pkg["home_plan"]["home_options"][0]["depart_at"] = "2026-12-18T23:00:00+09:00"
    pkg["home_plan"]["car"] = {"minutes": 30, "distance_km": 12.6, "toll_won": 0, "fuel_won": 1800, "source": "kakao", "approx": False}
    return pkg


def test_car_option_is_synthesized_and_paid_separately():
    """자차: home_plan.car 로 선택지를 만들어(웹과 같은 규칙) 고르면 귀가 지하철을 빼고 '자차 · 유류·통행료 · 따로 내요' 0원 줄."""
    src = _car_pkg()
    out = apply_home_option(src, 2, "car")   # [지하철, 택시, 자차(만든 것)]
    opts = out["home_plan"]["home_options"]
    assert [o["kind"] for o in opts] == ["fastest", "taxi", "car"] and opts[2]["synthetic"] is True
    assert opts[2]["arrive_at"] == "2026-12-18T23:30:00+09:00"   # 기본 길 출발 23:00 + 30분
    assert [o["default"] for o in opts] == [False, False, True]
    assert out["home_choice"] == {"index": 2, "kind": "car", "mode": "car"}
    car = [r for r in out["price"]["breakdown"] if r.get("kind") == "car"]
    assert car and car[0]["separate_won"] == 1800 and car[0]["minutes"] == 30 and car[0]["package"] == 0
    assert out["price"]["package_total"] == 26950 - 1550
    assert out["stops"][-1]["arrive"] == "2026-12-18T23:30:00+09:00"


def test_kind_wins_when_index_points_elsewhere():
    """번호가 다른 수단을 가리키면(웹·서버 선택지 수가 다를 때) 수단으로 찾는다. 수단이 없으면 그대로."""
    src = _car_pkg()
    assert apply_home_option(src, 0, "car")["home_choice"]["mode"] == "car"
    assert apply_home_option(src, 9, "taxi")["home_choice"]["index"] == 1
    assert apply_home_option(src, 2, "transit")["home_choice"]["index"] == 0
    bare = _pkg()
    assert apply_home_option(bare, None, "car") is bare   # 자차 값이 없으면 바꾸지 않는다


def test_booking_with_car_kind_end_to_end(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=2", json=PLAN).json()
    store = app.state.booking_store
    pkgs = json.loads(store.one("SELECT packages_json FROM plans WHERE id=?", (plan["plan_id"],))["packages_json"])
    pk = pkgs[1]
    pk.setdefault("home_plan", {})["car"] = {"minutes": 41, "fuel_won": 2500, "toll_won": 900, "source": "estimate", "approx": True}
    bd = pk["price"].setdefault("breakdown", [])
    if not any(str(r.get("name", "")).startswith("귀가 지하철") for r in bd):
        bd.append({"name": "귀가 지하철 (막차 가드레일)", "list": 1550, "package": 1550})
        pk["price"]["list_total"] += 1550
        pk["price"]["package_total"] += 1550
    fare = sum(int(r["package"]) for r in bd if str(r.get("name", "")).startswith("귀가 지하철"))
    store.x("UPDATE plans SET packages_json=? WHERE id=?", (json.dumps(pkgs, ensure_ascii=False), plan["plan_id"]))
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pk["id"], "party_size": 1, "nickname": "자차",
                                      "home_option": 5, "home_kind": "car"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["package"]["home_choice"]["mode"] == "car"
    assert b["price"]["package_total"] == pk["price"]["package_total"] - fare
    assert c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pk["id"], "party_size": 1, "nickname": "x",
                                         "home_kind": "bike"}).status_code == 422


def test_car_reuses_taxi_road_path():
    """자차 길찾기 선이 없으면 같은 출발·도착의 택시 도로 선을 쓴다(지도에 곧은 가짜 선 대신)."""
    src = _car_pkg()
    road = [[37.55, 126.92], [37.57, 126.99], [37.60, 127.01]]
    src["home_plan"]["home_options"][1]["path"] = road
    out = apply_home_option(src, 2, "car")
    assert out["home_plan"]["home_options"][2]["path"] == road
