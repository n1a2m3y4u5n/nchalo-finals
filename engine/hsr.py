"""고속철도(KTX) 귀가(#628): 지방 집 → 도착역, 서울 방면 출발역(서울역·용산·수서·청량리), 막차, 소요, 운임.

자료: data/hsr_lasttrains.json — 공공데이터포털 파일데이터 '(주)에스알 열차운임 및 시간표'(15154727, 2026-09-01 기준)를
pipeline/build_hsr.py 가 줄인 것. 시각·운임은 원본 값 그대로이고, 값이 없으면 지어내지 않고 비운다(운임 None).
(국토교통부 TAGO 열차정보 API 는 이 키로 쓸 수 없어(SERVICE_KEY_IS_NOT_REGISTERED_ERROR) 파일 자료로 갔다.
 시간표 파일이 곧 '날짜별 호출 캐시'를 대신해, 실행 중 외부 호출은 0회다.)

규칙
  - 막차 여유는 지하철 막차 가드와 같은 homeplan.BUFFER_MIN(30분): 출발역에 (열차 출발 − 30분)까지 도착해야 한다.
  - 운행일은 홈플랜과 같은 service_day(새벽 4시 기준)로 보고, 열차 비고(월화수목·금토일 …)의 요일과 맞춘다.
    공휴일(homeplan.KR_HOLIDAYS)은 '일'로 본다.
  - 도착역은 집에서 가장 가까운, 서울 방면 출발역에서 직통 열차가 있는 역(MAX_HOME_KM 안). 밖이면 None(기존 터미널 안내).
  - 출발역 고르기(pick): 출발지에서 역까지 가는 시간(직선×1.3, 시속 25km + 10분)을 빼고도 막차가 가장 늦은 역.
  - 운임은 일반실 운임(원). 노선 변형(경주·구포 경유 등)마다 운임표 시트가 달라, 열차가 서는 역 집합으로 시트를 고르고
    시트가 둘 이상으로 갈리면(운임이 서로 다르면) 비워 둔다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import data, geo, homeplan

ORIGINS = ["서울", "용산", "수서", "청량리"]                  # 서울 방면 출발역(행신·광명 등은 쓰지 않는다)
ORIGIN_NAME = {"서울": "서울역", "용산": "용산역", "수서": "수서역", "청량리": "청량리역"}
BUFFER_MIN = homeplan.BUFFER_MIN                           # 막차 30분 전 도착(지하철 막차 가드와 같다)
MAX_HOME_KM = 45.0                                         # 집에서 도착역까지 이보다 멀면 고속철도로 안내하지 않는다
STATION_KMH = 25.0                                         # 출발지 → 출발역 이동 어림(pick 전용)
STATION_FIXED_MIN = 10
GROUND_KMH = 30.0                                          # 도착역 → 집(택시) 어림
KIND_LABEL = {"KTX-산천": "KTX", "KTX-청룡": "KTX", "KTX-이음": "KTX-이음", "KTX": "KTX", "SRT": "SRT"}
DAYS = "월화수목금토일"
DEST_NAME = {"서울": "서울역", "용산": "용산역"}


def _doc() -> dict:
    return data.load("hsr_lasttrains")


def _coords() -> dict:
    return _doc().get("coords") or {}


def coord(station: str):
    c = _coords().get(station)
    return (float(c[0]), float(c[1])) if c else None


def station_label(name: str) -> str:
    """'부산' → '부산역', '진부(오대산)' → '진부(오대산)역'."""
    return ORIGIN_NAME.get(name) or (name if name.endswith("역") else f"{name}역")


# ------------------------------------------------------------------ 운행일·시각
def service_dt(t: datetime):
    """(운행일 date, 그날 0시 기준 분, 요일 글자). 새벽 4시 전은 전날 밤으로 본다(homeplan.service_day)."""
    t = geo.parse_iso(t) if isinstance(t, str) else t
    sd = homeplan.service_day(t)
    base = datetime.combine(sd, datetime.min.time()).replace(tzinfo=geo.KST)
    mins = int((t - base).total_seconds() // 60)
    letter = "일" if sd in homeplan.KR_HOLIDAYS else DAYS[sd.weekday()]
    return sd, mins, letter


def _runs(train: dict, letter: str) -> bool:
    d = train.get("days")
    return bool(d) and letter in d


def hm(mins: int) -> str:
    return f"{(mins // 60) % 24:02d}:{mins % 60:02d}"


def at_dt(sd, mins: int) -> datetime:
    return datetime.combine(sd, datetime.min.time()).replace(tzinfo=geo.KST) + timedelta(minutes=mins)


# ------------------------------------------------------------------ 열차 찾기
def _segment(train: dict, o: str, d: str):
    names = [s for s, _ in train["stops"]]
    if o in names and d in names and names.index(o) < names.index(d):
        i, j = names.index(o), names.index(d)
        return train["stops"][i:j + 1]
    return None


def trains_between(o: str, d: str, letter: str | None = None) -> list[dict]:
    """o → d 직통 열차(출발 분 오름차순). {no, kind, line, dep, arr, minutes, stops}. letter 를 주면 그 요일에 도는 열차만."""
    out = []
    for t in _doc()["trains"]:
        seg = _segment(t, o, d)
        if seg is None or (letter is not None and not _runs(t, letter)):
            continue
        out.append({"no": t["no"], "kind": t["kind"], "line": t["line"], "note": t.get("note"), "dep": seg[0][1],
                    "arr": seg[-1][1], "minutes": seg[-1][1] - seg[0][1], "stops": [s for s, _ in seg]})
    return sorted(out, key=lambda x: (x["dep"], x["no"]))


def fare_won(o: str, d: str, stops: list[str]) -> int | None:
    """일반실 운임. 이 열차가 서는 역 집합을 품은 운임표 시트 중 운임이 하나로 정해지면 그 값, 아니면 None."""
    sheets = _doc().get("fares") or []
    seg = set(stops) & {x for sh in sheets for x in sh["stations"]}    # 운임표에 없는 간이 정차역(만종 등)은 따지지 않는다
    cands = []
    for sh in sheets:
        w = (sh["fare"].get(o) or {}).get(d)
        if w is not None and seg <= set(sh["stations"]):
            cands.append((len(sh["stations"]), sh, w))
    if not cands:
        return None
    if len({w for _, _, w in cands}) == 1:
        return cands[0][2]
    east = bool(seg & {"경주", "울산"})                       # 동해선 경유 열차는 경주·울산에 선다
    c2 = [c for c in cands if ("경주" in c[1]["stations"]) == east]
    if c2 and len({w for _, _, w in c2}) == 1:
        return c2[0][2]
    pool = c2 or cands
    low = min(n for n, _, _ in pool)
    best = [w for n, _, w in pool if n == low]
    return best[0] if len(set(best)) == 1 else None


# ------------------------------------------------------------------ 도착역·출발역
def _origins_to(d: str) -> list[str]:
    return [o for o in ORIGINS if any(_segment(t, o, d) for t in _doc()["trains"])]


def dest_station(home, start=None, ref=None) -> dict | None:
    """집 근처에서 서울 방면 출발역 직통 열차가 있는 도착역. {station, km} 또는 None.

    ref(계획 시작 시각)를 주면 MAX_HOME_KM 안의 역 중 '막차 − 출발지에서 출발역까지 − 도착역에서 집까지'가 가장 늦은 역
    (울산처럼 도심 역은 이른 열차뿐이고 고속철도역은 멀 때 막차가 늦은 쪽)을, 안 주면 가장 가까운 역을 고른다."""
    h = (float(home["lat"]), float(home["lng"])) if isinstance(home, dict) else (float(home[0]), float(home[1]))
    served = {s for t in _doc()["trains"] for s, _ in t["stops"] if s not in ORIGINS}
    near = []
    for s in served:
        c = coord(s)
        km = geo.dist_km(h, c) if c else None
        if km is not None and km <= MAX_HOME_KM and _origins_to(s):
            near.append((km, s))
    if not near:
        return None
    near.sort()
    if ref is None:
        return {"station": near[0][1], "km": round(near[0][0], 1)}
    best = None
    for km, s in near:
        r = rank_origins(s, start, ref)
        if not r:
            continue
        sc = r[0]["score"] - (km * geo.ROUTE_FACTOR / GROUND_KMH * 60.0 + STATION_FIXED_MIN)
        if best is None or sc > best[0]:
            best = (sc, km, s)
    return {"station": best[2], "km": round(best[1], 1)} if best else None


def est_to_station_min(frm, o: str) -> float:
    c = coord(o)
    return geo.dist_km(frm, c) * geo.ROUTE_FACTOR / STATION_KMH * 60.0 + STATION_FIXED_MIN


def last_train(o: str, d: str, letter: str) -> dict | None:
    ts = trains_between(o, d, letter)
    return ts[-1] if ts else None


def rank_origins(d: str, start, ref) -> list[dict]:
    """도착역 d 로 가는 출발역을 '막차 − 출발지에서 역까지 시간'이 늦은 순으로. start 는 (lat,lng) 또는 None."""
    _, _, letter = service_dt(ref)
    out = []
    for o in _origins_to(d):
        lt = last_train(o, d, letter)
        if lt is None:
            continue
        est = est_to_station_min(start, o) if start is not None else 0.0
        out.append({"origin": o, "last": lt, "est_min": round(est), "score": lt["dep"] - BUFFER_MIN - est})
    return sorted(out, key=lambda x: (-x["score"], ORIGINS.index(x["origin"])))


def pick(home, start, ref) -> dict | None:
    """swap_home 용: {origin, dest, dest_km, ranked[...]} 또는 None(고속철도 안내 불가)."""
    ds = dest_station(home, start, ref)
    if ds is None:
        return None
    ranked = rank_origins(ds["station"], start, ref)
    if not ranked:
        return None
    return {"origin": ranked[0]["origin"], "dest": ds["station"], "dest_km": ds["km"], "ranked": ranked}


def latest_leave(o: str, d: str, ref, start) -> datetime | None:
    """pick 단계 어림: 이 시각까지 출발지를 떠나야 막차를 탄다(역까지 어림 시간·여유 포함). 코스 길이 상한에 쓴다."""
    sd, _, letter = service_dt(ref)
    lt = last_train(o, d, letter)
    if lt is None:
        return None
    est = est_to_station_min(start, o) if start is not None else 0.0
    return at_dt(sd, lt["dep"]) - timedelta(minutes=BUFFER_MIN + est)


# ------------------------------------------------------------------ 결과
def option(o: str, d: str, t: dict, sd, arrive: datetime | None, kind_label: str | None = None) -> dict:
    """막차 한 줄. arrive(그 출발역 도착 예정)를 주면 탈 수 있는지·여유를 함께 낸다."""
    dep_dt = at_dt(sd, t["dep"])
    arr_dt = at_dt(sd, t["arr"])
    fare = fare_won(o, d, t["stops"])
    kind = kind_label or KIND_LABEL.get(t["kind"], t["kind"])
    out = {"origin": o, "origin_name": station_label(o), "dest": d, "dest_name": d, "kind": kind, "train_no": t["no"],
           "line": t["line"], "dep": hm(t["dep"]), "arr": hm(t["arr"]), "dep_iso": geo.iso(dep_dt), "arr_iso": geo.iso(arr_dt),
           "next_day": t["arr"] >= 1440, "minutes": t["minutes"], "fare_won": fare, "last": True,
           "reach_by": geo.iso(dep_dt - timedelta(minutes=BUFFER_MIN)), "buffer_min": BUFFER_MIN}
    if arrive is not None:
        slack = round((dep_dt - timedelta(minutes=BUFFER_MIN) - arrive).total_seconds() / 60)
        out["arrive_iso"] = geo.iso(arrive)
        out["slack_min"] = slack
        out["catchable"] = slack >= 0
    out["text"] = line_text(out)
    return out


def line_text(o: dict) -> str:
    """'서울역 KTX 22:49 → 부산 01:12 · 59,800원 · 막차' (운임 없으면 그 칸 생략)."""
    parts = [f"{o['origin_name']} {o['kind']} {o['dep']} → {o['dest_name']} {o['arr']}"]
    if o.get("fare_won"):
        parts.append(f"{o['fare_won']:,}원")
    parts.append("막차")
    return " · ".join(parts)


def summarize(home, origin: str, dest: str, arrive: datetime, ref) -> dict | None:
    """선택한 출발역(origin)에서 도착 예정(arrive)으로 본 막차 + 같은 도착역의 다른 출발역 막차. 열차가 없으면 None."""
    sd, _, letter = service_dt(arrive)
    main_t = last_train(origin, dest, letter)
    opts = []
    if main_t is not None:
        opts.append(option(origin, dest, main_t, sd, arrive))
    for o in _origins_to(dest):
        if o == origin:
            continue
        t = last_train(o, dest, letter)
        if t is not None:
            opts.append(option(o, dest, t, sd, None))
    if not opts:
        return None
    opts.sort(key=lambda x: (x["origin"] != origin, x["dep_iso"]), reverse=False)
    opts = opts[:1] + sorted(opts[1:], key=lambda x: x["dep_iso"], reverse=True)
    first = opts[0]
    return {"dest": dest, "dest_name": station_label(dest), "origin": origin, "service_date": sd.isoformat(),
            "weekday": letter, "buffer_min": BUFFER_MIN, "options": opts,
            "catchable": bool(first.get("catchable")), "missed_by_min": (-first["slack_min"] if first.get("slack_min", 0) < 0 else 0),
            "source": {"name": "(주)에스알 열차운임 및 시간표", "effective": "2026-09-01"}}
