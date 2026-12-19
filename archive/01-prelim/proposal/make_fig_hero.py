"""그림 1 (대표 이미지, 포스터형): 왼쪽 지도에 지민의 동선과 분산 배정, 오른쪽에 직접 그린 휴대폰 목업.

인쇄 크기(15.4cm × 5.35cm) 그대로 그린다. 글자는 인쇄 기준 6.3pt 이상, 제목 12.5pt.
- 지도: app/data/walknet_jamsil.json(OSM 보행망), 역은 transit.json, 골목은 alleys.json.
- 동선: 엔진(router.plan_packages, ev-001·2인·5만 원·마곡 귀가)이 고른 방이시장 코스를 보행망 최단 경로로 그린다.
- 수치: 역 앞 최대 대기 인원 5,371명 → 66명(지하철 이용 관객 7,339명 = 공연 밤 133일 실측 중앙값, exitwave ev-001), 관객 5%·준수율 0.6에서 역 앞 최대 대기 줄 21% 감소(mc_mid_draws).
- 휴대폰 화면은 시제품 화면을 단순화한 목업이다(값은 엔진 출력과 같다). 이전 지도판은 make_fig_route_map.py.
"""
import heapq
import json
import math
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "app" / "data"
OUT = pathlib.Path(__file__).resolve().parent / "fig"
for f in ("malgun.ttf", "malgunbd.ttf"):
    fm.fontManager.addfont(f"C:/Windows/Fonts/{f}")
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False})

NAVY, NAVY2, INK, GRAY, AMBER = "#1f2a5a", "#3b4a8a", "#1f2328", "#5b6472", "#e08a1e"
W, H = 15.4, 5.35                     # cm
MAPW = 9.75                           # 지도 폭(cm)

# ------------------------------------------------------------------ 보행망
Wn = json.loads((DATA / "walknet_jamsil.json").read_text(encoding="utf-8"))
nodes, E, hws = Wn["nodes"], Wn["edges"], Wn["hw"]
MAJOR = {hws.index(h) for h in ("primary", "secondary", "trunk", "tertiary") if h in hws}


def edge_pts(e):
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
    adj.setdefault(u, []).append((v, ln, e)); adj.setdefault(v, []).append((u, ln, e))


def nearest(lat, lng):
    best, bi = 1e9, -1
    for i, (a, b) in enumerate(nodes):
        d = (a - lat) ** 2 + ((b - lng) * 0.79) ** 2
        if d < best and i in adj:
            best, bi = d, i
    return bi


def route(p, q):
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
    return [p] + pts + [q]


st = {s["name"]: (s["lat"], s["lng"]) for s in json.loads((DATA / "transit.json").read_text(encoding="utf-8"))["subway"]}
al = {a["name"]: (a["lat"], a["lng"]) for a in json.loads((DATA / "alleys.json").read_text(encoding="utf-8")) if a.get("district") == "송파구"}
KSPO = (37.519408, 127.122411)
S1, S2 = (37.514062, 127.114885), (37.510667, 127.116684)   # 설악골추어탕, 즉석닭꼬치(방이시장)

# ------------------------------------------------------------------ 지도 좌표(cm)
LAT0, LAT1 = 37.5056, 37.5233
KX = math.cos(math.radians(37.51))
scale = H / (LAT1 - LAT0)              # cm per 위도 1도
LNG0 = 127.0985


def P(lat, lng):
    return (lng - LNG0) * KX * scale, (lat - LAT0) * scale


fig = plt.figure(figsize=(W / 2.54, H / 2.54), dpi=600)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
clip = Rectangle((0, 0), MAPW, H, transform=ax.transData)

ax.add_patch(Rectangle((0, 0), MAPW, H, fc="#fbfbfc", ec="none", zorder=0))
minor, major, park = [], [], []
for i in range(len(E["u"])):
    seg = [P(*pt) for pt in edge_pts(i)]
    xs_, ys_ = [x for x, _ in seg], [y for _, y in seg]
    if max(xs_) < -0.3 or min(xs_) > MAPW + 0.3 or max(ys_) < -0.3 or min(ys_) > H + 0.3:
        continue
    (park if E["park"][i] else major if E["hw"][i] in MAJOR else minor).append(seg)
for segs, col, lw in ((minor, "#e6e8ec", 0.35), (park, "#d3e6cc", 0.7), (major, "#cfd3da", 1.1)):
    lc = LineCollection(segs, colors=col, linewidths=lw, zorder=1, capstyle="round")
    lc.set_clip_path(clip); ax.add_collection(lc)


def lab(xy, s, dx=0.0, dy=0.0, size=6.4, color=INK, weight="normal", ha="left", va="center", z=8, bg=True):
    ax.text(xy[0] + dx, xy[1] + dy, s, fontsize=size, color=color, fontweight=weight, ha=ha, va=va, zorder=z,
            bbox=dict(boxstyle="round,pad=0.18,rounding_size=0.12", fc="white", ec="none", alpha=0.92) if bg else None)


# 다른 구매자들이 흩어지는 골목(연한 화살표)
others = {"한성백제역 3번": "한성백제역 골목", "방이역 4번": "방이역 골목", "송파나루역 1번(송리단길)": "송리단길", "방이동먹자골목": "방이동 먹자골목"}
k = P(*KSPO)
for name in others:
    a = P(*al[name])
    ax.add_patch(FancyArrowPatch(k, a, arrowstyle="-|>", mutation_scale=5, lw=0.7, color=NAVY2, alpha=0.45,
                                 connectionstyle="arc3,rad=0.18", shrinkA=8, shrinkB=6, zorder=3))
for name, (dx, dy, ha) in zip(others, ((0.14, 0.17, "left"), (0.14, -0.16, "left"), (-0.14, -0.18, "right"), (-0.14, 0.17, "right"))):
    a = P(*al[name])
    ax.add_patch(Circle(a, 0.09, fc="white", ec=NAVY2, lw=0.8, zorder=6))
    lab(a, others[name], dx, dy, 6.2, NAVY2, ha=ha)
lake = P(*al["석촌역(석촌호수)"])
ax.add_patch(Circle(lake, 0.09, fc="white", ec=NAVY2, lw=0.8, zorder=6))
lab(lake, "석촌호수", 0.14, 0.17, 6.2, NAVY2)

# 역 앞 혼잡(한꺼번에 나갈 때)
o = P(*st["올림픽공원"])
for r, a_ in ((0.55, 0.12), (0.36, 0.2), (0.2, 0.35)):
    ax.add_patch(Circle(o, r, fc=AMBER, ec="none", alpha=a_, zorder=4))
ax.add_patch(Rectangle((o[0] - 0.07, o[1] - 0.07), 0.14, 0.14, fc="white", ec=INK, lw=0.7, zorder=7))
ax.text(o[0] + 0.05, o[1] - 0.72, "한꺼번에 나가면", fontsize=6.3, color=GRAY, ha="center", va="center", zorder=8)
ax.text(o[0] + 0.05, o[1] - 1.05, "역 앞 대기 최대 5,371명", fontsize=7.6, color="#b4650a", fontweight="bold", ha="center", va="center", zorder=8)
lab(o, "올림픽공원역", 0.0, 0.26, 6.2, GRAY, ha="center", bg=False)

# 공연장
ax.scatter([k[0]], [k[1]], s=70, marker="*", color=INK, zorder=9, linewidths=0)
lab(k, "KSPO DOME\n21:00 공연 종료", 0.22, 0.0, 6.8, INK, "bold", ha="left")

# 지민의 동선(흰 테두리 + 남색)
legs = [route(KSPO, S1), route(S1, S2), route(S2, st["송파나루"])]
for pts, ls in zip(legs, ("-", "-", (0, (2.2, 1.4)))):
    xy = [P(*q) for q in pts]
    xs, ys = [a for a, _ in xy], [b for _, b in xy]
    if ls == "-":
        ax.plot(xs, ys, color="white", lw=4.2, solid_capstyle="round", solid_joinstyle="round", zorder=7)
    ax.plot(xs, ys, color=NAVY, lw=2.1, ls=ls, solid_capstyle="round", solid_joinstyle="round", zorder=8)
sn = P(*st["송파나루"])
ax.add_patch(Rectangle((sn[0] - 0.07, sn[1] - 0.07), 0.14, 0.14, fc="white", ec=INK, lw=0.7, zorder=9))


def badge(xy, n):
    ax.add_patch(Circle(xy, 0.17, fc=NAVY, ec="white", lw=1.0, zorder=10))
    ax.text(xy[0], xy[1] - 0.005, n, fontsize=6.8, color="white", fontweight="bold", ha="center", va="center", zorder=11)


mid = P(37.5172, 127.1197)
badge(mid, "1"); lab(mid, "21:10 출발, 골목까지 도보 16분", 0.25, 0.02, 6.5, NAVY, "bold")
m2 = P(*S2)
badge(m2, "2"); lab(m2, "방이시장에서 2·3차", 0.0, -0.36, 6.5, NAVY, "bold", ha="center")
badge(sn, "3"); lab(sn, "23:08 송파나루역\n9호선 막차 00:00", -0.24, -0.1, 6.5, NAVY, "bold", ha="right")

# 제목 블록(왼쪽 위)
ax.add_patch(FancyBboxPatch((0.22, H - 1.78), 4.8, 1.56, boxstyle="round,pad=0,rounding_size=0.14", fc="white", ec="#e3e6ec", lw=0.6, zorder=12))
ax.text(0.42, H - 0.55, "공연이 끝나면,", fontsize=12.5, color=INK, fontweight="bold", va="center", zorder=13)
ax.text(0.42, H - 1.0, "역 대신 골목으로", fontsize=12.5, color=NAVY, fontweight="bold", va="center", zorder=13)
ax.text(0.42, H - 1.44, "출발 시각을 나누고, 2·3차와 막차 귀가까지", fontsize=6.4, color=GRAY, va="center", zorder=13)

# 효과 배지(오른쪽 아래)
bx, by = MAPW - 3.62, 0.22
ax.add_patch(FancyBboxPatch((bx, by), 3.42, 0.92, boxstyle="round,pad=0,rounding_size=0.12", fc=NAVY, ec="none", zorder=12))
ax.text(bx + 0.18, by + 0.63, "주최사가 구역별로 내보내면", fontsize=6.3, color="#d9def0", va="center", zorder=13)
ax.text(bx + 0.18, by + 0.3, "역 앞 대기 최대 66명", fontsize=7.6, color="white", fontweight="bold", va="center", zorder=13)

# 축척
sx, sy = 0.3, 0.32
m500 = 0.5 / 111.0 * scale
ax.plot([sx, sx + m500], [sy, sy], color=INK, lw=0.9, zorder=12, solid_capstyle="butt")
ax.text(sx + m500 / 2, sy + 0.13, "500m", fontsize=5.6, ha="center", va="bottom", color=INK, zorder=12)
ax.text(MAPW - 0.08, H - 0.12, "© OpenStreetMap", fontsize=4.6, color="#9aa1ab", ha="right", va="top", zorder=12)

# ------------------------------------------------------------------ 오른쪽: 휴대폰 목업
ax.add_patch(Rectangle((MAPW, 0), W - MAPW, H, fc="#eceff6", ec="none", zorder=0))
PX0, PX1, PTOP = MAPW + 0.55, W - 0.55, H - 0.3          # 폰 외곽(아래는 잘림)
ax.add_patch(FancyBboxPatch((PX0, -0.6), PX1 - PX0, PTOP + 0.6, boxstyle="round,pad=0,rounding_size=0.45", fc="#1c2030", ec="none", zorder=2))
SX0, SX1, STOP = PX0 + 0.11, PX1 - 0.11, PTOP - 0.11
ax.add_patch(FancyBboxPatch((SX0, -0.6), SX1 - SX0, STOP + 0.6, boxstyle="round,pad=0,rounding_size=0.36", fc="white", ec="none", zorder=3))
ax.add_patch(FancyBboxPatch(((SX0 + SX1) / 2 - 0.42, STOP - 0.2), 0.84, 0.13, boxstyle="round,pad=0,rounding_size=0.065", fc="#1c2030", ec="none", zorder=4))
L, R = SX0 + 0.22, SX1 - 0.22


def ptxt(x, y, s, size=6.4, color=INK, weight="normal", ha="left"):
    ax.text(x, y, s, fontsize=size, color=color, fontweight=weight, ha=ha, va="center", zorder=6)


ptxt(L, STOP - 0.14, "21:08", 5.4, INK, "bold")
y = STOP - 0.55
ptxt(L, y, "N차로", 8.6, NAVY, "bold")
ax.text(R, y, "잠실·송파", fontsize=5.6, color=GRAY, ha="right", va="center", zorder=6,
        bbox=dict(boxstyle="round,pad=0.25,rounding_size=0.3", fc="#f1f3f6", ec="none"))
y -= 0.42
ptxt(L, y, "12월 5일 · KSPO DOME 콘서트 · 2명", 5.9, GRAY)
y -= 0.4
ax.add_patch(FancyBboxPatch((L - 0.08, 0.05), R - L + 0.16, y + 0.2 - 0.05, boxstyle="round,pad=0,rounding_size=0.16", fc="white", ec="#e1e4ea", lw=0.7, zorder=4))
y -= 0.12
ax.text(L + 0.06, y, "추천 코스", fontsize=5.6, color=NAVY, fontweight="bold", ha="left", va="center", zorder=6,
        bbox=dict(boxstyle="round,pad=0.22,rounding_size=0.3", fc="#e7ebf7", ec="none"))
y -= 0.4
ptxt(L + 0.06, y, "방이시장 2·3차", 8.6, INK, "bold")
y -= 0.42
rows = (("21:10", "공연장 출발 · 도보 16분"), ("21:26", "설악골추어탕 · 식사"), ("22:34", "즉석닭꼬치 · 2차"), ("23:08", "송파나루역 · 막차 00:00"))
tx = L + 0.22
ax.plot([tx, tx], [y, y - 0.36 * 3], color="#c9cfdc", lw=0.9, zorder=5)
for i, (tm, s) in enumerate(rows):
    yy = y - i * 0.36
    ax.add_patch(Circle((tx, yy), 0.06, fc=NAVY if i in (0, 3) else "white", ec=NAVY, lw=0.8, zorder=6))
    ptxt(tx + 0.16, yy, tm, 6.3, INK, "bold")
    ptxt(tx + 0.86, yy, s, 6.3, INK)
y -= 0.36 * 3 + 0.42
ax.plot([L + 0.06, R - 0.06], [y + 0.2, y + 0.2], color="#e6e8ec", lw=0.6, zorder=5)
ptxt(L + 0.06, y - 0.05, "1인 14,850원", 8.0, INK, "bold")
ptxt(R - 0.06, y - 0.05, "6,200원 절약", 6.3, NAVY, "bold", ha="right")
y -= 0.5
ax.add_patch(FancyBboxPatch((L + 0.06, y - 0.17), R - L - 0.12, 0.36, boxstyle="round,pad=0,rounding_size=0.12", fc=NAVY, ec="none", zorder=5))
ptxt((L + R) / 2, y + 0.01, "이 코스 예약하기", 6.6, "white", "bold", ha="center")

fig.savefig(OUT / "fig_hero.png", dpi=600, facecolor="white")
print(OUT / "fig_hero.png", "final y", round(y, 2))
