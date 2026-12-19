"""그림 3 (논문 양식): (a) 2025 행사 밤 시간대 승차 비중 (b) 퇴장 모형 표본 외 시간대별 오차 (c) 순현재가치 민감도(토네이도)."""
import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXP = ROOT / "research" / "proposal" / "exp" / "out" / "exp5_departure_oos.json"
ECON = ROOT / "research" / "impact" / "econ" / "results.json"
OUT = pathlib.Path(__file__).resolve().parent / "fig"
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams.update({
    "font.family": "Malgun Gothic", "font.size": 7.0, "axes.linewidth": 0.5, "axes.edgecolor": "#111111",
    "xtick.direction": "in", "ytick.direction": "in", "xtick.major.size": 2.2, "ytick.major.size": 2.2,
    "xtick.major.width": 0.5, "ytick.major.width": 0.5, "legend.frameon": False, "axes.unicode_minus": False})
K, G = "#111111", "#6b6b6b"

ex = json.loads(EXP.read_text(encoding="utf-8"))
ec = json.loads(ECON.read_text(encoding="utf-8"))
bins = ["h18", "h19", "h20", "h21", "h22", "h23", "h24"]
labels = ["18", "19", "20", "21", "22", "23", "24"]

fig, axs = plt.subplots(1, 3, figsize=(6.05, 1.8), dpi=500, gridspec_kw={"width_ratios": [0.85, 1.0, 1.0], "wspace": 0.68})

# (a) 2025년 84밤 평균 시간대 승차 비중
obs = ex["data"]["observed_mean_shares_by_year"]["2025"]
ax = axs[0]
vals = [obs[b] * 100 for b in bins]
ax.bar(range(7), vals, width=0.62, color=["#c8c8c8"] * 3 + ["#2b2b2b", "#8c8c8c"] + ["#c8c8c8"] * 2, edgecolor=K, lw=0.5)
for x, v in enumerate(vals):
    if v > 5:
        ax.text(x, v + 1.5, f"{v:.0f}", ha="center", va="bottom", fontsize=6.6)
ax.set_xticks(range(7), labels); ax.set_ylim(0, 75); ax.set_yticks([0, 25, 50, 75])
ax.set_xlabel("승차 시각 (시)"); ax.set_ylabel("18~25시 승차 비중 (%)")
ax.text(-0.36, 1.04, "(a)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

# (b) 시간대별 표본 외 오차 (2023~24 학습 → 2025 84밤)
t = ex["test_2025"]
ax = axs[1]
for key, lab, ls, mk in [("model_oos_train2324_Tprofiled", "보정 모형", "-", "o"),
                         ("simulator_Tprofiled", "기존 가정", "--", "s"),
                         ("baseline_peak_aligned_mean_profile", "평균 프로파일", ":", "^")]:
    m = t[key]["mae_pp_per_bin"]
    ax.plot(range(7), [m[b] for b in bins], ls, color=K, lw=0.8, marker=mk, ms=2.2, mfc="white", mew=0.5,
            label=f"{lab} ({t[key]['mae_pp_overall']:.1f})")
ax.set_xticks(range(7), labels); ax.set_ylim(0, 17); ax.set_yticks([0, 4, 8, 12, 16])
ax.set_xlabel("승차 시각 (시)"); ax.set_ylabel("평균 절대오차 (%p)")
ax.legend(loc="upper left", fontsize=5.9, handlelength=2.0, borderaxespad=0.2, labelspacing=0.25)
ax.text(-0.3, 1.04, "(b)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

# (c) 토네이도: 퇴장 분산 포함, 이용률 3%, 잠실 1년 순현재가치(억 원)
tor = ec["tornado"]["with_exit_a3"]
base = tor["base_npv_median_params"] / 1e8
names = {"att_x": "계약 행사 관객 수", "cac": "이용자 획득비", "conv": "준수율", "freq": "연 구매 건수",
         "lam": "서울 내 대체율", "fixed": "플랫폼 고정비"}
rows = [r for r in tor["rows"] if r["param"] in names][:6][::-1]
ax = axs[2]
for y, r in enumerate(rows):
    lo, hi = sorted([r["npv_at_p10"] / 1e8, r["npv_at_p90"] / 1e8])
    ax.barh(y, hi - lo, left=lo, height=0.55, color="#8c8c8c", edgecolor=K, lw=0.5)
ax.axvline(base, color=K, lw=0.7, ls="--")
ax.set_yticks(range(len(rows)), [names[r["param"]] for r in rows], fontsize=6.3)
ax.set_ylim(-0.9, len(rows) - 0.4)
ax.set_xlabel("순현재가치 (억 원, 10~90분위)")
ax.set_xlim(-3.3, 0.2)
ax.text(base + 0.06, -0.55, f"기준 {base:.1f}", fontsize=6.0, ha="left", va="center")
ax.text(-0.66, 1.04, "(c)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

fig.savefig(OUT / "fig_validation.png", dpi=500, bbox_inches="tight", pad_inches=0.03, facecolor="white")
print(OUT / "fig_validation.png", "base", round(base, 2), [(r["param"], round(r["swing"] / 1e8, 2)) for r in rows[::-1]])
