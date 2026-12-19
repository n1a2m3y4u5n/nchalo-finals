"""요약 (v2, 엔진 23ee441): 용량–반응 표·그림, 이론 대 몬테카를로, 최소 유효 채택률, 반증 가능한 예측, results.json.
v1 은 06_summarize_v1.py (결과 보관: out/v1/)."""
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
conc = C.load_json("concert_profile.json")
thq = C.load_json("theory_queue_vickrey.json")
ths = C.load_json("theory_shareability.json")
pw = C.load_json("power.json")
ADOPT = sorted(mc.adoption.unique())
SC_LAB = {"main_concert": "주·공연(순응 Beta(12,4), 공연 퇴장 분포)", "main_baseball": "주·프로야구(순응 Beta(12,4), 야구 퇴장 분포)",
          "kobe_concert": "고베·공연(순응 Beta(9,12))", "kobe_baseball": "고베·프로야구(순응 Beta(9,12))",
          "full_concert": "완전 순응·공연(c=1)", "engine_as_is": "엔진 그대로(c=0.75, 엔진 기준선, 모수 흔들림 없음)"}


def q3(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return [None, None, None]
    return [float(np.percentile(x, 50)), float(np.percentile(x, 5)), float(np.percentile(x, 95))]


QNIGHT = 200
METRICS = ["red_peak15", "red_peak60", "red_total", "follow_share_of_pop", "comp_realized", "base_buyer_in_peak",
           "nch_buyer_in_peak", "d_gini", "nch_disp_share", "match_follow_engine", "match_follow_real", "d_eli_nb_pp",
           "d_eli_v1_pp", "d_eli_v2_pp", "red_approach_peak", "turned_share", "lasttrain_after_share", "retimed_share",
           "avoided_share", "lost_share", "B_real", "taxi_persons_all_modes", "red_other_peak15_max", "d_eli_dest_pp",
           "nch_pk15_석촌고분", "nch_pk15_삼전", "nch_pk15_석촌", "nch_pk15_송파", "nch_pk15_송파나루",
           "nch_pk15t_석촌고분", "nch_pk15t_삼전", "u"]
METRICS = [m for m in METRICS if m in mc.columns]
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
                              "pm_E_mean_base": float(x.base_pm_E.mean()), "pm_E_mean_nch": float(x.nch_pm_E.mean())},
                    "other_station_top": x.nch_other_peak15_where.value_counts().index[0] if len(x) else None})
        dose[sc][f"{a:.3f}"] = row

# 엔진 그대로(엔진 자체 지표): ev-002·ev-001·ev-005, 순응 0.75 / 1.0
eng = {}
for ev_ in ("ev-002", "ev-001", "ev-005"):
    fp = C.OUT / f"engine_runs_{ev_}.pkl"
    if not fp.exists():
        continue
    R = pickle.load(open(fp, "rb"))
    eng[ev_] = {"venue_station": R["meta"]["venue_station"], "by": {}}
    by: dict = {}
    for r in R["runs"]:
        by.setdefault((r["adoption"], r["compliance"]), []).append(r)
    for (a, c), rs in sorted(by.items()):
        def fol_mean(key):
            return [r["nch"][key][r["nch"]["follower"]].mean() if r["nch"]["follower"].any() else 0 for r in rs]
        eng[ev_]["by"][f"{a:.3f}|{c:.2f}"] = {
            "station_peak_15min_pct": q3([-r["metrics"]["station_peak_15min_pct"] for r in rs]),
            "anchor_peak_pct": q3([-r["metrics"]["anchor_peak_pct"] for r in rs]),
            "alley_gini_delta": q3([r["metrics"]["alley_gini"] for r in rs]),
            "match_among_followers": q3(fol_mean("matched")),
            "turned_away_share": q3([r["nch_metrics"].get("turned_away_share") or 0 for r in rs]),
            "after_last_train_share": q3([r["nch_metrics"].get("after_last_train_share") or 0 for r in rs]),
            "retimed_share": q3(fol_mean("retimed")), "lost_share": q3(fol_mean("lost")),
            "avoided_n": q3([r["nch_metrics"].get("n_avoided_venue_station") or 0 for r in rs]),
            "avg_saving_won": q3([r["nch_metrics"]["avg_saving_won"] for r in rs]),
            "n_followers": q3([r["nch"]["follower"].sum() for r in rs]),
            "calibration": rs[0]["params"].get("calibration"), "district": rs[0]["params"].get("district"),
            "alley_visits_by_district": rs[0]["nch_metrics"].get("alley_visits_by_district"), "n_seeds": len(rs)}
    eng[ev_]["engine_state"] = R["meta"]["engine_state_start"]
    eng[ev_]["engine_state_changed_during_run"] = [k for k, v in R["meta"]["engine_state_start"].items()
                                                   if R["meta"]["engine_state_end"].get(k) != v]
    # 따른 구매자가 승차한 역(동승 미성사)
    cnt: dict = {}
    for r in R["runs"]:
        if r["compliance"] != 0.75:
            continue
        n = r["nch"]
        msk = n["follower"] & ~n["matched"] & (n["st"] >= 0)
        for j in n["st"][msk]:
            nm = R["meta"]["stations"][j]
            cnt[nm] = cnt.get(nm, 0) + 1
    tot = sum(cnt.values()) or 1
    eng[ev_]["follower_boarding_stations"] = {k: round(v / tot, 3) for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])}


# ---------------------------------------------------------------- 이론(유체) 대 몬테카를로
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
for sc in ("main_concert", "main_baseball"):
    sub = mc[(mc.scenario == sc) & (mc.base_qmax > QNIGHT)]
    for _, r in sub.iterrows():
        f = f_mass(r.pe, r.k, r.theta)
        mu = r.mu_per_h / 60 - 4.0
        q0 = qmax(r.S * f + 4.0, mu)
        ph = r.red_total
        q1 = qmax((1 - ph) * r.S * f + 4.0, mu)
        if q0 > 1:
            cmp_rows.append({"scenario": sc, "adoption": r.adoption, "phi": ph, "mc_red_qmax": r.red_qmax,
                             "fluid_red_qmax": 1 - q1 / q0, "vickrey_red_queue_cost": 1 - (1 - ph) ** 2,
                             "mc_red_qpm": r.red_qpm})
cmpd = pd.DataFrame(cmp_rows)
cmp_sum = {}
for sc, g in cmpd.groupby("scenario"):
    cmp_sum[sc] = {"n": int(len(g)), "spearman_mc_vs_fluid": float(stats.spearmanr(g.mc_red_qmax, g.fluid_red_qmax)[0]),
                   "median_ratio_mc_over_fluid": float(np.median(g.mc_red_qmax / g.fluid_red_qmax.clip(lower=1e-3))),
                   "median_abs_diff_pp": float(100 * np.median(np.abs(g.mc_red_qmax - g.fluid_red_qmax))),
                   "median_leverage_mc": float(np.median(g.mc_red_qmax / g.phi.clip(lower=1e-4))),
                   "median_leverage_fluid": float(np.median(g.fluid_red_qmax / g.phi.clip(lower=1e-4))),
                   "median_leverage_qpm_mc": float(np.median(g.mc_red_qpm / g.phi.clip(lower=1e-4))),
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


SCS = ("main_concert", "main_baseball", "kobe_concert", "full_concert")
thr = {
    "peak15_-5%_median": {s: min_adopt(s, "red_peak15", 0.05) for s in SCS},
    "peak15_-10%_median": {s: min_adopt(s, "red_peak15", 0.10) for s in SCS},
    "peak15_-10%_p5": {s: min_adopt(s, "red_peak15", 0.10, stat=1) for s in SCS},
    "queue_max_-25%_median(queue nights)": {s: min_adopt(s, "red_qmax", 0.25, sub_key="queue_nights") for s in SCS},
    "queue_max_-50%_median(queue nights)": {s: min_adopt(s, "red_qmax", 0.50, sub_key="queue_nights") for s in SCS},
    "eli_v2_+1pp_median": {s: min_adopt(s, "d_eli_v2_pp", 1.0) for s in SCS},
    "eli_dest_+1pp_median": {s: min_adopt(s, "d_eli_dest_pp", 1.0) for s in SCS},
    "ride_match_>=65%_real_density_median": {s: min_adopt(s, "match_follow_real", 0.65) for s in SCS},
    "turned_away_p95_>5%": {s: min_adopt(s, "turned_share", 0.05, stat=2) for s in SCS},
}
phi_star = []
for row in thq["queue"]:
    lp = row["lam_peak_per_min"] + 4.0
    mu = (13175 / 60.0) if row["mu"].startswith("μ_low") else (20000 / 60.0)
    ps = max(0.0, 1 - mu / lp)
    phi_star.append({"S": row["S"], "mu": row["mu"], "phi_star": ps, "adoption_at_c075": ps / 0.75 if ps > 0 else 0.0})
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
def band(sc, a, key, sub_key=None, pct=True, d=1):
    row = dose[sc][f"{a:.3f}"]
    v = row[sub_key][key] if sub_key else row[key]
    if v[0] is None:
        return "-"
    if pct:
        return f"{100 * v[0]:.{d}f}% [{100 * v[1]:.{d}f}, {100 * v[2]:.{d}f}]"
    return f"{v[0]:.{d}f} [{v[1]:.{d}f}, {v[2]:.{d}f}]"


preds = []
for a, nights in ((0.03, 60), (0.10, 30), (0.20, 30)):
    rrv = rr[f"{a:.3f}"]
    preds.append({"id": f"P-RR-{int(a * 100)}", "adoption": a, "nights": nights,
                  "metric": "귀가 승차 비율 RR = 종합운동장(2) 18~25시 승차 ÷ 15~21시 하차(평일 프로야구 처치 밤 vs 대조 밤)",
                  "prediction": f"−{band('main_baseball', a, 'red_total')}",
                  "kobe": f"−{band('kobe_baseball', a, 'red_total')}",
                  "detectable": f"평일 프로야구 밤 군당 {rrv['nights_per_arm_kbo']}밤(주), {rrv['nights_per_arm_kbo_kobe']}밤(고베)",
                  "data": "OA-12921(사후) + 수집기 citydata 10분 승차(당일)"})
for a in (0.03, 0.10, 0.20):
    preds.append({"id": f"P-Q-{int(a * 100)}", "adoption": a, "nights": "줄이 생긴 밤",
                  "metric": "행사장 역 최대 대기 인원(공연 밤, 줄이 생긴 밤)",
                  "prediction": f"−{band('main_concert', a, 'red_qmax', sub_key='queue_nights')}",
                  "kobe": f"−{band('kobe_concert', a, 'red_qmax', sub_key='queue_nights')}",
                  "detectable": "공공데이터로는 직접 측정 불가. 서울교통공사 게이트 5분 자료·서울시 인파감지 CCTV 협약 필요",
                  "data": "협약 자료"})
for a in (0.03, 0.10):
    preds.append({"id": f"P-B-{int(a * 100)}", "adoption": a, "nights": 6,
                  "metric": "구매자 중 기준선 피크 15분 창에 행사장 역 진입 비율",
                  "prediction": f"{band('main_concert', a, 'base_buyer_in_peak')} → {band('main_concert', a, 'nch_buyer_in_peak')}",
                  "kobe": f"→ {band('kobe_concert', a, 'nch_buyer_in_peak')}",
                  "detectable": f"군당 {int(pw['M4_buyer_level']['nights_per_arm_at_100_buyers'])}밤(고베 {int(pw['M4_buyer_level']['nights_per_arm_kobe'])}밤)",
                  "data": "서비스 로그 + 교통카드 승차 시각(동의)"})
for a in (0.01, 0.03, 0.10):
    preds.append({"id": f"P-M-{int(a * 100)}", "adoption": a, "nights": 10, "metric": "동승 성사율(따른 구매자 중)",
                  "prediction": band("main_concert", a, "match_follow_real"),
                  "kobe": band("kobe_concert", a, "match_follow_real"),
                  "detectable": "서비스 로그로 직접 측정", "data": "서비스 로그"})
ND = pw["M2_ELI_dest_K2"]["by_adoption"]
for a in (0.03, 0.10, 0.20):
    nd = ND[f"{a:.3f}"]
    preds.append({"id": f"P-ELId-{int(a * 100)}", "adoption": a, "nights": "시즌",
                  "metric": "eli_dest (K2: 삼전(9)·석촌고분(9)·석촌(8/9)·송파(8)·송파나루(9) 23~01시 초과 ÷ 행사장 21~23시 초과; 기준선 0.23%)",
                  "prediction": f"+{band('main_concert', a, 'd_eli_dest_pp', pct=False, d=2)}%p",
                  "kobe": f"+{band('kobe_concert', a, 'd_eli_dest_pp', pct=False, d=2)}%p",
                  "detectable": f"군당 {nd['nights_per_arm_sd']}밤(밤당 SD 2.0%p), 강건 SD 0.83%p면 {nd['nights_per_arm_sd_robust']}밤",
                  "data": "OA-12921 + OA-22441 (linger.json eli_dest)"})
preds.append({"id": "P-ELI-0", "adoption": 0.10, "nights": "-", "metric": "기존 ELI(잠실새내·잠실만)",
              "prediction": f"{band('main_concert', 0.10, 'd_eli_nb_pp', pct=False, d=2)}%p", "kobe": "-",
              "detectable": "기존 정의로는 효과 대부분이 안 보인다(송파 골목 역·택시)", "data": "OA-12921"})
preds.append({"id": "P-LT", "adoption": "모든 수준", "nights": "모든 밤",
              "metric": "동승 없이 지하철로 귀가하는 따른 구매자 중 집 방향 막차 이후 승차",
              "prediction": f"0% (엔진 5134d60: 채택 3% {band('main_concert', 0.03, 'lasttrain_after_share')}, 30% {band('main_concert', 0.30, 'lasttrain_after_share')})",
              "kobe": band("kobe_concert", 0.30, "lasttrain_after_share"),
              "detectable": "막차 경보·귀가 확인 로그. 1건이라도 나오면 가드레일 실패",
              "data": "서비스 로그 + 서울교통공사 막차 시각"})
preds.append({"id": "P-S-30", "adoption": 0.30, "nights": "-", "metric": "골목 좌석이 없어 구매하지 못한(돌려보낸) 구매자 비율",
              "prediction": band("main_concert", 0.30, "turned_share"),
              "kobe": band("kobe_concert", 0.30, "turned_share"),
              "detectable": "판매 화면 매진 로그. 재배정(같은 구 → 이웃 구) 덕분에 0에 가까워야 함",
              "data": "서비스 로그"})

# ---------------------------------------------------------------- 그림: 용량–반응
xs = np.array(ADOPT) * 100
cols = {"main_concert": C.BLUE, "main_baseball": C.AQUA, "kobe_concert": C.ORANGE, "kobe_baseball": C.RED,
        "full_concert": C.TEXT2, "engine_as_is": C.MUTED}
fig, axes = plt.subplots(2, 2, figsize=(13, 9))
ax = axes[0, 0]
for sc in ("full_concert", "main_concert", "main_baseball", "kobe_concert"):
    v = np.array([dose[sc][f"{a:.3f}"]["red_peak15"] for a in ADOPT], float)
    ax.plot(xs, 100 * v[:, 0], color=cols[sc], lw=2, label=SC_LAB[sc].split("(")[0])
    ax.fill_between(xs, 100 * v[:, 1], 100 * v[:, 2], color=cols[sc], alpha=0.12)
if "ev-002" in eng:
    e2 = [eng["ev-002"]["by"].get(f"{a:.3f}|0.75", {}).get("station_peak_15min_pct", [None])[0] for a in ADOPT]
    ax.plot(xs, [100 * x if x is not None else np.nan for x in e2], ":", color=C.MUTED, lw=2,
            label="엔진 자체 지표(ev-002, c=0.75)")
ax.axhline(10, color=C.RED, lw=0.8, ls="--")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title("A. 행사장 역 15분 피크 승차 감소 (90% 구간)")
ax.legend(fontsize=8)
ax = axes[0, 1]
for sc in ("full_concert", "main_concert", "main_baseball", "kobe_concert"):
    v = np.array([dose[sc][f"{a:.3f}"]["queue_nights"]["red_qmax"] for a in ADOPT], float)
    ax.plot(xs, 100 * v[:, 0], color=cols[sc], lw=2, label=SC_LAB[sc].split("(")[0])
    if sc == "main_concert":
        ax.fill_between(xs, 100 * v[:, 1], 100 * v[:, 2], color=cols[sc], alpha=0.15)
ph = np.array([dose["main_concert"][f"{a:.3f}"]["red_total"][0] for a in ADOPT])
ax.plot(xs, 100 * (1 - (1 - ph) ** 2), ":", color=C.PURPLE, lw=2, label="Vickrey 균형(재조정 반영): 1-(1-φ)²")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title(f"B. 줄이 생긴 밤(기준선 최대 줄 > {QNIGHT}명) 최대 대기 인원 감소")
ax.legend(fontsize=7)
ax = axes[1, 0]
for sc in ("main_concert", "kobe_concert", "full_concert"):
    v = np.array([dose[sc][f"{a:.3f}"]["match_follow_real"] for a in ADOPT], float)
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
for key, lab, col in (("d_eli_dest_pp", "eli_dest(K2 목적지 역) %p", C.ORANGE), ("d_eli_nb_pp", "기존 ELI %p", C.RED)):
    v = np.array([dose["main_concert"][f"{a:.3f}"][key] for a in ADOPT], float)
    ax.plot(xs, v[:, 0], color=col, lw=2, label=lab)
    ax.fill_between(xs, v[:, 1], v[:, 2], color=col, alpha=0.12)
ax.axhline(1.0, color=C.MUTED, ls=":")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("%p")
ax2 = ax.twinx()
v = np.array([dose["main_concert"][f"{a:.3f}"]["nch_disp_share"] for a in ADOPT], float)
ax2.plot(xs, 100 * v[:, 0], "--", color=C.BLUE, lw=1.5, label="확산 골목 방문 비중(%)")
ax2.set_ylabel("확산 골목 방문 비중 (%)")
ax2.grid(False)
ax.set_title("D. 체류 지표(ELI)와 확산 골목 비중 (주·공연)")
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")
fig.suptitle("과제 2 (v3, 엔진 5134d60). 채택률별 효과: 엔진 궤적(순응 격자 6단계) + 실측 보정 퇴장 분포 몬테카를로", fontsize=12)
fig.tight_layout()
C.save(fig, "fig02_dose_response.png")

fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
ax = axes[0]
for sc, col in (("main_concert", C.BLUE), ("main_baseball", C.AQUA)):
    g = cmpd[cmpd.scenario == sc]
    ax.scatter(100 * g.fluid_red_qmax, 100 * g.mc_red_qmax, s=6, alpha=0.35, color=col,
               label=f"{SC_LAB[sc].split('(')[0]} (Spearman {cmp_sum.get(sc, {}).get('spearman_mc_vs_fluid', float('nan')):.2f})")
ax.plot([0, 100], [0, 100], color=C.MUTED, ls=":")
ax.set_xlabel("이론(유체 D(t)/D/c, 같은 S·μ·φ) 최대 줄 감소 (%)")
ax.set_ylabel("몬테카를로 최대 줄 감소 (%)")
ax.set_title("A. 이론 vs 몬테카를로")
ax.legend(fontsize=8)
ax = axes[1]
g0 = cmpd[cmpd.scenario == "main_concert"]
for key, lab, col in (("mc_red_qmax", "MC 최대 줄", C.BLUE), ("mc_red_qpm", "MC 줄 인·분", C.AQUA),
                      ("vickrey_red_queue_cost", "Vickrey 균형 줄 비용", C.ORANGE)):
    g = g0.groupby("adoption")[key].median()
    ax.plot(100 * g.index, 100 * g.values, "o-", color=col, label=lab)
g = g0.groupby("adoption")["phi"].median()
ax.plot(100 * g.index, 100 * g.values, ":", color=C.MUTED, label="φ(비례)")
ax.set_xlabel("채택률 a (%)")
ax.set_ylabel("감소율 (%)")
ax.set_title("B. 지렛대: 고정 퇴장(유체) vs 재조정 균형(Vickrey), 공연")
ax.legend(fontsize=8)
fig.suptitle("과제 3 (v2). 대기행렬 이론과 시뮬레이션 (줄이 생긴 밤)", fontsize=12)
C.save(fig, "fig05_queue_theory_vs_mc.png")

# ---------------------------------------------------------------- 9호선 확산 역 승강장 부하(채택 20~30%)
sys.path.insert(0, str(C.APP))
from engine import data as _ed, exitwave as _ew, geo as _eg  # noqa: E402
_t23 = _eg.parse_iso("2026-12-12T23:00:00+09:00")
_stn = {x["name"]: x for x in _ed.subway("jamsil", margin_km=2.0)}
bg9 = {}
for y in (2025,):
    fp = next((C.APP / "pipeline/raw/OA-22441").glob(f"*{y}1231*.csv"))
    t9 = pd.read_csv(fp, encoding="cp949", thousands=",")
    c9 = list(t9.columns)
    t9 = t9[t9[c9[5]].astype(str).str.contains("승차")]
    t9 = t9.assign(date=pd.to_datetime(t9[c9[1]]))
    t9 = t9[t9.date.dt.weekday == 5]                     # 토요일(ev-002 는 토요일)
    for nm in ("석촌고분", "삼전", "석촌", "송파나루"):
        v = t9[t9[c9[4]].astype(str) == nm]["23시-24시"].astype(float)
        if len(v):
            bg9[nm] = {"sat_23h_boarding_median": float(v.median()), "per_15min": float(v.median() / 4)}
line9 = {"capacity_per_min_both_dir_23h": {n: _ew.station_summary(_stn[n], _t23)["capacity_per_line_per_min"] for n in
                                           ("석촌고분", "삼전", "석촌", "송파나루") if n in _stn},
         "headway_min_23h": 7.0 * 1.4, "boardable_per_train_per_dir": 6 * 160 * 0.5, "background_OA22441_2025_sat": bg9,
         "by_scenario": {}}
for sc in ("main_concert", "main_baseball", "full_concert"):
    line9["by_scenario"][sc] = {}
    for a in ("0.200", "0.300"):
        x = mc[(mc.scenario == sc) & (mc.adoption == float(a))]
        row = {}
        for nm in ("석촌고분", "삼전", "석촌", "송파나루"):
            col = f"nch_pk15_{nm}"
            if col not in x:
                continue
            pk = x[col].values
            pk_all = pk / x["u"].values                     # 다른 교통수단 관객의 구매자까지(상한)
            cap15 = 15 * sum((_ew.station_summary(_stn[nm], _t23)["capacity_per_line_per_min"] or {}).values()) if nm in _stn else None
            per_train = np.percentile(pk_all, 95) / 15 * 9.8
            row[nm] = {"peak15_station_users": q3(pk), "peak15_all_modes_upper": q3(pk_all),
                       "capacity_15min_both_dir": cap15,
                       "share_of_capacity_p95_upper": float(np.percentile(pk_all, 95) / cap15) if cap15 else None,
                       "per_train_both_dir_p95_upper": float(per_train),
                       "vs_background_15min_p95_upper": float(np.percentile(pk_all, 95) / bg9[nm]["per_15min"]) if nm in bg9 else None,
                       "peak_clock_min_after_21": q3(x[f"nch_pk15t_{nm}"]) if f"nch_pk15t_{nm}" in x else None}
        line9["by_scenario"][sc][a] = row
print(C.json.dumps(line9, ensure_ascii=False)[:2500])
pl = line9["by_scenario"]["main_concert"]["0.300"].get("석촌고분", {})
preds.append({"id": "P-SG-30", "adoption": 0.30, "nights": "-",
              "metric": "석촌고분(9) 23시 전후 15분 승차 증가(9호선 승강장 부하)",
              "prediction": (f"+{pl['peak15_station_users'][0]:.0f}명/15분 [{pl['peak15_station_users'][1]:.0f}, {pl['peak15_station_users'][2]:.0f}]"
                             f" (다른 수단 관객 포함 상한 95% {pl['peak15_all_modes_upper'][2]:.0f}명 = 처리용량의 {100 * pl['share_of_capacity_p95_upper']:.0f}%)") if pl else "-",
              "kobe": "-", "detectable": "OA-22441 23~24시 승차가 평소 토요일의 몇 배로 늘어야 함",
              "data": "OA-22441"})

prev = C.json.load(open(C.OUT / "v1" / "results_v1.json", encoding="utf-8")) if (C.OUT / "v1" / "results_v1.json").exists() else None
results = {
    "generated_by": "research/impact/problem/scripts/00~07 (E2, v2)", "date": "2026-11-24", "engine_commit": "5134d60",
    "labels": {"실측": "OA-12921·OA-22441·OA-15572·OA-15497 등 공공데이터에서 직접 계산",
               "시뮬레이션": "engine.simulate 궤적(읽기 전용) + 몬테카를로", "이론": "닫힌 꼴·해석 모형", "가정": "문헌·관행·추정 값"},
    "scenarios": SC_LAB, "calibration": cal, "concert_profile": conc, "dose_response": dose, "engine_as_is": eng,
    "theory": {"queue_vickrey": {k: thq[k] for k in ("queue_S_threshold", "share_nights_with_queue", "vickrey",
                                                      "pigouvian_vs_vickrey", "externality_cache_comparison", "ddc",
                                                      "queue_concert", "queue_S_threshold_concert") if k in thq},
               "queue_cases": [{k: v for k, v in r.items() if k not in ("curve", "closed_form_ratio")} for r in thq["queue"]],
               "shift_vs_remove": thq["shift"], "fruin": thq["fruin"], "shareability": ths, "theory_vs_mc_queue": cmp_sum},
    "thresholds_min_adoption": thr, "power": pw, "predictions": preds, "line9_platform": line9,
    "engine_state": eng.get("ev-002", {}).get("engine_state"),
    "v2_summary_for_diff": (C.json.load(open(C.OUT / "v2" / "results_v2.json", encoding="utf-8"))["thresholds_min_adoption"]
                             if (C.OUT / "v2" / "results_v2.json").exists() else None),
    "v1_summary_for_diff": ({"dose_response_main": prev["dose_response"].get("main"),
                             "thresholds": prev.get("thresholds_min_adoption")} if prev else None),
}
C.dump(results, "results.json")
import shutil  # noqa: E402
shutil.copy(C.OUT / "results.json", C.HERE / "results.json")
pd.DataFrame(preds).to_csv(C.OUT / "predictions.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(preds)[["id", "prediction", "kobe", "detectable"]].to_string())
