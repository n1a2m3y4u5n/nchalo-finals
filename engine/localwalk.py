"""3개 핵심 지역 밖(임시 지역 g_…)의 보행 네트워크를 필요할 때 한 번만 OSM 에서 받아 로컬 파일로 두고 쓴다(#404).

핵심 지역(잠실·마포·여의도)은 data/walknet_<지역>.json 이 있어 자체 A* 로 길을 찾는다. 임시 지역은 파일이 없어 지금까지
공개 외부 라우터(engine/extroute.py)에 구간마다 물었는데, 공개 서버가 우리 IP 를 막거나 느려지면 모든 구간이 직선이 됐다.
여기서는 임시 지역 중심 ±0.018°×±0.023°(약 4km 정사각형)의 보행 가능 도로를 Overpass API 에 **한 번** 물어 같은 형식의
그래프 파일을 만들고, 이후는 walknet(A*)이 그대로 쓴다.

  - 처음 필요해질 때(임시 지역 등록, 첫 길찾기) 백그라운드 스레드 하나가 만든다. 만드는 동안은 extroute → 직선 근사로 대신한다.
  - Overpass 예의: 지역당 질의 1개, 미러 순서대로 한 번씩만(재시도 폭주 없음), 질의 사이 2초 간격, 실패하면 10분 쉰다.
  - 파일 위치: 환경변수 NCHALO_WALKNET_CACHE(또는 _DIR), 없으면 DB 파일(NCHALO_DB_PATH)과 같은 폴더의 walknet_cache/
    (배포가 앱 폴더를 덮어써도 남는다), DB 가 없으면 data/walknet_cache/.
  - 밝기(lit)는 가로등 자료가 없어 도로 등급 기본값과 OSM lit 태그만 쓴다(핵심 지역보다 거칠다). 공원·강·안심귀갓길은 쓰지 않는다.
  - NCHALO_LOCALWALK_DISABLE=1 이면 아무것도 받지 않는다(테스트는 기본으로 끈다).
CLI: python -m engine.localwalk --latlng 37.5817,127.0043 | --events http://127.0.0.1:8765 [--all-dates]
테스트는 `_http_post` 를 바꿔 끼운다.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import queue
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import data

log = logging.getLogger("nchalo.engine")

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
USER_AGENT = "nchalo-finals/1.0 (post-concert night walking network, one query per area; https://github.com/n1a2m3y4u5n/nchalo-finals)"
HALF_LAT = 0.018
HALF_LNG = 0.023
TIMEOUT_S = 45.0              # 미러 하나가 붙들고 있으면(desk 에서 overpass-api.de 읽기 시간 초과) 다음 미러로 빨리 넘어간다
MIRROR_SKIP_S = 1800.0        # 실패한 미러는 30분 동안 맨 뒤로(인증서 오류·시간 초과를 매번 다시 기다리지 않는다)
GAP_S = 2.0                   # Overpass 질의 사이 최소 간격
FAIL_COOLDOWN_S = 600.0
MAX_BYTES = 80_000_000
TEMP_RE = re.compile(r"^g_(\d{5})_(\d{6})$")

HW = ["footway", "path", "pedestrian", "steps", "cycleway", "track", "living_street", "residential", "service",
      "unclassified", "tertiary", "secondary", "primary", "trunk"]
HW_IDX = {h: i for i, h in enumerate(HW)}
HW_RE = ("footway|path|pedestrian|residential|living_street|service|unclassified|tertiary|tertiary_link|"
         "secondary|secondary_link|primary|primary_link|steps|cycleway|track|trunk|trunk_link")
PED = {"footway", "path", "pedestrian", "steps", "cycleway", "track"}
PRIOR = {"footway": 0.45, "path": 0.25, "pedestrian": 0.6, "steps": 0.35, "cycleway": 0.4, "track": 0.1,
         "living_street": 0.5, "residential": 0.5, "service": 0.35, "unclassified": 0.5, "tertiary": 0.7,
         "secondary": 0.8, "primary": 0.85, "trunk": 0.8}
SIDEWALK_PRIOR = 0.7
LIT_T = 0.6
LIT_YES = {"yes", "24/7", "automatic", "limited", "interval", "sunset-sunrise", "dusk-dawn"}
YESISH = {"yes", "designated", "permissive"}
M_PER_DEG = math.pi / 180.0 * 6371008.8

_lock = threading.Lock()
_state: dict = {}             # area_id -> "queued" | "building" | ("failed", until_monotonic)
_queue: "queue.Queue[str]" = queue.Queue()
_worker: threading.Thread | None = None
_last_post = [0.0]
_mirror_failed: dict[str, float] = {}   # 미러 주소 -> 마지막 실패 시각(monotonic)
_ready_cache: dict = {}       # area_id -> bool (파일 확인은 몇 초 동안만 기억)
_index_cache: list = [0.0, []]


def disabled() -> bool:
    return os.environ.get("NCHALO_LOCALWALK_DISABLE", "").strip().lower() not in ("", "0", "false", "no")


def cache_dir() -> Path:
    env = os.environ.get("NCHALO_WALKNET_CACHE") or os.environ.get("NCHALO_WALKNET_CACHE_DIR")
    if env:
        return Path(env)
    db = os.environ.get("NCHALO_DB_PATH", "")
    if db and db != ":memory:":
        return Path(db).resolve().parent / "walknet_cache"
    return data.data_dir() / "walknet_cache"


def path_of(area_id: str) -> Path:
    return cache_dir() / f"walknet_{area_id}.json"


def center_of(area_id: str):
    m = TEMP_RE.match(area_id or "")
    return (int(m.group(1)) / 1000.0, int(m.group(2)) / 1000.0) if m else None


def bbox_of(area_id: str):
    """[남, 북, 서, 동] — 임시 지역 id 의 중심 ±(0.018, 0.023)°."""
    c = center_of(area_id)
    return [round(c[0] - HALF_LAT, 6), round(c[0] + HALF_LAT, 6), round(c[1] - HALF_LNG, 6), round(c[1] + HALF_LNG, 6)] if c else None


def temp_id(lat: float, lng: float) -> str:
    return f"g_{int(round(lat * 1000)):05d}_{int(round(lng * 1000)):06d}"


def ready(area_id: str) -> bool:
    try:
        return path_of(area_id).is_file()
    except OSError:
        return False


def find_ready(la, lb, margin: float = 0.0005):
    """두 점이 모두 안에 들어가는, 이미 만들어진 로컬 보행망의 지역 id(없으면 None). area="auto" 요청이 쓴다."""
    now = time.monotonic()
    with _lock:
        if now - _index_cache[0] > 10.0:
            try:
                ids = [f.name[len("walknet_"):-len(".json")] for f in cache_dir().glob("walknet_g_*.json")]
            except OSError:
                ids = []
            _index_cache[0], _index_cache[1] = now, [(i, bbox_of(i)) for i in ids if bbox_of(i)]
        idx = list(_index_cache[1])
    best = None
    for aid, b in idx:
        if all(b[0] + margin <= p[0] <= b[1] - margin and b[2] + margin <= p[1] <= b[3] - margin for p in (la, lb)):
            c = center_of(aid)
            d = math.hypot(c[0] - (la[0] + lb[0]) / 2, c[1] - (la[1] + lb[1]) / 2)
            if best is None or d < best[0]:
                best = (d, aid)
    return best[1] if best else None


# =========================================================================== 요청(비동기)
def request_build(area_id: str) -> str:
    """필요하면 백그라운드 빌드를 예약한다. 매우 싸다(여러 번 불러도 된다).
    -> 'ready' | 'queued' | 'building' | 'cooldown' | 'disabled' | 'bad'."""
    if disabled():
        return "disabled"
    if bbox_of(area_id) is None:
        return "bad"
    now = time.monotonic()
    with _lock:
        st = _state.get(area_id)
        if isinstance(st, tuple):
            if st[1] > now:
                return "cooldown"
            _state.pop(area_id, None)
            st = None
        if st:
            return st
        hit = _ready_cache.get(area_id)
        if hit is not None and hit[0] > now and hit[1]:
            return "ready"
    if ready(area_id):
        with _lock:
            _ready_cache[area_id] = (now + 5.0, True)
        return "ready"
    global _worker
    with _lock:
        if _state.get(area_id):
            return _state[area_id]
        _state[area_id] = "queued"
        _queue.put(area_id)
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="localwalk", daemon=True)
            _worker.start()
    return "queued"


def status(area_id: str) -> str:
    if ready(area_id):
        return "ready"
    with _lock:
        st = _state.get(area_id)
    return "failed" if isinstance(st, tuple) else (st or "none")


def _work() -> None:
    while True:
        try:
            aid = _queue.get(timeout=30)
        except queue.Empty:
            return
        with _lock:
            _state[aid] = "building"
        try:
            build_now(aid)
            with _lock:
                _state.pop(aid, None)
        except Exception as e:  # noqa: BLE001 - 어떤 실패든 10분 쉬고 외부 라우터·직선 근사로 계속
            log.warning("로컬 보행망 빌드 실패(%s): %s %s", aid, type(e).__name__, str(e)[:120])
            with _lock:
                _state[aid] = ("failed", time.monotonic() + FAIL_COOLDOWN_S)


def reset() -> None:
    """테스트용: 상태·캐시를 비운다."""
    with _lock:
        _state.clear()
        _ready_cache.clear()
        _index_cache[0], _index_cache[1] = 0.0, []
        while not _queue.empty():
            try:
                _queue.get_nowait()
            except queue.Empty:
                break


# =========================================================================== Overpass
def _http_post(endpoint: str, query: str, timeout: float) -> str:
    body = ("data=" + urllib.parse.quote(query, safe="")).encode()
    req = urllib.request.Request(endpoint, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                                                 "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 https 주소
        raw = resp.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Overpass 응답이 너무 큼")
    return raw.decode("utf-8")


def query_ways(bbox) -> str:
    s, n, w, e = bbox
    return f'[out:json][timeout:90];\n(way["highway"~"^({HW_RE})$"]({s},{w},{n},{e}););\nout body;\n>;\nout skel qt;'


def fetch_ways(bbox) -> tuple[list[dict], str | None]:
    """미러를 차례로 한 번씩만 묻는다. -> (elements, osm_base). 전부 실패하면 RuntimeError."""
    q = query_ways(bbox)
    last = "no endpoint"
    now = time.monotonic()
    order = sorted(ENDPOINTS, key=lambda ep: 1 if _mirror_failed.get(ep, -1e9) > now - MIRROR_SKIP_S else 0)  # 최근 실패한 미러는 뒤로
    for k, ep in enumerate(order):
        gap = GAP_S - (time.monotonic() - _last_post[0])
        if gap > 0:
            time.sleep(gap)
        try:
            txt = _http_post(ep, q, TIMEOUT_S)
            doc = json.loads(txt)
        except Exception as e:  # noqa: BLE001
            last = f"{ep.split('/')[2]}: {type(e).__name__} {str(e)[:60]}"
            log.info("Overpass 실패 %s", last)
            _mirror_failed[ep] = time.monotonic()
            continue
        finally:
            _last_post[0] = time.monotonic()
        remark = str((doc or {}).get("remark") or "")
        els = (doc or {}).get("elements") or []
        if ("runtime error" in remark or "timed out" in remark.lower() or "out of memory" in remark) and not els:
            last = f"{ep.split('/')[2]}: {remark[:60]}"
            continue
        if els:
            _mirror_failed.pop(ep, None)
            return els, ((doc.get("osm3s") or {}).get("timestamp_osm_base"))
        last = f"{ep.split('/')[2]}: 빈 응답"
    raise RuntimeError(f"Overpass 모든 서버 실패 ({last})")


# =========================================================================== 그래프
def _usable(tags: dict) -> str | None:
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


def _attr_key(tags: dict, base: str, names: dict) -> tuple:
    side = 1 if (base == "footway" and str(tags.get("footway") or "") in ("sidewalk", "crossing")) else 0
    lit = str(tags.get("lit") or "")
    lit_c = 1 if lit in LIT_YES else (-1 if lit == "no" else 0)
    name = str(tags.get("name") or tags.get("name:ko") or "")
    return (HW_IDX[base], side, lit_c, names.setdefault(name, len(names)))


def _hav_m(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def _line_len(pts) -> float:
    return sum(_hav_m(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _simplify(pts: list, tol_deg: float = 1.5e-5) -> list:
    """Douglas-Peucker(도 단위). 양 끝점은 남긴다."""
    if len(pts) <= 2:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (y1, x1), (y2, x2) = pts[i], pts[j]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        best, bk = -1.0, -1
        for k in range(i + 1, j):
            y, x = pts[k]
            if L2 == 0:
                d = math.hypot(x - x1, y - y1)
            else:
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
                d = math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
            if d > best:
                best, bk = d, k
        if bk >= 0 and best > tol_deg:
            keep[bk] = True
            stack += [(i, bk), (bk, j)]
    return [p for p, k in zip(pts, keep) if k]


def graph_from_osm(area_id: str, bbox, els: list[dict], osm_base: str | None = None) -> dict:
    """Overpass 요소 -> walknet 파일 형식(dict). 쓸 수 있는 길이 없으면 ValueError."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components
    nodes_ll = {e["id"]: (float(e["lat"]), float(e["lon"])) for e in els if e.get("type") == "node"}
    names: dict[str, int] = {"": 0}
    ways = []
    for e in els:
        if e.get("type") != "way":
            continue
        t = e.get("tags") or {}
        base = _usable(t)
        if base is None:
            continue
        run = []
        for r in list(e.get("nodes") or []) + [None]:
            if r is not None and r in nodes_ll:
                run.append(r)
                continue
            if len(run) >= 2:
                ways.append((_attr_key(t, base, names), run))
            run = []
    if not ways:
        raise ValueError("보행 가능한 길이 없습니다")
    use = Counter()
    ends = set()
    for _, refs in ways:
        use.update(refs)
        ends.add(refs[0])
        ends.add(refs[-1])
    junction = ends | {r for r, c in use.items() if c >= 2}
    segs: dict[int, list] = {}
    for key, refs in ways:
        cur = [refs[0]]
        for r in refs[1:]:
            cur.append(r)
            if r in junction:
                if not (len(cur) == 2 and cur[0] == cur[1]):
                    segs[len(segs)] = [cur[0], cur[-1], cur, key]
                cur = [r]
    inc: dict[int, list] = defaultdict(list)
    for sid, (u, v, _, _) in segs.items():
        inc[u].append(sid)
        inc[v].append(sid)
    for v in list(inc.keys()):                       # 같은 속성의 차수 2 꼭짓점은 잇는다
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
    vids = sorted({x for s in segs.values() for x in (s[0], s[1])})
    vix = {v: i for i, v in enumerate(vids)}
    rows = [vix[s[0]] for s in segs.values()]
    cols = [vix[s[1]] for s in segs.values()]
    G = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(vids), len(vids)))
    ncomp, lab = connected_components(G, directed=False)
    seg_len = {sid: _line_len([nodes_ll[r] for r in s[2]]) for sid, s in segs.items()}
    comp = Counter()
    for sid, s in segs.items():
        comp[lab[vix[s[0]]]] += seg_len[sid]
    main, main_len = comp.most_common(1)[0]
    keep = [sid for sid, s in segs.items() if lab[vix[s[0]]] == main]
    node_ids = sorted({x for sid in keep for x in (segs[sid][0], segs[sid][1])})
    nix = {v: i for i, v in enumerate(node_ids)}
    nodes = [[round(nodes_ll[v][0], 6), round(nodes_ll[v][1], 6)] for v in node_ids]
    E = {"u": [], "v": [], "len": [], "kind": [], "hw": [], "lit": [], "safe": [], "park": [], "river": [],
         "name": [], "geom": []}
    for sid in keep:
        u, v, chain, key = segs[sid]
        pts = [nodes_ll[r] for r in chain]
        hw_i, side, lit_c, name_i = key
        h = HW[hw_i]
        E["u"].append(nix[u])
        E["v"].append(nix[v])
        E["len"].append(round(seg_len[sid], 1))
        E["hw"].append(hw_i)
        E["name"].append(name_i)
        b = max(PRIOR[h], SIDEWALK_PRIOR if side else 0.0)
        b = max(b, 0.9) if lit_c == 1 else (min(b, 0.15) if lit_c == -1 else b)
        E["lit"].append(1.0 if b >= LIT_T else 0.0)
        E["safe"].append(0)
        E["park"].append(0)
        E["river"].append(0)
        E["kind"].append(0 if h in PED else 2)
        inner = _simplify(pts)[1:-1] if len(pts) > 2 else []
        g, plat, plng = [], round(pts[0][0] * 1e6), round(pts[0][1] * 1e6)
        for la, ln in inner:
            ila, iln = round(la * 1e6), round(ln * 1e6)
            g += [ila - plat, iln - plng]
            plat, plng = ila, iln
        E["geom"].append(g)
    used = sorted(set(E["name"]) | {0})
    remap = {o: i for i, o in enumerate(used)}
    inv = {i: n for n, i in names.items()}
    E["name"] = [remap[o] for o in E["name"]]
    L = np.asarray(E["len"])
    return {
        "area": area_id, "version": 1, "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "bbox": list(bbox),
        "osm_base": osm_base, "attribution": "© OpenStreetMap contributors (ODbL)", "lit_threshold": LIT_T,
        "hw": HW, "kinds": ["footway", "park", "road"], "names": [inv[o] for o in used],
        "nodes": nodes, "edges": E,
        "stats": {"nodes": len(nodes), "edges": len(E["u"]), "km": round(float(L.sum()) / 1000, 1),
                  "components_dropped": int(ncomp - 1), "main_component_share": round(main_len / sum(comp.values()), 4),
                  "lit_model": "도로 등급 기본값 + OSM lit 태그(가로등 자료 없음)", "source": "localwalk"},
    }


def build_now(area_id: str, bbox=None) -> Path:
    """동기 빌드(Overpass 한 번 → 파일). 이미 있으면 그대로. 실패하면 예외."""
    bbox = bbox or bbox_of(area_id)
    if bbox is None:
        raise ValueError(f"임시 지역 id 가 아닙니다: {area_id}")
    out = path_of(area_id)
    if out.is_file():
        return out
    t0 = time.monotonic()
    els, base = fetch_ways(bbox)
    obj = graph_from_osm(area_id, bbox, els, base)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    with _lock:
        _ready_cache[area_id] = (time.monotonic() + 5.0, True)
        _index_cache[0] = 0.0
    log.info("로컬 보행망 빌드 %s: %s (%.1f초)", area_id, obj["stats"], time.monotonic() - t0)
    return out


# =========================================================================== CLI
def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - 우리 서버 주소
        return json.loads(r.read().decode("utf-8"))


def venues_from_server(base: str, today_only: bool = True) -> list[tuple[str, str]]:
    """서버의 /api/external/events 에서 핵심 지역 밖 공연장의 (임시 지역 id, 이름). 오늘 밤(KST 날짜) 공연만(기본)."""
    doc = _fetch_json(base.rstrip("/") + "/api/external/events")
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    seen, out = set(), []
    for e in doc.get("events") or []:
        if e.get("area") != "auto" or not isinstance(e.get("lat"), (int, float)) or not isinstance(e.get("lng"), (int, float)):
            continue
        if today_only and str(e.get("start") or "")[:10] != today and str(e.get("end") or "")[:10] != today:
            continue
        aid = temp_id(e["lat"], e["lng"])
        if aid not in seen:
            seen.add(aid)
            out.append((aid, str(e.get("venue_name") or e.get("title") or "")))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="임시 지역 보행망(OSM)을 미리 받아 둔다. 지역당 Overpass 질의 1개.")
    ap.add_argument("--latlng", action="append", default=[], help="위도,경도 (여러 번 가능)")
    ap.add_argument("--events", metavar="URL", help="서버 주소(예: http://127.0.0.1:8765)의 오늘 밤 공연장(3개 핵심 지역 밖)")
    ap.add_argument("--all-dates", action="store_true", help="--events 에서 오늘이 아닌 공연도 포함")
    ap.add_argument("--max", type=int, default=30, help="한 번에 받을 최대 지역 수")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    os.environ.pop("NCHALO_LOCALWALK_DISABLE", None)
    jobs: list[tuple[str, str]] = []
    for s in a.latlng:
        la, ln = (float(x) for x in s.split(","))
        jobs.append((temp_id(la, ln), s))
    if a.events:
        jobs += venues_from_server(a.events, today_only=not a.all_dates)
    jobs = list(dict.fromkeys(jobs))[: a.max]
    print(f"캐시 폴더: {cache_dir()}")
    bad = 0
    for aid, label in jobs:
        if ready(aid):
            print(f"  있음  {aid} {label}")
            continue
        try:
            t = time.monotonic()
            p = build_now(aid)
            print(f"  받음  {aid} {label}  {p.stat().st_size / 1e6:.1f}MB  {time.monotonic() - t:.0f}초", flush=True)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"  실패  {aid} {label}  {type(e).__name__}: {str(e)[:100]}", flush=True)
    print(f"끝: {len(jobs)}곳 중 실패 {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
