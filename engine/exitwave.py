"""O6 퇴장 파동 스케줄러: 역 승강장 처리용량 기반 구역별 퇴장 시각 최적화 (SPEC-v2 §2).

문제: 공연·경기가 끝나면 관객이 한꺼번에 역으로 가서 승강장·개찰구 앞에 긴 줄이 생긴다.
행사장을 4~8개 구역으로 나눠 **구역별 퇴장 시각**을 정하면 역 도착 유량을 처리용량 아래로 유지할 수 있다.
늦게 나가는 구역에는 골목 쿠폰을 준다(고베 설문 참고 시나리오: 65%가 500엔 이하 보상이면 기다리겠다고 응답. 수용률 식은 이 설문 값에 맞춘 가정이며 원문의 식이 아니다).

모델 (1분 단위 유체 대기행렬):
  - 구역 s (인원 N_s) 를 τ_s 분에 내보내면 egress_min(기본 8분) 동안 균일하게 나와 walk_s 분 걸어 역 도착.
  - 역 처리용량 μ_t = Σ_호선 2방향 × (60/배차간격) × 편성 정원 × 승차 가능 비율 ÷ 60  (명/분)
      − 평소 승차 bg_t (transit.json hourly(승차+하차)의 50%를 승차로 가정)
      × 막차 가용률(그 역 last_trains 중 아직 다니는 방향 비율, transit.json).
  - 대기열 Q_t = max(0, Q_{t−1} + A_t − μ_t),  평균 대기 = ΣQ / ΣA (리틀 법칙), 최대 대기는 FIFO 누적곡선으로.
최적화:
  - 선형계획(scipy.optimize.linprog, HiGHS): 구역별 분 단위 퇴장 유량 r_{s,k} (0 ≤ r ≤ N_s/egress, Σ_k r = N_s)
    목적 = Σ_t Q_t + W_HOLD·Σ k·r_{s,k} + W_MAX·max_t Q_t. 구역을 분 단위로 쪼개는 연속 완화이므로 실제 '한 번에 한 구역'
    일정과 비교하는 참고값일 뿐, 최대 줄의 하한이라고 보장하지 않는다(입력에 따라 이산안보다 클 수도 있다).
  - 이산 일정(실제 안내용): 구역마다 한 시각 τ_s ∈ {0, 5, …, max_hold}. 탐욕 초기화(가까운 구역부터) + LP 초기화
    두 개에서 좌표 하강, 목적이 같은 함수에서 더 좋은 쪽을 쓴다.
  - 두 시나리오: ① 관리형(구역별 규제 퇴장, 안내 요원 통제 → 전원 준수) ② 자발형(쿠폰을 받은 사람만 기다리고
    나머지는 τ=0 에 나감). 늦게 나가는 구역(τ ≥ 10분)의 쿠폰 금액은 {0, 2천, 3천, 4천, 5천}원 중에서
    운영자 비용 = 역 대기 비용(원 환산, O4 와 같은 시간가치) + 기대 쿠폰 지출 이 최소가 되게 고른다.
    수용률 = 1 − 0.96·exp(−금액/θ), θ 는 '4,600원(≈500엔)에서 65%' 가 되게 맞춘 값(O4 와 공유). 고베 설문을 참고한 시나리오이며
    원문에서 확인된 식이 아니다. 10분 미만 지연 구역(쿠폰 없음)은 전원 준수로 두었고, 무보상 수용률 4% 민감도를 따로 낸다.
가정치는 모두 ASSUMPTIONS 에 적고 응답에도 넣는다. 함수 1회 < 0.5초.
"""
from __future__ import annotations

import json
import math
from datetime import timedelta

from . import alley_score, capacity, data, geo, venue_exits

# ---------------------------------------------------------------- 가정치 (문서화)
PER_CAR = 160                 # 1량 정원(좌석+표준 입석, 명) — 가정
# 행사장 역에서 한 열차에 더 태울 수 있는 몫(정원 대비) = 승차 한계 혼잡도 − 도착 열차 탑승률 — 가정.
# 2호선 5분·10량이면 2방향 × 12편/시 × 10량 × 160명 × 0.5 = 19,200명/시. 실측 최대 시간당 승차(OA-12921 종합운동장(2):
# 2023-06-30 18,966명, 2025-05-07 14,818명)보다 크다 — 실제로 그만큼 탔으므로 처리용량은 그 이상이어야 한다.
# (이전 0.30 = 11,520명/시는 실측 최대보다 작아 줄을 과대 추정했다: research/impact/E1_economic_impact.md, E2 §1-3)
CRUSH_LOAD = 1.5              # 행사일 승차 한계 혼잡도(정원 대비, 통로까지 서는 수준) — 가정
ARRIVAL_LOAD = 1.0            # 행사장 역에 도착하는 열차의 탑승률(정원 대비, 21~23시) — 가정
BOARDABLE = CRUSH_LOAD - ARRIVAL_LOAD      # 0.50
OBSERVED_PEAK_BOARDING_PER_H = {           # 실측 최대 시간당 승차 (OA-12921) — 처리용량 하한 점검용
    "종합운동장": ({"date": "2023-06-30", "line": "2", "boardings": 18966},
                {"date": "2025-05-07", "line": "2", "boardings": 14818}),
}
LINE_SPEC = {                 # 호선별 야간(21~23시) 배차 간격(분)·편성(량) — 가정(운영사 시간표 근사)
    "1": {"headway_min": 6.0, "cars": 10}, "2": {"headway_min": 5.0, "cars": 10},
    "3": {"headway_min": 6.0, "cars": 10}, "4": {"headway_min": 6.0, "cars": 10},
    "5": {"headway_min": 6.0, "cars": 8}, "6": {"headway_min": 8.0, "cars": 8},
    "7": {"headway_min": 6.0, "cars": 8}, "8": {"headway_min": 7.0, "cars": 6},
    "9": {"headway_min": 7.0, "cars": 6},
}
LATE_HEADWAY = ((23, 1.4), (24, 1.8))     # 23시 이후 배차 1.4배, 자정 이후 1.8배 — 가정
# 행사 서지의 호선별 몫(근거 있는 역만). 여러 호선 역은 몰리는 호선이 먼저 막히므로 유효 처리용량 =
# min(호선 용량 / 그 호선 몫). 표에 없는 역은 호선 용량 합(호선별 자료 없음 — 한계로 둔다).
LINE_SURGE_SHARE = {
    "올림픽공원": {"9": 0.72, "5": 0.28},   # KSPO 서지의 약 72%가 9호선(E2 §8, linger v2: OA-12921 + OA-22441)
    "종합운동장": {"2": 0.96, "9": 0.04},   # 9호선 몫 합산 3.7%(E2 §1, linger v2)
}
BOARD_SHARE_OF_HOURLY = 0.5               # transit hourly(승차+하차) 중 승차 비율 — 가정
EGRESS_MIN = 8.0                          # 한 구역이 다 빠져나가는 시간(분) — 가정
WALK_KMH = geo.WALK_KMH
W_HOLD = 0.25                             # 행사장·골목에서 기다리는 1인·분 비용 / 역 줄 1인·분 비용 — 가정
W_MAX = 2.0                               # 최대 대기열 가중(사람) — 안전 목적
COUPON_LEVELS = (0, 2000, 3000, 4000, 5000)   # 쿠폰 금액 후보(원) — 5,000원 ≈ 고베 500엔 상한
COUPON_USE_MARGIN_MIN = 90                # 쿠폰 사용 여유(분): 골목 도착 예상 시각 뒤에도 가게에서 쓸 시간. 발급 창(valid_from~)과 가게 사용 창(arrive_by~valid_until)을 나눔
COUPON_DEFAULT_WALK_MIN = 15.0            # 골목을 못 고른 경우(pick 없음) 출구~골목 도보 기본값(분, 실제 12~18분의 중간)
COUPON_FROM_MIN = 10                      # 이 이상 늦게 나가는 구역에 쿠폰
VOT_WON_PER_H = 12000                     # 야간 여가 통행 시간가치(원/인·시간) — 가정(최저임금·예타 비업무 수준)
WAIT_WEIGHT = 2.0                         # 줄 서서 기다리는 1분 = 이동 2분 (교통 평가 관행 1.5~2.5) — 가정
VOT_WAIT_PER_MIN = VOT_WON_PER_H / 60.0 * WAIT_WEIGHT     # 400원/인·분
YEN_TO_WON = 9.2                          # 환율 가정
KOBE_REWARD_WON = 500 * YEN_TO_WON        # 고베 설문 '500엔 이하 보상이면 기다린다' 65%(참고 시나리오, 실증 아님)
KOBE_ACCEPT = 0.65
NATURAL_LINGER = 0.04                     # 보상 없이도 남는 비율(근거: 잠실 경기일 약 3%, simulate drop_share 4%)
THETA_WON = KOBE_REWARD_WON / math.log((1 - NATURAL_LINGER) / (1 - KOBE_ACCEPT))

ASSUMPTIONS = [
    f"승강장 처리용량은 각 호선의 양방향 열차 횟수와 칸 수, 칸당 정원 {PER_CAR}명, 열차당 추가로 탈 수 있는 비율 {BOARDABLE:.0%}"
    f"(혼잡도 한계 {CRUSH_LOAD:.0%}에서 도착 열차 탑승률 {ARRIVAL_LOAD:.0%}를 뺀 값)을 곱해 합산해요. "
    "2호선(5분 간격·10량) 기준 시간당 19,200명이며, 종합운동장역 2호선 실측 최대 시간당 승차 인원"
    "(2023년 6월 30일 18,966명·2025년 5월 7일 14,818명) 이상이에요.",
    "환승역은 관객이 몰리는 호선 비율에 따라 가장 먼저 포화되는 호선을 기준으로 유효 처리용량을 계산해요. "
    "올림픽공원역은 9호선 72%·5호선 28%, 종합운동장역은 2호선 96%·9호선 4% 비중을 적용했고, "
    "호선별 혼잡 자료가 없는 역은 각 호선 처리용량을 더했어요.",
    "배차 간격(가정)은 " + ", ".join(f"{k}호선 {v['headway_min']:g}분·{v['cars']}량" for k, v in LINE_SPEC.items())
    + "이에요. 23시 이후에는 배차 간격을 1.4배, 자정 이후에는 1.8배로 늘렸고, 저장된 역별 막차 시각 이후에는 해당 방향 수송을 0명으로 계산해요.",
    f"평소 승차 인원은 저장된 시간대별 승하차 인원의 {BOARD_SHARE_OF_HOURLY:.0%}로 가정하며 평일과 주말을 구분해 반영해요.",
    f"구역별 인원은 기본 균등 배분하고 출구는 행사장 둘레(반경 80~300m)에 고르게 배치했어요. "
    f"한 구역이 빠져나가는 데 {EGRESS_MIN:g}분, 역까지 도보는 시속 {WALK_KMH}km로 직선거리의 1.3배를 걷는다고 계산해요.",
    f"최적화 기준은 역 앞 대기 1인·분을 1로 두고, 행사장이나 골목에서 기다리는 1인·분은 {W_HOLD}, "
    f"역 앞 최대 대기 인원에는 가중치 {W_MAX:g}를 두어 전체 부담이 가장 작게 잡아요.",
    f"쿠폰 금액 후보는 {', '.join(f'{v:,}' for v in COUPON_LEVELS)}원이에요. 보상 없이 남는 비율은 {NATURAL_LINGER:.0%}로 두고, "
    f"금액이 커질수록 수용률이 완만하게 올라 약 {KOBE_REWARD_WON:,.0f}원(500엔)에서 {KOBE_ACCEPT:.0%}에 이르도록 설정한 참고 시나리오예요"
    "(고베 설문 결과를 참고한 가정이며 원문 수식은 아니에요). "
    f"쿠폰 금액은 역 대기 비용(1인당 분당 {VOT_WAIT_PER_MIN:.0f}원, 시간당 {VOT_WON_PER_H:,}원에 대기 가중치 {WAIT_WEIGHT:g}배 적용)과 "
    "예상 쿠폰 지출을 합쳐 가장 적은 쪽으로 골라요.",
    "나눠서 퇴장(관리형)은 안내 요원이 구역별로 순차 개방해 모두가 지키는 방식이고, 쿠폰만(자발형)은 쿠폰을 받은 관객만 늦게 나가는 방식이에요.",
    f"자발형에서 쿠폰 없이 {COUPON_FROM_MIN}분 미만(예: 5분) 늦게 나가는 구역은 모두 안내를 따른다고 낙관적으로 가정했어요. "
    f"무보상 수용률을 {NATURAL_LINGER:.0%}로 낮춘 보수적 민감도 결과도 함께 계산해 두었어요.",
    f"'한꺼번에' 기준은 관객 전원이 {EGRESS_MIN:g}분 안에 한 역으로 몰리는 극한 상황을 가정한 계산이며 실측 퇴장 분포가 아니에요. "
    "여기서 나온 대기 시간과 감소율은 운영 예시이지 실측값이 아니에요.",
    "연속 완화 비교값은 구역을 분 단위로 잘게 나눠 내보낸다고 가정한 이상적인 참고치이며, 실제 최대 대기 인원의 하한은 아니에요.",
    "보수적 가정으로 쿠폰 이용자도 배정 시각이 되면 행사장 역으로 이동한다고 보았어요(다른 역으로 분산되는 효과는 제외했어요).",
]


def accept_prob(reward_won: float) -> float:
    """보상 r(원)을 받으면 늦게 나가기를 받아들일 확률 (고베 설문 65%@500엔에 맞춘 지수 분포: 참고 시나리오, 원문 식 아님)."""
    r = max(0.0, float(reward_won or 0.0))
    return 1.0 - (1.0 - NATURAL_LINGER) * math.exp(-r / THETA_WON)


# ---------------------------------------------------------------- 역 처리용량
def _lines(station: dict) -> list[str]:
    return [str(x) for x in station.get("lines") or [] if str(x) in LINE_SPEC]


def _headway_factor(t) -> float:
    h = t.hour + (24 if t.hour < 5 else 0)
    f = 1.0
    for hh, ff in LATE_HEADWAY:
        if h >= hh:
            f = ff
    return f


SERVICE_START_MIN = 5 * 60 + 30   # 첫차 시각(분) — 지하철은 05:30 무렵 다시 다닌다


def _availability(station: dict, t) -> float:
    lts = [x.get("time") for x in station.get("last_trains") or [] if x.get("time")]
    if not lts:
        lt = station.get("last_train")
        lts = [lt] if lt else []
    if not lts:
        return 1.0
    if SERVICE_START_MIN <= t.hour * 60 + t.minute < 12 * 60:
        return 1.0   # 05:30 첫차 이후 낮 12시 전은 전 호선 운행(막차 로직은 12:00~05:30 에만)
    base = t if t.hour >= 12 else t - timedelta(hours=12)
    ok = 0
    for s in lts:
        try:
            if geo.clock_on_night(base, s) >= t:
                ok += 1
        except (ValueError, TypeError):
            ok += 1
    return ok / len(lts)


def line_capacity_per_min(line: str, t=None) -> float:
    sp = LINE_SPEC.get(str(line))
    if not sp:
        return 0.0
    hw = sp["headway_min"] * (_headway_factor(t) if t is not None else 1.0)
    return 2.0 * (1.0 / hw) * sp["cars"] * PER_CAR * BOARDABLE


def station_capacity_per_min(station: dict, t=None) -> float:
    """역 유효 처리용량(명/분): 서지 호선 몫이 있으면 min(호선 용량 / 몫), 없으면 호선 용량 합."""
    lines = _lines(station)
    share = LINE_SURGE_SHARE.get(station.get("name") or "")
    caps = {l: line_capacity_per_min(l, t) for l in lines}
    if share and all(l in caps for l in share):
        return min(caps[l] / sh for l, sh in share.items() if sh > 0)
    return sum(caps.values())


def background_per_min(station: dict, t) -> float:
    hourly = station.get("hourly") or {}
    prof = hourly.get("weekend" if geo.is_weekend(t) else "weekday") or hourly.get("weekday") or []
    if len(prof) < 24:
        return 0.0
    h = t.hour + t.minute / 60.0
    i = int(h) % 24
    f = h - int(h)
    v = float(prof[i]) * (1 - f) + float(prof[(i + 1) % 24]) * f
    return BOARD_SHARE_OF_HOURLY * v / 60.0


def capacity_profile(station: dict, start, minutes: int) -> dict:
    """1분 단위 {"gross": [...], "background": [...], "net": [...]} (명/분)."""
    gross, bg, net = [], [], []
    for m in range(int(minutes)):
        t = start + timedelta(minutes=m)
        av = _availability(station, t)
        g = station_capacity_per_min(station, t) * av
        b = background_per_min(station, t) * av
        gross.append(g)
        bg.append(b)
        net.append(max(0.0, g - b))
    return {"gross": gross, "background": bg, "net": net}


def station_summary(station: dict, t) -> dict:
    lines = _lines(station)
    per = {l: round(line_capacity_per_min(l, t), 1) for l in lines}
    g = station_capacity_per_min(station, t)
    return {"name": station.get("name"), "lines": station.get("lines"), "modeled_lines": lines,
            "capacity_per_min": round(g, 1), "capacity_per_15min": int(round(15 * g)),
            "capacity_per_line_per_min": per, "background_per_min": round(background_per_min(station, t), 1),
            "last_trains": station.get("last_trains"), "lat": station.get("lat"), "lng": station.get("lng")}


# ---------------------------------------------------------------- 유체 대기행렬
def queue_sim(arrivals, capacity) -> dict:
    """arrivals[t], capacity[t] (명/분, 같은 길이) → Q[t] (분 끝 대기 인원), served, 대기 통계."""
    n = len(arrivals)
    Q = [0.0] * n
    served = [0.0] * n
    q = 0.0
    for t in range(n):
        x = q + arrivals[t]
        s = min(x, capacity[t])
        q = x - s
        Q[t] = q
        served[t] = s
    tot_a = sum(arrivals)
    pm = sum(Q)
    # FIFO 최대 대기: 누적 도착 A(t) 가 누적 처리 S(τ) 로 따라잡히는 시간
    max_wait = 0.0
    if tot_a > 0:
        ca, cs = [], []
        a = s = 0.0
        for t in range(n):
            a += arrivals[t]
            s += served[t]
            ca.append(a)
            cs.append(s)
        j = 0
        for t in range(n):
            if arrivals[t] <= 1e-9:
                continue
            while j < n and cs[j] + 1e-6 < ca[t]:
                j += 1
            if j >= n and (capacity[-1] or 0) <= 0:
                # 막차 뒤 처리용량 0: 남은 사람은 역에서 못 탄다. 대기 시간이 아니라 '처리 불가'로 표기한다(#121).
                max_wait = None
                break
            max_wait = max(max_wait, (j if j < n else n + Q[-1] / capacity[-1]) - t)
    clear = 0
    for t in range(n - 1, -1, -1):
        if Q[t] > 0.5:
            clear = t + 1
            break
    return {"Q": Q, "served": served, "queue_max": max(Q) if Q else 0.0, "person_min": pm,
            "avg_wait_min": pm / tot_a if tot_a > 0 else 0.0, "max_wait_min": max_wait, "clear_min": clear,
            "unserved_end": Q[-1] if Q else 0.0}


# ---------------------------------------------------------------- 구역·도착 유량
def _sections(center, station, attendance: int, n_sec: int, shares=None, exits=None) -> list[dict]:
    """구역 n_sec 개. exits(data/venue_exits.json 의 실제 출구)가 있으면 구역마다 역 쪽으로 가까운 출구를 인원 균형을 보며
    고르고(venue_exits.assign) gate·walk_min 을 그 출구 기준으로 둔다. 없으면 행사장 둘레의 가상 출구(예전과 같다)."""
    r_km = geo.clamp(0.06 + attendance / 200000.0, 0.08, 0.30)
    b0 = geo.bearing_deg(center, station)
    if shares:
        w = [max(0.0, float(x)) for x in shares][:n_sec]
        w += [1.0] * (n_sec - len(w))
    else:
        w = [1.0] * n_sec
    tw = sum(w) or 1.0
    sizes = [int(attendance * x / tw) for x in w]
    for i in range(attendance - sum(sizes)):
        sizes[i % n_sec] += 1
    out = []
    for i in range(n_sec):
        b = (b0 + 360.0 * i / n_sec) % 360.0
        la, ln = geo.destination(center[0], center[1], b, r_km)
        out.append({"id": f"S{i + 1}", "size": sizes[i], "gate": [round(la, 6), round(ln, 6)],
                    "bearing_deg": round(b, 1), "walk_min": round(geo.walk_minutes((la, ln), station), 1)})
    if exits:
        dest = geo.latlng(station)
        picks = venue_exits.assign(exits, [{"size": s["size"], "dest": dest} for s in out])
        for s, e in zip(out, picks):
            g = (float(e["lat"]), float(e["lng"]))
            s.update({"gate": [round(g[0], 6), round(g[1], 6)], "bearing_deg": round(geo.bearing_deg(center, g), 1),
                      "walk_min": round(geo.walk_minutes(g, station), 1), "exit": venue_exits.public_exit(e)})
    return out


def _arrivals(secs: list[dict], taus: list[float], T: int, egress: float, frac=None) -> list[float]:
    """구역별 퇴장 시각 τ → 역 도착 유량(명/분). frac[s] = 그 시각에 나가는 비율(나머지는 τ=0)."""
    A = [0.0] * T
    e = max(1, int(round(egress)))
    for i, s in enumerate(secs):
        parts = [(taus[i], 1.0)] if frac is None else [(taus[i], frac[i]), (0.0, 1.0 - frac[i])]
        for tau, f in parts:
            if f <= 0:
                continue
            start = tau + s["walk_min"]
            rate = s["size"] * f / e
            for k in range(e):
                x = start + k
                lo = int(math.floor(x))
                w = x - lo
                if 0 <= lo < T:
                    A[lo] += rate * (1 - w)
                if 0 <= lo + 1 < T:
                    A[lo + 1] += rate * w
    return A


def _objective(sim: dict, secs, taus) -> float:
    hold = sum(s["size"] * t for s, t in zip(secs, taus))
    return sim["person_min"] + W_HOLD * hold + W_MAX * sim["queue_max"]


def _stats(sim: dict, window: int) -> dict:
    w = max(1, window)
    return {"queue_max": int(round(sim["queue_max"])), "queue_mean": round(sum(sim["Q"][:w]) / w, 1),
            "queue_person_min": int(round(sim["person_min"])), "avg_wait_min": round(sim["avg_wait_min"], 1),
            "max_wait_min": None if sim["max_wait_min"] is None else round(sim["max_wait_min"], 1),
            "clear_min": sim["clear_min"]}


# ---------------------------------------------------------------- 최적화
def _lp(secs, cap_net: list[float], T: int, max_hold: int, egress: float) -> dict | None:
    """연속 완화 LP: 구역별 분 단위 퇴장 유량. 실패하면 None."""
    try:
        import numpy as np
        from scipy.optimize import linprog
        from scipy.sparse import lil_matrix
    except ImportError:
        return None
    S = len(secs)
    K = int(max_hold + egress) + 1                  # 퇴장 가능 분 0..K-1
    nr = S * K
    iq = nr                                         # Q_t 시작 인덱스
    imax = nr + T
    nv = nr + T + 1
    c = np.zeros(nv)
    for s in range(S):
        for k in range(K):
            c[s * K + k] = W_HOLD * k
    c[iq:iq + T] = 1.0
    c[imax] = W_MAX
    A = lil_matrix((2 * T, nv))
    b = np.zeros(2 * T)
    for t in range(T):
        # Q_{t-1} + Σ r_{s, t − walk_s} − Q_t ≤ μ_t
        A[t, iq + t] = -1.0
        if t > 0:
            A[t, iq + t - 1] = 1.0
        for s, sec in enumerate(secs):
            k = t - int(round(sec["walk_min"]))
            if 0 <= k < K:
                A[t, s * K + k] = 1.0
        b[t] = cap_net[t] if t < len(cap_net) else 0.0
        A[T + t, iq + t] = 1.0                       # Q_t − Qmax ≤ 0
        A[T + t, imax] = -1.0
    Aeq = lil_matrix((S, nv))
    beq = np.zeros(S)
    for s, sec in enumerate(secs):
        for k in range(K):
            Aeq[s, s * K + k] = 1.0
        beq[s] = sec["size"]
    bounds = [(0.0, sec["size"] / egress) for sec in secs for _ in range(K)] + [(0.0, None)] * (T + 1)
    res = linprog(c, A_ub=A.tocsr(), b_ub=b, A_eq=Aeq.tocsr(), b_eq=beq, bounds=bounds, method="highs")
    if not res.success:
        return None
    x = res.x
    rel = []
    for s in range(S):
        r = x[s * K:(s + 1) * K]
        tot = float(r.sum()) or 1.0
        mean_k = float((r * np.arange(K)).sum()) / tot
        rel.append(max(0.0, mean_k - (egress - 1) / 2.0))
    Qs = x[iq:iq + T]
    # 보류 비용을 관리형 목적함수(_objective: 구역 퇴장 시작 τ × 인원)와 같은 기준으로 맞춘다. LP 변수는 '나가는 분' k 라
    # 시작 τ 인 구역은 τ..τ+퇴장분−1 에 걸쳐 나가 평균 k = τ + (퇴장분−1)/2 다 → 그 상수 몫을 뺀다(해는 그대로).
    # 빼지 않으면 줄이 작은 밤(처리용량이 넉넉할 때) LP 값이 관리형보다 커져 '하한'이 깨진다.
    spread = (int(max(1, round(egress))) - 1) / 2.0
    hold0 = spread * sum(sec["size"] for sec in secs)
    hold = float(sum(x[s * K + k] * k for s in range(S) for k in range(K))) - hold0
    return {"release_start_est": rel, "queue_max": float(Qs.max()), "queue_person_min": float(Qs.sum()),
            "hold_person_min": max(0.0, hold), "objective": float(res.fun) - W_HOLD * hold0}


def _search(secs, cap_net, T, grid, egress, init) -> tuple[list[float], dict]:
    taus = list(init)

    def ev(ts):
        return queue_sim(_arrivals(secs, ts, T, egress), cap_net)

    best_sim = ev(taus)
    best = _objective(best_sim, secs, taus)
    for _ in range(8):
        improved = False
        for i in range(len(secs)):
            for g in grid:
                if g == taus[i]:
                    continue
                trial = taus[:i] + [g] + taus[i + 1:]
                sim = ev(trial)
                val = _objective(sim, secs, trial)
                if val < best - 1e-6:
                    best, best_sim, taus, improved = val, sim, trial, True
        if not improved:
            break
    return taus, best_sim


def _greedy_init(secs, cap_net, T, grid, egress) -> list[float]:
    order = sorted(range(len(secs)), key=lambda i: (secs[i]["walk_min"], i))
    taus = [None] * len(secs)
    for i in order:
        best = None
        for g in grid:
            placed = [j for j in range(len(secs)) if taus[j] is not None] + [i]
            sub = [secs[j] for j in placed]
            ts = [taus[j] if j != i else g for j in placed]
            sim = queue_sim(_arrivals(sub, ts, T, egress), cap_net)
            val = _objective(sim, sub, ts)
            if best is None or val < best[0] - 1e-9:
                best = (val, g)
        taus[i] = best[1]
    return taus


# ---------------------------------------------------------------- 쿠폰 골목
def _coupon_alleys(area: str | None, center) -> list[dict]:
    if not area:
        return []
    try:
        rows = alley_score.dispersal_alleys(area)
    except Exception:
        return []
    out = []
    for a in rows:
        w = geo.walk_minutes(center, a)
        if w <= 28 and (alley_score._f(a.get("night_stores"), 0.0) >= 10) and capacity.night_status(a)[0]:
            out.append(a)                 # 밤 영업 근거(21~24시 외식 매출)가 없는 골목엔 쿠폰을 주지 않는다
    if not out:
        ok = [a for a in rows if capacity.night_status(a)[0]] or rows
        out = sorted(ok, key=lambda a: geo.dist_km(center, a))[:3]
    return out


def _pick_coupon(sec: dict, alleys: list[dict], release_dt, used: dict) -> dict | None:
    best = None
    for a in alleys:
        close = a.get("close_by")
        if close:
            h, m = (int(x) for x in close.split(":")[:2])
            lim = release_dt.replace(hour=h % 24, minute=m, second=0, microsecond=0)
            if release_dt.hour < 12 <= h:
                lim -= timedelta(days=1)
            if release_dt > lim:
                continue
        w = geo.walk_minutes(sec["gate"], a)
        cost = w - 0.15 * float(a.get("potential") or 0) + 6.0 * used.get(str(a["code"]), 0)
        if best is None or cost < best[0]:
            best = (cost, a, w)
    if best is None:
        return None
    _, a, w = best
    used[str(a["code"])] = used.get(str(a["code"]), 0) + 1
    return {"alley_code": str(a["code"]), "alley_name": a.get("name"), "walk_min_from_gate": round(w, 1),
            "potential": a.get("potential")}


def _voluntary(secs, taus, values, T, egress, net, no_reward_uptake: float = 1.0) -> tuple[dict, list[float], float]:
    """no_reward_uptake: 쿠폰 없이(0<τ<COUPON_FROM_MIN) 늦게 나가는 구역의 준수율. 기본 1.0(전원 준수 가정)."""
    frac = [accept_prob(v) if t >= COUPON_FROM_MIN else (no_reward_uptake if t > 0 else 1.0)
            for t, v in zip(taus, values)]
    sim = queue_sim(_arrivals(secs, taus, T, egress, frac=frac), net)
    hold = sum(s["size"] * t * f for s, t, f in zip(secs, taus, frac))
    paid = sum(s["size"] * f * v for s, f, v, t in zip(secs, frac, values, taus) if t >= COUPON_FROM_MIN)
    cost = VOT_WAIT_PER_MIN * (sim["person_min"] + W_HOLD * hold) + paid
    return sim, frac, cost


def _coupon_opt(secs, taus, T, egress, net) -> list[int]:
    """늦게 나가는 구역별 쿠폰 금액(좌표 하강): 역 대기 비용 + 대기 비용 + 기대 쿠폰 지출 최소."""
    vals = [COUPON_LEVELS[-1] if t >= COUPON_FROM_MIN else 0 for t in taus]
    best = _voluntary(secs, taus, vals, T, egress, net)[2]
    for _ in range(4):
        improved = False
        for i, t in enumerate(taus):
            if t < COUPON_FROM_MIN:
                continue
            for v in COUPON_LEVELS:
                if v == vals[i]:
                    continue
                trial = vals[:i] + [v] + vals[i + 1:]
                c = _voluntary(secs, taus, trial, T, egress, net)[2]
                if c < best - 1e-6:
                    best, vals, improved = c, trial, True
        if not improved:
            break
    return vals


# ---------------------------------------------------------------- 공개 함수
def _venue(venue_code: str, end_time, attendance, event_id):
    ev = None
    evs = [e for e in data.events() if e.get("venue_code") == venue_code]
    if event_id:
        ev = data.event(event_id)
    elif evs and (end_time is None or attendance is None):
        ev = sorted(evs, key=lambda e: e.get("start", ""))[0]
    p = data.place(venue_code)
    if p is None and ev is None:
        raise KeyError(f"알 수 없는 행사장: {venue_code}")
    if ev and ev.get("lat") is not None:
        center = (float(ev["lat"]), float(ev["lng"]))
    else:
        center = (float(p["lat"]), float(p["lng"]))
    name = (ev or {}).get("hall") or (p or {}).get("name") or (ev or {}).get("venue_name")
    area = (p or {}).get("area") or (ev or {}).get("area")
    if end_time is None:
        end_time = ev["end"] if ev else geo.iso(geo.now_kst().replace(hour=21, minute=30, second=0, microsecond=0))
    if attendance is None:
        attendance = int((ev or {}).get("expected_attendance") or 20000)
    return ev, center, name, area, end_time, int(attendance)


def nearest_station(lat: float, lng: float) -> dict:
    """좌표에서 가장 가까운 '모델링된 호선이 있는' 역(plan_exit_waves 가 기본으로 고르는 역과 같은 규칙)."""
    return min((s for s in data.subway() if _lines(s)), key=lambda s: geo.dist_km((lat, lng), s))


# ---------------------------------------------------------------- 보조 역 분산 레버(선택, 기본 꺼짐)
# 한 역만 쓰면 퇴장 파동은 최대 줄만 낮추고 귀가 완료(clear) 시각은 못 줄인다: 마지막 사람은 결국
# '관객 ÷ 역 처리용량' 분 뒤에 탄다. 완료 시각을 당기려면 처리용량을 더해야 한다 → 구역 인원 x% 를 가까운 다른 역으로.
ALT_STATION_MAX_KM = 1.2      # 행사장 중심에서 직선 1.2km 안 역(도보 경로 ≈ ×1.3) — 가정
ALT_SHARE_CAP = 0.40          # 보조 역으로 보낼 수 있는 최대 몫(안내·동선 수용 한계) — 가정
ALT_SHARE_STEP = 0.05
ALT_CAPACITY_MODES = ("line_aware", "independent")
ALT_ASSUMPTIONS = [
    f"보조 역 후보 = 행사장 출구 중 하나에서 직선 {ALT_STATION_MAX_KM:g}km 안의 다른 역, 몫 x 는 0~{ALT_SHARE_CAP:.0%}({ALT_SHARE_STEP:.0%} 간격) 중 "
    "'모두 동시에 퇴장' 입력에서 두 역 줄(사람·분) + 최대 줄 가중 + 더 걷는 시간(대기 가중) 이 최소가 되게 고른다",
    "보조 역으로 가는 몫은 각 구역 출구에서 그 역까지 걷는다(구역 출구별 도보). 퇴장 파동은 두 역 줄을 함께 보고 다시 짠다"
    "(구역의 두 몫은 같은 시각에 나간다)",
    "line_aware(기본): 같은 호선은 열차 한 대의 빈자리를 두 역이 나눠 쓴다. 보조 역의 호선 용량에서 행사장 역이 그 호선에 "
    "쓰는 몫(서지 호선 몫 × 행사장 역 처리용량, 서지 동안 꽉 찬다고 봄)을 뺀다. 같은 2호선 이웃 역(잠실새내·삼성)은 "
    "열차 빈자리를 더 만들지 못해 용량이 거의 늘지 않는다",
    "independent: 두 역 처리용량을 그냥 더한 상한(같은 호선 이중 계산). 비교용이며 낙관적이다",
]


def alt_station_candidates(gates: list, main: dict, max_km: float = ALT_STATION_MAX_KM) -> list[dict]:
    """출구(gates) 중 하나에서 직선 max_km 안, 모델링된 호선이 있는 행사장 역 이외의 역(가까운 순)."""
    def d(s):
        return min(geo.dist_km(g, s) for g in gates)
    out = [s for s in data.subway() if _lines(s) and s.get("name") != main.get("name") and d(s) <= max_km]
    return sorted(out, key=d)


def _main_line_use(main: dict, t) -> dict:
    """행사장 역이 서지 동안 호선별로 쓰는 처리용량(명/분) = 몫 × 역 유효 처리용량. 몫이 없으면 호선 용량 비례."""
    lines = _lines(main)
    g = station_capacity_per_min(main, t) * _availability(main, t)
    share = LINE_SURGE_SHARE.get(main.get("name") or "")
    if not (share and all(l in lines for l in share)):
        caps = {l: line_capacity_per_min(l, t) for l in lines}
        tot = sum(caps.values()) or 1.0
        share = {l: c / tot for l, c in caps.items()}
    return {l: g * sh for l, sh in share.items()}


def alt_capacity_profile(alt: dict, main: dict, start, minutes: int, mode: str = "line_aware") -> list[float]:
    """보조 역 순 처리용량(명/분). line_aware 면 행사장 역과 같은 호선에서 행사장 역이 쓰는 몫을 뺀다."""
    if mode == "independent":
        return capacity_profile(alt, start, minutes)["net"]
    net = []
    for m in range(int(minutes)):
        t = start + timedelta(minutes=m)
        av = _availability(alt, t)
        use = _main_line_use(main, t)
        g = sum(max(0.0, line_capacity_per_min(l, t) * av - use.get(l, 0.0)) for l in _lines(alt))
        net.append(max(0.0, g - background_per_min(alt, t) * av))
    return net


def _split(secs: list[dict], x: float, alt: dict, exits=None) -> tuple[list[dict], list[dict]]:
    """구역을 행사장 역 몫(1−x)과 보조 역 몫(x)으로 나눈다. 보조 역 몫의 walk_min 은 출구→보조 역.
    실제 출구(exits)가 있으면 보조 역으로 가는 몫은 그 역에 가장 가까운 출구로 나간다고 본다(#348)."""
    main_s, alt_s = [], []
    alt_walk = min((geo.walk_minutes((e["lat"], e["lng"]), alt) for e in exits), default=None) if exits else None
    for s in secs:
        n_alt = int(round(s["size"] * x))
        main_s.append({**s, "size": s["size"] - n_alt})
        w = alt_walk if alt_walk is not None else geo.walk_minutes(s["gate"], alt)
        alt_s.append({**s, "size": n_alt, "walk_min": round(w, 1)})
    return main_s, alt_s


def _alt_eval(secs, x, alt, net_main, net_alt, T, egress, exits=None) -> dict:
    main_s, alt_s = _split(secs, x, alt, exits)
    sm = queue_sim(_arrivals(main_s, [0.0] * len(secs), T, egress), net_main)
    sa = queue_sim(_arrivals(alt_s, [0.0] * len(secs), T, egress), net_alt)
    extra = sum(a["size"] * max(0.0, a["walk_min"] - m["walk_min"]) for a, m in zip(alt_s, secs))
    obj = sm["person_min"] + sa["person_min"] + W_HOLD * extra + W_MAX * (sm["queue_max"] + sa["queue_max"])
    return {"x": x, "main": sm, "alt": sa, "extra_walk_person_min": extra, "objective": obj,
            "main_secs": main_s, "alt_secs": alt_s}


def _joint_search(main_s, alt_s, net_main, net_alt, T, grid, egress, init) -> tuple[list[float], dict, dict]:
    """두 역 줄을 함께 보는 좌표 하강(_search 와 같은 목적: 줄 사람·분 + 대기 가중 × 보류 + 최대 줄 가중)."""
    def ev(ts):
        m = queue_sim(_arrivals(main_s, ts, T, egress), net_main)
        a = queue_sim(_arrivals(alt_s, ts, T, egress), net_alt)
        hold = sum((sm["size"] + sa["size"]) * t for sm, sa, t in zip(main_s, alt_s, ts))
        return m["person_min"] + a["person_min"] + W_HOLD * hold + W_MAX * (m["queue_max"] + a["queue_max"]), m, a

    taus = list(init)
    best, bm, ba = ev(taus)
    for _ in range(8):
        improved = False
        for i in range(len(taus)):
            for g in grid:
                if g == taus[i]:
                    continue
                trial = taus[:i] + [g] + taus[i + 1:]
                val, m, a = ev(trial)
                if val < best - 1e-6:
                    best, bm, ba, taus, improved = val, m, a, trial, True
        if not improved:
            break
    return taus, bm, ba


def _alt_lever(secs, st, center, t_end, T, egress, net, grid, share_max, alt_name, mode, attendance, horizon,
               exits=None) -> dict:
    """보조 역 레버: 후보 역·몫 x 를 고르고, 행사장 역 몫은 퇴장 파동으로 다시 짠다."""
    if alt_name:
        alt = next((s for s in data.subway() if s.get("name") == alt_name), None)
        if alt is None:
            raise KeyError(f"알 수 없는 역: {alt_name}")
        cands = [alt]
    else:
        cands = alt_station_candidates([sec["gate"] for sec in secs] + [(e["lat"], e["lng"]) for e in exits or []], st)
    cap = float(geo.clamp(share_max, 0.0, ALT_SHARE_CAP))
    xs = [round(i * ALT_SHARE_STEP, 2) for i in range(int(round(cap / ALT_SHARE_STEP)) + 1)]
    best, rows = None, []
    for c in cands:
        na = alt_capacity_profile(c, st, t_end, T, mode)
        evs = [_alt_eval(secs, x, c, net, na, T, egress, exits) for x in xs]
        e = min(evs, key=lambda r: (r["objective"], r["x"]))
        rows.append({"name": c.get("name"), "lines": c.get("lines"), "dist_km_center": round(geo.dist_km(center, c), 2),
                     "capacity_per_min": round(sum(na[:horizon]) / max(1, horizon), 1), "best_share": e["x"],
                     "clear_min_all_at_once": max(e["main"]["clear_min"], e["alt"]["clear_min"])})
        if best is None or e["objective"] < best[0]["objective"] - 1e-9:
            best = (e, c, na)
    if best is None:
        return {"applied": False, "reason": "보조 역 후보 없음", "candidates": [], "capacity_mode": mode,
                "share_cap": cap, "assumptions": ALT_ASSUMPTIONS}
    e, alt, na = best
    x = e["x"]
    main_s, alt_s = e["main_secs"], e["alt_secs"]
    taus, wsim, wasim = _joint_search(main_s, alt_s, net, na, T, grid, egress,
                                      _greedy_init(main_s, net, T, grid, egress))
    asim = e["alt"]

    def both(m, a):
        return {"clear_min": max(m["clear_min"], a["clear_min"]),
                "queue_max_main": int(round(m["queue_max"])), "queue_max_alt": int(round(a["queue_max"])),
                "avg_wait_min": round((m["person_min"] + a["person_min"]) / max(1, attendance), 1)}

    mean_cap = (sum(net[:horizon]) + sum(na[:horizon])) / max(1, horizon)
    n_alt = sum(s["size"] for s in alt_s)
    return {"applied": x > 0, "station": {**station_summary(alt, t_end), "dist_km_center": round(geo.dist_km(center, alt), 2)},
            "share": x, "share_cap": cap, "people": n_alt, "capacity_mode": mode,
            "walk_min_extra_mean": round(e["extra_walk_person_min"] / n_alt, 1) if n_alt else 0.0,
            "all_at_once": both(e["main"], asim),
            "waves": {**both(wsim, wasim), "release_offset_min": [int(t) for t in taus]},
            "min_clear_min_at_capacity": round(attendance / max(1e-9, mean_cap), 1),
            "candidates": rows, "assumptions": ALT_ASSUMPTIONS, "simulated": True}


CONCURRENT_MAX_OFFSET_MIN = 180     # 종료 시각이 이만큼 넘게 다른 행사는 같은 밤 합산에서 뺀다 — 가정
CONCURRENT_MAX_PRE_MIN = 120         # 먼저 끝난 행사의 줄을 따라가려고 앞으로 더 계산하는 시간(분) — 가정


def _concurrent_center(o: dict):
    if o.get("lat") is not None and o.get("lng") is not None:
        return (float(o["lat"]), float(o["lng"]))
    p = data.place(o.get("venue_code")) if o.get("venue_code") else None
    if p is None:
        raise KeyError(f"알 수 없는 행사장: {o.get('venue_code')}")
    return (float(p["lat"]), float(p["lng"]))


def _concurrent_use(concurrent: list[dict], st: dict, t_end, T: int, egress: float, n_sec: int) -> tuple[list[float], list[dict]]:
    """같은 밤 다른 행사들이 같은 역에서 쓰는 처리용량(명/분, 길이 T, t_end 기준 1분 단위)과 행사별 요약.

    다른 행사는 우리가 퇴장을 나누지 못하는 행사로 본다: 종료 시각에 구역별로 한꺼번에 나와 같은 역으로 걸어온다.
    그 줄을 같은 역 처리용량으로 먼저 처리하고(선착순), 남는 용량을 이 행사의 퇴장 계획이 쓴다. 종료 시각 차이로 시간을 맞춘다.
    역이 다른 행사는 합산하지 않고 shared_station=False 로만 돌려준다."""
    rows: list[dict] = []
    used = []
    for o in concurrent or []:
        try:
            center = _concurrent_center(o)
            o_end = geo.parse_iso(o["end_time"])
            att = int(max(0, float(o.get("attendance") or 0)))
        except (KeyError, ValueError, TypeError):
            continue
        off = (o_end - t_end).total_seconds() / 60.0
        o_st = nearest_station(*center)
        shared = o_st.get("name") == st.get("name") and abs(off) <= CONCURRENT_MAX_OFFSET_MIN and att > 0
        rows.append({"id": o.get("id"), "title": o.get("title"), "attendance": att, "end_time": geo.iso(o_end),
                     "offset_min": round(off, 1), "station": o_st.get("name"), "shared_station": bool(shared)})
        if shared:
            used.append((center, att, off))
    if not used:
        return [0.0] * T, rows
    pre = int(min(CONCURRENT_MAX_PRE_MIN, max(0.0, -min(off for _, _, off in used)))) + 1
    L = pre + T
    t0 = t_end - timedelta(minutes=pre)
    arr = [0.0] * L
    for center, att, off in used:
        osecs = _sections(center, st, att, n_sec)
        a = _arrivals(osecs, [max(0.0, off + pre)] * n_sec, L, egress)
        arr = [x + y for x, y in zip(arr, a)]
    sim = queue_sim(arr, capacity_profile(st, t0, L)["net"])
    return sim["served"][pre:], rows


def plan_exit_waves(venue_code: str = "POI109", attendance: int | None = None, end_time: str | None = None,
                    sections: int = 6, max_hold_min: int = 60, step_min: int = 5, egress_min: float = EGRESS_MIN,
                    event_id: str | None = None, station: str | None = None, shares: list | None = None,
                    concurrent: list[dict] | None = None, center: tuple | None = None,
                    alt_share_max: float = 0.0, alt_station: str | None = None,
                    alt_capacity_mode: str = "line_aware") -> dict:
    """구역별 퇴장 시각·역 대기(최대·평균)·기존(동시 퇴장) 대비 감소율·구역별 쿠폰 골목.

    attendance·end_time 이 없으면 그 행사장의 첫 샘플 행사(events.json) 값을 쓴다.

    concurrent: 같은 밤 같은 지역에서 끝나는 다른 행사들 [{id, title, venue_code, attendance, end_time, lat?, lng?}].
    같은 역을 쓰는 행사의 귀가 인파를 시간을 맞춰 더한다(_concurrent_use). 없으면 이전과 같다.
    center: (lat, lng) 로 행사장 위치를 직접 준다(행사 목록에 없는 가상 행사용). 없으면 행사·장소 좌표.
    alt_share_max: 0 보다 크면(또는 alt_station 을 주면) 보조 역 레버를 켠다: 구역 인원 x%(x ≤ alt_share_max ≤ 40%)를
    가까운 다른 역으로 보내 처리용량을 더한다. 결과는 'alt_station' 키에만 들어가고 나머지 출력은 레버가 없을 때와 같다.
    기본은 꺼짐(키 없음) — 기존 응답·캐시(data/scores/exit_waves.json)·화면 숫자를 바꾸지 않기 위해서다."""
    ev, venue_center, venue_name, area, end_time, attendance = _venue(venue_code, end_time, attendance, event_id)
    center = (float(center[0]), float(center[1])) if center and center[0] is not None and center[1] is not None else venue_center
    attendance = int(max(100, min(120000, attendance)))
    n_sec = int(max(4, min(8, int(sections or 6))))
    max_hold = int(max(10, min(120, int(max_hold_min or 60))))
    step = int(max(1, min(15, int(step_min or 5))))
    egress = float(max(2.0, min(30.0, float(egress_min or EGRESS_MIN))))
    t_end = geo.parse_iso(end_time)
    stations = data.subway()
    if station:
        st = next((s for s in stations if s.get("name") == station), None)
        if st is None:
            raise KeyError(f"알 수 없는 역: {station}")
    else:
        st = min((s for s in stations if _lines(s)), key=lambda s: geo.dist_km(center, s))
    vex = venue_exits.find_venue(center[0], center[1], venue_name)
    secs = _sections(center, st, attendance, n_sec, shares, exits=(vex or {}).get("exits"))
    cap0 = sum(line_capacity_per_min(l, t_end) for l in _lines(st))
    max_walk = max(s["walk_min"] for s in secs)
    T = int(max_hold + egress + max_walk + attendance / max(30.0, 0.6 * cap0) + 45)
    T = min(T, 600)
    prof = capacity_profile(st, t_end, T)
    net = prof["net"]
    conc_rows: list[dict] = []
    if concurrent:
        taken, conc_rows = _concurrent_use(concurrent, st, t_end, T, egress, n_sec)
        net = [max(0.0, a - b) for a, b in zip(net, taken)]
    grid = [float(g) for g in range(0, max_hold + 1, step)]

    # 기존: 모두 동시에 퇴장
    base_sim = queue_sim(_arrivals(secs, [0.0] * n_sec, T, egress), net)
    window = max(15, base_sim["clear_min"])
    # LP 하한 + 두 초기값에서 좌표 하강
    lp = _lp(secs, net, T, max_hold, egress)
    inits = [_greedy_init(secs, net, T, grid, egress)]
    if lp:
        inits.append([min(grid, key=lambda g: abs(g - r)) for r in lp["release_start_est"]])
    best = None
    for init in inits:
        taus, sim = _search(secs, net, T, grid, egress, init)
        val = _objective(sim, secs, taus)
        if best is None or val < best[0] - 1e-9:
            best = (val, taus, sim)
    best_obj, taus, wave_sim = best

    # 쿠폰(자발형 시나리오에서 비용 최소 금액)·골목 배정
    values = _coupon_opt(secs, taus, T, egress, net)
    exp_sim, frac, exp_cost = _voluntary(secs, taus, values, T, egress, net)
    alt_sim, _, _ = _voluntary(secs, taus, values, T, egress, net, no_reward_uptake=NATURAL_LINGER)
    alleys = _coupon_alleys(area, center)
    used: dict = {}
    out_secs = []
    for s, tau, v, f in zip(secs, taus, values, frac):
        rel_dt = t_end + timedelta(minutes=tau)
        coupon = None
        if tau >= COUPON_FROM_MIN:
            pick = _pick_coupon(s, alleys, rel_dt, used)
            walk = float((pick or {}).get("walk_min_from_gate") or COUPON_DEFAULT_WALK_MIN)
            arrive_dt = rel_dt + timedelta(minutes=walk)   # 안내대로 걸었을 때 골목 도착 예상 시각
            coupon = {"value_won": int(v), "expected_uptake": round(f, 3),
                      "valid_from": geo.iso(t_end),
                      "arrive_by": geo.iso(arrive_dt),
                      "valid_until": geo.iso(arrive_dt + timedelta(minutes=COUPON_USE_MARGIN_MIN)),
                      **(pick or {"alley_code": None, "alley_name": None, "walk_min_from_gate": None})}
        out_secs.append({**s, "release_offset_min": int(tau), "release_time": geo.iso(rel_dt),
                         "station_arrival_from": geo.iso(rel_dt + timedelta(minutes=s["walk_min"])),
                         "coupon": coupon})

    def pct(a, b):
        return round((a - b) / a, 3) if a > 1e-9 else 0.0

    bs, ws, es = _stats(base_sim, window), _stats(wave_sim, window), _stats(exp_sim, window)
    alt = _stats(alt_sim, window)
    no_reward_secs = [i for i, t in enumerate(taus) if 0 < t < COUPON_FROM_MIN]
    uptake_sens = {
        "applies_to_sections": [out_secs[i]["id"] for i in no_reward_secs],
        "base_uptake_no_reward": 1.0, "alt_uptake_no_reward": NATURAL_LINGER,
        "queue_max_base": es["queue_max"], "queue_max_alt": alt["queue_max"],
        "queue_mean_base": es["queue_mean"], "queue_mean_alt": alt["queue_mean"],
        "queue_max_pct_alt": pct(bs["queue_max"], alt["queue_max"]),
        "assumption": (f"쿠폰 없이 {COUPON_FROM_MIN}분 미만 늦게 나가는 구역은 기본값에서 전원 준수(1.0)로 둔다. "
                       f"무보상 수용률을 {NATURAL_LINGER:.0%}로 낮추면 최대 대기가 {es['queue_max']:,}명 → "
                       f"{alt['queue_max']:,}명이 된다(같은 일정·쿠폰 금액, 모의)." if no_reward_secs else
                       f"이 계획에는 쿠폰 없이 {COUPON_FROM_MIN}분 미만 늦게 나가는 구역이 없어 두 값이 같다."),
        "simulated": True}
    A_base = _arrivals(secs, [0.0] * n_sec, T, egress)
    A_wave = _arrivals(secs, taus, T, egress)
    timeline = []
    for m in range(0, min(T, max(window, wave_sim["clear_min"], int(max_hold + egress + max_walk)) + 15), 5):
        sl = slice(m, min(T, m + 5))
        timeline.append({"t": geo.iso(t_end + timedelta(minutes=m)), "min": m,
                         "arrivals_all_at_once": int(round(sum(A_base[sl]))), "arrivals_waves": int(round(sum(A_wave[sl]))),
                         "capacity": int(round(sum(net[sl]))), "queue_all_at_once": int(round(base_sim["Q"][m])),
                         "queue_waves": int(round(wave_sim["Q"][m])), "queue_expected": int(round(exp_sim["Q"][m]))})
    budget = sum(s["size"] * (s["coupon"]["value_won"] * s["coupon"]["expected_uptake"]) for s in out_secs if s["coupon"])
    base_cost = VOT_WAIT_PER_MIN * base_sim["person_min"]
    min_clear = attendance / max(1e-9, sum(net[:max(1, int(max_hold + egress + max_walk))]) /
                                 max(1, int(max_hold + egress + max_walk)))
    out = {
        "venue_code": venue_code, "venue_name": venue_name, "event_id": (ev or {}).get("id"),
        "area": area, "attendance": attendance, "end_time": geo.iso(t_end), "n_sections": n_sec,
        "station": {**station_summary(st, t_end), "walk_min_from_venue": round(geo.walk_minutes(center, st), 1)},
        "sections": out_secs,
        # 실제 출구(OSM·공식 안내, data/venue_exits.json). 없으면 None 이고 구역 gate 는 가상 출구다.
        "venue_exits": venue_exits.venue_doc(vex),
        "all_at_once": {**bs, "label": f"스트레스 시험 입력(관객 전원이 {egress:g}분 안에 한 역)",
                        "label_en": f"Stress-test input (the whole audience reaches one station within {egress:g} minutes)"},
        "waves": {**ws, "compliance": "full (관리형 규제 퇴장, 전원 준수 가정)"},
        "waves_expected_compliance": {**es, "compliance": "expected (자발형: 쿠폰 수용률, 고베 설문 참고 시나리오)",
                                      "no_reward_uptake_sensitivity": uptake_sens},
        "reduction": {"queue_max_pct": pct(bs["queue_max"], ws["queue_max"]),
                      "queue_mean_pct": pct(bs["queue_mean"], ws["queue_mean"]),
                      "avg_wait_pct": pct(bs["avg_wait_min"], ws["avg_wait_min"]),
                      "queue_max_pct_expected": pct(bs["queue_max"], es["queue_max"]),
                      "queue_mean_pct_expected": pct(bs["queue_mean"], es["queue_mean"])},
        "lp_bound": ({"queue_max": int(round(lp["queue_max"])), "queue_person_min": int(round(lp["queue_person_min"])),
                      "hold_person_min": int(round(lp["hold_person_min"])), "solver": "scipy.optimize.linprog(HiGHS)",
                      # 연속 완화: 한 구역을 여러 분에 걸쳐 조금씩(분당 최대 정원/퇴장 분) 내보낼 수 있다고 본다.
                      # 실제 안내안은 구역마다 한 시각에 내보내므로 줄이 남을 수 있다(버그 아님, 목적함수 하한).
                      "kind": "fluid_lp_relaxation", "bounds": "reference_only",
                      "objective": round(float(lp["objective"]), 1), "objective_managed": round(float(best_obj), 1),
                      "gap_queue_max_vs_managed": int(round(ws["queue_max"] - lp["queue_max"])),
                      "label": "연속 완화 비교값", "label_en": "Continuous-relaxation reference value",
                      "is_guaranteed_lower_bound": False,
                      "note": ("구역 퇴장을 분 단위로 쪼개 조금씩 내보낼 수 있다고 본 연속 완화(선형계획) 값이다. "
                               "처리용량 × 최대 지연 시간이 관객 수보다 크면 줄 0이 가능하다. 실제 안내안(관리형)은 "
                               "구역마다 한 시각에 내보내(퇴장 {:.0f}분 균일) 최대 대기 {:,}명이 남는다. "
                               "LP 는 이산 안내안과 견주는 비교값일 뿐 최대 줄·목적함수의 하한이라고 보장하지 않으며(입력에 따라 "
                               "이산안보다 클 수 있다), 대기를 0으로 만드는 대신 보류(늦게 나가기)를 더 쓴다.")
                              .format(egress, int(round(ws["queue_max"]))),
                      "note_en": ("Continuous LP relaxation where each section may trickle out minute by minute. "
                                  "When capacity × max hold exceeds attendance it can reach zero queue; the managed "
                                  "plan releases each section at one time, so a residual queue remains. It is a reference "
                                  "value to compare against, not a guaranteed lower bound on the peak queue or the objective.")}
                     if lp else None),
        "coupon_budget_expected_won": int(round(budget)),
        "queue_cost_won": {"all_at_once": int(round(base_cost)),
                           "waves_full": int(round(VOT_WAIT_PER_MIN * wave_sim["person_min"])),
                           "waves_expected": int(round(VOT_WAIT_PER_MIN * exp_sim["person_min"])),
                           "vot_wait_won_per_min": VOT_WAIT_PER_MIN},
        "feasibility": {"queue_free_possible": bool(lp and lp["queue_max"] < 1.0),
                        "min_clear_min_at_capacity": round(min_clear, 1),
                        "note": ("최대 지연 안에 줄 없이 보낼 수 있음" if lp and lp["queue_max"] < 1.0 else
                                 "처리용량이 부족해 최대 지연 안에서는 줄을 없앨 수 없음(완화만 가능)")},
        "hold_person_min": int(round(sum(s["size"] * t for s, t in zip(secs, taus)))),
        "params": {"max_hold_min": max_hold, "step_min": step, "egress_min": egress, "horizon_min": T,
                   "queue_mean_window_min": window},
        "timeline": timeline,
        "assumptions": ASSUMPTIONS,
        "data_sources": ["OA-12921", "OA-21285", "transit.json(last_trains)", "events: sample"],
        "concurrent": ({"events": conc_rows, "counted": sum(1 for r in conc_rows if r["shared_station"]),
                        "assumption": "같은 역을 쓰는 다른 행사는 종료 시각에 구역별로 한꺼번에 나와 먼저 처리된다고 보고, "
                                      "남는 역 처리용량으로 이 행사의 퇴장을 계획한다(가정)."} if concurrent else None),
        "simulated": True, "fallback": False,
    }
    if alt_share_max > 0 or alt_station:
        if alt_capacity_mode not in ALT_CAPACITY_MODES:
            raise ValueError(f"alt_capacity_mode 는 {ALT_CAPACITY_MODES} 중 하나여야 합니다: {alt_capacity_mode}")
        horizon = max(1, int(max_hold + egress + max_walk))
        lever = _alt_lever(secs, st, center, t_end, T, egress, net, grid,
                           ALT_SHARE_CAP if (alt_station and not alt_share_max) else alt_share_max,
                           alt_station, alt_capacity_mode, attendance, horizon, exits=(vex or {}).get("exits"))
        lever["without_lever"] = {"all_at_once_clear_min": bs["clear_min"], "waves_clear_min": ws["clear_min"],
                                  "all_at_once_queue_max": bs["queue_max"], "waves_queue_max": ws["queue_max"],
                                  "min_clear_min_at_capacity": round(min_clear, 1)}
        out["alt_station"] = lever
    return out


SCORES_FILE = "exit_waves.json"


def build() -> dict:
    """행사장별(events.json 의 각 행사) 기본 계획을 data/scores/exit_waves.json 에 캐시."""
    plans = {}
    for e in data.events():
        try:
            plans[e["id"]] = plan_exit_waves(e["venue_code"], event_id=e["id"])
        except (KeyError, ValueError) as ex:   # 역이 없는 행사장 등
            plans[e["id"]] = {"error": str(ex)}
    doc = {"built_at": geo.iso(geo.now_kst()), "plans": plans}
    d = data.scores_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / SCORES_FILE).open("w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    return {k: (v.get("reduction") if "reduction" in v else v) for k, v in plans.items()}


if __name__ == "__main__":
    r = plan_exit_waves("POI109", event_id="ev-002")
    print(json.dumps({k: r[k] for k in ("station", "all_at_once", "waves", "waves_expected_compliance", "reduction",
                                         "lp_bound", "coupon_budget_expected_won")}, ensure_ascii=False, indent=1))
    for s in r["sections"]:
        print(s["id"], s["size"], s["walk_min"], s["release_offset_min"], (s["coupon"] or {}).get("alley_name"),
              (s["coupon"] or {}).get("value_won"))
    print(json.dumps(build(), ensure_ascii=False, indent=1))
