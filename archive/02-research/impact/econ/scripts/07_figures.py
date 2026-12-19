"""E1-07. 그림 (PNG, 맑은 고딕). results.json·out/*.json 만 읽는다.

실행: python -P scripts/07_figures.py → figures/E1_fig*.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
FIG = ROOT / "figures"
FIG.mkdir(exist_ok=True)
R = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
ER = json.loads((OUT / "engine_runs.json").read_text(encoding="utf-8"))
QG = json.loads((OUT / "queue_grid.json").read_text(encoding="utf-8"))
E2 = json.loads((ROOT.parent / "problem" / "results.json").read_text(encoding="utf-8"))

BLUE, ORANGE, AQUA, RED = "#2a78d6", "#eb6834", "#1baf7a", "#e34948"
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3de", "#fcfcfb"
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "figure.facecolor": SURF,
                     "axes.facecolor": SURF, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "text.color": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10, "savefig.dpi": 160})
SC = R["meta"]["scenarios"]
S = R["scenarios"]


def won(x, unit=1e8):
    return x / unit


def fig_logic():
    fig, ax = plt.subplots(figsize=(12, 5.6))
    ax.set_axis_off()
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6)
    cols = [(0.2, "투입", ["플랫폼 운영비", "서울시·송파구 시범 행정", "가게 할인(이전)", "주최 쿠폰(이전)"]),
            (2.6, "활동", ["귀가 그룹 우선 역산 동선", "구매자별 순서·시각 배정", "동승 사전 편성", "구역별 퇴장 + 골목 쿠폰"]),
            (5.0, "산출", ["패키지 판매(이용률 a)", "실제 동선 이행(전환율)", "동승 성사(밀도 의존)", "역 피크에서 빠진 비율 s"]),
            (7.4, "결과(총)", ["골목 21~24시 결제", "역 대기 인원·분 감소", "택시비 절감", "ELI(체류 전환) 상승"]),
            (9.8, "순효과", ["사중손실 d 제외", "전위(대체) λ 제외", "→ 골목·송파·서울 순증", "→ 후생: 시간·잉여·환경"])]
    for x, title, items in cols:
        ax.text(x + 0.95, 5.55, title, ha="center", va="center", fontsize=12, fontweight="bold", color=INK)
        for i, t in enumerate(items):
            y = 4.6 - i * 1.15
            ax.add_patch(FancyBboxPatch((x, y - 0.38), 1.9, 0.76, boxstyle="round,pad=0.02,rounding_size=0.08",
                                        fc="white", ec=BLUE if title != "순효과" else ORANGE, lw=1.2))
            ax.text(x + 0.95, y, t, ha="center", va="center", fontsize=9, color=INK)
    for x in (2.15, 4.55, 6.95, 9.35):
        ax.add_patch(FancyArrowPatch((x, 2.9), (x + 0.4, 2.9), arrowstyle="-|>", mutation_scale=14, color=INK2, lw=1.2))
    ax.text(6, 0.05, "가정 사슬: 이용률 a × 전환율 × (1 - 사중손실 d) = 추가 체류 비율. 모든 효과는 이 값에서 출발한다.",
            ha="center", fontsize=9.5, color=INK2)
    fig.savefig(FIG / "E1_fig1_logic_model.png", bbox_inches="tight")
    plt.close(fig)


def fig_waterfall():
    s = S["0.03"]
    keys = [("spend_gross", "골목 결제(총)"), ("spend_alley_net", "확산 골목 순증"), ("spend_gu_net", "자치구(송파) 순증"),
            ("spend_seoul_net", "서울 순증"), ("io_va", "서울 부가가치 유발")]
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    y = np.arange(len(keys))[::-1]
    for yi, (k, lab) in zip(y, keys):
        lo, md, hi = s[k]
        ax.barh(yi, won(md), height=0.5, color=BLUE if k != "io_va" else AQUA)
        ax.plot([won(lo), won(hi)], [yi, yi], color=INK, lw=1.2)
        ax.text(won(hi) + 0.3, yi, f"{won(md):.2f}억 [{won(lo):.2f}~{won(hi):.2f}]", va="center", fontsize=9, color=INK)
    ax.set_yticks(y, [k[1] for k in keys])
    ax.set_xlabel("억 원/년 (잠실종합운동장 1년, 이용률 3%, 중앙값과 90% 구간)")
    ax.set_xlim(0, won(S["0.03"]["spend_gross"][2]) * 1.45)
    ax.grid(axis="y", visible=False)
    ax.set_title("총 결제에서 순증으로: 서울 단위에 남는 것은 총액의 일부", loc="left", fontsize=11)
    fig.savefig(FIG / "E1_fig2_additionality.png", bbox_inches="tight")
    plt.close(fig)


def fig_bc_curve():
    c = R["break_even_adoption"]["curve"]
    a = np.array(c["a"]) * 100
    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    ax.fill_between(a, c["bc_p5"], c["bc_p95"], color=BLUE, alpha=0.15, lw=0)
    ax.plot(a, c["bc_p50"], color=BLUE, lw=2, label="패키지만")
    ax.fill_between(a, c["bcx_p5"], c["bcx_p95"], color=ORANGE, alpha=0.12, lw=0)
    ax.plot(a, c["bcx_p50"], color=ORANGE, lw=2, label="패키지 + 주최 계약형 퇴장 분산")
    ax.axhline(1.0, color=INK2, lw=1, ls="--")
    ax.axvspan(1, 5, color=GRID, alpha=0.5, lw=0)
    ax.text(1.05, 0.03, "시범 현실 범위 1~5%", fontsize=9, color=INK2, transform=ax.get_xaxis_transform())
    ax.set_xscale("log")
    ax.set_xticks([0.5, 1, 2, 3, 5, 10, 20, 50], ["0.5", "1", "2", "3", "5", "10", "20", "50"])
    ax.set_xlabel("이용률 a (%, 로그 눈금)")
    ax.set_ylabel("B/C (시범 1년, 잠실)")
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    ax.set_title("편익/비용은 이용률에 달려 있다 (선 = 중앙값, 띠 = 90% 구간)", loc="left", fontsize=11)
    fig.savefig(FIG / "E1_fig3_bc_vs_adoption.png", bbox_inches="tight")
    plt.close(fig)


NAMES = {"nights_factor": "행사 밤 수 배수", "m_sub": "관객 중 지하철 비율", "conv": "전환율(동선 이행)", "d": "사중손실 d",
         "q_alley": "사중 중 확산 골목 비율", "phi": "퇴장 파동 집중도 φ", "dur": "퇴장 파동 길이 D", "cap": "역 처리용량 C",
         "vot": "시간가치", "w_wait": "대기 가중", "ticket": "건당 결제액", "party": "건당 인원", "delta": "가게 할인율",
         "comm": "가맹 수수료", "fee": "서비스 이용료", "kappa": "가게 한계비용률", "p_out": "서울 밖 관객 비율",
         "p_songpa": "송파 거주 비율", "lam": "서울 거주자 대체율 λ", "lam_out": "외부 관객 대체율", "lam_local": "송파 거주자 대체율",
         "lam_gu": "송파 밖 → 송파 대체율", "r_reg": "서울 역내 잔류율", "ev_w": "엔진 행사 가중", "tau": "단독 택시 성향 τ",
         "dh_km": "빈차 감소 km", "c_km": "택시 km 비용", "ef": "CO2 배출계수", "scc": "탄소 사회적 비용", "fixed": "플랫폼 고정비",
         "cac": "획득비 CAC", "freq": "1인 연 구매 건수", "cs_cost": "건당 CS 비용", "city": "시 행정 비용", "onboard": "상인 가맹 비용",
         "n_x": "주최 계약 횟수", "att_x": "계약 행사 관객", "theta_m": "쿠폰 수용 민감도", "x_cost": "계약 1회 운영비", "k3": "3년차 권역 배수",
         "fix_scale_eps": "고정비 규모 탄력성", "cac_mult": "CAC 배수", "x_rollout": "주최 계약 달성률"}


def fig_tornado():
    T = R["tornado"]["package_a3"]
    rows = T["rows"][:10][::-1]
    base = T["base_npv_median_params"] / 1e8
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    for i, r in enumerate(rows):
        lo, hi = r["npv_at_p10"] / 1e8, r["npv_at_p90"] / 1e8
        ax.barh(i, hi - base, left=base, color=BLUE, height=0.55)
        ax.barh(i, lo - base, left=base, color=ORANGE, height=0.55)
    ax.axvline(base, color=INK, lw=1)
    ax.set_yticks(range(len(rows)), [NAMES.get(r["param"], r["param"]) for r in rows])
    ax.set_xlabel(f"시범 1년 순현재가치(억 원), 이용률 3%, 나머지 매개변수 중앙값(기준 {base:.2f}억)")
    ax.grid(axis="y", visible=False)
    ax.plot([], [], color=BLUE, lw=6, label="매개변수 90백분위")
    ax.plot([], [], color=ORANGE, lw=6, label="매개변수 10백분위")
    ax.legend(loc="lower right", frameon=False, fontsize=9)
    ax.set_title("무엇이 결론을 바꾸나: 상위 10개 매개변수 (패키지만)", loc="left", fontsize=11)
    fig.savefig(FIG / "E1_fig4_tornado.png", bbox_inches="tight")
    plt.close(fig)


def fig_queue():
    g = QG["grid"]
    PM = np.array(QG["person_min"])          # (phi, dur, cap, s)
    s = np.array(g["s"])
    red = 100 * (1 - PM / PM[..., :1])
    phi, dur = np.meshgrid(np.array(g["phi"]), np.array(g["dur"]), indexing="ij")
    sh = phi * 0.77 * np.minimum(15, dur) / dur + (1 - phi) * 0.77 / 4 + 0.23 * 15 / 180
    ok = (sh >= 0.32) & (sh <= 0.42)               # E2 재보정 피크 15분 몫과 맞는 (φ, D)만
    flat = red[ok].reshape(-1, len(s))
    conv_d = 0.75 * 0.8                        # 중앙: 순응 0.75(E2) × (1 - 사중손실 0.2)
    a = s / conv_d * 100
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    ax.fill_between(a, np.percentile(flat, 5, 0), np.percentile(flat, 95, 0), color=BLUE, alpha=0.15, lw=0)
    ax.plot(a, np.median(flat, 0), color=BLUE, lw=2, label="역 대기 인원·분 총량 감소 (E1, 실측 140일 대기행렬)")
    ea = np.array([float(k) for k in E2["dose_response"]["main_baseball"]]) * 100
    ep = np.array([v["red_peak15"][0] for v in E2["dose_response"]["main_baseball"].values()]) * 100
    ax.plot(ea, ep, color=ORANGE, lw=2, marker="o", ms=4, label="역 15분 피크 인원 감소 (E2 재보정)")
    ax.plot(a, a, color=INK2, lw=1.2, ls="--", label="엔진 원값: 15분 피크 감소 (이용률과 거의 같음, 과대)")
    ax.set_xlim(0, 30)
    ax.set_ylim(0, 100)
    ax.set_xlabel("이용률 a (%). E1은 순응 0.75·사중손실 0.2 중앙 가정에서 s = 0.6a")
    ax.set_ylabel("감소율 (%)")
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    ax.set_title("대기 시간은 피크보다 빨리 준다: 줄은 처리용량을 넘는 부분에서만 생긴다", loc="left", fontsize=11)
    fig.savefig(FIG / "E1_fig5_queue_convexity.png", bbox_inches="tight")
    plt.close(fig)


def fig_density():
    runs = pd.DataFrame([r for r in ER["runs_5000"] if "error" not in r])
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for ev, col, lab in (("ev-002", BLUE, "잠실 1.1만 명 행사"), ("ev-001", ORANGE, "KSPO 1.5만 명 행사")):
        g = runs[runs.event_id == ev].groupby("adoption").agg(n=("n_adopters", "mean"), m=("match_rate_adopters", "mean"),
                                                              sd=("match_rate_adopters", "std"))
        ax.errorbar(g.n, 100 * g.m, yerr=100 * g.sd, color=col, lw=2, marker="o", ms=5, capsize=3, label=lab)
    exc = np.median(pd.read_csv(ROOT.parents[1] / "evidence" / "out" / "subway_event_days_2025.csv").query(
        "station == '종합운동장(2)·비시즌기준'")["excess_evening"]) / 0.953 / 0.5
    for a in (0.01, 0.03, 0.05):
        ax.axvline(a * exc, color=INK2, lw=1, ls=":")
        ax.text(a * exc, 52, f" 실제 밤\n 이용률 {a:.0%}", fontsize=8.5, color=INK2)
    e2a = np.array([0.01, 0.02, 0.03, 0.05, 0.10, 0.20])
    e2m = [E2["dose_response"]["main_baseball"][f"{x:.3f}"]["match_follow_real"] for x in e2a]
    ax.errorbar(e2a * exc, [100 * m[0] for m in e2m], yerr=[[100 * (m[0] - m[1]) for m in e2m], [100 * (m[2] - m[0]) for m in e2m]],
                color=AQUA, lw=0, elinewidth=1.2, marker="s", ms=6, capsize=3, label="E2 재보정(실제 밀도, 순응 0.75, 90%)")
    ax.axhline(20.8, color=RED, lw=1, ls="--")
    ax.text(60, 22.5, "일본 2019 실시간 동승 실증 20.8%", fontsize=8.5, color=INK2)
    ax.set_xscale("log")
    ax.set_xlabel("한 행사 밤 구매자 수 (명, 로그 눈금)")
    ax.set_ylabel("구매자 중 동승 성사율 (%)")
    ax.set_ylim(15, 95)
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 0.12), frameon=False, fontsize=9)
    ax.set_title("밀도의 경제: 구매자가 많을수록 동승이 잘 묶인다 (선 = 엔진 원값, 네모 = E2 재보정, 비용편익에 사용)", loc="left", fontsize=10.5)
    fig.savefig(FIG / "E1_fig6_density_economies.png", bbox_inches="tight")
    plt.close(fig)


def fig_ledger():
    L = S["0.03"]["ledger"]
    items = sorted(L.items(), key=lambda kv: kv[1][1])
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for i, (k, (lo, md, hi)) in enumerate(items):
        ax.barh(i, md / 1e8, color=BLUE if md >= 0 else RED, height=0.55)
        ax.plot([lo / 1e8, hi / 1e8], [i, i], color=INK, lw=1)
    ax.axvline(0, color=INK, lw=1)
    ax.set_yticks(range(len(items)), [k.replace(chr(0x2212), "-") for k, _ in items])
    ax.set_xlabel("억 원/년 (시범 1년, 이용률 3%, 중앙값과 90% 구간). 합계 = 사회적 순편익")
    ax.grid(axis="y", visible=False)
    ax.set_title("누가 얻고 누가 내나 (이전은 서로 상쇄, 실질 비용·편익만 합계에 남음)", loc="left", fontsize=11)
    fig.savefig(FIG / "E1_fig7_stakeholders.png", bbox_inches="tight")
    plt.close(fig)


def main():
    fig_logic()
    fig_waterfall()
    fig_bc_curve()
    fig_tornado()
    fig_queue()
    fig_density()
    fig_ledger()
    print("figures:", sorted(p.name for p in FIG.glob("E1_fig*.png")))


if __name__ == "__main__":
    main()
