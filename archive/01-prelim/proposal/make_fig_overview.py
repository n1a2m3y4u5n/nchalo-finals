"""그림 1 (논문 양식): (a) 시스템 구조 도식, (b) 시제품 화면. 흑백 선 도식, 인쇄 폭 약 14.6cm에서 본문 6pt 이상."""
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import FancyArrowPatch, Rectangle
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = pathlib.Path(__file__).resolve().parent / "fig"
OUT.mkdir(exist_ok=True)
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams["font.family"] = "Malgun Gothic"
K, G = "#111111", "#555555"

# 도식 부분을 실제 인쇄 폭(약 11.4cm = 4.5in)으로 그려 글자 크기가 그대로 인쇄되게 한다
fig = plt.figure(figsize=(4.5, 2.05), dpi=500)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 100); ax.set_ylim(0, 46); ax.axis("off")


def rect(x, y, w, h, lw=0.6, ls="-", ec=K, fc="white"):
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw, ls=ls))


def t(x, y, s, size=6.4, color=K, weight="normal", ha="left", va="center"):
    ax.text(x, y, s, fontsize=size, color=color, fontweight=weight, ha=ha, va=va, linespacing=1.15)


def arr(x1, y1, x2, y2, ls="-", lw=0.7, color=K, rad=0.0):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=6, lw=lw, ls=ls, color=color,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))


t(14.0, 44.0, "입력 데이터", 6.8, K, "bold", "center")
t(51.0, 44.0, "모델", 6.8, K, "bold", "center")
t(87.5, 44.0, "산출", 6.8, K, "bold", "center")

data = ["D1  실시간 도시데이터", "D2  역·시간대 승하차", "D3  상권 매출·점포", "D4  막차·행사 일정", "D5  생활이동·보행망"]
for i, s in enumerate(data):
    y = 37.0 - i * 7.6
    rect(1.0, y - 2.9, 26.0, 5.8)
    t(2.4, y, s, 6.2)

rect(30.5, 4.0, 41.0, 38.0, lw=0.6, ls=(0, (4, 2)), ec=G, fc="none")
mods = [("M1", "행사 감지·체류 지수"), ("M2", "퇴장 곡선·혼잡 예측"), ("M3", "GFBR 동선·동승"),
        ("M4", "좌석 한도·프론티어"), ("M5", "역혼잡 할인"), ("M6", "퇴장 파동 LP")]
for i, (k, a) in enumerate(mods):
    c, r = i % 2, i // 2
    x = 32.3 + c * 19.6; y = 35.2 - r * 10.0
    rect(x, y - 3.6, 18.0, 7.2)
    t(x + 1.1, y + 1.5, k, 6.2, K, "bold")
    t(x + 1.1, y - 1.6, a, 5.9)
t(51.0, 7.6, "실측 보정 · 이론 대조 · 표본 외 검증", 5.6, G, ha="center")

outs = [("O1  관람객", "2차·동승 귀가 패키지"), ("O2  골목 상인", "빈자리의 순증 손님"), ("O3  주최사·서울시", "퇴장 시각·효과 지표")]
for i, (a, b) in enumerate(outs):
    y = 34.5 - i * 10.4
    rect(75.5, y - 4.0, 24.0, 8.0)
    t(76.8, y + 1.6, a, 6.2)
    t(76.8, y - 1.8, b, 5.6, G)

arr(27.2, 21.8, 30.3, 21.8, lw=0.9)
arr(71.7, 24.1, 75.3, 24.1, lw=0.9)
arr(87.5, 10.3, 71.7, 6.8, ls=(0, (3, 2)), color=G, rad=-0.25)
t(75.5, 3.2, "시범 지표로 재보정", 5.6, G)
t(0.3, 1.6, "(a)", 7.0, K, "bold")

diag = OUT / "_fig1a.png"
fig.savefig(diag, dpi=500, facecolor="white")
plt.close(fig)

d = Image.open(diag).convert("RGB")
shot = ROOT / "design-review/v3/shots/final/packages--phone-light-live.png"
if shot.exists():
    from PIL import ImageDraw, ImageFont
    s = Image.open(shot).convert("RGB")
    s = s.crop((0, 0, s.width, int(s.width * 2.05)))
    h = d.height - 20
    s = s.resize((int(s.width * h / s.height), h), Image.LANCZOS)
    pad = 120
    canvas = Image.new("RGB", (d.width + pad + s.width + 6, d.height), "white")
    canvas.paste(d, (0, 0)); canvas.paste(s, (d.width + pad, 8))
    dr = ImageDraw.Draw(canvas)
    dr.rectangle((d.width + pad - 2, 7, d.width + pad + s.width + 1, 9 + h), outline="#111111", width=3)
    f = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 48)
    dr.text((d.width + 18, d.height - 72), "(b)", fill="#111111", font=f)
    d = canvas
d.save(OUT / "fig_overview.png", optimize=True)
print(OUT / "fig_overview.png", d.size)
