"""과제 3 이론 점검(시뮬레이터와 독립): ① 유체 D(t)/D/c 대기행렬 ② Fruin 밀도 ③ Vickrey 병목 ④ 피구 할인 비교.

입력(실측·가정 표시):
  - 도착 모양 f(t): 과제 1 재보정 분포(OA-12921 실측에 맞춘 모형) — calibration.json
  - 서지 규모 S: 종합운동장(2) 행사 밤 늘어난 승차(18~25시 양수 합) 분포 — 실측(OA-12921, linger 감지 밤)
  - 처리용량 μ (v2): 실측 행사 밤 시간당 승차 99% 분위 13,175명/시 ~ 엔진 최종값 20,000명/시(23ee441, 승차 가능 비율 0.5)
    (v1 은 11,520 ~ 18,966 이었다: scripts/04a_queue_vickrey_v1.py)
  - 배경 승차: 같은 요일 무행사 밤 21시대 중앙값(실측)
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

cal = C.load_json("calibration.json")
P = cal["params"]
p_e, k, th = P["p_early"], P["k"], P["theta_min"]
ev = pd.read_csv(C.OUT / "calib_event_nights_jonghap.csv", parse_dates=["date"])
S_all = ev.total_pos.values

TMIN, TMAX = -90, 300
t = np.arange(TMIN, TMAX + 1, 1.0)      # 분(종료 기준), 1분 격자


def f_density(tt, p_e=p_e, k=k, th=th):
    """1분 구간 질량."""
    def cdf(x):
        ce = np.clip((x + 60) / 60, 0, 1)
        cm = np.where(x > 5, stats.gamma.cdf(np.maximum(x - 5, 0), k, scale=th), 0)
        return p_e * ce + (1 - p_e) * cm
    return cdf(tt + 1) - cdf(tt)


f = f_density(t)
f = f / f.sum()


def fluid_queue(arr, mu):
    """arr[t] 명/분, mu 명/분(상수 또는 배열) → Q, served, 통계."""
    mu = np.broadcast_to(np.asarray(mu, float), arr.shape)
    Q = np.zeros_like(arr)
    q = 0.0
    served = np.zeros_like(arr)
    for i in range(len(arr)):
        x = q + arr[i]
        s = min(x, mu[i])
        q = x - s
        Q[i] = q
        served[i] = s
    ca, cs = np.cumsum(arr), np.cumsum(served)
    # FIFO 최대 대기: 도착 누적이 처리 누적에 따라잡히는 시간
    j = np.searchsorted(cs - 1e-6, ca, side="left")
    waits = np.where(arr > 1e-9, j - np.arange(len(arr)), 0)
    return {"Q": Q, "qmax": float(Q.max()), "pm": float(Q.sum()), "wmax": float(waits.max()),
            "wavg": float(Q.sum() / max(arr.sum(), 1e-9)), "clear": int(np.nonzero(Q > 0.5)[0].max() + 1) if (Q > 0.5).any() else 0}


MU_LO, MU_HI = 13175 / 60.0, 20000 / 60.0     # 명/분 — v2: 실측 99% 분위 처리량 ~ 엔진 최종값(23ee441)
BG = 4.0                                       # 배경 승차 명/분(실측: 무행사 21시대 약 250명/시 → 약 4명/분)
S_CASES = {"중앙(8,600)": 8600.0, "p75(11,800)": float(np.percentile(S_all, 75)),
           "p90": float(np.percentile(S_all, 90)), "최대급(25,000)": 25000.0}
print({k_: round(v) for k_, v in S_CASES.items()})

# ---------------------------------------------------------------- ① 제거(φ) 탄력성: 수치 vs 닫힌 꼴
phis = np.linspace(0, 0.30, 31)
queue_tab = []
for sname, S in S_CASES.items():
    for mname, mu in (("μ_low(13,175/h)", MU_LO), ("μ_high(20,000/h)", MU_HI)):
        lam = S * f
        lam_p = lam.max()
        base = fluid_queue(lam + BG, mu)
        row = {"S": sname, "S_val": S, "mu": mname, "lam_peak_per_min": lam_p, "rho_peak": (lam_p + BG) / mu,
               "qmax0": base["qmax"], "wmax0": base["wmax"], "pm0": base["pm"]}
        red = []
        for ph in phis:
            r = fluid_queue((1 - ph) * lam + BG, mu)
            red.append((ph, r["qmax"], r["wmax"], r["pm"]))
        red = np.array(red)
        row["curve"] = red.tolist()
        lp = lam_p + BG
        # 삼각형 근사 닫힌 꼴: Q(φ)/Q(0) = [(1−φ)λp − μ]² / [(1−φ)(λp − μ)²]
        if lp > mu:
            row["elasticity_closed_form_triangle"] = (lp + mu) / (lp - mu)
            qq = np.clip((1 - phis) * lp - mu, 0, None) ** 2 / ((1 - phis) * (lp - mu) ** 2)
            row["closed_form_ratio"] = qq.tolist()
        else:
            row["elasticity_closed_form_triangle"] = None
            row["closed_form_ratio"] = [0.0] * len(phis)
        if base["qmax"] > 1:
            # 수치 탄력성(φ=0.02)
            r2 = fluid_queue(0.98 * lam + BG, mu)
            row["elasticity_numeric_phi2"] = (1 - r2["qmax"] / base["qmax"]) / 0.02
            row["pm_elasticity_numeric_phi2"] = (1 - r2["pm"] / base["pm"]) / 0.02
        queue_tab.append(row)

# 공연 분포(§8)로 같은 표
cp = C.load_json("concert_profile.json")["concert_pooled"]["gamma"]["params"]
f_c = f_density(t, cp["p_early"], cp["k"], cp["theta_min"])
f_c = f_c / f_c.sum()
queue_concert = []
for sname, S in S_CASES.items():
    for mname, mu in (("μ_low(13,175/h)", MU_LO), ("μ_high(20,000/h)", MU_HI)):
        lam = S * f_c
        b0 = fluid_queue(lam + BG, mu)
        r2 = fluid_queue(0.98 * lam + BG, mu)
        queue_concert.append({"S": sname, "S_val": S, "mu": mname, "rho_peak": float((lam.max() + BG) / mu),
                              "qmax0": b0["qmax"], "wmax0": b0["wmax"], "pm0": b0["pm"],
                              "elasticity_numeric_phi2": (1 - r2["qmax"] / b0["qmax"]) / 0.02 if b0["qmax"] > 1 else None})
S_thresh_concert = {"μ_low": (MU_LO - BG) / f_c.max(), "μ_high": (MU_HI - BG) / f_c.max()}

# 줄이 생기는 S 문턱: 평탄 도착 피크가 μ 를 넘는 S
peak_mass = f.max()
S_thresh = {"μ_low": (MU_LO - BG) / peak_mass, "μ_high": (MU_HI - BG) / peak_mass}
share_nights_queue = {k_: float(np.mean(S_all > v)) for k_, v in S_thresh.items()}
print("S threshold", S_thresh, share_nights_queue)

# ---------------------------------------------------------------- ② 이동(Δt) vs 제거
dts = [0, 10, 20, 30, 45, 60, 90, 120]
shift_tab = []
for sname in ("p90",):
    S = S_CASES[sname]
    lam = S * f
    for mname, mu in (("μ_low", MU_LO), ("μ_high", MU_HI)):
        base = fluid_queue(lam + BG, mu)
        for ph in (0.05, 0.10, 0.20):
            for dt in dts:
                moved = np.roll(lam * ph, int(dt))
                moved[: int(dt)] = 0
                r = fluid_queue(lam * (1 - ph) + moved + BG, mu)
                shift_tab.append({"S": sname, "mu": mname, "phi": ph, "dt": dt,
                                  "qmax_red": 1 - r["qmax"] / base["qmax"] if base["qmax"] > 0 else 0,
                                  "pm_red": 1 - r["pm"] / base["pm"] if base["pm"] > 0 else 0})
            rr = fluid_queue(lam * (1 - ph) + BG, mu)
            shift_tab.append({"S": sname, "mu": mname, "phi": ph, "dt": "removed",
                              "qmax_red": 1 - rr["qmax"] / base["qmax"] if base["qmax"] > 0 else 0,
                              "pm_red": 1 - rr["pm"] / base["pm"] if base["pm"] > 0 else 0})

# ---------------------------------------------------------------- ③ D/D/c: 배차 간격이 만드는 승강장 톱니
HEADWAY = 5.0   # 21시대 2호선 한 방향 배차(가정; 임시 증회 시 2.5~3분)
ddc = []
for sname, S in S_CASES.items():
    lam = S * f + BG
    for mname, mu in (("μ_low", MU_LO), ("μ_high", MU_HI)):
        # 이산 열차: h 분마다 C_b = μ·h 명 탑승
        Cb = mu * HEADWAY
        q = 0.0
        plat = []
        for i, a in enumerate(lam):
            q += a
            if (i % int(HEADWAY)) == int(HEADWAY) - 1:
                plat.append(q)       # 열차 도착 직전 승강장 인원
                q = max(0.0, q - Cb)
        fl = fluid_queue(lam, mu)
        ddc.append({"S": sname, "mu": mname, "platform_max_before_train": float(max(plat)),
                    "fluid_qmax": fl["qmax"], "headway_term_lam_peak_h": float(lam.max() * HEADWAY)})

# ---------------------------------------------------------------- ④ Fruin: 대기 인원 → 밀도
# 대기열이 서는 유효 면적(가정): 개찰구 앞 대합실·계단 진입부. 범위 1,000~4,000㎡.
AREAS = (1000, 2000, 4000)
TH = {"LOS_E(≥3.6명/㎡, Fruin 대기 E 하한)": 3.6, "서울시 심각(≥5명/㎡, 5~6명 수준)": 5.0,
      "LOS_D(≥1.5명/㎡)": 1.5}
fruin = []
for sname, S in S_CASES.items():
    lam = S * f
    for mname, mu in (("μ_low", MU_LO), ("μ_high", MU_HI)):
        for ph in (0.0, 0.03, 0.10, 0.20):
            Q = fluid_queue((1 - ph) * lam + BG, mu)["Q"]
            for A in AREAS:
                row = {"S": sname, "mu": mname, "phi": ph, "area_m2": A, "peak_density": float(Q.max() / A)}
                for tn, rho in TH.items():
                    m = Q > rho * A
                    row[f"pm_above::{tn}"] = float(Q[m].sum())
                    row[f"min_above::{tn}"] = int(m.sum())
                fruin.append(row)

# ---------------------------------------------------------------- ⑤ Vickrey 병목
ALPHA = 400.0     # 줄 1인·분 비용(원) = 시간가치 12,000원/시 × 대기 가중 2 (exitwave, 가정)
GAMMA = 100.0     # 늦게 떠나는 1인·분 비용 = 행사장·골목 대기 가중 0.25 × α (exitwave W_HOLD, 가정)
# 이른 퇴장 1분 비용 β: 재보정 이른 퇴장 비율 p_e 를 Vickrey 균형의 이른 출발 비율 γ/(β+γ) 로 읽으면 β = γ(1−p_e)/p_e
BETA = GAMMA * (1 - p_e) / p_e
DELTA = BETA * GAMMA / (BETA + GAMMA)
vick = {"alpha": ALPHA, "beta": BETA, "gamma": GAMMA, "delta": DELTA,
        "early_share_equilibrium": GAMMA / (BETA + GAMMA), "early_share_calibrated": p_e,
        "label": "이론(Vickrey 1969; Arnott·de Palma·Lindsey 1990 표기). α·γ 는 exitwave 가정, β 는 재보정 p_e 에서 역산"}
cases = []
for sname, S in S_CASES.items():
    for mname, mu in (("μ_low", MU_LO - BG), ("μ_high", MU_HI - BG)):
        N, s = S, mu
        TC0 = DELTA * N ** 2 / s
        QC0 = TC0 / 2
        row = {"S": sname, "mu": mname, "N": N, "s_per_min": s, "window_min": N / s,
               "no_toll_total_cost_won": TC0, "no_toll_queue_cost_won": QC0,
               "max_queue_wait_min": DELTA * N / (ALPHA * s), "max_queue_persons": DELTA * N / ALPHA,
               "optimal_toll_peak_won": DELTA * N / s, "first_best_gain_won": QC0,
               "first_best_gain_per_person_won": QC0 / N,
               "reward_equiv_budget_won": DELTA * N ** 2 / (2 * s),
               "reward_max_late_won": GAMMA * N / s * (BETA / (BETA + GAMMA)),
               "mec_peak_won": DELTA * N / s}
        for ph in (0.01, 0.03, 0.05, 0.10, 0.15, 0.20, 0.30):
            row[f"partial_queue_cost_red_phi{ph}"] = 1 - (1 - ph) ** 2
        cases.append(row)
vick["cases"] = cases
# 피구 할인(externality.py 기본: 환급률 0.5 × 덜어 준 외부비용, 상한 5,000원)과의 비교
pig = {"heuristic_rule": "할인 = min(0.5 × relief, 5,000원)", "vickrey_peak_toll_p90_mu_low": None}
for c in cases:
    if c["S"] == "p90" and c["mu"] == "μ_low":
        pig["vickrey_peak_toll_p90_mu_low"] = c["optimal_toll_peak_won"]
        pig["vickrey_max_reward_p90_mu_low"] = c["reward_max_late_won"]
        pig["half_relief_at_peak_p90_mu_low"] = 0.5 * c["mec_peak_won"]

# externality.json(엔진 캐시, 같은 날 14:11 재생성) 예산 곡선에서 효율 비교
import json  # noqa: E402
ext = json.load(open(C.APP / "data/scores/externality.json", encoding="utf-8"))
bc = ext["budget_curves"]["ev-002"]
base = bc["flat"][0]
h1 = next(c for c in bc["heuristic"] if c["alpha"] == 1.0)
pdft = next(c for c in bc["pigouvian"] if c["refund_rate"] == 0.5 and c["cap_won"] == 5000)
best = min((c for k_ in bc for c in bc[k_]), key=lambda c: c["social_cost_won"])
best_flat = min(bc["flat"], key=lambda c: c["social_cost_won"])
best_heur = min(bc["heuristic"], key=lambda c: c["social_cost_won"])


def gain(c):
    return base["social_cost_won"] - c["social_cost_won"]


ext_cmp = {"built_at": ext["built_at"], "baseline_social_cost": base["social_cost_won"],
           "heuristic_alpha1": {"gain": gain(h1), "budget": h1["budget_won"], "shift": h1["shift_share"],
                                "gain_per_won": gain(h1) / h1["budget_won"]},
           "pigouvian_default": {"gain": gain(pdft), "budget": pdft["budget_won"], "shift": pdft["shift_share"],
                                 "gain_per_won": gain(pdft) / pdft["budget_won"]},
           "best_any": {"gain": gain(best), "budget": best["budget_won"], "shift": best["shift_share"],
                        "policy": {k_: best[k_] for k_ in ("refund_rate", "cap_won", "alpha", "reward_won") if k_ in best}},
           "best_flat": {"gain": gain(best_flat), "budget": best_flat["budget_won"], "reward": best_flat["reward_won"]},
           "best_heuristic": {"gain": gain(best_heur), "budget": best_heur["budget_won"], "alpha": best_heur["alpha"]},
           "share_of_first_best_heuristic": gain(h1) / gain(best), "share_of_first_best_pigouvian": gain(pdft) / gain(best),
           "label": f"시뮬레이션(engine.externality 캐시 {ext['built_at']}; 15:00 이후 캐시는 엔진 23ee441 의 실측 보정 기준선·처리용량 20,000/시)"}

# Vickrey 공연형(β 를 공연 p_e 로 역산)
BETA_C = GAMMA * (1 - cp["p_early"]) / cp["p_early"]
DELTA_C = BETA_C * GAMMA / (BETA_C + GAMMA)
vick["concert"] = {"beta": BETA_C, "delta": DELTA_C, "cases": [
    {"S": sn, "mu": mn, "queue_cost_won": DELTA_C * S ** 2 / (2 * (mu - BG)), "max_wait_min": DELTA_C * S / (ALPHA * (mu - BG)),
     "max_queue_persons": DELTA_C * S / ALPHA, "toll_peak_won": DELTA_C * S / (mu - BG)}
    for sn, S in S_CASES.items() for mn, mu in (("μ_low", MU_LO), ("μ_high", MU_HI))]}
theory = {"queue": queue_tab, "queue_concert": queue_concert, "queue_S_threshold_concert": S_thresh_concert, "queue_S_threshold": S_thresh, "share_nights_with_queue": share_nights_queue,
          "shift": shift_tab, "ddc": ddc, "fruin": fruin, "vickrey": vick, "pigouvian_vs_vickrey": pig,
          "externality_cache_comparison": ext_cmp, "S_cases": S_CASES, "mu_per_min": [MU_LO, MU_HI],
          "headway_min": HEADWAY, "areas_m2": AREAS, "thresholds": TH}
C.dump(theory, "theory_queue_vickrey.json")

# ---------------------------------------------------------------- 그림
fig, axes = plt.subplots(1, 3, figsize=(15, 4.4))
ax = axes[0]
cols = {"p75(11,800)": C.AQUA, "p90": C.BLUE, "최대급(25,000)": C.PURPLE}
for row in queue_tab:
    if row["S"] not in cols or row["qmax0"] < 1:
        continue
    cur = np.array(row["curve"])
    ls = "-" if row["mu"].startswith("μ_low") else "--"
    ax.plot(cur[:, 0] * 100, 100 * (1 - cur[:, 1] / row["qmax0"]), ls, color=cols[row["S"]],
            label=f"S={row['S']}, {row['mu'].split('(')[0]}")
ax.plot(phis * 100, phis * 100, ":", color=C.MUTED, label="비례(φ)")
ax.set_xlabel("피크에서 빠진 비율 φ = 채택률 × 순응률 (%)")
ax.set_ylabel("최대 대기 인원 감소 (%)")
ax.set_title("A. 유체 대기행렬: 최대 줄은 φ보다 빨리 준다")
ax.legend(fontsize=7)
ax = axes[1]
st = pd.DataFrame(shift_tab)
for ph, col in ((0.05, C.AQUA), (0.10, C.BLUE), (0.20, C.PURPLE)):
    for mu, ls in (("μ_low", "-"), ("μ_high", "--")):
        s_ = st[(st.phi == ph) & (st.mu == mu) & (st.dt != "removed")]
        rem = st[(st.phi == ph) & (st.mu == mu) & (st.dt == "removed")].qmax_red.iloc[0]
        ax.plot(s_.dt.astype(float), 100 * s_.qmax_red, ls, marker="o", ms=3, color=col,
                label=f"φ={ph:.0%}, {mu}" if mu == "μ_low" else None)
        ax.axhline(100 * rem, color=col, lw=0.6, ls=":")
ax.set_xlabel("늦춘 시간 Δt (분)")
ax.set_ylabel("최대 대기 인원 감소 (%)")
ax.set_title("B. '늦추기'가 '빼기'만큼 되려면 Δt ≥ 줄 해소 시간")
ax.legend(fontsize=7)
ax = axes[2]
Ss = np.linspace(2000, 30000, 200)
for mname, mu, ls in (("μ_low", MU_LO - BG, "-"), ("μ_high", MU_HI - BG, "--")):
    ax.plot(Ss / 1000, DELTA * Ss ** 2 / (2 * mu) / 1e6, ls, color=C.BLUE, label=f"무요금 균형 줄 비용 ({mname})")
ax.set_xlabel("서지 규모 S (천 명, 2호선 늘어난 승차)")
ax.set_ylabel("백만 원/행사")
ax.set_title(f"C. Vickrey: 줄 비용 = δS²/(2s), δ={DELTA:.0f}원/분")
ax2 = ax.twinx()
ax2.hist(S_all / 1000, bins=30, color=C.GRAY_MARK, alpha=0.5)
ax2.set_yticks([])
ax2.grid(False)
ax.legend(fontsize=8, loc="upper left")
fig.suptitle("과제 3. 대기행렬·Vickrey 이론 점검 (도착 모양 = OA-12921 재보정, 처리용량·비용 = 가정 범위)", fontsize=12)
C.save(fig, "fig03_theory_queue_vickrey.png")
for r in queue_tab:
    print(r["S"], r["mu"], round(r["rho_peak"], 2), round(r["qmax0"]), round(r["wmax0"], 1),
          r.get("elasticity_closed_form_triangle"), r.get("elasticity_numeric_phi2"))
print(vick["beta"], vick["delta"])
for c in cases:
    print(c["S"], c["mu"], round(c["no_toll_queue_cost_won"] / 1e6, 1), "M", round(c["max_queue_wait_min"], 1),
          round(c["optimal_toll_peak_won"]), round(c["reward_max_late_won"]))
print(ext_cmp)
