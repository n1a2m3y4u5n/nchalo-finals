"""그림 3 (기획): N차로 운영 구조. 누가 누구에게 무엇을 주고 얼마를 내는가. 인쇄 폭 약 14cm."""
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = pathlib.Path(__file__).resolve().parent / "fig"
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False})
NAVY, K, G = "#1f2a5a", "#222222", "#444444"

fig = plt.figure(figsize=(5.6, 2.55), dpi=500)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 112); ax.set_ylim(0, 51); ax.axis("off")


def node(x, y, w, h, title, sub, main=False):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0,rounding_size=1.2",
                                fc="#eef0f6" if main else "white", ec=NAVY if main else "#888888", lw=1.0 if main else 0.6))
    ax.text(x, y + 1.6, title, ha="center", va="center", fontsize=7.3, fontweight="bold", color=NAVY if main else K)
    ax.text(x, y - 2.0, sub, ha="center", va="center", fontsize=5.9, color=G)


def arr(p, q, label, money=True, lx=None, ly=None, rad=0.0, ha="center"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=6, lw=0.8 if money else 0.6,
                                 ls="-" if money else (0, (3, 2)), color=NAVY if money else G,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    mx = lx if lx is not None else (p[0] + q[0]) / 2
    my = ly if ly is not None else (p[1] + q[1]) / 2
    ax.text(mx, my, label, ha=ha, va="center", fontsize=6.0, color=NAVY if money else G,
            fontweight="bold" if money else "normal", bbox=dict(boxstyle="square,pad=0.15", fc="white", ec="none"))


node(56, 27, 25, 11, "N차로", "코스 생성 · 출발 배정 · 정산", main=True)
node(13, 42, 22, 9, "관객", "야구·공연 관람객")
node(99, 42, 22, 9, "골목 거점", "식당·체험·문화 공간")
node(13, 9, 22, 9, "예매처", "NOL 등 티켓 판매")
node(42, 9, 22, 9, "주최사·구단", "공연기획사, LG·두산")
node(70, 9, 22, 9, "서울시·송파구", "야간경제 정책")
node(99, 9, 22, 9, "택시 호출 플랫폼", "동성 동승·대형택시")

# 관객 ↔ 가게, 관객 ↔ N차로
arr((24.5, 44.5), (87.5, 44.5), "이용 요금: 거점에서 할인가로 결제", lx=56, ly=46.6)
arr((24.5, 40.5), (43.5, 30.0), "이용료 1인 1,500원\n+ 예약금(환급)", lx=29.5, ly=33.6, ha="center")
arr((43.5, 25.5), (24.5, 38.0), "코스·출발 시각·동승 조", money=False, lx=27.5, ly=27.5)
# 가게 ↔ N차로
arr((87.5, 40.5), (68.5, 30.0), "새 손님 1인당 1,000원", lx=82.5, ly=33.6)
arr((68.5, 25.5), (87.5, 38.0), "오늘 올 팀·시각", money=False, lx=85.0, ly=27.5)
# 아래 줄
arr((13, 13.5), (44.0, 22.0), "예매 완료 화면에서 판매", money=False, lx=21.0, ly=20.6)
arr((42, 13.5), (51.0, 21.5), "퇴장 계약 1인 300원\n+ 쿠폰 예산", lx=55.0, ly=15.6)
arr((70, 13.5), (61.0, 21.5), "측정 리포트\n연 3,000만 원", lx=76.0, ly=18.0)
arr((68.5, 22.0), (99, 13.5), "동승 호출", money=False, lx=90.5, ly=19.2)

ax.plot([3, 9], [1.4, 1.4], color=NAVY, lw=0.8); ax.text(10, 1.4, "돈의 흐름", fontsize=6.0, va="center", color=NAVY)
ax.plot([24, 30], [1.4, 1.4], color=G, lw=0.6, ls=(0, (3, 2))); ax.text(31, 1.4, "서비스·정보의 흐름", fontsize=6.0, va="center", color=G)

fig.savefig(OUT / "fig_business.png", dpi=500, facecolor="white")
print(OUT / "fig_business.png")
