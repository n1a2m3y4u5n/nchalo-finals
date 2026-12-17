"""#95: 행사 여러 개 — 오늘 밤 목록, 주최사 행사 전환, 같은 밤 행사 합산."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import datetime as dt  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))


@pytest.fixture()
def app():
    return create_app()


def org(app):
    c = TestClient(app)
    assert c.post("/api/organizer/login", json={"code": "test-org"}).status_code == 200
    return c


def demo(app, c=None):
    c = c or org(app)
    return c, c.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()


# ---------------------------------------------------------------- 1. 오늘 밤 목록
def test_tonight_includes_demo_first_with_picker_fields(app):
    c, d = demo(app)
    rows = TestClient(app).get("/api/events?area=jamsil&when=tonight").json()
    assert rows and rows[0]["id"] == d["event_id"]
    r = rows[0]
    for k in ("id", "name", "venue", "end", "area", "virtual", "attendance", "station", "tonight_basis", "night"):
        assert k in r, k
    assert r["virtual"] is True and r["tonight_basis"] == "tonight" and r["area"] == "jamsil"
    assert r["station"] == "올림픽공원"
    assert all(x["area"] == "jamsil" for x in rows)
    assert not any(x["id"].startswith("vx-") for x in rows)  # 가상 동반 행사는 예약 후보가 아니다


def test_tonight_order_is_stable(app):
    demo(app)
    c = TestClient(app)
    a = [x["id"] for x in c.get("/api/events?area=jamsil&when=tonight").json()]
    b = [x["id"] for x in c.get("/api/events?area=jamsil&when=tonight").json()]
    assert a == b


def test_tonight_falls_back_to_nearest_upcoming_without_demo(app):
    rows = TestClient(app).get("/api/events?area=jamsil&when=tonight").json()
    if not rows:
        pytest.skip("샘플 행사가 모두 지났다")
    assert all(r["tonight_basis"] in ("tonight", "nearest_upcoming") for r in rows)
    assert len({r["night"] for r in rows}) == 1  # 한 밤의 행사만


def test_tonight_unknown_when_rejected_and_plain_list_unchanged(app):
    c = TestClient(app)
    assert c.get("/api/events?when=week").status_code == 422
    plain = c.get("/api/events?area=jamsil").json()
    assert plain and "virtual" in plain[0] and "title" in plain[0]
    assert {e["id"] for e in plain} >= {"ev-001", "ev-002"}


def test_virtual_flag_marks_samples_not_real(app):
    plain = TestClient(app).get("/api/events").json()
    by = {e["id"]: e for e in plain}
    assert by["ev-002"]["virtual"] is True
    real = [e for e in plain if e.get("source") == "seoul-culture"]
    assert real and all(e["virtual"] is False for e in real)


# ---------------------------------------------------------------- 2. 주최사 행사 전환
def test_organizer_events_lists_switcher_and_default(app):
    c, d = demo(app)
    r = c.get("/api/organizer/events").json()
    assert r["area"] == "jamsil" and r["default_event_id"] == d["event_id"]
    assert r["events"][0]["id"] == d["event_id"]
    assert "concurrent_events" in r["events"][0]


def test_organizer_events_requires_login(app):
    assert TestClient(app).get("/api/organizer/events").status_code == 403


def test_live_defaults_to_demo_and_accepts_event_id(app):
    c, d = demo(app)
    a = c.get("/api/organizer/live").json()
    assert a["event"]["event_id"] == d["event_id"]
    b = c.get("/api/organizer/live?event_id=ev-002").json()
    assert b["event"]["event_id"] == "ev-002" and b["event"]["is_demo"] is False
    assert b["bookings"]["total"] == 0


def test_live_rejects_event_of_other_area_and_unknown(app):
    c, d = demo(app)
    r = c.get("/api/organizer/live?event_id=ev-101")  # 마포 행사
    assert r.status_code == 422 and "event_not_in_area" in r.text, r.text
    assert c.get("/api/organizer/live?event_id=nope").status_code == 404
    assert c.post("/api/organizer/departures", json={"event_id": "ev-101"}).status_code == 422


def test_live_without_demo_needs_event_id(app):
    c = org(app)
    assert c.get("/api/organizer/live").status_code == 404
    assert c.get("/api/organizer/live?event_id=ev-002").status_code == 200


def test_departures_default_event_is_demo(app):
    c, d = demo(app)
    r = c.post("/api/organizer/departures", json={"sections": 4}).json()
    assert r["event_id"] == d["event_id"] and "concurrent_events" in r


# ---------------------------------------------------------------- 3. 같은 밤 합산
def test_live_exposes_concurrent_events(app):
    c, d = demo(app)
    live = c.get("/api/organizer/live").json()
    conc = {x["id"]: x for x in live["concurrent_events"]}
    assert len(conc) == 2 and all(k.startswith("vx-") for k in conc)
    for x in conc.values():
        assert {"id", "name", "end", "attendance"} <= set(x) and x["virtual"] is True
    hall = next(x for x in conc.values() if "올림픽홀" in x["name"])
    park = next(x for x in conc.values() if "야구장" in x["name"])
    assert hall["shared_station"] is True and hall["counted"] is True       # 같은 올림픽공원역
    assert park["shared_station"] is False and park["counted"] is False     # 종합운동장역: 목록에만
    assert "vx-" + d["event_id"][5:] + "-hall" == hall["id"]
    assert live["station_forecast"]["concurrent_included"] == [hall["id"]]


def test_concurrent_window_and_symmetry(app):
    c, d = demo(app)
    # 종합운동장역 행사(야구장)에서 보면 KSPO 와는 역이 달라 합산 대상이 아니다
    park_id = next(x["id"] for x in c.get("/api/organizer/live").json()["concurrent_events"] if "야구장" in x["name"])
    live = c.get(f"/api/organizer/live?event_id={park_id}").json()
    ids = {x["id"]: x for x in live["concurrent_events"]}
    assert d["event_id"] in ids and ids[d["event_id"]]["counted"] is False
    assert live["event"]["is_demo"] is True and live["sections"]  # 동반 행사도 자기 계획을 가진다
    # 행사 하나뿐인 일반 행사에는 같은 밤 행사가 없다
    assert c.get("/api/organizer/live?event_id=ev-002").json()["concurrent_events"] == []


def test_exit_waves_with_concurrent_raises_queue(app, monkeypatch):
    # 시연 행사는 '지금 + 20분'에 끝난다. 실행 시각에 따라 결과가 달라지지 않도록 시계를 밤으로 고정한다.
    from server import booking
    monkeypatch.setattr(booking, "now", lambda: dt.datetime(2026, 12, 17, 21, 0, tzinfo=KST))
    c, d = demo(app)
    assert d["end_time"].startswith("2026-12-17T21:20")
    base = {"event_id": d["event_id"], "sections": 6}
    a = c.post("/api/exit-waves", json=base).json()
    b = c.post("/api/exit-waves", json={**base, "with_concurrent": True}).json()
    assert a["concurrent_applied"] is False and b["concurrent_applied"] is True
    assert len(a["concurrent_events"]) == 2 == len(b["concurrent_events"])
    assert b["concurrent"]["counted"] == 1 and a.get("concurrent") is None
    assert b["all_at_once"]["queue_max"] > a["all_at_once"]["queue_max"]
    assert b["attendance"] == a["attendance"] == 15000  # 이 행사 인원은 그대로, 다른 행사 인원은 역 부하로만 더해진다


def test_daytime_demo_event_queue_below_attendance(app, monkeypatch):
    # 낮 시연(10:20 종료): 05:30 첫차 이후라 역 용량이 0이 아니므로 대기가 전원보다 작다
    from server import booking
    monkeypatch.setattr(booking, "now", lambda: dt.datetime(2026, 12, 17, 10, 0, tzinfo=KST))
    c, d = demo(app)
    assert d["end_time"].startswith("2026-12-17T10:20")
    r = c.post("/api/exit-waves", json={"event_id": d["event_id"], "sections": 6}).json()
    assert r["attendance"] == 15000 and r["all_at_once"]["queue_max"] < 15000


def test_exit_waves_unknown_demo_id_still_404_and_plain_unchanged(app):
    c = TestClient(app)
    assert c.post("/api/exit-waves", json={"event_id": "demo-0000"}).status_code in (400, 404)
    r = c.post("/api/exit-waves", json={"venue_code": "POI109", "event_id": "ev-002"}).json()
    assert r["event_id"] == "ev-002" and r["concurrent_events"] == [] and "concurrent_applied" in r


def test_demo_advance_moves_companions(app):
    c, d = demo(app)
    before = {x["id"]: x["end"] for x in c.get("/api/organizer/live").json()["concurrent_events"]}
    c.post("/api/organizer/demo/advance", json={"to": "end"})
    live = c.get("/api/organizer/live").json()
    after = {x["id"]: x["end"] for x in live["concurrent_events"]}
    assert set(before) == set(after)
    # 상대 시각 차이(offset)는 유지
    assert {x["id"]: x["offset_min"] for x in live["concurrent_events"]} == {"vx-" + d["event_id"][5:] + "-hall": -10.0,
                                                                              "vx-" + d["event_id"][5:] + "-ballpark": 20.0}


def test_companions_replaced_on_reset_and_not_bookable(app):
    c, d = demo(app)
    c2, d2 = demo(app, c)
    ids = [x["id"] for x in c.get("/api/organizer/live").json()["concurrent_events"]]
    assert len(ids) == 2 and len(set(ids)) == 2
    r = TestClient(app).post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": ids[0], "party_size": 2})
    assert r.status_code >= 400  # 가상 동반 행사로는 예약 계획을 만들 수 없다


# ---------------------------------------------------------------- 엔진
def test_engine_concurrent_adds_load_only_for_shared_station():
    from engine import exitwave as x
    end = "2026-12-16T22:10:00+09:00"
    base = x.plan_exit_waves("POI127", 15000, end, 6, event_id="ev-001")
    hall = {"id": "h", "title": "홀", "venue_code": "POI127", "lat": 37.5206, "lng": 127.1262, "attendance": 2400,
            "end_time": "2026-12-16T22:00:00+09:00"}
    park = {"id": "p", "title": "야구장", "venue_code": "POI109", "lat": 37.5122, "lng": 127.0719, "attendance": 24000,
            "end_time": "2026-12-16T22:20:00+09:00"}
    out = x.plan_exit_waves("POI127", 15000, end, 6, event_id="ev-001", concurrent=[hall, park])
    rows = {e["id"]: e for e in out["concurrent"]["events"]}
    assert rows["h"]["shared_station"] is True and rows["p"]["shared_station"] is False
    assert out["concurrent"]["counted"] == 1
    assert out["all_at_once"]["queue_max"] > base["all_at_once"]["queue_max"]
    only_other = x.plan_exit_waves("POI127", 15000, end, 6, event_id="ev-001", concurrent=[park])
    assert only_other["all_at_once"] == base["all_at_once"]  # 다른 역 행사는 값을 바꾸지 않는다
    assert base["concurrent"] is None


def test_engine_concurrent_is_time_aligned():
    """같은 행사라도 종료 시각이 멀수록 겹침이 줄어 줄이 덜 늘어난다."""
    from engine import exitwave as x
    end = "2026-12-16T22:10:00+09:00"

    def peak(end_o):
        o = {"id": "o", "title": "o", "venue_code": "POI127", "lat": 37.5206, "lng": 127.1262, "attendance": 8000,
             "end_time": end_o}
        return x.plan_exit_waves("POI127", 15000, end, 6, event_id="ev-001", concurrent=[o])["all_at_once"]["queue_max"]

    near, far = peak("2026-12-16T22:10:00+09:00"), peak("2026-12-16T23:05:00+09:00")
    assert near > far


def test_live_has_exit_forecast_with_interval(app):
    """#274: 귀가 총량 예측(ml.exit_total)과 80·90% 구간. 학습하지 않은 장소는 None."""
    c, d = demo(app)
    b = c.get("/api/organizer/live?event_id=ev-002").json()   # POI109 잠실종합운동장
    f = b["exit_forecast"]
    assert f and f["model"] == "exit-total-0.1" and f["stage"] == "day_before"
    assert f["lo80"] <= f["total"] <= f["hi80"] and f["lo90"] <= f["lo80"]
