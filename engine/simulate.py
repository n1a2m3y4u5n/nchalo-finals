"""행사 후 인파 분산 에이전트 시뮬레이션 (concept §14 '가상 이용자 500명').

기존(baseline): 관객이 행사장 역으로 가는 시각은 calibration 으로 고른다.
  - "fitted-2023-25"(기본): 실측 보정. 역 개찰 시각 D(행사 종료 기준, 분) ~ 혼합분포
    p_e = 9.2% 는 U(−60, 0)(종료 전 퇴장), 나머지는 5 + Gamma(k = 1.66, θ = 15.4분).
    OA-12921 종합운동장(2) 2023~2025 4~9월 화~금 행사 밤 249회(사실상 평일 프로야구)에 맞춘 값이다
    (research/impact/E2_problem_effect.md §1). 가장 붐빈 15분에 36%, 최다 1시간에 73%(실측 74%)가 들어간다.
    광장(앵커) 체류 = 퇴장(0~15분) ~ 역으로 출발(D − 도보) 사이.
  - "legacy": 이전 엔진. 종료 후 0~15분 퇴장 → 광장 대기 6~16분 → 도보. 15분 피크 83%, 1시간 100%(실측보다 몰림). 비교용.
  일부(drop_share, 기본 4%: evidence '잠실 경기일 관람객의 약 3%만 근처에 남음')는 행사장 1.5km 안에서 유동이 가장 큰
  상권에 들렀다가(60~120분) 그 상권의 가까운 역에서 승차.
N차로: 같은 사람들 중 adoption(기본 30%)이 패키지를 산다. 라우터의 패키지 k개에 일행 단위로 나눠 담고
  router._dispatch 로 ① 귀가 그룹 ② 그룹별 마지막 골목·종료 시각(엇갈림) ③ 구성원별 순서·출발 지연을 배정한다.
  - 순응(compliance, 기본 0.75 — 가정): 구매 일행 중 이 비율만 배정된 시각·동선을 실제로 따른다(일행 단위 추첨).
    따르지 않는 일행은 기존과 같은 난수로 기존처럼 움직인다. 동승은 따르는 일행이 2팀 이상 남아야 성사된다
    (상대가 안 오면 깨짐 → 남은 사람은 아래 막차 규칙으로 지하철 귀가). 고베 시범 수준(0.43)이 낮은 경우다.
  - 따르는 구매자는 배정된 지연만큼 늦게 나오고(광장 대기 4~8분), 골목을 돌고, 동승이 성사되면 택시로 귀가한다.
  - 동승이 없으면 막차 가드레일(homeplan): 마지막 골목에서 집 방향 막차가 있는 계획 역(leave_by 가 가장 늦은 역)으로 간다.
    그룹 시간창(+35분)·엇갈림 때문에 종료가 leave_by 를 넘으면 leave_by 에 골목을 떠난다(체류를 그 시각에 자름).
    행사 자체가 막차 이후에 끝나 가드레일이 불가능한 밤(late)은 그대로 두고 지표로 센다.
  나머지는 기존과 같은 난수로 같은 행동을 한다(공통 난수 → 차이만 비교).
귀가 완료(clear_T50_min·clear_T90_min): 종료 뒤 관객 50%·90%가 행사장 1km 밖이거나 열차에 탄 시각(분).
  역 승차 시각 = 역 도착 + 역별 15분 도착을 exitwave.queue_sim(역 처리용량)에 넣은 FIFO 대기. station_queue_max 는 역별 최대 줄(명).
  station_queue_series 는 줄이 생긴 역의 종료 기준 1분 간격 대기 인원 [{min, queue}].
지표: anchor_peak(5분 단위 광장 인원 최대), station_peak_15min(역·15분 승차 최대), alley_visits, alley_gini,
  ride_match_rate(전체 대비 동승 성사 비율), avg_saving_won(동선을 따른 구매자 1인 평균 절감), timeline(5분),
  after_last_train_share(지하철로 귀가하는 따른 구매자 중 집 방향 막차 이후 승차 비율, late 밤 외에는 0),
  after_last_train_all_share(지하철 승차 전체 중 막차 이후 비율).
에이전트 1명 = 관객 scale 명(관객수 ÷ n_users). 지표는 에이전트 수 기준, people_* 는 환산값.
"""
from __future__ import annotations

import random
from datetime import timedelta

from . import alley_score, capacity, data, geo, homeplan, router

STEP_MIN = 5
MAX_ROUNDS = 20              # 골목이 차면 새 패키지를 짜는 최대 회차(첫 회차 k개, 그 뒤 ROUND_K개)
ROUND_K = 5


def _alley_stays(a: dict, D: dict) -> list[tuple]:
    """배정 결과 a(router._dispatch by_buyer) → 골목 체류 [(골목 코드, 도착, 떠남)] (같은 골목 연속은 합침)."""
    out: list[tuple] = []
    for (key, arr, dep) in a["times"]:
        s_ = D["by_key"][key]
        if s_.get("alley_code") and s_.get("role") == "poi":
            if out and out[-1][0] == str(s_["alley_code"]):
                out[-1] = (out[-1][0], out[-1][1], dep)
            else:
                out.append((str(s_["alley_code"]), arr, dep))
    return out

# ---- 행사 후 역 도착(개찰) 시각 분포 ----------------------------------------------------------
CALIBRATIONS = ("fitted-2023-25", "fitted-concert", "legacy")
DEFAULT_CALIBRATION = "fitted-2023-25"      # 행사 종류를 모를 때(스포츠·야구도 이것)
# E2 §1 적합값(밤 부트스트랩 90%: p_e [0.087, 0.100], k [1.62, 1.77], θ [13.6, 16.0]) — 실측 맞춤
EXIT_FIT = {"p_early": 0.0915, "early_min": 60.0, "d0_min": 5.0, "k": 1.663, "theta_min": 15.41,
            "peak15_share": 0.36, "max_hour_share": 0.73, "observed_max_hour_share": 0.74,
            "source": "OA-12921 종합운동장(2) 2023~2025 4~9월 화~금 행사 밤 249회 (E2 §1)"}
# 공연·축제형(E2 §8): 야구가 아닌 행사 밤 163회(KSPO 등)에 같은 방식으로 맞춘 값. 15분 피크 38.8%, 최다 1시간 66%,
# 23시대 승차 10%. 부트스트랩 90%: 이른 퇴장 0.031~0.054, k 0.923~1.096, θ 26.1~32.9분.
EXIT_FIT_CONCERT = {"p_early": 0.0433, "early_min": 60.0, "d0_min": 5.0, "k": 0.989, "theta_min": 29.4,
                    "peak15_share": 0.388, "max_hour_share": 0.66, "share_23h": 0.10,
                    "source": "E2 §8 비야구 행사 밤 163회 적합(research/impact/problem/out/concert_profile.json)",
                    "sensitivity_lognormal": {"p_early": 0.0346, "d0_min": 5.0, "log_mu": 2.896, "log_sigma": 1.122}}
FITS = {"fitted-2023-25": EXIT_FIT, "fitted-concert": EXIT_FIT_CONCERT}
CONCERT_KINDS = ("concert", "performance", "festival", "show")
CONCERT_WORDS = ("콘서트", "공연", "축제", "클래식", "무용", "연극", "국악", "뮤지컬", "오페라", "페스티벌")
# 순응률: 구매 일행 중 배정 시각·동선을 실제로 따르는 비율 — 가정(E2 주 시나리오 Beta(12,4) 평균)
DEFAULT_COMPLIANCE = 0.75
COMPLIANCE_LOW_KOBE = 0.43      # 낮은 경우: 고베 시범 보정(E2 §3-5)


def _gini(values: list[float]) -> float:
    v = sorted(max(0.0, float(x)) for x in values)
    n = len(v)
    s = sum(v)
    if n == 0 or s == 0:
        return 0.0
    cum = sum((i + 1) * x for i, x in enumerate(v))
    return round((2 * cum) / (n * s) - (n + 1) / n, 4)


def _nearest_station(p, stations):
    return min(stations, key=lambda s: geo.dist_km(p, s)) if stations else None


def default_calibration(event: dict | None) -> str:
    """행사 종류별 기본 퇴장 분포: 공연·축제 → fitted-concert, 스포츠·야구·모름 → fitted-2023-25."""
    e = event or {}
    kind = str(e.get("kind") or "").lower()
    cat = str(e.get("category") or "")
    if kind in CONCERT_KINDS or any(w in cat for w in CONCERT_WORDS):
        return "fitted-concert"
    return DEFAULT_CALIBRATION


def _fit_exit_draw(R: random.Random, fit: dict | None = None) -> float:
    """실측 보정 개찰 시각 D(분, 행사 종료 기준) 1개."""
    fit = fit or EXIT_FIT
    if R.random() < fit["p_early"]:
        return -fit["early_min"] * R.random()
    return fit["d0_min"] + R.gammavariate(fit["k"], fit["theta_min"])


def exit_quantile(calibration: str = "fitted-concert", q: float = 0.9) -> float:
    """개찰 시각 분포(FITS[calibration])의 q 분위(종료 기준 분, 소수 1자리). 실측 귀가 T90 과 견줄 때 쓴다
    (pipeline/compare_dispersal_labels.py engine_quantile 과 같은 계산: 이른 퇴장은 음수, 나머지는 d0 + 감마)."""
    import math
    fit = FITS[calibration]
    q = float(min(max(q, 0.0), 1.0))
    p = fit["p_early"]
    if q <= p:
        return round(-fit["early_min"] * (1 - q / p), 1)
    target = (q - p) / (1 - p)
    k, th = fit["k"], fit["theta_min"]

    def cdf(x: float) -> float:          # 정칙화 하불완전 감마(급수)
        if x <= 0:
            return 0.0
        z = x / th
        term = s_ = 1.0 / k
        n = 1
        while term > 1e-12 * s_ and n < 2000:
            term *= z / (k + n)
            s_ += term
            n += 1
        return s_ * math.exp(-z + k * math.log(z) - math.lgamma(k))

    lo, hi = 0.0, 600.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if cdf(mid) < target:
            lo = mid
        else:
            hi = mid
    return round(fit["d0_min"] + (lo + hi) / 2, 1)


CLEAR_KM = 1.0          # 행사장에서 이만큼 멀어지면 '빠져나감'으로 본다
QUEUE_PRE_MIN = 60      # 역 대기열 계산 시작 = 지표 창 시작 − 60분(종료 전 퇴장 포함)
QUEUE_POST_MIN = 120    # 마지막 역 도착 뒤 줄이 빠질 때까지 더 보는 시간(분)


def _pct(vals: list[float], p: float):
    """최근접 순위 분위수(분). 그 순위가 '못 빠져나감'(inf)이면 None."""
    if not vals:
        return None
    v = sorted(vals)
    x = v[max(0, min(len(v) - 1, int(-(-p * len(v) // 1)) - 1))]
    return None if x == float("inf") else round(max(0.0, x), 1)


def _fifo_wait(arrivals: list[float], served: list[float]) -> list:
    """분 t 에 도착한 사람의 FIFO 대기(분). 끝까지 처리되지 못하면 None."""
    n = len(arrivals)
    ca, cs, a, s_ = [], [], 0.0, 0.0
    for t in range(n):
        a += arrivals[t]
        s_ += served[t]
        ca.append(a)
        cs.append(s_)
    out, j = [None] * n, 0
    for t in range(n):
        while j < n and cs[j] + 1e-6 < ca[t]:
            j += 1
        out[t] = (j - t) if j < n else None
    return out


def _station_queues(agents, t0, scale: float) -> tuple[dict, dict, dict]:
    """역별 15분 도착(에이전트 × scale 명)을 15분에 고르게 펴서 exitwave.queue_sim 에 넣는다.
    → ({역: 최대 대기 인원}, {역: 분별 FIFO 대기 목록}, {역: 분별 대기 인원 Q(t0 기준)})."""
    from . import exitwave
    by_name = {s.get("name"): s for s in data.subway()}
    bins: dict = {}
    for a in agents:
        if a.get("station_t") is not None and a.get("station") in by_name:
            b = int(geo.minutes_between(t0, a["station_t"]) // 15)
            if b >= 0:
                bins.setdefault(a["station"], {}).setdefault(b, 0)
                bins[a["station"]][b] += 1
    qmax, waits, series = {}, {}, {}
    for name, bb in bins.items():
        L = min(900, (max(bb) + 1) * 15 + QUEUE_POST_MIN)
        arr = [0.0] * L
        for b, n in bb.items():
            for m in range(b * 15, min(L, b * 15 + 15)):
                arr[m] += n * scale / 15.0
        sim = exitwave.queue_sim(arr, exitwave.capacity_profile(by_name[name], t0, L)["net"])
        qmax[name] = int(round(sim["queue_max"]))
        waits[name] = _fifo_wait(arr, sim["served"])
        series[name] = sim["Q"]
    return qmax, waits, series


QUEUE_SERIES_STEP = 1   # station_queue_series 간격(분). 1분이라 최대 줄(station_queue_max)이 곡선에 그대로 찍힌다


def _queue_series(Q: list[float], offset_min: float) -> list[dict]:
    """분별 대기 Q(t0 기준)를 종료 기준 분으로 옮겨 QUEUE_SERIES_STEP 간격 [{min, queue}] 로. 종료 10분 전부터 줄이 빠진 뒤 10분까지."""
    last = max((i for i, q in enumerate(Q) if q > 0.5), default=-1)
    lo = max(0, int(-offset_min) - 10)
    hi = min(len(Q) - 1, max(lo, last + 10))
    out = []
    for i in range(lo, hi + 1):
        m = int(round(i + offset_min))
        if m % QUEUE_SERIES_STEP == 0:
            out.append({"min": m, "queue": int(round(Q[i]))})
    return out


def _clear_metrics(agents, venue, t_event_end, t_start, scale: float) -> dict:
    """귀가 완료: 사람마다 '행사장 1km 밖에 처음 닿거나 열차에 탄' 시각(종료 기준 분)의 50%·90% 분위.
    - 역 승차 = 역 도착 + 그 역 FIFO 대기(_station_queues). 1km 밖 역은 도착 시각(그 전에 1km 를 넘었으므로 보수적).
    - 1km 밖 골목에 들르면 그 골목 도착 시각. 동승(택시)은 마지막 골목을 떠나는 시각, 아무 데도 안 가면 광장 출발 시각.
    - 막차 뒤라 끝내 못 타면 inf(분위가 거기 걸리면 None)."""
    t0 = t_start - timedelta(minutes=QUEUE_PRE_MIN)
    qmax, waits, series = _station_queues(agents, t0, scale)
    by_name = {s.get("name"): s for s in data.subway()}
    far_alley: dict = {}
    mins = []
    for a in agents:
        c = []
        for (code, s0, _) in a["alley_stays"]:
            if code not in far_alley:
                al = data.alley(code)
                far_alley[code] = bool(al and al.get("lat") is not None and geo.dist_km(venue, al) > CLEAR_KM)
            if far_alley[code]:
                c.append(s0)
                break
        st_t, name = a.get("station_t"), a.get("station")
        if st_t is not None:
            st = by_name.get(name)
            if st is not None and geo.dist_km(venue, st) > CLEAR_KM:
                c.append(st_t)
            else:
                w = waits.get(name)
                i = int(geo.minutes_between(t0, st_t))
                wt = w[i] if w and 0 <= i < len(w) else 0
                if wt is not None:
                    c.append(st_t + timedelta(minutes=wt))
        elif a.get("matched") and a["alley_stays"]:
            c.append(a["alley_stays"][-1][2])
        elif not a["alley_stays"]:
            c.append(a["anchor"][1])
        mins.append(geo.minutes_between(t_event_end, min(c)) if c else float("inf"))
    return {"clear_T50_min": _pct(mins, 0.5), "clear_T90_min": _pct(mins, 0.9),
            "clear_uncleared_share": round(sum(1 for m in mins if m == float("inf")) / len(mins), 4) if mins else 0.0,
            "station_queue_max": dict(sorted(qmax.items(), key=lambda kv: -kv[1])),
            # 줄이 생긴 역만: 종료 기준 분별 대기 인원(1분 간격). 콘솔 '시간에 따른 역 앞 줄' 그래프용
            "station_queue_series": {n: _queue_series(series[n], geo.minutes_between(t_event_end, t0))
                                     for n, q in qmax.items() if q > 0}}


def _metrics(agents, t_start, t_end, alley_codes, n_users, venue=None, t_event_end=None, scale: float = 1.0) -> dict:
    steps = int(geo.minutes_between(t_start, t_end) // STEP_MIN) + 1
    anchor = [0] * steps
    alleys = [0] * steps
    station = [0] * steps
    st_bins: dict = {}
    visits = {c: 0 for c in alley_codes}
    matched = 0
    savings = []
    sub = late_all = sub_adopt = late_adopt = retimed = buyers = 0
    for a in agents:
        a0, a1 = a["anchor"]
        for i in range(steps):
            t = t_start + timedelta(minutes=i * STEP_MIN)
            if a0 <= t < a1:
                anchor[i] += 1
            for (c, s0, s1) in a["alley_stays"]:
                if s0 <= t < s1:
                    alleys[i] += 1
                    break
        for (c, _, _) in a["alley_stays"]:
            visits[c] = visits.get(c, 0) + 1
        if a.get("station_t") is not None:
            ts = a["station_t"]
            i = int(geo.minutes_between(t_start, ts) // STEP_MIN)
            if 0 <= i < steps:
                station[i] += 1
            b = int(geo.minutes_between(t_start, ts) // 15)
            st_bins[(a["station"], b)] = st_bins.get((a["station"], b), 0) + 1
            sub += 1
            late = bool(a.get("after_last_train"))
            late_all += late
            if a.get("adopter"):
                sub_adopt += 1
                late_adopt += late
        if a.get("matched"):
            matched += 1
        if a.get("adopter"):
            savings.append(a.get("saving", 0))
        if a.get("adopter") or a.get("buyer"):
            buyers += 1
        retimed += bool(a.get("retimed"))
    timeline = [{"t": geo.iso(t_start + timedelta(minutes=i * STEP_MIN)), "anchor": anchor[i], "alleys": alleys[i],
                 "station": station[i]} for i in range(steps)]
    top_station = max(st_bins.items(), key=lambda kv: kv[1]) if st_bins else ((None, 0), 0)
    return {"anchor_peak": max(anchor) if anchor else 0,
            "station_peak_15min": top_station[1],
            "station_peak_where": top_station[0][0],
            "alley_visits": {c: n for c, n in visits.items()},
            "alley_gini": _gini([visits.get(c, 0) for c in alley_codes]),
            "ride_match_rate": round(matched / n_users, 4) if n_users else 0.0,
            "avg_saving_won": int(sum(savings) / len(savings)) if savings else 0,
            "n_adopters": len(savings),
            "n_buyers": buyers,
            "after_last_train_share": round(late_adopt / sub_adopt, 4) if sub_adopt else 0.0,
            "after_last_train_all_share": round(late_all / sub, 4) if sub else 0.0,
            "n_after_last_train": late_all,
            "n_retimed_last_train": retimed,
            **(_clear_metrics(agents, venue, t_event_end or t_start, t_start, scale) if venue is not None else {}),
            "timeline": timeline}


class _LastTrains:
    """역·집 방향별 그날 밤 막차(homeplan 과 같은 규칙), 역 시간표는 한 번만 계산."""

    def __init__(self, area: str, t_ref):
        self.t_ref = t_ref
        self.by_name = {s["name"]: s for s in data.subway(area, margin_km=1.0)}
        self.deps: dict = {}

    def at(self, name, home):
        st = self.by_name.get(name)
        if st is None:
            return None
        if name not in self.deps:
            self.deps[name] = homeplan.station_departures(st, self.t_ref)[0]
        deps = self.deps[name]
        if not deps:
            return None
        hl = (float(home["lat"]), float(home["lng"])) if home else None
        return min(t for _, t in homeplan._home_dirs(st, deps, hl))


def _subway_home(area, nodes, home, end_t, a1, vpt, avoid=None):
    """동승 없는 따른 구매자의 지하철 귀가: (출발 시각, 역 이름, 역 도착 시각, 체류 자를 시각 | None, 귀가 계획 | None).

    nodes: 방문 순서 [(point, arr, dep)]. 종료가 마지막 거점의 leave_by 를 넘으면 leave_by 에 그때 있던 곳을 떠나
    그곳에서 다시 고른 계획 역으로 간다. leave_by 가 광장 출발(a1)보다 이르면(행사가 막차 무렵 끝남) 그대로 둔다.
    avoid(행사장 역 줄 구간)에 걸리면 걸어갈 수 있는 다른 역 → 줄이 빠진 뒤 출발 순(homeplan, 막차 보장 안)."""
    last_pt = nodes[-1][0] if nodes else vpt
    lr = homeplan.last_ride(area, last_pt, home, end_t)
    if lr is None:
        return end_t, None, None, None, None
    dep, pt, cut = end_t, last_pt, None
    if end_t > lr["leave_by"] and lr["leave_by"] >= a1:
        dep = cut = lr["leave_by"]
        here = [n for n in nodes if n[1] <= dep]
        pt = here[-1][0] if here else vpt
    lr2 = homeplan.last_ride(area, pt, home, dep, depart=dep, avoid=avoid) or lr
    go = lr2.get("depart") or dep
    return dep, lr2["station"], go + timedelta(minutes=lr2["walk_min"]), cut, lr2


def simulate(area: str, event_id: str | None, n_users: int = 500, seed: int = 7, adoption: float = 0.3,
             drop_share: float = 0.04, k: int = 3, compliance: float | None = None,
             calibration: str | None = None, district_scope: str | None = None,
             seat_capacity: bool = True) -> dict:
    """{"baseline": Metrics, "nchalo": Metrics, "delta": {...}, "params": {...}}

    compliance: 구매 일행 중 배정을 따르는 비율(기본 0.75, 가정). calibration: "fitted-2023-25"(기본) | "legacy".
    district_scope: 패키지 골목 범위 "same_gu"(행사 기본: 행사장과 같은 자치구) | "any" (router 와 같음).
    calibration 을 주지 않으면 행사 종류로 고른다(default_calibration). seat_capacity: 골목 좌석 정원을 지킨다(기본).
    정원을 넘는 구매자(turned_away)는 패키지를 못 사고 기존처럼 움직인다."""
    data.area(area)
    n_users = int(max(10, min(5000, n_users)))
    adoption = float(geo.clamp(adoption, 0.0, 1.0))
    compliance = float(geo.clamp(DEFAULT_COMPLIANCE if compliance is None else compliance, 0.0, 1.0))
    if calibration is not None and calibration not in CALIBRATIONS:
        raise ValueError(f"calibration 은 {CALIBRATIONS} 중 하나여야 합니다: {calibration}")
    if event_id:
        ev = data.event(event_id)
    else:
        evs = sorted(data.events(area), key=lambda e: e.get("start", ""))
        if not evs:
            raise ValueError(f"{area} 지역에 시뮬레이션할 행사가 없습니다")
        ev = evs[0]
    calibration = calibration or default_calibration(ev)
    fitted = calibration != "legacy"
    fit = FITS.get(calibration)
    venue = data.place(ev["venue_code"]) or {"lat": ev.get("lat"), "lng": ev.get("lng"), "name": ev.get("venue_name")}
    vpt = (float(ev.get("lat") or venue["lat"]), float(ev.get("lng") or venue["lng"]))
    t_end = geo.parse_iso(ev["end"])
    stations = data.subway(area, margin_km=0.5)
    st_venue = _nearest_station(vpt, stations)
    walk_v = geo.walk_minutes(vpt, st_venue) if st_venue else 0.0
    scored = alley_score.scored_alleys(area)
    near = [a for a in scored if geo.dist_km(vpt, a) <= 1.5 and a.get("footfall_total")]
    busiest = max(near, key=lambda a: a.get("footfall_total") or 0) if near else (scored[0] if scored else None)
    R = random.Random(seed)

    # ---- 에이전트(공통 난수) ----------------------------------------------------
    buyers = router.synth_buyers(area, n_users, seed, (t_end, t_end + timedelta(hours=3)), prefix="a")
    draws = {b["id"]: {"exit": R.uniform(0, 15), "plaza": R.uniform(6, 16), "drop": R.random(),
                       "stay": R.uniform(60, 120), "adopt": R.random(), "plaza_n": R.uniform(4, 8)} for b in buyers}
    party_adopt = {}
    for b in buyers:
        party_adopt.setdefault(b["party_id"], draws[b["id"]]["adopt"] < adoption)
    # 보정 퇴장·순응은 별도 난수열(legacy·완전 순응이면 이전 결과와 똑같다)
    R_exit, R_comp = random.Random(f"exit-{seed}"), random.Random(f"comply-{seed}")
    party_of = party_of0 = {b["id"]: b["party_id"] for b in buyers}
    d_fit = {b["id"]: _fit_exit_draw(R_exit, fit) for b in buyers} if fitted else {}
    party_comply = {}
    for b in buyers:
        if b["party_id"] not in party_comply:
            party_comply[b["party_id"]] = R_comp.random() < compliance

    def baseline_agent(b):
        d = draws[b["id"]]
        if fitted:
            lv = d_fit[b["id"]] - walk_v                     # 광장을 떠나 역으로 출발(종료 기준 분)
            a1 = t_end + timedelta(minutes=lv)
            ex = t_end + timedelta(minutes=min(d["exit"], lv)) if lv > 0 else a1
        else:
            ex = t_end + timedelta(minutes=d["exit"])
            a1 = ex + timedelta(minutes=d["plaza"])
        agent = {"id": b["id"], "anchor": (ex, a1), "alley_stays": [], "station_t": None, "station": None}
        if busiest and d["drop"] < drop_share:
            w = geo.walk_minutes(vpt, busiest)
            s0 = a1 + timedelta(minutes=w)
            s1 = s0 + timedelta(minutes=d["stay"])
            agent["alley_stays"].append((str(busiest["code"]), s0, s1))
            st = _nearest_station(busiest, stations)
            if st:
                agent["station"] = st["name"]
                agent["station_t"] = s1 + timedelta(minutes=geo.walk_minutes(busiest, st))
        elif st_venue:
            agent["station"] = st_venue["name"]
            agent["station_t"] = a1 + timedelta(minutes=walk_v)
        return agent

    base_agents = [baseline_agent(b) for b in buyers]

    # ---- N차로: 패키지 + 귀가 그룹 우선 배정 ---------------------------------------
    scale = float(ev.get("expected_attendance") or n_users) / n_users
    # 행사장 역 줄 구간(기존 시나리오 도착 = 계획 시점의 예측): 동승 없는 구매자의 귀가 역에서 피한다
    qwin = None
    if st_venue:
        t0q = t_end - timedelta(minutes=60)
        arr_q = [0.0] * 360
        for a in base_agents:
            if a.get("station") == st_venue["name"] and a.get("station_t") is not None:
                iq = int(geo.minutes_between(t0q, a["station_t"]))
                if 0 <= iq < len(arr_q):
                    arr_q[iq] += scale
        qwin = homeplan.queue_window(st_venue, arr_q, t0q)
    req = {"area": area, "mode": "event", "event_id": ev["id"], "start": ev["end"], "duration_min": 180,
           "party_size": 2, "budget_per_person": 50000, "prefs": [], "home": None, "district_scope": district_scope}
    # 골목 좌석 장부(사람·분): 에이전트 1명 = scale 명. router 는 2명 일행 자리가 없는 골목·시간을 피한다
    ledger = capacity.SeatLedger(area, need=2 * scale) if seat_capacity else None
    packages = router.plan_packages(req, k=k, ledger=ledger)
    adopters = [b for b in buyers if party_adopt[b["party_id"]]]
    parties = []
    seen = set()
    for b in adopters:
        if b["party_id"] not in seen:
            seen.add(b["party_id"])
            parties.append(b["party_id"])
    # 귀가 그룹 우선: 패키지 이용자 전체로 먼저 동승 그룹을 만들고(출발점 = 모든 패키지 골목의 중심),
    # 그룹마다 마지막 골목이 가장 '집 가는 길'에 가까운 패키지를 배정한다(패키지별 인원은 고르게).
    from . import grouping
    pts = [(s_["lat"], s_["lng"]) for p in packages for s_ in p["stops"] if s_.get("kind") == "alley"]
    origin = (sum(x[0] for x in pts) / len(pts), sum(x[1] for x in pts) / len(pts)) if pts else vpt
    t_any = geo.parse_iso(packages[0]["meta"]["natural_end"]) if packages else t_end
    adopt_w = [dict(b, end_window=[geo.iso(t_any - timedelta(minutes=30)), geo.iso(t_any + timedelta(minutes=60))])
               for b in adopters]
    groups_all = grouping.cluster(adopt_w, max_size=4, origin=origin) if adopters else []
    pending = sorted(groups_all, key=lambda g: (-sum(u.size for u in g), g[0].ids[0]))
    assign: dict = {}
    group_of: dict = {}
    pkg_saving = {}
    pkg_of = {}
    all_pkgs: list[dict] = []
    rounds = 0
    while pending:
        live = [p for p in packages if not p.get("sold_out_reason")
                and any(s_.get("kind") == "alley" for s_ in p["stops"])]
        if not live:
            break
        base_i = len(all_pkgs)
        all_pkgs.extend(live)
        pkg_pts = []
        for p in live:
            al = [(s_["lat"], s_["lng"]) for s_ in p["stops"] if s_.get("kind") == "alley"] or [vpt]
            pkg_pts.append(al[-1])
        n_pend = sum(u.size for g in pending for u in g)
        cap_p = max(1, -(-n_pend * 13 // (10 * len(live))))
        load = [0] * len(live)
        per_pkg_units = [[] for _ in live]
        for grp in pending:
            n_g = sum(u.size for u in grp)
            order = sorted(range(len(live)), key=lambda i: (sum(geo.dist_km(pkg_pts[i], u.home) for u in grp), i))
            i = next((i for i in order if load[i] + n_g <= cap_p), order[0])
            load[i] += n_g
            per_pkg_units[i].append(grp)
        nxt = []
        blocked_new = 0
        for j, pkg in enumerate(live):
            units = per_pkg_units[j]
            if not units:
                continue
            ids = {m for grp in units for u in grp for m in u.ids}
            mem = [b for b in adopters if b["id"] in ids]
            t_nat = geo.parse_iso(pkg["meta"]["natural_end"])
            win = (t_nat - timedelta(minutes=10), t_nat + timedelta(minutes=35))
            mem = [dict(b, end_window=[geo.iso(win[0]), geo.iso(win[1])]) for b in mem]
            D = router._dispatch(pkg, mem, win, pre_units=units)
            if D is None:
                nxt.extend(units)
                continue
            by_b = D["res"]["by_buyer"]
            gmap = {m: g for g in D["groups"] for m in g["members"]}
            for grp in units:                       # 일행 단위로 좌석을 산다(일행은 같이 앉는다)
                left = []
                for u in grp:
                    stays = [st_ for m in u.ids if m in by_b for st_ in _alley_stays(by_b[m], D)]
                    if ledger is not None and not ledger.try_book(stays, scale):
                        for code in ledger.overflow(stays, scale, min_load=capacity.BLOCK_LOAD):
                            if code not in ledger.blocked:
                                ledger.block(code)      # 넘친 골목은 다음 회차 후보에서 '다 참'
                                blocked_new += 1
                        left.append(u)
                        continue
                    for m in u.ids:
                        if m in by_b:
                            assign[m] = (by_b[m], D, pkg)
                        if m in gmap:
                            group_of[m] = gmap[m]     # 동승 상대가 못 사면 순응 이탈과 같이 처리(2팀 이상 남아야 성사)
                        pkg_of[party_of0[m]] = base_i + j
                if left:
                    nxt.append(left)                  # 남은 일행은 다음 회차에 같은 귀가 그룹으로
            store_saving = sum((s_.get("item") or {}).get("list", 0) - (s_.get("item") or {}).get("package", 0)
                               for s_ in pkg["stops"] if s_.get("item"))
            pkg_saving[base_i + j] = store_saving
        rounds += 1
        n_left = sum(len(g) for g in nxt)
        progress = n_left < sum(len(g) for g in pending) or blocked_new > 0
        pending = nxt
        if not pending or ledger is None or not progress or rounds >= MAX_ROUNDS:
            break
        packages = router.plan_packages(req, k=ROUND_K, ledger=ledger)   # 찬 골목을 피한 새 패키지(같은 구 → 이웃 구)
    turned_ids = {m for grp in pending for u in grp for m in u.ids} if ledger is not None else set()
    packages = all_pkgs or packages
    home_of = {b["id"]: b.get("home") for b in buyers}

    def follows(bid):
        return bid in assign and party_comply[party_of[bid]]

    # 동승 그룹: 따르는 일행이 2팀 이상 남아야 성사. 일부가 빠지면 남은 사람 몫은 (빠지기 전 합 ÷ 남은 합)배(상한 = 혼자 요금)
    ride_ok: dict = {}
    for g in {id(g): g for g in group_of.values()}.values():
        stay = [m for m in g["members"] if follows(m)]
        ok = bool(g.get("matched")) and (len(stay) == len(g["members"]) or len({party_of[m] for m in stay}) >= 2)
        solo = g.get("fare_solo_each") or {}
        share = g.get("fare_share_each") or {}
        tot_all = sum(solo.get(m, 0) for m in g["members"])
        tot_stay = sum(solo.get(m, 0) for m in stay)
        f = (tot_all / tot_stay) if tot_stay else 1.0
        for m in stay:
            ride_ok[m] = (ok, max(0, solo.get(m, 0) - min(solo.get(m, 0), share.get(m, 0) * f)) if ok else 0)
    nch_agents = []
    for b, b_agent in zip(buyers, base_agents):
        if b["id"] not in assign:
            nch_agents.append(dict(b_agent, turned_away=True) if b["id"] in turned_ids else dict(b_agent))
            continue
        if not follows(b["id"]):
            nch_agents.append(dict(b_agent, buyer=True, complied=False))   # 사고도 따르지 않음 → 기존 행동
            continue
        a, D, pkg = assign[b["id"]]
        d = draws[b["id"]]
        ex = t_end + timedelta(minutes=min(d["exit"], 5) + a["start_offset_min"])
        a1 = ex + timedelta(minutes=d["plaza_n"])
        stays = []
        nodes = []
        for (key, arr, dep) in a["times"]:
            s = D["by_key"][key]
            nodes.append(((float(s["lat"]), float(s["lng"])), arr, dep))
            if s.get("alley_code") and s.get("role") == "poi":
                if stays and stays[-1][0] == str(s["alley_code"]):
                    stays[-1] = (stays[-1][0], stays[-1][1], dep)
                else:
                    stays.append((str(s["alley_code"]), arr, dep))
        matched, ride_saving = ride_ok.get(b["id"], (False, 0))
        agent = {"id": b["id"], "anchor": (ex, a1), "alley_stays": stays, "station_t": None, "station": None,
                 "adopter": True, "matched": matched, "complied": True}
        saving = pkg_saving.get(pkg_of[b["party_id"]], 0) + (ride_saving if matched else 0)
        if not matched:
            if group_of.get(b["id"], {}).get("matched"):
                agent["lost_match"] = True              # 상대 일행이 안 와서 깨진 동승
            end_t = geo.parse_iso(a["end_time"])
            dep_t, st_name, st_t, cut, plan = _subway_home(area, nodes, home_of[b["id"]], end_t, a1, vpt, qwin)
            if plan and plan.get("avoided"):
                agent["avoided_station"] = plan["avoided"]
            if plan and plan.get("queue_wait_min"):
                agent["queue_wait_min"] = plan["queue_wait_min"]
            if cut is not None:
                agent["alley_stays"] = [(c, s0, min(s1, cut)) for (c, s0, s1) in stays if s0 < cut]
                agent["retimed"] = True
            elif stays and stays[-1][2] > end_t:  # 배정 종료(창 끝으로 잘림)보다 늦게 머문 몫은 종료 시각에 떠난 것으로
                agent["alley_stays"] = [(c, s0, min(s1, end_t)) for (c, s0, s1) in stays if s0 < end_t]
            if st_name is None:                          # 역 시간표가 없을 때: 예전처럼 가장 가까운 역
                last = D["by_key"][a["end_key"]]
                st = _nearest_station(last, stations)
                if st:
                    st_name, st_t = st["name"], end_t + timedelta(minutes=geo.walk_minutes(last, st))
            agent["station"], agent["station_t"] = st_name, st_t
        agent["saving"] = saving
        nch_agents.append(agent)

    # ---- 막차 이후 승차 표시(역·집 방향별 막차) -------------------------------------
    LT = _LastTrains(area, t_end)
    for ag in base_agents + nch_agents:
        if ag.get("station_t") is not None and ag.get("station"):
            lt = LT.at(ag["station"], home_of.get(ag["id"]))
            ag["after_last_train"] = bool(lt is not None and ag["station_t"] > lt)

    # ---- 지표 ----------------------------------------------------------------------
    alley_set = {str(busiest["code"])} if busiest else set()
    for a in scored:
        if a.get("role") != "anchor" and geo.dist_km(vpt, a) <= router.SEARCH_KM:
            alley_set.add(str(a["code"]))
    for ag in base_agents + nch_agents:
        for (c, _, _) in ag["alley_stays"]:
            alley_set.add(c)
    codes = sorted(alley_set)
    t0 = t_end - timedelta(minutes=10)
    t1 = t_end + timedelta(minutes=240)
    base = _metrics(base_agents, t0, t1, codes, n_users, venue=vpt, t_event_end=t_end, scale=scale)
    nch = _metrics(nch_agents, t0, t1, codes, n_users, venue=vpt, t_event_end=t_end, scale=scale)
    gu_of = {str(a["code"]): a.get("district") for a in scored}
    for m in (base, nch):
        m["alley_visits"] = {c: n for c, n in m["alley_visits"].items() if n}
        by_gu: dict = {}
        for c, n in m["alley_visits"].items():
            g = gu_of.get(c) or "?"
            by_gu[g] = by_gu.get(g, 0) + n
        m["alley_visits_by_district"] = dict(sorted(by_gu.items(), key=lambda kv: (-kv[1], kv[0])))
    # 따른 구매자 골목 방문(가중치)과 방문 가중 야간 객단가(골목 자료에 food_ticket_21_24 가 있을 때)
    vis: dict = {}
    for a in nch_agents:
        if a.get("adopter"):
            for (c, _, _) in a["alley_stays"]:
                vis[c] = vis.get(c, 0) + 1
    tick = {c: capacity._num((data.alley(c) or {}).get("food_ticket_21_24")) for c in vis}
    known = {c: w for c, w in vis.items() if tick.get(c)}
    nch["adopter_alley_visits"] = dict(sorted(vis.items(), key=lambda kv: (-kv[1], kv[0])))
    nch["night_ticket_won"] = (int(round(sum(tick[c] * w for c, w in known.items()) / sum(known.values())))
                               if known else None)
    nch["night_ticket_coverage"] = round(sum(known.values()) / sum(vis.values()), 4) if vis else 0.0
    nch["chosen_alley_night_food_sales_won_q"] = (int(round(sum((capacity.night_evidence(data.alley(c))[0] or 0) * w
                                                           for c, w in vis.items()) / sum(vis.values())))
                                             if vis else None)
    n_would = len(adopters)
    nch["n_turned_away"] = len(turned_ids)
    nch["turned_away_share"] = round(len(turned_ids) / n_would, 4) if n_would else 0.0
    nch["n_avoided_venue_station"] = sum(1 for a in nch_agents if a.get("avoided_station"))
    nch["n_waited_for_queue"] = sum(1 for a in nch_agents if a.get("queue_wait_min"))
    base["n_turned_away"], base["turned_away_share"] = 0, 0.0

    def pct(a, b):
        return round((b - a) / a, 3) if a else 0.0

    def _dmin(a, b):
        return None if a is None or b is None else round(b - a, 1)

    delta = {
        "anchor_peak": nch["anchor_peak"] - base["anchor_peak"],
        "anchor_peak_pct": pct(base["anchor_peak"], nch["anchor_peak"]),
        "station_peak_15min": nch["station_peak_15min"] - base["station_peak_15min"],
        "station_peak_15min_pct": pct(base["station_peak_15min"], nch["station_peak_15min"]),
        "alley_gini": round(nch["alley_gini"] - base["alley_gini"], 4),
        "alley_visits_total": sum(nch["alley_visits"].values()) - sum(base["alley_visits"].values()),
        "alley_count_visited": len(nch["alley_visits"]) - len(base["alley_visits"]),
        "ride_match_rate": round(nch["ride_match_rate"] - base["ride_match_rate"], 4),
        "avg_saving_won": nch["avg_saving_won"] - base["avg_saving_won"],
        "after_last_train_all_share": round(nch["after_last_train_all_share"] - base["after_last_train_all_share"], 4),
        "people_anchor_peak": int((nch["anchor_peak"] - base["anchor_peak"]) * scale),
        "people_station_peak_15min": int((nch["station_peak_15min"] - base["station_peak_15min"]) * scale),
        "clear_T50_min": _dmin(base["clear_T50_min"], nch["clear_T50_min"]),
        "clear_T90_min": _dmin(base["clear_T90_min"], nch["clear_T90_min"]),
        "station_queue_max": {k: nch["station_queue_max"].get(k, 0) - base["station_queue_max"].get(k, 0)
                              for k in sorted(set(base["station_queue_max"]) | set(nch["station_queue_max"]))},
    }
    names = {str(a["code"]): a.get("name") for a in scored}
    n_bp = len(parties)
    n_fp = sum(1 for p in parties if party_comply[p])
    guard = all(bool(p["meta"].get("guard", True)) for p in packages) if packages else None
    if fitted:
        base_note = ("기존: 행사장 역 개찰 시각을 실측에 맞춘 분포로 뽑음(종료 전 9%, 가장 붐빈 15분 36%, 최다 1시간 73% "
                     "— OA-12921 종합운동장(2) 2023~2025 평일 프로야구 249밤)." if calibration == "fitted-2023-25" else
                     "기존: 공연·축제형 실측 보정 분포(종료 전 4%, 가장 붐빈 15분 39%, 최다 1시간 66%, 23시대 10% "
                     "— 비야구 행사 밤 163회, E2 §8).")
    else:
        base_note = "기존(legacy): 종료 후 0~15분 퇴장 + 광장 6~16분 + 도보(실측보다 몰림: 15분 83%, 1시간 100%)."
    return {
        "baseline": base, "nchalo": nch, "delta": delta,
        "params": {"area": area, "event_id": ev["id"], "event_title": ev.get("title"), "n_users": n_users,
                   "seed": seed, "adoption": adoption, "compliance": compliance,
                   "compliance_realized": round(n_fp / n_bp, 4) if n_bp else None,
                   "compliance_assumption": f"가정: 구매 일행 중 {compliance:.0%}가 배정을 따름(일행 단위). "
                                            f"낮은 경우 고베 시범 {COMPLIANCE_LOW_KOBE}",
                   "calibration": calibration,
                   "exit_model": dict(fit) if fitted else {"exit_min": [0, 15], "plaza_min": [6, 16],
                                                           "source": "이전 엔진 가정(비교용)"},
                   "seat_capacity": ({"enforced": True, "rounds": rounds, "n_packages": len(all_pkgs),
                                      "seats_per_store": capacity.SEATS_PER_STORE,
                                      "partner_share": capacity.PARTNER_SHARE,
                                      "free_seat_share": capacity.FREE_SEAT_SHARE, "slot_min": capacity.SLOT_MIN,
                                      "peak_load": {c: round(v, 3) for c, v in sorted(ledger.peak_load().items())},
                                      "assumptions": capacity.ASSUMPTIONS}
                                     if ledger is not None else {"enforced": False}),
                   "venue_queue_window": ({"station": qwin["station"], "start": geo.iso(qwin["start"]),
                                           "end": geo.iso(qwin["end"]), "peak_queue": qwin["peak_queue"]}
                                          if qwin else None),
                   "last_train_guard": guard,
                   "district_scope": packages[0]["meta"].get("district_scope") if packages else district_scope,
                   "district": packages[0]["meta"].get("district") if packages else None,
                   "drop_share_baseline": drop_share, "scale_people_per_agent":
                   round(scale, 2), "packages": [p["id"] for p in packages], "busiest_alley": names.get(
                       str(busiest["code"])) if busiest else None, "venue_station": st_venue["name"] if st_venue else None},
        "alley_names": {c: names.get(c) for c in codes},
        "simulated": True,
        "notes": ["이용자 에이전트 시뮬레이션.",
                  base_note + f" {drop_share*100:.0f}%만 근처 상권에 들름(근거: 잠실 경기일 근처 잔류 약 3%, OA-12921).",
                  f"N차로: {adoption*100:.0f}%가 패키지 구매, 그중 {compliance*100:.0f}%(가정)가 배정을 따름 → "
                  "귀가 그룹 우선 역산 배정(종료 시각 엇갈림·순서 분산).",
                  "동승이 없거나 깨지면 막차 가드레일: 집 방향 막차가 있는 역으로 leave_by 에 출발"
                  + ("" if guard is not False else " (이 행사는 막차 무렵 끝나 가드레일 불가 — 막차 이후 승차로 셈)") + "."],
    }
