"""O7 보행 네트워크 빌드 (agent I): OpenStreetMap 보행 가능 도로 -> data/walknet_<area>.json

Run (from anywhere, never cd into raw/):
    python -P app/pipeline/build_walknet.py                 # download (cached) + build all 3 areas
    python -P app/pipeline/build_walknet.py --areas jamsil  # one area
    python -P app/pipeline/build_walknet.py --offline       # build from raw/osm only, no network
    python -P app/pipeline/build_walknet.py --refresh       # re-download even if raw files exist

Steps
1. Overpass API (POST data=..., descriptive User-Agent, >= 1.1 s between requests, exponential backoff on
   429/5xx, mirror fallback, 2x2 bbox split when a request still fails) for each SPEC §2 bbox:
     a) ways with highway in footway, path, pedestrian, residential, living_street, service, unclassified,
        tertiary(_link), secondary(_link), primary(_link), steps, cycleway, track, trunk(_link)
        -> raw/osm/<area>_ways[_tN].json  (`out body; >; out skel qt;`)
     b) parks (leisure=park|garden|nature_reserve|recreation_ground) and water (natural=water,
        waterway=riverbank|river|stream|canal) -> raw/osm/<area>_green.json (`out geom`)
2. Python filter: drop foot=no|private, access=private|no (unless foot=yes|designated|permissive),
   cycleway with foot=no, trunk without sidewalk/foot tag.
3. Graph: split ways at junctions (way ends, shared nodes), contract degree-2 vertices whose two edges share
   the same attribute key (highway class, sidewalk/crossing, OSM lit, name), keep the largest connected
   component, simplify geometry (Douglas-Peucker ~1.5 m) and delta-encode it in 1e-6 deg ints.
4. Edge attributes (sampled every 20 m on the full-resolution line):
     len   true length in metres (before simplification)
     kind  0 footway | 1 park | 2 road
     hw    index into "hw" (highway class, *_link folded into base)
     lit   share of samples judged lit (0..1). A sample is lit when
              b = max(class prior, lamp) + 0.25*min(1, shops_40m/4) + 0.2*[on 안심귀갓길] >= 0.6
           lamp = 0.45 + 0.55*min(1, n/6) with n = max streetlight count of 100 m cells within 75 m
           (safety.json streetlights = OA-22205, city-managed lamps only, so absence != dark; class priors
           fill the gap: primary 0.85 .. residential 0.5 .. path 0.25). OSM lit=yes -> >=0.9, lit=no -> <=0.15.
     safe  1 if most samples are within 25 m of a 안심귀갓길 line (safety.json safe_routes, OA-21695)
     park  1 if most samples are inside an OSM park polygon or a 121-place park polygon (places.json)
     river 1 if most samples are inside / within 150 m of water polygons or 80 m of a river/stream line
     name  index into "names" (0 = unnamed)
5. Writes data/walknet_<area>.json (<= 5 MB) and merges the OSM entry into data/sources_v2.json.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge, polygonize, unary_union

PIPE = Path(__file__).resolve().parent
APP = PIPE.parent
RAW = PIPE / "raw" / "osm"
DATA = APP / "data"
KST = timezone(timedelta(hours=9))

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_AREAS = {
    "jamsil": [37.495, 37.530, 127.055, 127.135],
    "mapo": [37.545, 37.585, 126.885, 126.935],
    "yeouido": [37.505, 37.540, 126.885, 126.950],
}
UA = "nchalo-hackathon-prototype/0.2 (N-chalo Seoul night package prototype; one-off walk-network build)"
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
MIN_GAP_S = 1.1
HW_RE = ("footway|path|pedestrian|residential|living_street|service|unclassified|tertiary|tertiary_link|"
         "secondary|secondary_link|primary|primary_link|steps|cycleway|track|trunk|trunk_link")

# highway class table (order = index stored in the file)
HW = ["footway", "path", "pedestrian", "steps", "cycleway", "track", "living_street", "residential", "service",
      "unclassified", "tertiary", "secondary", "primary", "trunk"]
HW_IDX = {h: i for i, h in enumerate(HW)}
PED = {"footway", "path", "pedestrian", "steps", "cycleway", "track"}
PRIOR = {"footway": 0.45, "path": 0.25, "pedestrian": 0.6, "steps": 0.35, "cycleway": 0.4, "track": 0.1,
         "living_street": 0.5, "residential": 0.5, "service": 0.35, "unclassified": 0.5, "tertiary": 0.7,
         "secondary": 0.8, "primary": 0.85, "trunk": 0.8}
SIDEWALK_PRIOR = 0.7          # footway=sidewalk|crossing runs along / across a (lit) carriageway
LIT_YES = {"yes", "24/7", "automatic", "limited", "interval", "sunset-sunrise", "dusk-dawn"}
YESISH = {"yes", "designated", "permissive"}

SAMPLE_M = 20.0
LAMP_R = 75.0
POI_R = 40.0
SAFE_R = 25.0
WATER_POLY_R = 150.0          # large water bodies (>= 2 ha: 한강, 석촌호수, ...)
SMALL_WATER_R = 40.0          # ponds < 2 ha
BIG_WATER_M2 = 20000.0
MIN_GARDEN_M2 = 10000.0       # leisure=garden counts as park only from 1 ha (apartment gardens are smaller)
WATER_LINE_R = 80.0           # open river / stream centre lines (culverted / covered ones are skipped)
SKIP_WATER = {"pool", "basin", "wastewater", "fountain", "reflecting_pool"}
LIT_T = 0.6
M_PER_DEG = math.pi / 180.0 * 6371008.8


def log(*a):
    print(*a, flush=True)


def now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


def load_areas() -> dict:
    p = DATA / "areas.json"
    try:
        rows = json.loads(p.read_text(encoding="utf-8"))
        out = {r["id"]: [float(x) for x in r["bbox"]] for r in rows if r.get("id") in DEFAULT_AREAS}
        if len(out) == len(DEFAULT_AREAS):
            return out
    except (OSError, ValueError, KeyError):
        pass
    return dict(DEFAULT_AREAS)


# =========================================================================== download
_last_req = [0.0]


def _post(endpoint: str, query: str, timeout: float) -> httpx.Response:
    gap = MIN_GAP_S - (time.monotonic() - _last_req[0])
    if gap > 0:
        time.sleep(gap)
    try:
        return httpx.post(endpoint, data={"data": query}, timeout=timeout,
                          headers={"User-Agent": UA, "Accept": "application/json"})
    finally:
        _last_req[0] = time.monotonic()


def overpass(query: str, label: str, timeout: float = 240.0):
    """-> (text, endpoint) or (None, None). Primary endpoint first, then mirrors."""
    for k, ep in enumerate(ENDPOINTS):
        backoff = 8.0
        for attempt in range(4 if k == 0 else 2):
            try:
                r = _post(ep, query, timeout)
            except httpx.HTTPError as e:
                log(f"  [{label}] {ep.split('/')[2]} attempt {attempt + 1}: {type(e).__name__}")
                time.sleep(backoff)
                backoff *= 2
                continue
            if r.status_code == 200:
                txt = r.text
                try:
                    js = json.loads(txt)
                except ValueError:
                    log(f"  [{label}] {ep.split('/')[2]}: non-JSON 200 response ({len(txt)} B)")
                    break
                remark = str(js.get("remark") or "")
                if "runtime error" in remark or "timed out" in remark.lower() or "out of memory" in remark:
                    log(f"  [{label}] {ep.split('/')[2]}: server remark: {remark[:160]}")
                    return None, None          # too big -> caller splits the bbox
                return txt, ep
            log(f"  [{label}] {ep.split('/')[2]} attempt {attempt + 1}: HTTP {r.status_code}")
            if r.status_code in (429, 502, 503, 504):
                time.sleep(backoff)
                backoff *= 2
                continue
            break
    return None, None


def q_ways(b) -> str:
    s, n, w, e = b[0], b[1], b[2], b[3]
    return (f'[out:json][timeout:200];\n(way["highway"~"^({HW_RE})$"]({s},{w},{n},{e}););\n'
            f"out body;\n>;\nout skel qt;")


def q_green(b) -> str:
    s, n, w, e = b[0], b[1], b[2], b[3]
    bb = f"({s},{w},{n},{e})"
    return ("[out:json][timeout:200];\n(\n"
            f'  way["leisure"~"^(park|garden|nature_reserve|recreation_ground)$"]{bb};\n'
            f'  relation["leisure"~"^(park|garden|nature_reserve|recreation_ground)$"]{bb};\n'
            f'  way["natural"="water"]{bb};\n  relation["natural"="water"]{bb};\n'
            f'  way["waterway"~"^(riverbank|river|stream|canal)$"]{bb};\n'
            f'  relation["waterway"="riverbank"]{bb};\n);\n'
            f"out geom{bb};")


def split4(b):
    la0, la1, ln0, ln1 = b
    lm, nm = (la0 + la1) / 2, (ln0 + ln1) / 2
    return [[la0, lm, ln0, nm], [la0, lm, nm, ln1], [lm, la1, ln0, nm], [lm, la1, nm, ln1]]


def fetch_tiled(kind: str, area: str, bbox, refresh: bool, manifest: dict) -> list[Path]:
    """Download one query (kind = ways|green) for the bbox, splitting into tiles when it fails."""
    RAW.mkdir(parents=True, exist_ok=True)
    qf = q_ways if kind == "ways" else q_green
    out: list[Path] = []

    def go(b, tag: str, depth: int):
        f = RAW / f"{area}_{kind}{tag}.json"
        if f.is_file() and f.stat().st_size > 100 and not refresh:
            log(f"  cached {f.name} ({f.stat().st_size / 1e6:.1f} MB)")
            out.append(f)
            return True
        if not refresh and depth < 2 and (RAW / f"{area}_{kind}{tag}_t0.json").is_file():
            for i, sb in enumerate(split4(b)):          # an earlier run had to split this bbox
                go(sb, f"{tag}_t{i}", depth + 1)
            return True
        t0 = time.monotonic()
        txt, ep = overpass(qf(b), f"{area}/{kind}{tag}")
        if txt is None:
            if depth >= 2:
                raise RuntimeError(f"Overpass failed for {area}/{kind}{tag} even after splitting")
            log(f"  splitting {area}/{kind}{tag} into 4 tiles")
            for i, sb in enumerate(split4(b)):
                go(sb, f"{tag}_t{i}", depth + 1)
            return True
        f.write_text(txt, encoding="utf-8")
        manifest[f.name] = {"endpoint": ep, "bbox": b, "bytes": f.stat().st_size, "fetched_at": now_iso(),
                            "seconds": round(time.monotonic() - t0, 1), "query": qf(b)}
        log(f"  saved {f.name} ({f.stat().st_size / 1e6:.1f} MB) from {ep.split('/')[2]} "
            f"in {time.monotonic() - t0:.0f} s")
        out.append(f)
        return True

    go(bbox, "", 0)
    return out


def load_raw(files: list[Path]) -> tuple[list[dict], str | None]:
    seen, els, base = set(), [], None
    for f in files:
        js = json.loads(f.read_text(encoding="utf-8"))
        base = base or (js.get("osm3s") or {}).get("timestamp_osm_base")
        for e in js.get("elements") or []:
            k = (e.get("type"), e.get("id"))
            if k in seen:
                continue
            seen.add(k)
            els.append(e)
    return els, base


# =========================================================================== geometry helpers
class Proj:
    """Local equirectangular projection (metres), consistent with haversine at city scale."""

    def __init__(self, lat0: float, lng0: float):
        self.lat0, self.lng0 = lat0, lng0
        self.kx = M_PER_DEG * math.cos(math.radians(lat0))
        self.ky = M_PER_DEG

    def xy(self, lat, lng):
        return (np.asarray(lng, float) - self.lng0) * self.kx, (np.asarray(lat, float) - self.lat0) * self.ky


def hav_m(a_lat, a_lng, b_lat, b_lng) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lng - a_lng)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def line_len_m(pts) -> float:
    return sum(hav_m(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1))


def sample_line(pts, step: float = SAMPLE_M):
    """Points every `step` m (segment-interpolated, at (k+0.5)*step), at least one (the midpoint)."""
    cum = [0.0]
    for i in range(len(pts) - 1):
        cum.append(cum[-1] + hav_m(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
    L = cum[-1]
    n = max(1, int(math.ceil(L / step)))
    offs = [(k + 0.5) * L / n for k in range(n)]
    out, j = [], 0
    for o in offs:
        while j < len(pts) - 2 and cum[j + 1] < o:
            j += 1
        seg = cum[j + 1] - cum[j]
        t = 0.0 if seg <= 0 else (o - cum[j]) / seg
        out.append((pts[j][0] + (pts[j + 1][0] - pts[j][0]) * t, pts[j][1] + (pts[j + 1][1] - pts[j][1]) * t))
    return out


def densify_xy(coords_xy, step: float):
    out = []
    for i in range(len(coords_xy) - 1):
        (x0, y0), (x1, y1) = coords_xy[i], coords_xy[i + 1]
        d = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(d / step))
        for k in range(n):
            t = k / n
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if coords_xy:
        out.append(tuple(coords_xy[-1]))
    return out


# =========================================================================== way filter
def usable(tags: dict) -> str | None:
    """-> base highway class or None when pedestrians cannot use the way."""
    hw = str(tags.get("highway") or "")
    base = hw[:-5] if hw.endswith("_link") else hw
    if base not in HW_IDX:
        return None
    foot = str(tags.get("foot") or "")
    access = str(tags.get("access") or "")
    if foot in ("no", "private"):
        return None
    if access in ("private", "no") and foot not in YESISH:
        return None
    if tags.get("indoor") == "yes":
        return None
    if base == "trunk":
        sw = {str(tags.get(k) or "") for k in ("sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right")}
        if foot not in YESISH and not (sw & {"both", "left", "right", "yes"}):
            return None
    return base


def attr_key(tags: dict, base: str, names: dict) -> tuple:
    fw = str(tags.get("footway") or "")
    side = 1 if (base == "footway" and fw in ("sidewalk", "crossing")) else 0
    lit = str(tags.get("lit") or "")
    lit_c = 1 if lit in LIT_YES else (-1 if lit == "no" else 0)
    name = str(tags.get("name") or tags.get("name:ko") or "")
    ni = names.setdefault(name, len(names))
    return (HW_IDX[base], side, lit_c, ni)


# =========================================================================== green / water
def _runs(geom):
    """Overpass geometry list (may contain nulls outside the clip bbox) -> contiguous [(lng,lat)] runs."""
    runs, cur = [], []
    for g in geom or []:
        if not g or g.get("lat") is None:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
            continue
        cur.append((float(g["lon"]), float(g["lat"])))
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def parse_green(els: list[dict], places: list[dict], area: str):
    parks, water_polys, water_lines = [], [], []

    def closed_poly(run):
        if len(run) >= 4 and run[0] == run[-1]:
            try:
                p = Polygon(run)
                return p if p.is_valid and p.area > 0 else p.buffer(0)
            except (ValueError, shapely.errors.GEOSException):
                return None
        return None

    gardens = []
    for e in els:
        t = e.get("tags") or {}
        is_garden = t.get("leisure") == "garden"
        is_park = t.get("leisure") in ("park", "garden", "nature_reserve", "recreation_ground")
        is_wpoly = (t.get("natural") == "water" or t.get("waterway") == "riverbank") and             t.get("water") not in SKIP_WATER
        covered = t.get("tunnel") in ("culvert", "yes", "flooded") or t.get("covered") == "yes"
        is_wline = t.get("waterway") in ("river", "stream", "canal") and e.get("type") == "way" and not covered
        if not (is_park or is_wpoly or is_wline):
            continue
        if e.get("type") == "way":
            runs = _runs(e.get("geometry"))
            if is_wline:
                water_lines.extend(runs)
                continue
            for r in runs:
                p = closed_poly(r)
                if p is None:
                    if is_wpoly:
                        water_lines.extend([r])          # clipped bank: proximity only
                    continue
                (gardens if is_garden else parks if is_park else water_polys).append(p)
        elif e.get("type") == "relation":
            outer, inner = [], []
            for m in e.get("members") or []:
                if m.get("type") != "way":
                    continue
                for r in _runs(m.get("geometry")):
                    (inner if m.get("role") == "inner" else outer).append(LineString(r))
            if not outer:
                continue
            try:
                merged = linemerge(outer)
                polys = list(polygonize(merged))
            except (ValueError, shapely.errors.GEOSException):
                polys = []
            if polys:
                shape = unary_union(polys)
                if inner:
                    try:
                        holes = unary_union(list(polygonize(linemerge(inner))))
                        shape = shape.difference(holes)
                    except (ValueError, shapely.errors.GEOSException):
                        pass
                (gardens if is_garden else parks if is_park else water_polys).append(shape)
            if is_wpoly:                                  # banks also count as lines (clipped relations)
                for ln in outer:
                    water_lines.append(list(ln.coords))
    n_osm_parks = len(parks)
    for pl in places:
        if pl.get("area") != area or pl.get("category") != "공원":
            continue
        poly = pl.get("polygon") or []
        if len(poly) >= 3:
            try:
                p = Polygon([(float(q[1]), float(q[0])) for q in poly]).buffer(0)
                if p.area > 0:
                    parks.append(p)
            except (ValueError, shapely.errors.GEOSException):
                pass
    return parks, gardens, water_polys, water_lines, n_osm_parks


# =========================================================================== build one area
def build_area(area: str, bbox, refresh: bool, offline: bool, manifest: dict) -> dict:
    log(f"== {area} bbox {bbox}")
    if offline:
        way_files = sorted(RAW.glob(f"{area}_ways*.json"))
        green_files = sorted(RAW.glob(f"{area}_green*.json"))
        if not way_files:
            raise RuntimeError(f"--offline but no raw/osm/{area}_ways*.json")
    else:
        way_files = fetch_tiled("ways", area, bbox, refresh, manifest)
        green_files = fetch_tiled("green", area, bbox, refresh, manifest)
    els, osm_base = load_raw(way_files)
    gels, _ = load_raw(green_files) if green_files else ([], None)

    nodes_ll = {e["id"]: (float(e["lat"]), float(e["lon"])) for e in els if e.get("type") == "node"}
    names: dict[str, int] = {"": 0}
    ways, dropped = [], Counter()
    for e in els:
        if e.get("type") != "way":
            continue
        t = e.get("tags") or {}
        base = usable(t)
        if base is None:
            dropped[str(t.get("highway"))] += 1
            continue
        refs = e.get("nodes") or []
        # split at missing node refs (should not happen with `>`)
        run = []
        for r in refs + [None]:
            if r is not None and r in nodes_ll:
                run.append(r)
                continue
            if len(run) >= 2:
                ways.append((e["id"], attr_key(t, base, names), run))
            run = []
    log(f"  ways usable {len(ways)}, dropped {sum(dropped.values())} {dict(dropped.most_common(6))}")

    # ---- split at junctions
    use = Counter()
    ends = set()
    for _, _, refs in ways:
        use.update(refs)
        ends.add(refs[0])
        ends.add(refs[-1])
    junction = ends | {r for r, c in use.items() if c >= 2}
    segs: dict[int, list] = {}
    for _, key, refs in ways:
        cur = [refs[0]]
        for r in refs[1:]:
            cur.append(r)
            if r in junction:
                if len(cur) >= 2 and not (len(cur) == 2 and cur[0] == cur[1]):
                    segs[len(segs)] = [cur[0], cur[-1], cur, key]
                cur = [r]
    n_raw_segs = len(segs)

    # ---- contract degree-2 vertices with identical attribute keys
    inc: dict[int, list] = defaultdict(list)
    for sid, (u, v, _, _) in segs.items():
        inc[u].append(sid)
        inc[v].append(sid)
    for v in list(inc.keys()):
        lst = inc[v]
        if len(lst) != 2 or lst[0] == lst[1]:
            continue
        s1, s2 = lst
        A, B = segs[s1], segs[s2]
        if A[3] != B[3]:
            continue
        ca = A[2] if A[2][-1] == v else A[2][::-1]
        cb = B[2] if B[2][0] == v else B[2][::-1]
        if ca[-1] != v or cb[0] != v:
            continue
        chain = ca + cb[1:]
        A[0], A[1], A[2] = chain[0], chain[-1], chain
        del segs[s2]
        inc[v] = []
        w = cb[-1]
        inc[w] = [s1 if s == s2 else s for s in inc[w]]
    log(f"  segments {n_raw_segs} -> {len(segs)} after degree-2 contraction")

    # ---- largest connected component
    vids = sorted({x for s in segs.values() for x in (s[0], s[1])})
    vix = {v: i for i, v in enumerate(vids)}
    rows = [vix[s[0]] for s in segs.values()]
    cols = [vix[s[1]] for s in segs.values()]
    G = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(vids), len(vids)))
    ncomp, lab = connected_components(G, directed=False)
    seg_len = {sid: line_len_m([nodes_ll[r] for r in s[2]]) for sid, s in segs.items()}
    comp_len = Counter()
    for sid, s in segs.items():
        comp_len[lab[vix[s[0]]]] += seg_len[sid]
    main, main_len = comp_len.most_common(1)[0]
    tot_len = sum(comp_len.values())
    keep = [sid for sid, s in segs.items() if lab[vix[s[0]]] == main]
    log(f"  components {ncomp}; largest keeps {main_len / 1000:.0f} of {tot_len / 1000:.0f} km "
        f"({100 * main_len / tot_len:.1f}%)")

    # ---- final nodes / edges
    node_ids = sorted({x for sid in keep for x in (segs[sid][0], segs[sid][1])})
    nix = {v: i for i, v in enumerate(node_ids)}
    nodes = [[round(nodes_ll[v][0], 6), round(nodes_ll[v][1], 6)] for v in node_ids]
    E = {"u": [], "v": [], "len": [], "kind": [], "hw": [], "lit": [], "safe": [], "park": [], "river": [],
         "name": [], "geom": []}
    full_pts = []
    side_flags, lit_tags = [], []
    for sid in keep:
        u, v, chain, key = segs[sid]
        pts = [nodes_ll[r] for r in chain]
        full_pts.append(pts)
        E["u"].append(nix[u])
        E["v"].append(nix[v])
        E["len"].append(round(seg_len[sid], 1))
        E["hw"].append(key[0])
        E["name"].append(key[3])
        side_flags.append(key[1])
        lit_tags.append(key[2])
        # simplified interior geometry, delta-encoded (1e-6 deg) from the u node
        if len(pts) > 2:
            ls = LineString([(p[1], p[0]) for p in pts]).simplify(1.5e-5, preserve_topology=False)
            inner = [(c[1], c[0]) for c in list(ls.coords)[1:-1]]
        else:
            inner = []
        g = []
        plat, plng = round(pts[0][0] * 1e6), round(pts[0][1] * 1e6)
        for (la, ln) in inner:
            ila, iln = round(la * 1e6), round(ln * 1e6)
            g += [ila - plat, iln - plng]
            plat, plng = ila, iln
        E["geom"].append(g)

    # ---- attributes from samples
    lat_c, lng_c = (bbox[0] + bbox[1]) / 2, (bbox[2] + bbox[3]) / 2
    P = Proj(lat_c, lng_c)
    s_edge, s_lat, s_lng = [], [], []
    for ei, pts in enumerate(full_pts):
        for (la, ln) in sample_line(pts):
            s_edge.append(ei)
            s_lat.append(la)
            s_lng.append(ln)
    s_edge = np.asarray(s_edge)
    sx, sy = P.xy(s_lat, s_lng)
    S = np.column_stack([sx, sy])
    nE = len(full_pts)

    safety = json.loads((DATA / "safety.json").read_text(encoding="utf-8"))
    m = 0.003
    inb = lambda la, ln: bbox[0] - m <= la <= bbox[1] + m and bbox[2] - m <= ln <= bbox[3] + m  # noqa: E731
    lamps = [(x["lat"], x["lng"], float(x.get("n") or 1)) for x in safety.get("streetlights", [])
             if inb(x["lat"], x["lng"])]
    lamp_n = np.zeros(len(S))
    if lamps:
        lx, ly = P.xy([a for a, _, _ in lamps], [b for _, b, _ in lamps])
        ln_arr = np.asarray([c for _, _, c in lamps] + [0.0])
        kk = min(4, len(lamps))
        d, ix = cKDTree(np.column_stack([lx, ly])).query(S, k=kk, distance_upper_bound=LAMP_R)
        if kk == 1:
            ix = ix[:, None]
        lamp_n = ln_arr[np.minimum(ix, len(lamps))].max(axis=1)
    pois = json.loads((DATA / "pois.json").read_text(encoding="utf-8"))
    pts_p = [(p["lat"], p["lng"]) for p in pois if p.get("lat") is not None and inb(p["lat"], p["lng"])]
    poi_c = np.zeros(len(S))
    if pts_p:
        px, py = P.xy([a for a, _ in pts_p], [b for _, b in pts_p])
        poi_c = cKDTree(np.column_stack([px, py])).query_ball_point(S, r=POI_R, return_length=True).astype(float)
    safe_s = np.zeros(len(S), bool)
    sr_pts = []
    for r in safety.get("safe_routes", []):
        line = [(float(q[0]), float(q[1])) for q in (r.get("line") or [])]
        if len(line) >= 2 and any(inb(a, b) for a, b in line):
            x, y = P.xy([a for a, _ in line], [b for _, b in line])
            sr_pts += densify_xy(list(zip(x.tolist(), y.tolist())), 8.0)
    if sr_pts:
        d, _ = cKDTree(np.asarray(sr_pts)).query(S, distance_upper_bound=SAFE_R)
        safe_s = np.isfinite(d)

    places = json.loads((DATA / "places.json").read_text(encoding="utf-8"))
    parks, gardens, wpolys, wlines, n_osm_parks = parse_green(gels, places, area)

    def to_xy(geom):
        return shapely.transform(geom, lambda c: np.column_stack([(c[:, 0] - lng_c) * P.kx, (c[:, 1] - lat_c) * P.ky]))

    parks_xy = [to_xy(p) for p in parks if p is not None and not p.is_empty]
    big_gardens = [g for g in (to_xy(x) for x in gardens if x is not None and not x.is_empty)
                   if g.area >= MIN_GARDEN_M2]
    park_s = np.zeros(len(S), bool)
    if parks_xy or big_gardens:
        pu = unary_union(parks_xy + big_gardens)
        park_s = shapely.contains_xy(pu, sx, sy)
    river_s = np.zeros(len(S), bool)
    wxy = [to_xy(p) for p in wpolys if p is not None and not p.is_empty]
    n_big_water = 0
    if wxy:
        wu = unary_union(wxy)
        river_s |= shapely.contains_xy(wu, sx, sy)
        for big in (True, False):
            bpts = []
            for g in getattr(wu, "geoms", [wu]):
                if not hasattr(g, "exterior") or (g.area >= BIG_WATER_M2) != big:
                    continue
                n_big_water += int(big)
                for ring in [g.exterior] + list(g.interiors):
                    bpts += densify_xy(list(ring.coords), 15.0)
            if bpts:
                d, _ = cKDTree(np.asarray(bpts)).query(S, distance_upper_bound=WATER_POLY_R if big else SMALL_WATER_R)
                river_s |= np.isfinite(d)
    if wlines:
        lpts = []
        for run in wlines:
            x, y = P.xy([c[1] for c in run], [c[0] for c in run])
            lpts += densify_xy(list(zip(x.tolist(), y.tolist())), 15.0)
        d, _ = cKDTree(np.asarray(lpts)).query(S, distance_upper_bound=WATER_LINE_R)
        river_s |= np.isfinite(d)

    hw_s = np.asarray(E["hw"])[s_edge]
    prior = np.asarray([PRIOR[h] for h in HW])[hw_s]
    side_s = np.asarray(side_flags)[s_edge] == 1
    prior = np.where(side_s, np.maximum(prior, SIDEWALK_PRIOR), prior)
    lamp = np.where(lamp_n > 0, 0.45 + 0.55 * np.minimum(1.0, lamp_n / 6.0), 0.0)
    b = np.maximum(prior, lamp) + 0.25 * np.minimum(1.0, poi_c / 4.0) + 0.2 * safe_s
    lt = np.asarray(lit_tags)[s_edge]
    b = np.where(lt == 1, np.maximum(b, 0.9), b)
    b = np.where(lt == -1, np.minimum(b, 0.15), b)
    lit_s = (b >= LIT_T).astype(float)

    cnt = np.bincount(s_edge, minlength=nE).astype(float)

    def frac(v):
        return np.bincount(s_edge, weights=v.astype(float), minlength=nE) / np.maximum(cnt, 1)

    lit_e, safe_e, park_e, river_e = frac(lit_s), frac(safe_s), frac(park_s), frac(river_s)
    for ei in range(nE):
        h = HW[E["hw"][ei]]
        pk = park_e[ei] >= 0.5
        E["lit"].append(round(float(lit_e[ei]), 2))
        E["safe"].append(int(safe_e[ei] >= 0.5))
        E["park"].append(int(pk))
        E["river"].append(int(river_e[ei] >= 0.5))
        E["kind"].append(1 if pk and (h in PED or h in ("service",)) else (0 if h in PED else 2))

    L = np.asarray(E["len"])
    tot = float(L.sum())
    lit_tag_m = float(L[np.asarray(lit_tags) == 1].sum())
    stats = {
        "nodes": len(nodes), "edges": nE, "km": round(tot / 1000, 1),
        "raw_ways": len(ways), "raw_segments": n_raw_segs, "components_dropped": int(ncomp - 1),
        "main_component_share": round(main_len / tot_len, 4),
        "km_by_kind": {k: round(float(L[np.asarray(E["kind"]) == i].sum()) / 1000, 1)
                       for i, k in enumerate(("footway", "park", "road"))},
        "lit_share": round(float((L * lit_e).sum() / tot), 3),
        "safe_route_km": round(float(L[np.asarray(E["safe"]) == 1].sum()) / 1000, 1),
        "park_km": round(float(L[np.asarray(E["park"]) == 1].sum()) / 1000, 1),
        "river_km": round(float(L[np.asarray(E["river"]) == 1].sum()) / 1000, 1),
        "osm_lit_tag_km": round(lit_tag_m / 1000, 1),
        "streetlight_cells": len(lamps), "shops": len(pts_p), "safe_route_pts": len(sr_pts),
        "park_polygons": {"osm": n_osm_parks, "places_json": len(parks) - n_osm_parks,
                          "gardens_ge_1ha": len(big_gardens)},
        "water_polygons": len(wpolys), "water_bodies_ge_2ha": n_big_water, "water_lines": len(wlines),
    }
    out = {
        "area": area, "version": 1, "built_at": now_iso(), "bbox": bbox, "osm_base": osm_base,
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "lit_threshold": LIT_T, "hw": HW, "kinds": ["footway", "park", "road"],
        "names": [n for n, _ in sorted(names.items(), key=lambda kv: kv[1])],
        "nodes": nodes, "edges": E, "stats": stats,
        "raw_files": [f.name for f in way_files + green_files],
    }
    # prune unused names (re-index)
    used = sorted(set(E["name"]))
    remap = {o: i for i, o in enumerate(used)}
    if 0 not in remap:
        used = [0] + used
        remap = {o: i for i, o in enumerate(used)}
    out["names"] = [out["names"][o] for o in used]
    E["name"] = [remap[o] for o in E["name"]]
    return out


def write_area(obj: dict) -> Path:
    f = DATA / f"walknet_{obj['area']}.json"
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    f.write_text(txt, encoding="utf-8")
    mb = f.stat().st_size / 1e6
    log(f"  wrote {f.relative_to(APP)} ({mb:.2f} MB)  stats={json.dumps(obj['stats'], ensure_ascii=False)}")
    if mb > 5.0:
        log(f"  WARNING: {f.name} is {mb:.2f} MB > 5 MB")
    return f


def write_sources(results: dict) -> None:
    f = DATA / "sources_v2.json"
    try:
        rows = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            rows = []
    except (OSError, ValueError):
        rows = []
    rows = [r for r in rows if not str(r.get("file", "")).startswith("walknet_")]
    for area, obj in results.items():
        rows.append({
            "file": f"walknet_{area}.json",
            "datasets": [
                {"id": "OSM", "name": "OpenStreetMap (Overpass API extract)", "license": "ODbL 1.0",
                 "attribution": "© OpenStreetMap contributors (ODbL)",
                 "url": "https://www.openstreetmap.org/copyright", "osm_base": obj.get("osm_base")},
                {"id": "OA-22205", "name": "서울시 가로등 위치 정보 (safety.json streetlights, 100 m 격자)",
                 "license": "이용허락범위 제한 없음", "attribution": "출처: 서울 열린데이터광장(data.seoul.go.kr)"},
                {"id": "OA-21695", "name": "서울시 안심귀갓길 (safety.json safe_routes)",
                 "license": "이용허락범위 제한 없음", "attribution": "출처: 서울 열린데이터광장(data.seoul.go.kr)"},
                {"id": "OA-16094", "name": "일반음식점 인허가 (pois.json, 영업 점포 불빛 대리값)",
                 "license": "이용허락범위 제한 없음", "attribution": "출처: 서울 열린데이터광장(data.seoul.go.kr)"},
                {"id": "OA-21285", "name": "121곳 영역 (places.json 공원 폴리곤 보조)",
                 "license": "이용허락범위 제한 없음", "attribution": "출처: 서울 열린데이터광장(data.seoul.go.kr)"},
            ],
            "method": (
                "Overpass API로 SPEC §2 bbox의 보행 가능 도로(highway=footway, path, pedestrian, residential, "
                "living_street, service, unclassified, tertiary, secondary, primary, steps, cycleway, track, "
                "보도 태그가 있는 trunk)를 받고 foot=no/private, access=private/no(보행 허용 태그 없음)를 제외. "
                "교차점에서 분할 후 속성이 같은 차수 2 노드를 축약, 최대 연결 성분만 유지, 기하는 약 1.5 m "
                "Douglas-Peucker 단순화·1e-6도 정수 차분 부호화. 간선 속성: 길이(m), 종류(footway/park/road), "
                "밝음 비율 lit(20 m 표본마다 도로 등급 사전값·가로등 100 m 격자·영업 점포 수·안심귀갓길·OSM lit 태그로 "
                f"밝기 b를 계산해 b ≥ {LIT_T}인 표본 비율), 안심귀갓길 25 m 근접, OSM 공원·121곳 공원 폴리곤 내부, "
                "수면 150 m·하천선 80 m 근접. 가로등 자료는 시 관리분만 있어 '자료 없음 ≠ 어두움'이므로 "
                "도로 등급 사전값을 함께 쓴 휴리스틱(실측 조도 아님)."),
            "built_at": obj.get("built_at"),
            "stats": obj.get("stats"),
            "script": "pipeline/build_walknet.py",
            "engine": "engine/walknet.py (A* shortest_path, loop_course), engine/hooks_walknet.py",
        })
    f.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"wrote {f.relative_to(APP)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--areas", default="jamsil,mapo,yeouido")
    ap.add_argument("--offline", action="store_true", help="use raw/osm only")
    ap.add_argument("--refresh", action="store_true", help="re-download raw files")
    ap.add_argument("--download-only", action="store_true")
    a = ap.parse_args(argv)
    areas = load_areas()
    RAW.mkdir(parents=True, exist_ok=True)
    mf = RAW / "manifest.json"
    try:
        manifest = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    results = {}
    try:
        for area in [x.strip() for x in a.areas.split(",") if x.strip()]:
            if a.download_only:
                fetch_tiled("ways", area, areas[area], a.refresh, manifest)
                fetch_tiled("green", area, areas[area], a.refresh, manifest)
                continue
            obj = build_area(area, areas[area], a.refresh, a.offline, manifest)
            write_area(obj)
            results[area] = obj
    finally:
        mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if results:
        # keep entries for areas not rebuilt this run
        for area in areas:
            if area not in results:
                f = DATA / f"walknet_{area}.json"
                if f.is_file():
                    try:
                        o = json.loads(f.read_text(encoding="utf-8"))
                        results[area] = {"built_at": o.get("built_at"), "stats": o.get("stats"),
                                         "osm_base": o.get("osm_base")}
                    except (OSError, ValueError):
                        pass
        write_sources(dict(sorted(results.items())))


if __name__ == "__main__":
    main()
