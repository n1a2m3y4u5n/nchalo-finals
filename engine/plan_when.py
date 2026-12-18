"""계획 날짜 하나로 정하는 규칙(#633): 어느 요일 시간표를 쓰는지, 실시간 자료를 써도 되는지.

예약은 미리 한다. 코스 시작일(start 의 운행일)이 오늘이 아니면 막차·영업·혼잡은 그 날짜의 시간표·예측으로 셈하고,
실시간 값(따릉이 대수, 지하철 도착, 지금 혼잡)은 시작이 60분 안일 때만 쓴다. 외부 호출을 늘리지 않는다: 이 모듈은 계산만 한다.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from . import bike_live, geo, homeplan

LIVE_SOON_MIN = bike_live.SOON_MIN       # 시작이 지금부터 이 분 안일 때만 실시간
LIVE_PAST_MIN = 12 * 60                  # 시작한 지 이만큼 지나면 그 밤의 실시간은 더 이어 가지 않는다
HORIZON_DAYS = 60                        # 이보다 먼 날짜는 받지 않는다(공휴일표·행사 자료가 그 안에만 있다)
WD_KO = "월화수목금토일"


def day_kind(service_day: date) -> str:
    """운행일 기준: holiday | saturday | sunday | weekday. 공휴일이 토·일보다 앞선다(막차 시간표가 같은 휴일 값)."""
    if service_day in homeplan.KR_HOLIDAYS:
        return "holiday"
    return {5: "saturday", 6: "sunday"}.get(service_day.weekday(), "weekday")


def schedule_label(kind: str) -> str:
    return {"holiday": "공휴일", "saturday": "토요일", "sunday": "일요일"}.get(kind, "평일")


def describe(start, now: datetime | None = None) -> dict:
    """start(ISO)로 그 코스의 날짜 정보.

    date          start 의 달력 날짜(KST, YYYY-MM-DD)
    weekday       요일 한 글자
    day_kind      운행일(04시 전은 전날 밤) 기준 weekday|saturday|sunday|holiday — 막차 시간표를 정한다
    schedule_day  화면 문구: 평일|토요일|일요일|공휴일
    is_future     start 의 날짜가 오늘 이후인가
    minutes_until start 까지 남은 분(지났으면 음수)
    live_ok       실시간 자료를 써도 되는가(시작 60분 안이고, 시작한 지 12시간이 안 됨)
    """
    t = geo.parse_iso(start)
    now = geo.parse_iso(now) if isinstance(now, str) else (now or geo.now_kst())
    sd = homeplan.service_day(t)
    mins = (t - now).total_seconds() / 60.0
    kind = day_kind(sd)
    return {"date": t.date().isoformat(), "weekday": WD_KO[t.date().weekday()], "day_kind": kind,
            "schedule_day": schedule_label(kind), "is_future": t.date() > now.astimezone(geo.KST).date(),
            "minutes_until": round(mins), "live_ok": -LIVE_PAST_MIN <= mins <= LIVE_SOON_MIN}


def live_ok(start, now: datetime | None = None) -> bool:
    try:
        return describe(start, now)["live_ok"]
    except (TypeError, ValueError):
        return False


def default_start(day: str, hhmm: str = "21:00") -> str:
    """날짜만 받았을 때의 시작: 그 날 밤 hhmm(KST)."""
    d = date.fromisoformat(day)
    h, m = (int(x) for x in hhmm.split(":")[:2])
    return geo.iso(datetime(d.year, d.month, d.day, h, m, tzinfo=geo.KST))


def check_range(day: str, now: datetime | None = None) -> str | None:
    """받을 수 없는 날짜면 이유 한 줄, 되면 None. 어제까지는 새벽 넘김 때문에 받는다."""
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return "날짜 형식이 올바르지 않습니다(YYYY-MM-DD)."
    today = (now or geo.now_kst()).astimezone(geo.KST).date()
    if d < today - timedelta(days=1):
        return "지난 날짜입니다."
    if d > today + timedelta(days=HORIZON_DAYS):
        return f"{HORIZON_DAYS}일보다 먼 날짜는 아직 계획할 수 없습니다."
    return None
