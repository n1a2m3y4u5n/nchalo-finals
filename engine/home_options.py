"""귀가 선택지(home_plan.home_options): 집까지 가는 길을 하나가 아니라 여럿 보여 준다.

- 대중교통 선택지는 귀가 경로를 고를 때 이미 받은 응답(ODsay path[] · 서울시 itemList · 자체 지하철 라우터 paths)에서만 만든다.
  선택지 때문에 외부 호출을 더 하지 않는다.
- 종류(kind)와 이름(label): fastest 가장 빠른 길 · fewest_transfers 환승 적은 길 · subway_only 지하철만 · bus_only 버스만 ·
  night_bus 심야버스(출발이 23:30~05:00 이고 N버스를 타는 경로) · taxi 택시. 기본 경로(home_plan.route 와 같은 경로)가
  어느 종류에도 들지 않으면 recommended 추천 길 로 넣는다. 같은 경로는 한 번만(타는 구간의 노선·승하차역으로 비교).
- 택시 선택지는 카카오모빌리티 길찾기(source "kakao_navi")를 받았으면 요금·시간과 함께 도로를 따라 그린 선 path([[lat,lng],…] ≤300점, sections[0].path 도 같은 값)를
  준다. 못 받으면 근사(source "estimate")이고 path 키는 없다(지도는 직선).
- 대중교통은 최대 4개, 택시까지 최대 5개. default=true 인 선택지가 지금의 home_plan.route 와 같은 경로다.
- 모르는 값은 넣지 않는다(지어내지 않음). 출처별로 채워지는 필드는 contracts/api.md 참고.
"""
from __future__ import annotations

import re
from datetime import timedelta

from . import geo

LABELS = {"fastest": "가장 빠른 길", "fewest_transfers": "환승 적은 길", "subway_only": "지하철만", "bus_only": "버스만",
          "night_bus": "심야버스", "recommended": "추천 길", "taxi": "택시"}
MAX_TRANSIT = 4
MAX_OPTIONS = 5
NIGHT_FROM_MIN = 23 * 60 + 30
NIGHT_UNTIL_MIN = 5 * 60

_SUBWAY_COLORS = [(r"신분당", "#D4003B"), (r"우이신설", "#B0CE18"), (r"신림", "#6789CA"), (r"서해", "#81A914"),
                  (r"의정부", "#FDA600"), (r"에버라인|용인", "#56AD2D"), (r"김포", "#A17E46"), (r"경춘", "#0C8E72"),
                  (r"수인|분당", "#FABE00"), (r"경의|중앙선", "#77C4A3"), (r"공항", "#0090D2"), (r"GTX-?A", "#9A6292"),
                  (r"인천\s*1", "#7CA8D5"), (r"인천\s*2", "#ED8B00"),
                  (r"^1호선", "#0052A4"), (r"^2호선", "#00A84D"), (r"^3호선", "#EF7C1C"), (r"^4호선", "#00A5DE"),
                  (r"^5호선", "#996CAC"), (r"^6호선", "#CD7C2F"), (r"^7호선", "#747F00"), (r"^8호선", "#E6186C"),
                  (r"^9호선", "#BDB092")]
_BUS = {"trunk": "#3D5BAB", "branch": "#5BB025", "express": "#E60012"}
_MODE = {"walk": "walk", "subway": "subway", "bus": "bus", "taxi": "taxi", "train": "train",
         "express_bus": "bus", "intercity_bus": "bus"}


def line_color(sec: dict) -> str | None:
    """노선 공식 색(web/js/move-transit.js lineColor 와 같은 표). 모르면 None."""
    name = re.sub(r"^(수도권|서울)\s*", "", str((sec.get("lines") or [""])[0] or ""))
    if sec.get("mode") == "subway":
        return next((c for pat, c in _SUBWAY_COLORS if re.search(pat, name)), None)
    if sec.get("mode") == "bus":
        t = sec.get("bus_type")
        if t == 11:
            return _BUS["trunk"]
        if t == 12:
            return _BUS["branch"]
        if t in (4, 14, 15):
            return _BUS["express"]
        n = re.sub(r"번$", "", name)
        if re.fullmatch(r"9\d{3}", n) or n.startswith("M"):
            return _BUS["express"]
        if re.fullmatch(r"\d{4}", n):
            return _BUS["branch"]
        if re.fullmatch(r"\d{3}", n):
            return _BUS["trunk"]
    return None


def _rides(p: dict) -> list[dict]:
    return [s for s in p.get("sections") or [] if s.get("mode") not in ("walk", None)]


def signature(p: dict) -> tuple:
    return tuple((s.get("mode"), str((s.get("lines") or [""])[0] or ""), s.get("start"), s.get("end")) for s in _rides(p))


def _bus_no(s: dict) -> str:
    return str((s.get("lines") or [""])[0] or "")


def _is_night_bus(s: dict) -> bool:
    return s.get("mode") == "bus" and _bus_no(s).upper().startswith("N")


def is_night(depart) -> bool:
    m = depart.hour * 60 + depart.minute
    return m >= NIGHT_FROM_MIN or m < NIGHT_UNTIL_MIN


def _pt(v) -> list[float] | None:
    try:
        return [round(float(v[0]), 5), round(float(v[1]), 5)]
    except (TypeError, ValueError, IndexError):
        return None


def sections(p: dict, a: dict, b: dict) -> list[dict]:
    """선택지 구간: mode·minutes·distance_m 와, 출처가 준 만큼 line/bus_no·line_color·from_name·to_name·direction·
    stops·exit_no·path·start_point."""
    from .transit_route import line_name
    secs = p.get("sections") or []
    out = []
    pos = _pt((a.get("lat"), a.get("lng")))
    for i, s in enumerate(secs):
        mode = _MODE.get(s.get("mode"))
        if mode is None:
            continue
        sec: dict = {"mode": mode, "minutes": round(float(s.get("minutes") or 0), 1)}
        if float(s.get("distance_m") or 0) > 0:
            sec["distance_m"] = round(float(s["distance_m"]))
        path = [q for q in (_pt(x) for x in s.get("path") or []) if q]
        if mode == "walk":
            prev = next((x for x in reversed(secs[:i]) if x.get("mode") != "walk"), None)
            nxt = next((x for x in secs[i + 1:] if x.get("mode") != "walk"), None)
            if prev is not None and prev.get("end"):
                sec["from_name"] = prev["end"]
            if nxt is not None and nxt.get("start"):
                sec["to_name"] = nxt["start"]
            if i == len(secs) - 1 and b.get("lat") is not None:
                sec["to_name"] = "집"
            if pos:
                sec["start_point"] = pos
            if i + 1 < len(secs) and (secs[i + 1].get("path") or []):
                pos = _pt(secs[i + 1]["path"][0])
            out.append(sec)
            continue
        if mode == "subway":
            sec["line"] = line_name(s)
        elif mode == "bus" and _bus_no(s):
            sec["bus_no"] = _bus_no(s)
            sec["line"] = line_name(s)
        elif s.get("lines"):
            sec["line"] = str(s["lines"][0])
        color = line_color(s)
        if color:
            sec["line_color"] = color
        for src, dst in (("start", "from_name"), ("end", "to_name"), ("direction", "direction"),
                         ("exit_no", "exit_no"), ("start_exit_no", "start_exit_no"), ("bus_type", "bus_type"),
                         ("bus_route_id", "bus_route_id"), ("ars_id", "ars_id")):
            if s.get(src) not in (None, ""):
                sec[dst] = s[src]
        if int(s.get("stations") or 0) > 0:
            sec["stops"] = int(s["stations"])
        if path:
            sec["path"] = path
            sec["start_point"] = path[0]
            pos = path[-1]
        elif pos:
            sec["start_point"] = pos
        out.append(sec)
    return out


def option(kind: str, p: dict, meta: dict, a: dict, b: dict, t_dep, wait_min: float, default: bool = False) -> dict:
    rides = _rides(p)
    total = round(float(p["total_min"]) + wait_min)
    src = p.get("source") or "odsay"
    o = {"kind": kind, "label": LABELS[kind], "default": default, "depart_at": geo.iso(t_dep),
         "arrive_at": geo.iso(t_dep + timedelta(minutes=total)), "total_min": total,
         "fare_won": int(p.get("fare_won") or 0),
         "walk_min": round(sum(float(s.get("minutes") or 0) for s in p.get("sections") or [] if s.get("mode") == "walk"), 1),
         "transfers": max(0, len(rides) - 1), "source": src, "sections": sections(p, a, b)}
    if src in ("seoul", "local") or p.get("fare_approx"):
        o["fare_approx"] = True
    if meta.get("last_train") is not None:
        o["last_departure"] = geo.hhmm(meta["last_train"])
    if meta.get("binding") and not meta["binding"].get("feasible", True):
        o["last_train_tight"] = True
    if not o["fare_won"]:
        del o["fare_won"]
    return o


def transit_options(ranked: list[tuple[dict, dict]], a: dict, b: dict, t_dep, wait_min: float) -> list[dict]:
    """ranked = transit_route.rank_home_paths 결과(첫째가 기본 경로). 종류별 대표 경로를 골라 중복 없이 돌려준다."""
    if not ranked:
        return []
    default_sig = signature(ranked[0][0])
    pool = [(p, m) for p, m in ranked
            if signature(p) == default_sig or not (m.get("binding") and not m["binding"].get("feasible", True))]
    night = is_night(t_dep)

    def tmin(x):
        return float(x[0]["total_min"])

    def modes(x):
        return {s.get("mode") for s in _rides(x[0])}

    picks = [("fastest", min(pool, key=tmin)),
             ("fewest_transfers", min(pool, key=lambda x: (len(_rides(x[0])), tmin(x))))]
    for kind, test in (("subway_only", lambda x: modes(x) == {"subway"}), ("bus_only", lambda x: modes(x) == {"bus"}),
                       ("night_bus", lambda x: night and any(_is_night_bus(s) for s in _rides(x[0])))):
        cand = [x for x in pool if test(x)]
        if cand:
            picks.append((kind, min(cand, key=tmin)))
    out, seen = [], set()
    for kind, (p, m) in picks:
        sig = signature(p)
        if sig in seen:
            continue
        seen.add(sig)
        out.append(option(kind, p, m, a, b, t_dep, wait_min, default=sig == default_sig))
    if default_sig not in seen:
        out.insert(0, option("recommended", ranked[0][0], ranked[0][1], a, b, t_dep, wait_min, default=True))
    else:
        out.sort(key=lambda o: not o["default"])          # 기본 경로가 맨 앞
    return out[:MAX_TRANSIT]


def _hp(pkg: dict) -> dict | None:
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    return hp if isinstance(hp, dict) and hp else None


def taxi_option(pkg: dict, hp: dict) -> dict | None:
    """택시: 카카오모빌리티 길찾기 요금(home_plan.car, source kakao)이 있으면 그것, 없으면 farhome 택시 근사(estimate)."""
    stops = [s for s in pkg.get("stops") or [] if s.get("kind") != "home" and s.get("lat") is not None]
    if not stops:
        return None
    last = stops[-1]
    car, tx = hp.get("car") or {}, hp.get("taxi") or {}
    dep = tx.get("depart") or hp.get("depart") or last.get("depart")
    if not dep:
        return None
    path = hp.get("_taxi_path") if isinstance(hp.get("_taxi_path"), list) else None
    if car.get("source") == "kakao" and car.get("taxi_won") and car.get("minutes") is not None:
        mins, fare, km, src = float(car["minutes"]), int(car["taxi_won"]) + int(car.get("toll_won") or 0), car.get("distance_km"), "kakao_navi"
    elif tx.get("fare_won") and tx.get("minutes") is not None:
        mins, fare, km, src = float(tx["minutes"]), int(tx["fare_won"]), tx.get("distance_km"), "estimate"
    else:
        return None
    t_dep = geo.parse_iso(dep)
    sec = {"mode": "taxi", "minutes": round(mins, 1), "start_point": _pt((last["lat"], last["lng"]))}
    if km:
        sec["distance_m"] = round(float(km) * 1000)
    if last.get("name"):
        sec["from_name"] = last["name"]
    sec["to_name"] = "집"
    o = {"kind": "taxi", "label": LABELS["taxi"], "default": False, "depart_at": geo.iso(t_dep),
         "arrive_at": geo.iso(t_dep + timedelta(minutes=round(mins))), "total_min": round(mins), "fare_won": fare,
         "walk_min": 0.0, "transfers": 0, "source": src, "sections": [sec]}
    if src == "estimate":
        o["fare_approx"] = True
    elif path and len(path) >= 2:                       # 카카오모빌리티 도로 선(≤300점). 없으면 키를 두지 않는다(지도는 직선)
        o["path"] = sec["path"] = path
    return o


def finish(pkg: dict, q: dict) -> dict:
    """대중교통 선택지(transit_route 가 붙임) 뒤에 택시를 붙인다. 대중교통 귀가를 시도한 패키지(home_plan.route 있음)만."""
    hp = _hp(pkg)
    if hp is None:
        return pkg
    if not hp.get("route") or hp.get("home_region") in ("intercity", "long_haul"):
        hp.pop("_taxi_path", None)
        return pkg
    opts = list(hp.get("home_options") or [])[:MAX_TRANSIT]
    tx = taxi_option(pkg, hp)
    hp.pop("_taxi_path", None)                          # homecar 가 넘긴 임시 값: 응답에 남기지 않는다
    if tx:
        opts.append(tx)
    if opts:
        hp["home_options"] = opts[:MAX_OPTIONS]
    return pkg
