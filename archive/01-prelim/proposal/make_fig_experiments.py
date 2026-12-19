"""그림 2: 시뮬레이션 결과(2023~25년 실측 보정).

(a) 같은 구매자를 두고 배정 방식만 바꾼 동승 성사율(exp4b_adopt05, 이용률 5%, 전원 준수, 30회 평균)
(b) 이용률에 따른 종합운동장역 최대 대기 줄·15분 최대 인원 감소(mc_mid_draws, 준수율 0.60, 음영 0.43~0.75)
(c) KSPO DOME 공연 뒤 올림픽공원역 앞 대기 인원. 지하철 이용 관객은 공연 밤 133일의 실측 중앙값 7,339명
    (research/impact/problem/out/concert_profile.json, KSPO S_median; OA-12921 5·8호선 + OA-22441 9호선)이고,
    모두 종료 후 8분 안에 나온다고 가정한다(app/engine/exitwave.plan_exit_waves, ev-001).
"""
import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager as fm

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXP = ROOT / "research" / "proposal" / "exp"
OUT = pathlib.Path(__file__).resolve().parent / "fig"
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams.update({
    "font.family": "Malgun Gothic", "font.size": 7.0, "axes.linewidth": 0.5, "axes.edgecolor": "#333333",
    "xtick.direction": "out", "ytick.direction": "out", "xtick.major.size": 2.2, "ytick.major.size": 2.2,
    "xtick.major.width": 0.5, "ytick.major.width": 0.5, "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False, "axes.unicode_minus": False})
NAVY, K, G, LG = "#1f2a5a", "#222222", "#7a7a7a", "#c9c9c9"

fig, axs = plt.subplots(1, 3, figsize=(6.05, 1.62), dpi=500, gridspec_kw={"width_ratios": [0.9, 1.05, 1.15], "wspace": 0.42})

# (a) 동승 성사율: 실시간 → 사후 → 막차 역산 배정
ab = json.loads((EXP / "out" / "exp4b_adopt05.json").read_text(encoding="utf-8"))["summary"]
keys = [("realtime_pooling", "실시간\n매칭"), ("independent_posthoc", "예매 후\n일괄 매칭"), ("gfbr", "막차 역산\n배정")]
vals = [ab[k]["match_among_buyers"]["mean"] for k, _ in keys]
ax = axs[0]
ax.bar(range(3), vals, width=0.58, color=[LG, "#8c95b5", NAVY], edgecolor="none")
for x, v in enumerate(vals):
    ax.text(x, v + 2.5, f"{v:.0f}%", ha="center", va="bottom", fontsize=7.0, fontweight="bold" if x == 2 else "normal")
ax.annotate("", xy=(1, vals[1] + 13), xytext=(0, vals[0] + 13), arrowprops=dict(arrowstyle="-|>", lw=0.6, color=G, mutation_scale=5))
ax.text(0.5, vals[1] + 15.5, f"+{vals[1]-vals[0]:.0f}%p", ha="center", fontsize=6.2, color=G)
ax.annotate("", xy=(2, vals[2] + 13), xytext=(1, vals[1] + 13), arrowprops=dict(arrowstyle="-|>", lw=0.6, color=G, mutation_scale=5))
ax.text(1.5, vals[2] + 15.5, f"+{vals[2]-vals[1]:.0f}%p", ha="center", fontsize=6.2, color=G)
ax.set_xticks(range(3), [lab for _, lab in keys], fontsize=6.4)
ax.set_ylim(0, 118); ax.set_yticks([0, 25, 50, 75, 100]); ax.set_ylabel("동승 성사율 (%)")
ax.text(-0.36, 1.05, "(a)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

# (b) 이용률별 감소율
df = pd.read_csv(EXP / "out" / "mc_mid_draws.csv.gz")
ax = axs[1]
for col, lab, ls, mk in (("red_qmax", "역 앞 최대 대기 줄", "-", "o"), ("red_peak15", "역 15분 최대 인원", "--", "s")):
    mid = df[df.scenario == "mid_baseball"].groupby("adoption")[col].median() * 100
    lo = df[df.scenario == "kobe_baseball"].groupby("adoption")[col].median() * 100
    hi = df[df.scenario == "main_baseball"].groupby("adoption")[col].median() * 100
    sel = mid.index <= 0.2
    x = mid.index[sel] * 100
    ax.fill_between(x, lo[sel].values, hi[sel].values, color=NAVY if col == "red_qmax" else G, alpha=0.12, lw=0)
    ax.plot(x, mid[sel].values, ls, color=NAVY if col == "red_qmax" else G, lw=1.0, marker=mk, ms=2.2, mfc="white", mew=0.6, label=lab)
    if col == "red_qmax":
        for a in (0.03, 0.05):
            ax.annotate(f"{mid[a]:.0f}%", xy=(a * 100, mid[a]), xytext=(a * 100 + 1.2, mid[a] - 6), fontsize=6.2, color=NAVY,
                        arrowprops=dict(arrowstyle="-", lw=0.4, color=NAVY))
ax.set_xlim(0, 20.5); ax.set_ylim(0, 85); ax.set_xticks([0, 5, 10, 15, 20])
ax.set_xlabel("이용률 (관객 중 구매자, %)"); ax.set_ylabel("감소율 (%)")
ax.legend(loc="upper left", fontsize=6.2, handlelength=2.0)
ax.text(-0.3, 1.05, "(b)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

# (c) 구역별 시차 퇴장: 역 앞 대기 인원
import sys as _sys
_sys.path.insert(0, str(ROOT / "app"))
from engine import exitwave as _xw  # noqa: E402
SUBWAY = int(json.loads((ROOT / "research" / "impact" / "problem" / "out" / "concert_profile.json").read_text(encoding="utf-8"))["KSPO"]["observed"]["S_median"])
ev = _xw.plan_exit_waves(event_id="ev-001", attendance=SUBWAY)
tl = ev["timeline"]
m = [r["min"] for r in tl]
ax = axs[2]
for key, run, lab, color, ls in (("queue_all_at_once", "all_at_once", "한꺼번에 퇴장", G, "-"),
                                 ("queue_expected", "waves_expected_compliance", "쿠폰으로 자발 분산", "#8c95b5", "--"),
                                 ("queue_waves", "waves", "구역별 시차 퇴장", NAVY, "-")):
    qm = ev[run]["queue_max"]
    ax.plot(m, [r[key] / 1000 for r in tl], ls, color=color, lw=1.1, label=f"{lab}: {qm:,}명")
ax.set_xlim(0, 70); ax.set_xticks([0, 20, 40, 60]); ax.set_ylim(0, 8.2); ax.set_yticks([0, 2, 4, 6, 8])
ax.set_xlabel("공연 종료 후 (분)"); ax.set_ylabel("역 앞 대기 인원 (천 명)")
ax.legend(loc="upper right", fontsize=5.8, handlelength=1.8, title="역 앞 최대 대기 인원", title_fontsize=5.8, borderaxespad=0.1, labelspacing=0.3)
ax.text(-0.3, 1.05, "(c)", transform=ax.transAxes, fontsize=7.8, fontweight="bold")

fig.savefig(OUT / "fig_experiments.png", dpi=500, bbox_inches="tight", pad_inches=0.03, facecolor="white")
print(OUT / "fig_experiments.png", [round(v, 1) for v in vals], ev["all_at_once"]["queue_max"], ev["waves"]["queue_max"], ev["waves_expected_compliance"]["queue_max"])
