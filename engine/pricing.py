"""택시 요금·패키지 가격·동적 할인 (concept §7).

서울 중형택시(2023-02 개정 기준, SPEC 명시):
  기본 4,800원(1.6km), 이후 131m당 100원, 시속 15km 이하 저속 주행 시 30초당 100원(시간·거리 병산),
  심야할증 22~23시·02~04시 20%, 23~02시 40%. 할증은 출발 시각 기준으로 전체 요금에 곱하고 100원 단위 반올림.
저속 시간 추정: 도로망이 없으므로 주행을 '자유 주행 40km/h'와 '저속 8km/h' 두 구간으로 나눠
  총 거리·시간을 만족하는 저속 시간을 푼다(평균 속도가 40km/h 이상이면 저속 0분). 기본거리 몫의 저속 시간은
  기본요금에 포함된 것으로 보고 빼며, 저속 구간 거리는 거리요금에서 뺀다(시간·거리 병산의 근사).

대형(6~10인승) 요금은 **B가 정한 가정치**다(서울 모범·대형 요금 체계를 참고한 근사, 실제와 다를 수 있음):
  기본 7,000원(3km), 151m당 200원, 36초당 200원, 심야할증 22~04시 20%.
"""
from __future__ import annotations

import math

from . import geo

FARES = {
    "중형": {"base": 4800, "base_km": 1.6, "dist_unit_m": 131, "dist_won": 100, "time_unit_s": 30, "time_won": 100,
            "assumption": False},
    # 가정치(B 정의) — 주석 참고
    "대형": {"base": 7000, "base_km": 3.0, "dist_unit_m": 151, "dist_won": 200, "time_unit_s": 36, "time_won": 200,
            "assumption": True},
}
FREE_KMH = 40.0
SLOW_KMH = 8.0


def night_surcharge(depart: str, vehicle: str = "중형") -> float:
    t = geo.parse_iso(depart)
    h = t.hour
    if vehicle == "대형":
        return 0.2 if (h >= 22 or h < 4) else 0.0
    if h == 23 or h < 2:
        return 0.4
    if h == 22 or 2 <= h < 4:
        return 0.2
    return 0.0


def _slow_minutes(distance_km: float, minutes: float) -> float:
    if minutes <= 0 or distance_km <= 0:
        return max(0.0, minutes)
    T = minutes / 60.0
    ts = (FREE_KMH * T - distance_km) / (FREE_KMH - SLOW_KMH)
    return max(0.0, min(T, ts)) * 60.0


def fare_breakdown(distance_km: float, minutes: float, depart: str, vehicle: str = "중형") -> dict:
    v = FARES.get(vehicle) or FARES["중형"]
    distance_km = max(0.0, float(distance_km))
    minutes = max(0.0, float(minutes))
    slow_min = _slow_minutes(distance_km, minutes)
    # 기본요금 구간(1.6km)에 해당하는 몫의 저속 시간은 기본요금에 포함된 것으로 본다
    if distance_km > 0:
        slow_min *= max(0.0, distance_km - v["base_km"]) / distance_km
    slow_km = min(distance_km, SLOW_KMH * slow_min / 60.0)
    charged_km = max(0.0, distance_km - slow_km - v["base_km"])
    dist_units = math.ceil(charged_km * 1000.0 / v["dist_unit_m"] - 1e-9) if charged_km > 0 else 0
    time_units = math.ceil(slow_min * 60.0 / v["time_unit_s"] - 1e-9) if slow_min > 0 else 0
    meter = v["base"] + dist_units * v["dist_won"] + time_units * v["time_won"]
    sur = night_surcharge(depart, vehicle)
    total = int(round(meter * (1.0 + sur) / 100.0)) * 100
    return {"vehicle": vehicle, "meter": meter, "surcharge": sur, "total": total, "slow_min": round(slow_min, 1),
            "dist_units": dist_units, "time_units": time_units, "assumption": v["assumption"]}


def taxi_fare(distance_km: float, minutes: float, depart: str, vehicle: str = "중형") -> int:
    """서울 택시 요금(원). vehicle: '중형' | '대형'(가정치)."""
    return fare_breakdown(distance_km, minutes, depart, vehicle)["total"]


def trip_fare(a, b, depart: str, vehicle: str = "중형") -> dict:
    """좌표 두 점 사이 택시 요금 추정 (haversine × 1.3, 심야 평균 34km/h)."""
    km = geo.taxi_km(a, b)
    mins = geo.taxi_minutes(km)
    return {"distance_km": round(km, 2), "minutes": round(mins, 1),
            "fare": taxi_fare(km, mins, depart, vehicle)}


def price_package(items: list[dict], ride: dict | None) -> dict:
    """items: [{"name","list","package","funded_by"}], ride: {"fare_solo","fare_each",...} | None (1인 기준).

    -> {"list_total","package_total","saving","saving_rate","breakdown":[...]}
    """
    breakdown = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        lst = int(round(float(it.get("list") or 0)))
        pkg = int(round(float(it.get("package") if it.get("package") is not None else lst)))
        row = {"name": it.get("name", "항목"), "list": lst, "package": pkg, "funded_by": it.get("funded_by") or ""}
        if it.get("split"):              # 할인을 낸 곳별 금액(가게·제휴·정책 지원), 숨은 핫플 등급 할인(#651)
            row["split"] = dict(it["split"])
        if it.get("tier"):
            row["tier"] = it["tier"]
        if it.get("voucher"):            # 금액권(#698): 정거장 번호로 액면 바꾸기(voucher.apply_faces)
            row["voucher"] = dict(it["voucher"])
            row["order"] = it.get("order")
        breakdown.append(row)
    if ride and (ride.get("fare_solo") or ride.get("fare_each")):
        solo = int(ride.get("fare_solo") or ride.get("fare_each") or 0)
        each = int(ride.get("fare_each") if ride.get("fare_each") is not None else solo)
        n = ride.get("group_size") or 1
        label = ride.get("name") or (f"귀가 택시 ({n}인 동승, {ride.get('vehicle', '중형')})" if n and n > 1
                                     else "귀가 택시 (단독)")
        breakdown.append({"name": label, "list": solo, "package": each,
                          "funded_by": "요금 분담" if n and n > 1 else ""})
    list_total = sum(b["list"] for b in breakdown)
    package_total = sum(b["package"] for b in breakdown)
    saving = list_total - package_total
    rate = round(saving / list_total, 3) if list_total > 0 else 0.0
    return {"list_total": list_total, "package_total": package_total, "saving": saving,
            "saving_rate": rate, "breakdown": breakdown}


def dynamic_discount(congestion_index: float, alley_potential: float) -> float:
    """가게 할인율 0.0~0.3 (5%p 단위).

    한산할수록(혼잡↓) 가게가 새 손님 확보에 더 투자하고, 잠재력이 높은(덜 뜬) 골목일수록 할인이 커진다.
    d = 0.05 + 0.25·(0.6·(1−혼잡) + 0.4·잠재력/100). 혼잡 0.5·잠재력 60 → 20%.
    """
    ci = geo.clamp(float(congestion_index or 0.0))
    p = geo.clamp(float(alley_potential or 0.0) / 100.0)
    d = 0.05 + 0.25 * (0.6 * (1.0 - ci) + 0.4 * p)
    d = math.floor(d / 0.05 + 0.5) * 0.05
    return round(geo.clamp(d, 0.0, 0.3), 2)
