"""과제 4: 시범 운영 평가 설계의 검정력(실측 밤 사이 변동으로 계산).

지표와 잡음(모두 실측):
  M1 행사장 역 피크 1시간 승차(종합운동장(2), OA-12921): log(피크 1시간 승차)를 사전 공변량
     log(17~20시 하차 = 도착 관객 대리) + 요일군 + 월 + 연도로 회귀한 잔차 표준편차 → 밤 단위 잡음.
  M2 ELI(잠실, linger v2 밤별 인근 초과·행사장 초과): 합의 비율의 밤 단위 분산(델타 방법) + 부트스트랩.
  M2' 확장 ELI(+삼성(2) 23~01시 초과, OA-12921) — N차로 엔진의 확산 골목(삼성역·봉은사역·포스코사거리)이 잡히게.
  M3 골목 21~24시 매출(OA-15572 분기): 골목상권별 전년 동분기 대비 로그 변화의 산포 → 합성통제 최소 검출 효과.
  M4 구매자 단위 '피크 15분 창 진입 비율'(서비스 로그): 몬테카를로 대조·처치 비율 + 밤 군집 설계효과(ICC 가정).
검정: 양측 α=0.05, 검정력 80%, 밤 단위 스위치백(행사 밤을 처치·대조로 무작위 배정).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

import common as C  # noqa: E402

C.style()
import matplotlib.pyplot as plt  # noqa: E402

rng = np.random.default_rng(5)
Z = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)       # 2.80
HOL = C.holidays()

# ---------------------------------------------------------------- M1 피크 1시간 승차
ev = pd.read_csv(C.OUT / "calib_event_nights_jonghap.csv", parse_dates=["date"])
df = C.load_tidy()
on = df[(df.station == "종합운동장(2)") & (df.kind == "on")].set_index("date")
off = df[(df.station == "종합운동장(2)") & (df.kind == "off")].set_index("date")
e = ev[ev.total_pos >= 2000].copy()
e["peak_board"] = [on.loc[d, ["h20", "h21", "h22", "h23"]].astype(float).max() for d in e.date]
e["board_21_23"] = [on.loc[d, ["h21", "h22"]].astype(float).sum() for d in e.date]
e["arr_17_20"] = [off.loc[d, ["h17", "h18", "h19"]].astype(float).sum() for d in e.date]
e["year"] = e.date.dt.year
e["board_18_25"] = [on.loc[d, ["h18", "h19", "h20", "h21", "h22", "h23", "h24"]].astype(float).sum() for d in e.date]
e["arr_15_21"] = [off.loc[d, ["h15", "h16", "h17", "h18", "h19", "h20"]].astype(float).sum() for d in e.date]
e = e[(e.arr_17_20 > 0) & (e.peak_board > 0)]
# M1b 귀가 승차 비율 RR = 18~25시 승차 ÷ 15~21시 하차(같은 밤, 같은 역). 구매자는 도착은 같고 귀가 승차만 다른 역 → RR 이 φ 만큼 준다
e["log_rr"] = np.log(e.board_18_25 / e.arr_15_21)
kbo = e[e.g.isin([1, 2, 3, 4]) & ~e.holiday & e.month.between(4, 9)]
sd_rr_all = float(e.log_rr.std(ddof=1))
sd_rr_kbo = float(kbo.log_rr.std(ddof=1))
sd_pk_kbo = float(np.log(kbo.peak_board / kbo.arr_15_21).std(ddof=1))
def ols(y, cont, cats, data_):
    """y ~ 연속 공변량 + 범주 더미(numpy 최소제곱). 잔차 분산(자유도 보정), R², 계수."""
    X = [np.ones(len(data_))]
    names = ["const"]
    for c_ in cont:
        X.append(np.asarray(c_, float))
        names.append("cont")
    for c_ in cats:
        lv = sorted(data_[c_].unique())
        for l_ in lv[1:]:
            X.append((data_[c_].values == l_).astype(float))
            names.append(f"{c_}={l_}")
    X = np.column_stack(X)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ beta
    mse = float(r @ r / (len(y) - X.shape[1]))
    r2 = float(1 - (r @ r) / np.sum((y - y.mean()) ** 2))
    return {"mse": mse, "r2": r2, "beta": beta, "names": names}


ly = np.log(e.peak_board.values)
la = np.log(e.arr_17_20.values)
m0 = ols(ly, [], ["g", "month", "year"], e)
m1 = ols(ly, [la], ["g", "month", "year"], e)
m2 = ols(np.log(e.board_21_23.values), [la], ["g", "month", "year"], e)
sd_raw = float(np.std(ly, ddof=1))
sd0, sd1, sd2 = float(np.sqrt(m0["mse"])), float(np.sqrt(m1["mse"])), float(np.sqrt(m2["mse"]))
print("M1 sd raw", sd_raw, "sd | calendar", sd0, "sd | arrivals", sd1, "R2", m1["r2"], "slope", m1["beta"][1])


def n_per_arm(sd, delta):
    return int(np.ceil(2 * Z ** 2 * sd ** 2 / delta ** 2))


m1_tab = {}
for eff in (0.01, 0.02, 0.03, 0.05, 0.10, 0.15, 0.20):
    d = -np.log(1 - eff)
    m1_tab[f"{eff:.2f}"] = {"nights_per_arm_raw": n_per_arm(sd_raw, d), "nights_per_arm_calendar": n_per_arm(sd0, d),
                            "nights_per_arm_with_arrival_cov": n_per_arm(sd1, d)}
mde_m1 = {n: float(1 - np.exp(-Z * sd1 * np.sqrt(2 / n))) for n in (15, 30, 60, 100, 140)}

# ---------------------------------------------------------------- M2 ELI
store = C.engine()  # noqa: F841
from engine import data  # noqa: E402

L = data.load("linger")
nights = pd.DataFrame(L["venues"]["POI109"]["nights"])
nights["date"] = pd.to_datetime(nights["date"])
nn = nights[(nights.p_event >= 0.5) & (nights.venue_excess > 2000)].copy()
nb, ve = nn.neighbour_excess.values.astype(float), nn.venue_excess.values.astype(float)
R = nb.sum() / ve.sum()
sig_R = float(np.sqrt(np.mean((nb - R * ve) ** 2)) / np.mean(ve))     # 밤 1개당 비율 표준편차(델타)
# 부트스트랩 확인(30밤 표본)
bs = []
for _ in range(4000):
    i = rng.integers(0, len(nb), 30)
    bs.append(nb[i].sum() / ve[i].sum())
sd30_boot = float(np.std(bs))
eli_tab = {}
for dpp in (0.5, 1.0, 2.0, 3.0):
    eli_tab[f"+{dpp}pp"] = n_per_arm(sig_R, dpp / 100)
print("ELI pooled", R, "sigma per night", sig_R, "sd30 delta", sig_R / np.sqrt(30), "boot", sd30_boot)

# M2' 삼성(2) 23~01시 초과(같은 해·요일군 무행사 밤 중앙값 기준)
sam = df[(df.station == "삼성(2)") & (df.kind == "on")].set_index("date").sort_index()
sam["g"] = [6 if d in HOL else d.weekday() for d in sam.index]
sam["year"] = sam.index.year
evd = set(nights.loc[nights.p_event >= 0.5, "date"])
sam["event"] = [d in evd for d in sam.index]
sam["late"] = sam[["h23", "h24"]].astype(float).sum(axis=1)
base_s = sam[~sam.event].groupby(["year", "g"])["late"].median()
sam["ex"] = [r.late - base_s.loc[(r.year, r.g)] for _, r in sam.iterrows()]
nn["sam_ex"] = [sam.loc[d, "ex"] if d in sam.index else np.nan for d in nn.date]
nb2 = nb + nn.sam_ex.fillna(0).values
R2 = nb2.sum() / ve.sum()
sig_R2 = float(np.sqrt(np.mean((nb2 - R2 * ve) ** 2)) / np.mean(ve))
eli_ext_tab = {f"+{dpp}pp": n_per_arm(sig_R2, dpp / 100) for dpp in (0.5, 1.0, 2.0, 3.0)}
# M2'' + 봉은사(9) 23~01시(OA-22441 9호선 2·3단계 일별 시간대; 00~01시는 같은 운행일)
b9 = []
for y in (2023, 2024, 2025):
    fp = next((C.APP / "pipeline/raw/OA-22441").glob(f"*{y}1231*.csv"))
    t9 = pd.read_csv(fp, encoding="cp949", thousands=",")
    cols9 = list(t9.columns)
    t9 = t9[(t9[cols9[4]].astype(str).str.startswith("봉은사")) & (t9[cols9[5]].astype(str).str.contains("승차"))]
    t9 = t9.assign(date=pd.to_datetime(t9[cols9[1]]), late=t9["23시-24시"].astype(float) + t9["00시-01시"].astype(float))
    b9.append(t9[["date", "late"]])
b9 = pd.concat(b9).groupby("date")["late"].sum().to_frame()
b9["g"] = [6 if d in HOL else d.weekday() for d in b9.index]
b9["year"] = b9.index.year
b9["event"] = [d in evd for d in b9.index]
base9 = b9[~b9.event].groupby(["year", "g"])["late"].median()
b9["ex"] = [r.late - base9.loc[(r.year, r.g)] for _, r in b9.iterrows()]
nn["bon_ex"] = [b9.loc[d, "ex"] if d in b9.index else np.nan for d in nn.date]
nb3 = nb2 + nn.bon_ex.fillna(0).values
R3 = nb3.sum() / ve.sum()
sig_R3 = float(np.sqrt(np.mean((nb3 - R3 * ve) ** 2)) / np.mean(ve))
eli_ext9_tab = {f"+{dpp}pp": n_per_arm(sig_R3, dpp / 100) for dpp in (0.5, 1.0, 2.0, 3.0)}
print("ELI_ext9 pooled", R3, "sigma", sig_R3, "n bon", nn.bon_ex.notna().sum())


# M2-v2: 엔진 23ee441 의 송파 골목이 내보내는 역(잠실나루(2)·석촌(8)·송파(8) [OA-12921], 석촌(9)·석촌고분(9)·삼전(9)·
# 송파나루(9) [OA-22441]) 23~01시 초과를 기존 인근 역(잠실새내·잠실)에 더한다
def late_excess_12921(st):
    t = df[(df.station == st) & (df.kind == "on")].set_index("date").sort_index()
    t = t.assign(late=t[["h23", "h24"]].astype(float).sum(axis=1))
    return t["late"]


def late_excess_9(name):
    out = []
    for y in (2023, 2024, 2025):
        fp = next((C.APP / "pipeline/raw/OA-22441").glob(f"*{y}1231*.csv"))
        t9 = pd.read_csv(fp, encoding="cp949", thousands=",")
        c9 = list(t9.columns)
        t9 = t9[(t9[c9[4]].astype(str) == name) & (t9[c9[5]].astype(str).str.contains("승차"))]
        out.append(pd.Series(t9["23시-24시"].astype(float).values + t9["00시-01시"].astype(float).values,
                             index=pd.to_datetime(t9[c9[1]])))
    return pd.concat(out).groupby(level=0).sum()


def to_excess(series):
    f_ = series.to_frame("late")
    f_["g"] = [6 if d in HOL else d.weekday() for d in f_.index]
    f_["year"] = f_.index.year
    f_["event"] = [d in evd for d in f_.index]
    b_ = f_[~f_.event].groupby(["year", "g"])["late"].median()
    return pd.Series([r.late - b_.loc[(r.year, r.g)] for _, r in f_.iterrows()], index=f_.index)


V2_12921 = ["잠실나루(2)", "석촌(8)", "송파(8)"]
V2_9 = ["석촌", "석촌고분", "삼전", "송파나루"]
add_v2 = np.zeros(len(nn))
v2_station_means = {}
for st in V2_12921:
    ex_ = to_excess(late_excess_12921(st))
    vals = np.array([ex_.get(d, np.nan) for d in nn.date], float)
    v2_station_means[st] = float(np.nanmean(vals))
    add_v2 += np.nan_to_num(vals)
for st in V2_9:
    ex_ = to_excess(late_excess_9(st))
    vals = np.array([ex_.get(d, np.nan) for d in nn.date], float)
    v2_station_means[st + "(9)"] = float(np.nanmean(vals))
    add_v2 += np.nan_to_num(vals)
nb4 = nb + add_v2
R4 = nb4.sum() / ve.sum()
sig_R4 = float(np.sqrt(np.mean((nb4 - R4 * ve) ** 2)) / np.mean(ve))
eli_v2_tab = {f"+{dpp}pp": n_per_arm(sig_R4, dpp / 100) for dpp in (0.5, 1.0, 2.0, 3.0)}
print("ELI_v2 pooled", R4, "sigma", sig_R4, v2_station_means)
print("ELI_ext pooled", R2, "sigma", sig_R2)

# ---------------------------------------------------------------- M3 골목 21~24시 매출(분기)
def load_sales(path):
    s = pd.read_csv(path, encoding="cp949", usecols=["기준_년분기_코드", "상권_구분_코드_명", "상권_코드",
                                                      "시간대_21~24_매출_금액", "당월_매출_금액"])
    s = s[s["상권_구분_코드_명"] == "골목상권"]
    return s.groupby(["기준_년분기_코드", "상권_코드"])[["시간대_21~24_매출_금액", "당월_매출_금액"]].sum()


ev_raw = C.PROJECT / "research/evidence/raw"
s24 = load_sales(ev_raw / "OA-15572_2024/sales_2024.csv")
s25 = load_sales(ev_raw / "OA-15572_2025/sales_2025.csv")
rows = []
for q in (1, 2, 3, 4):
    a = s24.xs(20240 + q, level=0)["시간대_21~24_매출_금액"]
    b = s25.xs(20250 + q, level=0)["시간대_21~24_매출_금액"]
    j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    j = j[(j.a > 5e7) & (j.b > 5e7)]          # 분기 야간 매출 5천만 원 이상(작은 상권 잡음 제외)
    rows.append(np.log(j.b / j.a) - np.median(np.log(j.b / j.a)))
yoy = pd.concat(rows)
sd_alley = float(np.std(yoy, ddof=1))
sd_alley_robust = float(1.4826 * np.median(np.abs(yoy - np.median(yoy))))
# 합성통제는 사전 적합으로 잡음을 줄인다(가정: 잔차 표준편차 = 전년 대비 산포의 60%)
sc_tab = {}
for k_al in (1, 4, 8):
    for red in (1.0, 0.6):
        se = sd_alley_robust * red / np.sqrt(k_al)
        sc_tab[f"alleys{k_al}_noise{red}"] = {"mde_pct_one_quarter": float(np.exp(Z * se) - 1)}
print("alley yoy sd", sd_alley, "robust", sd_alley_robust, len(yoy))

# ---------------------------------------------------------------- M4 구매자 단위
mc = pd.read_csv(C.OUT / "mc_draws.csv.gz")
mm = mc[mc.scenario == "main_concert"].groupby("adoption")[["base_buyer_in_peak", "nch_buyer_in_peak"]].median()
p0 = float(mm.base_buyer_in_peak.median())
p1 = float(mm.nch_buyer_in_peak.median())
ICC, M = 0.05, 100


def n_prop(p0_, p1_):
    pb = (p0_ + p1_) / 2
    return (stats.norm.ppf(0.975) * np.sqrt(2 * pb * (1 - pb)) + stats.norm.ppf(0.8) * np.sqrt(
        p0_ * (1 - p0_) + p1_ * (1 - p1_))) ** 2 / (p0_ - p1_) ** 2


n_ind = n_prop(p0, p1)
deff = 1 + (M - 1) * ICC
buyer_tab = {"p_control": p0, "p_treated_main": p1, "n_buyers_per_arm_individual": float(n_ind),
             "design_effect": deff, "n_buyers_per_arm_clustered": float(n_ind * deff),
             "nights_per_arm_at_100_buyers": float(np.ceil(n_ind * deff / M))}
# 보수적: 고베형 순응
mk = mc[mc.scenario == "kobe_concert"].groupby("adoption")[["nch_buyer_in_peak"]].median()
p1k = float(mk.nch_buyer_in_peak.median())
buyer_tab["p_treated_kobe"] = p1k
buyer_tab["nights_per_arm_kobe"] = float(np.ceil(n_prop(p0, p1k) * deff / M))

# ---------------------------------------------------------------- 채택률 → 필요한 밤 수(M1, MC 효과 사용)
MAIN, KOBE = "main_baseball", "kobe_baseball"            # RR 잡음은 평일 프로야구 밤이라 효과도 프로야구 퇴장 분포로
eff_by_a = mc[mc.scenario == MAIN].groupby("adoption")["red_peak60"].median()
eff_by_a_k = mc[mc.scenario == KOBE].groupby("adoption")["red_peak60"].median()
need = {}
for a, eff in eff_by_a.items():
    d = -np.log(1 - max(eff, 1e-4))
    need[f"{a:.3f}"] = {"effect_peak_hour": float(eff), "nights_per_arm": n_per_arm(sd1, d),
                        "effect_kobe": float(eff_by_a_k.get(a, np.nan)),
                        "nights_per_arm_kobe": n_per_arm(sd1, -np.log(1 - max(eff_by_a_k.get(a, 1e-4), 1e-4)))}
fol = mc[mc.scenario == MAIN].groupby("adoption")["red_total"].median()
fol_k = mc[mc.scenario == KOBE].groupby("adoption")["red_total"].median()
fol_c = mc[mc.scenario == "main_concert"].groupby("adoption")["red_total"].median()
need_rr = {f"{a:.3f}": {"effect_rr": float(f_), "nights_per_arm_kbo": n_per_arm(sd_rr_kbo, -np.log(1 - f_)),
                        "nights_per_arm_all_events": n_per_arm(sd_rr_all, -np.log(1 - fol_c[a])),
                        "effect_rr_concert": float(fol_c[a]),
                        "effect_rr_kobe": float(fol_k[a]),
                        "nights_per_arm_kbo_kobe": n_per_arm(sd_rr_kbo, -np.log(1 - fol_k[a]))}
           for a, f_ in fol.items()}
# v3: K2 eli_dest(linger.json eli_dest_meta) 의 밤당 표준편차로 검출 밤 수
EDM = L["venues"]["POI109"].get("eli_dest_meta") or {}
SD_DEST = float((EDM.get("per_night_sd") or {}).get("sd", 0.02))
SD_DEST_R = float((EDM.get("per_night_sd") or {}).get("sd_robust", 0.00826))
ed_main = mc[mc.scenario == "main_concert"].groupby("adoption")["d_eli_dest_pp"].median()
ed_kobe = mc[mc.scenario == "kobe_concert"].groupby("adoption")["d_eli_dest_pp"].median()
need_dest = {f"{a:.3f}": {"lift_pp": float(v), "lift_pp_kobe": float(ed_kobe.get(a, np.nan)),
                          "nights_per_arm_sd": n_per_arm(SD_DEST, max(v, 1e-3) / 100),
                          "nights_per_arm_sd_robust": n_per_arm(SD_DEST_R, max(v, 1e-3) / 100),
                          "nights_per_arm_sd_kobe": n_per_arm(SD_DEST, max(ed_kobe.get(a, 1e-3), 1e-3) / 100)}
             for a, v in ed_main.items()}
eli_eff = mc[mc.scenario == "main_concert"].groupby("adoption")[["d_eli_nb_pp", "d_eli_v1_pp", "d_eli_v2_pp"]].median()
need_eli = {f"{a:.3f}": {"d_eli_pp": float(r.d_eli_nb_pp), "d_eli_v1_pp": float(r.d_eli_v1_pp),
                         "d_eli_v2_pp": float(r.d_eli_v2_pp),
                         "nights_per_arm_eli_v2": n_per_arm(sig_R4, max(abs(r.d_eli_v2_pp), 1e-3) / 100)}
            for a, r in eli_eff.iterrows()}

season = {"jamsil_detected_nights_by_year": {str(k): int(v) for k, v in nights[nights.p_event >= 0.5].groupby(
    nights.date.dt.year).size().items()},
    "jamsil_nights_S_ge_2000_by_year": {str(k): int(v) for k, v in nn.groupby(nn.date.dt.year).size().items()}}
out = {"M1_peak_hour": {"n_nights": int(len(e)), "sd_log_raw": sd_raw, "sd_log_calendar": sd0,
                        "sd_log_with_arrival_cov": sd1, "sd_log_21_23_with_cov": sd2, "R2_with_cov": m1["r2"],
                        "arrival_slope": float(m1["beta"][1]), "nights_per_arm": m1_tab,
                        "mde_by_nights_per_arm": mde_m1, "label": "실측 OA-12921 (2023~2025 잠실 감지 밤, 서지 ≥ 2,000)"},
       "M1b_return_ratio": {"definition": "log(행사장 역 18~25시 승차 ÷ 15~21시 하차), 같은 밤",
                             "sd_log_all_events": sd_rr_all, "n_all": int(len(e)), "sd_log_kbo_weekday": sd_rr_kbo,
                             "n_kbo_weekday": int(len(kbo)), "sd_log_peak_over_arrivals_kbo": sd_pk_kbo,
                             "nights_per_arm_5pct_kbo": n_per_arm(sd_rr_kbo, -np.log(0.95)),
                             "nights_per_arm_5pct_all": n_per_arm(sd_rr_all, -np.log(0.95)),
                             "nights_per_arm_by_adoption": need_rr,
                             "label": "실측 OA-12921 (KBO 평일 = 4~9월 화~금 비공휴일 감지 밤)"},
       "M2_ELI": {"pooled": float(R), "sigma_per_night": sig_R, "sd_30_nights_delta": sig_R / np.sqrt(30),
                  "sd_30_nights_boot": sd30_boot, "nights_per_arm": eli_tab, "n_nights": int(len(nn)),
                  "label": "실측 linger v2 (OA-12921 + OA-22441)"},
       "M2_ELI_ext_samsung": {"pooled": float(R2), "sigma_per_night": sig_R2, "nights_per_arm": eli_ext_tab,
                              "label": "실측(삼성(2) 23~01시 초과 추가, OA-12921)"},
       "M2_ELI_ext9_samsung_bongeunsa": {"pooled": float(R3), "sigma_per_night": sig_R3, "nights_per_arm": eli_ext9_tab,
                                          "label": "실측(+삼성(2) OA-12921, +봉은사(9) OA-22441 23~01시 초과)"},
       "M2_ELI_v2_songpa": {"pooled": float(R4), "sigma_per_night": sig_R4, "nights_per_arm": eli_v2_tab,
                             "stations": ["잠실새내(2)", "잠실(2)", "잠실(8)"] + V2_12921 + [x + "(9)" for x in V2_9],
                             "station_mean_late_excess": v2_station_means,
                             "label": "실측(OA-12921 + OA-22441, 엔진 23ee441 송파 골목이 내보내는 역)"},
       "M2_ELI_dest_K2": {"source": "app/data/linger.json venues.POI109.eli_dest(_meta) (K2)", "stations": EDM.get("neighbour_stations"),
                           "station_weights": EDM.get("station_weights"), "baseline_eli": EDM.get("eli"), "baseline_ci": EDM.get("ci"),
                           "per_night_sd": SD_DEST, "per_night_sd_robust": SD_DEST_R,
                           "nights_per_arm_K2": EDM.get("nights_per_arm"), "by_adoption": need_dest},
       "M3_alley_sales": {"n_alley_quarters": int(len(yoy)), "sd_log_yoy": sd_alley, "sd_log_yoy_robust": sd_alley_robust,
                          "synthetic_control_mde": sc_tab, "label": "실측 OA-15572 2024→2025 골목상권, 합성통제 잡음 감소 60%는 가정"},
       "M4_buyer_level": buyer_tab, "nights_needed_by_adoption_M1": need, "eli_effect_by_adoption": need_eli,
       "season_supply": season, "alpha": 0.05, "power": 0.8, "ICC_assumed": ICC, "buyers_per_night_assumed": M}
C.dump(out, "power.json")

fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
ax = axes[0]
effs = np.linspace(0.01, 0.30, 100)
for sd, lab, col in ((sd0, "피크 1시간: 달력 보정만", C.GRAY_MARK), (sd1, "피크 1시간: + 도착 관객 공변량", C.BLUE),
                     (sd_rr_all, "귀가 승차 비율 RR(모든 행사)", C.AQUA), (sd_rr_kbo, "귀가 승차 비율 RR(KBO 평일)", C.PURPLE)):
    ax.plot(effs * 100, [n_per_arm(sd, -np.log(1 - x)) for x in effs], color=col, lw=2, label=lab)
ax.axhline(70, color=C.MUTED, ls=":")
ax.text(0.5, 45, "한 시즌 잠실 행사 밤 약 140 → 군당 70", ha="left", fontsize=8, color=C.TEXT2)
for a, r in need.items():
    if float(a) in (0.03, 0.10, 0.20, 0.30):
        ax.plot(100 * r["effect_peak_hour"], r["nights_per_arm"], "o", color=C.ORANGE)
        ax.annotate(f"채택 {float(a):.0%}", (100 * r["effect_peak_hour"], r["nights_per_arm"]), fontsize=8,
                    xytext=(4, 4), textcoords="offset points")
ax.set_yscale("log")
ax.set_xlabel("행사장 역 지표 감소 (%)")
ax.set_ylabel("필요한 행사 밤 수(군당)")
ax.set_title("A. 역 피크 감소 검출에 필요한 밤 수 (α=0.05, 80%)")
ax.legend(fontsize=8)
ax = axes[1]
dpps = np.linspace(0.3, 4, 100)
ax.plot(dpps, [n_per_arm(sig_R, d / 100) for d in dpps], color=C.BLUE, lw=2, label="ELI(잠실새내·잠실)")
ax.plot(dpps, [n_per_arm(sig_R2, d / 100) for d in dpps], color=C.AQUA, lw=2, label="확장 ELI(+삼성(2))")
ax.plot(dpps, [n_per_arm(sig_R3, d / 100) for d in dpps], color=C.PURPLE, lw=2, label="확장 ELI v1(+삼성(2)+봉은사(9))")
ax.plot(dpps, [n_per_arm(sig_R4, d / 100) for d in dpps], color=C.ORANGE, lw=2, label="ELI v2(송파 골목 역 7곳 추가)")
ax.axvline(1.0, color=C.MUTED, ls=":")
ax.set_yscale("log")
ax.set_xlabel("ELI 증가 (%p)")
ax.set_ylabel("필요한 행사 밤 수(군당)")
ax.set_title("B. 체류 지표(ELI) 증가 검출")
ax.legend(fontsize=8)
fig.suptitle("과제 4. 검정력 (밤 사이 잡음 = 실측 OA-12921·linger v2)", fontsize=12)
C.save(fig, "fig06_power.png")
print({k: v for k, v in out.items() if k not in ("nights_needed_by_adoption_M1",)})
print(need)
