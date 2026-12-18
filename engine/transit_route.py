"""ODsay 대중교통 길찾기로 귀가 지하철·버스 구간을 실제 경로로 바꾼다 (#258, 계약 #230).

엔진은 네트워크를 모르고 주입된 함수만 쓴다: set_fetcher(fn), fn((lat,lng), (lat,lng), depart_iso) →
{"paths":[{total_min, fare_won, sections:[{mode, minutes, lines, start, end, stations, path}]}]} 또는 None
(서버는 server/transit_route.search 를 꽂는다). 함수가 없으면 패키지를 바꾸지 않는다.

- 귀가 지하철 구간(home_mode=transit, 마지막 가게 → 집): 지하철을 타는 경로 중 첫 지하철 승차 시각(출발 + 앞 구간)이
  그 역의 귀가 방향 막차(homeplan 시간표 = 막차 판단의 기준) 전인 경로를 고르고, 그중 가장 빠른 것.
  막차를 모르는 역의 경로는 그다음, 막차 뒤 승차 경로는 버린다. 고를 경로가 없거나 실패하면 근사 그대로(approx).
  minutes = ODsay totalTime + 승강장 대기(live_transit.ASSUMED_WAIT_MIN) — 실시간 도착이 있으면 live_transit 이
  이 대기를 실제 대기로 바꾼다. 요금(payment)은 가격의 '귀가 지하철' 항목에 넣는다.
- 환승 사슬 막차(#318): 고른 경로의 지하철 구간마다 그 승차역 막차 − 그 역까지 시간 중 가장 이른 것(farhome.chain_binding)을
  home_plan.binding 에 두고, 그것으로 잡은 leave_by 가 더 이르면 home_plan.leave_by 를 당긴다(시간표 없는 역은 추정 estimated).
- 버스 구간(ROUTE_MIN_KM 넘는 가게 사이): 가장 빠른 경로, minutes = totalTime + BUS_WAIT_MIN. 다음 정류장 도착만 옮기고
  출발은 그대로 둔다(머무는 시간이 늘거나 준다). 도착이 출발을 넘으면 뒤 정류장을 모두 미룬다.
- 호출 예산: 한 번의 plan 요청에 ODsay 는 CALL_BUDGET(1) 번까지(귀가 먼저, 그다음 먼 버스 구간). 같은 구간은 한 번만 묻고
  마지막 가게가 같은 패키지들은 그 경로를 같이 쓴다.
- 귀가 순서(#324): ODsay(막히지 않았을 때) → 자체 지하철 라우터(engine/subway_router, source=local) → 근사(approx).
  ODsay 가 막혔거나 예산을 다 썼거나 None 이면 기다리지 않고 바로 자체 라우터로 간다. 서버가 set_local(True)로 켠다
  (엔진 단독 실행·기존 테스트는 꺼진 채 그대로).
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Callable

from . import carplan, data, farhome, geo, home_options, homeplan, party, subway_router, subway_tracks
from .textutil import fmt_dur

CALL_BUDGET = 1
ROUTE_MIN_KM = 1.5
BUS_WAIT_MIN = 5.0
STATION_SEARCH_KM = 3.0

_fetch: Callable | None = None
_local: Callable | None = None    # 서버(live_hooks.install)가 켠다


def set_fetcher(fn: Callable | None = None) -> None:
    global _fetch
    _fetch = fn


def _providers() -> list[Callable]:
    f = _fetch
    if f is None:
        return []
    return list(getattr(f, "providers", None) or [f])


def _budget_of(f: Callable) -> int:
    b = getattr(f, "budget", None)
    try:
        return max(0, int(b() if callable(b) else b)) if b is not None else CALL_BUDGET
    except Exception:  # noqa: BLE001
        return CALL_BUDGET


def set_local(on: bool = True) -> None:
    """자체 지하철 라우터(ODsay 대체)를 켜고 끈다. 엔진 기본은 꺼짐, 서버가 켠다."""
    global _local
    _local = subway_router.route if on else None


def _ll(p) -> tuple[float, float]:
    return (round(float(p["lat"]), 3), round(float(p["lng"]), 3))


def line_name(sec: dict) -> str:
    n = str((sec.get("lines") or [""])[0] or "")
    if sec.get("mode") == "subway":
        return re.sub(r"^(수도권|서울)\s*", "", n) or "지하철"
    return (n + "번") if n and n[-1].isdigit() else (n or "버스")


def transfer_text(rides: list[dict]) -> str:
    names = [line_name(s) for s in rides]
    n = len(rides) - 1
    return " → ".join(names) + (f" 환승 {n}회" if n > 0 else " 한 번에")


def _station(area: str, name: str | None) -> dict | None:
    key = re.sub(r"\(.*?\)|역$", "", str(name or "")).strip()
    if not key:
        return None
    for s in data.subway(area, margin_km=STATION_SEARCH_KM) or []:
        if re.sub(r"\(.*?\)|역$", "", str(s.get("name") or "")).strip() == key:
            return s
    return None


def _last_train(area: str, st: dict, home, t_ref):
    deps, _ = homeplan.station_departures(st, t_ref)
    if not deps:
        return None
    return min(homeplan._home_dirs(st, deps, home), key=lambda x: x[1])[1]


def pick_home_path(res: dict, area: str, t_dep, home) -> tuple[dict, dict] | None:
    ranked = rank_home_paths(res, area, t_dep, home)
    return ranked[0] if ranked else None


def rank_home_paths(res: dict, area: str, t_dep, home) -> list[tuple[dict, dict]]:
    """(경로, {"station", "board": 승차 시각, "last_train": 막차|None, "safe": 막차 30분 전 승차}) 또는 None.

    순위(#406): 지하철이 있는 경로 먼저, 버스만 있는 경로(막차 모름)는 그 다음. 그 안에서 환승 사슬 막차(farhome.chain_binding)를 지킬 수 있는 경로 먼저 → 막차 BUFFER_MIN 전 승차(safe) →
    막차 직전·막차 모름 → 각각 빠른 순. 첫 승차나 환승이 확인된 막차 뒤인 경로는 버린다. meta["binding"] = 사슬 막차(없으면 None)."""
    ranked = []
    for i, p in enumerate((res or {}).get("paths") or []):
        secs = p.get("sections") or []
        k = next((j for j, s in enumerate(secs) if s.get("mode") == "subway"), None)
        bus_only = k is None
        if k is None:                                  # 버스만 있는 경로(수원 광역버스 등, #406): 막차는 모름
            k = next((j for j, s in enumerate(secs) if s.get("mode") == "bus"), None)
        if k is None:
            continue
        board = t_dep + timedelta(minutes=sum(float(s.get("minutes") or 0) for s in secs[:k]))
        st = None if bus_only else _station(area, secs[k].get("start"))
        last = _last_train(area, st, home, t_dep) if st else None
        if last is not None and board > last:
            continue                                   # 막차 뒤 승차
        safe = last is not None and board <= last - timedelta(minutes=homeplan.BUFFER_MIN)
        chain = farhome.chain_binding(secs, t_dep)      # 환승역까지 본 막차(#318)
        bad = bool(chain and not chain["feasible"])
        # 여유가 부족하거나 추정치만 있는 경우는 경고를 유지한다. 실제 막차를 지난 환승만 제외한다.
        if chain and chain["missed_train"]:
            continue
        ranked.append(((1 if bus_only else 0, 1 if bad else 0, 0 if safe else 1, float(p["total_min"]), i), p,
                       {"station": st, "board": board, "last_train": last, "safe": safe, "binding": chain}))
    return [(p, meta) for _, p, meta in sorted(ranked, key=lambda x: x[0])]


def _summary(p: dict, a, b) -> dict:
    secs = p.get("sections") or []
    rides = [s for s in secs if s.get("mode") in ("subway", "bus")]
    pts = [[float(a["lat"]), float(a["lng"])]]
    for s in rides:
        pts += [list(x) for x in s.get("path") or []]
    pts.append([float(b["lat"]), float(b["lng"])])
    segs = [{"mode": s["mode"], "minutes": s.get("minutes"),
             **({"line": line_name(s), "from": s.get("start"), "to": s.get("end"), "stations": s.get("stations")}
                if s["mode"] != "walk" else {})} for s in secs]
    return {"routed": True, "source": p.get("source") or "odsay", "approx": False, "route_minutes": p["total_min"],
            "fare_won": int(p.get("fare_won") or 0), "transfers": max(0, len(rides) - 1),
            "transfer_text": transfer_text(rides) if rides else None, "segments": segs, "path": pts}


def route_sections(p: dict) -> list[dict]:
    """이동 화면이 노선색으로 그릴 구간 목록(#296). 좌표는 소수 5자리, 도보는 path 없음."""
    out = []
    for s in p.get("sections") or []:
        m = s.get("mode")
        if m not in ("walk", "subway", "bus"):
            continue
        sec = {"mode": m, "minutes": round(float(s.get("minutes") or 0), 1),
               "distance_m": round(float(s.get("distance_m") or 0))}
        if m != "walk":
            sec.update({"line": line_name(s), "lines": list(s.get("lines") or []), "start": s.get("start"),
                        "end": s.get("end"), "stations": int(s.get("stations") or 0),
                        "path": [[round(float(a), 5), round(float(b), 5)] for a, b in (s.get("path") or [])]})
            if s.get("direction"):
                sec["direction"] = s["direction"]       # 방면(#495): 자체 라우터·카카오는 노선 순서로, ODsay 는 응답 값
            if m == "bus":
                sec["bus_no"] = str((s.get("lines") or [""])[0] or "") or None   # #406: 버스 번호(첫 노선)
            if s.get("bus_type") is not None:
                sec["bus_type"] = s.get("bus_type")
            for k in ("bus_route_id", "ars_id", "station_id", "bus_city"):   # 버스 실시간 도착 조회용(#321)
                if s.get(k):
                    sec[k] = str(s[k])
        out.append(sec)
    return out


def apply(packages: list[dict], q: dict) -> list[dict]:
    if _fetch is None and _local is None:
        return packages
    home_mode = carplan.home_mode(q) == "transit"
    jobs = []
    for p in packages:
        for lg in p.get("legs") or []:
            a, b = p["stops"][lg["from"] - 1], p["stops"][lg["to"] - 1]
            if lg.get("mode") == "subway" and b.get("kind") == "home" and home_mode:
                jobs.append((0, 0.0, p, lg, a, b))
            elif _fetch is not None and lg.get("mode") == "bus" and float(lg.get("distance_km") or 0) > ROUTE_MIN_KM:
                jobs.append((1, -float(lg["distance_km"]), p, lg, a, b))
    memo: dict = {}
    provs = _providers()
    left = {id(f): _budget_of(f) for f in provs}      # 공급자마다 plan 당 횟수(카카오 4, 그 밖 1)
    for pri, _, _, _, a, b in sorted(jobs, key=lambda j: j[:2]):    # 귀가(0)가 먼저, 먼 버스 구간(1)은 그다음
        k = (_ll(a), _ll(b))
        if k in memo:
            continue
        res, asked = None, False
        for f in provs:
            peek = getattr(f, "peek", None)
            hit = peek(k[0], k[1], a.get("depart")) if peek else None
            if hit:
                res = hit                              # 캐시에 있는 결과는 횟수에 세지 않는다
                break
            if left[id(f)] <= 0:
                continue
            left[id(f)] -= 1
            asked = True
            try:
                res = f(k[0], k[1], a.get("depart"))
            except Exception:  # noqa: BLE001 - 길찾기 실패는 다음 공급자·자체 라우터·근사로
                res = None
            if res:
                break
        if res is None and pri == 0 and _local is not None:   # 귀가: 공급자 없음·막힘·예산 끝 → 자체 지하철 경로
            try:
                res = _local((float(a["lat"]), float(a["lng"])), (float(b["lat"]), float(b["lng"])), a.get("depart"))
            except Exception:  # noqa: BLE001
                res = None
        if pri == 1 and not asked and res is None:
            continue                                   # 버스 구간은 묻지 못했으면 그대로(근사 표시 없음)
        if res is not None:
            subway_tracks.enrich_result(res)
        memo[k] = res
    for p in packages:
        for lg in list(p.get("legs") or []):
            a, b = p["stops"][lg["from"] - 1], p["stops"][lg["to"] - 1]
            res = memo.get((_ll(a), _ll(b)))
            home = lg.get("mode") == "subway" and b.get("kind") == "home" and home_mode
            if home and (_ll(a), _ll(b)) in memo and not (res and _route_home(p, q, lg, a, b, res)):
                if res and _local is not None and not any(x.get("source") == "local" for x in res.get("paths") or []):
                    try:                               # ODsay 경로가 막차 뒤 등으로 못 쓰이면 자체 경로로 한 번 더(#433)
                        alt = _local((float(a["lat"]), float(a["lng"])), (float(b["lat"]), float(b["lng"])), a.get("depart"))
                    except Exception:  # noqa: BLE001
                        alt = None
                    if alt:
                        subway_tracks.enrich_result(alt)
                    if alt and _route_home(p, q, lg, a, b, alt):
                        continue
                _mark_approx(p)                        # 물었지만 경로를 못 받음(오류·한도·막차 뒤) → 근사
                continue
            if res and not home and lg.get("mode") == "bus" and float(lg.get("distance_km") or 0) > ROUTE_MIN_KM:
                _route_bus(p, lg, a, b, res)
    return packages


def home_legs(pkg: dict):
    """(귀가 지하철 구간, 앞 정거장, 집 정거장) 또는 (None, None, None)."""
    for lg in pkg.get("legs") or []:
        if lg.get("mode") != "subway":
            continue
        a, b = pkg["stops"][lg["from"] - 1], pkg["stops"][lg["to"] - 1]
        if b.get("kind") == "home":
            return lg, a, b
    return None, None, None


def home_leg(pkg: dict):
    return home_legs(pkg)[0]


def _route_bus(pkg: dict, lg: dict, a: dict, b: dict, res: dict) -> None:
    p = min(res["paths"], key=lambda x: float(x["total_min"]))
    lg.update(_summary(p, a, b))
    lg["minutes"] = round(float(p["total_min"]) + BUS_WAIT_MIN, 1)
    arr = geo.parse_iso(a["depart"]) + timedelta(minutes=lg["minutes"])
    b["arrive"] = geo.iso(arr)
    late = geo.minutes_between(geo.parse_iso(b["depart"]), arr)
    if late > 0:
        for s in pkg["stops"][lg["to"] - 1:]:
            for f in ("arrive", "depart"):
                if s.get(f) and not (s is b and f == "arrive"):
                    s[f] = geo.iso(geo.parse_iso(s[f]) + timedelta(minutes=late))


def _route_home(pkg: dict, q: dict, lg: dict, a: dict, b: dict, res: dict) -> None:
    from . import live_transit
    home = q.get("home")
    t_dep = geo.parse_iso(a["depart"])
    ranked = rank_home_paths(res, pkg["area"], t_dep, (home["lat"], home["lng"]) if home else None)
    if not ranked:
        return False
    p, meta = ranked[0]
    secs = p["sections"]
    k = next((j for j, s in enumerate(secs) if s["mode"] == "subway"), None)
    if k is None:
        k = next(j for j, s in enumerate(secs) if s["mode"] == "bus")
    walk = round(sum(float(s.get("minutes") or 0) for s in secs[:k] if s["mode"] == "walk"), 1)
    lg.update(_summary(p, a, b))
    lg["minutes"] = round(float(p["total_min"]) + live_transit.ASSUMED_WAIT_MIN, 1)
    lg["walk_min"] = walk
    st = meta["station"]
    hp = pkg.get("home_plan") or {}
    km = sum(float(s.get("distance_m") or 0) for s in secs) / 1000.0
    if km > 0:
        lg["distance_km"] = round(km, 1)
    if st is not None:
        lg["station"] = st.get("name")
    elif secs[k]["mode"] == "bus":                      # 근사 지하철 역이 남으면 실시간 열차 조회까지 잘못된다
        lg.pop("station", None)
        lg.pop("last_train", None)
    if meta["safe"]:                                   # 승차역 막차·leave_by 도 그 역 시간표로(homeplan 공식)
        lg["last_train"] = geo.hhmm(meta["last_train"])
        margin = int((hp.get("detail") or {}).get("transfer_margin_min") or 0)
        leave = meta["last_train"] - timedelta(minutes=homeplan.BUFFER_MIN + margin + walk)
        new = geo.iso(leave.replace(second=0, microsecond=0))
        cur = hp.get("leave_by")
        if p.get("source") == "local" and cur and geo.parse_iso(cur) <= geo.parse_iso(new):
            new = cur                                  # 자체 경로(도보 직선 추정)는 동선이 잡은 마감을 늦추지 않는다
        hp.update({"station": lg["station"], "last_train": lg["last_train"], "walk_min": walk, "leave_by": new})
        det = hp.get("detail")
        if isinstance(det, dict) and det.get("station") != lg["station"]:   # 세부값도 고른 승차역 기준으로
            hp["detail"] = {**det, "station": lg["station"], "last_train": lg["last_train"],
                            "last_train_iso": geo.iso(meta["last_train"]), "walk_min": walk, "leave_by": new,
                            **({"lat": st["lat"], "lng": st["lng"]} if st and st.get("lat") is not None else {})}
    first = next((s for s in secs if s.get("mode") == "subway"), None)
    if first is not None and hp.get("station") and hp.get("station") == lg.get("station"):
        if first.get("direction"):                     # 방면은 고른 경로의 첫 지하철(#495). 근사 역의 값이 남으면 반대 방향이 보인다
            hp["direction"] = first["direction"]
        else:
            hp.pop("direction", None)
    bind = meta.get("binding")
    if bind:                                           # 환승역 막차까지 본 마감: 더 이르면 leave_by 를 당긴다(#318)
        hp["binding"] = bind
        cur = hp.get("leave_by")
        if bind["feasible"] and (not cur or geo.parse_iso(bind["leave_by"]) < geo.parse_iso(cur)):
            hp["leave_by"] = bind["leave_by"]
        elif not bind["feasible"]:
            est = "(추정)" if bind["estimated"] else ""
            live_transit._note(pkg, f"귀가 주의: {bind['station']}역 {bind['line']} 막차{est} {bind['last_train']}에 "
                                    f"닿기 빠듯해요. 늦어지면 택시로 귀가하세요.")
    route = {k2: lg[k2] for k2 in ("source", "transfers", "transfer_text", "fare_won", "route_minutes")}
    board_station = (st or {}).get("name") or secs[k].get("start")
    hp["route"] = dict(route, board_station=board_station, board_at=geo.iso(meta["board"]),
                       last_train_checked=bool(meta["safe"]), approx=False, sections=route_sections(p))
    _refresh_guard_line(pkg, hp)                       # 승차역·마감이 바뀌었으면 '막차 가드레일' 설명도 같은 값으로
    opts = home_options.transit_options(ranked, a, b, t_dep, live_transit.ASSUMED_WAIT_MIN)   # 귀가 선택지(같은 응답)
    if opts:
        hp["home_options"] = opts
        dopt = next((o for o in opts if o.get("default")), opts[0])
        b["arrive"] = b["depart"] = dopt["arrive_at"]
    else:
        b["arrive"] = b["depart"] = geo.iso(t_dep + timedelta(minutes=lg["minutes"]))
    _fare(pkg, lg["fare_won"])
    boarding = f"{board_station}역" if first and board_station and not board_station.endswith("역") else board_station
    live_transit._note(pkg, f"귀가: {boarding + '에서 ' if boarding else ''}{lg['transfer_text']}, 약 {fmt_dur(lg['minutes'])}, "
                            f"{lg['fare_won']:,}원({ {'local': '자체 지하철 경로', 'seoul': '서울시 환승경로, 요금 어림', 'kakao': '카카오맵 경로'}.get(lg.get('source'), 'ODsay 경로') })")
    return True


def _refresh_guard_line(pkg: dict, hp: dict) -> None:
    """explain 의 막차 가드레일 줄을 지금 home_plan(역·막차·leave_by)으로 다시 쓴다. 줄이 없으면 그대로."""
    if hp.get("mode") != "subway" or not hp.get("station") or not hp.get("leave_by"):
        return
    ex = list(pkg.get("explain") or [])
    at = next((i for i, x in enumerate(ex) if str(x).startswith(("막차 가드레일", "Last-train guard"))), None)
    if at is None:
        return
    from . import router                               # router 가 이 모듈을 쓴다(늦게 import)
    lang = (pkg.get("meta") or {}).get("lang") or "ko"
    lines = router._home_plan_lines(pkg, hp, pkg.get("ride_home") or {}, lang)
    if lines and str(lines[0]).startswith(("막차 가드레일", "Last-train guard")):
        ex[at] = lines[0]
        pkg["explain"] = ex


def _mark_approx(pkg: dict) -> None:
    """귀가 경로를 실제로 받지 못했음을 화면에 알린다: home_plan.route = {approx: true, sections: null}."""
    hp = pkg.get("home_plan")
    if isinstance(hp, dict) and not (hp.get("route") or {}).get("sections"):
        hp["route"] = {"source": "approx", "approx": True, "sections": None}


def _fare(pkg: dict, won: int) -> None:
    pr = pkg.get("price") or {}
    item = next((x for x in pr.get("breakdown") or [] if str(x.get("name", "")).startswith(("귀가 지하철",
                                                                                            "Subway home"))), None)
    if item is None or won <= 0:
        return
    each, detail = party.transit_each(pkg.get("meta") or {}, won)   # 청소년·어린이 요금(#379)
    if detail:
        pkg["meta"]["transit_fare"] = detail
    carplan._reprice(pkg, dict(item, list=each, package=each,
                               name=party.transit_name(item.get("name", ""), detail, (pkg.get("meta") or {}).get("lang"))))
    ex = list(pkg.get("explain") or [])
    if ex and str(ex[-1]).startswith(("단품 합계", "Separately")):
        tmp = {"explain": [ex[-1]], "price": pkg["price"]}
        carplan._explain(tmp, [])
        pkg["explain"] = ex[:-1] + tmp["explain"]
