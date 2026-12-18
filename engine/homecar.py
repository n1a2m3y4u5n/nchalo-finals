"""자차 귀가 비교(#406): home_plan.car = {minutes, distance_km, toll_won, fuel_won, source, approx, from, geometry}.

- 마지막 가게(집 정거장 직전 정거장) → 실제 집(지방이면 q.home_final).
- 길찾기: carplan 에 주입된 길찾기 함수(서버: 카카오모빌리티 directions)가 있으면 1회, 성공하면 source="kakao".
  공개 라우터(OSRM·Valhalla)는 요청 중에 부르지 않는다(막힘·지연, #406).
- 없거나 실패하면 source="estimate": 거리 = 직선 × ROAD_FACTOR, 시간 = 시내 CITY_KM 까지 밤 25km/h, 그 뒤 고속 80km/h.
  통행료 = 고속 구간이 있으면 근사(기본 900원 + km당 45원, toll_approx=true), 없으면 0. 시내만이면 0, 모르면 null.
- 연료비 = 거리 / FUEL_KM_PER_L × FUEL_WON_PER_L (휘발유 근사).
home_mode 와 상관없이 비교용으로만 붙인다(귀가 계획·가격은 바꾸지 않는다).
"""
from __future__ import annotations

from . import carplan, geo

ROAD_FACTOR = 1.3
CITY_KM = 15.0
CITY_KMH = 25.0
HIGHWAY_KMH = 80.0
FUEL_KM_PER_L = 12.0
FUEL_WON_PER_L = 1700
TOLL_BASE_WON = 900
TOLL_PER_KM_WON = 45
TOLL_MIN_KM = 40.0


def _fuel(km: float) -> int:
    return int(round(km / FUEL_KM_PER_L * FUEL_WON_PER_L, -2))


def estimate(a, b) -> dict:
    km = geo.dist_km(geo.latlng(a), geo.latlng(b)) * ROAD_FACTOR
    city = min(km, CITY_KM)
    mins = city / CITY_KMH * 60.0 + max(0.0, km - CITY_KM) / HIGHWAY_KMH * 60.0
    toll = int(round(TOLL_BASE_WON + TOLL_PER_KM_WON * (km - CITY_KM), -2)) if km > TOLL_MIN_KM else 0
    return {"minutes": round(mins), "distance_km": round(km, 1), "toll_won": toll, "toll_approx": km > TOLL_MIN_KM,
            "fuel_won": _fuel(km), "source": "estimate", "approx": True}


_memo: dict = {}


def _kakao(a, b, depart: str | None = None) -> dict | None:
    if carplan._directions is None:
        return None
    k = tuple(round(x, 3) for x in geo.latlng(a) + geo.latlng(b)) + ((str(depart)[:13],) if depart else ())   # 출발 시(時)까지
    if k in _memo:                                      # 같은 출발·집은 한 번만 묻는다(패키지 여럿)
        return dict(_memo[k]) if _memo[k] else None
    if len(_memo) > 512:
        _memo.clear()
    _memo[k] = got = _kakao_call(a, b, depart)
    return dict(got) if got else None


def _kakao_call(a, b, depart: str | None = None) -> dict | None:
    try:
        got = carplan.call_directions(geo.latlng(a), geo.latlng(b), depart)
    except Exception:  # noqa: BLE001 - 실패는 근사로
        return None
    if not got or got.get("distance_m") is None or got.get("duration_s") is None:
        return None
    km = float(got["distance_m"]) / 1000.0
    toll = got.get("toll_won")
    return {"minutes": round(float(got["duration_s"]) / 60.0), "distance_km": round(km, 1),
            "toll_won": int(toll) if toll is not None else None, "toll_approx": False, "fuel_won": _fuel(km),
            "source": "kakao", "approx": False, **({"taxi_won": int(got["taxi_won"])} if got.get("taxi_won") else {}),
            **({"path": got["path"]} if got.get("path") else {})}


def apply(pkg: dict, q: dict) -> dict:
    home = q.get("home_final") or q.get("home")
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    if not home or not isinstance(hp, dict):
        return pkg
    stops = [s for s in pkg.get("stops") or [] if s.get("kind") != "home" and s.get("lat") is not None]
    if not stops:
        return pkg
    a = stops[-1]
    depart = (hp.get("taxi") or {}).get("depart") or hp.get("depart") or a.get("depart")   # 택시 선택지와 같은 출발 시각
    car = _kakao(a, home, depart) or estimate(a, home)
    path = car.pop("path", None)                        # 도로 선은 응답을 키우지 않게 car 에 두지 않고 택시 선택지로만 넘긴다
    if path:
        hp["_taxi_path"] = path
    car["from"] = a.get("name")
    car["geometry"] = None                              # 길 좌표는 길찾기 응답에 없으면 비운다(직선을 지어내지 않음)
    hp["car"] = car
    return pkg
