"""E1-06. 경제적 효과 몬테카를로: 추가성(gross→net 3단계), 산업연관 파급, 비용편익(B/C·NPV), 토네이도, 손익분기.

입력(모두 이 폴더 out/ 또는 프로젝트 안 실측 파일)
  out/queue_grid.json    04: 실측 140개 행사 밤 역 대기행렬 격자 (φ, D, C, s)
  out/exit_grid.json     05: 주최 계약형 구역별 퇴장(자발형) 1회
  out/engine_runs.json   02: 엔진 실호출(이용률별 동승 성사율·절감액·주행거리)
  out/avg_ticket.json    01: 확산 거점 21~24시 외식 객단가 (OA-15572)
  out/io_multipliers.json 03: 한국은행 산업연관표 2024 연장표 유발계수
  engine.linger.eli('POI109')  ELI v2 (OA-12921 + OA-22441 9호선)
  research/evidence/out/subway_event_days_2025.csv  밤별 초과 승차(실측)
모든 매개변수와 분포·출처·구분(실측/문헌/가정)은 PARAMS 에 있다. 결과: results.json, out/mc_summary.json, figures/.
실행: python -P scripts/06_mc_cba.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

ROOT = Path(__file__).resolve().parents[1]
PROJ = ROOT.parents[2]
OUT = ROOT / "out"
sys.path.insert(0, str(PROJ / "app"))

N = 20000
SEED = 20261124
SCEN = [0.01, 0.03, 0.05, 0.10, 0.20]
DISC = 0.045
MATCH_FEE = 700        # 사업계획서 A03, 택시 플랫폼 → N차로 (이전)
BG_TAXI_PREMIUM_NOTE = "기사 할증 20%(grouping.DRIVER_PREMIUM)는 우회 시간 보상으로 보고 생산자잉여 0"

# ------------------------------------------------------------------ 입력
QG = json.loads((OUT / "queue_grid.json").read_text(encoding="utf-8"))
XG = json.loads((OUT / "exit_grid.json").read_text(encoding="utf-8"))
ER = json.loads((OUT / "engine_runs.json").read_text(encoding="utf-8"))
TK = json.loads((OUT / "avg_ticket.json").read_text(encoding="utf-8"))
IO = json.loads((OUT / "io_multipliers.json").read_text(encoding="utf-8"))
NIGHTS = pd.read_csv(PROJ / "research" / "evidence" / "out" / "subway_event_days_2025.csv")
NIGHTS = NIGHTS[NIGHTS["station"] == "종합운동장(2)·비시즌기준"].reset_index(drop=True)
EXC = NIGHTS["excess_evening"].to_numpy(float)          # 밤별 2호선 초과 승차(18~01시)

from engine import linger  # noqa: E402

# E2(문제 효과) 재보정 결과: 순응(Beta(12,4), 고베 Beta(9,12)), 실제 밀도 동승 성사율, 확장 ELI
E2 = json.loads((PROJ / "research" / "impact" / "problem" / "results.json").read_text(encoding="utf-8"))
E2_A = np.array([float(a) for a in E2["dose_response"]["main_baseball"].keys()])


def e2_q(scn, key):
    t = E2["dose_response"][scn]
    return np.array([t[f"{a:.3f}"][key] for a in E2_A])      # (len(a), 3): 중앙, p5, p95


def e2_match(scn, a, u):
    """E2 '실제 밀도' 동승 성사율(팔로워 기준) 분위수를 이용률 a 에서 보간하고 u~U(0,1)로 분포에서 뽑는다."""
    qq = e2_q(scn, "match_follow_real")
    la = np.log(E2_A)
    x = np.log(max(a, 1e-4))

    def at(col):
        if a >= E2_A[0]:
            return float(np.interp(x, la, qq[:, col]))
        slope = (qq[1, col] - qq[0, col]) / (la[1] - la[0])
        return float(max(0.2, qq[0, col] + slope * (x - la[0])))
    p50, p5, p95 = at(0), at(1), at(2)
    return np.interp(u, [0.05, 0.5, 0.95], [p5, p50, p95])

ELI = linger.eli("POI109")
ELI_2025 = linger.eli("POI109", "2025")
SHARE_L2 = ELI_2025["venue_by_station"]["종합운동장(2)"]["share"]     # 0.953 (나머지 9호선)
VENUE_EXC_2025 = {v: linger.eli(v, "2025")["venue_excess"] for v in ("POI109", "POI127", "POI106", "POI105")}
K_MEASURED = {"잠실+KSPO": 1 + VENUE_EXC_2025["POI127"] / VENUE_EXC_2025["POI109"],
              "잠실+KSPO+상암+여의도": 1 + (VENUE_EXC_2025["POI127"] + VENUE_EXC_2025["POI106"] + VENUE_EXC_2025["POI105"]) / VENUE_EXC_2025["POI109"]}

IOV = IO["values"]["음식점 및 숙박서비스"]
IO_PROD = IOV["생산유발계수"]["2024"]
IO_VA = IOV["부가가치유발계수"]["2024"]
IO_JOB = IOV["취업유발계수(명/10억원)"]["2024"]
IO_EMP = IOV["고용유발계수(명/10억원)"]["2024"]
ROUTED = TK["engine_routed"]["ev-002"]          # 엔진(same_gu, 야간 영업 골목만)이 잠실 ev-002 패키지를 보내는 골목
_W = sum(a["visit_weight"] for a in ROUTED["alleys"])
MAIN_ALLEYS = [a for a in ROUTED["alleys"] if a["visit_weight"] / _W >= 0.02]      # 방문 2% 이상(재배정 잔여 제외)
_ER_T = [r["night_ticket_won"] for r in ER["runs_5000"] if r.get("event_id") == "ev-002" and r.get("night_ticket_won")
         and r.get("adoption", 1) <= 0.2]
ENGINE_TICKET = float(np.mean(_ER_T))            # 엔진 simulate.nchalo.night_ticket_won (OA-15572 21~24시 외식 객단가, 01과 같은 정의)
DIFF = {"ticket_21_24": ENGINE_TICKET, "sales_21_24_per_day_won": sum(a["sales_21_24_per_day_won"] for a in MAIN_ALLEYS),
        "alleys": [a["name"] for a in MAIN_ALLEYS], "ticket_weighted_01": ROUTED["ticket_weighted"]}
TICKETS = [a["ticket_21_24"] for a in MAIN_ALLEYS]
ALLEY_SALES_DAY = DIFF["sales_21_24_per_day_won"]

# 대기행렬 보간기
g = QG["grid"]
AX = (np.array(g["phi"]), np.array(g["dur"]), np.array(g["cap"]), np.array(g["s"]))
PM = RegularGridInterpolator(AX, np.array(QG["person_min"]))
DEN = RegularGridInterpolator(AX, np.array(QG["dense_person_min"]["2000"]))
ARR = RegularGridInterpolator(AX, np.array(QG["arrivals"]))
S_MAX = AX[3][-1]

# 퇴장 모듈 보간기 (attendance, theta_mult, cap)
xr = pd.DataFrame(XG["rows"])
XA = np.array(sorted(xr.attendance.unique()), float)
XT = np.array(sorted(xr.theta_mult.unique()), float)
XC = np.array(sorted(xr.cap.unique()), float)


def _cube(col):
    arr = np.zeros((len(XA), len(XT), len(XC)))
    for i, a in enumerate(XA):
        for j, t in enumerate(XT):
            for k, c in enumerate(XC):
                arr[i, j, k] = xr[(xr.attendance == a) & (xr.theta_mult == t) & (xr.cap == c)][col].iloc[0]
    return RegularGridInterpolator((XA, XT, XC), arr)


X_DPM = _cube("pm_all")
X_VPM = _cube("pm_vol")
X_WTA = _cube("wta_won")
X_CPN = _cube("coupon_won")
X_DA = _cube("dense_all")
X_DV = _cube("dense_vol")

# 엔진 곡선: 회차당 구매자 수(에이전트) → 동승 성사율, 1인 절감, 주행거리
runs = pd.DataFrame([r for r in ER["runs_5000"] if "error" not in r])
runs["km_sh"] = runs.shared_km_total / runs.matched_agents
runs["km_solo"] = runs.solo_km_total_parties / runs.matched_agents
CURVES = {}
for ev, gdf in runs.groupby("event_id"):
    m = gdf.groupby("adoption")[["n_adopters", "match_rate_adopters", "ride_saving_matched_mean", "km_sh", "km_solo",
                                  "group_size_mean", "store_discount_mean", "pkg_list_mean", "station_peak_pct"]].mean()
    CURVES[ev] = m.sort_values("n_adopters")


def curve(ev, col, n):
    c = CURVES[ev]
    return np.interp(np.log(np.maximum(n, 1.0)), np.log(c["n_adopters"].to_numpy()), c[col].to_numpy())


# ------------------------------------------------------------------ 매개변수
PARAMS = {
    # name: (dist, args, label, source)
    "nights_factor": ("U", (1.00, 1.25), "실측+가정", "행사 밤 140일(OA-12921 2025, z≥3·1.5배↑). 2024년 168일, ELI 감지기 재현율 80%(공식 일정 OA-15497 대비) → 과소 가능분 최대 +25%"),
    "m_sub": ("U", (0.40, 0.60), "가정", "관객 중 종합운동장역 지하철 승차 비율(사업계획서 A24 50%). 관객 = 2호선 초과 승차 ÷ 0.953(9호선 4.7%, ELI v2) ÷ m_sub"),
    "conv": ("B", (12.0, 4.0), "가정(E2와 공유)", "구매자 중 실제로 동선을 따르는 비율. E2 주 시나리오 Beta(12,4), 평균 0.75. 고베 하한 Beta(9,12)는 민감도로 따로 보고"),
    "d": ("U", (0.05, 0.35), "실측+가정", "사중손실: 패키지 없이도 남았을 구매자. 무작위면 ELI 3.5%, 자기선택으로 더 높게"),
    "q_alley": ("U", (0.10, 0.30), "실측", "사중 체류자 중 확산 골목으로 갔을 비율. ELI 인근역 초과의 78%가 잠실새내(앵커)"),
    "phi": ("U", (0.5, 0.9), "가정(E2 제약)", "피크 1시간 행사 승차 중 퇴장 파동(D분)에 몰리는 몫. (φ, D)는 피크 15분 몫이 E2 재보정 36%(35.6~38.5%)를 넓힌 32~42% 안일 때만 채택"),
    "dur": ("U", (10.0, 30.0), "가정(E2 제약)", "퇴장 파동 지속(분). φ 와 같은 제약"),
    "cap": ("U", (247.0, 320.0), "실측+엔진", "2호선 종합운동장역 처리용량(명/분). 하한 2025 최대 시간당 승차 14,818명, 2023-06-30 18,966명(E2), 상한 = 최종 엔진 2호선 19,200명/시"),
    "vot": ("T", (9000.0, 12000.0, 15000.0), "문헌(확인 필요)", "비업무 통행 시간가치(원/인·시). KDI 예타 표준지침 수준, 엔진 12,000원과 같음"),
    "w_wait": ("U", (1.5, 2.5), "문헌", "대기 1분 = 차내 1.5~2.5분 (Wardman 2004; Abrantes & Wardman 2011)"),
    "ticket": ("T", (min(TICKETS), DIFF["ticket_21_24"], max(TICKETS)), "실측", "엔진이 보내는 송파 골목 5곳(석촌시장·석촌호수·석촌고분역·삼전역 1·4번) 21~24시 외식 건당 결제. 최빈값 = 엔진 night_ticket_won(방문 가중), 범위 = 골목별 값(OA-15572 2025Q3~2026Q2)"),
    "party": ("T", (1.6, 2.0, 2.6), "가정", "카드 1건당 인원. ticket/party ≈ 엔진 패키지 정가 22,900원과 맞는지 교차확인"),
    "delta": ("U", (0.15, 0.20), "실측(엔진)+가정", "정가 대비 가게 할인(엔진 실호출 4,630/22,876 = 20.2%, 패키지 밖 추가 주문이 있으면 더 낮음)"),
    "comm": ("U", (0.08, 0.12), "가정", "가맹 수수료 실효율(사업계획서 A01: 1년차 8%, 정상 12%)"),
    "fee": ("U", (1000.0, 2000.0), "가정", "서비스 이용료(사업계획서 A02)"),
    "kappa": ("U", (0.35, 0.50), "가정", "가게 한계비용/정가(식재료 35%, A22 + 유휴 시간대 변동 인건비·광열)"),
    "p_out": ("U", (0.13, 0.30), "실측+가정", "관객 중 서울 밖 거주. 하한 13.2% = 잠실 22~02시 출발 통행의 서울 밖 도착 비율(OA-22300)"),
    "p_songpa": ("U", (0.10, 0.30), "가정", "관객 중 송파 거주(잠실 출발 야간 통행 전체로는 50.2%, 관객은 더 넓게 분포)"),
    "lam": ("U", (0.50, 0.90), "문헌+가정", "서울 거주자 여가 지출 중 서울 안 다른 곳·다른 날 지출을 대체한 몫(Crompton 1995; HCA Additionality Guide)"),
    "lam_out": ("U", (0.00, 0.30), "가정", "서울 밖 거주자 지출 중 어차피 서울에서 썼을 몫"),
    "lam_local": ("U", (0.60, 0.95), "가정", "송파 거주자 지출 중 어차피 송파에서 썼을 몫"),
    "lam_gu": ("U", (0.05, 0.30), "가정", "송파 밖 거주자 지출 중 어차피 송파에서 썼을 몫"),
    "r_reg": ("U", (0.55, 0.85), "가정", "전국 유발계수 중 서울 안에 남는 비율(서울 지역산업연관표 미확인)"),
    "ev_w": ("U", (0.0, 1.0), "시뮬레이션", "엔진 곡선(1인 절감·주행거리) 가중: 0 = ev-001(KSPO 1.5만), 1 = ev-002(잠실 1.1만)"),
    "u_match": ("U", (0.0, 1.0), "시뮬레이션(E2 재보정)", "동승 성사율 분위 추첨: E2 '실제 밀도·팔로워 기준' 성사율의 5·50·95분위(이용률 1% 62%, 3% 74%, 10% 79%)"),
    "tau": ("U", (0.15, 0.35), "문헌", "남아서 늦게 귀가하는 사람 중 단독 택시를 탔을 비율(심야 이동 택시 26.1%, research/02a)"),
    "dh_km": ("U", (0.0, 1.0), "가정", "사전 확정 집결지 덕분에 줄어드는 빈차 접근 거리(km/그룹)"),
    "c_km": ("U", (400.0, 800.0), "가정", "택시 1km 운행 실비(기사 시간 + 연료·감가)"),
    "ef": ("U", (0.10, 0.18), "가정(확인 필요)", "택시 CO2 배출계수(kg/km, LPG·하이브리드)"),
    "scc": ("U", (30000.0, 200000.0), "문헌", "탄소 사회적 비용(원/t): K-ETS 가격 ~ 미국 EPA 2023 SCC"),
    "fixed": ("T", (1.5e8, 2.6e8, 4.0e8), "가정", "시범 1년 플랫폼 고정비(사업계획서 1년차 인건비 2.0억 + 기타 0.6억)"),
    "cac": ("T", (3500.0, 6000.0, 9000.0), "가정", "신규 이용자 1명 획득비(A16 1년차 6,000원)"),
    "freq": ("U", (1.2, 2.0), "가정", "이용자 1명당 연 구매 건수(A15 1.5건)"),
    "cs_cost": ("U", (200.0, 400.0), "가정", "건당 고객응대 비용(A09 300원) + 클라우드 100원 별도"),
    "city": ("T", (0.5e8, 1.0e8, 2.0e8), "가정", "서울시·송파구 시범사업 행정·홍보·평가 비용(연)"),
    "onboard": ("T", (2e6, 6e6, 15e6), "가정", "상인 가맹·교육 시간 비용(연)"),
    "n_x": ("T", (2.0, 5.0, 10.0), "가정", "시범 1년 주최 계약형 퇴장 분산 횟수(사업계획서 1년차 2건)"),
    "att_x": ("U", (9000.0, 18000.0), "가정", "계약 행사 관객(실내체육관 11,044석·KSPO 14,595석, data.go.kr 15119078)"),
    "theta_m": ("U", (1.0, 1.8), "가정", "쿠폰 수용 민감도 배수(1 = 고베 '500엔에 65%' 그대로, 클수록 덜 따름)"),
    "x_cost": ("T", (2e6, 5e6, 10e6), "가정", "계약 행사 1회 운영비(안내·문자·현장 인력)"),
    "k3": ("U", (1.6, 2.2), "가정", "3년차 권역 확대 배수(고척·창동 아레나 등 미측정 행사장 포함)"),
    "fix_scale_eps": ("U", (0.3, 0.7), "가정", "고정비의 규모 탄력성(3년 확산)"),
    "cac_mult": ("U", (0.7, 1.5), "가정", "3년 CAC 배수(사업계획서 6,000/5,000/3,500원 기준)"),
    "x_rollout": ("U", (0.4, 1.0), "가정", "2·3년차 주최 계약 횟수 달성률(사업계획서 15·50건 기준)"),
}


def share15(phi, dur, h=0.77):
    """퇴장 파동 모형이 함축하는 '가장 붐비는 15분'의 행사 승차 몫(피크 1시간 몫 h = 실측 중앙 0.77)."""
    return phi * h * np.minimum(15.0, dur) / dur + (1 - phi) * h / 4.0 + (1 - h) * 15.0 / 180.0


def _one(rng, dist, a, n):
    if dist == "U":
        return rng.uniform(a[0], a[1], n)
    if dist == "B":
        return rng.beta(a[0], a[1], n)
    return rng.triangular(a[0], a[1], a[2], n)


def draw(rng, n):
    P = {k: _one(rng, d, a, n) for k, (d, a, _, _) in PARAMS.items()}
    # (φ, D)는 E2 재보정 피크 15분 몫(32~42%)을 만족할 때만 채택(거절 표집)
    sh = share15(P["phi"], P["dur"])
    bad = ~((sh >= 0.32) & (sh <= 0.42))
    while bad.any():
        m = int(bad.sum())
        P["phi"][bad] = rng.uniform(0.5, 0.9, m)
        P["dur"][bad] = rng.uniform(10.0, 30.0, m)
        sh = share15(P["phi"], P["dur"])
        bad = ~((sh >= 0.32) & (sh <= 0.42))
    return P


def median_params(P):
    """표본 중앙값. φ·D 중앙값 조합이 E2 제약 밖이면 E2 중앙(φ 0.6, D 25분)으로 둔다."""
    Pm = {k: np.array([float(np.median(v))]) for k, v in P.items()}
    if not (0.32 <= share15(Pm["phi"], Pm["dur"])[0] <= 0.42):
        Pm["phi"], Pm["dur"] = np.array([0.6]), np.array([25.0])
    return Pm


# ------------------------------------------------------------------ 모형
def package_year(P, a, k_base=1.0, fixed=None, cac=None, freq=None, scn="main_baseball"):
    """한 해, 이용률 a. 반환: 항목별 배열(원/년 등). k_base = 잠실 대비 행사 규모 배수."""
    n = len(P["d"])
    nf = P["nights_factor"] * k_base
    att_night = EXC[None, :] / SHARE_L2 / P["m_sub"][:, None]            # (n, 140)
    buyers_night = a * att_night
    buyers = buyers_night.sum(1) * nf
    conv_n = buyers * P["conv"]
    ind = conv_n * (1 - P["d"])
    dw = conv_n * P["d"]
    S = P["ticket"] / P["party"]
    price = S * (1 - P["delta"])
    disc = P["delta"] * S
    # 역 대기
    s = np.minimum(a * P["conv"] * (1 - P["d"]), S_MAX)
    pts0 = np.stack([P["phi"], P["dur"], P["cap"], np.zeros(n)], 1)
    pts1 = np.stack([P["phi"], P["dur"], P["cap"], s], 1)
    pm0, pm1 = PM(pts0), PM(pts1)
    arr0 = ARR(pts0)
    v_min = P["vot"] / 60 * P["w_wait"]
    dpm = (pm0 - pm1) * nf
    own = s * EXC.sum() * (pm0 / arr0) * nf       # 빠진 사람 자신의 대기(평균 대기 × 인원)
    q_ext = (dpm - own) * v_min
    q_own_half = 0.5 * own * v_min
    den0, den1 = DEN(pts0) * nf, DEN(pts1) * nf
    # 동승 (밤별 밀도)
    w = P["ev_w"][:, None]
    mr = np.repeat(e2_match(scn, a, P["u_match"])[:, None], buyers_night.shape[1], axis=1)   # E2 재보정 성사율
    dp = (1 - w) * curve("ev-001", "ride_saving_matched_mean", buyers_night) + w * curve("ev-002", "ride_saving_matched_mean", buyers_night)
    ksh = (1 - w) * curve("ev-001", "km_sh", buyers_night) + w * curve("ev-002", "km_sh", buyers_night)
    kso = (1 - w) * curve("ev-001", "km_solo", buyers_night) + w * curve("ev-002", "km_solo", buyers_night)
    gsz = (1 - w) * curve("ev-001", "group_size_mean", buyers_night) + w * curve("ev-002", "group_size_mean", buyers_night)
    convn_night = buyers_night * P["conv"][:, None]
    matched = (convn_night * mr).sum(1) * nf
    cs_ride = (convn_night * mr * dp).sum(1) * nf * (P["tau"] + 0.5 * (1 - P["tau"]))
    vkt_sh = (convn_night * mr * ksh).sum(1) * nf
    vkt_cf = (convn_night * mr * kso).sum(1) * nf * P["tau"]
    dh = (convn_night * mr / gsz).sum(1) * nf * P["dh_km"]
    dvkt = vkt_sh - vkt_cf - dh
    env = -dvkt * P["ef"] * P["scc"] / 1000.0
    dh_val = dh * P["c_km"]
    # 골목 소비 (사회적 가치: 신규 소비 순가치 − 다른 가게 잠식)
    net_alley_price = np.maximum(0.0, disc - P["fee"])
    wtp_ind = price + P["fee"] + 0.5 * net_alley_price
    b_newcons = ind * (wtp_ind - P["kappa"] * S)
    lam_seoul = (1 - P["p_out"]) * P["lam"] + P["p_out"] * P["lam_out"]
    b_displace = -ind * lam_seoul * price * (1 - P["kappa"])
    # 이전(transfer) 장부
    cs_alley = dw * (disc - P["fee"]) + ind * 0.5 * net_alley_price
    ps_pkg = ind * (price * (1 - P["comm"]) - P["kappa"] * S) - dw * (S - price * (1 - P["comm"]))
    plat_rev = conv_n * (P["comm"] * price + P["fee"]) + matched * MATCH_FEE
    # 비용
    fixed = P["fixed"] if fixed is None else fixed
    cac = P["cac"] if cac is None else cac
    freq = P["freq"] if freq is None else freq
    gmv = buyers * (price + P["fee"])
    c_plat_var = 0.025 * gmv + buyers * (P["cs_cost"] + 100.0)
    c_mkt = cac * buyers / freq
    c_plat = fixed + c_plat_var + c_mkt
    c_city = P["city"] + P["onboard"]
    benefits = q_ext + q_own_half + cs_ride + b_newcons + b_displace + dh_val + env
    costs = c_plat + c_city
    # 이해관계자 장부(합 = 순편익 확인용)
    ledger = {"이용자(소비자잉여)": cs_alley + cs_ride + q_own_half, "다른 역 이용객(대기 외부편익)": q_ext,
              "확산 거점 가게(생산자잉여)": ps_pkg, "서울 다른 가게(매출 잠식)": b_displace,
              "N차로 플랫폼(매출−비용)": plat_rev - c_plat, "택시 플랫폼(매칭 수수료 지급)": -matched * MATCH_FEE,
              "택시 기사(빈차 감소)": dh_val, "서울시·송파구·상인(행정·가맹 비용)": -c_city, "환경(CO2)": env}
    gross = conv_n * price
    out = dict(buyers=buyers, conv=conv_n, ind=ind, dw=dw, S=S, price=price, s=s,
               pm0=pm0 * nf, dpm=dpm, own=own, den0=den0, dden=den0 - den1,
               q_ext=q_ext, q_own_half=q_own_half, cs_alley=cs_alley, cs_ride=cs_ride, matched=matched,
               match_rate=np.where(conv_n > 0, matched / np.maximum(conv_n, 1e-9), 0), dvkt=dvkt, env=env, dh_val=dh_val,
               b_newcons=b_newcons, b_displace=b_displace, ps_pkg=ps_pkg, plat_rev=plat_rev, c_plat=c_plat, c_mkt=c_mkt,
               c_plat_var=c_plat_var, c_fixed=fixed + 0 * buyers, c_city=c_city, benefits=benefits, costs=costs,
               npv_flow=benefits - costs, gross=gross,
               alley_net=gross * (1 - P["d"] * P["q_alley"]),
               gu_net=gross * (1 - P["d"]) * ((1 - P["p_songpa"]) * (1 - P["lam_gu"]) + P["p_songpa"] * (1 - P["lam_local"])),
               seoul_net=gross * (1 - P["d"]) * (P["p_out"] * (1 - P["lam_out"]) + (1 - P["p_out"]) * (1 - P["lam"])),
               ledger=ledger, transfers={"가게 할인(가게→이용자)": conv_n * disc, "가맹 수수료(가게→플랫폼)": conv_n * P["comm"] * price,
                                         "서비스 이용료(이용자→플랫폼)": conv_n * P["fee"],
                                         "매칭 수수료(택시 플랫폼→N차로)": matched * MATCH_FEE})
    out["io_prod"] = out["seoul_net"] * IO_PROD * P["r_reg"]
    out["io_va"] = out["seoul_net"] * IO_VA * P["r_reg"]
    out["io_jobs"] = out["seoul_net"] / 1e9 * IO_JOB * P["r_reg"]
    out["io_naive_prod"] = gross * IO_PROD
    out["io_naive_jobs"] = gross / 1e9 * IO_JOB
    out["eli_delta"] = a * P["conv"] * (1 - P["d"])          # 체류율(서비스 로그 기준) 상승. 역 승차 ELI 아님
    out["alley_uplift_annual"] = out["alley_net"] / (ALLEY_SALES_DAY * 365)
    out["alley_uplift_event_night"] = out["alley_net"] / (len(EXC) * nf) / ALLEY_SALES_DAY   # 시범(k=1)에서만 의미
    return out


def exit_module(P, n_events=None):
    n_ev = P["n_x"] if n_events is None else n_events
    pts = np.stack([P["att_x"], P["theta_m"], P["cap"]], 1)
    v_min = P["vot"] / 60 * P["w_wait"]
    dpm = X_DPM(pts) - X_VPM(pts)
    gain = dpm * v_min - X_WTA(pts)
    per = {"dpm": dpm, "time_value": dpm * v_min, "wta": X_WTA(pts), "coupon": X_CPN(pts),
           "dense_cut_share": 1 - X_DV(pts) / np.maximum(X_DA(pts), 1), "net_per_event": gain - P["x_cost"]}
    return {"benefit": gain * n_ev, "cost": P["x_cost"] * n_ev, "per_event": per}


def pv(flows):
    return sum(f / (1 + DISC) ** (t + 0.5) for t, f in enumerate(flows))


def rollout_k(P, a):
    return rollout(P, a, scn="kobe_baseball")


def rollout(P, a, scn="main_baseball"):
    ramp = [0.5, 0.8, 1.0]
    kb = [1.0, K_MEASURED["잠실+KSPO+상암+여의도"], P["k3"]]
    F_bp = [2.6e8, 6.8e8, 12.0e8]
    share = [0.50, 0.42, 0.35]
    N_bp = [15000.0, 63000.0, 175000.0]
    cac0 = [6000.0, 5000.0, 3500.0]
    fq = [1.5, 1.8, 2.0]
    xs = [P["n_x"], 15 * P["x_rollout"], 50 * P["x_rollout"]]
    B, C, Bx, Cx, pk = [], [], [], [], []
    prev_active = 0.0
    for t in range(3):
        # 1차 계산으로 판매량을 얻어 고정비 규모를 정한다
        tmp = package_year(P, a * ramp[t], k_base=kb[t], scn=scn)
        Nt = tmp["buyers"]
        fixed = F_bp[t] * share[t] * np.maximum(0.5, Nt / N_bp[t]) ** P["fix_scale_eps"]
        active = Nt / (fq[t] * P["freq"] / 1.5)
        new = np.maximum(0.0, active - 0.4 * prev_active)
        prev_active = active
        cac_tot = cac0[t] * P["cac_mult"] * new
        y = package_year(P, a * ramp[t], k_base=kb[t], fixed=fixed, cac=np.zeros_like(Nt), freq=np.ones_like(Nt), scn=scn)
        B.append(y["benefits"])
        C.append(y["costs"] - y["c_mkt"] + cac_tot)
        x = exit_module(P, xs[t])
        Bx.append(x["benefit"])
        Cx.append(x["cost"])
        pk.append(Nt)
    return {"pv_b": pv(B), "pv_c": pv(C), "pv_bx": pv(Bx), "pv_cx": pv(Cx), "packages": pk}


# ------------------------------------------------------------------ 요약 도구
def q(x, ps=(5, 50, 95)):
    x = np.asarray(x, float)
    return [float(np.percentile(x, p)) for p in ps]


def main():
    rng = np.random.default_rng(SEED)
    P = draw(rng, N)
    rng_k = np.random.default_rng(SEED + 1)
    res = {"meta": {"n_draws": N, "seed": SEED, "discount_rate": DISC, "scenarios": SCEN,
                    "eli_v2": {"eli": ELI["eli"], "ci": ELI["ci"], "v1": ELI["v1"]["eli"], "n_nights": ELI["n_nights"]},
                    "eli_2025": {"eli": ELI_2025["eli"], "ci": ELI_2025["ci"]}, "share_line2": SHARE_L2,
                    "k_measured": K_MEASURED, "venue_excess_2025": VENUE_EXC_2025, "alley_basis": DIFF,
                    "io_2024": {"prod": IO_PROD, "va": IO_VA, "jobs_per_bn": IO_JOB, "emp_per_bn": IO_EMP},
                    "engine_runs_window": [ER["started"], ER["finished"]], "nights": int(len(EXC)), "excess_sum": float(EXC.sum()),
                    "notes": [BG_TAXI_PREMIUM_NOTE,
                              "혼잡·대기 효과 크기는 E2(research/impact/problem/results.json) 재보정에 맞췄다: 순응 Beta(12,4), 피크 15분 몫 32~42%, 처리용량 247~320명/분(상한 = 엔진 2호선 19,200명/시), 동승 성사율은 E2 v2 실제 밀도 값(main_baseball)"],
                    "e2_source": "research/impact/problem/results.json (E2 v2, 15:45, engine " + str(E2.get("engine_commit")) + ", 시나리오 main_baseball / kobe_baseball)"},
           "params": {k: {"dist": v[0], "args": v[1], "label": v[2], "source": v[3]} for k, v in PARAMS.items()},
           "scenarios": {}}
    X = exit_module(P)
    res["exit_module_pilot"] = {k: q(v) for k, v in X["per_event"].items()}
    res["exit_module_pilot"]["benefit_year"] = q(X["benefit"])
    res["exit_module_pilot"]["cost_year"] = q(X["cost"])
    pv1 = 1 / (1 + DISC) ** 0.5
    for a in SCEN:
        y = package_year(P, a)
        R = rollout(P, a)
        bc = y["benefits"] / y["costs"]
        bcx = (y["benefits"] + X["benefit"]) / (y["costs"] + X["cost"])
        npv = (y["benefits"] - y["costs"]) * pv1
        npvx = (y["benefits"] + X["benefit"] - y["costs"] - X["cost"]) * pv1
        led_sum = sum(y["ledger"].values())
        assert np.allclose(led_sum, y["benefits"] - y["costs"], rtol=1e-6, atol=1.0), "이해관계자 장부 합 ≠ 순편익"
        sc = {
            "packages": q(y["buyers"]), "converted": q(y["conv"]), "induced_stayers": q(y["ind"]),
            "eli_delta_pp": q(100 * y["eli_delta"]), "eli_with_pct": q(100 * (ELI["eli"] + y["eli_delta"])),
            "queue_shift_share": q(y["s"]), "queue_person_hours_base": q(y["pm0"] / 60), "queue_person_hours_saved": q(y["dpm"] / 60),
            "queue_cut_pct": q(100 * y["dpm"] / y["pm0"]), "dense_cut_pct": q(100 * y["dden"] / np.maximum(y["den0"], 1)),
            "dense_person_hours_saved": q(y["dden"] / 60),
            "match_rate_adopters": q(y["match_rate"]), "dvkt_km": q(y["dvkt"]), "dco2_t": q(y["dvkt"] * P["ef"] / 1000),
            "spend_gross": q(y["gross"]), "spend_alley_net": q(y["alley_net"]), "spend_gu_net": q(y["gu_net"]),
            "spend_seoul_net": q(y["seoul_net"]), "seoul_net_share_of_gross": q(y["seoul_net"] / np.maximum(y["gross"], 1)),
            "alley_uplift_annual_pct": q(100 * y["alley_uplift_annual"]), "alley_uplift_event_night_pct": q(100 * y["alley_uplift_event_night"]),
            "io_prod": q(y["io_prod"]), "io_va": q(y["io_va"]), "io_jobs": q(y["io_jobs"]),
            "io_naive_prod": q(y["io_naive_prod"]), "io_naive_jobs": q(y["io_naive_jobs"]),
            "b_queue_ext": q(y["q_ext"]), "b_queue_own_half": q(y["q_own_half"]), "b_cs_ride": q(y["cs_ride"]),
            "b_new_consumption": q(y["b_newcons"]), "b_displacement": q(y["b_displace"]), "b_deadhead": q(y["dh_val"]), "b_env": q(y["env"]),
            "benefits": q(y["benefits"]), "c_platform": q(y["c_plat"]), "c_platform_fixed": q(y["c_fixed"]), "c_marketing": q(y["c_mkt"]),
            "c_platform_var": q(y["c_plat_var"]), "c_city_merchant": q(y["c_city"]), "costs": q(y["costs"]),
            "pilot_npv": q(npv), "pilot_bc": q(bc), "pilot_p_bc_gt1": float((bc > 1).mean()),
            "pilot_npv_with_exit": q(npvx), "pilot_bc_with_exit": q(bcx), "pilot_p_bc_gt1_with_exit": float((bcx > 1).mean()),
            "ledger": {k: q(v) for k, v in y["ledger"].items()}, "transfers": {k: q(v) for k, v in y["transfers"].items()},
            "rollout_pv_benefit": q(R["pv_b"]), "rollout_pv_cost": q(R["pv_c"]), "rollout_npv": q(R["pv_b"] - R["pv_c"]),
            "rollout_bc": q(R["pv_b"] / R["pv_c"]), "rollout_p_bc_gt1": float((R["pv_b"] / R["pv_c"] > 1).mean()),
            "rollout_npv_with_exit": q(R["pv_b"] + R["pv_bx"] - R["pv_c"] - R["pv_cx"]),
            "rollout_bc_with_exit": q((R["pv_b"] + R["pv_bx"]) / (R["pv_c"] + R["pv_cx"])),
            "rollout_packages_by_year": [q(x) for x in R["packages"]],
            "per_package_benefit": q(y["benefits"] / y["buyers"]), "per_package_cost": q(y["costs"] / y["buyers"]),
            "eli_target6_adoption_needed": q((0.06 - ELI["eli"]) / (P["conv"] * (1 - P["d"]))),
            "e2_eli_v2_pp": E2["dose_response"]["main_baseball"].get(f"{a:.3f}", {}).get("d_eli_v2_pp"),
            "e2_red_total": E2["dose_response"]["main_baseball"].get(f"{a:.3f}", {}).get("red_total"),
            "e2_red_peak15": E2["dose_response"]["main_baseball"].get(f"{a:.3f}", {}).get("red_peak15"),
        }
        # 고베 하한 민감도: 순응 Beta(9,12), E2 고베 성사율
        PK = dict(P)
        PK["conv"] = rng_k.beta(9.0, 12.0, N)
        yk = package_year(PK, a, scn="kobe_baseball")
        RK = rollout_k(PK, a)
        sc["kobe_pilot_bc"] = q(yk["benefits"] / yk["costs"])
        sc["kobe_pilot_bc_with_exit"] = q((yk["benefits"] + X["benefit"]) / (yk["costs"] + X["cost"]))
        sc["kobe_rollout_bc"] = q(RK["pv_b"] / RK["pv_c"])
        sc["kobe_rollout_bc_with_exit"] = q((RK["pv_b"] + RK["pv_bx"]) / (RK["pv_c"] + RK["pv_cx"]))
        sc["kobe_queue_cut_pct"] = q(100 * yk["dpm"] / yk["pm0"])
        res["scenarios"][f"{a:.2f}"] = sc
        print(f"a={a:.0%}: pkg {sc['packages'][1]:,.0f}  B/C {sc['pilot_bc'][1]:.2f} [{sc['pilot_bc'][0]:.2f},{sc['pilot_bc'][2]:.2f}]"
              f"  +exit {sc['pilot_bc_with_exit'][1]:.2f}  NPV {sc['pilot_npv'][1]/1e8:.2f}억  Seoul net {sc['spend_seoul_net'][1]/1e8:.2f}억"
              f"  roll B/C {sc['rollout_bc'][1]:.2f} +exit {sc['rollout_bc_with_exit'][1]:.2f}", flush=True)
    # ---------------- 손익분기 이용률·전환율
    a_grid = np.geomspace(0.002, 0.5, 48)
    bc_grid = np.zeros((len(a_grid), N))
    bcx_grid = np.zeros((len(a_grid), N))
    for i, a in enumerate(a_grid):
        y = package_year(P, a)
        bc_grid[i] = y["benefits"] / y["costs"]
        bcx_grid[i] = (y["benefits"] + X["benefit"]) / (y["costs"] + X["cost"])

    def first_cross(G):
        ok = G >= 1.0
        idx = np.where(ok.any(0), ok.argmax(0), -1)
        val = np.where(idx >= 0, a_grid[np.maximum(idx, 0)], np.nan)
        return val

    be = first_cross(bc_grid)
    bex = first_cross(bcx_grid)
    res["break_even_adoption"] = {
        "package_only": {"pct": [float(np.nanpercentile(be, p)) for p in (5, 50, 95)], "share_never_by_50pct": float(np.isnan(be).mean()),
                         "share_below_5pct": float((be <= 0.05).mean())},
        "with_exit_module": {"pct": [float(np.nanpercentile(bex, p)) for p in (5, 50, 95)], "share_never_by_50pct": float(np.isnan(bex).mean()),
                             "share_already_at_0_2pct": float((bcx_grid[0] >= 1).mean())},
        "curve": {"a": a_grid.tolist(), "bc_p5": np.percentile(bc_grid, 5, 1).tolist(), "bc_p50": np.percentile(bc_grid, 50, 1).tolist(),
                  "bc_p95": np.percentile(bc_grid, 95, 1).tolist(), "bcx_p5": np.percentile(bcx_grid, 5, 1).tolist(),
                  "bcx_p50": np.percentile(bcx_grid, 50, 1).tolist(), "bcx_p95": np.percentile(bcx_grid, 95, 1).tolist()},
    }
    conv_grid = np.linspace(0.05, 1.0, 39)
    bec = {}
    for a in SCEN:
        G = np.zeros((len(conv_grid), N))
        for i, cv in enumerate(conv_grid):
            P2 = dict(P)
            P2["conv"] = np.full(N, cv)
            y = package_year(P2, a)
            G[i] = y["benefits"] / y["costs"]
        ok = G >= 1.0
        idx = np.where(ok.any(0), ok.argmax(0), -1)
        val = np.where(idx >= 0, conv_grid[np.maximum(idx, 0)], np.nan)
        bec[f"{a:.2f}"] = {"pct": [float(np.nanpercentile(val, p)) if np.isfinite(val).any() else None for p in (5, 50, 95)],
                           "share_never": float(np.isnan(val).mean())}
    res["break_even_conversion"] = bec
    # ---------------- 토네이도 (a = 3%, 시범 1년 순편익, 패키지만 / 퇴장 모듈 포함)
    Pm = median_params(P)
    tor = {}
    for key, fn in (("package_a3", lambda Q: (package_year(Q, 0.03)["npv_flow"]) * pv1),
                    ("with_exit_a3", lambda Q: (package_year(Q, 0.03)["npv_flow"] + exit_module(Q)["benefit"] - exit_module(Q)["cost"]) * pv1)):
        base = float(fn(Pm)[0])
        rows = []
        for k in PARAMS:
            lo, hi = np.percentile(P[k], 10), np.percentile(P[k], 90)
            Ql, Qh = dict(Pm), dict(Pm)
            Ql[k], Qh[k] = np.array([lo]), np.array([hi])
            vl, vh = float(fn(Ql)[0]), float(fn(Qh)[0])
            rows.append({"param": k, "p10": float(lo), "p90": float(hi), "npv_at_p10": vl, "npv_at_p90": vh, "swing": abs(vh - vl),
                         "label": PARAMS[k][2], "source": PARAMS[k][3]})
        rows.sort(key=lambda r: -r["swing"])
        # 스피어만 순위상관(전체 MC)
        tor[key] = {"base_npv_median_params": base, "rows": rows[:12]}
    yv = package_year(P, 0.03)["npv_flow"]
    from scipy.stats import spearmanr
    tor["spearman_package_a3"] = sorted(({"param": k, "rho": float(spearmanr(P[k], yv)[0])} for k in PARAMS),
                                        key=lambda r: -abs(r["rho"]))[:12]
    res["tornado"] = tor
    # 그림용 원자료
    (OUT / "mc_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res["break_even_adoption"]["package_only"], ensure_ascii=False),
          json.dumps(res["break_even_adoption"]["with_exit_module"], ensure_ascii=False))
    print(json.dumps(bec, ensure_ascii=False))
    for r in tor["package_a3"]["rows"][:10]:
        print(r["param"], round(r["npv_at_p10"] / 1e6), round(r["npv_at_p90"] / 1e6))


if __name__ == "__main__":
    main()
