"""자차·대리·택시 귀가 (#232, 계약 #230).

home_mode=car  : 막차 가드레일 없음. 마지막 가게 → 차 있는 곳(car_from, 없으면 출발점) 도보 → 집까지 운전.
                 drink=true 면 운전 구간이 대리운전(driver="designated")이고 대리 요금이 가격 항목으로 붙는다.
                 drink=false 면 주점을 동선에 넣지 않는다(route_ok).
home_mode=taxi : 막차 가드레일 없음. 마지막 가게 → 집 택시, 요금은 길찾기 요금(fare.taxi + 통행료).
운전 시간·거리: 주입된 길찾기 함수(서버가 카카오모빌리티 directions 를 꽂는다). 없거나 실패하면
                 직선 × 1.35, 밤 시속 25km 로 계산하고 approx=true.
주차장: 주입된 주차장 함수(서버가 서울시 공영주차장 실시간 정보를 꽂는다)에서 차 있는 곳 가까운 1~2곳.
엔진 테스트는 set_fetchers 로 가짜를 꽂아 네트워크 없이 결정적으로 돈다.
"""
from __future__ import annotations

import inspect
import math
from datetime import timedelta
from typing import Callable

from . import geo, pricing
from .textutil import fmt_dur

HOME_MODES = ("transit", "car", "taxi")
ROAD_FACTOR = 1.35
NIGHT_KMH = 25.0
PARKING_MAX = 2
PARKING_RADIUS_M = 1500

# 대리운전 요금 추정(서울 심야 평균 기준) — 한곳에서만 바꾼다
DESIGNATED_BASE_WON = 15000
DESIGNATED_PER_KM_WON = 1000
DESIGNATED_MIN_WON = 15000
DESIGNATED_CAP_WON = 80000
DESIGNATED_ROUND_WON = 1000

RIDE_PREFIXES = ("귀가", "Shared taxi", "Taxi home", "Subway home")
HOME_EXPLAIN_PREFIXES = ("막차 가드레일", "동승이 취소", "막차 이후", "반딧불이", "같은 방향 동승", "성별을", "귀가:",
                         "Last-train", "If the shared", "After the last", "Bandi", "The Bandi", "No ride-share",
                         "Tell us your", "Ride home")

_directions: Callable | None = None   # (origin(lat,lng), dest(lat,lng)) -> {distance_m, duration_s, taxi_won, toll_won}
_parking: Callable | None = None      # (lat, lng) -> [{name, lat, lng, capacity, available, fee_text}]


def set_fetchers(directions: Callable | None = None, parking: Callable | None = None) -> None:
    global _directions, _parking
    _directions, _parking = directions, parking


def home_mode(q: dict) -> str:
    m = (q.get("raw") or {}).get("home_mode") or "transit"
    return m if m in HOME_MODES else "transit"


def drinking(q: dict) -> bool:
    return (q.get("raw") or {}).get("drink", True) is not False


def no_guard(q: dict) -> bool:
    return home_mode(q) in ("car", "taxi")


def route_ok(q: dict, route: list[dict], legs: list[dict]) -> bool:
    if home_mode(q) == "car" and not drinking(q):
        return not any(n.get("poi_kind") == "bar" for n in route[1:])
    return True


def designated_won(km: float) -> int:
    won = DESIGNATED_BASE_WON + DESIGNATED_PER_KM_WON * max(0.0, km)
    won = min(DESIGNATED_CAP_WON, max(DESIGNATED_MIN_WON, won))
    return int(math.ceil(won / DESIGNATED_ROUND_WON) * DESIGNATED_ROUND_WON)


def call_directions(la, lb, depart_iso: str | None = None):
    """주입된 길찾기 호출. 출발 시각(3번째 인자)을 받는 함수에만 넘긴다(테스트의 2인자 가짜도 그대로 동작)."""
    try:
        takes_depart = len(inspect.signature(_directions).parameters) >= 3
    except (TypeError, ValueError):
        takes_depart = False
    return _directions(la, lb, depart_iso) if takes_depart and depart_iso else _directions(la, lb)


def drive(a, b, depart_iso: str | None = None) -> dict:
    """{"minutes","distance_km","toll_won","fare_taxi_won","approx"}."""
    la, lb = geo.latlng(a), geo.latlng(b)
    got = None
    if _directions is not None:
        try:
            got = call_directions(la, lb, depart_iso)
        except Exception:  # noqa: BLE001 - 길찾기 실패는 근사로
            got = None
    if got and got.get("distance_m") is not None and got.get("duration_s") is not None:
        km, mins = float(got["distance_m"]) / 1000.0, float(got["duration_s"]) / 60.0
        toll = int(got.get("toll_won") or 0)
        fare = int(got["taxi_won"]) + toll if got.get("taxi_won") else pricing.taxi_fare(km, mins, depart_iso) + toll
        return {"minutes": round(mins, 1), "distance_km": round(km, 2), "toll_won": toll, "fare_taxi_won": fare,
                "approx": False}
    km = geo.dist_km(la, lb) * ROAD_FACTOR
    mins = km / NIGHT_KMH * 60.0
    return {"minutes": round(mins, 1), "distance_km": round(km, 2), "toll_won": 0,
            "fare_taxi_won": pricing.taxi_fare(km, mins, depart_iso), "approx": True}


def parking_near(pt) -> list[dict]:
    if _parking is None:
        return []
    lat, lng = geo.latlng(pt)
    try:
        rows = _parking(lat, lng) or []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in rows:
        if r.get("lat") is None or r.get("lng") is None:
            continue
        d = round(geo.dist_km((lat, lng), (float(r["lat"]), float(r["lng"]))) * 1000)
        if d <= PARKING_RADIUS_M:
            out.append({"name": r.get("name"), "distance_m": d, "available": r.get("available"),
                        "capacity": r.get("capacity"), "fee_text": r.get("fee_text"),
                        "lat": float(r["lat"]), "lng": float(r["lng"])})
    out.sort(key=lambda x: (x["distance_m"], str(x["name"])))
    return out[:PARKING_MAX]


# --------------------------------------------------------------------------- 패키지 고치기
def _strip_home(pkg: dict) -> None:
    stops, legs = pkg["stops"], pkg["legs"]
    if stops and stops[-1].get("kind") == "home":
        stops.pop()
        if legs and legs[-1].get("to") == len(stops) + 1:
            legs.pop()


def _add_stop(pkg: dict, stop: dict, leg: dict) -> None:
    stop["order"] = len(pkg["stops"]) + 1
    pkg["stops"].append(stop)
    pkg["legs"].append({"from": stop["order"] - 1, "to": stop["order"], **leg})


def _reprice(pkg: dict, line: dict | None) -> None:
    pr = pkg.get("price") or {}
    br = [b for b in pr.get("breakdown") or [] if not str(b.get("name", "")).startswith(RIDE_PREFIXES)]
    if line:
        br.append(line)
    lt, pt = sum(int(b["list"]) for b in br), sum(int(b["package"]) for b in br)
    pkg["price"] = {**pr, "breakdown": br, "list_total": lt, "package_total": pt, "saving": lt - pt,
                    "saving_rate": round((lt - pt) / lt, 3) if lt > 0 else 0.0}


def _explain(pkg: dict, lines: list[str]) -> None:
    ex = [x for x in pkg.get("explain") or [] if not str(x).startswith(HOME_EXPLAIN_PREFIXES)]
    tail = ex.pop() if ex and str(ex[-1]).startswith(("단품 합계", "Separately")) else None
    pr = pkg["price"]
    if tail is not None:
        tail = (f"단품 합계 {pr['list_total']:,}원 → 패키지 {pr['package_total']:,}원 "
                f"({pr['saving_rate']*100:.0f}% 절감, 1인 기준)" if not tail.startswith("Separately") else
                f"Separately {pr['list_total']:,} KRW → package {pr['package_total']:,} KRW per person "
                f"({pr['saving_rate']*100:.0f}% off)")
    pkg["explain"] = ex + lines + ([tail] if tail else [])


def apply(pkg: dict, q: dict) -> dict:
    mode = home_mode(q)
    if mode == "transit" or not pkg.get("stops"):
        return pkg
    en = q.get("lang") == "en"
    party = max(1, int(q.get("party_size") or 1))
    home = q.get("home")
    _strip_home(pkg)
    last = pkg["stops"][-1]
    depart = last.get("depart")
    t = geo.parse_iso(depart)
    hp: dict = {"mode": mode, "depart": depart, "fallback": None, "detail": None}
    line, ex = None, []
    if mode == "car":
        raw_from = (q.get("raw") or {}).get("car_from")
        car = raw_from if isinstance(raw_from, dict) and raw_from.get("lat") is not None else pkg["stops"][0]
        km = geo.walk_km(last, car)
        walk_min = float(math.ceil(km / geo.WALK_KMH * 60.0))
        t += timedelta(minutes=walk_min)
        _add_stop(pkg, {"kind": "car", "role": "car", "ref": "car", "name": "Your car" if en else "차 있는 곳",
                        "lat": round(float(car["lat"]), 6), "lng": round(float(car["lng"]), 6),
                        "arrive": geo.iso(t), "depart": geo.iso(t), "congestion": None, "item": None},
                  {"mode": "walk", "minutes": walk_min, "distance_km": round(km, 2), "to_car": True,
                   "line": [[last["lat"], last["lng"]], [float(car["lat"]), float(car["lng"])]]})
        designated = drinking(q)
        hp.update({"mode": "designated" if designated else "car", "walk_min": walk_min,
                   "car_from": {"lat": float(car["lat"]), "lng": float(car["lng"])},
                   "parking": parking_near(car)})
        if home:
            dv = drive(car, home, geo.iso(t))
            hp["drive"] = dv
            if designated:
                won = designated_won(dv["distance_km"])
                each = int(math.ceil(won / party / 100.0) * 100)
                hp["designated"] = {"won": won, "km": dv["distance_km"], "per_person_won": each}
                line = {"name": "대리운전" if not en else "Designated driver", "list": each, "package": each,
                        "funded_by": ""}
            _add_home(pkg, q, t, {"mode": "car", "driver": "designated" if designated else "self", **dv})
        ex.append((f"자차 귀가: {last.get('name_ko') or last['name']}에서 차까지 도보 {fmt_dur(walk_min)}"
                   + (f", 대리운전 약 {hp['designated']['won']:,}원({hp['designated']['km']:.1f}km)"
                      if hp.get("designated") else "") + ". 막차 시간에 맞추지 않아요")
                  if not en else f"By car: {walk_min:.0f} min walk to your car"
                  + (", designated driver home" if designated else "") + ". No last-train cut-off.")
    elif home:
        dv = drive(last, home, depart)
        hp["drive"] = dv
        each = int(math.ceil(dv["fare_taxi_won"] / party / 100.0) * 100)
        line = {"name": "귀가 택시" if not en else "Taxi home", "list": each, "package": each, "funded_by": ""}
        _add_home(pkg, q, t, {"mode": "taxi", **dv})
        ex.append(f"택시 귀가: 약 {dv['fare_taxi_won']:,}원, {fmt_dur(dv['minutes'])}. 막차 시간에 맞추지 않아요"
                  if not en else f"Taxi home: about {dv['fare_taxi_won']:,} KRW, {dv['minutes']:.0f} min.")
    pkg["home_plan"] = hp
    if isinstance(pkg.get("ride_home"), dict):
        pkg["ride_home"] = {**pkg["ride_home"], "home_plan": hp}
    pkg["after_last_train"] = False
    pkg.setdefault("meta", {}).update({"home_mode": mode, "drink": drinking(q), "guard": False, "late_reason": None})
    _reprice(pkg, line)
    _explain(pkg, ex)
    return pkg


def _add_home(pkg: dict, q: dict, t, leg: dict) -> None:
    home = q["home"]
    a = pkg["stops"][-1]
    arr = t + timedelta(minutes=leg["minutes"])
    name = q.get("home_name") or ("Home" if q.get("lang") == "en" else "집")
    _add_stop(pkg, {"kind": "home", "role": "home", "ref": "home", "name": name, "lat": home["lat"],
                    "lng": home["lng"], "arrive": geo.iso(arr), "depart": geo.iso(arr), "congestion": None,
                    "item": None},
              {**leg, "line": [[a["lat"], a["lng"]], [home["lat"], home["lng"]]]})
