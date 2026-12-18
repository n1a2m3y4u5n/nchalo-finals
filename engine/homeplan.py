"""귀가 계획과 막차 가드레일 (J02 ②, concept '집에는 같이').

last_ride(area, point, home, t): 마지막 거점(point)에서 걸어갈 수 있는 역들의 '그날 밤' 귀가 방향 막차와
  leave_by(마지막 가게를 나서야 하는 시각)를 계산한다.
  - 운행일: 04시 전은 전날 밤. 토·일·공휴일 운행일이면 주말 시간표(transit.json last_train_weekend).
    방향별 주말 막차가 없으면 평일 방향별 막차를 (평일 막차 − 주말 막차)만큼 당기고, 주말 값도 없으면
    60분 당긴다(평일 1시·주말 0시 종착 기준, research/02a 2-2).
  - 귀가 방향: 방향별 막차의 종착(to) 좌표를 알면 역→종착 방위와 역→집 방위가 75° 안인 방향만 쓰고,
    그중 **가장 이른** 막차를 고른다(짧은 회차 열차에 기대지 않는 보수적 선택). 모르면 모든 방향 중 가장 이른 막차.
  - 집이 12km보다 멀면 환승 여유 15분을 더 둔다.
  - leave_by = 막차 − 30분(역 도착 여유) − 환승 여유 − 도보 시간. 역은 1.5km 안에서 leave_by 가 가장 늦은 곳.
  - 붐비는 행사장 역 피하기(avoid, depart): 출발 시각(depart)에 걸어가면 행사장 역 줄이 서 있는 구간(queue_window)에
    도착하는 경우, 걸어갈 수 있는 다른 역(leave_by 안)을 먼저 고르고, 없으면 줄이 빠진 뒤로 출발을 미룬다(leave_by 안).
    둘 다 안 되면 막차 보장을 우선해 그 역을 그대로 쓴다(queue=True).
queue_window(station, arrivals, t0): 분당 도착 → exitwave 처리용량·유체 대기행렬로 '예상 대기 3분 이상' 구간.
forecast_queue_window(area, event): 실측 보정 퇴장 분포(simulate.EXIT_FIT)로 그 행사의 행사장 역 줄 구간을 예측.
bandi_note(area): 반딧불이버스(심야 좌석 급행, 23:20~05:30, 3,000원) 노선이 이 지역을 지나는지.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from . import data, geo

BUFFER_MIN = 30            # 막차 30분 전 역 도착
FAR_HOME_KM = 12.0
TRANSFER_MARGIN_MIN = 15
DIR_TOL_DEG = 75.0
QUEUE_WAIT_MIN = 3.0       # 예상 대기 3분 이상이면 '줄 서는 구간'으로 보고 귀가 역에서 피한다 — 가정
STATION_RADIUS_KM = 1.5
WEEKEND_SHIFT_DEFAULT = 60

# 2026-12 ~ 2027-01 공휴일(운행일 기준 주말 시간표). 필요하면 늘린다.
KR_HOLIDAYS = {date(2026, 12, 25), date(2027, 1, 1), date(2026, 10, 3), date(2026, 10, 9), date(2026, 9, 24),
               date(2026, 9, 25), date(2026, 9, 26), date(2026, 8, 15), date(2026, 6, 3), date(2026, 6, 6)}

# 방향별 막차 '종착(to)' 이름 → 대략 좌표 (방위 판정용)
TERMINI = {
    "성수": (37.5446, 127.0557), "삼성": (37.5088, 127.0631), "서울대입구": (37.4812, 126.9527),
    "신논현": (37.5045, 127.0250), "중앙보훈병원": (37.5290, 127.1480), "삼전": (37.5046, 127.0880),
    "암사": (37.5502, 127.1275), "가락시장": (37.4927, 127.1180), "마천": (37.4950, 127.1529),
    "왕십리": (37.5612, 127.0371), "압구정": (37.5270, 127.0286), "오금": (37.5021, 127.1281),
    "수서": (37.4873, 127.1018), "방화": (37.5774, 126.8127), "애오개": (37.5535, 126.9567),
    "동작": (37.5026, 126.9802), "염창": (37.5468, 126.8749), "새절": (37.5913, 126.9136),
    "공덕": (37.5443, 126.9516), "신도림": (37.5088, 126.8912), "홍대입구": (37.5571, 126.9245),
    "을지로입구": (37.5660, 126.9826), "잠실": (37.5133, 127.1001), "개화": (37.5780, 126.7975),
    "김포공항": (37.5624, 126.8013), "응암": (37.5985, 126.9156), "봉화산": (37.6176, 127.0914),
    "상일동": (37.5567, 127.1665), "하남검단산": (37.5395, 127.2235), "오이도": (37.3622, 126.7387),
    "당고개": (37.6702, 127.0791), "대화": (37.6762, 126.7476), "장암": (37.6999, 127.0532),
    "온수": (37.4921, 126.8236), "모란": (37.4321, 127.1290), "별내": (37.6420, 127.1270),
    "인천공항": (37.4473, 126.4523), "서울역": (37.5547, 126.9707), "까치산": (37.5317, 126.8466),
    "신정네거리": (37.5199, 126.8530), "성수역": (37.5446, 127.0557),
}

BANDI_ROUTE = "홍대입구~신촌~광화문~을지로~DDP~명동~서울역~고속터미널~논현~강남역"
BANDI_SERVED = {"mapo": "홍대입구"}          # 대상 지역 중 노선이 지나는 곳


def service_day(t: datetime) -> date:
    return (t - timedelta(hours=4)).date()


def is_weekend_service(t: datetime) -> bool:
    d = service_day(t)
    return d.weekday() >= 5 or d in KR_HOLIDAYS


def _hm(s) -> int | None:
    try:
        h, m = (int(x) for x in str(s).split(":")[:2])
        return h * 60 + m
    except (ValueError, TypeError):
        return None


def _night_minutes(v: int) -> int:
    """막차 시각을 '저녁 12시 기준 연속 분'으로(00:30 → 24:30)."""
    return v + 24 * 60 if v < 12 * 60 else v


def _to_dt(t_ref: datetime, mins: int) -> datetime:
    base = datetime.combine(service_day(t_ref), datetime.min.time()).replace(tzinfo=geo.KST)
    return base + timedelta(minutes=mins)


def station_departures(st: dict, t_ref: datetime) -> tuple[list[tuple[str | None, datetime]], str]:
    """그날 밤 시간표의 방향별 막차 [(종착, 시각)], 'weekend'|'weekday'."""
    weekend = is_weekend_service(t_ref)
    dirs = [(d.get("to"), _hm(d.get("time"))) for d in (st.get("last_trains") or []) if _hm(d.get("time")) is not None]
    wk = _hm(st.get("last_train"))
    we = _hm(st.get("last_train_weekend"))
    if not dirs and wk is not None:
        dirs = [(None, wk)]
    out = []
    for to, m in dirs:
        mm = _night_minutes(m)
        if weekend:
            if st.get("last_trains_weekend"):
                pass   # 방향별 주말 값이 있으면 아래에서 그대로 쓴다
            elif wk is not None and we is not None:
                mm -= max(0, _night_minutes(wk) - _night_minutes(we))
            else:
                mm -= WEEKEND_SHIFT_DEFAULT
        out.append((to, _to_dt(t_ref, mm)))
    if weekend and st.get("last_trains_weekend"):
        sd = service_day(t_ref)
        # 토요일(공휴일 아님)이고 토요일 방향별 값(OA-109)이 있으면 그것, 아니면 휴일 값
        wl = st.get("last_trains_saturday") if sd.weekday() == 5 and sd not in KR_HOLIDAYS else None
        out = [(d.get("to"), _to_dt(t_ref, _night_minutes(_hm(d.get("time")))))
               for d in (wl or st["last_trains_weekend"]) if _hm(d.get("time")) is not None]
    return out, ("weekend" if weekend else "weekday")


def _home_dirs(st: dict, deps: list, home) -> list:
    if not home:
        return deps
    b_home = geo.bearing_deg(st, home)
    ok = []
    for to, t in deps:
        c = TERMINI.get(str(to or "").replace("역", "")) if to else None
        if c is None:
            continue
        if geo.ang_diff(geo.bearing_deg(st, c), b_home) <= DIR_TOL_DEG:
            ok.append((to, t))
    return ok or deps


def last_ride(area: str, point, home, t_ref, depart=None, avoid: dict | None = None) -> dict | None:
    """{"station","lines","direction","last_train"(dt),"leave_by"(dt),"walk_min","schedule","margin_min","lat","lng"}.

    depart(출발 예정 시각)와 avoid(queue_window 결과)를 주면 줄 서는 행사장 역을 피한다: 결과에 "depart"(권장 출발),
    "avoided"(피한 역), "queue_wait_min"(줄이 빠질 때까지 미룬 분), "queue"(피하지 못함)를 더한다."""
    t_ref = geo.parse_iso(t_ref) if isinstance(t_ref, str) else t_ref
    stations = data.subway(area, margin_km=1.0)
    if not stations:
        return None
    near = [s for s in stations if geo.dist_km(point, s) <= STATION_RADIUS_KM]
    if not near:
        near = [min(stations, key=lambda s: geo.dist_km(point, s))]
    home_ll = (float(home["lat"]), float(home["lng"])) if home else None
    far = bool(home_ll and geo.dist_km(point, home_ll) > FAR_HOME_KM)
    margin = TRANSFER_MARGIN_MIN if far else 0
    best = None
    cands: list[dict] = []
    for st in near:
        deps, sched = station_departures(st, t_ref)
        if not deps:
            continue
        to, t_last = min(_home_dirs(st, deps, home_ll), key=lambda x: x[1])
        walk = geo.walk_minutes(point, st)
        leave_by = t_last - timedelta(minutes=BUFFER_MIN + margin + walk)
        leave_by = leave_by.replace(second=0, microsecond=0)
        cand = {"station": st.get("name"), "lines": st.get("lines"), "direction": to, "last_train": t_last,
                "leave_by": leave_by, "walk_min": round(walk, 1), "schedule": sched, "margin_min": margin,
                "lat": st["lat"], "lng": st["lng"]}
        cands.append(cand)
        if best is None or cand["leave_by"] > best["leave_by"]:
            best = cand
    if best is None or depart is None or not avoid:
        return best
    return _avoid_queue(cands, best, depart, avoid)


def _avoid_queue(cands: list[dict], best: dict, depart, avoid: dict) -> dict:
    def jammed(c, t):
        arr = t + timedelta(minutes=c["walk_min"])
        return c["station"] == avoid.get("station") and avoid["start"] <= arr < avoid["end"]

    if not jammed(best, depart):
        return best
    ok = [c for c in cands if not jammed(c, depart) and c["leave_by"] >= depart]
    if ok:                                               # 걸어갈 수 있는 다른 역(막차 보장 안)
        alt = max(ok, key=lambda c: (c["leave_by"], c["station"] or ""))
        return dict(alt, depart=depart, avoided=best["station"])
    wait_dep = avoid["end"] - timedelta(minutes=best["walk_min"])
    if wait_dep <= best["leave_by"]:                     # 줄이 빠진 뒤 출발(막차 보장 안)
        return dict(best, depart=wait_dep, queue_wait_min=round(geo.minutes_between(depart, wait_dep), 1))
    return dict(best, depart=depart, queue=True)         # 막차 보장 우선


def queue_window(station: dict, arrivals: list[float], t0, min_wait: float = QUEUE_WAIT_MIN) -> dict | None:
    """station(transit.json 역), arrivals[분](명, t0 부터) → 예상 대기 min_wait 분 이상인 구간 {station,start,end,...}."""
    from . import exitwave
    if not station or not arrivals:
        return None
    prof = exitwave.capacity_profile(station, t0, len(arrivals))
    q = exitwave.queue_sim(list(arrivals), prof["net"])
    # 운행이 끝난 뒤(처리용량 0)는 줄이 아니라 막차가 끊긴 것 → 운행 중인 분만 본다
    hot = [i for i, (x, c) in enumerate(zip(q["Q"], prof["net"])) if c > 0 and x / c >= min_wait]
    if not hot:
        return None
    waits = [x / c for x, c in zip(q["Q"], prof["net"]) if c > 0]
    return {"station": station.get("name"), "start": t0 + timedelta(minutes=hot[0]),
            "end": t0 + timedelta(minutes=hot[-1] + 1), "peak_queue": int(round(q["queue_max"])),
            "peak_wait_min": round(max(waits), 1) if waits else None, "min_wait": min_wait}


_QW: dict = {}


def forecast_queue_window(area: str, event: dict | None) -> dict | None:
    """그 행사의 행사장 역 줄 구간 예측(실측 보정 퇴장 분포, 근처 잔류 4% 제외, 시드 고정)."""
    if not event or not event.get("end"):
        return None
    key = (area, event.get("id"), event.get("end"), event.get("expected_attendance"))
    if key in _QW:
        return _QW[key]
    import random

    from . import simulate
    venue = data.place(event.get("venue_code")) or {}
    venue = {"lat": event.get("lat") or venue.get("lat"), "lng": event.get("lng") or venue.get("lng")}  # simulate 와 같은 점
    sts = data.subway(area, margin_km=0.5)
    out = None
    if sts and venue.get("lat") is not None:
        st = min(sts, key=lambda s: geo.dist_km(venue, s))
        t_end = geo.parse_iso(event["end"])
        t0 = t_end - timedelta(minutes=60)
        n = 4000
        people = float(event.get("expected_attendance") or 0) * (1 - 0.04) / n
        R = random.Random("queue-window")
        fit = simulate.FITS[simulate.default_calibration(event)]
        arr = [0.0] * 300
        for _ in range(n):
            i = int(simulate._fit_exit_draw(R, fit) + 60)
            if 0 <= i < len(arr):
                arr[i] += people
        out = queue_window(st, arr, t0)
    _QW[key] = out
    return out


def _schedule_day(last_train: datetime) -> str:
    """막차가 속한 운행일의 시간표 이름: 평일|토요일|일요일|공휴일(#633). schedule(평일/주말·공휴일)은 그대로 둔다."""
    sd = service_day(last_train)
    if sd in KR_HOLIDAYS:
        return "공휴일"
    return {5: "토요일", 6: "일요일"}.get(sd.weekday(), "평일")


def as_json(lr: dict | None) -> dict | None:
    if not lr:
        return None
    return {"station": lr["station"], "lines": lr["lines"], "direction": lr["direction"],
            "last_train": geo.hhmm(lr["last_train"]), "last_train_iso": geo.iso(lr["last_train"]),
            "leave_by": geo.iso(lr["leave_by"]), "walk_min": lr["walk_min"],
            "schedule": "주말·공휴일" if lr["schedule"] == "weekend" else "평일",
            "schedule_day": _schedule_day(lr["last_train"]),
            "buffer_min": BUFFER_MIN, "transfer_margin_min": lr["margin_min"],
            "lat": lr["lat"], "lng": lr["lng"]}


def bandi_note(area: str, lang: str = "ko") -> str:
    stop = BANDI_SERVED.get(area)
    name = data.area(area).get("name", area) if area else area
    if lang == "en":
        if stop:
            return (f"Bandi night bus (23:20-05:30, 3,000 KRW) stops at {stop} ({BANDI_ROUTE.split('~')[2]}, Myeongdong, "
                    "Gangnam). Seats only.")
        return f"The Bandi night bus ({BANDI_ROUTE.split('~')[0]}–Gangnam) does not serve {area}; use the last train or a shared taxi."
    if stop:
        return f"반딧불이버스(23:20~05:30, 3,000원, 입석 금지)는 {stop}에서 탈 수 있어요(광화문·명동·강남 방면)."
    return (f"반딧불이버스(23:20~05:30, 3,000원)는 {BANDI_ROUTE} 노선이라 {name}{_eul(name)} 지나지 않아요. "
            "막차·동승 택시로 귀가하세요.")


def _eul(word: str) -> str:
    """받침 있으면 '을', 없으면 '를'."""
    ch = str(word or "")[-1:] or "가"
    c = ord(ch) - 0xAC00
    return "을" if 0 <= c <= 11171 and c % 28 else "를"
