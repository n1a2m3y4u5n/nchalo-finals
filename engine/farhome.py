"""서울 밖 집 귀가 (#318): 수도권 환승 사슬 막차, 택시 대안, 지방 집은 터미널까지(intercity).

region(home): "seoul" | "capital"(수도권) | "intercity"(그 밖). 경계는 손으로 그린 대략 다각형이다(행정 경계 아님).

수도권 집 — chain_binding(sections, t_dep):
  ODsay 경로의 지하철 구간마다 '그 승차역의 그 방향 막차 − 그 역까지 걸리는 시간(앞 구간 + 환승 대기)'을 구하고,
  가장 이른 것이 이 귀가 경로를 묶는 막차(binding)다. 여유는 첫 승차역 BUFFER_MIN(30분, 기존 가드와 같음),
  환승역 TRANSFER_BUFFER_MIN(10분). leave_by = min(막차 − 그 역까지 시간 − 여유).
  - 막차: 우리 시간표(transit.json·stations_seoul.json = 서울교통공사 1~8호선 역)에 그 역이 있으면 그 값
    (homeplan.station_departures: 주말 보정 포함), 방향은 그 구간 끝 좌표 쪽 종착만 본다(모르면 가장 이른 막차).
  - 노선별 막차(stations_seoul.json last_by_line·capital, OA-109: 1~9호선과 1·3·4호선 코레일 구간 경기 역 포함)가
    있으면 그 노선 값만 본다(line_view). 토요일은 토요일 값, 일요일·공휴일은 휴일 값.
  - 시간표에 없는 역(인천 역, 수인분당, 신분당, 경의중앙, 공항철도 등)은
    LINE_LAST_EST 노선별 보수적 추정(평일, 주말·공휴일은 WEEKEND_EST_SHIFT 분 당김) → estimated=True.
  - feasible=False(지금 출발로는 어느 환승역 막차를 놓침)면 home_plan.leave_by 는 그대로 두고(화면의 승차역 문구와
    어긋나지 않게) binding 과 택시 대안·설명 문구로 알린다. feasible 이면 더 이른 쪽으로 leave_by 를 당긴다.
  - 환승 대기: 앞에 탄 탈것(지하철·버스)마다 TRANSFER_WAIT_MIN 분.
taxi_estimate(a, b, depart): 택시 대안(거리 × 1.35, 밤 시속 25km, 서울 중형 요금, 서울 밖이면 시계외 할증 20%) — 근사.
  N버스(심야버스) 노선 자료는 레포에 없어 노선별 안내는 하지 않는다(대안표의 기존 'N버스 2,500원' 문구만).

지방 집 — intercity:
  swap_home(q): 집이 수도권 밖이면 q["home"] 을 방면 터미널(서울역·용산·수서·센트럴시티·동서울) 좌표로 바꾸고
  원래 집은 q["home_final"], 터미널 정보는 q["intercity"] 에 둔다. 그러면 막차 가드·귀가 구간·ODsay 경로·택시가
  모두 '터미널까지'로 계산된다(집까지 지하철 4시간 같은 값이 나오지 않는다).
  finalize(pkg, q): home_plan.mode = "intercity"(원래 모드는 local_mode), home_plan.intercity = 터미널·열차/버스 종류·
  안내 문구. KTX·SRT·고속버스 막차 시각 자료는 레포에 없어 last_departure=None 이고 문구로 확인을 권한다.

새 필드는 모두 선택(optional)이다: home_plan.home_region, home_plan.binding, home_plan.taxi, home_plan.intercity,
home_plan.local_mode. 기존 필드 이름·뜻은 그대로다.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import data, geo, homeplan, hsr, pricing

BUFFER_MIN = homeplan.BUFFER_MIN
TRANSFER_WAIT_MIN = 5.0
TRANSFER_BUFFER_MIN = 10          # 환승역 막차 여유(첫 승차역은 homeplan.BUFFER_MIN 30분)
WEEKEND_EST_SHIFT = 20
OUT_OF_CITY_SURCHARGE = 0.2       # 서울 택시 시계외 할증(근사: 면제 지역 구분 없음)
TAXI_ROAD_FACTOR = 1.35
TAXI_NIGHT_KMH = 25.0

# 서울(대략, 시계 안쪽) / 수도권(대략: 연천·가평·양평·여주·이천·안성·평택·강화(교동도·석모도 등 섬 포함), 춘천·원주·천안 제외)
SEOUL_POLY = [(37.70, 127.00), (37.69, 127.10), (37.63, 127.12), (37.58, 127.18), (37.55, 127.18),
              (37.47, 127.16), (37.43, 127.07), (37.44, 126.98), (37.47, 126.90), (37.48, 126.82),
              (37.54, 126.79), (37.58, 126.80), (37.62, 126.86), (37.65, 126.92), (37.69, 126.95)]
CAPITAL_POLY = [(38.30, 126.65), (38.30, 127.20), (37.95, 127.45), (37.80, 127.62), (37.55, 127.60),
                (37.40, 127.75), (37.20, 127.75), (37.05, 127.65), (36.90, 127.40), (36.90, 126.75),
                (37.10, 126.55), (37.40, 126.30), (37.62, 126.12), (37.85, 126.12), (38.00, 126.50)]  # 서쪽: 강화 섬(교동·석모·볼음) 포함(#748)
SEOUL_CENTER = (37.5665, 126.9780)
LONG_HAUL_KM = 60.0               # 지방 출발(#375): 출발지에서 이보다 먼 집은 장거리(기차·고속버스)로 보고 귀가 구간을 뺀다

# 시간표에 없는 역의 노선별 막차 추정(평일, 서울 쪽에서 바깥으로 가는 방향 기준 — 보수적으로 이르게 잡은 가정치)
LINE_LAST_EST = [
    (r"인천\s*[12]호선|인천\d", "23:40"), (r"신분당", "23:55"), (r"수인|분당", "00:00"), (r"경의|중앙선", "23:40"),
    (r"공항", "23:40"), (r"경춘", "23:10"), (r"경강", "23:00"), (r"서해", "23:30"), (r"김포", "23:40"),
    (r"GTX", "23:30"), (r"에버|용인", "23:20"), (r"의정부", "23:30"), (r"^(1|3|4|7)호선", "00:10"),
]
LINE_LAST_DEFAULT = "23:40"

# 방향 판정용 종착 좌표(homeplan.TERMINI 에 없는 것)
EXTRA_TERMINI = {
    "금정": (37.3722, 126.9434), "서동탄": (37.1958, 127.0973), "석남": (37.5065, 126.6764),
    "의정부": (37.7386, 127.0459), "인천": (37.4762, 126.6168), "진접": (37.7206, 127.2033),
    "서울": (37.5547, 126.9707),
}

# 수도권 밖 집 → 방면 터미널
TERMINALS = {
    "seoul_stn": {"terminal": "서울역", "kind": "KTX", "lines": "경부·강릉선", "lat": 37.5547, "lng": 126.9707},
    "yongsan": {"terminal": "용산역", "kind": "KTX", "lines": "호남·전라선", "lat": 37.5299, "lng": 126.9648},
    "suseo": {"terminal": "수서역", "kind": "SRT", "lines": "경부·호남선", "lat": 37.4873, "lng": 127.1018},
    "cheongnyangni": {"terminal": "청량리역", "kind": "KTX", "lines": "강릉선·중앙선", "lat": 37.57997, "lng": 127.04774},
    "central": {"terminal": "센트럴시티(고속터미널)", "kind": "고속버스", "lines": "경부·호남·영동", "lat": 37.5050,
                "lng": 127.0050},
    "dongseoul": {"terminal": "동서울터미널", "kind": "시외·고속버스", "lines": "강원·충북·경북", "lat": 37.5349,
                  "lng": 127.0946},
}


# ------------------------------------------------------------------ 지역
def _ll(p) -> tuple[float, float]:
    return (float(p["lat"]), float(p["lng"])) if isinstance(p, dict) else (float(p[0]), float(p[1]))


def region(home) -> str | None:
    if not home:
        return None
    la, ln = _ll(home)
    if geo.point_in_poly(la, ln, SEOUL_POLY):
        return "seoul"
    if geo.point_in_poly(la, ln, CAPITAL_POLY):
        return "capital"
    return "intercity"


def pick_terminal(home, venue=None) -> dict:
    """집 방향(서울 중심 기준 방위)과 출발지(강남권이면 SRT 수서)로 방면 터미널 + 대안 터미널."""
    b = geo.bearing_deg(SEOUL_CENTER, _ll(home))
    gangnam = bool(venue) and _ll(venue)[1] > 127.02 and _ll(venue)[0] < 37.55
    if 30 <= b < 135:                       # 강원·충북 북부·경북 북부
        main, alts = "dongseoul", ["seoul_stn"]
    elif 135 <= b < 172:                    # 경부(대전·대구·부산)
        main, alts = ("suseo", ["seoul_stn", "central"]) if gangnam else ("seoul_stn", ["suseo", "central"])
    elif 172 <= b < 200:                    # 호남(전주·광주·목포)
        main, alts = ("suseo", ["yongsan", "central"]) if gangnam else ("yongsan", ["suseo", "central"])
    elif 200 <= b < 260:                    # 서해안(서산·태안·보령)
        main, alts = "central", ["yongsan"]
    else:
        main, alts = "seoul_stn", ["central"]
    t = dict(TERMINALS[main], id=main)
    t["alternatives"] = [{"id": a, **{k: TERMINALS[a][k] for k in ("terminal", "kind", "lines")}} for a in alts]
    return t


def _start_point(q: dict):
    ev = q.get("event")
    if ev:
        p = data.place(ev.get("venue_code")) or ({"lat": ev["lat"], "lng": ev["lng"]} if ev.get("lat") else None)
        if p is not None:
            return p
    if q.get("start_point"):
        return q["start_point"]
    try:
        return data.area_center(q["area"])
    except Exception:  # noqa: BLE001 - 지역을 모르면 None
        return None


HSR_CAP_SLACK_MIN = 40
HSR_MIN_COURSE_MIN = 45     # 막차에 맞춘 코스 상한이 이보다 짧으면 코스를 줄이지 않고 놓친다고 알린다


def _hsr_terminal(q: dict, home, venue) -> dict | None:
    """고속철도 시간표(hsr)로 출발역·도착역을 고른다. 안내할 열차가 없으면 None(기존 방면 터미널).

    막차를 탈 수 있게 코스가 끝나야 하는 시각이 코스 시작 + HSR_MIN_COURSE_MIN 이후면 t_limit 를 그만큼 앞당긴다."""
    if q.get("lang") == "en" or q.get("t0") is None:
        return None
    try:
        pk = hsr.pick(home, _ll(venue) if venue is not None else None, q["t0"])
    except Exception:  # noqa: BLE001 - 자료 문제로 계획이 죽지 않게
        return None
    if pk is None:
        return None
    o, d = pk["origin"], pk["dest"]
    c = hsr.coord(o)
    top = pk["ranked"][0]["last"]
    alts = [{"id": f"hsr:{r['origin']}", "terminal": hsr.station_label(r["origin"]), "kind": "KTX", "lines": r["last"]["line"]}
            for r in pk["ranked"][1:]]
    lv = hsr.latest_leave(o, d, q["t0"], _ll(venue) if venue is not None else None)
    cap = None
    lv = lv - timedelta(minutes=HSR_CAP_SLACK_MIN) if lv is not None else None   # 어림 오차 여유
    if lv is not None and lv >= q["t0"] + timedelta(minutes=HSR_MIN_COURSE_MIN):
        if lv < q["t_limit"]:
            q["t_limit"] = lv
            cap = geo.iso(lv)
    return {"id": f"hsr:{o}", "terminal": hsr.station_label(o), "kind": "KTX", "lines": top["line"], "lat": c[0], "lng": c[1],
            "alternatives": alts, "hsr": {"origin": o, "dest": d, "dest_km": pk["dest_km"], "course_cap": cap}}


def swap_home(q: dict) -> dict:
    """집이 수도권 밖이면 q 의 집을 방면 터미널로 바꾼다(제자리, q 반환). 그 밖이면 그대로.

    출발지가 수도권 밖(지방, #375)이면 서울 터미널로 바꾸지 않는다. 집이 출발지에서 LONG_HAUL_KM 넘게 떨어져 있으면
    귀가 구간을 빼고(q["home"]=None, 원래 집은 q["home_far"]) finalize 가 '장거리라 직접 확인' 문구를 붙인다.
    가까우면 집을 그대로 두고(택시·ODsay), 지방 막차 시간표는 없으므로 지어내지 않는다."""
    home = q.get("home")
    if not home:
        return q
    venue = _start_point(q)
    if venue is not None and region(venue) == "intercity":
        if geo.dist_km(_ll(venue), _ll(home)) > LONG_HAUL_KM:
            q["home_far"] = dict(home)
            q["home"] = None
        return q
    if region(home) != "intercity":
        return q
    t = _hsr_terminal(q, home, venue) or pick_terminal(home, venue)
    en = q.get("lang") == "en"
    name = f"{t['terminal']} ({t['kind']})" if not en else f"{t['terminal']} ({t['kind']}) station"
    q["home_final"] = dict(home)
    q["intercity"] = t
    q["home"] = {"lat": t["lat"], "lng": t["lng"], "name": name}
    q["home_name"] = name
    return q


# ------------------------------------------------------------------ 환승 사슬 막차
def _key(name) -> str:
    return re.sub(r"\(.*?\)|역$", "", str(name or "")).strip()


_ST: dict = {}


def _stations() -> dict:
    """역 이름 → 역(transit.json 우선, 그다음 stations_seoul.json). 막차 자료가 있는 역을 앞세운다."""
    fp = (data.fingerprint("transit"), data.fingerprint("stations_seoul"))
    if _ST.get("fp") != fp:
        idx: dict = {}
        for s in list(data.transit()["subway"]) + list(data.seoul_stations()) + list(data.capital_stations()):
            k = _key(s.get("name"))
            cur = idx.get(k)
            if cur is None or (not (cur.get("last_trains") or cur.get("last_train"))
                               and (s.get("last_trains") or s.get("last_train"))):
                idx[k] = s
            elif s.get("last_by_line") and not cur.get("last_by_line"):   # 노선별 막차(OA-109)가 있는 쪽을 앞세운다
                idx[k] = s
        _ST.clear()
        _ST.update(fp=fp, idx=idx)
    return _ST["idx"]


def find_station(name) -> dict | None:
    return _stations().get(_key(name))


def _terminus(to) -> tuple[float, float] | None:
    k = _key(to)
    c = homeplan.TERMINI.get(k) or EXTRA_TERMINI.get(k)
    if c:
        return c
    st = find_station(k)
    return (float(st["lat"]), float(st["lng"])) if st else None


def _dir_last(st: dict, target, t_ref):
    """(종착, 막차, 방향 확인 여부): target 쪽 방향들의 막차 중 가장 이른 것. 방향을 못 가리면 모든 방향 중 가장 이른 것."""
    deps, _ = homeplan.station_departures(st, t_ref)
    if not deps:
        return None
    if target is None:
        to, t = min(deps, key=lambda x: x[1])
        return to, t, False
    b = geo.bearing_deg(st, target)
    sel = [(to, t) for to, t in deps if (c := _terminus(to)) is not None
           and geo.ang_diff(geo.bearing_deg(st, c), b) <= homeplan.DIR_TOL_DEG]
    to, t = min(sel or deps, key=lambda x: x[1])
    return to, t, bool(sel)


def _timetabled(line: str) -> bool:
    """우리 시간표(1~9호선 역)가 다루는 노선인가. 그 밖(수인분당·신분당·경의중앙·공항철도 등)은 추정."""
    m = re.match(r"(\d)호선", line or "")
    return bool(m and 1 <= int(m.group(1)) <= 9)   # 9호선은 역 시간표에 방향별 막차가 있다


_LINE_KEYS = [(r"신분당", "신분당"), (r"경의|중앙선", "경의중앙"), (r"수인|분당선", "수인분당"), (r"공항", "공항철도"),
              (r"경춘", "경춘"), (r"서해", "서해"), (r"우이", "우이신설"), (r"신림", "신림"), (r"GTX|광역급행", "GTX-A"),
              (r"김포", "김포골드라인")]


def line_key(line: str) -> str | None:
    """ODsay 노선 이름 → stations_seoul.json last_by_line 열쇠('1'~'9', '경의중앙' …). 인천 1·2호선 등은 None."""
    line = str(line or "")
    if re.search(r"인천|의정부|에버|용인", line):
        return None
    m = re.match(r"(\d)호선", line)
    if m:
        return m.group(1)
    return next((k for pat, k in _LINE_KEYS if re.search(pat, line)), None)


def line_view(st: dict | None, line: str) -> dict | None:
    """그 역의 그 노선 방향별 막차(OA-109 last_by_line)만 담은 역. 노선별 값이 없으면 None."""
    k = line_key(line)
    e = ((st or {}).get("last_by_line") or {}).get(k) if k else None
    if not e or not e.get("weekday"):
        return None
    return {"name": st.get("name"), "lat": st["lat"], "lng": st["lng"], "last_trains": e["weekday"],
            "last_trains_saturday": e.get("saturday"), "last_trains_weekend": e.get("holiday") or e.get("saturday")}


def estimate_last(line: str, t_ref) -> datetime:
    """시간표에 없는 역: 노선별 보수적 추정 막차(그날 밤 운행일 기준)."""
    hm = next((v for pat, v in LINE_LAST_EST if re.search(pat, line or "")), LINE_LAST_DEFAULT)
    mins = homeplan._night_minutes(homeplan._hm(hm))
    if homeplan.is_weekend_service(t_ref):
        mins -= WEEKEND_EST_SHIFT
    return homeplan._to_dt(t_ref, mins)


def _line(sec: dict) -> str:
    n = str((sec.get("lines") or [""])[0] or "")
    return re.sub(r"^(수도권|서울)\s*", "", n) or "지하철"


def chain_binding(sections: list[dict], t_dep) -> dict | None:
    """ODsay 경로 구간 → 이 경로를 묶는 막차. 지하철 구간이 없으면 None."""
    t_dep = geo.parse_iso(t_dep) if isinstance(t_dep, str) else t_dep
    offset, rides, chain = 0.0, 0, []
    for s in sections or []:
        mode = s.get("mode")
        if mode == "subway":
            pre = offset + TRANSFER_WAIT_MIN * rides
            board = t_dep + timedelta(minutes=pre)
            st = find_station(s.get("start"))
            path = s.get("path") or []
            target = tuple(path[-1]) if path else None
            line = _line(s)
            view = line_view(st, line)
            if view is not None:
                got = _dir_last(view, target, t_dep)
            else:
                got = _dir_last(st, target, t_dep) if st and _timetabled(line) else None
            if got is not None and got[2]:
                last, est, to = got[1], False, got[0]
            elif got is not None:            # 역은 알지만 이 방향 막차를 모름 → 추정과 그 역 가장 이른 막차 중 이른 것
                last, est, to = min(got[1], estimate_last(line, t_dep)), True, None
            else:
                last, est, to = estimate_last(line, t_dep), True, None
            chain.append({"station": _key(s.get("start")) or None, "line": line, "direction": to,
                          "board_at": board, "last_train": last, "estimated": est,
                          "latest": last - timedelta(minutes=pre + (BUFFER_MIN if not chain else TRANSFER_BUFFER_MIN))})
        if mode in ("subway", "bus"):
            rides += 1
        offset += float(s.get("minutes") or 0)
    if not chain:
        return None
    b = min(chain, key=lambda c: c["latest"])
    leave = b["latest"].replace(second=0, microsecond=0)
    return {"station": b["station"], "line": b["line"], "direction": b["direction"],
            "last_train": geo.hhmm(b["last_train"]), "last_train_iso": geo.iso(b["last_train"]),
            "board_at": geo.iso(b["board_at"]), "leave_by": geo.iso(leave), "estimated": b["estimated"],
            "any_estimated": any(c["estimated"] for c in chain), "feasible": leave >= t_dep.replace(second=0, microsecond=0),
            "missed_train": any(not c["estimated"] and c["board_at"] > c["last_train"] for c in chain),
            "buffer_min": BUFFER_MIN, "transfer_buffer_min": TRANSFER_BUFFER_MIN, "transfer_wait_min": TRANSFER_WAIT_MIN,
            "chain": [{"station": c["station"], "line": c["line"], "board_at": geo.iso(c["board_at"]),
                       "last_train": geo.hhmm(c["last_train"]), "estimated": c["estimated"]} for c in chain]}


# ------------------------------------------------------------------ 택시 대안
def taxi_estimate(a, b, depart_iso: str, surcharge: bool = True) -> dict:
    la, lb = _ll(a), _ll(b)
    km = geo.dist_km(la, lb) * TAXI_ROAD_FACTOR
    mins = km / TAXI_NIGHT_KMH * 60.0
    fare = pricing.taxi_fare(km, mins, depart_iso)
    out_city = surcharge and region(lb) != "seoul"
    if out_city:
        fare = int(round(fare * (1 + OUT_OF_CITY_SURCHARGE) / 100.0)) * 100
    return {"fare_won": fare, "minutes": round(mins), "distance_km": round(km, 1), "approx": True,
            "out_of_city_surcharge": out_city, "depart": depart_iso}


# ------------------------------------------------------------------ 패키지 마무리
def _home_stop(pkg: dict) -> dict | None:
    return next((s for s in reversed(pkg.get("stops") or []) if s.get("kind") == "home"), None)


def _hp(pkg: dict) -> dict | None:
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    return hp if isinstance(hp, dict) and hp else None


def _long_haul(pkg: dict, q: dict) -> dict:
    """지방 출발에 집이 먼 경우(#375): 귀가 구간 없이 문구만. 기차·고속버스 막차 자료가 없어 시각은 지어내지 않는다."""
    far = q["home_far"]
    start = _start_point(q)
    km = round(geo.dist_km(_ll(start), _ll(far))) if start is not None else None
    en = q.get("lang") == "en"
    msg = (f"Home is far from here{f' (about {km} km)' if km else ''}, so the plan stops before the trip home. "
           "Check the last train or bus in the KORAIL, SR or express-bus app." if en else
           f"집이 여기서 멀어{f'(직선 약 {km}km)' if km else ''} 귀가 동선은 넣지 않았어요. "
           "기차·고속버스 막차는 코레일·SR·고속버스 앱에서 꼭 확인하세요.")
    hp = _hp(pkg)
    if hp is not None:
        hp["home_region"] = "long_haul"
        hp["mode"] = "long_haul"
        hp["alternatives"] = []
        hp["long_haul"] = {"distance_km": km, "last_departure": None, "last_departure_known": False, "message": msg}
    ex = list(pkg.get("explain") or [])
    at = len(ex) - 1 if ex and str(ex[-1]).startswith(("단품 합계", "Separately")) else len(ex)
    pkg["explain"] = ex[:at] + [msg] + ex[at:]
    return pkg



def _hsr_info(q: dict, t: dict, hs: dict | None) -> dict | None:
    """고속철도 막차 안내. 출발역 도착 예정(집 칸 arrive)으로 탈 수 있는지·여유를 본다. {hsr, message, last_departure} 또는 None."""
    spec = t.get("hsr")
    if not spec or hs is None or not hs.get("arrive"):
        return None
    try:
        arrive = geo.parse_iso(hs.get("terminal_arrive") or hs["arrive"])
        sm = hsr.summarize(None, spec["origin"], spec["dest"], arrive, q.get("t0"))
    except Exception:  # noqa: BLE001
        return None
    if not sm:
        return None
    first = sm["options"][0]
    sm["course_cap"] = spec.get("course_cap")
    sm["dest_km"] = spec.get("dest_km")
    if first.get("catchable"):
        msg = (f"{first['origin_name']}에 {geo.hhmm(geo.parse_iso(first['reach_by']))}까지 도착하면 {first['kind']} 막차"
               f"({first['dep']})를 탈 수 있어요. 도착 예정은 {geo.hhmm(arrive)}이에요.")
    else:
        msg = (f"{first['origin_name']} {first['kind']} 막차는 {first['dep']}에 떠나요. 이 동선은 도착이 "
               f"{-first['slack_min']}분 늦어 막차를 놓쳐요. 코스를 줄이거나 다른 출발역을 골라 주세요.")
    return {"hsr": sm, "message": msg, "last_departure": first["dep"]}


def _hsr_trip(pkg: dict, hp: dict, hs: dict, sm: dict) -> None:
    """고속철도를 탈 수 있으면 귀가 전체(마지막 가게 → 출발역 → 대기 → 열차 → 도착역 → 집 문 앞)를 한 값으로 만든다(#665).

    - sm["trip"]: total_min·parts·fare. 화면의 대중교통 카드가 이 값을 그대로 쓴다.
    - hp.home_options: 같은 값을 가진 기본 대중교통 선택지 하나(시간 막대·귀가 요약·예약이 같은 도착 시각을 본다).
    - 집 칸(terminal)의 arrive 는 집 도착 시각으로 옮기고, 출발역 도착 시각은 terminal_arrive 에 남긴다."""
    first = sm["options"][0]
    if not first.get("catchable"):
        return
    shops = [s for s in pkg.get("stops") or [] if s.get("kind") != "home"]
    t_stn = geo.parse_iso(first["arrive_iso"])
    start = geo.parse_iso(hp.get("depart") or (shops[-1].get("depart") if shops else None) or hs["arrive"]) if shops else None
    if start is None:
        return
    dep, arr = geo.parse_iso(first["dep_iso"]), geo.parse_iso(first["arr_iso"])
    lm = hp.get("last_mile") if isinstance(hp.get("last_mile"), dict) else None
    lm_min = round(float(lm.get("minutes") or 0)) if lm else 0
    home_at = arr + timedelta(minutes=lm_min)
    to_stn = max(0, round((t_stn - start).total_seconds() / 60))
    wait = max(0, round((dep - t_stn).total_seconds() / 60))
    parts = {"to_station_min": to_stn, "wait_min": wait, "ride_min": int(first["minutes"]), "last_leg_min": lm_min}
    opts = [o for o in hp.get("home_options") or [] if isinstance(o, dict)]
    base = next((o for o in opts if o.get("default") and o.get("kind") not in ("taxi", "car")), None)         or next((o for o in opts if o.get("kind") not in ("taxi", "car")), None)
    local_fare = int((base or {}).get("fare_won") or (hp.get("route") or {}).get("fare_won") or 0)
    ktx = first.get("fare_won")
    ride_secs = [dict(s) for s in (base or {}).get("sections") or [] if isinstance(s, dict)]
    if not ride_secs:
        ride_secs = [{"mode": "subway", "minutes": to_stn, "from_name": shops[-1].get("name") if shops else None,
                      "to_name": first["origin_name"]}]
    train = {"mode": "train", "line": first["kind"], "minutes": int(first["minutes"]), "wait_min": wait,
             "from_name": first["origin_name"], "to_name": first["dest_name"] + ("" if first["dest_name"].endswith("역") else "역"),
             "start": first["origin_name"], "end": first["dest_name"] + ("" if first["dest_name"].endswith("역") else "역"), "dep": first["dep"], "arr": first["arr"]}
    if ktx:
        train["fare_won"] = int(ktx)
    secs = ride_secs + [train]
    if lm and lm_min >= 0:
        last = {"mode": "taxi" if lm.get("mode") == "taxi" else "walk", "minutes": lm_min, "from_name": train["to_name"], "to_name": "집"}
        if isinstance(lm.get("distance_km"), (int, float)):
            last["distance_m"] = round(float(lm["distance_km"]) * 1000)
        if lm.get("mode") == "taxi" and lm.get("fare_won"):
            last["fare_won"] = int(lm["fare_won"])
        secs.append(last)
    total = to_stn + wait + parts["ride_min"] + lm_min
    trip = {"total_min": total, "parts": parts, "depart_iso": geo.iso(start), "arrive_iso": geo.iso(home_at),
            "local_fare_won": local_fare or None, "ktx_fare_won": int(ktx) if ktx else None,
            "fare_won": (local_fare + int(ktx)) if ktx else None}
    sm["trip"] = trip
    new = {"kind": (base or {}).get("kind") or "recommended", "label": (base or {}).get("label") or "추천 길", "default": True,
           "depart_at": geo.iso(start), "arrive_at": geo.iso(home_at), "total_min": total,
           "walk_min": (base or {}).get("walk_min") or 0.0, "transfers": ((base or {}).get("transfers") or 0) + 1,
           "source": (base or {}).get("source") or "estimate", "sections": secs, "last_departure": first["dep"], "hsr": True}
    if trip["fare_won"]:
        new["fare_won"] = trip["fare_won"]
    elif local_fare:
        new["fare_won"] = local_fare
    hp["home_options"] = [new] + [o for o in opts if o.get("kind") in ("taxi", "car")]
    if "terminal_arrive" not in hs:
        hs["terminal_arrive"] = hs.get("arrive")
    hs["arrive"] = hs["depart"] = geo.iso(home_at)


def finalize(pkg: dict, q: dict) -> dict:
    """home_plan 에 home_region·taxi(수도권)·intercity(지방)를 붙인다. 집이 없으면 그대로.

    지방 출발(#375): 가까운 집은 home_region="local"(택시 근사, 시계외 할증 없음), 먼 집은 _long_haul."""
    if q.get("home_far") and not q.get("home"):
        return _long_haul(pkg, q)
    home = q.get("home_final") or q.get("home")
    hp = _hp(pkg)
    if not home or hp is None:
        return pkg
    start = _start_point(q)
    local = not q.get("home_final") and start is not None and region(start) == "intercity"
    reg = "intercity" if q.get("home_final") else ("local" if local else region(home))
    hp["home_region"] = reg
    stops = [s for s in pkg.get("stops") or [] if s.get("kind") != "home"]
    last = stops[-1] if stops else None
    dep = hp.get("depart") or (last or {}).get("depart")
    en = q.get("lang") == "en"
    if last and last.get("lat") is not None and dep:
        tx = taxi_estimate(last, q["home"], dep)
        if reg == "local" and tx["out_of_city_surcharge"]:   # 서울 요금 기준 근사라 서울 시계외 할증은 뺀다
            tx = taxi_estimate(last, q["home"], dep, surcharge=False)
        if reg == "intercity":
            tx["to"] = q["intercity"]["terminal"]
        hp["taxi"] = tx
    if reg == "capital" and not hp.get("binding") and hp.get("mode") == "subway":
        hp["binding"] = {"station": hp.get("station"), "last_train": hp.get("last_train"), "leave_by": hp.get("leave_by"),
                         "estimated": True, "any_estimated": True, "chain": [], "source": "approx",
                         "note": ("Route not received: transfer-station last trains unchecked" if en else
                                  "경로를 받지 못해 환승역 막차는 확인하지 못했어요(승차역 막차만 반영)")}
    if reg == "intercity":
        t = q["intercity"]
        hp["local_mode"] = hp.get("mode")
        hp["mode"] = "intercity"
        hs = _home_stop(pkg)
        hs_info = _hsr_info(q, t, hs)
        if hs_info is not None:
            msg = hs_info["message"]
        else:
            msg = (f"Home is outside the capital area: this plan takes you to {t['terminal']} ({t['kind']}). "
                   f"We have no {t['kind']} timetable — check the last departure in the operator's app."
                   if en else
                   f"집이 수도권 밖이라 {t['terminal']}({t['kind']} {t['lines']})까지 안내해요. "
                   f"{t['kind']}·고속버스 막차 시간표는 앱에 없으니 코레일·SR·고속버스 앱에서 막차를 꼭 확인하세요.")
        hp["intercity"] = {"terminal": t["terminal"], "kind": t["kind"], "lines": t["lines"], "lat": t["lat"],
                           "lng": t["lng"], "alternatives": t["alternatives"],
                           "last_departure": hs_info["last_departure"] if hs_info else None,
                           "last_departure_known": bool(hs_info),
                           "home": {"lat": q["home_final"]["lat"], "lng": q["home_final"]["lng"]},
                           "message": msg}
        if hs_info is not None:
            hp["intercity"]["hsr"] = hs_info["hsr"]
            _hsr_trip(pkg, hp, hs, hs_info["hsr"])
        ex = list(pkg.get("explain") or [])
        at = len(ex) - 1 if ex and str(ex[-1]).startswith(("단품 합계", "Separately")) else len(ex)
        pkg["explain"] = ex[:at] + [msg] + ex[at:]
        if hs is not None:
            hs["terminal"] = True
    return pkg
