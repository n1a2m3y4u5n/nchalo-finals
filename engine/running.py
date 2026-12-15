"""안전한 야간 러닝·플로깅 코스 (concept §5).

도로망 데이터가 없으므로 근사 그래프를 만든다(approximate: true).
- 노드: 100m 가로등 격자 중심(가로등 개수 n), 산책로(trails)·안심귀갓길(safe_routes) 선을 80m 간격으로 나눈 점
- 간선: 150m 이내 노드끼리 연결. 비용 = 길이 × (1 + 어두움 + 혼잡 벌점) × (산책로·안심길이면 0.85)
  어두움 = 1 − min(1, 가로등 수/8), 혼잡 벌점 = 0.8 × (when 시각 혼잡 지수) × 거리 감쇠 (121곳 장소 기준)
- 코스: 출발점에서 원 모양으로 도는 루프(경유지 3개) 또는 왕복(경유지 1개)을 6개 방향으로 만들어
  목표 거리 오차·밝은 구간 비율·혼잡·중복 구간 점수가 가장 좋은 것을 고른다(scipy 최단경로).
- 반납 지점: 코스 끝 근처의 잠재력 높은 골목 가게(플로깅 봉투 반납 = 골목 방문, 보상 3,000원).
"""
from __future__ import annotations

import math
import threading

from . import data, geo

LINK_KM = 0.16
LIT_N = 3
REWARD_WON = 3000
_lock = threading.Lock()
_graph_cache: dict = {}
COURSES: dict[str, dict] = {}     # course_id -> {"line", "area"} (plogging 위치 검증용, 메모리)


def _resample(line: list, step_km: float = 0.08) -> list:
    pts = []
    for i in range(len(line) - 1):
        a, b = line[i], line[i + 1]
        L = geo.dist_km(a, b)
        n = max(1, int(L / step_km))
        for j in range(n):
            t = j / n
            pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    if line:
        pts.append((float(line[-1][0]), float(line[-1][1])))
    return pts


class _Grid:
    def __init__(self, pts: list, cell_km: float):
        self.cell = cell_km
        self.lat0 = min((p[0] for p in pts), default=0.0)
        self.lng0 = min((p[1] for p in pts), default=0.0)
        self.k = math.cos(math.radians(self.lat0 or 37.5))
        self.cells: dict[tuple, list] = {}
        for i, p in enumerate(pts):
            self.cells.setdefault(self.key(p), []).append(i)

    def key(self, p):
        return (int((p[0] - self.lat0) * 111.32 / self.cell), int((p[1] - self.lng0) * 111.32 * self.k / self.cell))

    def near(self, p, r_km: float):
        ci, cj = self.key(p)
        span = int(math.ceil(r_km / self.cell))
        for di in range(-span, span + 1):
            for dj in range(-span, span + 1):
                yield from self.cells.get((ci + di, cj + dj), [])


def _crowd_sources(area: str, when):
    if when is None:
        return []
    from . import congestion
    out = []
    for p in data.places(area):
        try:
            f = congestion.forecast(p["code"], geo.iso(when))
        except (KeyError, ValueError):
            continue
        if f["index"] >= 0.45:
            out.append((float(p["lat"]), float(p["lng"]), f["index"], p.get("name"), f["level"]))
    return out


def _build(area: str, when):
    import numpy as np
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    sf = data.safety(area)
    lights = [(float(s["lat"]), float(s["lng"]), float(s.get("n") or 1)) for s in sf["streetlights"]]
    lgrid = _Grid([(a, b) for a, b, _ in lights], 0.1) if lights else None
    pois = [(float(p["lat"]), float(p["lng"])) for p in data.pois(area)]
    pgrid = _Grid(pois, 0.1) if pois else None

    def light_at(p) -> float:
        """밝기 대리값 = 반경 80m 가로등 수 + 0.5 × 반경 60m 영업 점포 수(간판·가게 불빛).
        가로등 데이터는 시 관리분만 있어 '드묾 ≠ 어두움'이므로 점포 불빛을 함께 본다."""
        v = 0.0
        if lgrid:
            for i in lgrid.near(p, 0.08):
                if geo.dist_km(p, lights[i][:2]) <= 0.08:
                    v = max(v, lights[i][2])
        if pgrid:
            c = sum(1 for i in pgrid.near(p, 0.06) if geo.dist_km(p, pois[i]) <= 0.06)
            v += 0.5 * c
        return v

    nodes, flags = [], []

    def add(p, trail=False, safe=False, name=None, n=None):
        nodes.append((float(p[0]), float(p[1])))
        flags.append({"n": light_at(p) if n is None else n, "trail": trail, "safe": safe, "trail_name": name})

    for (a, b, n) in lights:
        add((a, b), n=n + (0.5 * sum(1 for i in pgrid.near((a, b), 0.06)) if pgrid else 0))
    for t in sf["trails"]:
        line = t.get("line") or []
        if len(line) >= 2:
            for p in _resample(line):
                add(p, trail=True, name=t.get("name"))
    # 공원·호수 둘레(121곳 영역 폴리곤)를 산책로 대용으로
    for pl in data.places(area):
        nm = str(pl.get("name") or "")
        poly = pl.get("polygon") or []
        if len(poly) >= 3 and (pl.get("category") == "공원" or any(w in nm for w in ("호수", "공원", "한강"))):
            ring = list(poly) + [poly[0]]
            if geo.line_length_km(ring) <= 8.0:
                for p in _resample(ring, 0.09):
                    add(p, trail=True, name=f"{nm} 둘레")
    for t in sf["safe_routes"]:
        line = t.get("line") or []
        if len(line) >= 2:
            for p in _resample(line):
                add(p, safe=True, n=max(light_at(p), 4.0))
    for key in ("bins", "toilets", "water"):
        for x in sf[key]:
            add((x["lat"], x["lng"]))
    for x in data.bikes(area):
        add((x["lat"], x["lng"]))
    for p in pois[::2]:
        add(p)
    if len(nodes) < 10:
        return None
    crowd_src = _crowd_sources(area, when)
    dark = np.array([1.0 - min(1.0, f["n"] / 6.0) for f in flags])
    crowd = np.zeros(len(nodes))
    for (la, ln, idx, _, _) in crowd_src:
        for i, p in enumerate(nodes):
            d = geo.dist_km(p, (la, ln))
            if d < 0.6:
                crowd[i] = max(crowd[i], 0.8 * idx * math.exp(-d / 0.25))
    grid = _Grid(nodes, LINK_KM)
    rows, cols, cost = [], [], []
    for i, p in enumerate(nodes):
        for j in grid.near(p, LINK_KM):
            if j <= i:
                continue
            d = geo.dist_km(p, nodes[j])
            if d > LINK_KM or d < 1e-4:
                continue
            fac = 1.0 + 0.6 * (dark[i] + dark[j]) / 2 + (crowd[i] + crowd[j]) / 2
            if (flags[i]["trail"] or flags[i]["safe"]) and (flags[j]["trail"] or flags[j]["safe"]):
                fac *= 0.85
            rows += [i, j]
            cols += [j, i]
            cost += [d * fac, d * fac]
    n = len(nodes)
    G = csr_matrix((cost, (rows, cols)), shape=(n, n))
    _, comp = connected_components(G, directed=False)
    return {"nodes": nodes, "flags": flags, "dark": dark, "crowd": crowd, "G": G, "grid": _Grid(nodes, 0.2),
            "crowd_src": crowd_src, "comp": comp}


def _graph(area: str, when):
    key = (area, data.fingerprint("safety"), None if when is None else (when.date(), when.hour))
    with _lock:
        g = _graph_cache.get(key)
    if g is None:
        g = _build(area, when)
        with _lock:
            _graph_cache[key] = g
    return g


def _nearest(g, p, r_km: float = 0.6, comp=None):
    best, bd = None, float("inf")
    for i in g["grid"].near(p, r_km):
        if comp is not None and g["comp"][i] != comp:
            continue
        d = geo.dist_km(p, g["nodes"][i])
        if d < bd:
            best, bd = i, d
    if best is None and comp is None:
        for i, q in enumerate(g["nodes"]):
            d = geo.dist_km(p, q)
            if d < bd:
                best, bd = i, d
    return best, bd


def _path(pred_row, src, dst) -> list[int]:
    if src == dst:
        return [src]
    out = [dst]
    cur = dst
    guard = 0
    while cur != src:
        cur = int(pred_row[cur])
        if cur < 0:
            return []
        out.append(cur)
        guard += 1
        if guard > 100000:
            return []
    return out[::-1]


def _eval_course(g, seq: list[int]) -> dict:
    nodes = g["nodes"]
    L = lit = safe = trail = crowd = 0.0
    seen: dict[tuple, int] = {}
    rep = 0.0
    for a, b in zip(seq, seq[1:]):
        d = geo.dist_km(nodes[a], nodes[b])
        L += d
        fa, fb = g["flags"][a], g["flags"][b]
        if fa["n"] >= LIT_N and fb["n"] >= LIT_N:
            lit += d
        if fa["safe"] or fb["safe"]:
            safe += d
        if fa["trail"] and fb["trail"]:
            trail += d
        crowd += d * (g["crowd"][a] + g["crowd"][b]) / 2
        e = (min(a, b), max(a, b))
        if e in seen:
            rep += d
        seen[e] = 1
    if L <= 0:
        return {"km": 0.0, "lit": 0.0, "safe": 0.0, "trail": 0.0, "crowd": 0.0, "repeat": 0.0}
    return {"km": L, "lit": lit / L, "safe": safe / L, "trail": trail / L, "crowd": crowd / L, "repeat": rep / L}


def _candidate(g, s_idx, start, D, theta, pattern, r_scale=1.0):
    from scipy.sparse.csgraph import dijkstra
    if pattern == "loop":
        r = D / (2 * math.pi * 1.15) * r_scale
        c = geo.destination(start[0], start[1], theta, r)
        wps = [geo.destination(c[0], c[1], theta + 180 + 90 * i, r) for i in (1, 2, 3)]
    else:
        wps = [geo.destination(start[0], start[1], theta, D / 2 / 1.2 * r_scale)]
    w_idx = []
    for w in wps:
        i, d = _nearest(g, w, 0.7, comp=g["comp"][s_idx])
        if i is None or d > 0.7:
            return None
        w_idx.append(i)
    seq_pts = [s_idx] + w_idx + ([s_idx] if pattern == "loop" else [])
    srcs = sorted(set(seq_pts))
    dist, pred = dijkstra(g["G"], directed=True, indices=srcs, return_predecessors=True)
    pos = {s: k for k, s in enumerate(srcs)}
    seq = []
    for a, b in zip(seq_pts, seq_pts[1:]):
        p = _path(pred[pos[a]], a, b)
        if not p:
            return None
        seq.extend(p if not seq else p[1:])
    if pattern == "out_and_back":
        seq = seq + seq[-2::-1]
    ev = _eval_course(g, seq)
    ev.update({"seq": seq, "pattern": pattern, "theta": theta, "waypoints": [list(g["nodes"][i]) for i in w_idx]})
    return ev


def _fallback_out_and_back(g, s_idx, start, D):
    """원형 경유지가 강·공원 밖으로 떨어질 때: 같은 연결 성분 안에서 경로 길이가 D/2 에 가장 가까운 점까지 왕복."""
    from scipy.sparse.csgraph import dijkstra
    comp = g["comp"][s_idx]
    half = D / 2.0
    cand = [i for i, p in enumerate(g["nodes"]) if g["comp"][i] == comp
            and half / 1.8 <= geo.dist_km(start, p) <= half / 1.05]
    if not cand:
        cand = sorted((i for i in range(len(g["nodes"])) if g["comp"][i] == comp and i != s_idx),
                      key=lambda i: -geo.dist_km(start, g["nodes"][i]))[:30]
    if not cand:
        return None
    cand = sorted(cand, key=lambda i: abs(geo.dist_km(start, g["nodes"][i]) * 1.3 - half))[:30]
    _, pred = dijkstra(g["G"], directed=True, indices=[s_idx], return_predecessors=True)
    best = None
    for i in cand:
        path = _path(pred[0], s_idx, i)
        if len(path) < 2:
            continue
        L = sum(geo.dist_km(g["nodes"][a], g["nodes"][b]) for a, b in zip(path, path[1:]))
        if best is None or abs(L - half) < best[0]:
            best = (abs(L - half), path)
    if best is None:
        return None
    seq = best[1] + best[1][-2::-1]
    ev = _eval_course(g, seq)
    ev.update({"seq": seq, "pattern": "out_and_back", "theta": 0.0, "waypoints": [list(g["nodes"][best[1][-1]])]})
    return ev


def _score(ev, D):
    return (1.5 * abs(ev["km"] - D) / D + (1.0 - ev["lit"]) + 0.6 * ev["crowd"] + 0.3 * ev["repeat"]
            - 0.1 * ev["safe"] - 0.1 * ev["trail"] + (0.15 if ev["pattern"] == "out_and_back" else 0.0))


def _simplify(line: list, max_pts: int = 400) -> list:
    out = []
    for p in line:
        q = [round(p[0], 6), round(p[1], 6)]
        if not out or out[-1] != q:
            out.append(q)
    if len(out) > max_pts:
        step = len(out) / max_pts
        out = [out[int(i * step)] for i in range(max_pts)] + [out[-1]]
    return out


def drop_points(area: str, end, limit: int = 4, plogging: bool = True, max_km: float = 0.9) -> list[dict]:
    from . import alley_score
    alleys = alley_score.scored_alleys(area)
    near = [(a, geo.dist_km(end, a)) for a in alleys]
    near = [(a, d) for a, d in near if d <= max_km] or sorted(near, key=lambda x: x[1])[:3]
    near.sort(key=lambda x: -(x[0]["potential"] - 25 * x[1]))
    pois = data.pois(area)
    out = []
    for a, d in near[:4]:
        cands = [p for p in pois if str(p.get("alley_code")) == str(a["code"])]
        if not cands:
            cands = [p for p in pois if geo.dist_km(p, a) <= 0.3]
        cands = sorted(cands, key=lambda p: ({"restaurant": 0, "cafe": 1, "dessert": 1, "bar": 3}.get(p.get("kind"), 2),
                                             geo.dist_km(end, p), str(p.get("id"))))
        for p in cands[:2]:
            out.append({"poi_id": p["id"], "name": p.get("name"), "kind": p.get("kind"), "lat": p["lat"],
                        "lng": p["lng"], "alley_code": a["code"], "alley_name": a.get("name"),
                        "potential": a.get("potential"), "walk_min": round(geo.walk_minutes(end, p), 1),
                        "reward_won": REWARD_WON if plogging else 0})
            if len(out) >= limit:
                return out
    return out


def run_course(area: str, start: dict, distance_km: float = 5.0, plogging: bool = True, when: str | None = None,
               variant: int = 0) -> dict:
    """{"line","distance_km","safety_score","lit_ratio","bins_near","toilets","water","drop_points","notes",
        "approximate": True, ...}"""
    D = max(1.0, min(21.1, float(distance_km or 5.0)))
    s = geo.latlng(start)
    t = geo.parse_iso(when) if when else None
    g = _graph(area, t)
    notes = []
    if g is None:
        raise ValueError(f"{area} 지역의 가로등·산책로 데이터가 부족해 코스를 만들 수 없습니다")
    s_idx, s_d = _nearest(g, s)
    # 출발점 근처에서 가장 큰 연결 성분의 노드를 쓴다(고립된 점에서 출발하지 않게)
    sizes = {}
    for c in g["comp"]:
        sizes[c] = sizes.get(c, 0) + 1
    near = [i for i in g["grid"].near(s, 0.6) if geo.dist_km(s, g["nodes"][i]) <= 0.6]
    if near:
        s_idx = max(near, key=lambda i: (sizes[g["comp"][i]], -geo.dist_km(s, g["nodes"][i])))
        s_d = geo.dist_km(s, g["nodes"][s_idx])
    cands = []
    for k in range(6):
        theta = (k * 60 + 15) % 360
        for pattern in ("loop", "out_and_back"):
            ev = _candidate(g, s_idx, s, D, theta, pattern)
            if ev and ev["km"] > 0 and abs(ev["km"] - D) / D > 0.15:
                ev2 = _candidate(g, s_idx, s, D, theta, pattern, r_scale=max(0.5, min(1.8, D / ev["km"])))
                if ev2 and abs(ev2["km"] - D) < abs(ev["km"] - D):
                    ev = ev2
            if ev and ev["km"] > 0.3:
                cands.append(ev)
    if not cands:
        ev = _fallback_out_and_back(g, s_idx, s, D)
        if ev:
            cands.append(ev)
            notes.append("강·공원 가장자리라 원형 코스를 만들 수 없어 왕복 코스로 안내해요.")
    if not cands:
        raise ValueError("코스 후보를 만들지 못했습니다")
    cands.sort(key=lambda e: _score(e, D))
    # variant: 방향이 다른 차선 코스(라우터의 패키지 다양화용)
    distinct = []
    for e in cands:
        if all(geo.ang_diff(e["theta"], o["theta"]) >= 60 or e["pattern"] != o["pattern"] for o in distinct):
            distinct.append(e)
    best = distinct[min(int(variant or 0), len(distinct) - 1)]
    line = [list(s)] + [list(g["nodes"][i]) for i in best["seq"]] + [list(s)]
    line = _simplify(line)
    km = geo.line_length_km(line)

    sf = data.safety(area)

    def near_line(items, r_km, cap=40):
        out = []
        for x in items:
            if geo.point_line_km(x, line[:: max(1, len(line) // 120)]) <= r_km:
                out.append(x)
                if len(out) >= cap:
                    break
        return out

    bins = near_line(sf["bins"], 0.06)
    toilets = near_line(sf["toilets"], 0.15)
    water = near_line(sf["water"], 0.15)
    crowd_avoided = [{"name": n, "level": lvl} for (_, _, _, n, lvl) in g["crowd_src"]]
    safety_score = int(round(100 * geo.clamp(0.55 * best["lit"] + 0.2 * min(1.0, best["safe"] * 3)
                                             + 0.15 * (1 - min(1.0, best["crowd"] * 2)) + 0.1 * best["trail"]
                                             + (0.05 if s_d < 0.2 else 0.0))))
    drops = drop_points(area, line[-1], plogging=plogging)
    trail_names = sorted({g["flags"][i].get("trail_name") for i in best["seq"] if g["flags"][i].get("trail_name")})

    notes.append("2~4인 소규모로 5분 간격 시간차 출발하세요 (석촌호수 등 '3명 이상 단체 달리기 제한' 구간 배려).")
    notes.append("보행자가 많은 구간에서는 1열로 달리고, 추월할 때는 먼저 말을 건네세요.")
    notes.append(f"가로등 밝은 구간 {best['lit']*100:.0f}% · 안심귀갓길 구간 {best['safe']*100:.0f}% · "
                 f"산책로 구간 {best['trail']*100:.0f}%")
    if trail_names:
        notes.append("지나는 산책로: " + ", ".join(trail_names))
    if t is not None and (t.hour >= 23 or t.hour < 5):
        notes.append("심야 시간이라 어두운 길을 더 강하게 피했어요. 밝은 옷·라이트를 챙기세요.")
    if crowd_avoided:
        notes.append("혼잡 예상: " + ", ".join(f"{c['name']}({c['level']})" for c in crowd_avoided[:3])
                     + " 주변은 비용을 높여 비켜 가도록 했어요.")
    if plogging:
        notes.append(f"출발 때 받은 1회용 QR 봉투만 인정, 골목 가게 앞 수거함에 반납하면 하루 1회 {REWARD_WON:,}원 할인.")
        notes.append("술은 러닝 뒤 식사 때만. 가게 안으로 쓰레기를 들이지 않아요.")
    notes.append("도로망 없이 가로등 격자·산책로·안심귀갓길 점을 이어 만든 근사 경로입니다.")
    if s_d > 0.3:
        notes.append(f"출발점에서 코스 시작점까지 {s_d*1000:.0f}m 걸어가야 해요.")

    cid = "crs-" + format(geo.stable_seed(area, round(s[0], 4), round(s[1], 4), D, variant,
                                          t.strftime("%Y%m%d%H") if t else "-"), "08x")
    with _lock:
        COURSES[cid] = {"line": line, "area": area}
        if len(COURSES) > 500:
            COURSES.pop(next(iter(COURSES)))
    return {
        "course_id": cid,
        "area": area,
        "line": line,
        "distance_km": round(km, 2),
        "target_km": D,
        "minutes": round(km * geo.RUN_MIN_PER_KM, 1),
        "pattern": best["pattern"],
        "waypoints": best["waypoints"],
        "safety_score": safety_score,
        "lit_ratio": round(best["lit"], 3),
        "safe_route_ratio": round(best["safe"], 3),
        "bins_near": [{"lat": b["lat"], "lng": b["lng"]} for b in bins],
        "toilets": [{"lat": x["lat"], "lng": x["lng"], "name": x.get("name")} for x in toilets],
        "water": [{"lat": x["lat"], "lng": x["lng"]} for x in water],
        "drop_points": drops,
        "crowd_avoided": crowd_avoided,
        "notes": notes,
        "approximate": True,
        "start": {"lat": s[0], "lng": s[1]},
        "data_sources": ["OA-22205", "OA-21695", "OA-21696", "OA-15069", "OA-20884", "OA-22586", "OA-22438",
                         "OA-21285"],
    }
