"""O7 실제 보행 네트워크(OpenStreetMap) 위의 밝은 길 최단경로.

데이터: data/walknet_<area>.json (pipeline/build_walknet.py가 생성, "© OpenStreetMap contributors (ODbL)").
처음 쓸 때 지역별로 한 번 읽어 메모리에 둔다(파일 mtime이 바뀌면 다시 읽음, 스레드 안전).

간선 비용(모드별) = 길이 × max(0.5, 1 + 어두움 벌점 × (1 − lit) + 도로 등급 벌점 + 공원·수변·안심귀갓길 가감)
  - lit: 간선 길이 중 밝다고 본 비율(가로등 100 m 격자·도로 등급·영업 점포·안심귀갓길·OSM lit 태그, 빌드 스크립트 참고)
  - walk: 거의 최단거리. night_safe: 어두운 길을 강하게 피하고
    안심귀갓길을 선호, 뒷골목(service)·비포장(track)·산길(path)에 벌점.
경로 탐색
  - shortest_path: 출발·도착점을 가장 가까운 간선 위 점으로 붙이고(cKDTree, 간선을 15 m 간격 표본으로 색인)
    그 간선 양 끝을 가상 시작·도착으로 둔 A*(휴리스틱 = 직선거리 × 그 모드의 최소 비용 계수, 허용적).
  - route_many: scipy.sparse.csgraph.dijkstra(C 구현)로 한 출발점에서 트리를 만들어 여러 도착점에
    재사용(라우터 도보 구간용). 같은 비용이므로 A*와 결과가 같다.

공개 함수 (모두 JSON 직렬화 가능한 dict 반환)
  available(area) -> bool
  info(area) -> dict
  snap(area, p) -> dict
  shortest_path(area, a, b, mode='walk') -> {line, distance_km, minutes, lit_ratio, mode, ...}
  route_many(area, a, targets, mode='walk') -> [shortest_path 형식 | None]
그래프 파일이 없으면 WalknetUnavailable(LookupError). 대체 동작은 engine/hooks_walknet.py가 맡는다.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import threading
from collections import OrderedDict

import numpy as np

from . import data, geo

ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
DATA_SOURCES = ["OSM", "OA-22205", "OA-21695", "OA-16094"]
M_PER_DEG = math.pi / 180.0 * 6371008.8
SNAP_STEP_M = 15.0
MAX_SNAP_M = 800.0
REUSE_MULT = 3.0
INF = float("inf")

HW_ALL = ["footway", "path", "pedestrian", "steps", "cycleway", "track", "living_street", "residential", "service",
          "unclassified", "tertiary", "secondary", "primary", "trunk"]
MAJOR = {"primary", "secondary", "trunk"}

# 모드별 비용 계수: dark = 어두움 벌점, road = 도로 등급 벌점, park/river/safe = 해당 간선 가감
MODES: dict[str, dict] = {
    "walk": {"dark": 0.15, "park": 0.0, "river": 0.0, "safe": 0.0,
             "road": {"primary": 0.10, "trunk": 0.15, "secondary": 0.08, "tertiary": 0.05, "steps": 0.15,
                      "track": 0.20, "path": 0.05, "service": 0.05}},
    "night_safe": {"dark": 2.5, "park": 0.1, "river": 0.0, "safe": -0.25,
                   "road": {"trunk": 0.1, "unclassified": 0.15, "residential": 0.1, "living_street": 0.1,
                            "service": 0.4, "steps": 0.3, "track": 0.8, "path": 0.5, "footway": 0.05,
                            "cycleway": 0.15}},
}
PUBLIC_MODES = ("walk", "night_safe")
# 밤길 가중(밝기·큰길·공원) 때문에 가장 짧은 길보다 눈에 띄게 돌아가면 가장 짧은 길을 쓴다(#710):
# 가중 경로가 최단 경로의 DETOUR_CAP_RATIO 배와 +DETOUR_CAP_M 을 **모두** 넘을 때만. 400 m 구간이면 +150 m(1.38배)까지,
# 1.5 km 구간이면 +300 m(1.2배)까지 밝은 길을 고른다.
SHORTEST = "_shortest"
MODES[SHORTEST] = {"dark": 0.0, "park": 0.0, "river": 0.0, "safe": 0.0, "road": {}}
DETOUR_CAP_RATIO = 1.2
DETOUR_CAP_M = 150.0


class WalknetUnavailable(LookupError):
    """지역 보행 네트워크 파일이 없거나 비활성화됨."""


# =========================================================================== 끊긴 길 끝 잇기(#710)
# OSM 에는 실제로는 이어진 길이 몇 m 떨어져 따로 그려진 곳이 많다(건물 앞 보도 끝과 큰길 보도, 주차장 길과 골목).
# 그대로 두면 A* 가 수백 m 돌아간다(세종문화회관 → 내수동: 직선 360 m 를 690 m 로). 적재할 때 이어진 간선이 하나뿐인
# 길 끝을 BRIDGE_M 안의 다른 길에 짧은 보행 간선으로 잇는다. 이미 가까이 이어져 있으면(그래프로 BRIDGE_SAVE_M 안) 잇지 않고,
# 큰길(primary·secondary·trunk)에 붙이거나 큰길을 가로지르는 잇기는 하지 않는다(횡단보도 없는 무단횡단을 만들지 않게).
BRIDGE_M = 12.0
BRIDGE_SAVE_M = 40.0
BRIDGE_END_M = 3.0          # 투영점이 간선 끝에서 이만큼 안이면 새 점 대신 그 끝점에 잇는다


def _hav_m(a, b) -> float:
    return geo.haversine_km(a[0], a[1], b[0], b[1]) * 1000.0


def _seg_cross(p, q, r, s) -> bool:
    """평면 선분 pq 와 rs 가 끝점이 아닌 곳에서 엇갈리는가."""
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = orient(r, s, p), orient(r, s, q), orient(p, q, r), orient(p, q, s)
    return d1 * d2 < 0 and d3 * d4 < 0


def bridge_gaps(obj: dict, max_m: float = BRIDGE_M) -> tuple[dict, int]:
    """보행망 파일 dict 의 끊긴 길 끝을 잇는다 -> (새 dict, 이은 수). 원본은 바꾸지 않는다."""
    from scipy.spatial import cKDTree
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    nodes = [list(map(float, p)) for p in obj["nodes"]]
    E = {k: list(v) for k, v in obj["edges"].items()}
    m = len(E["u"])
    if not nodes or m == 0 or max_m <= 0:
        return obj, 0
    E.setdefault("name", [0] * m)
    hw_names = list(obj["hw"])
    major_i = {i for i, h in enumerate(hw_names) if h in MAJOR}
    foot_i = hw_names.index("footway") if "footway" in hw_names else 0
    lat0 = sum(p[0] for p in nodes) / len(nodes)
    kx, ky = M_PER_DEG * math.cos(math.radians(lat0)), M_PER_DEG

    def xy(p):
        return (p[1] * kx, p[0] * ky)

    def pts_of(e):
        u, v = E["u"][e], E["v"][e]
        out = [tuple(nodes[u])]
        g = E["geom"][e] or []
        la, ln = round(nodes[u][0] * 1e6), round(nodes[u][1] * 1e6)
        for i in range(0, len(g), 2):
            la += g[i]
            ln += g[i + 1]
            out.append((la / 1e6, ln / 1e6))
        out.append(tuple(nodes[v]))
        return out

    deg = [0] * len(nodes)
    for u, v in zip(E["u"], E["v"]):
        if u != v:
            deg[u] += 1
            deg[v] += 1
    ends = [i for i, d in enumerate(deg) if d == 1]
    if not ends:
        return obj, 0
    # 간선 표본(4 m 간격) 색인: 가까운 간선 후보 찾기
    sx, se = [], []
    geoms = [pts_of(e) for e in range(m)]
    for e, pts in enumerate(geoms):
        for i in range(len(pts) - 1):
            a, b = xy(pts[i]), xy(pts[i + 1])
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            k = max(1, int(L // 4.0) + 1)
            for j in range(k + 1):
                t = j / k
                sx.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                se.append(e)
    tree = cKDTree(np.asarray(sx))
    se = np.asarray(se)
    # 길이 그래프(이미 가까이 이어져 있는지 보려고)
    G = csr_matrix((np.concatenate([E["len"], E["len"]]), (np.concatenate([E["u"], E["v"]]), np.concatenate([E["v"], E["u"]]))),
                   shape=(len(nodes), len(nodes)))

    def project(e, p):
        """-> (거리 m, 간선 앞에서부터 실제 길이 오프셋, 투영점 (lat,lng), 조각 번호)."""
        pts = geoms[e]
        P = xy(p)
        best = (INF, 0.0, pts[0], 0)
        acc = 0.0
        for i in range(len(pts) - 1):
            a, b = xy(pts[i]), xy(pts[i + 1])
            dx, dy = b[0] - a[0], b[1] - a[1]
            L2 = dx * dx + dy * dy
            L = math.sqrt(L2)
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((P[0] - a[0]) * dx + (P[1] - a[1]) * dy) / L2))
            d = math.hypot(P[0] - (a[0] + t * dx), P[1] - (a[1] + t * dy))
            if d < best[0]:
                q = (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t)
                best = (d, acc + L * t, q, i)
            acc += L
        scale = E["len"][e] / (acc or 1.0)
        return best[0], best[1] * scale, best[2], best[3]

    def crosses_major(p, q):
        P, Q = xy(p), xy(q)
        mid = ((P[0] + Q[0]) / 2, (P[1] + Q[1]) / 2)
        for e in set(se[tree.query_ball_point(mid, max_m / 2 + 8.0)].tolist()):
            if E["hw"][e] not in major_i:
                continue
            pts = geoms[e]
            for i in range(len(pts) - 1):
                if _seg_cross(P, Q, xy(pts[i]), xy(pts[i + 1])):
                    return True
        return False

    plans = []                                            # (끝점, 간선, 오프셋, 투영점, 거리)
    near = dijkstra(G, directed=False, indices=ends, limit=BRIDGE_SAVE_M + max_m)
    for row, d in enumerate(ends):
        p = nodes[d]
        cand = set(se[tree.query_ball_point(xy(p), max_m + 3.0)].tolist())
        best = None
        for e in cand:
            u, v = E["u"][e], E["v"][e]
            if d in (u, v) or E["hw"][e] in major_i:     # 큰길 차도에 붙이면 아무 데서나 길을 건너게 된다
                continue
            gap, off, q, _ = project(e, p)
            if gap > max_m or gap < 0.5:
                continue
            via = min(near[row][u] + off, near[row][v] + (E["len"][e] - off))
            if via <= BRIDGE_SAVE_M:                       # 이미 가까이 이어져 있다
                continue
            if crosses_major(p, q):
                continue
            if best is None or gap < best[4]:
                best = (d, e, off, q, gap)
        if best:
            plans.append(best)
    if not plans:
        return obj, 0
    # 간선별로 투영점에서 쪼갠다(끝 가까이면 끝점을 쓴다)
    by_edge: dict[int, list] = {}
    for d, e, off, q, _ in plans:
        by_edge.setdefault(e, []).append((off, q, d))
    links = []                                            # (끝점, 대상 점, 밝기)
    for e, items in by_edge.items():
        items.sort()
        L = E["len"][e]
        cuts = []                                         # (오프셋, 점 번호)
        for off, q, d in items:
            if off <= BRIDGE_END_M:
                links.append((d, E["u"][e], E["lit"][e]))
            elif L - off <= BRIDGE_END_M:
                links.append((d, E["v"][e], E["lit"][e]))
            else:
                if cuts and abs(cuts[-1][0] - off) < 1.0:
                    links.append((d, cuts[-1][1], E["lit"][e]))
                    continue
                nodes.append([round(q[0], 6), round(q[1], 6)])
                cuts.append((off, len(nodes) - 1))
                links.append((d, len(nodes) - 1, E["lit"][e]))
        if not cuts:
            continue
        # 간선 e 를 cuts 로 나눈다: 원래 자리는 첫 조각, 나머지는 뒤에 붙인다
        pts = geoms[e]
        cum = [0.0]
        for i in range(len(pts) - 1):
            cum.append(cum[-1] + math.hypot(xy(pts[i + 1])[0] - xy(pts[i])[0], xy(pts[i + 1])[1] - xy(pts[i])[1]))
        scale = (cum[-1] or 1.0) / (L or 1.0)
        bounds = [(0.0, E["u"][e])] + cuts + [(L, E["v"][e])]
        attrs = {k: E[k][e] for k in E if k not in ("u", "v", "len", "geom")}
        for j, ((o0, n0), (o1, n1)) in enumerate(zip(bounds, bounds[1:])):
            inner = [pts[i] for i in range(1, len(pts) - 1) if o0 * scale < cum[i] < o1 * scale]
            g, pla, pln = [], round(nodes[n0][0] * 1e6), round(nodes[n0][1] * 1e6)
            for la, ln in inner:
                ila, iln = round(la * 1e6), round(ln * 1e6)
                g += [ila - pla, iln - pln]
                pla, pln = ila, iln
            seg = {"u": n0, "v": n1, "len": round(o1 - o0, 1), "geom": g, **attrs}
            if j == 0:
                for k, val in seg.items():
                    E[k][e] = val
            else:
                for k, val in seg.items():
                    E[k].append(val)
    added = set()
    for d, t, lit in links:
        # 끝점·기존 분할점에 붙이면 실제 연결선이 원래 투영선과 달라진다.
        gap = _hav_m(nodes[d], nodes[t])
        pair = tuple(sorted((d, t)))
        if not 0.5 <= gap <= max_m or pair in added or crosses_major(nodes[d], nodes[t]):
            continue
        added.add(pair)
        for k, val in (("u", d), ("v", t), ("len", round(gap, 1)), ("geom", []), ("hw", foot_i),
                       ("kind", 0), ("lit", lit), ("safe", 0), ("park", 0), ("river", 0), ("name", 0)):
            E[k].append(val)
        for k in E:
            if len(E[k]) < len(E["u"]):
                E[k].append(0)
    out = dict(obj)
    out["nodes"] = nodes
    out["edges"] = E
    return out, len(added)


# =========================================================================== 네트워크 적재
class _Net:
    def __init__(self, obj: dict):
        self.area = obj["area"]
        self.cache_token = object()  # 보행망 재적재 시 이전 경로·트리를 재사용하지 않는다.
        self.meta = {k: obj.get(k) for k in ("version", "built_at", "bbox", "osm_base", "attribution",
                                             "lit_threshold", "stats")}
        self.hw_names = list(obj["hw"])
        self.names = list(obj.get("names") or [""])
        nodes = np.asarray(obj["nodes"], dtype=float)
        self.n = len(nodes)
        self.lat, self.lng = nodes[:, 0].copy(), nodes[:, 1].copy()
        b = obj["bbox"]
        self.lat0, self.lng0 = (b[0] + b[1]) / 2, (b[2] + b[3]) / 2
        self.kx = M_PER_DEG * math.cos(math.radians(self.lat0))
        self.ky = M_PER_DEG
        self.x = (self.lng - self.lng0) * self.kx
        self.y = (self.lat - self.lat0) * self.ky
        E = obj["edges"]
        self.eu = np.asarray(E["u"], dtype=np.int64)
        self.ev = np.asarray(E["v"], dtype=np.int64)
        self.elen = np.asarray(E["len"], dtype=float)
        self.ekind = np.asarray(E["kind"], dtype=np.int8)
        self.ehw = np.asarray(E["hw"], dtype=np.int16)
        self.elit = np.asarray(E["lit"], dtype=float)
        self.esafe = np.asarray(E["safe"], dtype=np.int8)
        self.epark = np.asarray(E["park"], dtype=np.int8)
        self.eriver = np.asarray(E["river"], dtype=np.int8)
        self.ename = np.asarray(E.get("name") or [0] * len(self.eu), dtype=np.int32)
        self.geom = E["geom"]
        self.m = len(self.eu)
        hwn = np.asarray(self.hw_names)
        self.major = np.isin(hwn[self.ehw], list(MAJOR))
        self.majorl = self.major.tolist()
        # python lists for the A* inner loop
        self.xl, self.yl = self.x.tolist(), self.y.tolist()
        self.eul, self.evl, self.elenl = self.eu.tolist(), self.ev.tolist(), self.elen.tolist()
        self.litl = self.elit.tolist()
        self.latl, self.lngl = self.lat.tolist(), self.lng.tolist()
        self.safel, self.parkl, self.riverl = self.esafe.tolist(), self.epark.tolist(), self.eriver.tolist()
        self.kindl, self.namel = self.ekind.tolist(), self.ename.tolist()
        # adjacency (both directions, parallel edges kept, self-loops dropped)
        src = np.concatenate([self.eu, self.ev])
        dst = np.concatenate([self.ev, self.eu])
        eid = np.concatenate([np.arange(self.m), np.arange(self.m)])
        keep = src != dst
        src, dst, eid = src[keep], dst[keep], eid[keep]
        order = np.argsort(src, kind="stable")
        self.adj_nbr = dst[order].tolist()
        self.adj_eid = eid[order].tolist()
        self.adj_ptr = np.searchsorted(src[order], np.arange(self.n + 1)).tolist()
        # mode cost factors
        self.fac: dict[str, np.ndarray] = {}
        self.cost: dict[str, list] = {}
        self.facl: dict[str, list] = {}
        self.hf: dict[str, float] = {}
        for mode, spec in MODES.items():
            road = np.asarray([spec["road"].get(h, 0.0) for h in self.hw_names])[self.ehw]
            f = (1.0 + spec["dark"] * (1.0 - self.elit) + road + spec["park"] * self.epark
                 + spec["river"] * self.eriver + spec["safe"] * self.esafe)
            f = np.maximum(0.5, f)
            self.fac[mode] = f
            self.facl[mode] = f.tolist()
            self.cost[mode] = (self.elen * f).tolist()
        self._csr: dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._build_snap_index()

    # ---- geometry
    def edge_pts(self, e: int) -> list[tuple[float, float]]:
        """간선 e의 (lat,lng) 점 목록, u -> v 방향(양 끝 포함)."""
        u, v = self.eul[e], self.evl[e]
        pts = [(self.latl[u], self.lngl[u])]
        g = self.geom[e]
        if g:
            la, ln = round(self.latl[u] * 1e6), round(self.lngl[u] * 1e6)
            for i in range(0, len(g), 2):
                la += g[i]
                ln += g[i + 1]
                pts.append((la / 1e6, ln / 1e6))
        pts.append((self.latl[v], self.lngl[v]))
        return pts

    def _xy(self, lat, lng):
        return (lng - self.lng0) * self.kx, (lat - self.lat0) * self.ky

    def _build_snap_index(self):
        from scipy.spatial import cKDTree
        sx, sy, se = [], [], []
        scales = np.ones(self.m)
        kx, ky, lat0, lng0 = self.kx, self.ky, self.lat0, self.lng0
        for e in range(self.m):
            pts = self.edge_pts(e)
            xy = [((p[1] - lng0) * kx, (p[0] - lat0) * ky) for p in pts]
            seglen = [math.hypot(xy[i + 1][0] - xy[i][0], xy[i + 1][1] - xy[i][1]) for i in range(len(xy) - 1)]
            total = sum(seglen)
            if total:
                scales[e] = self.elenl[e] / total
            for i, L in enumerate(seglen):
                k = max(1, int(L // SNAP_STEP_M) + 1)
                (x0, y0), (x1, y1) = xy[i], xy[i + 1]
                for j in range(k):
                    t = j / k
                    sx.append(x0 + (x1 - x0) * t)
                    sy.append(y0 + (y1 - y0) * t)
                    se.append(e)
            sx.append(xy[-1][0])
            sy.append(xy[-1][1])
            se.append(e)
        # 반올림으로 저장 길이가 좌표상 길이보다 짧을 수 있어, 부분 간선까지 포함한 m당 비용 하한을 쓴다.
        for mode, f in self.fac.items():
            self.hf[mode] = float((f * scales).min()) * 0.999 if self.m else 1.0
        self.s_edge = np.asarray(se, dtype=np.int64)
        self.s_tree = cKDTree(np.column_stack([sx, sy]))
        self.n_tree = cKDTree(np.column_stack([self.x, self.y]))

    def project(self, e: int, lat: float, lng: float):
        """점을 간선 e 위로 수직 투영 -> (거리 m, u로부터 실제 길이 오프셋 m, lat, lng)."""
        pts = self.edge_pts(e)
        px, py = self._xy(lat, lng)
        xy = [self._xy(p[0], p[1]) for p in pts]
        best = (INF, 0.0, pts[0][0], pts[0][1])
        acc = 0.0
        seg = []
        for i in range(len(xy) - 1):
            (x0, y0), (x1, y1) = xy[i], xy[i + 1]
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy
            L = math.sqrt(L2)
            seg.append(L)
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L2))
            cx, cy = x0 + t * dx, y0 + t * dy
            d = math.hypot(px - cx, py - cy)
            if d < best[0]:
                la = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t
                ln = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t
                best = (d, acc + L * t, la, ln)
            acc += L
        scale = self.elenl[e] / (acc or 1.0)
        return best[0], min(self.elenl[e], best[1] * scale), best[2], best[3]

    def cut(self, e: int, o0: float, o1: float) -> list[tuple[float, float]]:
        """간선 e를 u로부터 실제 길이 오프셋 o0 -> o1 구간만 잘라낸 점 목록(o0 > o1 이면 역방향)."""
        pts = self.edge_pts(e)
        rev = o0 > o1
        if rev:
            o0, o1 = o1, o0
        xy = [self._xy(p[0], p[1]) for p in pts]
        cum = [0.0]
        for i in range(len(xy) - 1):
            cum.append(cum[-1] + math.hypot(xy[i + 1][0] - xy[i][0], xy[i + 1][1] - xy[i][1]))
        scale = (cum[-1] or 1.0) / (self.elenl[e] or 1.0)
        a, b = o0 * scale, o1 * scale

        def at(s):
            for i in range(len(cum) - 1):
                if cum[i + 1] >= s:
                    seg = cum[i + 1] - cum[i]
                    t = 0.0 if seg <= 0 else (s - cum[i]) / seg
                    return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t)
            return pts[-1]

        out = [at(a)] + [pts[i] for i in range(1, len(pts) - 1) if a < cum[i] < b] + [at(b)]
        return out[::-1] if rev else out

    def snap(self, lat: float, lng: float):
        px, py = self._xy(lat, lng)
        # 가장 가까운 간선의 투영점에서 양옆 표본 중 하나까지는 표본 간격의 절반 이내다.
        d, _ = self.s_tree.query((px, py))
        ix = self.s_tree.query_ball_point((px, py), math.hypot(d, SNAP_STEP_M / 2) + 1e-9)
        best = None
        for e in dict.fromkeys(self.s_edge[ix].tolist()):
            dd, off, la, ln = self.project(e, lat, lng)
            if best is None or dd < best["dist_m"] - 1e-9:
                best = {"edge": e, "off": off, "lat": la, "lng": ln, "dist_m": dd}
        return best

    # ---- scipy CSR per mode (unique node pairs, minimum-cost edge kept)
    def csr(self, mode: str):
        with self._lock:
            hit = self._csr.get(mode)
        if hit is not None:
            return hit
        from scipy.sparse import csr_matrix
        c = np.asarray(self.cost[mode])
        rows = np.concatenate([self.eu, self.ev])
        cols = np.concatenate([self.ev, self.eu])
        dat = np.concatenate([c, c])
        eid = np.concatenate([np.arange(self.m), np.arange(self.m)])
        keep = rows != cols
        rows, cols, dat, eid = rows[keep], cols[keep], dat[keep], eid[keep]
        order = np.lexsort((dat, cols, rows))
        rows, cols, dat, eid = rows[order], cols[order], dat[order], eid[order]
        first = np.ones(len(rows), bool)
        first[1:] = (rows[1:] != rows[:-1]) | (cols[1:] != cols[:-1])
        rows, cols, dat, eid = rows[first], cols[first], dat[first], eid[first]
        indptr = np.searchsorted(rows, np.arange(self.n + 1)).astype(np.int64)
        M = csr_matrix((dat, cols.astype(np.int32), indptr), shape=(self.n, self.n))
        pair = dict(zip(zip(rows.tolist(), cols.tolist()), eid.tolist()))
        hit = (M, eid, pair)
        with self._lock:
            self._csr[mode] = hit
        return hit


_nets: dict[str, tuple] = {}
_load_lock = threading.Lock()


def _path(area: str):
    if area.startswith("g_"):          # 임시 지역: 필요할 때 받아 둔 로컬 보행망(#404)
        from . import localwalk
        return localwalk.path_of(area)
    return data.data_dir() / f"walknet_{area}.json"


def _disabled() -> bool:
    return os.environ.get("NCHALO_WALKNET_DISABLE", "") not in ("", "0", "false")


def _net(area: str) -> _Net:
    if _disabled():
        raise WalknetUnavailable("보행 네트워크가 비활성화되어 있습니다 (NCHALO_WALKNET_DISABLE)")
    p = _path(area)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        if area.startswith("g_"):      # 처음 필요해졌다: 백그라운드로 한 번 받아 둔다(그동안은 호출한 쪽이 외부 라우터·직선으로 대신)
            from . import localwalk
            localwalk.request_build(area)
        raise WalknetUnavailable(f"보행 네트워크 파일 없음: {p.name}") from None
    hit = _nets.get(area)
    if hit and hit[0] == mtime:
        return hit[1]
    with _load_lock:
        hit = _nets.get(area)
        if hit and hit[0] == mtime:
            return hit[1]
        with p.open(encoding="utf-8") as f:
            obj = json.load(f)
        obj, nb = bridge_gaps(obj)
        net = _Net(obj)
        net.meta["bridged_gaps"] = nb
        _nets[area] = (mtime, net)
        _trees.clear()
        return net


def available(area: str) -> bool:
    try:
        _net(area)
        return True
    except (WalknetUnavailable, ValueError, KeyError, OSError):
        return False


def info(area: str) -> dict:
    net = _net(area)
    return {"area": area, "nodes": net.n, "edges": net.m, **net.meta, "modes": list(PUBLIC_MODES),
            "attribution": ATTRIBUTION}


def reset_cache() -> None:
    with _load_lock:
        _nets.clear()
    _trees.clear()


def snap(area: str, p) -> dict:
    net = _net(area)
    la, ln = geo.latlng(p)
    s = net.snap(la, ln)
    return {"lat": round(s["lat"], 6), "lng": round(s["lng"], 6), "dist_m": round(s["dist_m"], 1),
            "edge": s["edge"], "offset_m": round(s["off"], 1),
            "name": net.names[net.namel[s["edge"]]] or None}


def _check_mode(mode: str) -> str:
    mode = mode or "walk"
    if mode not in MODES:
        raise ValueError(f"알 수 없는 모드: {mode} (walk | night_safe)")
    return mode


def _snap_or_raise(net: _Net, p, what: str):
    la, ln = geo.latlng(p)
    s = net.snap(la, ln)
    if s is None or s["dist_m"] > MAX_SNAP_M:
        raise ValueError(f"{what} 지점이 {net.area} 보행 네트워크에서 너무 멉니다"
                         f" ({(s or {}).get('dist_m', INF):.0f} m)")
    s["q"] = (la, ln)
    return s


# =========================================================================== A*
def _astar(net: _Net, mode: str, sa: dict, sb: dict):
    """-> (cost, seq, expanded). seq = None(같은 간선 직행) | [(node, edge_into_node)] (첫 항목 edge = 출발 간선)."""
    cost, fac = net.cost[mode], net.facl[mode]
    eu, ev, elen = net.eul, net.evl, net.elenl
    ptr, nbr, eid = net.adj_ptr, net.adj_nbr, net.adj_eid
    xs, ys = net.xl, net.yl
    hf = net.hf[mode]
    tx, ty = net._xy(sb["lat"], sb["lng"])
    hyp = math.hypot
    ea, eb = sa["edge"], sb["edge"]
    term = {}
    for n_, c in ((eu[eb], sb["off"] * fac[eb]), (ev[eb], (elen[eb] - sb["off"]) * fac[eb])):
        term[n_] = min(c, term.get(n_, INF))
    best, best_end = INF, None
    if ea == eb:
        best = abs(sa["off"] - sb["off"]) * fac[ea]
    n = net.n
    dist = [INF] * n
    prev_n = [-1] * n
    prev_e = [-1] * n
    heap = []
    for n_, g in ((eu[ea], sa["off"] * fac[ea]), (ev[ea], (elen[ea] - sa["off"]) * fac[ea])):
        if g < dist[n_]:
            dist[n_] = g
            prev_n[n_] = -1
            prev_e[n_] = ea
            heapq.heappush(heap, (g + hf * hyp(xs[n_] - tx, ys[n_] - ty), g, n_))
    expanded = 0
    push, pop = heapq.heappush, heapq.heappop
    while heap:
        f, g, u = pop(heap)
        if f >= best:
            break
        if g > dist[u]:
            continue
        expanded += 1
        t = term.get(u)
        if t is not None and g + t < best:
            best, best_end = g + t, u
        for k in range(ptr[u], ptr[u + 1]):
            w = nbr[k]
            ng = g + cost[eid[k]]
            if ng < dist[w]:
                dist[w] = ng
                prev_n[w] = u
                prev_e[w] = eid[k]
                push(heap, (ng + hf * hyp(xs[w] - tx, ys[w] - ty), ng, w))
    if best == INF:
        return INF, None, expanded
    if best_end is None:
        return best, None, expanded
    seq = []
    cur = best_end
    guard = 0
    while cur != -1 and guard <= n:
        seq.append((cur, prev_e[cur]))
        cur = prev_n[cur]
        guard += 1
    return best, seq[::-1], expanded


# =========================================================================== 결과 조립
def _assemble(net: _Net, mode: str, sa: dict, sb: dict, seq, cost: float, extra: dict | None = None) -> dict:
    """seq: None(같은 간선) 또는 [(node, edge_into_node)] — 첫 항목의 edge는 출발 간선(부분)."""
    parts: list[tuple[int, float]] = []          # (edge, metres travelled on it)
    line: list = [sa["q"]]
    ea, eb = sa["edge"], sb["edge"]
    same = sa["q"] == sb["q"]
    if seq is None:
        if not same:  # 같은 위치에서는 보행망까지 왕복하지 않는다.
            line += net.cut(ea, sa["off"], sb["off"])
            parts.append((ea, abs(sa["off"] - sb["off"])))
    else:
        first = seq[0][0]
        to = _exit_off(net, ea, first, sa["off"])
        line += net.cut(ea, sa["off"], to)
        parts.append((ea, abs(sa["off"] - to)))
        for (a, _), (b, e) in zip(seq, seq[1:]):
            pts = net.edge_pts(e)
            if net.eul[e] != a:
                pts = pts[::-1]
            line += pts
            parts.append((e, net.elenl[e]))
        last = seq[-1][0]
        frm = _exit_off(net, eb, last, sb["off"])
        line += net.cut(eb, frm, sb["off"])
        parts.append((eb, abs(sb["off"] - frm)))
    line.append(sb["q"])
    out_line = []
    for p in line:
        q = [round(float(p[0]), 6), round(float(p[1]), 6)]
        if not out_line or out_line[-1] != q:
            out_line.append(q)
    conn = 0.0 if same else sa["dist_m"] + sb["dist_m"]
    stats = _parts_stats(net, parts, conn_m=conn, conn_edges=(ea, eb))
    km = stats["m"] / 1000.0
    straight = geo.haversine_km(sa["q"][0], sa["q"][1], sb["q"][0], sb["q"][1])
    res = {
        "area": net.area, "mode": mode, "line": out_line, "distance_km": round(km, 3),
        "minutes": round(km * 60.0 / geo.WALK_KMH, 1), "lit_ratio": stats["lit"],
        "safe_route_ratio": stats["safe"], "park_ratio": stats["park"], "river_ratio": stats["river"],
        "major_road_ratio": stats["major"], "km_by_kind": stats["km_by_kind"],
        "straight_km": round(straight, 3), "detour_ratio": round(km / straight, 3) if straight > 0.01 else None,
        "snap_m": [round(sa["dist_m"], 1), round(sb["dist_m"], 1)], "cost": round(cost, 1),
        "streets": stats["streets"], "approximate": False, "source": "osm",
        "attribution": ATTRIBUTION, "data_sources": list(DATA_SOURCES),
    }
    if extra:
        res.update(extra)
    return res


def _exit_off(net: _Net, e: int, node: int, off: float) -> float:
    """간선 e 위 오프셋 off 에서 끝점 node 로 나갈 때의 끝 오프셋(자기 고리 간선이면 가까운 쪽)."""
    u, v, L = net.eul[e], net.evl[e], net.elenl[e]
    if u == v:
        return 0.0 if off <= L - off else L
    return 0.0 if node == u else L


def _parts_stats(net: _Net, parts, conn_m: float = 0.0, conn_edges=()) -> dict:
    m = lit = safe = park = river = major = 0.0
    kinds = [0.0, 0.0, 0.0]
    streets: dict[str, float] = {}
    litl, safel, parkl, riverl, majorl, kindl = net.litl, net.safel, net.parkl, net.riverl, net.majorl, net.kindl
    for e, L in parts:
        m += L
        lit += L * litl[e]
        safe += L * safel[e]
        park += L * parkl[e]
        river += L * riverl[e]
        major += L * majorl[e]
        kinds[kindl[e]] += L
        nm = net.names[net.namel[e]]
        if nm:
            streets[nm] = streets.get(nm, 0.0) + L
    if conn_m > 0 and conn_edges:
        # 네트워크까지 붙는 짧은 직선 구간: 붙은 간선의 밝기로 계산
        lit_c = sum(net.litl[e] for e in conn_edges) / len(conn_edges)
        m += conn_m
        lit += conn_m * lit_c
    d = m or 1.0
    top = sorted(streets.items(), key=lambda kv: -kv[1])[:5]
    return {"m": m, "lit": round(lit / d, 3), "safe": round(safe / d, 3), "park": round(park / d, 3),
            "river": round(river / d, 3), "major": round(major / d, 3),
            "km_by_kind": {k: round(kinds[i] / 1000.0, 3) for i, k in enumerate(("footway", "park", "road"))},
            "streets": [{"name": n, "km": round(v / 1000.0, 2)} for n, v in top if v >= 50]}


def shortest_path(area: str, a, b, mode: str = "walk") -> dict:
    """a, b: {"lat","lng"} 또는 [lat, lng]. mode: walk | night_safe.

    -> {"line": [[lat,lng]], "distance_km", "minutes", "lit_ratio", "mode", "safe_route_ratio", "park_ratio",
        "river_ratio", "major_road_ratio", "km_by_kind", "straight_km", "detour_ratio", "snap_m", "streets",
        "approximate": False, "source": "osm", "attribution", "data_sources", "algorithm": "astar", "expanded"}
    """
    mode = _check_mode(mode)
    net = _net(area)
    sa = _snap_or_raise(net, a, "출발")
    sb = _snap_or_raise(net, b, "도착")
    cost, seq, expanded = _astar(net, mode, sa, sb)
    if cost == INF:
        raise ValueError("두 지점을 잇는 보행 경로가 없습니다")
    return _cap_detour(net, mode, sa, sb, _assemble(net, mode, sa, sb, seq, cost, {"algorithm": "astar", "expanded": expanded}))


def _too_long(km: float, short_km: float) -> bool:
    return km > short_km * DETOUR_CAP_RATIO and (km - short_km) * 1000.0 > DETOUR_CAP_M


def _cap_detour(net: _Net, mode: str, sa: dict, sb: dict, res: dict) -> dict:
    """가중 경로가 가장 짧은 길보다 지나치게 길면 가장 짧은 길로 바꾼다(mode 는 그대로, detour_capped 표시)."""
    if mode == SHORTEST:
        return res
    km, straight = res["distance_km"], res["straight_km"]
    if not _too_long(km, straight):                 # 최단 경로는 직선보다 짧을 수 없다: 여기서 걸러지면 묻지 않는다
        return res
    cost, seq, _ = _astar(net, SHORTEST, sa, sb)
    if cost == INF:
        return res
    short = _assemble(net, SHORTEST, sa, sb, seq, cost, {"algorithm": res.get("algorithm", "astar")})
    if not _too_long(km, short["distance_km"]):
        return res
    short.update(mode=mode, detour_capped=True, preferred_km=km)
    return short


# =========================================================================== Dijkstra 트리 (다대일 재사용)
_trees: OrderedDict = OrderedDict()
_TREE_MAX = 48
_tree_lock = threading.Lock()


def _dijkstra_from(net: _Net, mode: str, src_pairs, limit: float = INF, data_override=None):
    """가상 출발 노드(n)에서 (node, 초기비용) 쌍으로 시작하는 단일 출발 Dijkstra (scipy, C 구현)."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    M, _, _ = net.csr(mode)
    dat = M.data if data_override is None else data_override
    k = len(src_pairs)
    indptr = np.concatenate([M.indptr, [M.indptr[-1] + k]])
    indices = np.concatenate([M.indices, np.asarray([p[0] for p in src_pairs], dtype=M.indices.dtype)])
    vals = np.concatenate([dat, np.asarray([max(1e-9, p[1]) for p in src_pairs], dtype=float)])
    G = csr_matrix((vals, indices, indptr), shape=(net.n + 1, net.n + 1))
    dist, pred = dijkstra(G, directed=True, indices=net.n, return_predecessors=True, limit=limit)
    return dist, pred


def _tree(net: _Net, mode: str, sa: dict):
    key = (net.cache_token, mode, sa["edge"], sa["off"])
    with _tree_lock:
        hit = _trees.get(key)
        if hit is not None:
            _trees.move_to_end(key)
            return hit
    e, f = sa["edge"], net.facl[mode][sa["edge"]]
    seeds: dict[int, float] = {}
    for n_, c in ((net.eul[e], sa["off"] * f), (net.evl[e], (net.elenl[e] - sa["off"]) * f)):
        seeds[n_] = min(c, seeds.get(n_, INF))
    dist, pred = _dijkstra_from(net, mode, sorted(seeds.items()))
    hit = (dist, pred)
    with _tree_lock:
        _trees[key] = hit
        while len(_trees) > _TREE_MAX:
            _trees.popitem(last=False)
    return hit


def _seq_from_pred(net: _Net, mode: str, pred, end: int, src_edge: int):
    _, _, pair = net.csr(mode)
    nodes = []
    cur = end
    guard = 0
    while cur != net.n and cur >= 0 and guard <= net.n:
        nodes.append(int(cur))
        cur = pred[cur]
        guard += 1
    if cur != net.n:
        return None
    nodes = nodes[::-1]
    seq = [(nodes[0], src_edge)]
    for a, b in zip(nodes, nodes[1:]):
        seq.append((b, pair[(a, b)]))
    return seq


def _route_from_tree(net: _Net, mode: str, sa: dict, sb: dict, tree) -> tuple[float, object]:
    dist, pred = tree
    fac = net.facl[mode]
    eb = sb["edge"]
    best, end = INF, None
    for n_, c in ((net.eul[eb], sb["off"] * fac[eb]), (net.evl[eb], (net.elenl[eb] - sb["off"]) * fac[eb])):
        if dist[n_] + c < best:
            best, end = dist[n_] + c, n_
    if sa["edge"] == eb:
        direct = abs(sa["off"] - sb["off"]) * fac[eb]
        if direct <= best:
            return direct, None
    if end is None or best == INF:
        return INF, False
    return float(best), _seq_from_pred(net, mode, pred, end, sa["edge"])


def route_many(area: str, a, targets: list, mode: str = "walk") -> list:
    """한 출발점에서 여러 도착점까지(트리 한 번, LRU 캐시). 각 항목은 shortest_path 형식, 실패하면 None."""
    mode = _check_mode(mode)
    net = _net(area)
    sa = _snap_or_raise(net, a, "출발")
    tree = _tree(net, mode, sa)
    out = []
    for b in targets:
        try:
            sb = _snap_or_raise(net, b, "도착")
        except ValueError:
            out.append(None)
            continue
        cost, seq = _route_from_tree(net, mode, sa, sb, tree)
        if cost == INF or seq is False:
            out.append(None)
            continue
        out.append(_cap_detour(net, mode, sa, sb, _assemble(net, mode, sa, sb, seq, cost, {"algorithm": "dijkstra-tree"})))
    return out
