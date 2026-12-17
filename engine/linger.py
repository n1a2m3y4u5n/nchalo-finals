"""O1·O2 (에이전트 G): 체류 전환 지수 ELI + 무(無)일정 행사 감지·예측.

ELI (Event Linger Index), 우리가 정의한 지표
    행사일 밤 ELI = Σ(인근 역 23~01시 초과 승차) ÷ Σ(행사장 역 21~23시 초과 승차)
    초과 = 실측 − 기준선. 기준선은 같은 요일(공휴일은 일요일로 묶음) × 월 곱셈형 계절성
    (log1p 척도 Tukey median polish)으로, 행사로 감지된 밤을 빼고 적합한다.
    잠실종합운동장(종합운동장역)은 야구 시즌(3~10월) 화~일 밤 대부분이 경기라 그 밤을 기준선에서
    뺀다(F의 비시즌 기준선을 일반화: 요일 효과는 비시즌, 월 효과는 월요일=KBO 휴식일에서 식별).
    한 밤의 비율이 아니라 여러 밤의 합의 비율(ratio of sums)이고, 신뢰구간은 부트스트랩
    (행사 밤 Poisson 가중 × 기준선 밤 재표집 후 기준선 재적합).

행사 감지 (달력 없이)
    역·밤별 21~23시 승차의 log1p → 위 기준선 → 강건 z = 잔차 ÷ max(1.4826·MAD_요일, 0.10)
    → 2성분 혼합(N(0,1) 평상 + z>0 로그정규 행사)을 EM으로 적합한 사후확률 p_event.
    p_event ≥ 0.5 이면 행사 밤으로 표시. 행사장 단위 판정은 대표 역(primary) 기준.

행사 예측
    행사장·날짜별 특징(요일, 공휴일·전날, 시즌, 행사장×주말·시즌, 작년 같은 달·요일 감지율,
    작년 같은 주 감지 등)으로 로지스틱 회귀. 2024 학습 → 2025 검증(지표는 model_card()).
    계수는 data/linger.json 에 있고 여기서는 순수 파이썬으로 계산한다(서버에 sklearn 불필요).

서버용 함수 (SPEC-v2 O1·O2): eli, eli_table, detected_events, event_probability, model_card
    (+ 편의: venues, venue_report).
파이프라인·테스트용 알고리즘 함수: day_groups, median_polish, fit_baseline, event_posterior, detect,
    venue_night_analysis, pooled_eli, features_for, logit_predict.
자료: OA-12921(서울교통공사 역별 일별 시간대별 승하차, 1~8호선), OA-22441(9호선 2·3단계 역별 일별 시간대별 승하차,
    v2에서 추가: 종합운동장·한성백제·올림픽공원 9호선), OA-12252(월별, 9호선 1단계·신림선 보정: 여의도·샛강).
ELI v2 = 같은 행사 밤 × 9호선을 더한 역 집합. v1 값은 data/linger.json 의 eli_v1·comparison 에 같이 둔다.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Iterable

import numpy as np

from . import data as _data

DATA_NAME = "linger"
MODEL_ID = "linger-eli-v2"
DATA_SOURCES = ["OA-12921", "OA-22441", "OA-12252"]

WD_KO = ["월", "화", "수", "목", "금", "토", "일"]
WD_EN = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

Z_EXCL = 3.0          # 기준선 적합에서 빼는 z (양쪽: z ≥ 3, z ≤ −4)
Z_EXCL_LOW = -4.0
SIGMA_FLOOR = 0.10    # log1p 척도 최소 산포(≈10%). 큰 역의 작은 흔들림을 행사로 보지 않게 한다
P_FLAG = 0.5          # 행사 밤 판정 사후확률 임계값
SIGMA_CAP = 3.0       # 요일별 σ 상한 = 3 × 요일 σ 중앙값

# 한국 공휴일(기준선에서 일요일로 묶고, 예측 특징으로 쓴다). 2024·2025는 F(research/evidence/scripts/common.py)와 같다.
# 2026·2027은 알려진 음력·대체공휴일 규칙으로 넣은 값(가정, 발표 후 확인).
HOLIDAYS: dict[int, list[str]] = {
    2023: ["2023-01-01", "2023-01-21", "2023-01-22", "2023-01-23", "2023-01-24", "2023-03-01", "2023-05-05",
           "2023-05-27", "2023-05-29", "2023-06-06", "2023-08-15", "2023-09-28", "2023-09-29", "2023-09-30",
           "2023-10-02", "2023-10-03", "2023-10-09", "2023-12-25"],
    2024: ["2024-01-01", "2024-02-09", "2024-02-10", "2024-02-11", "2024-02-12",
           "2024-03-01", "2024-04-10", "2024-05-05", "2024-05-06", "2024-05-15",
           "2024-06-06", "2024-08-15", "2024-09-16", "2024-09-17", "2024-09-18",
           "2024-10-01", "2024-10-03", "2024-10-09", "2024-12-25"],
    2025: ["2025-01-01", "2025-01-27", "2025-01-28", "2025-01-29", "2025-01-30",
           "2025-03-01", "2025-03-03", "2025-05-05", "2025-05-06", "2025-06-03",
           "2025-06-06", "2025-08-15", "2025-10-03", "2025-10-05", "2025-10-06",
           "2025-10-07", "2025-10-08", "2025-10-09", "2025-12-25"],
    2026: ["2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18", "2026-03-01", "2026-03-02", "2026-05-05",
           "2026-05-24", "2026-05-25", "2026-06-03", "2026-06-06", "2026-08-15", "2026-08-17", "2026-09-24",
           "2026-09-25", "2026-09-26", "2026-10-03", "2026-10-05", "2026-10-09", "2026-12-25"],
    2027: ["2027-01-01", "2027-02-05", "2027-02-06", "2027-02-07", "2027-02-08", "2027-03-01", "2027-05-05",
           "2027-05-13", "2027-06-06", "2027-08-15", "2027-08-16", "2027-09-14", "2027-09-15", "2027-09-16",
           "2027-10-03", "2027-10-04", "2027-10-09", "2027-10-11", "2027-12-25", "2027-12-27"],
}
HOLIDAYS_ASSUMED_YEARS = [2026, 2027]

# 행사장 정의. 역 이름은 OA-12921 표기 그대로 (호선, 역명), 9호선은 OA-22441 역사명 ("9호선", 역명).
# label = "역명(호선번호)".
# ELI v2 (2026-11-24): 9호선 2·3단계(언주~중앙보훈병원) 일별 시간대별 승하차(OA-22441)로 v1의 누락 역을 직접 센다.
#   잠실종합운동장 = 종합운동장(2) + 종합운동장(9), 올림픽공원 = 올림픽공원(5)·몽촌토성(8) + 올림픽공원(9)·한성백제(9).
#   여의도(9)·샛강(9)은 9호선 1단계(서울시메트로9호선㈜ 운영)라 OA-22441에 없다 → 여의도한강공원은 v1처럼 OA-12252 보정만.
#   행사 밤 감지는 v1과 같은 대표 역(primary)으로 한다 → v1·v2는 같은 밤, 다른 역 집합(변화 = 역 범위 효과만).
# v1_*: v1 역 집합(비교용). line9_neighbours: 민감도 분석용 9호선 인근 역(헤드라인에는 넣지 않음, 송리단길·석촌호수 쪽).
VENUES: list[dict] = [
    {"code": "POI109", "slug": "jamsil-sports", "name": "잠실종합운동장", "name_en": "Jamsil Sports Complex",
     "area": "jamsil",
     "venue_stations": [("2호선", "종합운동장"), ("9호선", "종합운동장")], "primary": ("2호선", "종합운동장"),
     "neighbours": [("2호선", "잠실새내"), ("2호선", "잠실(송파구청)"), ("8호선", "잠실(송파구청)")],
     "missing": [],
     "v1_venue_stations": [("2호선", "종합운동장")], "v1_missing": ["종합운동장(9호선)"],
     "line9_neighbours": [("9호선", "석촌"), ("9호선", "송파나루")],
     # eli_ext: 엔진(router)이 잠실 구매자를 보내는 확산 골목(삼성역·봉은사역·포스코사거리) 쪽 역을 인근 역에 더한 변형
     # (research/impact/E2_problem_effect.md §2-3). 헤드라인 v2 값은 바꾸지 않는다.
     "ext_neighbours": [("2호선", "삼성(무역센터)"), ("9호선", "봉은사")],
     # KBO 정규시즌·시범경기: 화~일 밤 대부분이 경기 → 기준선 적합에서 뺀다 (월요일 = 휴식일은 남긴다)
     "season_exclude": {"months": [3, 4, 5, 6, 7, 8, 9, 10], "weekdays": [1, 2, 3, 4, 5, 6]},
     "aliases": ["잠실종합운동장", "종합운동장", "잠실야구장", "jamsil", "jamsil-sports"]},
    {"code": "POI106", "slug": "worldcup", "name": "서울월드컵경기장", "name_en": "Seoul World Cup Stadium",
     "area": "mapo",
     "venue_stations": [("6호선", "월드컵경기장(성산)")], "primary": ("6호선", "월드컵경기장(성산)"),
     "neighbours": [("2호선", "합정"), ("6호선", "합정"), ("6호선", "마포구청"), ("6호선", "망원")],
     "missing": [],
     "v1_venue_stations": [("6호선", "월드컵경기장(성산)")], "v1_missing": [],
     "line9_neighbours": [],
     "season_exclude": None,
     "aliases": ["서울월드컵경기장", "월드컵경기장", "월드컵공원", "상암", "worldcup"]},
    {"code": "POI127", "slug": "olympic-park", "name": "올림픽공원(KSPO돔)", "name_en": "Olympic Park (KSPO Dome)",
     "area": "jamsil",
     "venue_stations": [("5호선", "올림픽공원(한국체대)"), ("8호선", "몽촌토성(평화의문)"),
                        ("9호선", "올림픽공원"), ("9호선", "한성백제")],
     "primary": ("5호선", "올림픽공원(한국체대)"),
     "neighbours": [("5호선", "방이"), ("5호선", "오금"), ("3호선", "오금")],
     "missing": [],
     "v1_venue_stations": [("5호선", "올림픽공원(한국체대)"), ("8호선", "몽촌토성(평화의문)")],
     "v1_missing": ["올림픽공원(9호선)", "한성백제(9호선)"],
     "line9_neighbours": [("9호선", "송파나루"), ("9호선", "둔촌오륜")],
     "season_exclude": None,
     "aliases": ["올림픽공원", "KSPO돔", "kspo", "olympic-park"]},
    {"code": "POI105", "slug": "yeouido-park", "name": "여의도한강공원", "name_en": "Yeouido Hangang Park",
     "area": "yeouido",
     "venue_stations": [("5호선", "여의나루"), ("5호선", "여의도")], "primary": ("5호선", "여의나루"),
     "neighbours": [("2호선", "영등포구청"), ("5호선", "영등포구청")],
     "missing": ["여의도(9호선)", "샛강(9호선·신림선)"],
     "v1_venue_stations": [("5호선", "여의나루"), ("5호선", "여의도")],
     "v1_missing": ["여의도(9호선)", "샛강(9호선·신림선)"],
     "line9_neighbours": [],
     "missing_note": "9호선 1단계(개화~신논현)는 서울시메트로9호선㈜ 운영이라 OA-22441(2·3단계)에 없다. OA-12252 월별로 보정",
     "season_exclude": None,
     "aliases": ["여의도한강공원", "여의도", "여의나루", "불꽃축제", "yeouido", "yeouido-park"]},
]
ELI_VERSION = 2


def station_sets(v: dict, version: int = ELI_VERSION, line9_neighbours: bool = False,
                 ext: bool = False) -> tuple[list, list]:
    """(행사장 역, 인근 역) (호선, 역명) 목록. version=1 이면 v1(OA-12921만) 역 집합.

    line9_neighbours: 민감도용 9호선 인근 역 추가. ext: eli_ext(엔진 확산 골목 쪽 역, 잠실 = 삼성(2)·봉은사(9)) 추가.
    """
    venue = list(v["v1_venue_stations"] if version == 1 else v["venue_stations"])
    nb = list(v["neighbours"]) + (list(v.get("line9_neighbours") or []) if line9_neighbours else [])
    if ext:
        nb += [s for s in v.get("ext_neighbours") or [] if s not in nb]
    return venue, nb


# ============================================================ 귀가 승차 비율 RR (시범 평가 주 지표, E2 §4-1)
# RR_밤 = 행사장 역 18~25시 승차 ÷ 같은 역 15~21시 하차 (같은 영업일). 도착(하차)으로 관객 규모를 정규화하므로
# 행사 밤마다 다른 관중 수의 영향이 작고, 패키지 구매자가 역을 덜 쓰면(골목 체류 후 다른 역·택시) RR이 내려간다.
RR_BOARD_HOURS = "18~25시 승차(18·19·20·21·22·23시대 + 24시 이후)"
RR_ALIGHT_HOURS = "15~21시 하차(15·16·17·18·19·20시대)"
Z_POWER = 1.959964 + 0.841621          # 양측 α 0.05, 검정력 80%


def return_boarding_ratio(board_18_25, alight_15_21, min_alight: float = 50.0) -> np.ndarray:
    """밤별 RR. 하차가 min_alight 미만인 밤(자료 결측·운휴)은 nan."""
    b = np.asarray(board_18_25, float)
    a = np.asarray(alight_15_21, float)
    return np.where(a >= min_alight, b / np.where(a > 0, a, 1.0), np.nan)


def rr_stats(rr, mask=None, effect: float = -0.05) -> dict:
    """RR 밤들의 분포와 밤 사이 변동(log 척도). nights_per_arm = 처치·대조 각 군에 필요한 밤 수(log RR 의
    표준편차 σ, 목표 효과 log(1+effect), 양측 α 0.05·검정력 80%: 2·(z_α/2+z_β)²·σ²/δ²)."""
    x = np.asarray(rr, float)
    if mask is not None:
        x = x[np.asarray(mask, bool)]
    x = x[np.isfinite(x) & (x > 0)]
    n = len(x)
    if n < 3:
        return {"n": n, "median": float(np.median(x)) if n else None, "sd_log": None, "nights_per_arm": None}
    lx = np.log(x)
    sd = float(np.std(lx, ddof=1))
    rsd = float(1.4826 * np.median(np.abs(lx - np.median(lx))))
    d = math.log(1.0 + effect)
    need = lambda s: int(math.ceil(2 * Z_POWER ** 2 * s * s / (d * d))) if s > 0 else None  # noqa: E731
    return {"n": n, "median": round(float(np.median(x)), 4), "mean": round(float(np.mean(x)), 4),
            "p10": round(float(np.percentile(x, 10)), 4), "p90": round(float(np.percentile(x, 90)), 4),
            "sd_log": round(sd, 4), "sd_log_robust": round(rsd, 4), "effect": effect,
            "nights_per_arm": need(sd), "nights_per_arm_robust": need(rsd)}


def station_label(line: str, name: str) -> str:
    short = name.split("(")[0]
    return f"{short}({line.replace('호선', '')})"


# ============================================================ 날짜 도우미

def _to_date(x) -> _dt.date:
    if isinstance(x, _dt.datetime):
        return x.date()
    if isinstance(x, _dt.date):
        return x
    if isinstance(x, np.datetime64):
        return _dt.date.fromisoformat(str(x)[:10])
    s = str(x).strip()
    return _dt.date.fromisoformat(s[:10])


def _holiday_set(years: Iterable[int] | None = None, extra: Iterable | None = None) -> set[_dt.date]:
    out: set[_dt.date] = set()
    for y, days in HOLIDAYS.items():
        if years is None or y in years:
            out.update(_dt.date.fromisoformat(d) for d in days)
    if extra:
        out.update(_to_date(d) for d in extra)
    return out


_ALL_HOLIDAYS = _holiday_set()


def is_holiday(d) -> bool:
    return _to_date(d) in _ALL_HOLIDAYS


def day_groups(dates, holidays: Iterable | None = None) -> np.ndarray:
    """요일 0(월)~6(일). 공휴일은 6(일요일)로 묶는다. holidays=None 이면 내장 공휴일표."""
    hol = _ALL_HOLIDAYS if holidays is None else {_to_date(h) for h in holidays}
    ds = [_to_date(d) for d in dates]
    return np.array([6 if d in hol else d.weekday() for d in ds], dtype=int)


def _months(dates) -> np.ndarray:
    return np.array([_to_date(d).month for d in dates], dtype=int)


# ============================================================ 기준선 (요일 × 월, median polish)

def median_polish(v: np.ndarray, g: np.ndarray, m: np.ndarray, ref: np.ndarray, n_iter: int = 10):
    """v ≈ mu + w[g] + mo[m] 를 ref 표본에서 Tukey median polish로 적합. 없는 칸 효과는 0."""
    v = np.asarray(v, float)
    ref = np.asarray(ref, bool)
    w = np.zeros(7)
    mo = np.zeros(13)
    if ref.sum() == 0:
        return float(np.median(v)) if len(v) else 0.0, w, mo
    vr, gr, mr = v[ref], g[ref], m[ref]
    mu = float(np.median(vr))
    res = vr - mu
    gk = [(k, gr == k) for k in range(7) if (gr == k).any()]
    mk = [(k, mr == k) for k in range(1, 13) if (mr == k).any()]
    for _ in range(n_iter):
        for k, idx in gk:
            d = float(np.median(res[idx]))
            w[k] += d
            res[idx] -= d
        for k, idx in mk:
            d = float(np.median(res[idx]))
            mo[k] += d
            res[idx] -= d
        if all(abs(float(np.median(res[idx]))) < 1e-9 for _, idx in gk):
            break
    # 중심화: 있는 칸 효과의 중앙값을 mu로 옮긴다 (없는 칸 = 0 = '보통' 요일·월)
    present_w = [k for k, _ in gk]
    present_m = [k for k, _ in mk]
    if present_w:
        c = float(np.median(w[present_w]))
        w[present_w] -= c
        mu += c
    if present_m:
        c = float(np.median(mo[present_m]))
        mo[present_m] -= c
        mu += c
    return mu, w, mo


def _season_mask(dates, groups: np.ndarray, season: dict | None) -> np.ndarray:
    """season = {"months": [...], "weekdays": [...]} 에 해당하는 밤 (공휴일=6 포함)."""
    if not season:
        return np.zeros(len(groups), bool)
    months = _months(dates)
    return np.isin(months, season.get("months", [])) & np.isin(groups, season.get("weekdays", []))


def _low_quantile_start(v, g, base, z_excl, sigma_floor):
    """첫 기준 밤 고르기: 요일별 아래쪽 분위수로 시작한다.

    행사가 그 요일 밤의 절반 이상인 곳(KSPO돔 주말 공연, 야구 시즌 평일, 잠실 장기 공연이 있던 비시즌 목요일
    15일 중 11일)에서는 중앙값 자체가 행사 밤이라, 중앙값으로 시작하면 행사가 기준선에 흡수된다.
    행사는 위쪽으로만 튀므로 요일별 하위 10% 분위수 q10 을 평상 밤으로 보고
    위치 = q10 + 1.2816σ0, σ0 = 요일들의 (q25 − q10)/0.6074 중앙값(포화된 요일 몇 개에 흔들리지 않게)으로 첫 z를 낸다.
    """
    q10 = np.full(7, np.nan)
    spread = []
    for k in range(7):
        sel = v[base & (g == k)]
        if len(sel) >= 6:
            a, b = np.quantile(sel, 0.10), np.quantile(sel, 0.25)
            q10[k] = a
            spread.append((b - a) / 0.6074)
    if np.isnan(q10).all():
        return base
    s0 = max(float(np.median(spread)), sigma_floor)
    q10 = np.where(np.isnan(q10), np.nanmedian(q10), q10)
    loc = q10 + 1.2816 * s0
    z0 = (v - loc[g]) / s0
    ref = base & (z0 < z_excl) & (z0 > Z_EXCL_LOW)
    return ref if ref.sum() >= 10 else base


def fit_baseline(values, dates, *, base_ref=None, holidays=None, iterations: int = 6,
                 z_excl: float = Z_EXCL, sigma_floor: float = SIGMA_FLOOR, low_start: bool = True,
                 control=None) -> dict:
    """한 역·한 시간창 일별 값의 기준선과 강건 z.

    values: 일별 인원(길이 n), dates: 같은 길이 날짜, base_ref: 기준선에 써도 되는 밤(bool, 기본 전체).
    control: 같은 밤 대조 창 인원(예: 같은 역 19~21시 승차). 주면 log1p(values) − log1p(control) 비율을
             요일×월로 적합하고 기준선 = 대조 × 비율 기준선. 그 밤의 날씨·회식철·요일×월 상호작용을 흡수한다.
    요일별 아래쪽 분위수로 첫 기준 밤을 고른 뒤(low_start), 반복마다 z ≥ z_excl 또는 z ≤ −4 인 밤을 빼고
    요일×월 median polish 를 다시 적합한다(제외는 누적이 아니라 매번 새로 정한다).
    반환: baseline(인원), z, sigma(밤별), ref(최종 기준 밤), mu, w, mo, groups, months, offset
    """
    y = np.asarray(values, float)
    n = len(y)
    g = day_groups(dates, holidays)
    m = _months(dates)
    offset = np.zeros(n) if control is None else np.log1p(np.clip(np.asarray(control, float), 0, None))
    v = np.log1p(np.clip(y, 0, None)) - offset
    base = np.ones(n, bool) if base_ref is None else np.asarray(base_ref, bool).copy()
    ref = _low_quantile_start(v, g, base, z_excl, sigma_floor) if low_start else base.copy()
    out = {}
    for _ in range(max(1, iterations)):
        mu, w, mo = median_polish(v, g, m, ref)
        fit = mu + w[g] + mo[m]
        res = v - fit
        sig_g = np.full(7, np.nan)
        rr, gg = res[ref], g[ref]
        pooled = 1.4826 * float(np.median(np.abs(rr - np.median(rr)))) if len(rr) else sigma_floor
        for k in range(7):
            sel = rr[gg == k]
            sig_g[k] = 1.4826 * float(np.median(np.abs(sel - np.median(sel)))) if len(sel) >= 8 else pooled
        sig_g = np.maximum(np.nan_to_num(sig_g, nan=pooled), sigma_floor)
        # 한 요일만 산포가 유독 크면(올림픽공원역 토요일 σ≈1.1: 공연이 연속 분포로 섞임) 그 몫은 잡음이 아니라
        # 행사로 본다: 요일 σ ≤ SIGMA_CAP × 요일 σ 중앙값
        sig_g = np.minimum(sig_g, SIGMA_CAP * float(np.median(sig_g)))
        sigma = sig_g[g]
        z = res / sigma
        new_ref = base & (z < z_excl) & (z > Z_EXCL_LOW)
        out = {"baseline": np.expm1(fit + offset), "z": z, "sigma": sigma, "ref": ref, "mu": mu, "w": w, "mo": mo,
               "groups": g, "months": m, "fit_log": fit, "offset": offset}
        if new_ref.sum() < 10 or np.array_equal(new_ref, ref):
            break
        ref = new_ref
    return out


SPECIAL_NIGHTS = [(12, 24), (12, 31)]   # 성탄 전야·제야: 도시 전체 심야 인파 → ELI 밤에서 뺀다(감지는 그대로)


def is_special_night(d) -> bool:
    d = _to_date(d)
    return (d.month, d.day) in SPECIAL_NIGHTS


# ============================================================ 행사 확률 (혼합모형 EM)

def _lognorm_pdf(z, mlog, slog):
    out = np.zeros_like(z, dtype=float)
    pos = z > 1e-9
    zp = z[pos]
    out[pos] = np.exp(-((np.log(zp) - mlog) ** 2) / (2 * slog * slog)) / (zp * slog * math.sqrt(2 * math.pi))
    return out


def _norm_pdf(z):
    return np.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)


def event_posterior(z, n_iter: int = 60) -> tuple[np.ndarray, dict]:
    """z → 행사 사후확률. 평상 N(0,1), 행사 = z>0 로그정규(로그평균 ≥ ln3, 로그표준편차 0.25~1.5).

    행사 후보(z ≥ 3)가 3개 미만이면 기본값(π=1/n, 로그평균 ln5, 0.5)으로 계산한다.
    반환: (p, {"pi","mlog","slog","z_at_p50","em": bool})
    """
    z = np.asarray(z, float)
    n = len(z)
    f0 = _norm_pdf(z)
    cand = z[z >= 3]
    if len(cand) >= 3:
        pi = float(np.clip(len(cand) / n, 0.003, 0.8))
        mlog = max(math.log(3.0), float(np.mean(np.log(cand))))
        slog = float(np.clip(np.std(np.log(cand)) or 0.5, 0.25, 1.5))
        em = True
        for _ in range(n_iter):
            f1 = _lognorm_pdf(z, mlog, slog)
            num = pi * f1
            r = num / (num + (1 - pi) * f0 + 1e-300)
            sr = float(r.sum())
            if sr < 1e-6:
                break
            pi_new = float(np.clip(sr / n, 0.003, 0.8))
            pos = (z > 1e-9) & (r > 0)
            lz = np.log(z[pos])
            rw = r[pos]
            m_new = max(math.log(3.0), float(np.sum(rw * lz) / max(rw.sum(), 1e-12)))
            s_new = float(np.clip(math.sqrt(float(np.sum(rw * (lz - m_new) ** 2)) / max(rw.sum(), 1e-12)), 0.25, 1.5))
            done = abs(pi_new - pi) < 1e-6 and abs(m_new - mlog) < 1e-6 and abs(s_new - slog) < 1e-6
            pi, mlog, slog = pi_new, m_new, s_new
            if done:
                break
    else:
        pi, mlog, slog, em = 1.0 / max(n, 1), math.log(5.0), 0.5, False
    f1 = _lognorm_pdf(z, mlog, slog)
    num = pi * f1
    p = num / (num + (1 - pi) * f0 + 1e-300)
    grid = np.linspace(0.5, 12, 2301)
    pg = (pi * _lognorm_pdf(grid, mlog, slog)) / (pi * _lognorm_pdf(grid, mlog, slog) + (1 - pi) * _norm_pdf(grid))
    above = np.where(pg >= P_FLAG)[0]
    z50 = float(grid[above[0]]) if len(above) else None
    return p, {"pi": round(pi, 4), "mlog": round(mlog, 4), "slog": round(slog, 4),
               "z_at_p50": None if z50 is None else round(z50, 2), "em": em}


def detect(values, dates, *, season_exclude: dict | None = None, exclude=None, holidays=None,
           p_flag: float = P_FLAG) -> dict:
    """달력 없는 행사 감지(한 역·한 해 21~23시 승차 일별 값).

    season_exclude: 기준선에서 뺄 '정기 시즌' 밤(요일·월 규칙, 날짜 목록 아님). exclude: 추가로 뺄 밤(bool).
    반환: fit_baseline 결과 + p(사후확률), flag(p ≥ p_flag), lift(실측/기준선), mixture(모수)
    """
    dates = list(dates)
    g = day_groups(dates, holidays)
    base = ~_season_mask(dates, g, season_exclude)
    if exclude is not None:
        base &= ~np.asarray(exclude, bool)
    fb = fit_baseline(values, dates, base_ref=base, holidays=holidays)
    p, mix = event_posterior(fb["z"])
    y = np.asarray(values, float)
    fb.update({"p": p, "flag": p >= p_flag, "lift": (y + 1) / (fb["baseline"] + 1), "mixture": mix,
               "values": y})
    return fb


# ============================================================ ELI

def venue_night_analysis(dates, venue_2123: dict, nb_2301: dict, primary: str, *, nb_control: dict | None = None,
                         season_exclude=None, holidays=None, B: int = 0, seed: int = 0, flags=None,
                         drop_special: bool = True, null_correct: bool = True) -> dict:
    """한 행사장·한 해의 행사 밤 감지 + 초과 승차 + (선택) 부트스트랩 복제.

    venue_2123: {역label: 21~23시 승차 일별}, nb_2301: {역label: 23~01시 승차 일별}, primary: 감지 기준 역 label.
    nb_control: {역label: 같은 인근 역 19~21시 승차} — 주면 인근 역 기준선을 같은 밤 대조 비율 모형으로 만든다
                (19~21시 인근 역 승차는 행사 밤에도 0.99~1.05배로 거의 변하지 않는다).
    flags: 행사 밤을 직접 줄 때(bool 배열). 없으면 primary 역 감지 결과.
    drop_special: 성탄 전야·제야(SPECIAL_NIGHTS)는 ELI 밤에서 뺀다.
    null_correct: 인근 역 초과에서 같은 요일 무행사 밤의 평균 초과를 뺀다(이중차분, 플라시보 = 0 이 되게).
    B > 0 이면 기준선 밤을 요일 안에서 복원추출해 재적합한 복제 B개를 만든다(rep_venue, rep_nb: B×행사밤).
    """
    dates = [_to_date(d) for d in dates]
    n = len(dates)
    det = detect(venue_2123[primary], dates, season_exclude=season_exclude, holidays=holidays)
    flag = det["flag"].copy() if flags is None else np.asarray(flags, bool)
    g, m = det["groups"], det["months"]
    special = np.array([is_special_night(d) for d in dates]) if drop_special else np.zeros(n, bool)
    fits = {}
    for lab, vals in venue_2123.items():
        if lab == primary and flags is None:
            fits[("v", lab)] = (np.asarray(vals, float), det["baseline"], det["ref"], det["offset"])
        else:
            base = ~flag & ~_season_mask(dates, g, season_exclude) if lab == primary else ~flag
            fb = fit_baseline(vals, dates, base_ref=base, holidays=holidays)
            fits[("v", lab)] = (np.asarray(vals, float), fb["baseline"], fb["ref"], fb["offset"])
    for lab, vals in nb_2301.items():
        ctrl = None if not nb_control else nb_control.get(lab)
        fb = fit_baseline(vals, dates, base_ref=~flag & ~special, holidays=holidays, control=ctrl)
        fits[("n", lab)] = (np.asarray(vals, float), fb["baseline"], fb["ref"], fb["offset"])
    use = flag & ~special
    idx = np.where(use)[0]
    exc = {k: (vals - bl) for k, (vals, bl, _r, _o) in fits.items()}
    venue_ex = sum(exc[k] for k in exc if k[0] == "v")
    nb_ex = sum(exc[k] for k in exc if k[0] == "n") if nb_2301 else np.zeros(n)
    plc = ~flag & ~special & (det["z"] < 2)
    pidx = np.where(plc)[0]
    # 무(無)행사 기대값: 행사 아닌 밤의 인근 역 '초과'(기준선 왜도 + 인근 역 자체 행사)를 같은 요일끼리 평균.
    # 인근 역 자체 행사는 행사 밤에도 같은 비율로 생긴다고 보고 빼 준다(이중차분). null_correct=False 면 0.
    null = _weekday_null(nb_ex, g, pidx, idx) if (null_correct and len(pidx) >= 10) else np.zeros(len(idx))
    out = {
        "dates": dates, "flag": flag, "det": det, "idx": idx, "special_dropped": int((flag & special).sum()),
        "venue_excess": venue_ex[idx], "nb_excess": nb_ex[idx] - null, "nb_excess_raw": nb_ex[idx],
        "nb_null": null,
        "by_station": {k[1]: exc[k][idx] - (_weekday_null(exc[k], g, pidx, idx)
                                             if (k[0] == "n" and null_correct and len(pidx) >= 10) else 0.0)
                       for k in exc},
        "baseline": {k[1]: fits[k][1] for k in fits},
        "placebo_nb_excess": nb_ex[plc],
        "placebo_dates": [dates[i] for i in pidx],
    }
    if B > 0:
        rng = np.random.default_rng(seed)
        rv = np.zeros((B, len(idx)))
        rn = np.zeros((B, len(idx)))
        for b in range(B):
            nb_all = np.zeros(n)
            for k, (vals, _bl, ref, off) in fits.items():
                ri = np.where(ref)[0]
                take = []
                for wk in range(7):
                    pool = ri[g[ri] == wk]
                    if len(pool):
                        take.append(rng.choice(pool, size=len(pool), replace=True))
                take = np.concatenate(take) if take else ri
                # 복원추출 표본으로 median polish (중복 행을 그대로 쓴다)
                bl = _bootstrap_baseline(vals, g, m, take, off)
                if k[0] == "v":
                    rv[b] += vals[idx] - bl[idx]
                else:
                    nb_all += vals - bl
            if null_correct and len(pidx) >= 10:
                wp = rng.poisson(1.0, size=len(pidx)).astype(float)
                rn[b] = nb_all[idx] - _weekday_null(nb_all, g, pidx, idx, wp)
            else:
                rn[b] = nb_all[idx]
        out["rep_venue"], out["rep_nb"] = rv, rn
    return out


def _weekday_null(nb_all, g, pidx, idx, weights=None, min_n: int = 5) -> np.ndarray:
    """행사 밤 idx 각각의 무행사 기대 초과 = 같은 요일(공휴일=일) 행사 아닌 밤 pidx 의 (가중)평균."""
    w = np.ones(len(pidx)) if weights is None else weights
    vals = nb_all[pidx]
    tot = float(np.sum(w))
    overall = float(np.sum(w * vals) / tot) if tot > 0 else 0.0
    gm = np.full(7, overall)
    gp = g[pidx]
    for k in range(7):
        sel = gp == k
        sw = float(np.sum(w[sel]))
        if sel.sum() >= min_n and sw > 0:
            gm[k] = float(np.sum(w[sel] * vals[sel]) / sw)
    return gm[g[idx]]


def _bootstrap_baseline(vals, g, m, take, offset=None) -> np.ndarray:
    off = np.zeros(len(vals)) if offset is None else offset
    v = np.log1p(np.clip(np.asarray(vals, float), 0, None)) - off
    vt, gt, mt = v[take], g[take], m[take]
    mu, w, mo = median_polish(vt, gt, mt, np.ones(len(take), bool), n_iter=6)
    return np.expm1(mu + w[g] + mo[m] + off)


def ratio(num, den) -> float | None:
    d = float(np.sum(den))
    return None if abs(d) < 1e-9 else float(np.sum(num)) / d


def pooled_eli(nb, venue, rep_nb=None, rep_venue=None, mask=None, B: int = 1000, seed: int = 0,
               weights=None) -> dict:
    """ELI = Σnb ÷ Σvenue 과 95% 부트스트랩 구간.

    rep_* (B×n) 가 있으면 기준선 재적합 복제를 쓰고, 없으면 점추정 초과값만으로(밤 재표집) 구간을 낸다.
    weights: 미리 뽑은 Poisson(1) 가중(B×n). 여러 부분집합이 같은 가중을 쓰게 할 때 준다.
    """
    nb = np.asarray(nb, float)
    venue = np.asarray(venue, float)
    mask = np.ones(len(nb), bool) if mask is None else np.asarray(mask, bool)
    n = int(mask.sum())
    point = ratio(nb[mask], venue[mask]) if n else None
    res = {"eli": point, "n_nights": n, "venue_excess": float(venue[mask].sum()) if n else 0.0,
           "neighbour_excess": float(nb[mask].sum()) if n else 0.0, "ci": [None, None]}
    if n == 0:
        return res
    if weights is None:
        rng = np.random.default_rng(seed)
        bb = rep_nb.shape[0] if rep_nb is not None else B
        weights = rng.poisson(1.0, size=(bb, len(nb))).astype(float)
    W = weights[:, mask]
    RN = rep_nb[:, mask] if rep_nb is not None else np.broadcast_to(nb[mask], W.shape)
    RV = rep_venue[:, mask] if rep_venue is not None else np.broadcast_to(venue[mask], W.shape)
    den = (W * RV).sum(axis=1)
    num = (W * RN).sum(axis=1)
    ok = np.abs(den) > 1e-9
    if ok.sum() >= 20:
        r = num[ok] / den[ok]
        res["ci"] = [float(np.percentile(r, 2.5)), float(np.percentile(r, 97.5))]
    per_night = nb[mask] / np.where(np.abs(venue[mask]) < 1e-9, np.nan, venue[mask])
    res["per_night_median"] = float(np.nanmedian(per_night)) if np.isfinite(per_night).any() else None
    return res


# ============================================================ 예측 특징 (파이프라인과 런타임이 같이 쓴다)

ANNUAL_FEATURES_BASE = ["wd_0", "wd_1", "wd_2", "wd_3", "wd_4", "wd_5", "wd_6", "holiday", "holiday_eve",
                        "month_sin", "month_cos", "ly_mw", "ly_m", "ly_ws", "ly_w", "ly_win", "ly_same"]
SHORT_FEATURES = ["lag7", "lag14", "r28"]

FEATURE_LABELS = {
    "holiday": "공휴일", "holiday_eve": "공휴일 전날", "month_sin": "계절(월)", "month_cos": "계절(월)",
    "ly_mw": "작년 같은 달·요일 행사 비율", "ly_m": "작년 같은 달 행사 비율", "ly_win": "작년 같은 주 행사",
    "ly_ws": "작년 같은 요일·시즌 행사 비율", "ly_w": "작년 같은 요일 행사 비율",
    "ly_same": "작년 같은 날(같은 요일) 행사", "lag7": "1주 전 같은 요일 행사", "lag14": "2주 전 같은 요일 행사",
    "r28": "1~5주 전 행사 비율",
}


def feature_names(venue_codes: list[str], horizon: str = "annual") -> list[str]:
    names = [f"v_{c}" for c in venue_codes] + ANNUAL_FEATURES_BASE[:]
    names += [f"wkend_{c}" for c in venue_codes] + [f"season_{c}" for c in venue_codes]
    if horizon == "short":
        names += SHORT_FEATURES
    return names


def _label(name: str) -> str:
    if name.startswith("wd_"):
        return f"{WD_KO[int(name[3:])]}요일"
    if name.startswith("v_"):
        return "행사장 기본 빈도"
    if name.startswith("wkend_"):
        return "이 행사장의 주말(금~일·공휴일)"
    if name.startswith("season_"):
        return "이 행사장의 시즌(4~10월)"
    return FEATURE_LABELS.get(name, name)


def _logit(p: float) -> float:
    p = min(max(p, 1e-3), 1 - 1e-3)
    return math.log(p / (1 - p))


def features_for(venue_code: str, date, flags_by_year: dict, venue_codes: list[str],
                 horizon: str = "annual") -> tuple[dict, dict]:
    """한 행사장·한 날짜의 예측 특징.

    flags_by_year: {year(int): set(date)} 그 행사장의 감지된 행사 밤(관측한 해만 키로 둔다).
    작년 특징은 date.year−1 이 관측됐으면 그 해, 아니면 date.year 보다 이른 가장 최근 관측 연도,
    그것도 없으면 가장 이른 관측 연도(대리값)를 쓴다. 날짜 정렬은 364일 × 연차(같은 요일).
    반환: (특징 dict, 메타 {"lag_year", "lag_proxy"})
    """
    d = _to_date(date)
    years = sorted(int(y) for y in flags_by_year)
    prior = [y for y in years if y < d.year]
    if (d.year - 1) in years:
        ly, proxy = d.year - 1, False
    elif prior:
        ly, proxy = prior[-1], False
    elif years:
        ly, proxy = years[0], True
    else:
        ly, proxy = None, True
    f: dict[str, float] = {f"v_{c}": float(c == venue_code) for c in venue_codes}
    wd = d.weekday()
    hol = d in _ALL_HOLIDAYS
    eve = (d + _dt.timedelta(days=1)) in _ALL_HOLIDAYS
    for k in range(7):
        f[f"wd_{k}"] = float(wd == k)
    f["holiday"] = float(hol)
    f["holiday_eve"] = float(eve)
    f["month_sin"] = math.sin(2 * math.pi * (d.month - 0.5) / 12)
    f["month_cos"] = math.cos(2 * math.pi * (d.month - 0.5) / 12)
    weekend = wd >= 4 or hol
    season = 4 <= d.month <= 10
    for c in venue_codes:
        f[f"wkend_{c}"] = float(c == venue_code and weekend)
        f[f"season_{c}"] = float(c == venue_code and season)
    if ly is not None:
        fl = flags_by_year[ly] if ly in flags_by_year else flags_by_year[str(ly)]
        k = max(1, d.year - ly) if not proxy else -1 * max(1, ly - d.year)
        aligned = d - _dt.timedelta(days=364 * k)
        # 같은 달·같은 요일 (작년)
        n_mw = k_mw = n_m = k_m = 0
        start = _dt.date(ly, d.month, 1)
        cur = start
        while cur.month == d.month:
            n_m += 1
            k_m += cur in fl
            if cur.weekday() == wd:
                n_mw += 1
                k_mw += cur in fl
            cur += _dt.timedelta(days=1)
        f["ly_mw"] = _logit((k_mw + 0.5) / (n_mw + 1))
        f["ly_m"] = _logit((k_m + 0.5) / (n_m + 1))
        ws = _weekday_season_rates(fl, ly)
        f["ly_ws"] = ws[(wd, season)]
        f["ly_w"] = ws[(wd, None)]
        f["ly_win"] = sum((aligned + _dt.timedelta(days=j)) in fl for j in range(-3, 4)) / 7.0
        f["ly_same"] = float(aligned in fl)
    else:
        f["ly_mw"] = f["ly_m"] = f["ly_ws"] = f["ly_w"] = _logit(0.1)
        f["ly_win"] = 0.0
        f["ly_same"] = 0.0
    if horizon == "short":
        fl_all = set()
        for v in flags_by_year.values():
            fl_all |= set(v)
        f["lag7"] = float((d - _dt.timedelta(days=7)) in fl_all)
        f["lag14"] = float((d - _dt.timedelta(days=14)) in fl_all)
        # 7일 앞 예측: d−7..d−34 의 28일만 본다(d−1..d−6 은 예측 시점에 모름)
        f["r28"] = sum((d - _dt.timedelta(days=j)) in fl_all for j in range(7, 35)) / 28.0
    return f, {"lag_year": ly, "lag_proxy": proxy}


_WS_CACHE: dict = {}


def _weekday_season_rates(fl: set, year: int) -> dict:
    """그 해 감지 집합에서 (요일, 시즌 4~10월 여부) 와 (요일, None) 별 smoothed logit 비율."""
    key = (id(fl), len(fl), year)
    hit = _WS_CACHE.get(key)
    if hit is not None:
        return hit
    cnt: dict = {}
    d = _dt.date(year, 1, 1)
    while d.year == year:
        s = 4 <= d.month <= 10
        for k in ((d.weekday(), s), (d.weekday(), None)):
            n, c = cnt.get(k, (0, 0))
            cnt[k] = (n + 1, c + (d in fl))
        d += _dt.timedelta(days=1)
    out = {k: _logit((c + 0.5) / (n + 1)) for k, (n, c) in cnt.items()}
    if len(_WS_CACHE) > 64:
        _WS_CACHE.clear()
    _WS_CACHE[key] = out
    return out


def logit_predict(model: dict, feats: dict) -> tuple[float, list[tuple[str, float]]]:
    """저장된 로지스틱 모형으로 확률과 특징별 기여(표준화 × 계수) 반환."""
    z = float(model["intercept"])
    contrib = []
    for name, mu, sc, co in zip(model["features"], model["mean"], model["scale"], model["coef"]):
        x = (float(feats.get(name, 0.0)) - mu) / (sc if sc else 1.0)
        c = co * x
        z += c
        contrib.append((name, c))
    p = 1.0 / (1.0 + math.exp(-max(min(z, 40), -40)))
    return p, contrib


# ============================================================ 저장 데이터 접근

def _store() -> dict | None:
    try:
        s = _data.load(DATA_NAME)
    except (FileNotFoundError, ValueError, OSError):
        return None
    return s if isinstance(s, dict) and "venues" in s else None


def _venue_def(venue_code) -> dict:
    key = str(venue_code).strip()
    low = key.lower()
    for v in VENUES:
        if key == v["code"] or low == v["slug"] or key == v["name"]:
            return v
    for v in VENUES:
        if any(low == a.lower() for a in v["aliases"]):
            return v
    raise KeyError(f"알 수 없는 행사장: {venue_code} (가능: {', '.join(v['code'] for v in VENUES)})")


def venues() -> list[dict]:
    """행사장 목록과 역 구성."""
    out = []
    for v in VENUES:
        out.append({"code": v["code"], "slug": v["slug"], "name": v["name"], "name_en": v["name_en"],
                    "area": v["area"], "venue_stations": [station_label(*s) for s in v["venue_stations"]],
                    "primary_station": station_label(*v["primary"]),
                    "neighbour_stations": [station_label(*s) for s in v["neighbours"]],
                    "missing_stations": v["missing"],
                    "v1_venue_stations": [station_label(*s) for s in v["v1_venue_stations"]],
                    "v1_missing_stations": v["v1_missing"], "eli_version": ELI_VERSION})
    return out


_FALLBACK_NOTE = "data/linger.json 이 없어 근거 문서(research/evidence) 수치로 대체했습니다."


def _fallback_eli(v: dict, period) -> dict:
    if v["code"] == "POI109":
        return {"venue_code": v["code"], "venue": v["name"], "period": str(period or "2025"), "eli": 0.029,
                "ci": [None, None], "n_nights": 82, "fallback": True, "note": _FALLBACK_NOTE,
                "definition": ELI_DEFINITION, "data_sources": ["OA-12921"]}
    return {"venue_code": v["code"], "venue": v["name"], "period": str(period or "all"), "eli": None,
            "ci": [None, None], "n_nights": 0, "fallback": True, "note": _FALLBACK_NOTE,
            "definition": ELI_DEFINITION, "data_sources": ["OA-12921"]}


ELI_DEFINITION = ("ELI = Σ 인근 역 23~01시 초과 승차 ÷ Σ 행사장 역 21~23시 초과 승차 (행사로 감지된 밤의 합). "
                  "초과 = 실측 − 기준선. 행사장 역 기준선 = 같은 요일×월(행사 밤 제외), 인근 역 기준선 = 같은 밤 19~21시 "
                  "승차 × 요일×월 비율, 여기에 같은 요일 무행사 밤의 평균 초과를 한 번 더 뺀다(이중차분). "
                  "v2: 행사장 역에 9호선(OA-22441: 종합운동장·올림픽공원·한성백제)을 더한다. 행사 밤은 v1과 같다.")


# ============================================================ 공개 함수 (서버)

def _parse_period(period) -> tuple[str, str]:
    """period → (period_type, key). 지원: None/'all', 2025/'2025', '2025-07', '07'/'m07'/7(월),
    '월'~'일'/'mon'~'sun', 'season'(4~10월)/'offseason', '2025-season' 등은 미지원(→ 직접 계산)."""
    if period is None:
        return "all", "all"
    if isinstance(period, int):
        return ("year", str(period)) if period > 1900 else ("month", f"{period:02d}")
    s = str(period).strip().lower()
    if s in ("", "all", "전체"):
        return "all", "all"
    if s in ("season", "시즌", "inseason"):
        return "season", "season"
    if s in ("offseason", "비시즌", "off"):
        return "season", "offseason"
    if s.isdigit() and len(s) == 4:
        return "year", s
    if s.isdigit() and len(s) <= 2:
        return "month", f"{int(s):02d}"
    if s.startswith("m") and s[1:].isdigit():
        return "month", f"{int(s[1:]):02d}"
    if len(s) == 7 and s[4] == "-" and s[:4].isdigit() and s[5:].isdigit():
        return "year_month", s
    for i, (k, e) in enumerate(zip(WD_KO, WD_EN)):
        if s in (k, k + "요일", e, e + "day", ["monday", "tuesday", "wednesday", "thursday", "friday",
                                               "saturday", "sunday"][i]):
            return "weekday", e
    if ".." in s:
        return "range", s
    raise ValueError(f"알 수 없는 기간: {period}")


def _nights(store: dict, code: str) -> list[dict]:
    return store["venues"][code]["nights"]


def _eli_custom(store: dict, v: dict, ptype: str, key: str) -> dict:
    nights = _nights(store, v["code"])
    if ptype == "range":
        a, b = [(_to_date(x) if x else None) for x in key.split("..")]
        sel = [r for r in nights if (a is None or _to_date(r["date"]) >= a) and (b is None or _to_date(r["date"]) <= b)]
    else:
        sel = []
    nb = np.array([r["neighbour_excess"] for r in sel], float)
    ve = np.array([r["venue_excess"] for r in sel], float)
    res = pooled_eli(nb, ve, B=1000, seed=11) if len(sel) else {"eli": None, "ci": [None, None], "n_nights": 0}
    res["ci_method"] = "행사 밤만 재표집(기준선 불확실성 제외)"
    return res


def eli(venue_code, period=None) -> dict:
    """행사장·기간의 ELI와 95% 신뢰구간.

    period: None(전체 연도 합산) | 2025 | '2025-07' | 7 / '07'(월, 연도 합산) | '토'/'sat' | 'season' |
            'offseason' | '2025-05-01..2025-06-30'(직접 계산).
    """
    v = _venue_def(venue_code)
    store = _store()
    if store is None:
        return _fallback_eli(v, period)
    ptype, key = _parse_period(period)
    vs = store["venues"][v["code"]]
    row = next((r for r in vs["eli"] if r["period_type"] == ptype and r["period"] == key), None)
    if row is None:
        if ptype in ("range",):
            row = _eli_custom(store, v, ptype, key)
            row.update({"period_type": ptype, "period": key, "precomputed": False})
        else:
            row = {"period_type": ptype, "period": key, "eli": None, "ci": [None, None], "n_nights": 0,
                   "note": "이 기간에는 감지된 행사 밤이 없습니다."}
    out = {"venue_code": v["code"], "venue": v["name"], "venue_en": v["name_en"], "area": v["area"]}
    out.update(row)
    out.setdefault("precomputed", True)
    out["eli_pct"] = None if out.get("eli") is None else round(100 * out["eli"], 2)
    out["coverage_adjusted"] = _coverage_adjust(vs, out)
    out["definition"] = ELI_DEFINITION
    out["stations"] = {"venue": vs["venue_stations"], "neighbours": vs["neighbour_stations"],
                       "missing": vs["missing_stations"]}
    out["version"] = int(store.get("version", 1))
    out["v1"] = _v1_row(vs, ptype, key)
    out["data_sources"] = DATA_SOURCES if out["version"] >= 2 else ["OA-12921", "OA-12252"]
    out["fallback"] = False
    return out


def _v1_row(vs: dict, ptype: str, key: str) -> dict | None:
    """같은 기간의 ELI v1(9호선 없는 역 집합) 값. linger.json 이 v1 이거나 그 기간이 없으면 None."""
    row = next((r for r in vs.get("eli_v1") or [] if r["period_type"] == ptype and r["period"] == key), None)
    if row is None:
        return None
    out = {k: row.get(k) for k in ("eli", "ci", "n_nights", "venue_excess", "neighbour_excess")}
    out["stations"] = {"venue": vs.get("v1_venue_stations"), "missing": vs.get("v1_missing_stations")}
    if vs.get("coverage_v1") and row.get("eli") is not None:
        out["coverage_adjusted"] = round(row["eli"] * vs["coverage_v1"]["factor"], 5)
    return out


def _coverage_adjust(vs: dict, row: dict) -> dict | None:
    cov = vs.get("coverage")
    if not cov or row.get("eli") is None:
        return None
    f = cov["factor"]
    ci = row.get("ci") or [None, None]
    return {"eli": round(row["eli"] * f, 5),
            "ci": [None if c is None else round(c * f, 5) for c in ci],
            "factor": f, "method": cov["method"]}


def eli_table(period_type: str | None = None) -> list[dict]:
    """모든 행사장 × 기간(전체·연도·월·요일·연월·시즌) ELI 행. period_type 으로 거를 수 있다."""
    store = _store()
    if store is None:
        return [_fallback_eli(v, None) for v in VENUES]
    rows = []
    for v in VENUES:
        vs = store["venues"].get(v["code"])
        if not vs:
            continue
        for r in vs["eli"]:
            if period_type and r["period_type"] != period_type:
                continue
            row = {"venue_code": v["code"], "venue": v["name"], "area": v["area"]}
            row.update({k: r[k] for k in ("period_type", "period", "eli", "ci", "n_nights", "venue_excess",
                                          "neighbour_excess", "per_night_median", "low_n") if k in r})
            row["eli_pct"] = None if r.get("eli") is None else round(100 * r["eli"], 2)
            ext = _ext_row(vs, r["period_type"], r["period"])
            if ext is not None:                      # 추가 필드: v2 값(eli·ci)은 그대로
                row["eli_ext"], row["eli_ext_ci"] = ext["eli"], ext["ci"]
            dst = _ext_row(vs, r["period_type"], r["period"], "eli_dest")
            if dst is not None:
                row["eli_dest"], row["eli_dest_ci"] = dst["eli"], dst["ci"]
            rows.append(row)
    return rows


def _ext_row(vs: dict, ptype: str, key: str, field: str = "eli_ext") -> dict | None:
    return next((r for r in vs.get(field) or [] if r["period_type"] == ptype and r["period"] == key), None)


def eli_dest(venue_code, period=None) -> dict | None:
    """목적지 ELI: 인근 역 = N차로 확산 골목이 귀가 승차를 안내하는 역(엔진 router 의 home_plan.station 빈도,
    pipeline/derive_dest_stations.py). 같은 방법·같은 밤. 역 목록·가중·밤 사이 표준편차·검출 밤 수를 같이 준다."""
    v = _venue_def(venue_code)
    store = _store()
    if store is None:
        return None
    vs = store["venues"].get(v["code"]) or {}
    meta = vs.get("eli_dest_meta")
    if not meta:
        return None
    ptype, key = _parse_period(period)
    row = _ext_row(vs, ptype, key, "eli_dest")
    if row is None:
        return None
    out = {"venue_code": v["code"], "venue": v["name"]}
    out.update({k: row.get(k) for k in ("period_type", "period", "eli", "ci", "n_nights", "venue_excess",
                                        "neighbour_excess", "by_station", "low_n") if k in row})
    out.update({k: meta.get(k) for k in ("neighbour_stations", "station_weights", "share_covered", "delta_vs_v2",
                                         "placebo", "per_night_sd", "nights_per_arm", "derivation", "why",
                                         "definition")})
    out["observed_period"] = meta.get("period")
    out["v2_eli"] = (next((r for r in vs["eli"] if r["period_type"] == ptype and r["period"] == key), {}) or {}).get("eli")
    return out


def eli_ext(venue_code, period=None) -> dict | None:
    """확장 ELI(인근 역 + 엔진 확산 골목 쪽 역, 잠실 = 삼성(2)·봉은사(9))의 기간 값. 없는 행사장·기간이면 None."""
    v = _venue_def(venue_code)
    store = _store()
    if store is None:
        return None
    vs = store["venues"].get(v["code"]) or {}
    meta = vs.get("eli_ext_meta")
    if not meta:
        return None
    ptype, key = _parse_period(period)
    row = _ext_row(vs, ptype, key)
    if row is None:
        return None
    out = {"venue_code": v["code"], "venue": v["name"]}
    out.update({k: row.get(k) for k in ("period_type", "period", "eli", "ci", "n_nights", "venue_excess",
                                        "neighbour_excess", "by_station", "low_n") if k in row})
    out.update({k: meta.get(k) for k in ("neighbour_stations", "added_stations", "delta_vs_v2", "placebo",
                                         "per_night_sd", "why", "definition")})
    out["v2_eli"] = (next((r for r in vs["eli"] if r["period_type"] == ptype and r["period"] == key), {}) or {}).get("eli")
    return out


def return_boarding(venue_code) -> dict | None:
    """귀가 승차 비율 RR(18~25시 승차 ÷ 15~21시 하차, 같은 밤)의 행사장별 요약·층별 밤 사이 변동. 밤별 값은
    detected_events()의 "rr". data/linger.json 이 v2(RR 포함) 이전 판이면 None."""
    v = _venue_def(venue_code)
    store = _store()
    if store is None:
        return None
    rb = (store["venues"].get(v["code"]) or {}).get("return_boarding")
    return None if rb is None else dict(rb, venue_code=v["code"], venue=v["name"])


def detected_events(venue_code, year=None) -> list[dict]:
    """감지된 행사 밤 목록(날짜순). year=None 이면 모든 연도."""
    v = _venue_def(venue_code)
    store = _store()
    if store is None:
        return []
    y = None if year in (None, "", "all") else int(year)
    rows = [dict(r) for r in _nights(store, v["code"]) if y is None or int(r["date"][:4]) == y]
    return sorted(rows, key=lambda r: r["date"])


def venue_report(venue_code, year=None) -> dict:
    """서버 GET /api/linger/{venue}?year= 한 번에: ELI(기간=year 또는 전체) + 월·요일별 ELI + 감지 행사 밤."""
    v = _venue_def(venue_code)
    rows = [r for r in eli_table() if r["venue_code"] == v["code"]]
    return {"venue": venues()[[x["code"] for x in VENUES].index(v["code"])],
            "eli": eli(v["code"], year),
            "eli_by_month": [r for r in rows if r["period_type"] == "month"],
            "eli_by_weekday": [r for r in rows if r["period_type"] == "weekday"],
            "eli_by_year": [r for r in rows if r["period_type"] == "year"],
            "events": detected_events(v["code"], year),
            "eli_ext": eli_ext(v["code"], year),
            "eli_ext_by_year": [{"period": r["period"], "eli_ext": r["eli_ext"], "eli_ext_ci": r["eli_ext_ci"]}
                                for r in rows if r["period_type"] == "year" and "eli_ext" in r],
            "eli_dest": eli_dest(v["code"], year),
            "eli_dest_by_year": [{"period": r["period"], "eli_dest": r["eli_dest"], "eli_dest_ci": r["eli_dest_ci"]}
                                 for r in rows if r["period_type"] == "year" and "eli_dest" in r],
            "return_boarding": return_boarding(v["code"]),
            "data_sources": DATA_SOURCES}


def _observed(store: dict, code: str, d: _dt.date) -> dict | None:
    daily = store["venues"][code].get("daily", {})
    dy = daily.get(str(d.year))
    if not dy:
        return None
    i = (d - _dt.date.fromisoformat(dy["start"])).days
    if not (0 <= i < len(dy["p"])):
        return None
    p = dy["p"][i]
    return {"p_event": p, "z": dy["z"][i], "detected": p >= store.get("p_flag", P_FLAG),
            "station": store["venues"][code]["primary_station"]}


def _flags_by_year(store: dict, code: str) -> dict:
    out = {}
    for y, dy in store["venues"][code].get("daily", {}).items():
        start = _dt.date.fromisoformat(dy["start"])
        thr = store.get("p_flag", P_FLAG)
        out[int(y)] = {start + _dt.timedelta(days=i) for i, p in enumerate(dy["p"]) if p >= thr}
    return out


_FLAGS_CACHE: dict = {}


BASELINE_ID = "linger-baseline-weekday-season-v1"
USE_NOTE = "당일 판정용: 그날 밤 승차 급증으로 행사를 알아보는 도구이며, 전날 영업 요청 같은 사전 운영에는 쓰지 않는다"


def _annual_choice(card: dict | None) -> dict:
    """2025 검증에서 연간 로지스틱이 단순 기준선(작년 요일×시즌 빈도)보다 나쁜지 보고 서빙 모형을 고른다.

    AUC 가 낮고 Brier 가 높으면(둘 다 나쁨) 기준선을 쓴다. 지표가 없으면 로지스틱을 그대로 쓴다."""
    val = (((card or {}).get("forecaster") or {}).get("validation") or {}).get("annual") or {}
    lg = next((v for k, v in val.items() if k.startswith("logit") and isinstance(v, dict)), None)
    bl = val.get("baseline_weekday_season_freq_2024")
    out = {"served": "logit", "logit": None, "baseline": None}
    if not (isinstance(lg, dict) and isinstance(bl, dict)):
        return out
    pick = ("auc", "brier", "average_precision", "precision", "recall", "f1")
    out["logit"] = {k: lg.get(k) for k in pick}
    out["baseline"] = {k: bl.get(k) for k in pick}
    if lg.get("auc") is not None and bl.get("auc") is not None and lg.get("brier") is not None             and bl.get("brier") is not None and bl["auc"] >= lg["auc"] and bl["brier"] <= lg["brier"]:
        out["served"] = "baseline"
    return out


def _served_note(ch: dict) -> str | None:
    lg, bl = ch.get("logit"), ch.get("baseline")
    if not (lg and bl):
        return None
    base = (f"2025 검증(2024 학습): 연간 로지스틱 AUC {lg['auc']:.3f}·Brier {lg['brier']:.3f}, "
            f"단순 기준선(작년 같은 요일×시즌 빈도) AUC {bl['auc']:.3f}·Brier {bl['brier']:.3f}. ")
    if ch["served"] == "baseline":
        return base + ("연간 로지스틱이 기준선보다 나빠서(AUC 낮고 Brier 높음) 연간 예측(7일 밖)은 기준선을 쓴다. "
                       "로지스틱 값은 probability_logit_reference 로만 참고로 준다. 단기(7일 앞)는 단기 로지스틱을 쓴다.")
    return base + "연간 로지스틱이 기준선보다 좋거나 같아 로지스틱을 쓴다."


def event_probability(venue_code, date) -> dict:
    """그 행사장에서 그 날 밤 행사(21~23시 승차 급증)가 있을 확률.

    미래 날짜: 7일 안은 단기 로지스틱, 그 밖(연간)은 2025 검증에서 로지스틱이 단순 기준선보다 나쁘면 기준선
    (작년 같은 요일×시즌 감지 빈도)을 쓴다(_annual_choice). 관측 기간 날짜: 감지 결과도 같이 준다.
    """
    v = _venue_def(venue_code)
    d = _to_date(date)
    store = _store()
    if store is None:
        wk = d.weekday() >= 4 or is_holiday(d)
        base = {"POI109": 0.7 if 3 <= d.month <= 10 and d.weekday() != 0 else 0.03}.get(v["code"], 0.15 if wk else 0.03)
        return {"venue_code": v["code"], "venue": v["name"], "date": d.isoformat(), "probability": base,
                "level": _level(base), "model": "rule-fallback", "drivers": ["요일·시즌 규칙"], "observed": None,
                "fallback": True, "note": _FALLBACK_NOTE, "data_sources": ["OA-12921"]}
    fc = store["forecast"]
    key = (id(store), v["code"])
    if key not in _FLAGS_CACHE:
        _FLAGS_CACHE.clear() if len(_FLAGS_CACHE) > 16 else None
        _FLAGS_CACHE[key] = _flags_by_year(store, v["code"])
    flags = _FLAGS_CACHE[key]
    codes = fc["venue_codes"]
    last_obs = _dt.date.fromisoformat(store["observed_until"])
    use_short = "short" in fc["models"] and d <= last_obs + _dt.timedelta(days=7) and \
        (d - _dt.timedelta(days=28)) >= _dt.date.fromisoformat(store["observed_from"])
    mname = "short" if use_short else "annual"
    model = fc["models"][mname]
    feats, meta = features_for(v["code"], d, flags, codes, horizon=mname)
    p, contrib = logit_predict(model, feats)
    table = fc.get("table", {}).get(v["code"])
    model_id = model["id"]
    p_logit_ref = None
    choice = _annual_choice(store.get("model_card")) if not use_short else None
    served_baseline = bool(choice and choice["served"] == "baseline" and not table)
    if served_baseline:
        p_logit_ref = round(float(p), 4)
        p = 1.0 / (1.0 + math.exp(-feats["ly_ws"]))        # 작년 (요일, 시즌) 감지 빈도(라플라스 평활)
        model_id = BASELINE_ID
        contrib = [("ly_ws", feats["ly_ws"] - _logit(0.2432))]
    if table and not use_short:
        i = (d - _dt.date.fromisoformat(table["start"])).days
        if 0 <= i < len(table["p"]):
            p, model_id = table["p"][i], table["model_id"]
    hier = None
    if not use_short and not (table and model_id == table.get("model_id")):
        hier = _hier_forecast(v["code"], d)   # #195·#274: 장소×요일×월 계층 빈도(2025 검증에서 로짓·기준선보다 나음)
        if hier:
            if p_logit_ref is None:
                p_logit_ref = round(float(p), 4)
            p, model_id = hier["p"], hier["model"]
            contrib = []
    drivers = [f"{_label(n)} ↑" for n, c in sorted(contrib, key=lambda t: -t[1]) if c > 0.15][:3]
    drivers += [f"{_label(n)} ↓" for n, c in sorted(contrib, key=lambda t: t[1]) if c < -0.15][:2]
    out = {"venue_code": v["code"], "venue": v["name"], "date": d.isoformat(), "weekday": WD_KO[d.weekday()],
           "holiday": is_holiday(d), "probability": round(float(p), 4), "level": _level(p), "model": model_id,
           "horizon": mname, "lag_year": meta["lag_year"], "lag_proxy": meta["lag_proxy"],
           "holiday_table_assumed": d.year in HOLIDAYS_ASSUMED_YEARS, "drivers": drivers,
           "observed": _observed(store, v["code"], d),
           "validation": fc.get("validation_summary"), "fallback": False, "data_sources": ["OA-12921"]}
    if hier:
        out["drivers"] = ["장소·요일·월 과거 행사 빈도"]
        out["served_model"] = {"name": "hier_freq", "model": hier["model"],
                               "note": "연간 예측은 장소×요일×월 빈도를 요일×시즌·시즌 빈도로 당긴 계층 모델(2025 검증 AUC 0.875·"
                                       "Brier 0.111, 로짓 0.840·0.132, 기준선 0.859·0.121). 로짓 값은 참고로만 준다."}
        out["probability_logit_reference"] = p_logit_ref
    elif choice and choice.get("baseline"):
        out["served_model"] = {"name": "baseline" if served_baseline else "logit",
                               "validation_annual_2025": {"logit": choice["logit"], "baseline": choice["baseline"]},
                               "note": _served_note(choice)}
        if served_baseline:
            out["probability_logit_reference"] = p_logit_ref
    return out


def _hier_forecast(code: str, d) -> dict | None:
    """ml.event_forecast.event_prob(#195). 없거나 오류·기준선 대체(fallback)면 None → 기존 연간 경로."""
    try:
        from ml.event_forecast import event_prob  # type: ignore
        r = event_prob(code, d.isoformat())
    except Exception:  # noqa: BLE001 - 모델이 없어도 엔진은 돈다
        return None
    if not isinstance(r, dict) or "error" in r or r.get("fallback") or not isinstance(r.get("p"), (int, float)):
        return None
    return r


def _level(p: float) -> str:
    return "높음" if p >= 0.5 else ("보통" if p >= 0.2 else "낮음")


def model_card() -> dict:
    """ELI·감지·예측 모형 설명과 지표(data/linger.json 의 model_card)."""
    store = _store()
    if store is None:
        return {"id": MODEL_ID, "name": "체류 전환 지수(ELI) + 무일정 행사 감지·예측", "status": "fallback",
                "fallback": True, "note": _FALLBACK_NOTE, "data_sources": DATA_SOURCES}
    card = dict(store["model_card"])
    card["fallback"] = False
    ch = _annual_choice(card)
    if ch.get("baseline"):
        fcst = dict(card.get("forecaster") or {})
        fcst["served"] = {
            "annual": BASELINE_ID if ch["served"] == "baseline" else (card.get("forecaster") or {}).get("deployed", {}).get("annual"),
            "short": (card.get("forecaster") or {}).get("deployed", {}).get("short"),
            "annual_validation_2025": {"logit": ch["logit"], "baseline": ch["baseline"]},
            "note": _served_note(ch)}
        card["forecaster"] = fcst
    det = dict(card.get("detector") or {})
    det["use_note"] = USE_NOTE
    det["use_note_en"] = ("Same-day detection only: it recognises an event from that night's boarding spike and is not "
                          "used for advance operations such as next-day opening requests.")
    sc = (det.get("stadium_calendar_check") or {}).get("summary") or {}
    if sc.get("recall") is not None:
        det["use_note_numbers"] = {"calendar_recall_all": sc.get("recall"),
                                   "calendar_recall_indoor_pro_games":
                                   ((det.get("stadium_calendar_check") or {}).get("recall_by_type") or {})
                                   .get("잠실실내체육관·프로경기", {}).get("recall"),
                                   "agreement_2025_precision_lower_bound":
                                   ((det.get("stadium_calendar_check") or {}).get("by_year") or {})
                                   .get("2025", {}).get("precision_lower_bound")}
    card["detector"] = det
    return card
