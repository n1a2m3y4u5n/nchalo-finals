"""O7 실제 보행 네트워크(OpenStreetMap) 위의 밝은 길 최단경로·루프 코스.

데이터: data/walknet_<area>.json (pipeline/build_walknet.py가 생성, "© OpenStreetMap contributors (ODbL)").
처음 쓸 때 지역별로 한 번 읽어 메모리에 둔다(파일 mtime이 바뀌면 다시 읽음, 스레드 안전).

간선 비용(모드별) = 길이 × max(0.5, 1 + 어두움 벌점 × (1 − lit) + 도로 등급 벌점 + 공원·수변·안심귀갓길 가감)
  - lit: 간선 길이 중 밝다고 본 비율(가로등 100 m 격자·도로 등급·영업 점포·안심귀갓길·OSM lit 태그, 빌드 스크립트 참고)
  - walk: 거의 최단거리. run: 큰길·계단을 피하고 공원·수변을 선호. night_safe: 어두운 길을 강하게 피하고
    안심귀갓길을 선호, 뒷골목(service)·비포장(track)·산길(path)에 벌점.
경로 탐색
  - shortest_path: 출발·도착점을 가장 가까운 간선 위 점으로 붙이고(cKDTree, 간선을 15 m 간격 표본으로 색인)
    그 간선 양 끝을 가상 시작·도착으로 둔 A*(휴리스틱 = 직선거리 × 그 모드의 최소 비용 계수, 허용적).
  - route_many / loop_course: scipy.sparse.csgraph.dijkstra(C 구현)로 한 출발점에서 트리를 만들어 여러 도착점에
    재사용(라우터 도보 구간·루프 코스용). 같은 비용이므로 A*와 결과가 같다.
  - loop_course: 출발점 둘레 원 위에 경유지 2~3개(삼각형·사각형)를 8방향으로 놓고 경유지 사이를 경로로 잇되
    이미 지난 간선은 비용 × 3(되돌아오기 억제). 거리 오차가 크면 반지름을 비례 조정해 다시 만든다.
    거리 오차·밝은 길 비율·중복 비율·큰길 비율로 고른다. 왕복(out-and-back)은 마지막 대안.

공개 함수 (모두 JSON 직렬화 가능한 dict 반환)
  available(area) -> bool
  info(area) -> dict
  snap(area, p) -> dict
  shortest_path(area, a, b, mode='walk') -> {line, distance_km, minutes, lit_ratio, mode, ...}
  route_many(area, a, targets, mode='walk') -> [shortest_path 형식 | None]
  loop_course(area, start, distance_km, prefer='lit') -> {line, distance_km, lit_ratio, safety_score,
                                                           approximate: False, ...}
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
    "run": {"dark": 0.5, "park": -0.15, "river": -0.10, "safe": 0.0,
            "road": {"trunk": 0.8, "primary": 0.5, "secondary": 0.4, "tertiary": 0.25, "unclassified": 0.15,
                     "residential": 0.15, "living_street": 0.15, "service": 0.2, "steps": 1.5, "track": 0.1,
                     "path": 0.05, "pedestrian": 0.1}},
    "night_safe": {"dark": 2.5, "park": 0.1, "river": 0.0, "safe": -0.25,
                   "road": {"trunk": 0.1, "unclassified": 0.15, "residential": 0.1, "living_street": 0.1,
                            "service": 0.4, "steps": 0.3, "track": 0.8, "path": 0.5, "footway": 0.05,
                            "cycleway": 0.15}},
    # 루프 코스 prefer='lit' 전용: 러닝 선호 + 밝은 길
    "run_lit": {"dark": 1.5, "park": -0.10, "river": -0.10, "safe": -0.10,
                "road": {"trunk": 0.8, "primary": 0.4, "secondary": 0.3, "tertiary": 0.2, "unclassified": 0.15,
                         "residential": 0.15, "living_street": 0.15, "service": 0.3, "steps": 1.5, "track": 0.4,
                         "path": 0.3, "pedestrian": 0.1}},
}
PUBLIC_MODES = ("walk", "run", "night_safe")
PREFER_MODE = {"lit": "run_lit", "park": "run", "any": "walk", "short": "walk"}


def _min_per_km(mode: str) -> float:
    return geo.RUN_MIN_PER_KM if mode in ("run", "run_lit") else 60.0 / geo.WALK_KMH


class WalknetUnavailable(LookupError):
    """지역 보행 네트워크 파일이 없거나 비활성화됨."""


# =========================================================================== 네트워크 적재
class _Net:
    def __init__(self, obj: dict):
        self.area = obj["area"]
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
            self.hf[mode] = float(f.min()) * 0.999 if self.m else 1.0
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
        sx, sy, se, so = [], [], [], []
        kx, ky, lat0, lng0 = self.kx, self.ky, self.lat0, self.lng0
        for e in range(self.m):
            pts = self.edge_pts(e)
            xy = [((p[1] - lng0) * kx, (p[0] - lat0) * ky) for p in pts]
            seglen = [math.hypot(xy[i + 1][0] - xy[i][0], xy[i + 1][1] - xy[i][1]) for i in range(len(xy) - 1)]
            tot = sum(seglen) or 1.0
            scale = self.elenl[e] / tot
            acc = 0.0
            for i, L in enumerate(seglen):
                k = max(1, int(L // SNAP_STEP_M) + 1)
                (x0, y0), (x1, y1) = xy[i], xy[i + 1]
                for j in range(k):
                    t = j / k
                    sx.append(x0 + (x1 - x0) * t)
                    sy.append(y0 + (y1 - y0) * t)
                    se.append(e)
                    so.append((acc + L * t) * scale)
                acc += L
            sx.append(xy[-1][0])
            sy.append(xy[-1][1])
            se.append(e)
            so.append(self.elenl[e])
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

    def snap(self, lat: float, lng: float, k: int = 10):
        px, py = self._xy(lat, lng)
        d, ix = self.s_tree.query((px, py), k=min(k, len(self.s_edge)))
        ix = np.atleast_1d(ix)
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
            net = _Net(json.load(f))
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
        raise ValueError(f"알 수 없는 모드: {mode} (walk | run | night_safe)")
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
    if seq is None:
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
    conn = sa["dist_m"] + sb["dist_m"]
    stats = _parts_stats(net, parts, conn_m=conn, conn_edges=(ea, eb))
    km = stats["m"] / 1000.0
    straight = geo.haversine_km(sa["q"][0], sa["q"][1], sb["q"][0], sb["q"][1])
    res = {
        "area": net.area, "mode": mode, "line": out_line, "distance_km": round(km, 3),
        "minutes": round(km * _min_per_km(mode), 1), "lit_ratio": stats["lit"],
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
    """a, b: {"lat","lng"} 또는 [lat, lng]. mode: walk | run | night_safe.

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
    return _assemble(net, mode, sa, sb, seq, cost, {"algorithm": "astar", "expanded": expanded})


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
    key = (net.area, id(net), mode, sa["edge"], round(sa["off"], 1))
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
        out.append(_assemble(net, mode, sa, sb, seq, cost, {"algorithm": "dijkstra-tree"}))
    return out


# =========================================================================== 루프 코스
def _avoid_factor(net: _Net, avoid) -> np.ndarray | None:
    """avoid: [{"lat","lng","radius_km"(0.3),"weight"(0.8)}] -> 간선별 비용 배수(중점 거리 감쇠)."""
    if not avoid:
        return None
    mx = (net.x[net.eu] + net.x[net.ev]) / 2
    my = (net.y[net.eu] + net.y[net.ev]) / 2
    mult = np.ones(net.m)
    for a in avoid:
        try:
            la, ln = geo.latlng(a)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        r = float((a.get("radius_km") if isinstance(a, dict) else None) or 0.3) * 1000.0
        w = float((a.get("weight") if isinstance(a, dict) else None) or 0.8)
        ax, ay = net._xy(la, ln)
        d = np.hypot(mx - ax, my - ay)
        mult += np.where(d < 2 * r, w * np.exp(-d / r), 0.0)
    return mult


def _leg_nodes(net: _Net, mode: str, a: int, b: int, data_arr, limit: float):
    """노드 a -> b 경로의 간선 목록(scipy Dijkstra, limit 안에서). 실패 None."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    if a == b:
        return []
    M, _, pair = net.csr(mode)
    G = csr_matrix((data_arr, M.indices, M.indptr), shape=M.shape)
    dist, pred = dijkstra(G, directed=True, indices=a, return_predecessors=True, limit=limit)
    if not np.isfinite(dist[b]):
        return None
    nodes = []
    cur = b
    while cur != a and cur >= 0:
        nodes.append(int(cur))
        cur = pred[cur]
    if cur != a:
        return None
    nodes.append(a)
    nodes = nodes[::-1]
    return [(nodes[i], nodes[i + 1], pair[(nodes[i], nodes[i + 1])]) for i in range(len(nodes) - 1)]


def _path_from_pred(net: _Net, mode: str, pred, src: int, dst: int):
    _, _, pair = net.csr(mode)
    nodes = []
    cur = dst
    guard = 0
    while cur != src and cur >= 0 and guard <= net.n:
        nodes.append(int(cur))
        cur = pred[cur]
        guard += 1
    if cur != src:
        return None
    nodes.append(src)
    nodes = nodes[::-1]
    return [(nodes[i], nodes[i + 1], pair[(nodes[i], nodes[i + 1])]) for i in range(len(nodes) - 1)]


def _eval_loop(net: _Net, steps, conn_m: float, avoid_mult) -> dict:
    seen: dict[int, int] = {}
    rep = 0.0
    parts = []
    av = 0.0
    for (_, _, e) in steps:
        L = net.elenl[e]
        if e in seen:
            rep += L
        seen[e] = seen.get(e, 0) + 1
        parts.append((e, L))
        if avoid_mult is not None and avoid_mult[e] > 1.15:
            av += L
    st = _parts_stats(net, parts)
    m = st["m"] + conn_m
    st["m_total"] = m
    st["repeat"] = rep / m if m else 0.0
    st["avoid"] = av / m if m else 0.0
    return st


def _loop_score(ev: dict, D: float, prefer: str, pattern: str) -> float:
    err = abs(ev["m_total"] - D) / D
    return (3.0 * err + (0.5 if err > 0.15 else 0.0) + (1.0 if prefer == "lit" else 0.4) * (1.0 - ev["lit"])
            + 1.2 * ev["repeat"] + 0.2 * ev["major"] + 0.6 * ev["avoid"]
            - 0.15 * min(1.0, ev["park"] + ev["river"]) + (0.25 if pattern == "out_and_back" else 0.0))


def loop_course(area: str, start, distance_km: float = 5.0, prefer: str = "lit", variant: int = 0,
                avoid: list | None = None) -> dict:
    """출발점으로 돌아오는 실제 도로 위 루프(목표 거리 ±15% 목표).

    prefer: 'lit'(밝은 길, 기본) | 'park'(공원·수변 선호 러닝) | 'any'(최단 위주)
    variant: 방향이 다른 차선 코스 번호(0 = 최선). avoid: 혼잡 등으로 피할 지점 목록.
    -> {"line","distance_km","target_km","minutes","lit_ratio","safety_score","safe_route_ratio","park_ratio",
        "river_ratio","repeat_ratio","major_road_ratio","pattern","waypoints","within_tolerance",
        "approximate": False, "prefer","mode","start","start_snap_m","source","attribution","data_sources"}
    """
    from scipy.sparse.csgraph import dijkstra
    net = _net(area)
    prefer = prefer if prefer in PREFER_MODE else "lit"
    mode = PREFER_MODE[prefer]
    D = max(1.0, min(21.1, float(distance_km or 5.0))) * 1000.0
    s_lat, s_lng = geo.latlng(start)
    sx, sy = net._xy(s_lat, s_lng)
    d0, s = net.n_tree.query((sx, sy))
    s = int(s)
    if d0 > MAX_SNAP_M:
        raise ValueError(f"출발점이 {area} 보행 네트워크에서 너무 멉니다 ({d0:.0f} m)")
    M, csr_eid, pair = net.csr(mode)
    avoid_mult = _avoid_factor(net, avoid)
    base = M.data if avoid_mult is None else M.data * avoid_mult[csr_eid]
    maxf = float(np.max(net.fac[mode])) * (float(avoid_mult.max()) if avoid_mult is not None else 1.0)
    limit = D * maxf * 1.2
    from scipy.sparse import csr_matrix
    G0 = csr_matrix((base, M.indices, M.indptr), shape=M.shape)
    dist0, pred0 = dijkstra(G0, directed=True, indices=s, return_predecessors=True, limit=limit)
    conn = 2.0 * float(d0)

    def ring(theta, r, pattern):
        if pattern == "tri":
            pts = [geo.destination(s_lat, s_lng, theta - 30, r / 1000), geo.destination(s_lat, s_lng, theta + 30, r / 1000)]
        elif pattern == "quad":
            pts = [geo.destination(s_lat, s_lng, theta - 45, r / 1000),
                   geo.destination(s_lat, s_lng, theta, r * math.sqrt(2) / 1000),
                   geo.destination(s_lat, s_lng, theta + 45, r / 1000)]
        else:
            pts = [geo.destination(s_lat, s_lng, theta, r / 1000)]
        out = []
        for (la, ln) in pts:
            dd, i = net.n_tree.query(net._xy(la, ln))
            if dd > max(150.0, 0.35 * r) or not np.isfinite(dist0[int(i)]):
                return None
            out.append(int(i))
        return out

    def try_loop(theta, r, pattern):
        wps = ring(theta, r, pattern)
        if not wps:
            return None
        if pattern == "out_and_back":
            leg = _path_from_pred(net, mode, pred0, s, wps[0])
            if not leg:
                return None
            steps = leg + [(b, a, e) for (a, b, e) in reversed(leg)]
        else:
            seq = [s] + wps + [s]
            steps = []
            used = np.zeros(net.m, bool)
            for i, (a, b) in enumerate(zip(seq, seq[1:])):
                if a == b:
                    continue
                if i == 0:
                    leg = _path_from_pred(net, mode, pred0, s, b)
                else:
                    pen = np.where(used[csr_eid], base * REUSE_MULT, base)
                    straight = math.hypot(net.x[a] - net.x[b], net.y[a] - net.y[b])
                    leg = _leg_nodes(net, mode, a, b, pen, limit=max(straight * maxf * 2.5, 600.0 * maxf))
                if leg is None:
                    return None
                steps += leg
                for (_, _, e) in leg:
                    used[e] = True
        if not steps:
            return None
        ev = _eval_loop(net, steps, conn, avoid_mult)
        ev.update({"steps": steps, "theta": theta, "r": r, "pattern": pattern, "wps": wps})
        return ev

    perim = {"tri": 3.0, "quad": 4.0, "out_and_back": 2.0}
    detour = 1.3
    cands = []
    for pattern in ("tri", "quad"):
        for k in range(8):
            theta = (k * 45 + 20 * (pattern == "quad")) % 360
            ev = try_loop(theta, D / (perim[pattern] * detour), pattern)
            if ev:
                cands.append(ev)
    # 거리 오차가 큰 상위 후보는 반지름을 비례 조정해 다시
    cands.sort(key=lambda e: _loop_score(e, D, prefer, e["pattern"]))
    for ev in list(cands[:6]):
        for _ in range(2):
            err = (ev["m_total"] - D) / D
            if abs(err) <= 0.06:
                break
            ev2 = try_loop(ev["theta"], ev["r"] * D / ev["m_total"], ev["pattern"])
            if not ev2:
                break
            cands.append(ev2)
            if abs(ev2["m_total"] - D) >= abs(ev["m_total"] - D):
                break
            ev = ev2
    if not any(abs(e["m_total"] - D) / D <= 0.15 for e in cands):
        for k in range(8):
            ev = try_loop(k * 45, D / (perim["out_and_back"] * detour), "out_and_back")
            if ev:
                cands.append(ev)
                if abs(ev["m_total"] - D) / D > 0.06:
                    ev2 = try_loop(k * 45, ev["r"] * D / ev["m_total"], "out_and_back")
                    if ev2:
                        cands.append(ev2)
    if not cands:
        raise ValueError("루프 코스 후보를 만들지 못했습니다")
    cands.sort(key=lambda e: _loop_score(e, D, prefer, e["pattern"]))
    distinct = []
    for e in cands:
        if all(geo.ang_diff(e["theta"], o["theta"]) >= 60 or e["pattern"] != o["pattern"] for o in distinct):
            distinct.append(e)
    best = distinct[min(int(variant or 0), len(distinct) - 1)]

    line = [[s_lat, s_lng]]
    for (a, b, e) in best["steps"]:
        pts = net.edge_pts(e)
        if net.eul[e] != a:
            pts = pts[::-1]
        line += [list(p) for p in pts]
    line.append([s_lat, s_lng])
    out_line = []
    for p in line:
        q = [round(float(p[0]), 6), round(float(p[1]), 6)]
        if not out_line or out_line[-1] != q:
            out_line.append(q)
    km = best["m_total"] / 1000.0
    safety = int(round(100 * geo.clamp(0.55 * best["lit"] + 0.2 * min(1.0, best["safe"] * 3)
                                       + 0.15 * (1 - min(1.0, best["avoid"] * 2))
                                       + 0.1 * min(1.0, best["park"] + best["river"])
                                       + (0.05 if d0 < 200 else 0.0))))
    return {
        "area": area, "line": out_line, "distance_km": round(km, 2), "target_km": round(D / 1000.0, 2),
        "minutes": round(km * geo.RUN_MIN_PER_KM, 1), "lit_ratio": best["lit"], "safety_score": safety,
        "safe_route_ratio": best["safe"], "park_ratio": best["park"], "river_ratio": best["river"],
        "repeat_ratio": round(best["repeat"], 3), "major_road_ratio": best["major"],
        "km_by_kind": best["km_by_kind"], "streets": best["streets"], "pattern": best["pattern"],
        "waypoints": [[round(float(net.lat[i]), 6), round(float(net.lng[i]), 6)] for i in best["wps"]],
        "within_tolerance": abs(km * 1000.0 - D) / D <= 0.15, "approximate": False, "prefer": prefer,
        "mode": mode, "start": {"lat": s_lat, "lng": s_lng}, "start_snap_m": round(float(d0), 1),
        "candidates": len(cands), "source": "osm", "attribution": ATTRIBUTION, "data_sources": list(DATA_SOURCES),
    }
