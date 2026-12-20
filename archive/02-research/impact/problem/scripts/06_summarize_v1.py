"""요약: 용량–반응 표·그림, 이론 대 몬테카를로 대조, 최소 유효 채택률, 반증 가능한 예측, results.json."""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

import common as C  # noqa: E402

C.style()
import matplotlib.pyplot as plt  # noqa: E402

mc = pd.read_csv(C.OUT / "mc_draws.csv.gz")
cal = C.load_json("calibration.json")
thq = C.load_json("theory_queue_vickrey.json")
ths = C.load_json("theory_shareability.json")
pw = C.load_json("power.json")
ADOPT = sorted(mc.adoption.unique())
SC_LAB = {"main": "주 시나리오(순응 Beta(12,4), 평균 0.75)", "kobe": "고베 보정(순응 Beta(9,12), 평균 0.43)",
          "full": "완전 순응(엔진 가정, c=1)", "simbase": "시뮬레이터 기준선 그대로(재보정 안 함) + 순응 Beta(12,4)"}


def q3(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return [None, None, None]
    return [float(np.percentile(x, 50)), float(np.percentile(x, 5)), float(np.percentile(x, 95))]


QNIGHT = 200   # '줄이 생긴 밤' 판정: 기준선 최대 줄 > 200명
METRICS = {
    "red_peak15": "행사장 역 15분 피크 승차 감소율",
    "red_peak60": "행사장 역 피크 1시간 승차 감소율",
    "follow_share_of_pop": "행사장 역 이용 관객 중 N차로 동선을 실제로 따른 비율 φ",
    "nch_buyer_in_peak": "구매자 중 기준선 피크 15분 창에 행사장 역 진입 비율(N차로)",
    "base_buyer_in_peak": "같은 지표(기준선)",
    "d_gini": "골목 방문 지니 변화(엔진 사용 골목 4곳)",
    "nch_disp_share": "골목 방문 중 확산 골목(잠실새내 제외) 비중",
    "match_follow_engine_density": "동승 성사율(따른 구매자 중, 엔진 밀도)",
    "match_follow_real_density": "동승 성사율(따른 구매자 중, 실제 구매자 수로 밀도 보정)",
    "d_eli_pp": "ELI 변화 %p(기존 정의: 잠실새내·잠실)",
    "d_eli_ext_pp": "확장 ELI 변화 %p(+삼성(2))",
    "d_eli_ext9_pp": "확장 ELI 변화 %p(+삼성(2)+봉은사(9))",
    "red_approach_peak": "역 접근 군중(보행+줄+광장) 피크 감소율",
    "reject_share": "골목 정원 초과로 돌아간 순응 구매자 비율",
    "lasttrain_risk_planned_share": "미성사 순응 구매자 중 그 역 주말 막차 이후 승차 비율(엔진 시계)",
    "B_real": "행사 1회 실제 구매자 수 B",
}
dose = {}
for sc in SC_LAB:
    m = mc[mc.scenario == sc]
    dose[sc] = {}
    for a in ADOPT:
        x = m[m.adoption == a]
        qn = x[x.base_qmax > QNIGHT]
        row = {k: q3(x[k]) for k in METRICS}
        row.update({"n_draws": int(len(x)), "share_nights_with_queue": float((x.base_qmax > QNIGHT).mean()),
                    "queue_nights": {"n": int(len(qn)), "red_qmax": q3(qn.red_qmax), "red_wmax": q3(qn.red_wmax),
                                     "red_qpm": q3(qn.red_qpm), "base_qmax": q3(qn.base_qmax),
                                     "base_wmax": q3(qn.base_wmax), "nch_wmax": q3(qn.nch_wmax),
                                     "p_cleared": float((qn.nch_qmax < 50).mean()) if len(qn) else None},
                    "fruin": {"p_base_LOS_E": float((x.base_pm_E > 0).mean()), "p_nch_LOS_E": float((x.nch_pm_E > 0).mean()),
                              "p_base_seoul_severe": float((x.base_pm_S > 0).mean()),
                              "p_nch_seoul_severe": float((x.nch_pm_S > 0).mean()),
                              "pm_E_mean_base": float(x.base_pm_E.mean()), "pm_E_mean_nch": float(x.nch_pm_E.mean())}})
        dose[sc][f"{a:.3f}"] = row

# 엔진 그대로(시뮬레이터 지표) — ev-002, ev-001
eng = {}
for ev_ in ("ev-002", "ev-001"):
    R = pickle.load(open(C.OUT / f"engine_runs_{ev_}.pkl", "rb"))
    eng[ev_] = {"venue_station": R["meta"]["venue_station"], "by_adoption": {}}
    by: dict = {}
    for r in R["runs"]:
        by.setdefault(r["adoption"], []).append(r)
    for a, rs in sorted(by.items()):
        eng[ev_]["by_adoption"][f"{a:.3f}"] = {
            "station_peak_15min_pct": q3([-r["metrics"]["station_peak_15min_pct"] for r in rs]),
            "anchor_peak_pct": q3([-r["metrics"]["anchor_peak_pct"] for r in rs]),
            "alley_gini_delta": q3([r["metrics"]["alley_gini"] for r in rs]),
            "ride_match_rate_all": q3([r["nch_metrics"]["ride_match_rate"] for r in rs]),
            "match_among_adopters": q3([r["nch"]["matched"][r["nch"]["adopter"]].mean() for r in rs]),
            "n_adopters": q3([r["nch_metrics"]["n_adopters"] for r in rs]),
            "avg_saving_won": q3([r["nch_metrics"]["avg_saving_won"] for r in rs]), "n_seeds": len(rs)}
    eng[ev_]["engine_state"] = R["meta"]["engine_state_start"]

# ---------------------------------------------------------------- 이론(유체) 대 몬테카를로: 같은 밤 조건으로 재계산
P = cal["params"]


def f_mass(pe, k, th):
    t = np.arange(-90, 331, 1.0)

    def cdf(x):
        ce = np.clip((x + 60) / 60, 0, 1)
        cm = np.where(x > 5, stats.gamma.cdf(np.maximum(x - 5, 0), k, scale=th), 0)
        return pe * ce + (1 - pe) * cm
    f = cdf(t + 1) - cdf(t)
    return f / f.sum()


def qmax(arr, mu):
    q = 0.0
    best = 0.0
    for a in arr:
        q = max(0.0, q + a - mu)
        best = max(best, q)
    return best


cmp_rows = []
sub = mc[(mc.scenario == "main") & (mc.base_qmax > QNIGHT)]
for _, r in sub.iterrows():
    f = f_mass(r.pe, P["k"], r.theta)
    mu = r.mu_per_h / 60 - 4.0
    q0 = qmax(r.S * f + 4.0, mu)
    q1 = qmax((1 - r.follow_share_of_pop) * r.S * f + 4.0, mu)
    if q0 > 1:
        lp = (r.S * f).max() + 4.0
        cf = None
        if lp > mu:
            ph = r.follow_share_of_pop
            cf = 1 - max(0, (1 - ph) * lp - mu) ** 2 / ((1 - ph) * (lp - mu) ** 2)
        cmp_rows.append({"adoption": r.adoption, "phi": r.follow_share_of_pop, "mc_red_qmax": r.red_qmax,
                         "fluid_red_qmax": 1 - q1 / q0, "triangle_red_qmax": cf,
                         "vickrey_red_queue_cost": 1 - (1 - r.follow_share_of_pop) ** 2, "mc_red_qpm": r.red_qpm})
cmpd = pd.DataFrame(cmp_rows)
cmp_sum = {"n": int(len(cmpd)), "spearman_mc_vs_fluid": float(stats.spearmanr(cmpd.mc_red_qmax, cmpd.fluid_red_qmax)[0]),
           "median_ratio_mc_over_fluid": float(np.median(cmpd.mc_red_qmax / cmpd.fluid_red_qmax.clip(lower=1e-3))),
           "median_abs_diff_pp": float(100 * np.median(np.abs(cmpd.mc_red_qmax - cmpd.fluid_red_qmax))),
           "median_leverage_mc": float(np.median(cmpd.mc_red_qmax / cmpd.phi)),
           "median_leverage_fluid": float(np.median(cmpd.fluid_red_qmax / cmpd.phi)),
           "median_leverage_triangle": float(np.nanmedian(cmpd.triangle_red_qmax.astype(float) / cmpd.phi)),
           "median_leverage_qpm_mc": float(np.median(cmpd.mc_red_qpm / cmpd.phi)),
           "vickrey_leverage_queue_cost": 2.0}
print(cmp_sum)

# ---------------------------------------------------------------- 최소 유효 채택률
def min_adopt(sc, key, thr, stat=0, sign=1, sub_key=None):
    for a in ADOPT:
        row = dose[sc][f"{a:.3f}"]
        v = row[sub_key][key][stat] if sub_key else row[key][stat]
        if v is not None and sign * v >= sign * thr:
            return float(a)
    return None


thr = {
    "peak15_-5%_median": {s: min_adopt(s, "red_peak15", 0.05) for s in ("main", "kobe", "full")},
    "peak15_-10%_median": {s: min_adopt(s, "red_peak15", 0.10) for s in ("main", "kobe", "full")},
    "peak15_-10%_p5": {s: min_adopt(s, "red_peak15", 0.10, stat=1) for s in ("main", "kobe", "full")},
    "queue_max_-25%_median(queue nights)": {s: min_adopt(s, "red_qmax", 0.25, sub_key="queue_nights") for s in ("main", "kobe", "full")},
    "queue_max_-50%_median(queue nights)": {s: min_adopt(s, "red_qmax", 0.50, sub_key="queue_nights") for s in ("main", "kobe", "full")},
    "eli_ext_+1pp_median": {s: min_adopt(s, "d_eli_ext_pp", 1.0) for s in ("main", "kobe", "full")},
    "eli_ext9_+1pp_median": {s: min_adopt(s, "d_eli_ext9_pp", 1.0) for s in ("main", "kobe", "full")},
    "ride_match_>=65%_real_density_median": {s: min_adopt(s, "match_follow_real_density", 0.65) for s in ("main", "kobe", "full")},
    "alley_reject_p95_>5%": {s: min_adopt(s, "reject_share", 0.05, stat=2) for s in ("main", "kobe", "full")},
}
# 줄을 없애는 데 필요한 φ*(이론): 1 − μ/λ_peak
phi_star = []
for row in thq["queue"]:
    lp = row["lam_peak_per_min"] + 4.0
    mu = (11520 / 60.0) if row["mu"].startswith("μ_low") else (18966 / 60.0)
    ps = max(0.0, 1 - mu / lp)
    phi_star.append({"S": row["S"], "mu": row["mu"], "phi_star": ps, "adoption_at_c075": ps / 0.75 if ps > 0 else 0.0})
# 검출 가능(한 시즌, 군당 ≤ 70밤)
rr = pw["M1b_return_ratio"]["nights_per_arm_by_adoption"]
detect = {"RR_kbo_<=70_nights_per_arm": next((float(a) for a, v in rr.items() if v["nights_per_arm_kbo"] <= 70), None),
          "RR_kbo_<=30_nights_per_arm": next((float(a) for a, v in rr.items() if v["nights_per_arm_kbo"] <= 30), None),
          "RR_all_events_<=70": next((float(a) for a, v in rr.items() if v["nights_per_arm_all_events"] <= 70), None),
          "RR_kbo_kobe_<=70": next((float(a) for a, v in rr.items() if v["nights_per_arm_kbo_kobe"] <= 70), None),
          "peak_hour_with_cov_<=70": next((float(a) for a, v in pw["nights_needed_by_adoption_M1"].items()
                                           if v["nights_per_arm"] <= 70), None)}
thr["detectable_within_season"] = detect
thr["phi_star_to_clear_queue"] = phi_star
print(thr)

# ---------------------------------------------------------------- 반증 가능한 예측
def fmt(v, pct=True, d=1):
    if v is None:
        return "-"
    return f"{100 * v:.{d}f}%" if pct else f"{v:.{d}f}"


def band(sc, a, key, sub_key=None, pct=True, d=1, scale=1.0):
    row = dose[sc][f"{a:.3f}"]
    v = row[sub_key][key] if sub_key else row[key]
    if v[0] is None:
        return "-"
    if pct:
        return f"{100 * v[0] * scale:.{d}f}% [{100 * v[1] * scale:.{d}f}, {100 * v[2] * scale:.{d}f}]"
    return f"{v[0] * scale:.{d}f} [{v[1] * scale:.{d}f}, {v[2] * scale:.{d}f}]"


preds = []
for a, nights in ((0.03, 60), (0.10, 30), (0.20, 30)):
    rrv = rr[f"{a:.3f}"]
    preds.append({"id": f"P-RR-{int(a * 100)}", "adoption": a, "nights": nights,
                  "metric": "귀가 승차 비율 RR = 종합운동장(2) 18~25시 승차 ÷ 15~21시 하차 (처치 밤 vs 대조 밤)",
                  "prediction": f"−{band('main', a, 'follow_share_of_pop')}",
                  "kobe": f"−{band('kobe', a, 'follow_share_of_pop')}",
                  "detectable": f"KBO 평일 밤 군당 {rrv['nights_per_arm_kbo']}밤 필요(주 시나리오)",
                  "data": "OA-12921(사후 확정, 1~8호선) + 수집기 citydata 10분 승차(당일)"})
for a in (0.03, 0.10, 0.20):
    preds.append({"id": f"P-Q-{int(a * 100)}", "adoption": a, "nights": "줄이 생긴 밤",
                  "metric": "행사장 역 최대 대기 인원(줄이 생긴 밤, 개찰 계수기·CCTV 인파 계수)",
                  "prediction": f"−{band('main', a, 'red_qmax', sub_key='queue_nights')}",
                  "kobe": f"−{band('kobe', a, 'red_qmax', sub_key='queue_nights')}",
                  "detectable": "공공데이터로는 직접 측정 불가(시간 단위). 서울교통공사 게이트 5분 자료·CCTV 인파 계수 협약 필요",
                  "data": "서울교통공사 협약 자료, 서울시 인파감지 CCTV"})
for a in (0.03, 0.10):
    preds.append({"id": f"P-B-{int(a * 100)}", "adoption": a, "nights": 6,
                  "metric": "구매자 중 피크 15분 창 행사장 역 진입 비율(처치 B vs 대조 A 밤)",
                  "prediction": f"{band('main', a, 'base_buyer_in_peak')} → {band('main', a, 'nch_buyer_in_peak')}",
                  "kobe": f"→ {band('kobe', a, 'nch_buyer_in_peak')}",
                  "detectable": f"군당 {int(pw['M4_buyer_level']['nights_per_arm_at_100_buyers'])}밤(밤당 100명, ICC 0.05 가정)",
                  "data": "서비스 로그(체크인·QR) + 교통카드 승차 시각 동의 수집"})
for a in (0.01, 0.03, 0.10):
    preds.append({"id": f"P-M-{int(a * 100)}", "adoption": a, "nights": 10,
                  "metric": "동승 성사율(동선을 따른 구매자 중)",
                  "prediction": band("main", a, "match_follow_real_density"),
                  "kobe": band("kobe", a, "match_follow_real_density"),
                  "detectable": "서비스 로그로 직접 측정. 밤별 산포 기준 밤 10회 평균의 95% 폭 약 ±6%p",
                  "data": "서비스 로그(그룹 편성·탑승 확인)"})
for a in (0.075, 0.10):
    preds.append({"id": f"P-ELI9-{int(a * 1000) / 10:g}", "adoption": a, "nights": 140,
                  "metric": "확장 ELI(잠실새내·잠실·삼성(2)·봉은사(9) 23~01시 초과 ÷ 행사장 21~23시 초과)",
                  "prediction": f"+{band('main', a, 'd_eli_ext9_pp', pct=False, d=2)}%p",
                  "kobe": f"+{band('kobe', a, 'd_eli_ext9_pp', pct=False, d=2)}%p",
                  "detectable": f"+1%p 검출에 군당 {pw['M2_ELI_ext9_samsung_bongeunsa']['nights_per_arm']['+1.0pp']}밤",
                  "data": "OA-12921 + OA-22441(9호선 2·3단계)"})
for a in (0.10, 0.20):
    preds.append({"id": f"P-ELI-{int(a * 100)}", "adoption": a, "nights": 140,
                  "metric": "확장 ELI(잠실새내·잠실·삼성(2) 23~01시 초과 ÷ 행사장 21~23시 초과)",
                  "prediction": f"+{band('main', a, 'd_eli_ext_pp', pct=False, d=2)}%p",
                  "kobe": f"+{band('kobe', a, 'd_eli_ext_pp', pct=False, d=2)}%p",
                  "detectable": f"+1%p 검출에 군당 {pw['M2_ELI_ext_samsung']['nights_per_arm']['+1.0pp']}밤 → 한 시즌으로는 방향 확인만",
                  "data": "OA-12921(+OA-22441 9호선)"})
preds.append({"id": "P-ELI-0", "adoption": "모든 수준", "nights": "-", "metric": "기존 ELI(잠실새내·잠실만)",
              "prediction": f"오르지 않는다(채택 10%에서 {band('main', 0.10, 'd_eli_pp', pct=False, d=2)}%p)",
              "kobe": "-", "detectable": "엔진의 확산 골목(삼성역·봉은사역·포스코사거리)이 기존 ELI 인근 역 밖이고, 성사된 구매자는 택시로 간다",
              "data": "OA-12921"})

# ---------------------------------------------------------------- 그림: 용량–반응
fig, axes = plt.subplots(2, 2, figsize=(13, 9))
xs = np.array(ADOPT) * 100
cols = {"main": C.BLUE, "kobe": C.ORANGE, "full": C.TEXT2, "simbase": C.PURPLE}
ax = axes[0, 0]
for sc in ("full", "main", "kobe"):
    v = np.array([dose[sc][f"{a:.3f}"]["red_peak15"] for a in ADOPT], float)
    ax.plot(xs, 100 * v[:, 0], color=cols[sc], lw=2, label=SC_LAB[sc].split("(")[0])
    ax.fill_between(xs, 100 * v[:, 1], 100 * v[:, 2], color=cols[sc], alpha=0.15)
ev2 = np.array([eng["ev-002"]["by_adoption"][f"{a:.3f}"]["station_peak_15min_pct"] for a in ADOPT], float)
ax.plot(xs, 100 * ev2[:, 0], ":", color=C.MUTED, lw=2, label="엔진 그대로(기준선 재보정 안 함, c=1)")
ax.axhline(10, color=C.RED, lw=0.8, ls="--")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title("A. 행사장 역 15분 피크 승차 감소 (90% 구간)")
ax.legend(fontsize=8)
ax = axes[0, 1]
for sc in ("full", "main", "kobe", "simbase"):
    v = np.array([dose[sc][f"{a:.3f}"]["queue_nights"]["red_qmax"] for a in ADOPT], float)
    ax.plot(xs, 100 * v[:, 0], color=cols[sc], lw=2, label=SC_LAB[sc].split("(")[0])
    if sc == "main":
        ax.fill_between(xs, 100 * v[:, 1], 100 * v[:, 2], color=cols[sc], alpha=0.15)
v = np.array([dose["main"][f"{a:.3f}"]["queue_nights"]["red_qpm"] for a in ADOPT], float)
ax.plot(xs, 100 * v[:, 0], "--", color=C.BLUE, lw=1.5, label="주 시나리오: 줄 인·분")
ph = np.array([dose["main"][f"{a:.3f}"]["follow_share_of_pop"][0] for a in ADOPT])
ax.plot(xs, 100 * (1 - (1 - ph) ** 2), ":", color=C.AQUA, lw=2, label="Vickrey 균형(재조정 반영): 1-(1-φ)²")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title(f"B. 줄이 생긴 밤(기준선 최대 줄 > {QNIGHT}명) 최대 대기 인원 감소")
ax.legend(fontsize=7)
ax = axes[1, 0]
for sc in ("main", "kobe", "full"):
    v = np.array([dose[sc][f"{a:.3f}"]["match_follow_real_density"] for a in ADOPT], float)
    ax.plot(xs, 100 * v[:, 0], color=cols[sc], lw=2, label=SC_LAB[sc].split("(")[0])
    ax.fill_between(xs, 100 * v[:, 1], 100 * v[:, 2], color=cols[sc], alpha=0.12)
ax.axhline(65, color=C.MUTED, ls=":")
ax.text(29, 66, "사업계획 가정 65%", ha="right", fontsize=8, color=C.TEXT2)
ax.axhline(20.8, color=C.RED, ls=":")
ax.text(29, 22, "나가오카 실시간 20.8%", ha="right", fontsize=8, color=C.RED)
ax.set_ylim(0, 100)
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("동승 성사율 (%)")
ax.set_title("C. 동승 성사율(따른 구매자 중, 실제 구매자 수 밀도 보정)")
ax.legend(fontsize=8)
ax = axes[1, 1]
for key, lab, col in (("d_eli_ext_pp", "확장 ELI(+삼성(2)) %p", C.AQUA), ("d_eli_ext9_pp", "확장 ELI(+삼성+봉은사(9)) %p", C.PURPLE),
                      ("d_eli_pp", "기존 ELI %p", C.RED)):
    v = np.array([dose["main"][f"{a:.3f}"][key] for a in ADOPT], float)
    ax.plot(xs, v[:, 0], color=col, lw=2, label=lab)
    ax.fill_between(xs, v[:, 1], v[:, 2], color=col, alpha=0.12)
ax.axhline(1.0, color=C.MUTED, ls=":")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("%p")
ax2 = ax.twinx()
v = np.array([dose["main"][f"{a:.3f}"]["nch_disp_share"] for a in ADOPT], float)
ax2.plot(xs, 100 * v[:, 0], "--", color=C.BLUE, lw=1.5, label="확산 골목 방문 비중(%)")
ax2.set_ylabel("확산 골목 방문 비중 (%)")
ax2.grid(False)
ax.set_title("D. 체류 지표(ELI)와 확산 골목 비중 (주 시나리오)")
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")
fig.suptitle("과제 2. 채택률별 효과(몬테카를로, 채택률당 1,000회[주]·500회[기타], 잠실 ev-002 엔진 궤적 + OA-12921 재보정 기준선)",
             fontsize=12)
fig.tight_layout()
C.save(fig, "fig02_dose_response.png")

fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
ax = axes[0]
ax.scatter(100 * cmpd.fluid_red_qmax, 100 * cmpd.mc_red_qmax, s=8, alpha=0.4, color=C.BLUE)
ax.plot([0, 100], [0, 100], color=C.MUTED, ls=":")
ax.set_xlabel("이론(유체 D(t)/D/c, 같은 S·μ·φ) 최대 줄 감소 (%)")
ax.set_ylabel("몬테카를로 최대 줄 감소 (%)")
ax.set_title(f"A. 이론 vs 몬테카를로 (Spearman {cmp_sum['spearman_mc_vs_fluid']:.2f})")
ax = axes[1]
for key, lab, col in (("mc_red_qmax", "MC 최대 줄", C.BLUE), ("mc_red_qpm", "MC 줄 인·분", C.AQUA),
                      ("vickrey_red_queue_cost", "Vickrey 균형 줄 비용", C.ORANGE)):
    g = cmpd.groupby("adoption")[key].median()
    ax.plot(100 * g.index, 100 * g.values, "o-", color=col, label=lab)
g = cmpd.groupby("adoption")["phi"].median()
ax.plot(100 * g.index, 100 * g.values, ":", color=C.MUTED, label="φ(비례)")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title("B. 지렛대: 고정 퇴장(유체) vs 재조정 균형(Vickrey)")
ax.legend(fontsize=8)
fig.suptitle("과제 3. 대기행렬 이론과 시뮬레이션의 일치·불일치 (줄이 생긴 밤, 주 시나리오)", fontsize=12)
C.save(fig, "fig05_queue_theory_vs_mc.png")

results = {
    "generated_by": "research/impact/problem/scripts/00~06 (E2)", "date": "2026-11-24",
    "labels": {"실측": "OA-12921·OA-22441·OA-15572 등 공공데이터에서 직접 계산", "시뮬레이션": "engine.simulate 궤적(읽기 전용) + 몬테카를로",
               "이론": "닫힌 꼴·해석 모형", "가정": "문헌·관행·추정 값"},
    "scenarios": SC_LAB,
    "calibration": cal, "dose_response": dose, "engine_as_is": eng,
    "theory": {"queue_vickrey": {k: thq[k] for k in ("queue_S_threshold", "share_nights_with_queue", "vickrey",
                                                      "pigouvian_vs_vickrey", "externality_cache_comparison", "ddc")},
               "queue_cases": [{k: v for k, v in r.items() if k not in ("curve", "closed_form_ratio")} for r in thq["queue"]],
               "shift_vs_remove": thq["shift"], "fruin": thq["fruin"],
               "shareability": {k: v for k, v in ths.items()},
               "theory_vs_mc_queue": cmp_sum},
    "thresholds_min_adoption": thr, "power": pw, "predictions": preds,
    "engine_state": eng["ev-002"]["engine_state"],
    "notes": ["시뮬레이션 수치는 항상 채택률 a 와 순응 분포(시나리오)를 함께 읽는다.",
              "엔진은 2026-11-24 14:06 이후 버전(막차 가드레일·homeplan 포함). engine_state 의 sha256 참고.",
              "simulate 경로의 합성 구매자는 동승 미성사 시 그룹 시간창(+35분) 때문에 주말 막차를 넘길 수 있다(lasttrain_risk)."],
}
if (C.OUT / "concert_profile.json").exists():
    results["concert_profile"] = C.load_json("concert_profile.json")
C.dump(results, "results.json")
import shutil  # noqa: E402
shutil.copy(C.OUT / "results.json", C.HERE / "results.json")
pd.DataFrame(preds).to_csv(C.OUT / "predictions.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(preds)[["id", "prediction", "kobe", "detectable"]].to_string())
