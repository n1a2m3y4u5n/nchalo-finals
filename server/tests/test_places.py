"""실제 가게 정보(real_place): 패키지 상세 응답에만 붙고 예약·티켓에는 가지 않는다. 네트워크는 쓰지 않는다(모의 호출)."""
from __future__ import annotations

import json
import time
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import places  # noqa: E402
from server.main import create_app  # noqa: E402

SECRET = "test-secret-key-abc123"


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    places.clear_cache()
    yield
    places.clear_cache()


def new_plan(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    r = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": "ev-001", "party_size": 2}).json()
    return c, r


def alley_stops(plan):
    # 놀거리(#activities)는 카카오 로컬에서 받은 장소라 인허가 대조 대상이 아니다
    return [s for p in plan["packages"] for s in p["stops"] if s.get("kind") == "alley" and not s.get("activity")]


def poi_of(stop):
    return places._poi_index()[stop["ref"]]


def test_no_key_falls_back_to_license(app):
    _, plan = new_plan(app)
    stops = alley_stops(plan)
    assert stops
    for s in stops:
        rp = s["real_place"]
        poi = poi_of(s)
        assert rp["source"] == "license" and rp["affiliated"] is False
        assert rp["name"] == poi["name"] and rp["place_url"] is None and rp["phone"] is None
        assert rp["opened_year"] == int(poi["since"][:4])
        assert s["name"] == poi["name"] and not s.get("virtual")  # 정거장 이름은 실제 상호(#225)


def test_stop_names_are_real_names_without_marker(app):
    """#225: 정거장 이름은 실제 상호, '(가상)' 표식은 어디에도 없다."""
    _, plan = new_plan(app)
    for s in alley_stops(plan):
        assert s["name"] == s["real_place"]["name"]
    assert "(가상)" not in json.dumps(plan, ensure_ascii=False)


def test_good_match_uses_kakao(app, monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)
    calls = []

    def fake(name, lat, lng, key, timeout):
        calls.append((name, key))
        return [{"place_name": "엉뚱한 곳", "distance": "10", "category_name": "음식점 > 한식"},
                {"place_name": name, "category_name": "음식점 > 한식 > 육류,고기", "phone": "02-000-0000",
                 "road_address_name": "서울 송파구 어딘가 1", "place_url": "https://place.map.kakao.com/1", "distance": "42"}]
    monkeypatch.setattr(places, "_kakao_search", fake)
    _, plan = new_plan(app)
    stops = alley_stops(plan)
    assert calls and all(k == SECRET for _, k in calls)
    for s in stops:
        rp = s["real_place"]
        assert rp["source"] == "kakao" and rp["category"] == "육류,고기" and rp["phone"] == "02-000-0000"
        assert rp["address"] == "서울 송파구 어딘가 1" and rp["place_url"].startswith("https://place.map.kakao.com")
        assert rp["affiliated"] is False
    assert SECRET not in json.dumps(plan, ensure_ascii=False)


def test_no_confident_match_falls_back(app, monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)
    monkeypatch.setattr(places, "_kakao_search", lambda *a, **k: [
        {"place_name": "전혀 다른 가게", "distance": "20", "place_url": "https://x.example/1"}])
    _, plan = new_plan(app)
    assert all(s["real_place"]["source"] == "license" for s in alley_stops(plan))


def test_far_match_rejected():
    docs = [{"place_name": "같은 이름 가게", "distance": "400"}]
    assert places.best_match(docs, "같은 이름 가게") is None
    assert places.best_match([{"place_name": "같은 이름 가게", "distance": "40"}], "같은이름가게")


def test_timeout_falls_back_quickly(app, monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)
    monkeypatch.setattr(places, "TOTAL_TIMEOUT_S", 0.3)
    monkeypatch.setattr(places, "_kakao_search", lambda *a, **k: time.sleep(3) or [])
    t0 = time.monotonic()
    _, plan = new_plan(app)
    assert time.monotonic() - t0 < 2.5
    stops = alley_stops(plan)
    assert stops and all(s["real_place"]["source"] == "license" for s in stops)


def test_exception_falls_back_and_hides_key(app, monkeypatch, caplog):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)

    def boom(*a, **k):
        raise RuntimeError(f"fail {SECRET}")
    monkeypatch.setattr(places, "_kakao_search", boom)
    _, plan = new_plan(app)
    assert all(s["real_place"]["source"] == "license" for s in alley_stops(plan))
    assert SECRET not in caplog.text


def test_cache_avoids_repeat_calls(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)
    n = []
    monkeypatch.setattr(places, "_kakao_search", lambda *a, **k: n.append(1) or [])
    ref = next(iter(places._poi_index()))
    places.lookup_many([ref])
    places.lookup_many([ref])
    assert len(n) == 1


def test_real_place_absent_from_booking_and_ticket(app, monkeypatch):
    c, plan = new_plan(app)
    assert alley_stops(plan)
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    b = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 2,
                                      "nickname": "심사위원"})
    assert b.status_code == 201, b.text
    b = b.json()
    b = c.post(f"/api/bookings/{b['booking_id']}/pay", json={"method": "virtual"}).json()
    mine = c.get("/api/bookings/me").json()
    for blob in (b, mine):
        text = json.dumps(blob, ensure_ascii=False)
        assert "real_place" not in text
        assert "(가상)" not in text and "가상" not in text
    # 보관된 plan 다시 받기(상세 새로고침)에는 붙는다
    again = c.get(f"/api/plans/{plan['plan_id']}").json()
    assert all("real_place" in s for s in alley_stops(again))


def test_attach_does_not_mutate_input():
    ref = next(iter(places._poi_index()))
    pk = [{"stops": [{"kind": "alley", "ref": ref, "name": "x"}]}]
    out = places.attach_real_places(pk)
    assert "real_place" not in pk[0]["stops"][0] and "real_place" in out[0]["stops"][0]
