"""여행 중 재계획 (컨시어지 '밤 동안 도와주기', 이슈 #276).

예약이 확정된 뒤 남은 일정을 지금 위치·시각에서 다시 짠다. 엔진은 네트워크를 모르고, 길찾기는 이미 꽂혀 있는 훅만 쓴다
(engine.transit_route 의 ODsay 함수, engine.carplan 의 카카오 길찾기). 훅이 없거나 실패하면 거리 근사이고 결과에 approx=true 가 붙는다.

replan(req) -> {"now", "position", "current", "options":[…], "notes":[…]}
  req: area, now(ISO), position{lat,lng}, remaining[{name, kind, lat, lng, dwell?}], home{lat,lng,name}|None,
       options{walk_only, replace_stop_kind, replace_index, add_stop_kind, mode, home_mode}
  options 는 최대 2개이고, 각 안은 막차를 탈 수 있는 안만 남긴다(역에 막차 MIN_MARGIN_MIN 분 전까지 도착).
  안마다 stops·arrive_home·last_train_margin_min(= 역 도착 뒤 막차까지 남는 분)을 계산한다. 상태를 바꾸지 않는다(제안만).

compare_modes(req) -> {"to", "items":[{mode, minutes, fare_won?, approx, arrive, last_train_margin_min?}], "now"}
  req: area, now, position, to{name, lat, lng, kind:"stop"|"home"}, after[남은 뒤 정류장], home, home_mode
  도보·따릉이·지하철(대중교통)·택시를 한 번에 비교한다. 따릉이는 대여소 위치만 알고 대수는 모르므로 항상 approx.

막차 규칙은 engine.homeplan 의 것을 그대로 쓴다(역 도착 여유 BUFFER_MIN=30분, 먼 집은 환승 여유). 여기서 '탈 수 있다'는
역 도착이 막차보다 MIN_MARGIN_MIN 분 이상 앞서는 것이고, margin >= BUFFER_MIN 이면 buffer_ok 이다.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from . import activities, alley_score, carplan, data, geo, homeplan, router
from . import transit_route as route_hook

MIN_MARGIN_MIN = 10          # 역에 막차 10분 전까지는 닿아야 '탈 수 있다' — 가정
WALK_RADIUS_KM = 0.8         # 걸어서 갈 교체 후보 직선 반경(도보 약 14분)
NEAR_RADIUS_KM = 1.6
MAX_OPTIONS = 2
POOL = 6                     # 후보 풀(종류별 거리순 상위)
TRANSIT_WAIT_MIN = 5.0       # 근사 대중교통의 승강장 대기 — 가정
SUBWAY_KMH = 30.0            # 근사 지하철 표정 속도 — 가정
TAXI_PICKUP_MIN = 3.0
BIKE_STATION_KM = 0.6
ACCESS_MAX_KM = 1.5          # 근사 지하철: 출발·도착 어느 쪽이든 역이 이보다 멀면 거리 근사로 바꾼다
BIKE_PASS_WON = 1000         # router 의 '따릉이 1시간권' 가격과 같다
KINDS = ("restaurant", "bar", "cafe", "dessert",
         "karaoke", "boardgame", "escape", "game", "bowling", "billiards", "comic", "photo", "cinema",
         "climbing", "vr", "screen_baseball", "crane", "craft", "pingpong")   # 놀거리(#activities)
KIND_KO = {"restaurant": "식당", "bar": "술집", "cafe": "카페", "dessert": "디저트 가게", "spot": "명소"}
MODES = tuple(m for m in ("walk", "bike", "subway", "taxi") if m != "bike" or router.BIKES)   # 따릉이를 끄면 비교에서도 뺀다(12-19)
MODE_KO = {"walk": "도보", "bike": "따릉이", "subway": "지하철", "bus": "버스", "taxi": "택시"}


# =========================================================================== 도우미
def _ll(p) -> tuple[float, float]:
    return geo.latlng(p)


def _hhmm(t: datetime | None) -> str | None:
    return geo.hhmm(t) if t is not None else None


def _walk_min(a, b) -> float:
    return float(math.ceil(geo.walk_minutes(a, b)))


def _point(p) -> dict | None:
    try:
        lat, lng = _ll(p)
    except (KeyError, TypeError, ValueError):
        return None
    return {"lat": lat, "lng": lng}


def _scored(area: str) -> dict:
    try:
        return {str(a["code"]): a for a in alley_score.scored_alleys(area)}
    except Exception:  # noqa: BLE001 - 골목 점수가 없으면 거리만으로 고른다
        return {}


# =========================================================================== 이동 수단 비교
def _bike_item(area: str, a, b) -> dict | None:
    sa, da = router._bike_near(area, _ll(a))
    sb, db = router._bike_near(area, _ll(b))
    if not (sa and sb) or sa is sb or da > BIKE_STATION_KM or db > BIKE_STATION_KM:
        return None
    ride_km = geo.walk_km(sa, sb)
    m = ride_km / geo.BIKE_KMH * 60.0 + geo.BIKE_DOCK_MIN + (da + db) * geo.ROUTE_FACTOR / geo.WALK_KMH * 60.0
    return {"mode": "bike", "minutes": float(math.ceil(m)), "fare_won": BIKE_PASS_WON, "approx": True,
            "note": f"{sa.get('name')} → {sb.get('name')} (대여소 위치만 알고 남은 대수는 몰라요)"}


def _transit_item(area: str, a, b, depart: datetime) -> dict | None:
    """ODsay 경로(훅) → 없으면 가까운 역 두 곳 사이 근사."""
    fetch = route_hook._fetch
    if fetch is not None:
        try:
            res = fetch(_ll(a), _ll(b), geo.iso(depart))
        except Exception:  # noqa: BLE001 - 길찾기 실패는 근사로
            res = None
        paths = [p for p in (res or {}).get("paths") or [] if p.get("total_min") is not None]
        if paths:
            from . import live_transit
            best = min(paths, key=lambda p: float(p["total_min"]))
            has_sub = any(s.get("mode") == "subway" for s in best.get("sections") or [])
            item = {"mode": "subway" if has_sub else "bus",
                    "minutes": float(math.ceil(float(best["total_min"]) + live_transit.ASSUMED_WAIT_MIN)),
                    "approx": False}
            if best.get("fare_won"):
                item["fare_won"] = int(best["fare_won"])
            return item
    stations = data.seoul_stations() or data.subway(area, margin_km=3.0)
    if not stations:
        return None
    sa = min(stations, key=lambda s: geo.dist_km(a, s))
    sb = min(stations, key=lambda s: geo.dist_km(b, s))
    if sa is sb or max(geo.dist_km(a, sa), geo.dist_km(b, sb)) > ACCESS_MAX_KM:
        km = geo.dist_km(a, b) * geo.ROUTE_FACTOR   # 역이 멀면 거리만으로 근사
        return {"mode": "subway", "minutes": float(math.ceil(TRANSIT_WAIT_MIN + 10.0 + km / SUBWAY_KMH * 60.0)),
                "approx": True, "note": "직선거리 근사"}
    m = (_walk_min(a, sa) + TRANSIT_WAIT_MIN + geo.dist_km(sa, sb) * geo.ROUTE_FACTOR / SUBWAY_KMH * 60.0
         + _walk_min(sb, b))
    return {"mode": "subway", "minutes": float(math.ceil(m)), "approx": True,
            "note": f"{sa.get('name')}역 → {sb.get('name')}역 거리 근사"}


def _taxi_item(a, b, depart: datetime) -> dict:
    d = carplan.drive(_ll(a), _ll(b), geo.iso(depart))
    return {"mode": "taxi", "minutes": float(math.ceil(float(d["minutes"]) + TAXI_PICKUP_MIN)),
            "fare_won": int(d["fare_taxi_won"]), "approx": bool(d["approx"])}


def mode_item(area: str, a, b, mode: str, depart: datetime) -> dict | None:
    if mode == "walk":
        return {"mode": "walk", "minutes": _walk_min(a, b), "approx": True}
    if mode == "bike":
        return _bike_item(area, a, b)
    if mode in ("subway", "bus"):
        return _transit_item(area, a, b, depart)
    if mode == "taxi":
        return _taxi_item(a, b, depart)
    return None


def mode_items(area: str, a, b, depart: datetime) -> list[dict]:
    out = []
    for m in MODES:
        it = mode_item(area, a, b, m, depart)
        if it is not None:
            out.append(it)
    return out


# =========================================================================== 귀가 구간·막차
def home_leg(area: str, cur, t_depart: datetime, home: dict | None, home_mode: str = "subway") -> dict:
    """마지막 정류장(cur)을 t_depart 에 떠나 집으로 가는 구간. subway 면 막차 여유(역 도착 → 막차 분)를 계산한다.

    {mode, ok, station?, last_train?, leave_by?, walk_min?, station_arrive?, margin_min?, buffer_ok?, arrive_home?, minutes?,
     fare_won?, approx}"""
    home_ll = (float(home["lat"]), float(home["lng"])) if home else None
    if home_mode == "taxi":
        if home_ll is None:
            return {"mode": "taxi", "ok": None, "approx": True, "arrive_home": None}
        it = _taxi_item(cur, home_ll, t_depart)
        return {"mode": "taxi", "ok": True, "minutes": it["minutes"], "fare_won": it["fare_won"],
                "arrive_home": t_depart + timedelta(minutes=it["minutes"]), "approx": it["approx"], "margin_min": None}
    lr = homeplan.last_ride(area, {"lat": _ll(cur)[0], "lng": _ll(cur)[1]}, {"lat": home_ll[0], "lng": home_ll[1]}
                            if home_ll else None, t_depart)
    if lr is None:
        return {"mode": "subway", "ok": None, "approx": True, "arrive_home": None, "margin_min": None}
    arrive_st = t_depart + timedelta(minutes=float(lr["walk_min"]))
    margin = int(math.floor(geo.minutes_between(arrive_st, lr["last_train"])))
    out = {"mode": "subway", "ok": margin >= MIN_MARGIN_MIN, "station": lr["station"], "last_train": lr["last_train"],
           "leave_by": lr["leave_by"], "walk_min": lr["walk_min"], "station_arrive": arrive_st, "margin_min": margin,
           "buffer_ok": margin >= homeplan.BUFFER_MIN, "arrive_home": None, "approx": True}
    if home_ll is not None:
        it = _transit_item(area, cur, home_ll, t_depart)
        if it is not None:
            out.update({"arrive_home": t_depart + timedelta(minutes=it["minutes"]), "approx": bool(it["approx"]),
                        "minutes": it["minutes"]})
            if it.get("fare_won"):
                out["fare_won"] = it["fare_won"]
    return out


# =========================================================================== 일정 계산
def project(area: str, now: datetime, pos, stops: list[dict], home: dict | None, home_mode: str = "subway",
            first_mode: str | None = None, walk_only: bool = False) -> dict:
    """pos 에서 now 에 출발해 stops 를 차례로 돌고 집으로 가는 일정. 정류장마다 arrive·depart·leg 를 채운다."""
    cur, t = _ll(pos), now
    rows, legs = [], []
    for i, s in enumerate(stops):
        b = (float(s["lat"]), float(s["lng"]))
        item = None
        if i == 0 and first_mode:
            item = mode_item(area, cur, b, first_mode, t)
        if item is None:
            if walk_only:
                item = {"mode": "walk", "minutes": _walk_min(cur, b), "approx": True}
            else:
                lg = router.leg_between(area, cur, b)
                item = {"mode": lg["mode"], "minutes": float(lg["minutes"]),
                        "approx": not lg.get("routed") if lg["mode"] == "walk" else True}
        arrive = t + timedelta(minutes=item["minutes"])
        dwell = int(s.get("dwell") or router.DWELL.get(s.get("kind")) or activities.defaults(s.get("kind")).get("stay") or 45)
        depart = arrive + timedelta(minutes=dwell)
        rows.append({**{k: s.get(k) for k in ("name", "kind", "lat", "lng", "ref")}, "arrive": arrive, "depart": depart,
                     "leg": {"to": s.get("name"), "mode": item["mode"], "minutes": int(item["minutes"]),
                             "approx": bool(item.get("approx", True))}})
        legs.append(item)
        cur, t = b, depart
    hl = home_leg(area, cur, t, home, home_mode)
    return {"stops": rows, "home": hl, "t_end": t,
            "approx": any(l.get("approx", True) for l in legs) or bool(hl.get("approx", True))}


def _summary(p: dict) -> dict:
    h = p["home"]
    return {"stops": [{"name": s["name"], "kind": s["kind"], "lat": s["lat"], "lng": s["lng"], "time": _hhmm(s["arrive"])}
                      for s in p["stops"]],
            "legs": [s["leg"] for s in p["stops"]],
            "arrive_home": _hhmm(h.get("arrive_home")), "last_train_margin_min": h.get("margin_min"),
            "last_train": _hhmm(h.get("last_train")), "station": h.get("station"), "leave_by": _hhmm(h.get("leave_by")),
            "buffer_ok": h.get("buffer_ok"), "home_mode": h["mode"], "home_fare_won": h.get("fare_won"),
            "approx": bool(p["approx"])}


def _feasible(p: dict) -> bool:
    return p["home"].get("ok") in (True, None)


# =========================================================================== 후보 고르기
def _candidates(area: str, kind: str, near, now: datetime, radius_km: float, exclude: set[str],
                scored: dict) -> list[dict]:
    rows = []
    close_cache: dict = {}
    for p in data.pois(area):
        if p.get("kind") != kind:
            continue
        key = str(p.get("id"))
        name = str(p.get("name") or "")
        if key in exclude or name in exclude or not name:
            continue
        d = geo.dist_km(near, p)
        if d > radius_km:
            continue
        al = scored.get(str(p.get("alley_code") or ""))
        pot = float((al or {}).get("potential") or 50.0)
        cb = (al or {}).get("close_by")
        if cb:
            if cb not in close_cache:
                close_cache[cb] = router._night_close(now, cb)
            close = close_cache[cb]
        else:
            close = None
        rows.append((d - 0.3 * pot / 100.0, d, key, {"ref": key, "name": name, "kind": kind, "lat": float(p["lat"]),
                                                      "lng": float(p["lng"]), "close": close, "new": True,
                                                      "alley_name": (al or {}).get("name")}))
    rows.sort(key=lambda r: (r[0], r[2]))
    return [r[3] for r in rows[:POOL]]


# =========================================================================== 재계획
MIN_DWELL_MIN = 25           # 줄여 보는 체류 시간의 하한


def _shorten(area, now, pos, stops, home, home_mode, first_mode, walk_only, proj):
    """새로 넣은 가게의 머무는 시간을 줄여 막차 여유를 맞춘다(마지막에 넣은 가게부터). (일정, 줄인 체류 분) 또는 None."""
    need = MIN_MARGIN_MIN + 5 - int(proj["home"]["margin_min"])
    idx = [i for i, s in enumerate(stops) if s.get("new")]
    if need <= 0 or not idx:
        return None
    out = [dict(s) for s in stops]
    left, shown = need, None
    for i in reversed(idx):
        dwell = int(out[i].get("dwell") or router.DWELL.get(out[i].get("kind"), 45))
        cut = min(left, max(0, dwell - MIN_DWELL_MIN))
        out[i]["dwell"] = dwell - cut
        left -= cut
        shown = out[i]["dwell"] if shown is None else shown
    if left > 0:
        return None
    p2 = project(area, now, pos, out, home, home_mode, first_mode=first_mode, walk_only=walk_only)
    return (p2, shown) if _feasible(p2) else None


def replan(req: dict) -> dict:
    area = req.get("area") or "jamsil"
    data.area(area)
    now = geo.parse_iso(req.get("now")) if req.get("now") else geo.now_kst()
    pos = _point(req.get("position"))
    if pos is None:
        raise ValueError("position(lat,lng) 이 필요합니다")
    remaining = [dict(s) for s in req.get("remaining") or [] if _point(s)]
    home = _point(req.get("home"))
    if home is not None:
        home["name"] = (req.get("home") or {}).get("name")
    o = req.get("options") or {}
    walk_only = bool(o.get("walk_only"))
    home_mode = o.get("home_mode") if o.get("home_mode") in ("subway", "taxi") else "subway"
    mode = o.get("mode") if o.get("mode") in MODES else None
    add_kind = o.get("add_stop_kind") if o.get("add_stop_kind") in KINDS else None
    rep_kind = o.get("replace_stop_kind") if o.get("replace_stop_kind") in KINDS else None
    rep_i = int(o.get("replace_index") or 0)
    rep_i = min(max(rep_i, 0), max(len(remaining) - 1, 0))
    notes: list[str] = []
    first_mode = "walk" if walk_only and mode is None else mode
    kw = {"walk_only": walk_only}
    current = project(area, now, pos, remaining, home, home_mode, **kw)
    scored = _scored(area)
    radius = WALK_RADIUS_KM if walk_only else NEAR_RADIUS_KM
    used = {str(s.get("ref")) for s in remaining if s.get("ref")} | {str(s.get("name")) for s in remaining}

    variants: list[tuple[str, list[dict], list[dict]]] = []   # (label, changes, stops)
    if add_kind:                                               # 한 곳 더
        ref = remaining[-1] if remaining else pos
        for c in _candidates(area, add_kind, ref, now, radius, used, scored):
            variants.append((f"{KIND_KO[add_kind]} 한 곳 더: {c['name']}", [{"from": None, "to": c["name"]}],
                             remaining + [c]))
    elif rep_kind and remaining:                               # 교체
        old = remaining[rep_i]
        prev = remaining[rep_i - 1] if rep_i > 0 else pos
        for c in _candidates(area, rep_kind, prev, now, radius, used, scored):
            stops = remaining[:rep_i] + [c] + remaining[rep_i + 1:]
            variants.append((f"{old['name']} 대신 {KIND_KO[rep_kind]} {c['name']}",
                             [{"from": old["name"], "to": c["name"]}], stops))
    elif walk_only and remaining:                              # 지금 위치에서 걸어갈 수 있는 곳으로 다음 곳 교체
        old = remaining[0]
        kind = old.get("kind") if old.get("kind") in KINDS else "restaurant"
        variants.append((f"{old['name']} 그대로, 걸어서", [], remaining))
        for c in _candidates(area, kind, pos, now, radius, used, scored):
            variants.append((f"걸어서 갈 수 있는 {c['name']}(으)로 교체", [{"from": old["name"], "to": c["name"]}],
                             [c] + remaining[1:]))
    else:                                                      # 정류장은 그대로, 이동 수단만
        variants.append(("일정은 그대로", [], remaining))

    options = []
    seen = set()
    for label, changes, stops in variants:
        proj = project(area, now, pos, stops, home, home_mode, first_mode=first_mode, walk_only=walk_only)
        if any(isinstance(src.get("close"), datetime) and src["close"] < r["depart"]
               for src, r in zip(stops, proj["stops"])):
            continue                                          # 가게가 닫은 뒤에 끝나는 안
        if not _feasible(proj) and proj["home"].get("margin_min") is not None:
            short = _shorten(area, now, pos, stops, home, home_mode, first_mode, walk_only, proj)
            if short is not None:
                proj, label = short[0], f"{label} ({short[1]}분만 머물기)"
        if not _feasible(proj):
            continue
        sig = tuple(s["name"] for s in proj["stops"])
        if sig in seen:
            continue
        seen.add(sig)
        sm = _summary(proj)
        options.append({"label": label, "changes": changes, "stops": sm["stops"], "legs": sm["legs"],
                        "arrive_home": sm["arrive_home"], "last_train_margin_min": sm["last_train_margin_min"],
                        "last_train": sm["last_train"], "station": sm["station"], "leave_by": sm["leave_by"],
                        "buffer_ok": sm["buffer_ok"], "home_mode": sm["home_mode"],
                        "home_fare_won": sm["home_fare_won"], "approx": sm["approx"]})
        if len(options) >= MAX_OPTIONS:
            break
    if not options:
        notes.append("막차를 탈 수 있는 대안을 찾지 못했어요. 남은 시간이 부족하면 택시 귀가를 함께 확인해 보세요.")
    if any(o_["changes"] for o_ in options):
        notes.append("교체·추가한 가게는 이 예약(할인·체크인)에 들어 있지 않아요. 제안일 뿐 일정은 바뀌지 않았어요.")
    return {"now": geo.iso(now), "position": pos, "current": _summary(current), "options": options, "notes": notes}


# =========================================================================== 이동 수단 비교
def compare_modes(req: dict) -> dict:
    area = req.get("area") or "jamsil"
    data.area(area)
    now = geo.parse_iso(req.get("now")) if req.get("now") else geo.now_kst()
    pos = _point(req.get("position"))
    to = req.get("to") or {}
    dest = _point(to)
    if pos is None or dest is None:
        raise ValueError("position 과 to(lat,lng) 이 필요합니다")
    home = _point(req.get("home"))
    home_mode = req.get("home_mode") if req.get("home_mode") in ("subway", "taxi") else "subway"
    to_home = to.get("kind") == "home"
    after = [dict(s) for s in req.get("after") or [] if _point(s)]
    items = []
    for it in mode_items(area, pos, dest, now):
        arrive = now + timedelta(minutes=it["minutes"])
        row = {"mode": it["mode"], "minutes": int(it["minutes"]), "approx": bool(it["approx"]), "arrive": _hhmm(arrive)}
        if it.get("fare_won"):
            row["fare_won"] = int(it["fare_won"])
        if it.get("note"):
            row["note"] = it["note"]
        if to_home:
            if it["mode"] == "subway":
                hl = home_leg(area, pos, now, home or dest, "subway")
                if hl.get("margin_min") is not None:
                    row["last_train_margin_min"] = hl["margin_min"]
                    row["last_train"] = _hhmm(hl.get("last_train"))
        else:
            kind = to.get("kind") if to.get("kind") in KINDS else "restaurant"
            stop = {"name": to.get("name"), "kind": kind, "lat": dest["lat"], "lng": dest["lng"],
                    "dwell": to.get("dwell")}
            proj = project(area, now, pos, [stop] + after, home, home_mode, first_mode=it["mode"])
            hl = proj["home"]
            if hl.get("margin_min") is not None:
                row["last_train_margin_min"] = hl["margin_min"]
                row["last_train"] = _hhmm(hl.get("last_train"))
                row["last_train_ok"] = bool(hl.get("ok"))
        items.append(row)
    items.sort(key=lambda r: (r["minutes"], MODES.index(r["mode"]) if r["mode"] in MODES else 9))
    return {"now": geo.iso(now), "to": to.get("name"), "to_kind": "home" if to_home else "stop", "items": items}
