"""집 문 앞까지 (#375 추가): 지하철 귀가의 마지막 구간(내린 역 → 집)을 따로 계산한다.

- 내린 곳: 실제 경로(home_plan.route.sections, ODsay·자체 라우터)가 있으면 마지막 탈것 구간의 끝 좌표·이름,
  없으면(근사) 집에서 가장 가까운 아는 역(transit.json·stations_seoul.json, 집에서 STATION_MAX_KM 안).
- 거리 = 직선 × geo.ROUTE_FACTOR. WALK_MAX_KM(1.2km) 이하면 도보, 넘으면 택시 근사(farhome.taxi_estimate, 잡는 시간
  TAXI_WAIT_MIN 포함). 심야버스 노선 자료가 레포에 없어 버스는 지어내지 않고 문구로만 알린다.
- 실제 경로가 있으면 끝 도보 구간을 택시 구간({"mode":"taxi","path":[내린 곳, 집]})으로 바꾸고, 귀가 구간 분과 집 도착
  시각을 그만큼 고친다. 화면의 도착 시각은 문 앞 기준이다. 막차 마감(leave_by·binding)은 기차 기준 그대로 둔다.
- 결과는 home_plan.last_mile = {mode: "walk"|"taxi", from, distance_km, minutes, fare_won?, approx, note?}.
  지방 집(터미널까지 안내, home_final)과 지하철 귀가가 아닌 패키지는 건드리지 않는다.
"""
from __future__ import annotations

from datetime import timedelta

from . import data, farhome, geo

WALK_MAX_KM = 1.2
STATION_MAX_KM = 5.0
TAXI_WAIT_MIN = 5.0


def _home_leg(pkg: dict):
    stops = pkg.get("stops") or []
    for lg in reversed(pkg.get("legs") or []):
        b = stops[lg["to"] - 1] if 0 < lg.get("to", 0) <= len(stops) else None
        if b is not None and b.get("kind") == "home":
            return lg, b
    return None, None


def _nearest_station(home) -> dict | None:
    rows = list(data.transit()["subway"]) + list(data.seoul_stations()) + list(data.capital_stations())
    best = min(rows, key=lambda s: geo.dist_km(home, s), default=None)
    if best is None or geo.dist_km(home, best) > STATION_MAX_KM:
        return None
    return best


def _alight(hp: dict):
    """(이름, (lat,lng), 끝 도보 분, 실제 경로 여부) 또는 None."""
    r = hp.get("route") or {}
    secs = r.get("sections") if not r.get("approx") else None
    if secs:
        rides = [s for s in secs if s.get("mode") != "walk" and len(s.get("path") or []) > 0]
        if rides:
            z = rides[-1]
            k = max(i for i, s in enumerate(secs) if s is z)
            tail = sum(float(s.get("minutes") or 0) for s in secs[k + 1:] if s.get("mode") == "walk")
            nm = z.get("end") or ""
            if z.get("mode") == "subway" and nm and not nm.endswith("역"):
                nm += "역"
            return nm, tuple(z["path"][-1]), tail, True
    return None


def apply(pkg: dict, q: dict) -> dict:
    home = q.get("home")
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    if not home or q.get("home_final") or not isinstance(hp, dict) or hp.get("mode") != "subway":
        return pkg
    lg, b = _home_leg(pkg)
    if lg is None or lg.get("mode") != "subway":
        return pkg
    h = (float(home["lat"]), float(home["lng"]))
    got = _alight(hp)
    real = got is not None
    if real:
        name, pt, tail_min = got[0], got[1], got[2]
    else:
        st = _nearest_station(h)
        if st is None:
            hp["last_mile"] = None
            return pkg
        name, pt, tail_min = (st.get("name") or "") + ("" if str(st.get("name", "")).endswith("역") else "역"), \
            (float(st["lat"]), float(st["lng"])), None
    km = geo.dist_km(pt, h) * geo.ROUTE_FACTOR
    en = q.get("lang") == "en"
    if km <= WALK_MAX_KM:
        walk = round(geo.walk_minutes(pt, h), 1)
        hp["last_mile"] = {"mode": "walk", "from": name, "distance_km": round(km, 2), "minutes": walk,
                           "approx": not real}
        return pkg
    arrive = geo.parse_iso(b["arrive"])
    at_station = arrive - timedelta(minutes=tail_min if real else 0)
    tx = farhome.taxi_estimate({"lat": pt[0], "lng": pt[1]}, {"lat": h[0], "lng": h[1]}, geo.iso(at_station),
                               surcharge=False)
    t_min = round(tx["minutes"] + TAXI_WAIT_MIN, 1)
    note = ("No night-bus data: estimated as a taxi from the station" if en else
            "심야버스 노선 정보가 없어 내린 역에서 택시로 계산했어요")
    hp["last_mile"] = {"mode": "taxi", "from": name, "distance_km": round(km, 1), "minutes": t_min,
                       "fare_won": tx["fare_won"], "approx": True, "note": note}
    if real:
        secs = hp["route"]["sections"]
        k = max(i for i, s in enumerate(secs) if s.get("mode") != "walk" and len(s.get("path") or []) > 0)
        secs[k + 1:] = [{"mode": "taxi", "minutes": t_min, "distance_m": round(km * 1000), "start": name,
                         "end": q.get("home_name") or ("Home" if en else "집"), "fare_won": tx["fare_won"],
                         "path": [[round(pt[0], 5), round(pt[1], 5)], [round(h[0], 5), round(h[1], 5)]]}]
        delta = t_min - tail_min
    else:
        ride_part = km / 30.0 * 60.0                    # 근사 귀가 분(지하철 30km/h)에 들어 있던 몫을 택시로 바꾼다
        delta = max(0.0, t_min - ride_part)
    lg["minutes"] = round(float(lg.get("minutes") or 0) + delta, 1)
    new = geo.iso(arrive + timedelta(minutes=delta))
    b["arrive"] = b["depart"] = new
    return pkg
