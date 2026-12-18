"""계획 날짜 규칙(#633): 요일별 막차 시간표, 영업일, 혼잡 곡선, 실시간 자료 사용 범위."""
from __future__ import annotations

from datetime import timedelta

from engine import activities, bike_live, congestion, data, geo, homeplan, live_transit, plan_when, router

NOW = geo.parse_iso("2026-12-18T21:00:00+09:00")      # 금요일 밤
STATION = {"name": "테스트역", "last_train": "00:30", "last_train_weekend": "00:10", "lat": 37.5, "lng": 127.0}


def at(day: str, hhmm: str = "22:00"):
    return geo.parse_iso(f"{day}T{hhmm}:00+09:00")


def test_day_kind_and_labels():
    kinds = {d: plan_when.describe(f"{d}T21:00:00+09:00", NOW)["schedule_day"]
             for d in ("2026-12-21", "2026-12-19", "2026-12-20", "2026-12-25")}
    assert kinds == {"2026-12-21": "평일", "2026-12-19": "토요일", "2026-12-20": "일요일", "2026-12-25": "공휴일"}
    w = plan_when.describe("2026-12-19T21:20:00+09:00", NOW)
    assert (w["date"], w["weekday"], w["is_future"]) == ("2026-12-19", "토", True)
    # 토요일 00:30 은 금요일 밤의 연장이라 평일 시간표
    assert plan_when.describe("2026-12-19T00:30:00+09:00", NOW)["day_kind"] == "weekday"


def test_last_train_weekday_vs_saturday_vs_holiday():
    def last(day):
        deps, kind = homeplan.station_departures(STATION, at(day, "22:00"))
        return geo.hhmm(deps[0][1]), kind
    assert last("2026-12-21") == ("00:30", "weekday")      # 월
    assert last("2026-12-19") == ("00:10", "weekend")      # 토
    assert last("2026-12-20") == ("00:10", "weekend")      # 일
    assert last("2026-12-25") == ("00:10", "weekend")      # 공휴일(금)
    # 토요일 새벽 00:20 은 금요일 밤: 평일 시간표
    assert homeplan.station_departures(STATION, at("2026-12-19", "00:20"))[1] == "weekday"


def test_plan_uses_that_days_timetable():
    req = {"area": "jamsil", "mode": "daily", "party_size": 2, "home": {"lat": 37.56, "lng": 126.83}}
    wed = router.plan_packages({**req, "start": "2026-12-23T21:00:00+09:00"}, k=1)[0]["home_plan"]
    sat = router.plan_packages({**req, "start": "2026-12-19T21:00:00+09:00"}, k=1)[0]["home_plan"]
    assert (wed["schedule_day"], wed["schedule"]) == ("평일", "평일")
    assert (sat["schedule_day"], sat["schedule"]) == ("토요일", "주말·공휴일")


def test_opening_days_follow_the_date():
    spot = {"kind": "exhibit", "closed_dow": [0], "start_date": "2026-12-20", "end_date": "2026-12-31"}   # 월요일 휴무, 12-20~31
    assert not activities.open_on(spot, at("2026-12-28", "20:00"))        # 월
    assert not activities.open_on(spot, at("2026-12-29", "00:30"))        # 화 00:30 은 월요일 밤
    assert activities.open_on(spot, at("2026-12-26", "20:00"))            # 토
    assert not activities.open_on(spot, at("2026-12-19", "20:00"))        # 기간 전
    assert not activities.open_on(spot, at("2027-01-02", "20:00"))        # 기간 뒤
    # 마감 시각은 시작한 밤의 날짜에 붙는다
    _o, _l, close = activities.window({"kind": "karaoke"}, at("2026-12-26", "21:00"))
    assert close.date() >= at("2026-12-26").date()


def test_congestion_uses_weekend_curve_on_holiday():
    found = None
    for code in list(data.hourly_profiles())[:30]:
        try:
            wk = congestion.forecast(code, "2026-12-24T22:00:00+09:00", [])
            we = congestion.forecast(code, "2026-12-26T22:00:00+09:00", [])
        except KeyError:
            continue
        if wk["index"] != we["index"]:
            found = (code, wk["index"], we["index"])
            break
    assert found, "평일·토요일 곡선이 다른 거점을 찾지 못함"
    code, wk, we = found
    hol = congestion.forecast(code, "2026-12-25T22:00:00+09:00", [])      # 금요일 공휴일 = 주말 곡선
    assert hol["index"] == we and hol["drivers"][0].startswith("주말")


def test_realtime_only_within_60_minutes():
    soon = plan_when.describe("2026-12-18T21:40:00+09:00", NOW)
    far = plan_when.describe("2026-12-19T21:00:00+09:00", NOW)
    assert soon["live_ok"] and not soon["is_future"]
    assert not far["live_ok"] and far["is_future"]
    assert plan_when.describe("2026-12-18T22:10:00+09:00", NOW)["live_ok"] is False     # 70분 뒤


def test_bike_live_hint_off_for_future(monkeypatch):
    monkeypatch.setattr(bike_live, "enabled", lambda: True)
    now = geo.now_kst()
    assert router._live_hint(now + timedelta(minutes=30)) is not None
    assert router._live_hint(now + timedelta(days=1)) is None
    assert router._live_hint(now + timedelta(days=9, hours=3)) is None


def test_future_plan_never_asks_live_subway():
    calls = []

    def fetch(station):
        calls.append(station)
        return {"fallback": False, "trains": []}
    live_transit.set_fetcher(fetch)
    try:
        start = geo.iso(geo.now_kst() + timedelta(days=3))
        pk = router.plan_packages({"area": "jamsil", "mode": "daily", "start": start, "party_size": 2,
                                   "home": {"lat": 37.56, "lng": 126.83}}, k=1)[0]
    finally:
        live_transit.set_fetcher()
    assert calls == []
    assert not any(lg.get("live") for lg in pk["legs"])
    assert not any("bike_from_avail" in lg for lg in pk["legs"])


def test_date_range_check():
    assert plan_when.check_range("2026-12-19", NOW) is None
    assert plan_when.check_range("2026-12-17", NOW) is None          # 어제는 새벽 넘김용으로 받는다
    assert plan_when.check_range("2026-12-10", NOW)
    assert plan_when.check_range("2027-02-10", NOW) is None
    assert plan_when.check_range("2027-04-01", NOW)
    assert plan_when.check_range("abc", NOW)
