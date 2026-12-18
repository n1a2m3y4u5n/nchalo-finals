"""data/venue_exits.json 만들기: 공연장 실제 출구 위치·이름 (#348).

출처
- OpenStreetMap(Overpass): 공연장 건물·경기장 윤곽(way/relation, out geom)과 그 둘레의 barrier=gate, entrance=* 점.
  이름(name)이 달린 점은 그 이름을 그대로 쓴다(예: 잠실야구장 '1-1gate중앙문' → '1-1 게이트 (중앙문)').
- 공연장 공식 안내: 서울월드컵경기장 서문·남문(서울시설공단 찾아오시는 길), 고척스카이돔 구일역 쪽 2층 외야 출입구
  (서울시 내 손안에 서울 2016 기사) 처럼 이름은 알지만 OSM 에 점이 없는 출구는 건물 윤곽의 그 방향 끝에 둔다(approx).
- 이름을 모르는 출구는 지어내지 않는다. 윤곽의 방향 끝에 '북쪽 출입구'처럼 방향 이름으로 두고 approx=true.

실행: python -m pipeline.build_venue_exits [--raw <Overpass 응답을 저장한 폴더>]
  --raw 가 없으면 Overpass 에 직접 묻는다(네트워크 필요). 서버·엔진은 결과 JSON 만 읽는다.
© OpenStreetMap contributors (ODbL)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "venue_exits.json"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
OSM = "OpenStreetMap(© OpenStreetMap contributors, ODbL)"

DIRS = {"N": (0, "북쪽 출입구", "북"), "NE": (45, "북동쪽 출입구", "북동"), "E": (90, "동쪽 출입구", "동"),
        "SE": (135, "남동쪽 출입구", "남동"), "S": (180, "남쪽 출입구", "남"), "SW": (225, "남서쪽 출입구", "남서"),
        "W": (270, "서쪽 출입구", "서"), "NW": (315, "북서쪽 출입구", "북서")}

# 공연장 정의. outline = 윤곽 OSM 요소, gates = 이름이 달린 OSM 점(노드 id → 표시 이름·짧은 이름),
# official = 공식 안내에 이름이 있는 출구(윤곽의 bearing 방향 끝), dirs = 이름 모르는 출구를 둘 방향.
VENUES = [
    {"id": "kspo_dome", "name": "KSPO DOME (올림픽공원 체조경기장)", "aliases": ["KSPO DOME", "KSPO돔", "체조경기장"],
     "outline": ("way", 75956855), "dirs": ["N", "E", "S", "W"], "match_m": 250},
    {"id": "olympic_hall", "name": "올림픽홀", "aliases": ["올림픽홀", "뮤즈라이브"],
     "outline": ("way", 75956846), "dirs": ["N", "E", "S", "W"], "match_m": 150},
    {"id": "handball", "name": "SK올림픽핸드볼경기장", "aliases": ["핸드볼경기장", "SK핸드볼"],
     "outline": ("way", 75956853), "dirs": ["N", "E", "S", "W"], "match_m": 150},
    {"id": "jamsil_main", "name": "잠실 올림픽주경기장", "aliases": ["주경기장", "잠실종합운동장 주경기장"],
     "outline": ("relation", 6114540), "match_m": 250,
     "gates": {3975338447: ("북직문", "북직문"), 3975338448: ("남직문", "남직문")},
     "dirs": ["E", "W"]},
    {"id": "jamsil_baseball", "name": "잠실야구장", "aliases": ["잠실야구장", "잠실 야구장"],
     "outline": ("relation", 6114542), "match_m": 200,
     "gates": {3975214611: ("1-1 게이트 (중앙문)", "1-1"), 3975214597: ("1-2 게이트", "1-2"),
               3975214598: ("1-3 게이트 (외야 3루)", "1-3"), 3975214602: ("1-4 게이트 (외야 1루)", "1-4"),
               3975214604: ("1-5 게이트", "1-5"), 2635350073: ("2-1 게이트 (3루)", "2-1"),
               3975214608: ("2-3 게이트 (1루)", "2-3")}},
    {"id": "jamsil_indoor", "name": "잠실실내체육관", "aliases": ["잠실실내체육관", "실내체육관", "잠실체육관"],
     "outline": ("way", 76296795), "dirs": ["N", "E", "S", "W"], "match_m": 150},
    {"id": "jamsil_student", "name": "잠실학생체육관", "aliases": ["학생체육관"],
     "outline": ("way", 76296786), "dirs": ["N", "E", "S", "W"], "match_m": 120},
    {"id": "gocheok", "name": "고척스카이돔", "aliases": ["고척스카이돔", "고척돔"],
     "outline": ("way", 258637347), "match_m": 300,
     "official": [{"name": "2층 외야 출입구 (구일역 방면)", "short": "외야", "toward": (37.496756, 126.870793),
                   "source": "서울시 내 손안에 서울 '구일역서 고척돔까지 3분…새 출구 개통'(mediahub.seoul.go.kr/archives/968503)"}],
     "dirs": ["N", "W", "S"]},
    {"id": "worldcup", "name": "서울월드컵경기장", "aliases": ["월드컵경기장"],
     "outline": ("way", 168102974), "match_m": 350,
     "official": [{"name": "서문", "short": "서문", "bearing": 270,
                   "source": "서울시설공단 서울월드컵경기장 찾아오시는 길(sisul.or.kr/open_content/worldcup/introduce/location.jsp)"},
                  {"name": "남문", "short": "남문", "bearing": 180,
                   "source": "서울시설공단 서울월드컵경기장 찾아오시는 길(sisul.or.kr/open_content/worldcup/introduce/location.jsp)"}],
     "dirs": ["N", "E"]},
    # entrance 점 3389084156 은 대극장이 아니라 세종이야기(way 380883714, 동쪽 130m 광장 밑) 출입구라서 쓰지 않는다(#376).
    {"id": "sejong", "name": "세종문화회관 대극장", "aliases": ["세종대극장", "세종문화회관"],
     "outline": ("way", 223158436), "match_m": 200, "dirs": ["N", "E", "S"]},
    {"id": "sac", "name": "예술의전당 음악당 (콘서트홀)", "aliases": ["예술의전당"],
     "outline": ("way", 303947127), "match_m": 350, "dirs": ["N", "E", "S", "W"]},
    {"id": "bluesquare", "name": "블루스퀘어", "aliases": ["블루스퀘어", "BLUESQUARE"],
     "outline": ("way", 474385279), "dirs": ["N", "E", "S", "W"], "match_m": 150},
    {"id": "jangchung", "name": "장충체육관", "aliases": ["장충체육관"],
     "outline": ("way", 261343879), "dirs": ["N", "E", "S", "W"], "match_m": 150},
]

SEARCH = {  # outline 을 이름으로 찾는 곳: (중심, 반경 m)
    "실내체육관": (37.5160, 127.0750, 600),
}


def overpass(q: str) -> dict:
    for _ in range(5):
        for url in OVERPASS:
            try:
                req = urllib.request.Request(url + "?" + urllib.parse.urlencode({"data": q}),
                                             headers={"User-Agent": "nchalo-hackathon/1.0"})
                return json.load(urllib.request.urlopen(req, timeout=90))
            except Exception as e:  # noqa: BLE001
                print("overpass:", url, e, file=sys.stderr)
                time.sleep(4)
    raise RuntimeError("Overpass 응답 없음")


def ring(el: dict) -> list[tuple[float, float]]:
    """way/relation(out geom) → 바깥 윤곽 점들."""
    if el["type"] == "way":
        return [(p["lat"], p["lon"]) for p in el.get("geometry", [])]
    pts = []
    for m in el.get("members", []):
        if m.get("role") in ("outer", "") and m.get("geometry"):
            pts += [(p["lat"], p["lon"]) for p in m["geometry"]]
    return pts


def centroid(pts):
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _xy(c, p):
    """c 기준 (동쪽 m, 북쪽 m)."""
    k = 111320.0
    return (p[1] - c[1]) * k * math.cos(math.radians(c[0])), (p[0] - c[0]) * k


def area_centroid(pts):
    """닫힌 윤곽의 면적 무게중심. 꼭짓점 평균(centroid)은 점이 몰린 쪽(건물의 튀어나온 부분 등)으로 쏠려
    중심이 건물 가장자리에 놓이고 출구가 엉뚱한 곳에 잡힌다(블루스퀘어 #376). 면적이 0이면 꼭짓점 평균."""
    o = pts[0]
    xy = [_xy(o, p) for p in pts]
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(xy, xy[1:] + xy[:1]):
        w = x0 * y1 - x1 * y0
        a += w
        cx += (x0 + x1) * w
        cy += (y0 + y1) * w
    if abs(a) < 1e-6:
        return centroid(pts)
    cx, cy = cx / (3 * a), cy / (3 * a)
    k = 111320.0
    return o[0] + cy / k, o[1] + cx / (k * math.cos(math.radians(o[0])))


def ray_edge(pts, c, deg: float):
    """중심 c 에서 deg 방향으로 쏜 반직선이 닫힌 윤곽과 마지막으로 만나는 점(건물 그 방향의 바깥 끝). 못 만나면 None."""
    dx, dy = math.sin(math.radians(deg)), math.cos(math.radians(deg))
    xy = [_xy(c, p) for p in pts]
    best = None
    for (x0, y0), (x1, y1) in zip(xy, xy[1:] + xy[:1]):
        ex, ey = x1 - x0, y1 - y0
        den = dx * ey - dy * ex
        if abs(den) < 1e-9:
            continue
        t = (x0 * ey - y0 * ex) / den          # 반직선 위 거리(m)
        u = (x0 * dy - y0 * dx) / den          # 선분 위 위치 0..1
        if t > 0 and -1e-9 <= u <= 1 + 1e-9 and (best is None or t > best):
            best = t
    if best is None:
        return None
    k = 111320.0
    return c[0] + dy * best / k, c[1] + dx * best / (k * math.cos(math.radians(c[0])))


def bearing(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    return (math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                    math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) + 360) % 360


def dist_m(a, b) -> float:
    k = 111320.0
    return math.hypot((a[0] - b[0]) * k, (a[1] - b[1]) * k * math.cos(math.radians(a[0])))


def edge_point(pts, c, deg: float, closed: bool = False):
    """건물 윤곽의 deg 방향 끝. 닫힌 윤곽(way)은 중심에서 쏜 반직선이 윤곽과 만나는 점, 여러 조각을 이은 관계(relation)는
    윤곽 점 중 중심에서 본 방향이 deg 에 가장 가깝고(±25°) 가장 먼 점."""
    if closed:
        hit = ray_edge(pts, c, deg)
        if hit:
            return hit
    def diff(p):
        return abs((bearing(c, p) - deg + 180) % 360 - 180)
    near = [p for p in pts if diff(p) <= 25] or sorted(pts, key=diff)[:3]
    return max(near, key=lambda p: dist_m(c, p))


def dir_name(deg: float) -> tuple[str, str]:
    key = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int(((deg % 360) + 22.5) // 45) % 8]
    return DIRS[key][1], DIRS[key][2]


def build(raw: dict[int | str, dict], nodes: dict[int, dict]) -> dict:
    out = []
    for v in VENUES:
        el = raw.get(v["id"])
        if not el:
            print("윤곽 없음, 건너뜀:", v["id"], file=sys.stderr)
            continue
        pts = ring(el)
        closed = el["type"] == "way" and len(pts) > 3
        c = area_centroid(pts) if closed else centroid(pts)
        exits, used_dirs, srcs = [], set(), {f"OSM {el['type']} {el['id']} 윤곽"}

        def add(name, short, p, source, approx, osm=None):
            exits.append({"id": f"{v['id']}-{len(exits) + 1}", "name": name, "short": short,
                          "lat": round(p[0], 6), "lng": round(p[1], 6), "source": source, "approx": approx,
                          **({"osm": osm} if osm else {})})
            used_dirs.add(dir_name(bearing(c, p))[0])

        for nid, (name, short) in (v.get("gates") or {}).items():
            n = nodes.get(nid)
            if n:
                add(name, short, (n["lat"], n["lon"]), f"OSM node {nid} (name={n.get('tags', {}).get('name')})", False, f"node/{nid}")
                srcs.add("OSM 출입문(barrier=gate) 이름")
        for nid in v.get("entrances") or []:
            n = nodes.get(nid)
            if n:
                nm, sh = dir_name(bearing(c, (n["lat"], n["lon"])))
                add(nm, sh, (n["lat"], n["lon"]), f"OSM node {nid} (entrance={n.get('tags', {}).get('entrance')})", False, f"node/{nid}")
                srcs.add("OSM entrance 점(이름 없음 → 방향 이름)")
        for o in v.get("official") or []:
            deg = o["bearing"] if "bearing" in o else bearing(c, o["toward"])
            add(o["name"], o["short"], edge_point(pts, c, deg, closed), o["source"], True)
            srcs.add("공식 안내(이름) + OSM 윤곽(위치 근사)")
        for d in v.get("dirs") or []:
            deg, nm, sh = DIRS[d]
            if nm in used_dirs:
                continue
            add(nm, sh, edge_point(pts, c, deg, closed), f"OSM {el['type']} {el['id']} 윤곽의 {nm[:-4]} 끝(위치 근사, 실제 출구 번호 모름)", True)
        out.append({"id": v["id"], "name": v["name"], "aliases": v["aliases"],
                    "lat": round(c[0], 6), "lng": round(c[1], 6), "match_m": v.get("match_m", 300),
                    "osm": f"{el['type']}/{el['id']}", "source": " · ".join(sorted(srcs)), "exits": exits})
    return {"_meta": {"built_by": "pipeline/build_venue_exits.py", "issue": 348,
                      "attribution": "© OpenStreetMap contributors (ODbL)",
                      "rule": "이름은 OSM name 또는 공식 안내에 있는 것만 쓴다. 모르면 방향 이름(북쪽 출입구 등), approx=true 는 위치가 "
                              "건물 윤곽의 그 방향 끝이라는 뜻이다. 목록에 없는 공연장은 엔진이 가상 구역 출구를 쓴다."},
            "venues": out}


def fetch(raw_dir: Path | None) -> tuple[dict, dict]:
    ids = {v["id"]: v["outline"] for v in VENUES}
    if raw_dir:
        docs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(raw_dir.glob("*.json"))]
    else:
        ways = ",".join(str(o[1]) for o in ids.values() if isinstance(o, tuple) and o[0] == "way")
        rels = ",".join(str(o[1]) for o in ids.values() if isinstance(o, tuple) and o[0] == "relation")
        node_ids = [n for v in VENUES for n in list((v.get("gates") or {}).keys()) + (v.get("entrances") or [])]
        q = f"[out:json][timeout:60];(way(id:{ways});relation(id:{rels});node(id:{','.join(map(str, node_ids))}););out geom;"
        docs = [overpass(q)]
        s = "".join(f'nwr(around:{r},{la},{ln})["name"~"{k}"]["building"];' for k, (la, ln, r) in SEARCH.items())
        docs.append(overpass(f"[out:json][timeout:60];({s});out geom;"))
    els = [e for d in docs for e in d.get("elements", [])]
    nodes = {e["id"]: e for e in els if e["type"] == "node"}
    by: dict = {}
    for e in els:   # 같은 요소가 여러 응답에 있으면 윤곽(geometry·members)이 있는 쪽
        if e["type"] != "node" and ((e["type"], e["id"]) not in by or e.get("geometry") or e.get("members")):
            by[(e["type"], e["id"])] = e
    raw = {}
    for vid, o in ids.items():
        if isinstance(o, tuple):
            raw[vid] = by.get(o)
        else:
            key = o.split(":", 1)[1]
            cands = [e for e in by.values() if key in str(e.get("tags", {}).get("name", "")) and e.get("tags", {}).get("building")]
            la, ln, _ = SEARCH[key]
            raw[vid] = min(cands, key=lambda e: dist_m((la, ln), centroid(ring(e)) if ring(e) else (0, 0)), default=None)
    return raw, nodes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=None, help="Overpass 응답(geom_*.json)을 저장한 폴더")
    a = ap.parse_args()
    raw, nodes = fetch(a.raw)
    doc = build(raw, nodes)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT}: 공연장 {len(doc['venues'])}곳, 출구 {sum(len(v['exits']) for v in doc['venues'])}개")


if __name__ == "__main__":
    main()
