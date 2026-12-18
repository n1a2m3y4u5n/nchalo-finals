"""기본 모드 동선(3개 지역 밖 임시 지역, #226). router.plan_packages 가 임시 지역일 때 부른다.

router 의 후보(_candidates)·오리엔티어링(_orienteer)·평가(_evaluate)를 그대로 쓰되 다음은 하지 않는다:
분산 배정(assign_dispersion)·좌석 장부·골목 점수(잠재력)·혼잡 점수·행사·역혼잡통행료.
- 출발점 = 요청 중심(center). 가게는 카카오 실제 상호, 정류장마다 real_place(전화·주소·장소 링크).
- 막차: data.subway(임시 지역) = transit.json + stations_seoul.json 에서 가장 가까운 역(homeplan.last_ride).
  막차를 모르면 package.last_train_known = False.
- 혼잡 표시: 서울 도시데이터 121곳(data.places() 전체) 중 1.5km 안 가장 가까운 장소의 예측(congestion.forecast).
  점수에는 넣지 않는다. 1.5km 밖이면 congestion = None.
- 구간: 실제 보행 경로가 아닌 구간(직선거리×1.3)은 leg.approx = True.
"""
from __future__ import annotations

from datetime import timedelta

from . import anywhere, congestion, data, enlocal, geo, homeplan, router

CONG_RADIUS_KM = 1.5


def _nearest_place(p) -> tuple[dict | None, float]:
    best, bd = None, float("inf")
    for pl in data.places():
        d = geo.dist_km(p, pl)
        if d < bd:
            best, bd = pl, d
    return best, bd


def _display_congestion(stop: dict) -> None:
    """정류장 혼잡 표시(점수와 무관). 1.5km 안 도시데이터 장소가 없으면 None."""
    pl, d = _nearest_place(stop)
    stop["cong_code"] = None
    stop["congestion"] = None
    if pl is None or d > CONG_RADIUS_KM:
        return
    try:
        f = congestion.forecast(pl["code"], stop["arrive"], [])
    except (KeyError, ValueError):
        return
    stop["cong_code"] = pl["code"]
    stop["congestion"] = {"level": f["level"], "index": f["index"], "place": pl.get("name"),
                          "distance_km": round(d, 2)}


def _real_place(poi: dict) -> dict:
    return {"name": poi.get("name"), "category": poi.get("biz"), "phone": poi.get("phone"),
            "address": poi.get("address"), "place_url": poi.get("place_url"), "opened_year": None,
            "source": "kakao", "affiliated": False}


def _home(pkg: dict, q: dict, last: dict, depart_t) -> None:
    """막차 귀가 계획(분산·동승 없이). 집이 있으면 귀가 정류장·구간을 붙인다."""
    area, home = q["area"], q["home"]
    lr = homeplan.last_ride(area, last, home, depart_t)
    lrj = homeplan.as_json(lr)
    subway_ok = bool(lr and depart_t <= lr["leave_by"])
    mode = "subway" if subway_ok else ("taxi_solo" if home else "night_bus")
    pkg["last_train_known"] = lr is not None
    hp = {"mode": mode, "station": lrj["station"] if lrj else None, "last_train": lrj["last_train"] if lrj else None,
          "leave_by": lrj["leave_by"] if lrj else None, "schedule": lrj["schedule"] if lrj else None,
          "schedule_day": lrj["schedule_day"] if lrj else None, "direction": lrj["direction"] if lrj else None, "walk_min": lrj["walk_min"] if lrj else None,
          "depart": last["depart"], "fallback": None, "detail": lrj}
    if lr is None and not anywhere.in_seoul(*data.area_center(area)):
        # 서울 밖(#375): 이 지역 막차 시간표가 없다. 막차를 지어내지 않고 택시만 대안으로 둔다(N버스는 서울 노선).
        hp["mode"] = "taxi_solo"
        hp["last_train_unknown"] = True
        hp["alternatives"] = [{"mode": "taxi_solo", "desc": "택시"}]
    elif not subway_ok:
        hp["alternatives"] = [{"mode": "night_bus", "desc": "N버스(심야버스) 2,500원 — 노선은 정류장에서 확인"},
                              {"mode": "taxi_solo", "desc": "택시"}]
    pkg["home_plan"] = hp
    pkg["after_last_train"] = bool(lr) and not subway_ok
    pkg["ride_home"] = {"group_size": 0, "vehicle": None, "depart": last["depart"], "fare_solo": None,
                        "fare_each": None, "matched": False, "available": False, "home_plan": hp,
                        "end_alley": last.get("name"),
                        "last_train": ({"station": lr["station"], "time": geo.hhmm(lr["last_train"]),
                                        "walk_min": lr["walk_min"], "lines": lr["lines"]} if lr else None)}
    if not home:
        return
    hname = q.get("home_name") or ("Home" if q["lang"] == "en" else "집")
    if subway_ok:
        st_pt = (lr["lat"], lr["lng"])
        ride_km = geo.dist_km(st_pt, (home["lat"], home["lng"])) * geo.ROUTE_FACTOR
        mins = lr["walk_min"] + ride_km / 30.0 * 60.0 + 10.0
        leg = {"mode": "subway", "minutes": round(mins, 1), "distance_km": round(ride_km, 1),
               "line": [[last["lat"], last["lng"]], [st_pt[0], st_pt[1]], [home["lat"], home["lng"]]],
               "station": lr["station"], "walk_min": lr["walk_min"], "last_train": lrj["last_train"], "approx": True}
    else:
        dist = geo.taxi_km(last, (home["lat"], home["lng"]))
        mins = geo.taxi_minutes(dist)
        leg = {"mode": "taxi", "minutes": round(mins, 1), "distance_km": round(dist, 1),
               "line": [[last["lat"], last["lng"]], [home["lat"], home["lng"]]], "approx": True}
    t_home = depart_t + timedelta(minutes=mins)
    pkg["stops"].append({"order": len(pkg["stops"]) + 1, "kind": "home", "role": "home", "ref": "home", "name": hname,
                         "lat": home["lat"], "lng": home["lng"], "arrive": geo.iso(t_home), "depart": geo.iso(t_home),
                         "congestion": None, "item": None})
    pkg["legs"].append({"from": len(pkg["stops"]) - 1, "to": len(pkg["stops"]), **leg})


def plan(q: dict, req: dict, k: int = 3) -> list[dict]:
    from .anywhere import PlanUnavailable
    ctx = router._Ctx(q)
    ctx.ledger = None
    ctx.ride_est = 0
    k = max(1, min(5, int(k or 3)))
    if not any(ctx.alleys.values()) or not data.pois(q["area"]):
        raise PlanUnavailable("no_candidates", "이 주변 1.5km 안에서 음식점·카페를 찾지 못했어요. 다른 위치를 골라 주세요.")
    c = req.get("center") or {}
    a = data.area(q["area"])
    clat, clng = float(c.get("lat", a["center"][0])), float(c.get("lng", a["center"][1]))
    cname = c.get("name") or a["name"]
    start0 = {"key": "center", "kind": "anchor", "role": "spot", "ref": "center", "name": cname,
              "name_en": cname, "lat": clat, "lng": clng, "poi_kind": None, "dwell": 0, "list": 0,
              "alley_code": None, "potential": 0.0, "close": None, "cong_code": None}
    lr0 = homeplan.last_ride(q["area"], start0, q["home"], q["t0"])
    late_reason = None
    if q["late_ok"]:
        late_reason = "이용자가 늦은 귀가(막차 이후)를 선택"
    elif lr0 and lr0["leave_by"] < q["t0"] + timedelta(minutes=router.LATE_MIN_WINDOW):
        late_reason = f"시작({geo.hhmm(q['t0'])}) 직후 막차 가드레일 시각({geo.hhmm(lr0['leave_by'])})이 지나 막차 귀가가 어려움"
    ctx.guard = late_reason is None
    pois_by_id = {p["id"]: p for p in data.pois(q["area"])}
    used: dict = {"_pois": set()}
    out = []
    router.variety.init(ctx, req)
    for i in range(k):
        theme = router.THEMES[i % len(router.THEMES)]
        start = dict(start0, arrive=q["t0"])
        depart0 = q["t0"]
        router.variety.begin(ctx, i, k)
        cands = router._candidates(ctx, start, theme, used, radius_km=1.6)
        for n in cands:                   # 혼잡은 점수에 넣지 않는다(표시는 _display_congestion)
            n["cong_code"] = None
        route, v = router._orienteer(ctx, start, depart0, cands, theme, used)
        relaxed = False
        if not any(n.get("role") == "poi" for n in route) and ctx.guard:
            ctx.relax_last_train = True
            route, v = router._orienteer(ctx, start, depart0, cands, theme, used)
            ctx.relax_last_train = False
            relaxed = True
        if not any(n.get("role") == "poi" for n in route):
            if out:
                break
            raise PlanUnavailable("no_candidates", "예산·시간 안에 들어가는 가게 동선이 없어요. 예산이나 시간을 늘려 보세요.")
        ev = router._evaluate(ctx, route, theme, used, depart0) or (v,) + router._schedule(ctx, route, depart0)
        pkg = router._materialize(ctx, route, ev[1], ev[2], theme, i)
        router.variety.note(ctx, route)
        names = [n["name"] for n in route if n.get("role") == "poi"]
        pkg["title"] = pkg["title_ko"] = f"{cname} 근처: " + " → ".join(names)
        pkg["title_en"] = f"Near {enlocal_name(cname)}: " + " → ".join(names)
        for s in pkg["stops"]:
            poi = pois_by_id.get(s.get("ref"))
            if poi:
                s["real_place"] = _real_place(poi)
            if s.get("role") == "poi" or s.get("ref") == "center":
                _display_congestion(s)
        for lg in pkg["legs"]:
            lg["approx"] = not lg.get("routed")
        pkg["meta"].update(guard=bool(ctx.guard and not relaxed),
                           late_reason=late_reason or ("막차 전에 끝나는 동선이 없음" if relaxed else None),
                           late_ok=q["late_ok"], district_scope=None, district=None, district_fallback=False,
                           alley_districts=[], seat_capacity={}, excluded_alleys=[])
        pkg["sold_out_reason"] = None
        last = pkg["stops"][-1]
        _home(pkg, q, last, geo.parse_iso(last["depart"]))
        pkg = router._finalize(pkg)
        # 반딧불이버스 안내는 3개 지역 기준 문구라 임시 지역에서는 뺀다(강남역 등 노선이 지나는 곳을 '안 지남'으로 말하게 됨)
        pkg["explain"] = [x for x in pkg["explain"] if not str(x).startswith(("반딧불이버스", "The Bandi", "Bandi"))]
        pkg["data_sources"] = ["카카오 로컬(가게)", "OA-21232", "OA-15492"]
        pkg["analysis_scope"] = "basic"
        pkg["center"] = {"lat": clat, "lng": clng, "name": cname}
        out.append(pkg)
        for n in route:
            if n.get("role") == "poi":
                used[str(n["alley_code"])] = used.get(str(n["alley_code"]), 0) + 1
                used["_pois"].add(n["ref"])
    return enlocal.localize_packages(out) if q["lang"] == "en" else out


def enlocal_name(name: str) -> str:
    from . import textutil
    return textutil.to_english(name)
