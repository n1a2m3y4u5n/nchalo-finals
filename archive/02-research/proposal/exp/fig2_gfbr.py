"""그림 2: GFBR 귀가 그룹 우선 배정의 효과(실험 4-B)와 계산 시간(실험 3). out/*.json 만 읽는다.
사용: python -P research/proposal/exp/fig2_gfbr.py → fig/fig2_gfbr_match_latency.png
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

EXP = Path(__file__).resolve().parent
for f in ("Malgun Gothic", "NanumGothic", "AppleGothic"):
    if any(f in x.name for x in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = f
        break
plt.rcParams["axes.unicode_minus"] = False
A = json.load(open(EXP / "out" / "exp4_ablation.json", encoding="utf-8"))
S = json.load(open(EXP / "out" / "exp3_scaling.json", encoding="utf-8"))
BLUE, GREY, LIGHT = "#1f5fbf", "#9a9a9a", "#c9c9c9"

fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 3.0), dpi=200, gridspec_kw={"width_ratios": [1, 1.15]})
B = A["summary"]["B"]
names = [("gfbr", "귀가 그룹 먼저\n(N차로 GFBR)"), ("independent_posthoc", "독립 경로\n+ 사후 매칭"),
         ("realtime_pooling", "독립 경로\n+ 실시간 매칭")]
vals = [B[k]["match_among_buyers"] for k, _ in names]
y = [v["mean"] for v in vals]
err = [[v["mean"] - v["lo"] for v in vals], [v["hi"] - v["mean"] for v in vals]]
bars = a1.bar(range(3), y, color=[BLUE, LIGHT, LIGHT], width=0.62, yerr=err, capsize=3, ecolor="#555")
for i, v in enumerate(y):
    a1.text(i, v + 2.5, f"{v:.0f}%", ha="center", fontsize=8.5, color="#222")
a1.set_xticks(range(3))
a1.set_xticklabels([n for _, n in names], fontsize=7.2)
a1.set_ylim(0, 100)
a1.set_ylabel("동승 성사율(패키지 이용자 대비, %)", fontsize=8)
a1.set_title("① 같은 구매자·골목, 배정 방식만 바꿈", fontsize=8.5, loc="left")

rows_c = S["cluster"]["rows"]
rows_d = S["dispatch_one_package_worst_case"]["rows"]
N = [r["N"] for r in rows_c]
tot = [c["p50_ms"] + d["p50_ms"] for c, d in zip(rows_c, rows_d)]
a2.loglog(N, [r["p50_ms"] for r in rows_c], "--o", color=GREY, ms=3, lw=1.3, label="귀가 그룹 만들기")
a2.loglog(N, tot, "-o", color=BLUE, ms=3.5, lw=2, label="그룹 + 골목·종료 시각·출발 배정")
pp = S["plan_packages"]["p50_ms"]
a2.axhline(pp, color="#d9730d", lw=1.2, ls=":")
a2.text(N[-1], pp * 0.55, f"패키지 동선 생성 {pp:.0f}ms(웜, 구매자 수와 무관)", fontsize=6.6, color="#d9730d", ha="right")
a2.axhline(1000, color="#bbb", lw=0.8)
a2.text(N[0], 1150, "1초", fontsize=6.8, color="#888")
for n_, t in zip(N, tot):
    a2.text(n_, t * 1.35, f"{t/1000:.1f}s" if t >= 1000 else f"{t:.0f}ms", ha="center", fontsize=6.6, color=BLUE)
a2.set_xlabel("구매자 수(명, 패키지 1개에 전원 — 최악)", fontsize=7.5)
a2.set_ylabel("p50 계산 시간(ms)", fontsize=8)
a2.set_title("② 3만 명 행사, 이 PC 단일 코어", fontsize=8.5, loc="left")
a2.legend(fontsize=6.6, frameon=False, loc="lower right")
for ax in (a1, a2):
    ax.tick_params(labelsize=7)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    ax.grid(axis="y", color="#eeeeee", lw=0.7)
fig.suptitle("GFBR: 이용률 10%·30시드 동승 성사(평균±95% CI)와 확장성 — 시뮬레이션(샘플 행사)", fontsize=8.3,
             x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.94))
fig.savefig(EXP / "fig" / "fig2_gfbr_match_latency.png")
print("saved")
