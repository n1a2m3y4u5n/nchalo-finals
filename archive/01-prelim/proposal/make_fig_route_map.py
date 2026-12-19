"""그림 1 (대표 이미지): (a) 지민의 밤 동선 지도, (b) 같은 요청에 실서버가 만든 패키지 화면.

지도 배경은 app/data/walknet_jamsil.json(OSM 보행망), 역·골목 좌표는 transit.json·alleys.json,
동선은 엔진(router.plan_packages, ev-001·2인·5만 원·마곡 귀가)이 고른 방이시장 코스를 보행망 최단 경로로 그린다.
화면은 실서버(https://nchalo-seoul-night.fly.dev)를 3배 해상도로 찍은 것이다(shoot_persona.py).
"""
import heapq
import json
import math
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.collections import LineCollection
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "app" / "data"
OUT = pathlib.Path(__file__).resolve().parent / "fig"
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else OUT / "_shots"
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False})
NAVY, K, G, LG = "#1f2a5a", "#222222", "#444444", "#d9d9d9"

W = json.loads((DATA / "walknet_jamsil.json").read_text(encoding="utf-8"))
nodes = W["nodes"]
E = W["edges"]
kinds, hws = W["kinds"], W["hw"]
MAJOR = {hws.index(h) for h in ("primary", "secondary", "trunk", "tertiary") if h in hws}

LAT0, LAT1, LNG0, LNG1 = 37.4975, 37.5245, 127.0705, 127.1345
KX = math.cos(math.radians(37.51)) * 88.0 / 88.2  # 경도 1도 ≈ 위도 1도 × cos


def xy(lat, lng):
    return (lng - LNG0) * math.cos(math.radians(37.51)), lat - LAT0


# ---------- 보행망 그래프와 최단 경로
def edge_pts(e):
    """간선 e의 (lat,lng) 점 목록(u→v). geom은 u 기준 누적 차분(1e-6도)."""
    u, v = E["u"][e], E["v"][e]
    pts = [tuple(nodes[u])]
    g = E["geom"][e]
    if g:
        la, ln = round(nodes[u][0] * 1e6), round(nodes[u][1] * 1e6)
        for i in range(0, len(g), 2):
            la += g[i]; ln += g[i + 1]
            pts.append((la / 1e6, ln / 1e6))
    pts.append(tuple(nodes[v]))
    return pts


adj = {}
for e, (u, v, ln) in enumerate(zip(E["u"], E["v"], E["len"])):
    adj.setdefault(u, []).append((v, ln, e))
    adj.setdefault(v, []).append((u, ln, e))


def nearest(lat, lng):
    best, bi = 1e9, -1
    for i, (a, b) in enumerate(nodes):
        d = (a - lat) ** 2 + ((b - lng) * 0.79) ** 2
        if d < best and i in adj:
            best, bi = d, i
    return bi


def path(p, q):
    s, t = nearest(*p), nearest(*q)
    dist, prev, pq = {s: 0.0}, {}, [(0.0, s)]
    while pq:
        d, x = heapq.heappop(pq)
        if x == t:
            break
        if d > dist.get(x, 1e18):
            continue
        for y, w, e in adj.get(x, []):
            nd = d + w
            if nd < dist.get(y, 1e18):
                dist[y], prev[y] = nd, (x, e)
                heapq.heappush(pq, (nd, y))
    pts, x = [], t
    while x != s:
        px, e = prev[x]
        ep = edge_pts(e)
        if E["u"][e] != px:
            ep = ep[::-1]
        pts = ep + pts
        x = px
    return [p] + pts + [q], dist[t]


# ---------- 좌표
st = {s["name"]: (s["lat"], s["lng"]) for s in json.loads((DATA / "transit.json").read_text(encoding="utf-8"))["subway"]}
al = {a["name"]: (a["lat"], a["lng"]) for a in json.loads((DATA / "alleys.json").read_text(encoding="utf-8")) if a.get("district") == "송파구"}
KSPO = (37.519408, 127.122411)          # 엔진 앵커(올림픽공원 POI127)
STADIUM = (37.514522, 127.073648)       # 잠실종합운동장 POI109
S1 = (37.514062, 127.114885)            # 설악골추어탕 (방이시장)
S2 = (37.510667, 127.116684)            # 즉석닭꼬치 (방이시장)
legs = [path(KSPO, S1), path(S1, S2), path(S2, st["송파나루"])]
print("leg km", [round(d / 1000, 2) for _, d in legs])

# ---------- 그림
fig = plt.figure(figsize=(6.45, 2.2), dpi=500)
ax = fig.add_axes([0.0, 0.0, 0.655, 1.0])
x0, y0 = xy(LAT0, LNG0)
x1, y1 = xy(LAT1, LNG1)
ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fc="white", ec="#9a9a9a", lw=0.6, zorder=0))

minor, major, park = [], [], []
for i, (u, v) in enumerate(zip(E["u"], E["v"])):
    seg = [xy(*pt) for pt in edge_pts(i)]
    if E["park"][i]:
        park.append(seg)
    elif E["hw"][i] in MAJOR:
        major.append(seg)
    else:
        minor.append(seg)
ax.add_collection(LineCollection(minor, colors="#e6e6e6", linewidths=0.25, zorder=1))
ax.add_collection(LineCollection(park, colors="#cfdccb", linewidths=0.35, zorder=1))
ax.add_collection(LineCollection(major, colors="#c4c4c4", linewidths=0.7, zorder=1))


def label(p, s, dx=0.0, dy=0.0, size=5.6, color=K, weight="normal", ha="left", va="center", bg=True):
    x, y = xy(*p)
    ax.text(x + dx, y + dy, s, fontsize=size, color=color, fontweight=weight, ha=ha, va=va, zorder=6,
            bbox=dict(boxstyle="square,pad=0.08", fc="white", ec="none", alpha=0.85) if bg else None)


# 확산 골목(엔진 후보): 속 빈 원
for name in ("방이시장", "한성백제역 3번", "석촌시장", "석촌고분역", "삼전역 1번", "삼전역 4번", "석촌역(석촌호수)",
             "송파나루역 1번(송리단길)", "오금역", "새마을시장"):
    if name in al:
        x, y = xy(*al[name])
        ax.scatter([x], [y], s=26, facecolors="white", edgecolors=NAVY, linewidths=0.7, zorder=4)
for name, dx, dy, ha in (("석촌시장", 0.0011, -0.0001, "left"), ("석촌고분역", 0.0, -0.0013, "center"),
                         ("삼전역 1번", 0.0, 0.0012, "center"), ("석촌역(석촌호수)", 0.0011, -0.0006, "left"),
                         ("오금역", 0.0, -0.0013, "center"), ("새마을시장", -0.0011, 0.0, "right")):
    lab = {"석촌역(석촌호수)": "석촌호수", "삼전역 1번": "삼전역 골목", "석촌고분역": "석촌고분역 골목",
           "오금역": "오금역 골목", "석촌시장": "석촌시장"}.get(name, name)
    label(al[name], lab, dx=dx, dy=dy, size=5.2, color=NAVY, ha=ha)

# 역
for name in ("종합운동장", "잠실새내", "잠실", "석촌", "송파나루", "한성백제", "올림픽공원", "삼전", "석촌고분", "방이", "몽촌토성"):
    x, y = xy(*st[name])
    ax.scatter([x], [y], s=10, marker="s", facecolors="white", edgecolors=K, linewidths=0.6, zorder=5)
for name, dx, dy, ha in (("종합운동장", 0.0, -0.0012, "center"), ("잠실새내", 0.0, 0.0011, "center"),
                         ("석촌", -0.0009, -0.0009, "right"), ("한성백제", 0.0009, 0.0008, "left"), ("삼전", 0.0, -0.0011, "center")):
    label(st[name], name + "역", dx=dx, dy=dy, size=5.0, color=G, ha=ha)

# 행사장
for p, s, dx, ha in ((STADIUM, "잠실종합운동장\n(야구)", 0.0011, "left"), (KSPO, "KSPO DOME\n(공연, 21:00 종료)", -0.0011, "right")):
    x, y = xy(*p)
    ax.scatter([x], [y], s=58, marker="*", color=K, zorder=6, linewidths=0)
    label(p, s, dx=dx, dy=0.0006, size=5.8, weight="bold", ha=ha)

# 지민의 동선
for (pts, _), ls in zip(legs, ("-", "-", (0, (2.5, 1.5)))):
    seg = [xy(*q) for q in pts]
    ax.plot([a for a, _ in seg], [b for _, b in seg], color=NAVY, lw=1.6, ls=ls, solid_capstyle="round", zorder=5)
for p in (S1, S2):
    x, y = xy(*p)
    ax.scatter([x], [y], s=22, color=NAVY, zorder=7)
label(S1, "① 21:26 설악골추어탕", dx=-0.0011, dy=0.0004, size=5.6, color=NAVY, weight="bold", ha="right")
label(S2, "② 22:34 즉석닭꼬치\n(방이시장)", dx=0.0011, dy=-0.0002, size=5.6, color=NAVY, weight="bold")
label(st["송파나루"], "③ 23:08 송파나루역\n9호선 막차 00:00 → 마곡", dx=-0.0010, dy=-0.0016, size=5.6, color=NAVY, weight="bold", ha="right")
label(KSPO, "21:10 출발, 도보 16분", dx=-0.0042, dy=-0.0016, size=5.3, color=NAVY, ha="right")

# 올림픽공원역 혼잡 설명
xo, yo = xy(*st["올림픽공원"])
ax.annotate("모두 역으로 가면\n역 앞 평균 대기 35분", xy=(xo, yo), xytext=(xo - 0.0004, yo - 0.0105), fontsize=5.4, color=K,
            ha="center", va="top", zorder=7, arrowprops=dict(arrowstyle="-", lw=0.5, color=G),
            bbox=dict(boxstyle="square,pad=0.25", fc="white", ec="#9a9a9a", lw=0.5))
label(st["올림픽공원"], "올림픽공원역", dx=0.0, dy=0.0011, size=5.0, color=G, ha="center")

# 축척·방위
sx, sy = x0 + 0.0012, y0 + 0.0013
m500 = 0.5 / 111.0 * 1.0  # 위도 방향 500m를 x 단위(경도×cos)로: 1도 ≈ 111km
ax.plot([sx, sx + m500], [sy, sy], color=K, lw=0.8, zorder=6)
ax.plot([sx, sx], [sy - 0.0002, sy + 0.0002], color=K, lw=0.8); ax.plot([sx + m500, sx + m500], [sy - 0.0002, sy + 0.0002], color=K, lw=0.8)
ax.text(sx + m500 / 2, sy + 0.0005, "500m", fontsize=5.0, ha="center", va="bottom", color=K, zorder=6)
ax.annotate("N", xy=(x1 - 0.0016, y0 + 0.0068), xytext=(x1 - 0.0016, y0 + 0.0044), fontsize=5.6, ha="center", va="top",
            arrowprops=dict(arrowstyle="-|>", lw=0.6, color=K, mutation_scale=5), zorder=6)

# 범례
lx, ly = x0 + 0.0012, y1 - 0.0016
ax.plot([lx, lx + 0.0030], [ly, ly], color=NAVY, lw=1.6); ax.text(lx + 0.0036, ly, "지민의 동선(엔진 출력)", fontsize=5.2, va="center", zorder=6)
ax.scatter([lx + 0.0015], [ly - 0.0016], s=20, facecolors="white", edgecolors=NAVY, linewidths=0.7, zorder=6)
ax.text(lx + 0.0036, ly - 0.0016, "엔진이 고르는 확산 골목", fontsize=5.2, va="center", zorder=6)
ax.text(x0 + 0.0008, y0 + 0.0040, "(a)", fontsize=7.2, fontweight="bold", zorder=7)
ax.text(x1 - 0.0006, y0 + 0.0004, "지도: © OpenStreetMap contributors", fontsize=3.8, color=G, ha="right", va="bottom", zorder=7)

# ---------- (b) 실서버 화면
ax2 = fig.add_axes([0.675, 0.02, 0.32, 0.96]); ax2.axis("off")
full = Image.open(SHOTS / "packages_full.png").convert("RGB")
card = Image.open(SHOTS / "card1.png").convert("RGB")
head = full.crop((0, 0, full.width, 520))
pad = 36
canvas = Image.new("RGB", (full.width, head.height + card.height + pad + 30), (243, 244, 246))
canvas.paste(head, (0, 0))
canvas.paste(card, ((full.width - card.width) // 2, head.height + pad))
ax2.imshow(canvas, interpolation="lanczos")
ax2.add_patch(plt.Rectangle((0, 0), canvas.width - 1, canvas.height - 1, fill=False, ec="#9a9a9a", lw=0.6))
ax2.text(-40, 40, "(b)", fontsize=7.2, fontweight="bold", ha="right", va="top")

fig.savefig(OUT / "fig_route_map.png", dpi=500, facecolor="white")
print(OUT / "fig_route_map.png", canvas.size)
