"""서울 수도권 지하철 선로 기하(data/subway_lines.json)를 OpenStreetMap Overpass API로 한 번 생성한다.

출처: OpenStreetMap (ODbL 1.0, © OpenStreetMap contributors)
- Overpass에 route=subway, route=light_rail(및 수도권 전철 route=train) 관계를 딱 한 번 질의한다.
- --raw <파일>을 주면 저장해 둔 Overpass 응답 JSON을 로컬에서 다시 처리한다(추가 네트워크 호출 없음).
- 노선마다 본선과 지선을 대표하는 관계만 골라 way를 연결하고 Douglas-Peucker(8m)로 단순화해 2MB 이하로 저장한다.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
BBOX = (37.15, 126.55, 37.80, 127.35)
QUERY = f"""[out:json][timeout:120];
(
  relation["type"="route"]["route"~"^(subway|light_rail)$"]{BBOX};
  relation["type"="route"]["route"="train"]["name"~"1호선|경의|중앙|분당|수인|공항철도|경춘|서해|GTX",i]{BBOX};
);
out geom;"""

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "subway_lines.json"
KST = timezone(timedelta(hours=9))
M_PER_DEG = math.pi / 180.0 * 6371008.8
TOL_M = 4.0
ROUND = 5
STITCH_MAX_M = 200.0
MIN_CHAIN_M = 300.0
NOVEL_DIST_M = 300.0
NOVEL_MIN_KM = 1.0


def dist_m(a: list[float], b: list[float]) -> float:
    k = math.cos(math.radians((a[0] + b[0]) * 0.5))
    return math.hypot((a[0] - b[0]) * M_PER_DEG, (a[1] - b[1]) * M_PER_DEG * k)


def line_len_m(pts: list[list[float]]) -> float:
    return sum(dist_m(a, b) for a, b in zip(pts, pts[1:]))


def simplify(pts: list[list[float]], tol_m: float = TOL_M) -> list[list[float]]:
    clean: list[list[float]] = []
    for p in pts:
        q = [round(float(p[0]), ROUND), round(float(p[1]), ROUND)]
        if not clean or clean[-1] != q:
            clean.append(q)
    if len(clean) <= 2:
        return clean
    lat0 = math.radians(sum(p[0] for p in clean) / len(clean))
    cos0 = math.cos(lat0)
    xy = [(p[1] * M_PER_DEG * cos0, p[0] * M_PER_DEG) for p in clean]
    keep = [False] * len(clean)
    keep[0] = keep[-1] = True
    stack = [(0, len(clean) - 1)]
    while stack:
        i, j = stack.pop()
        x1, y1 = xy[i]
        x2, y2 = xy[j]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        far, at = -1.0, -1
        for k in range(i + 1, j):
            x, y = xy[k]
            if l2 == 0.0:
                d = math.hypot(x - x1, y - y1)
            else:
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / l2))
                d = math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
            if d > far:
                far, at = d, k
        if at >= 0 and far > tol_m:
            keep[at] = True
            stack.append((i, at))
            stack.append((at, j))
    return [p for p, k in zip(clean, keep) if k]


def canonical_line(tags: dict) -> str | None:
    """OSM relation tags → 앱에서 쓰는 표준 노선 이름. 역 이름(콜론 뒤)에 속지 않게 노선명(앞부분)과 ref만 본다."""
    full = str(tags.get("name") or "")
    prefix = full.split(":", 1)[0].strip()
    ref = str(tags.get("ref") or "").strip()
    if "성수지선" in prefix:
        return "2호선(성수지선)"
    if "신정지선" in prefix:
        return "2호선(신정지선)"
    if ref == "인천1" or ("인천" in prefix and "1호선" in prefix):
        return "인천1호선"
    if ref == "I2" or ("인천" in prefix and "2호선" in prefix):
        return "인천2호선"
    m = re.match(r"^([1-9])$", ref)
    if m:
        return f"{m.group(1)}호선"
    if "신분당" in ref or "신분당" in prefix:
        return "신분당선"
    if "수인" in ref or "분당" in ref or "수인" in prefix or "분당" in prefix:
        return "수인분당선"
    if "경의" in ref or "경의" in prefix or "중앙선" in prefix:
        return "경의중앙선"
    if ref.upper() == "AREX" or "공항철도" in ref or "공항철도" in prefix:
        return "공항철도"
    if "경춘" in ref or "경춘" in prefix:
        return "경춘선"
    if ref == "W" or "우이신설" in prefix:
        return "우이신설선"
    if ref.lower() == "silim" or "신림" in prefix:
        return "신림선"
    if "서해" in ref or "서해" in prefix:
        return "서해선"
    if "김포" in ref or "김포" in prefix:
        return "김포골드라인"
    if ref == "U" or "의정부경전철" in prefix:
        return "의정부경전철"
    if "용인" in ref or "용인" in prefix or "에버라인" in prefix:
        return "용인에버라인"
    if "GTX-A" in ref.upper() or "광역급행철도 A" in prefix or "GTX-A" in prefix.upper():
        return "GTX-A"
    m = re.search(r"([1-9])호선", prefix)
    if m:
        return f"{m.group(1)}호선"
    return None


def stitch_ways(rel: dict) -> list[list[list[float]]]:
    """관계 안의 선로 way들을 끝점 기준으로 이어 연속된 polyline 목록으로 만든다."""
    segs: list[list[list[float]]] = []
    for m in rel.get("members") or []:
        if m.get("type") != "way":
            continue
        role = str(m.get("role") or "").lower()
        if "platform" in role or "stop" in role:
            continue
        geom = m.get("geometry") or []
        pts = [[float(g["lat"]), float(g["lon"])] for g in geom if "lat" in g and "lon" in g]
        if len(pts) >= 2:
            segs.append(pts)
    if not segs:
        return []

    chains: list[list[list[float]]] = []
    cur = list(segs[0])
    for idx, seg in enumerate(segs[1:], 1):
        # 첫 번째 연결에서 cur 방향을 맞춘다
        if len(chains) == 0 and idx == 1:
            d_end = min(dist_m(cur[-1], seg[0]), dist_m(cur[-1], seg[-1]))
            d_start = min(dist_m(cur[0], seg[0]), dist_m(cur[0], seg[-1]))
            if d_start < d_end and d_start <= STITCH_MAX_M:
                cur.reverse()
        d0 = dist_m(cur[-1], seg[0])
        d1 = dist_m(cur[-1], seg[-1])
        if min(d0, d1) <= STITCH_MAX_M:
            add = seg if d0 <= d1 else list(reversed(seg))
            if dist_m(cur[-1], add[0]) < 1.0:
                add = add[1:]
            cur.extend(add)
        else:
            chains.append(cur)
            cur = list(seg)
    chains.append(cur)

    # 떨어진 조각끼리 끝점이 닿으면 한 번 더 합친다
    merged = True
    while merged and len(chains) > 1:
        merged = False
        for i in range(len(chains)):
            for j in range(i + 1, len(chains)):
                a, b = chains[i], chains[j]
                pairs = [
                    (dist_m(a[-1], b[0]), "ee", False, False),
                    (dist_m(a[-1], b[-1]), "ee", False, True),
                    (dist_m(a[0], b[-1]), "ss", False, False),
                    (dist_m(a[0], b[0]), "ss", True, False),
                ]
                best = min(pairs, key=lambda x: x[0])
                if best[0] <= STITCH_MAX_M:
                    _, kind, rev_a, rev_b = best
                    if kind == "ee":
                        bb = list(reversed(b)) if rev_b else b
                        chains[i] = a + (bb[1:] if dist_m(a[-1], bb[0]) < 1.0 else bb)
                    else:
                        aa = list(reversed(a)) if rev_a else a
                        chains[i] = b + (aa[1:] if dist_m(b[-1], aa[0]) < 1.0 else aa)
                    chains.pop(j)
                    merged = True
                    break
            if merged:
                break

    out = [simplify(c) for c in chains if line_len_m(c) >= MIN_CHAIN_M]
    return [c for c in out if len(c) >= 2]


def _grid_cells(pts: list[list[float]], step: float = 0.004) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(math.ceil(dist_m(a, b) / 200.0)))
        for k in range(n + 1):
            t = k / n
            lat = a[0] + (b[0] - a[0]) * t
            lng = a[1] + (b[1] - a[1]) * t
            cells.add((int(round(lat / step)), int(round(lng / step))))
    return cells


def _novel_km(chains: list[list[list[float]]], covered: set[tuple[int, int]], step: float = 0.004) -> float:
    """이미 채워진 격자에서 300m 이상 떨어진 새 선로 길이(km)."""
    novel_m = 0.0
    for ch in chains:
        for a, b in zip(ch, ch[1:]):
            mid = [(a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5]
            cx, cy = int(round(mid[0] / step)), int(round(mid[1] / step))
            hit = any((cx + dx, cy + dy) in covered for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            if not hit:
                novel_m += dist_m(a, b)
    return novel_m / 1000.0


def build(doc: dict) -> dict:
    by_line: dict[str, list[tuple[float, int, str, list[list[list[float]]]]]] = defaultdict(list)
    for rel in doc.get("elements") or []:
        tags = rel.get("tags") or {}
        ln = canonical_line(tags)
        if not ln:
            continue
        chains = stitch_ways(rel)
        if not chains:
            continue
        total_km = sum(line_len_m(c) for c in chains) / 1000.0
        # 급행보다 일반열차를, 조각이 적고 긴 관계를 우선한다
        is_express = 1 if "급행" in str(tags.get("name") or "") or "직통" in str(tags.get("name") or "") else 0
        by_line[ln].append((total_km, -is_express, -len(chains), str(tags.get("name") or ""), chains))

    lines_out: dict[str, list[list[list[float]]]] = {}
    stats: dict[str, dict] = {}
    for ln in sorted(by_line):
        cands = sorted(by_line[ln], key=lambda x: (x[1], x[0], x[2]), reverse=True)
        # 일반열차 우선, 단 가장 긴 관계가 일반열차의 1.2배 넘으면 긴 쪽을 먼저
        max_km = max(x[0] for x in cands)
        cands.sort(key=lambda x: (0 if (x[1] == 0 or x[0] >= max_km * 0.99) else 1, -x[0], -x[2]))
        covered: set[tuple[int, int]] = set()
        kept: list[list[list[float]]] = []
        rel_names: list[str] = []
        for total_km, _, _, rname, chains in cands:
            if not kept or _novel_km(chains, covered) >= NOVEL_MIN_KM:
                kept.extend(chains)
                rel_names.append(rname)
                for ch in chains:
                    covered.update(_grid_cells(ch))
        # 같은 노선 안에 중복된 짧은 조각을 빼고 긴 순서대로 둔다
        kept.sort(key=line_len_m, reverse=True)
        lines_out[ln] = kept
        stats[ln] = {
            "tracks": len(kept),
            "points": sum(len(c) for c in kept),
            "km": round(sum(line_len_m(c) for c in kept) / 1000.0, 1),
            "relations": rel_names,
        }

    return {
        "meta": {
            "source": "OpenStreetMap (Overpass API)",
            "license": "ODbL 1.0",
            "attribution": "© OpenStreetMap contributors (ODbL)",
            "url": "https://www.openstreetmap.org/copyright",
            "osm_base": (doc.get("osm3s") or {}).get("timestamp_osm_base"),
            "built_at": datetime.now(KST).isoformat(timespec="seconds"),
            "tol_m": TOL_M,
        },
        "lines": lines_out,
        "stats": stats,
    }


def fetch_overpass(save_raw: Path | None = None) -> dict:
    """Overpass API에 질의를 딱 한 번 보낸다."""
    body = urllib.parse.urlencode({"data": QUERY}).encode("utf-8")
    req = urllib.request.Request(
        OVERPASS_URL,
        data=body,
        headers={"User-Agent": "nchalo-subway-lines-builder/1.0 (+https://nchalo.com)"},
    )
    with urllib.request.urlopen(req, timeout=150) as resp:
        raw = resp.read()
    if save_raw is not None:
        save_raw.parent.mkdir(parents=True, exist_ok=True)
        save_raw.write_bytes(raw)
    return json.loads(raw.decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Build data/subway_lines.json from OSM Overpass")
    ap.add_argument("--raw", type=Path, help="Use cached Overpass JSON instead of querying network")
    ap.add_argument("--save-raw", type=Path, help="Save raw Overpass JSON to this path")
    ap.add_argument("--out", type=Path, default=OUT_PATH, help="Output JSON path")
    ap.add_argument("--fetch-only", action="store_true", help="Only fetch and summarize relations")
    args = ap.parse_args()

    if args.raw and args.raw.exists():
        doc = json.loads(args.raw.read_text(encoding="utf-8"))
    else:
        doc = fetch_overpass(args.save_raw)

    if args.fetch_only:
        els = doc.get("elements") or []
        print(f"Relations: {len(els)}, osm_base: {(doc.get('osm3s') or {}).get('timestamp_osm_base')}")
        return

    out_doc = build(doc)
    # stats는 요약 출력에만 쓰고 최종 JSON은 가볍게 meta + lines만 저장한다
    stats = out_doc.pop("stats")
    encoded = json.dumps(out_doc, ensure_ascii=False, separators=(",", ":"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(encoded, encoding="utf-8")
    size_kb = args.out.stat().st_size / 1024.0
    print(f"Wrote {args.out} ({size_kb:.1f} KB, {len(out_doc['lines'])} lines)")
    for ln, st in stats.items():
        print(f"  {ln:14s} | tracks={st['tracks']:2d} | pts={st['points']:4d} | km={st['km']:6.1f} | rels={st['relations']}")


if __name__ == "__main__":
    main()
