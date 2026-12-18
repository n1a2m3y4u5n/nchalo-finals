"""미래 날짜 계획·예약(#633): /api/plan 의 date, 요일별 막차 문구, 실시간 사용 여부, 예약의 course_date, 체크인 날짜 가드."""
from __future__ import annotations

import datetime as dt
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.clock import app_now  # noqa: E402
from server.main import create_app  # noqa: E402

HOME = {"lat": 37.5601, "lng": 126.8372}


@pytest.fixture(scope="module")
def app():
    return create_app()


def next_dow(dow: int, after: int = 2) -> str:
    """오늘+after 일 이후 처음 오는 요일(0=월) 날짜. 내일이 아니라 먼 날짜로 잡아 실시간 구간과 겹치지 않게 한다."""
    d = app_now().date() + dt.timedelta(days=after)
    while d.weekday() != dow:
        d += dt.timedelta(days=1)
    return d.isoformat()


def plan(c, day, **kw):
    r = c.post("/api/plan?k=2", json={"area": "jamsil", "mode": "daily", "date": day, "party_size": 2, "home": HOME, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_date_sets_start_and_day_info(app):
    c = TestClient(app)
    sat = next_dow(5)
    out = plan(c, sat)
    req = out["request"]
    assert req["start"].startswith(f"{sat}T21:00") and req["date"] == sat
    assert req["day_kind"] == "saturday" and req["schedule_day"] == "토요일"
    assert req["is_future"] is True and req["live_ok"] is False   # 먼 날짜: 실시간 자료는 쓰지 않는다
    hp = out["packages"][0]["home_plan"]
    assert hp["schedule_day"] == "토요일" and hp["detail"]["schedule"] == "주말·공휴일"


def test_weekday_vs_saturday_last_train(app):
    c = TestClient(app)
    wed = plan(c, next_dow(2))["packages"][0]["home_plan"]
    sat = plan(c, next_dow(5))["packages"][0]["home_plan"]
    assert wed["schedule_day"] == "평일" and wed["detail"]["schedule"] == "평일"
    assert sat["schedule_day"] == "토요일"
    # 같은 역이면 주말 막차가 평일보다 늦지 않다(밤 기준 분)
    if wed["station"] == sat["station"]:
        night = lambda s: (lambda h, m: (h + 24 if h < 12 else h) * 60 + m)(*map(int, s.split(":")))  # noqa: E731
        assert night(sat["last_train"]) <= night(wed["last_train"])


def test_explicit_start_wins_and_date_follows(app):
    c = TestClient(app)
    day = next_dow(4)
    r = c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "daily", "start": f"{day}T22:30:00+09:00", "home": HOME}).json()
    assert r["request"]["date"] == day and r["request"]["start"].startswith(f"{day}T22:30")


def test_date_out_of_range_is_rejected(app):
    c = TestClient(app)
    past = (app_now().date() - dt.timedelta(days=5)).isoformat()
    far = (app_now().date() + dt.timedelta(days=200)).isoformat()
    for d in (past, far):
        r = c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "daily", "date": d})
        assert r.status_code == 422, (d, r.text)
    assert c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "daily", "date": "내일"}).status_code == 422


def test_today_without_start_keeps_old_behaviour(app):
    c = TestClient(app)
    out = c.post("/api/plan?k=1", json={"area": "jamsil", "mode": "daily", "date": app_now().date().isoformat(), "home": HOME}).json()
    assert out["request"]["is_future"] is False and out["request"]["date"] == app_now().date().isoformat()


def test_booking_keeps_course_date_and_blocks_early_checkin(app):
    c = TestClient(app)
    day = next_dow(5, after=3)
    c.post("/api/session", json={})
    out = plan(c, day)
    pkg = next(p for p in out["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    r = c.post("/api/bookings", json={"plan_id": out["plan_id"], "package_id": pkg["id"], "party_size": 2, "nickname": "날짜"})
    assert r.status_code == 201, r.text
    b = c.post(f"/api/bookings/{r.json()['booking_id']}/pay", json={"method": "virtual"}).json()
    assert b["course_date"] == day and b["package"]["course_date"] == day
    me = c.get("/api/bookings/me").json()["bookings"][0]
    assert me["course_date"] == day
    # 그 날이 아니면 거점 체크인은 막힌다(409 not_today). 거점 PIN 은 저장소에서 바로 읽는다.
    stop = me["package"]["stops"][0]
    pin = app.state.booking_store.one("SELECT pin FROM shops WHERE id=?", (stop["shop_id"],))["pin"]
    shop = TestClient(app)
    assert shop.post("/api/shop/login", json={"shop_id": stop["shop_id"], "pin": pin}).status_code == 200
    r = shop.post("/api/checkins", json={"code": me["code"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_today", r.text
    from server import booking as bk
    assert bk.course_night_of(me["package"]) == day
    assert bk.course_night_of({"stops": [{"eta": f"{day}T00:30:00+09:00"}]}) == (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    assert bk.course_date_of({"stops": [{"eta": f"{day}T00:30:00+09:00"}]}) == day


def test_old_booking_without_course_date_reads_first_stop():
    from server import booking as bk
    assert bk.course_date_of({"stops": [{"eta": "2026-12-15T20:10:00+09:00"}]}) == "2026-12-15"
    assert bk.course_date_of({"stops": []}) is None
