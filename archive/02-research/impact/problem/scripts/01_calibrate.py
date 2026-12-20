"""과제 1: 시뮬레이터 기준선(N차로 없음) 승차 시각 분포를 OA-12921 실측 행사 밤과 비교하고 재보정한다.

실측: 종합운동장(2) 시간대별 승차, 2023~2025, 행사 밤 = engine.linger 감지(p_event ≥ 0.5, data/linger.json).
초과 승차 = 실측 − 같은 해·같은 요일군의 무행사 밤 시간대별 중앙값. 18시~24시 이후 7개 구간의 양수 합으로 비중 계산
(research/evidence 와 같은 정의).

모형(재보정, 가정 표시):
  행사 종료 시각 T 기준 승차 시각 X = T + D,
  D ~ 혼합: 확률 p_e 로 '이른 퇴장' U(−60, 0)분, 나머지는 d0 + Gamma(k, θ) (d0 = 5분: 출구~개찰 최소 시간).
  T 는 밤마다 모르는 값: 격자 20:00~23:30(5분)에서 밤마다 고르되(프로파일), 사전 N(21:45, 25분) 벌점
  (KBO 평일 18:30 시작 + 평균 경기 약 3시간 15분 — 가정). 적합 대상은 4~9월 화~금(공휴일 제외) 감지 밤
  중 초과 21~23시 ≥ 2,000명(사실상 프로야구 평일 경기).
  목적 = Σ_밤 Σ_구간 (실측 비중 − 예측 비중)² + w·((T−μ)/σ)², 파라미터 (p_e, k, θ) 는 Nelder–Mead, 밤 부트스트랩 200회.
비교: 시뮬레이터 기준선 D_sim = U(0,15) + U(6,16) + 도보 9.46분(engine.simulate, 실제 에이전트 분포를 그대로 씀).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import optimize, stats  # noqa: E402

import common as C  # noqa: E402

rng = np.random.default_rng(20261124)
C.style()
E = C.engine()
from engine import hooks_h, geo, data, linger  # noqa: E402

BINS = ["h18", "h19", "h20", "h21", "h22", "h23", "h24"]   # 18~19 … 23~24, 24시 이후(=24~25로 근사)
EDGES = np.arange(18, 26) * 60.0                            # 분(자정 기준 0시=0) 1080 … 1500
HOL = C.holidays()

# ------------------------------------------------------------------ 실측 행사 밤 프로파일
df = C.load_tidy()
on = df[(df.station == "종합운동장(2)") & (df.kind == "on")].set_index("date").sort_index()
store = data.load("linger")
nights = pd.DataFrame(store["venues"]["POI109"]["nights"])
nights["date"] = pd.to_datetime(nights["date"])
ev_dates = set(nights.loc[nights.p_event >= 0.5, "date"])


def wd_group(d):
    return 6 if d in HOL else d.weekday()


on["g"] = [wd_group(d) for d in on.index]
on["year"] = on.index.year
on["event"] = [d in ev_dates for d in on.index]
base = on[~on.event].groupby(["year", "g"])[C.HOURS].median()
rows = []
for d, r in on[on.event].iterrows():
    b = base.loc[(r.year, r.g)]
    ex = (r[BINS] - b[BINS]).astype(float)
    pos = ex.clip(lower=0)
    tot = pos.sum()
    if tot <= 0:
        continue
    rows.append({"date": d, "g": r.g, "month": d.month, "holiday": d in HOL, "total_pos": tot,
                 "ex_21_23": float(ex["h21"] + ex["h22"]), "obs_21_23": float(r["h21"] + r["h22"]),
                 "max_hour_share": float(pos.max() / tot), "share_21_23": float((pos["h21"] + pos["h22"]) / tot),
                 "peak_hour": BINS[int(np.argmax(pos.values))], "max_hourly_obs": float(r[BINS].max()),
                 **{f"s_{b}": float(pos[b] / tot) for b in BINS}, **{f"x_{b}": float(ex[b]) for b in BINS},
                 "alight_17_20": float(df[(df.station == "종합운동장(2)") & (df.kind == "off") & (df.date == d)][
                     ["h17", "h18", "h19"]].sum(axis=1).sum())})
ev = pd.DataFrame(rows)
ev.to_csv(C.OUT / "calib_event_nights_jonghap.csv", index=False, encoding="utf-8")
fitset = ev[(ev.g.isin([1, 2, 3, 4])) & (~ev.holiday) & (ev.month.between(4, 9)) & (ev.ex_21_23 >= 2000)].copy()
print("event nights", len(ev), "fit set (Tue–Fri Apr–Sep ≥2,000)", len(fitset))
S_obs = fitset[[f"s_{b}" for b in BINS]].values

# 처리용량 검열 점검: 관측 최대 시간당 승차
cap_check = {"max_hourly_boarding_obs": float(ev.max_hourly_obs.max()),
             "p99_hourly_boarding_obs": float(np.percentile(ev.max_hourly_obs, 99)),
             "date_of_max": str(ev.loc[ev.max_hourly_obs.idxmax(), "date"].date())}
print(cap_check)


# ------------------------------------------------------------------ 모형
def cdf_D(x, p_e, k, th, d0=5.0, early=60.0):
    x = np.asarray(x, float)
    ce = np.clip((x + early) / early, 0, 1)
    cm = np.where(x > d0, stats.gamma.cdf(np.maximum(x - d0, 0), k, scale=th), 0.0)
    return p_e * ce + (1 - p_e) * cm


T_GRID = np.arange(20 * 60, 23.5 * 60 + 1, 5.0)
MU_T, SD_T, W_PRIOR = 21.75 * 60, 25.0, 0.002


def pred_shares(params, T):
    p_e, k, th = params
    F = cdf_D(EDGES[None, :] - T[:, None], p_e, k, th)       # (nT, 8)
    m = np.diff(F, axis=1)
    return m / np.maximum(m.sum(axis=1, keepdims=True), 1e-12)


def loss(params, S, return_T=False):
    p_e, k, th = params
    if not (0 <= p_e < 0.6 and 0.3 < k < 30 and 0.5 < th < 120):
        return 1e9
    P = pred_shares(params, T_GRID)                         # (nT, 7)
    sse = ((S[:, None, :] - P[None, :, :]) ** 2).sum(axis=2)   # (nNights, nT)
    pen = W_PRIOR * ((T_GRID - MU_T) / SD_T) ** 2
    tot = sse + pen[None, :]
    j = tot.argmin(axis=1)
    if return_T:
        return T_GRID[j], tot.min(axis=1)
    return float(tot.min(axis=1).sum())


def fit(S, x0=(0.1, 2.0, 12.0)):
    best = None
    for start in (x0, (0.05, 1.5, 20.0), (0.2, 3.0, 8.0), (0.15, 1.2, 30.0)):
        r = optimize.minimize(loss, start, args=(S,), method="Nelder-Mead",
                              options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000})
        if best is None or r.fun < best.fun:
            best = r
    return best


res = fit(S_obs)
theta = res.x
T_hat, per_night = loss(theta, S_obs, return_T=True)
print("fit", theta, res.fun)

# 부트스트랩(밤 재표집)
boot = []
for b in range(200):
    idx = rng.integers(0, len(S_obs), len(S_obs))
    rb = optimize.minimize(loss, theta, args=(S_obs[idx],), method="Nelder-Mead",
                           options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 3000})
    boot.append(rb.x)
boot = np.array(boot)
np.save(C.OUT / "calib_boot_params.npy", boot)


# ------------------------------------------------------------------ 시뮬레이터 기준선 분포
sim_D = []
for seed in (1, 2, 3):
    tr = hooks_h.traced_simulate("jamsil", "ev-002", n_users=5000, seed=seed, adoption=0.0)
    te = geo.parse_iso(data.event("ev-002")["end"])
    sim_D += [geo.minutes_between(te, a["station_t"]) for a in tr["baseline_agents"]
              if a["station_t"] is not None and a["station"] == "종합운동장"]
sim_D = np.sort(np.array(sim_D))


def sim_cdf(x):
    return np.searchsorted(sim_D, np.asarray(x, float), side="right") / len(sim_D)


def sim_shares(T):
    F = sim_cdf(EDGES[None, :] - T[:, None])
    m = np.diff(F, axis=1)
    return m / np.maximum(m.sum(axis=1, keepdims=True), 1e-12)


P_sim = sim_shares(T_GRID)
sse_sim = ((S_obs[:, None, :] - P_sim[None, :, :]) ** 2).sum(axis=2) + (W_PRIOR * ((T_GRID - MU_T) / SD_T) ** 2)[None]
j_sim = sse_sim.argmin(axis=1)
T_sim = T_GRID[j_sim]
loss_sim = float(sse_sim.min(axis=1).sum())


# ------------------------------------------------------------------ 지표: 1시간 안 비중, 15분 피크 비중, 최다 1시간 비중
def sample_D(params, n, rng_):
    p_e, k, th = params
    u = rng_.random(n)
    early = rng_.uniform(-60, 0, n)
    main = 5.0 + rng_.gamma(k, th, n)
    return np.where(u < p_e, early, main)


def peak_window_share(D, w=15.0):
    D = np.sort(D)
    j = np.searchsorted(D, D + w, side="left")
    return float((j - np.arange(len(D))).max() / len(D))


def max_hour_share_dist(Dsampler, n_nights=4000, sd_T=SD_T):
    """T ~ N(μ, sd) 아래에서 밤별 '최다 1시간 비중'(18~25시 구간) 분포."""
    out = []
    for i in range(n_nights):
        T = rng.normal(MU_T, sd_T)
        D = Dsampler(3000)
        t = T + D
        h, _ = np.histogram(t, bins=EDGES)
        if h.sum() == 0:
            continue
        out.append(h.max() / h.sum())
    return np.array(out)


D_cal = sample_D(theta, 200000, rng)
metrics = {}
for name, D in (("calibrated", D_cal), ("simulator", sim_D)):
    metrics[name] = {
        "share_within_60min_of_end": float(np.mean((D >= 0) & (D <= 60))),
        "share_before_end": float(np.mean(D < 0)),
        "share_within_0_60_incl_early": float(np.mean(D <= 60)),
        "median_min_after_end": float(np.median(D)),
        "p10_p90_min": [float(np.percentile(D, 10)), float(np.percentile(D, 90))],
        "peak15_share": peak_window_share(D, 15), "peak30_share": peak_window_share(D, 30),
        "peak60_share": peak_window_share(D, 60),
    }
mh_cal = max_hour_share_dist(lambda n: sample_D(theta, n, rng))
mh_sim = max_hour_share_dist(lambda n: rng.choice(sim_D, n))
obs_mh = fitset.max_hour_share.values
for name, mh in (("calibrated", mh_cal), ("simulator", mh_sim)):
    metrics[name]["max_hour_share_median_pred"] = float(np.median(mh))
    metrics[name]["max_hour_share_iqr_pred"] = [float(np.percentile(mh, 25)), float(np.percentile(mh, 75))]
    metrics[name]["ks_vs_observed_max_hour_share"] = float(stats.ks_2samp(mh, obs_mh).statistic)
metrics["observed"] = {"n_nights": int(len(fitset)), "max_hour_share_median": float(np.median(obs_mh)),
                       "max_hour_share_iqr": [float(np.percentile(obs_mh, 25)), float(np.percentile(obs_mh, 75))],
                       "share_21_23_median": float(fitset.share_21_23.median()),
                       "mean_bin_shares": {b: float(fitset[f"s_{b}"].mean()) for b in BINS},
                       "all_event_nights_max_hour_share_median": float(ev.max_hour_share.median()),
                       "all_event_nights_n": int(len(ev))}
# 평균 시간대 비중: 예측(밤별 T_hat 로) vs 실측
P_cal_fit = pred_shares(theta, T_hat)
P_sim_fit = P_sim[j_sim]
metrics["calibrated"]["mean_bin_shares_fit"] = dict(zip(BINS, P_cal_fit.mean(axis=0).round(4).tolist()))
metrics["simulator"]["mean_bin_shares_fit"] = dict(zip(BINS, P_sim_fit.mean(axis=0).round(4).tolist()))
metrics["calibrated"]["rmse_share_per_bin"] = float(np.sqrt(((S_obs - P_cal_fit) ** 2).mean()))
metrics["simulator"]["rmse_share_per_bin"] = float(np.sqrt(((S_obs - P_sim_fit) ** 2).mean()))
metrics["calibrated"]["loss"] = float(res.fun)
metrics["simulator"]["loss"] = loss_sim
metrics["calibrated"]["T_hat_median"] = float(np.median(T_hat))
metrics["simulator"]["T_hat_median"] = float(np.median(T_sim))

# 부트스트랩 구간
bq = lambda a: [float(np.percentile(a, 5)), float(np.percentile(a, 95))]  # noqa: E731
pk15 = [peak_window_share(sample_D(p, 20000, rng), 15) for p in boot[:200]]
w60 = [float(np.mean((sample_D(p, 20000, rng) >= 0) & (sample_D(p, 20000, rng) <= 60))) for p in boot[:200]]
calib = {
    "model": "D = mixture{p_e: U(-60,0); 1-p_e: 5 + Gamma(k, θ)} 분 (행사 종료 기준 개찰 시각)",
    "params": {"p_early": float(theta[0]), "k": float(theta[1]), "theta_min": float(theta[2]),
               "mean_main_min": float(5 + theta[1] * theta[2])},
    "params_boot_90ci": {"p_early": bq(boot[:, 0]), "k": bq(boot[:, 1]), "theta_min": bq(boot[:, 2])},
    "peak15_share_boot_90ci": bq(pk15), "within60_boot_90ci": bq(w60),
    "prior_T": {"mu_clock": "21:45", "sd_min": SD_T, "weight": W_PRIOR, "label": "가정(KBO 평일 18:30 시작)"},
    "metrics": metrics, "capacity_censoring_check": cap_check,
    "fit_set": "종합운동장(2) 2023~2025 4~9월 화~금 비공휴일, linger 감지 밤, 초과 21~23시 ≥ 2,000명",
    "data": "OA-12921 (실측)",
}
C.dump(calib, "calibration.json")
np.save(C.OUT / "sim_baseline_D.npy", sim_D)

# 월드컵경기장(6)·올림픽공원(5) 교차 확인: 최다 1시간 비중 실측 분포(같은 정의)
cross = {}
for st, code in (("월드컵경기장(6)", "POI106"), ("올림픽공원(5)", "POI127")):
    o = df[(df.station == st) & (df.kind == "on")].set_index("date").sort_index()
    nn = pd.DataFrame(store["venues"][code]["nights"])
    evd = set(pd.to_datetime(nn.loc[nn.p_event >= 0.5, "date"]))
    o["g"] = [wd_group(d) for d in o.index]
    o["year"] = o.index.year
    o["event"] = [d in evd for d in o.index]
    bs = o[~o.event].groupby(["year", "g"])[C.HOURS].median()
    sh = []
    for d, r in o[o.event].iterrows():
        ex = (r[BINS] - bs.loc[(r.year, r.g)][BINS]).astype(float).clip(lower=0)
        if ex.sum() > 1000:
            sh.append(ex.max() / ex.sum())
    cross[st] = {"n": len(sh), "max_hour_share_median": float(np.median(sh)) if sh else None}
calib["cross_venue_observed"] = cross
# 9호선(OA-22441, linger v2)의 종합운동장 몫: 행사 밤 늘어난 21~23시 승차 중 9호선 비율
v9 = [(n["venue_excess_by_station"].get("종합운동장(9)", 0), n["venue_excess"]) for n in store["venues"]["POI109"]["nights"]
      if n["p_event"] >= 0.5 and n["venue_excess"] > 2000 and n.get("venue_excess_by_station")]
v9 = np.array(v9, float)
calib["line9_share_of_venue_surge"] = {"median_night": float(np.median(v9[:, 0] / v9[:, 1])),
                                       "pooled": float(v9[:, 0].sum() / v9[:, 1].sum()), "n": int(len(v9)),
                                       "source": "app/data/linger.json v2 (OA-12921 + OA-22441)"}
calib["detector_validation_reported"] = {"recall_vs_OA15497_official_calendar": 0.80, "recall_KBO": 0.91,
                                         "source": "오케스트레이터 전달(K2, ELI v2 빌드), 이 스크립트에서 재계산하지 않음"}
calib["engine_state"] = C.engine_state()
C.dump(calib, "calibration.json")

# ------------------------------------------------------------------ 그림
import matplotlib.pyplot as plt  # noqa: E402

fig, axes = plt.subplots(1, 3, figsize=(15, 4.4))
ax = axes[0]
xs = np.arange(len(BINS))
lab = ["18", "19", "20", "21", "22", "23", "24+"]
ax.bar(xs - 0.27, S_obs.mean(axis=0), 0.27, color=C.GRAY_MARK, label=f"실측 평균 (OA-12921, {len(fitset)}밤)")
ax.bar(xs, P_cal_fit.mean(axis=0), 0.27, color=C.BLUE, label="재보정 모형")
ax.bar(xs + 0.27, P_sim_fit.mean(axis=0), 0.27, color=C.ORANGE, label="시뮬레이터 기준선")
ax.set_xticks(xs, lab)
ax.set_xlabel("시간대(시)")
ax.set_ylabel("초과 승차 비중(밤 평균)")
ax.set_title("A. 종합운동장(2) 행사 밤 시간대별 초과 승차 비중")
ax.legend(fontsize=8)
ax = axes[1]
bins = np.linspace(0.3, 1.0, 29)
ax.hist(obs_mh, bins=bins, density=True, color=C.GRAY_MARK, label="실측")
ax.hist(mh_cal, bins=bins, density=True, histtype="step", lw=2, color=C.BLUE, label="재보정 모형")
ax.hist(mh_sim, bins=bins, density=True, histtype="step", lw=2, color=C.ORANGE, label="시뮬레이터 기준선")
ax.axvline(0.77, color=C.TEXT2, ls=":", lw=1)
ax.text(0.772, ax.get_ylim()[1] * 0.9, "77%(evidence)", fontsize=8, color=C.TEXT2)
ax.set_xlabel("최다 1시간 비중(늘어난 승차 중)")
ax.set_title("B. 밤별 '최다 1시간 비중' 분포")
ax.legend(fontsize=8)
ax = axes[2]
grid = np.linspace(-60, 150, 421)
dens_cal = np.gradient(cdf_D(grid, *theta), grid)
ax.plot(grid, dens_cal * 15, color=C.BLUE, lw=2, label=f"재보정: 15분 피크 {metrics['calibrated']['peak15_share']:.0%}")
h, e = np.histogram(sim_D, bins=np.arange(-60, 151, 1.0), density=True)
ax.plot(e[:-1] + 0.5, h * 15, color=C.ORANGE, lw=2, label=f"시뮬레이터: 15분 피크 {metrics['simulator']['peak15_share']:.0%}")
ax.set_xlabel("행사 종료 후 개찰 시각(분)")
ax.set_ylabel("15분당 비중(밀도×15)")
ax.set_title("C. 퇴장 후 역 도착 분포(종료 기준)")
ax.legend(fontsize=8)
fig.suptitle("과제 1. 시뮬레이터 기준선 vs 실측 (종합운동장(2), 2023~2025 평일 프로야구 시즌 밤)", fontsize=12)
C.save(fig, "fig01_calibration.png")
print(calib["params"], calib["params_boot_90ci"])
print({k: {kk: vv for kk, vv in v.items() if not isinstance(vv, dict)} for k, v in metrics.items()})
