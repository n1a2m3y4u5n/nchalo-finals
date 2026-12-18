"""내 예약 티켓용 package.home 과 시연 시각 이동 뒤 last_train 표시 문자열 일치(#126)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def client(app):
    return TestClient(app)


def demo(app):
    o = client(app)
    assert o.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    r = o.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()
    assert r["event_id"].startswith("demo-"), r
    return r


HOME = {"lat": 37.56, "lng": 126.826, "name": "마곡역"}


def _home_pkg(**extra):
    pkg = {"id": "pk1", "stops": [{"kind": "venue", "name": "공연장", "arrive": "2026-12-15T20:00:00+09:00",
                                   "depart": "2026-12-15T20:00:00+09:00", "lat": 37.5, "lng": 127.0},
                                  {"kind": "home", "name": "마곡역", "arrive": "2026-12-15T22:41:30+09:00"}],
           "price": {"list_total": 0, "package_total": 0, "saving": 0}}
    pkg.update(extra)
    return pkg


def test_snapshot_home_present_and_absent():
    """귀가 도착지는 plan 의 home 정거장이 있을 때만 package.home 으로 남는다(지어내지 않는다)."""
    from server.booking import Store, snapshot_package
    store = Store(":memory:")
    snap, _ = snapshot_package(store, "ev-001", _home_pkg(), 1)
    h = snap["home"]  # 확인 10: label·집 가까운 역이 더해진다(막차 정보가 없으면 도착은 집 정거장 시각)
    assert (h["name"], h["label"], h["arrive"], h["arrive_iso"]) == ("마곡역", "집", "22:41", "2026-12-15T22:41:30+09:00")
    assert "stops" in snap and "home_plan" in snap  # 기존 필드 유지
    no_home = _home_pkg()
    no_home["stops"] = no_home["stops"][:1]
    snap, _ = snapshot_package(store, "ev-001", no_home, 1)
    assert "home" not in snap
    with_ll = _home_pkg()
    with_ll["stops"][1].update(lat=37.5602, lng=126.8254)
    snap, _ = snapshot_package(store, "ev-001", with_ll, 1)
    assert (snap["home"]["lat"], snap["home"]["lng"]) == (37.5602, 126.8254)


def test_shift_to_departure_moves_home_arrival():
    from server.booking import shift_to_departure
    pkg = _home_pkg(leave_at="2026-12-15T20:00:00+09:00",
                    home={"name": "마곡역", "arrive": "22:41", "arrive_iso": "2026-12-15T22:41:30+09:00"})
    out = shift_to_departure(pkg, "2026-12-15T20:30:00+09:00")
    assert out["home"] == {"name": "마곡역", "arrive": "23:11", "arrive_iso": "2026-12-15T23:11:30+09:00"}


def test_booking_home_end_to_end(app):
    """집을 넣고 예약하면 package.home 이 계획의 home 정거장과 같고, 집이 없으면 home 키가 없다."""
    d = demo(app)
    c = client(app)
    c.post("/api/session", json={})
    for home in (HOME, None):
        body = {"area": "jamsil", "mode": "event", "event_id": d["event_id"], "party_size": 1}
        if home:
            body["home"] = home
        plan = c.post("/api/plan", json=body).json()
        pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
        home_stop = next((s for s in pkg["stops"] if s["kind"] == "home"), None)
        r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": pkg["id"], "party_size": 1,
                                          "nickname": "집"})
        assert r.status_code == 201, r.text
        b = r.json()
        if home_stop:
            h = b["package"]["home"]
            assert h["name"] == home_stop["name"] and h["label"] == "집"
            hp = b["package"]["home_plan"]
            if hp.get("mode") == "subway":  # 확인 10: 도착 = 막차 + 지하철 이동 + 걸음
                assert h["arrive_iso"] > hp["detail"]["last_train_iso"]
            else:
                assert h["arrive_iso"][:16] == home_stop["arrive"][:16]
            assert h["arrive"] == h["arrive_iso"][11:16]
        else:
            assert "home" not in b["package"]


def test_demo_shift_keeps_last_train_display_and_iso_equal(app):
    """시연 시각 이동 뒤 last_train(표시)과 last_train_iso 의 HH:MM 이 같아야 한다(이전엔 iso 만 움직여 23:59 vs 19:06)."""
    d = demo(app)
    c = client(app)
    plan = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": d["event_id"], "party_size": 1,
                                     "home": HOME}).json()
    seen = 0
    for p in plan["packages"]:
        hp = p["home_plan"]
        det = hp.get("detail")
        if not det:
            continue
        seen += 1
        hm = det["last_train_iso"][11:16]
        assert det["last_train"] == hm and hp["last_train"] == hm, (hp["last_train"], det["last_train_iso"])
        fb = hp.get("fallback")
        if isinstance(fb, dict) and fb.get("last_train_iso"):
            assert fb["last_train"] == fb["last_train_iso"][11:16]
        for leg in p["legs"]:
            if leg.get("mode") == "subway" and leg.get("last_train"):
                assert leg["last_train"] == hm
    assert seen


def test_sync_last_train_unit():
    from server.booking import _sync_last_train
    pkg = {"home_plan": {"last_train": "23:59", "detail": {"last_train": "23:59", "last_train_iso": "2026-12-16T19:06:05+09:00"}},
           "ride_home": {"last_train": {"time": "23:59"}}, "legs": [{"mode": "subway", "last_train": "23:59"}]}
    out = _sync_last_train([pkg])[0]
    assert out["home_plan"]["last_train"] == out["home_plan"]["detail"]["last_train"] == "19:06"
    assert out["ride_home"]["last_train"]["time"] == "19:06" and out["legs"][0]["last_train"] == "19:06"
    bd = {"home_plan": {"last_train": "23:59", "detail": {"last_train": "23:59", "last_train_iso": "2026-12-16T19:06:05+09:00"},
                        "binding": {"last_train": "23:59", "last_train_iso": "2026-12-16T19:06:05+09:00", "chain": [{"station": "a", "last_train": "23:59"}]}}}
    ob = _sync_last_train(bd)["home_plan"]["binding"]
    assert ob["last_train"] == "19:06" and ob["chain"][0]["last_train"] == "19:06"
    none = {"home_plan": {"last_train": None, "detail": None}}
    assert _sync_last_train(none)["home_plan"]["last_train"] is None


def test_demo_shift_patches_times_in_explain_text(app):
    """설명 문장의 막차·마감 시각도 구조화 필드와 같은 ISO 에서 나온 값이어야 한다(#149). 반딧불이 운행 시간은 그대로."""
    d = demo(app)
    plan = client(app).post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": d["event_id"],
                                               "party_size": 1, "home": HOME}).json()
    seen = 0
    for p in plan["packages"]:
        hp = p["home_plan"]
        if hp.get("mode") != "subway":
            continue
        seen += 1
        det = hp["detail"]
        line = next(x for x in p["explain"] if x.startswith("막차 가드레일"))
        assert f"{hp['station']}역 {det['last_train_iso'][11:16]}" in line, line
        assert f"{hp['leave_by'][11:16]}까지 마지막 가게" in line, line
        assert any("반딧불이버스(23:20~05:30" in x for x in p["explain"])
    assert seen


def test_shift_clock_text_unit():
    from server.booking import shift_demo_times
    events = [{"id": "ev-001", "end": "2026-12-15T21:00:00+09:00"}]
    pkgs = [{"home_plan": {"last_train": "23:59", "leave_by": "2026-12-15T23:22:00+09:00",
                           "detail": {"last_train": "23:59", "last_train_iso": "2026-12-15T23:59:40+09:00"}},
             "explain": ["막차는 한성백제역 23:59. 23:22까지 마지막 가게를 나서요", "반딧불이버스(23:20~05:30, 3,000원)"],
             "dispersion": {"why": "23:22 한성백제역에서 마무리", "plan": {"end_times": ["23:15"]}}}]
    out = shift_demo_times(pkgs, events, "2026-12-16T18:20:10+09:00")[0]    # 21:00 -> 18:20:10 (delta -2:39:50)
    assert out["home_plan"]["last_train"] == "21:19"                        # ISO 23:59:40 - 2:39:50 = 21:19:50
    assert out["explain"][0] == "막차는 한성백제역 21:19. 20:42까지 마지막 가게를 나서요"
    assert out["explain"][1] == "반딧불이버스(23:20~05:30, 3,000원)"
    assert out["dispersion"]["why"] == "20:42 한성백제역에서 마무리"
    assert out["dispersion"]["plan"]["end_times"] == ["20:35"]
