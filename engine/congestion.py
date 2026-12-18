"""앵커·골목 혼잡 예측 (concept §6-2).

index = 평소 시간대 프로파일(평일/주말, 분 단위 선형 보간) + 행사 효과(포화 함수).
- 행사 효과 E(t): 시작 120분 전부터 입장 인파가 선형으로 늘고(최대 0.6), 행사 중 0.6(관객은 안에 있음,
  주변 장소는 ×0.2), 종료 직후 1.1 에서 지수 감소(τ=39분 → 90분 뒤 약 10%).
- 추가 인원 = 관객수 × E(t) × 공간 가중치 w (행사장 1, 주변 장소 exp(-d/0.6km), 역 exp(-d/1.0km)이고
  퇴장 때 ×2, 골목은 ×0.15).
- index = b + (1 − b) · (1 − exp(−추가인원 / base_people))  → 0~1
- 4단계(서울 실시간 도시데이터 AREA_CONGEST_LVL 의미): 여유 <0.30 ≤ 보통 <0.55 ≤ 약간 붐빔 <0.75 ≤ 붐빔
골목(상권 코드)도 받는다: 일반 상권 곡선 × 야간 유동 비중 보정, 행사장 인접 시 유입 반영(휴리스틱).
"""
from __future__ import annotations

import math
import numbers
from datetime import timedelta

from . import data, geo, homeplan

LEVELS = [(0.30, "여유"), (0.55, "보통"), (0.75, "약간 붐빔"), (1.01, "붐빔")]
LEVEL_MSG = {
    "여유": "사람이 몰려있을 가능성이 낮고 붐빔은 거의 느껴지지 않아요.",
    "보통": "사람이 몰려있을 수 있지만 크게 붐비지는 않아요.",
    "약간 붐빔": "사람들이 몰려있을 가능성이 크고 붐빈다고 느낄 수 있어요.",
    "붐빔": "사람들이 몰려있을 가능성이 매우 크고 많이 붐빈다고 느낄 수 있어요.",
}
PRE_RAMP_MIN = 120.0
POST_TAU_MIN = 90.0 / math.log(10.0)     # 90분 후 10%
SPILL_KM = 0.6
STATION_SPILL_KM = 1.0
POST_PEAK = 1.1

# 상권 일반 곡선(골목 프로파일 대체용, 0~1) — 저녁 피크
_GENERIC_ALLEY = [0.18, 0.12, 0.08, 0.05, 0.04, 0.04, 0.06, 0.12, 0.22, 0.28, 0.35, 0.45, 0.62, 0.55,
                  0.45, 0.42, 0.45, 0.55, 0.70, 0.80, 0.78, 0.65, 0.48, 0.30]
_GENERIC_PLACE = [0.10, 0.06, 0.04, 0.03, 0.03, 0.05, 0.12, 0.30, 0.45, 0.42, 0.42, 0.50, 0.58, 0.55,
                  0.55, 0.57, 0.60, 0.68, 0.75, 0.72, 0.60, 0.45, 0.30, 0.18]


def level_of(index: float) -> str:
    for th, name in LEVELS:
        if index < th:
            return name
    return "붐빔"


def _interp(curve: list, dt) -> float:
    if not curve or len(curve) < 24:
        curve = _GENERIC_PLACE
    h = dt.hour + dt.minute / 60.0
    i = int(h) % 24
    j = (i + 1) % 24
    f = h - int(h)
    return float(curve[i]) * (1 - f) + float(curve[j]) * f


def _is_station(p: dict) -> bool:
    return str(p.get("category") or "") == "인구밀집지역" or str(p.get("name") or "").endswith("역")


def _site(code: str) -> dict | None:
    """장소(121곳) 또는 골목(상권 코드)을 공통 형태로."""
    p = data.place(code)
    if p:
        prof = data.hourly_profiles().get(code) or {}
        return {"kind": "place", "code": code, "name": p.get("name"), "lat": p["lat"], "lng": p["lng"],
                "station": _is_station(p), "weekday": prof.get("weekday"), "weekend": prof.get("weekend"),
                "base_people": float(prof.get("base_people") or 20000), "has_profile": bool(prof),
                "method": prof.get("method")}
    a = data.alley(code)
    if a:
        nfs = a.get("night_footfall_share")
        boost = 1.0
        if isinstance(nfs, (int, float)) and nfs > 0:
            boost = max(0.6, min(1.6, nfs / 0.14))
        curve = [min(1.0, v * (boost if 19 <= h <= 23 or h <= 1 else 1.0)) for h, v in enumerate(_GENERIC_ALLEY)]
        stores = float(a.get("stores") or 100)
        return {"kind": "alley", "code": code, "name": a.get("name"), "lat": a["lat"], "lng": a["lng"],
                "station": False, "weekday": curve, "weekend": [min(1.0, v * 1.1) for v in curve],
                "base_people": max(1500.0, stores * 40.0), "has_profile": False,
                "method": "상권 일반 곡선 × 21~24시 유동 비중 보정(휴리스틱)", "night_footfall_share": nfs}
    return None


def _event_effect(ev: dict, t) -> tuple[float, str]:
    try:
        s = geo.parse_iso(ev["start"])
        e = geo.parse_iso(ev["end"])
    except (KeyError, ValueError, TypeError):
        return 0.0, ""
    if t < s - timedelta(minutes=PRE_RAMP_MIN):
        return 0.0, ""
    if t < s:
        m = geo.minutes_between(t, s)
        return 0.6 * (1.0 - m / PRE_RAMP_MIN), f"시작 {m:.0f}분 전 입장 인파"
    if t < e:
        return 0.6, "행사 진행 중"
    m = geo.minutes_between(e, t)
    if m > 240:
        return 0.0, ""
    return POST_PEAK * math.exp(-m / POST_TAU_MIN), f"종료 {m:.0f}분 후 퇴장 인파"


def _relevant_events(site: dict, t, events) -> list[tuple[dict, float, float]]:
    """(event, weight, distance_km). 같은 날·4시간 안의 행사만."""
    if events is None:
        events = data.events()
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        vcode = ev.get("venue_code")
        venue = data.place(vcode) if vcode else None
        if vcode == site["code"]:
            out.append((ev, 1.0, 0.0))
            continue
        if not venue:
            continue
        d = geo.dist_km(site, venue)
        if d > 2.0:
            continue
        w = math.exp(-d / (STATION_SPILL_KM if site["station"] else SPILL_KM))
        if site["kind"] == "alley":
            w *= 0.15
        out.append((ev, w, d))
    return out


def forecast(place_code: str, when: str, events: list[dict] | None = None) -> dict:
    """{"level","index","people_est","drivers"} (+ "message","code","t","method")."""
    site = _site(place_code)
    if site is None:
        raise KeyError(f"알 수 없는 장소/상권 코드: {place_code}")
    t = geo.parse_iso(when)
    weekend = geo.is_weekend(t) or t.date() in homeplan.KR_HOLIDAYS   # 공휴일은 주말 곡선(#633)
    curve = site["weekend"] if weekend else site["weekday"]
    b = geo.clamp(_interp(curve, t))
    base = site["base_people"]
    drivers = [f"{'주말' if weekend else '평일'} {t.hour}시 평소 혼잡 {b:.2f}"
               + (" (시간대 프로파일)" if site["has_profile"] else f" ({site['method'] or '일반 곡선'})")]
    extra = 0.0
    for ev, w, d in _relevant_events(site, t, events):
        eff, why = _event_effect(ev, t)
        if eff <= 0:
            continue
        ww = w
        post = "퇴장" in why
        if site["station"] and post and d > 0:
            ww = min(1.0, w * 2.0)
        if why == "행사 진행 중" and d > 0:
            ww *= 0.2      # 진행 중에는 관객이 행사장 안에 있다
        att = float(ev.get("expected_attendance") or 0)
        add = att * eff * ww
        if add < 0.02 * base:
            continue
        extra += add
        title = ev.get("title") or ev.get("id")
        if d == 0:
            drivers.append(f"행사 '{title}' {why} (예상 관객 {int(att):,}명)")
        else:
            drivers.append(f"인접 행사장 {ev.get('venue_name')}({d:.1f}km) {why} 유입 약 {int(add):,}명")
    s = 1.0 - math.exp(-extra / base) if base > 0 else 0.0
    idx = round(geo.clamp(b + (1.0 - b) * s), 3)
    lvl = level_of(idx)
    if site["kind"] == "alley":
        drivers.append("골목은 일반 상권 곡선 기반 추정치")
    return {"level": lvl, "index": idx, "people_est": int(round(b * base + extra)), "drivers": drivers,
            "message": LEVEL_MSG[lvl], "code": place_code, "t": geo.iso(t), "simulated": True}


def timeline(place_code: str, start: str, hours: int = 6, events=None, step_min: int = 15) -> list[dict]:
    t0 = geo.parse_iso(start)
    n = max(1, int(hours * 60 // step_min))
    out = []
    for i in range(n + 1):
        t = t0 + timedelta(minutes=i * step_min)
        f = forecast(place_code, geo.iso(t), events)
        out.append({"t": f["t"], "level": f["level"], "index": f["index"], "people_est": f["people_est"]})
    return out


def index_at(code: str, t, events=None) -> float:
    """router 용 빠른 경로: 실패하면 0.4."""
    try:
        return forecast(code, geo.iso(t) if not isinstance(t, str) else t, events)["index"]
    except (KeyError, ValueError):
        return 0.4


# ---------------------------------------------------------------------------------------------------
# 콘솔 '실시간 현황' 전용 상대 지수 (#550). forecast()/timeline()/index_at() 는 그대로 두고, 아래 함수만 쓴다.
#
# 문제: forecast() 의 index 는 장소마다 '평소 하루 최고=1' 로 정규화된 프로파일 b 에서 나온다(data/hourly_profiles.json).
#       그래서 퇴근 시간(18시)에는 거점 대부분이 0.98~1.00 이 되어 서로 견줄 수 없다.
# 해법: 콘솔 지수 = 예상 인원(people_est) ÷ 기준 인원.
#       기준 인원 = 같은 지역 거점들이 '그날 밤'(18:00 ~ 다음날 06:00, 한 시간 간격 + 지금)에 가질 예상 인원의 최댓값.
#       인원은 b·base_people(+행사 유입)이라 장소 사이에 견줄 수 있고, 기준을 밤 전체 최댓값으로 잡으므로
#       가장 붐비는 거점·시각만 1.0 이고 나머지는 그 비율로 벌어진다. 0~1 눈금과 단계 문턱(LEVELS)은 그대로 쓴다.
NIGHT_START_H = 18
NIGHT_HOURS = 12


def night_window(when) -> tuple:
    """when 이 속한 '밤'의 [시작, 끝]. 06시 전이면 전날 18시부터, 그 외에는 당일 18시부터 12시간."""
    t = geo.parse_iso(when) if isinstance(when, str) else when
    s = t.replace(hour=NIGHT_START_H, minute=0, second=0, microsecond=0)
    if t.hour < NIGHT_START_H - NIGHT_HOURS:
        s -= timedelta(days=1)
    return s, s + timedelta(hours=NIGHT_HOURS)


def night_reference(codes, when, events=None) -> float:
    """codes(같은 지역 거점들)의 '그날 밤' 최대 예상 인원. 예측이 하나도 없으면 0."""
    t = geo.parse_iso(when) if isinstance(when, str) else when
    s, _e = night_window(t)
    samples = [t] + [s + timedelta(hours=h) for h in range(NIGHT_HOURS + 1)]
    if events is None:
        events = data.events()
    best = 0.0
    for code in codes:
        for ts in samples:
            try:
                best = max(best, float(forecast(code, geo.iso(ts), events)["people_est"]))
            except (KeyError, ValueError):
                break      # 알 수 없는 코드
    return best


def rescale(row: dict, reference_people: float) -> dict:
    """forecast()/timeline() 한 줄을 콘솔용 상대 지수로 바꾼 사본. index = people_est ÷ 기준 인원(0~1).
    원래 값은 index_own 에 남긴다. people_est 가 없거나 기준이 0 이하면 그대로 돌려준다."""
    est = row.get("people_est")
    if isinstance(est, bool) or not isinstance(est, numbers.Real) or reference_people <= 0:
        return dict(row)
    idx = round(geo.clamp(float(est) / reference_people), 3)
    lvl = level_of(idx)
    out = {**row, "index": idx, "index_own": row.get("index"), "level": lvl,
           "scale": "area-night-max", "reference_people": int(round(reference_people))}
    if "message" in row:
        out["message"] = LEVEL_MSG[lvl]
    return out
