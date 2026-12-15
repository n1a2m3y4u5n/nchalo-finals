"""pois.json: operating restaurants / bars / cafes / dessert shops inside the target areas.

Inputs: raw/OA-16094/sheet.csv (일반음식점 인허가, 영업/정상 only) and raw/OA-16095/sheet.csv (휴게음식점).
Coordinates: 좌표정보(X/Y) are EPSG:5174 (Korean 1985 Modified Central Belt, LOCALDATA standard);
verified against known addresses (롯데월드타워 올림픽로 300, 서울시청 세종대로 110: <=100 m).
Max 1,500 per area: POIs inside an alleys.json 상권 polygon first (골목상권 wins when polygons
overlap), then the rest; within a class, round-robin across (alley, kind) buckets so every alley
keeps some POIs and bars/cafes are not crowded out by restaurants.
Also writes pipeline/work/address_points.json (road/jibun address -> coordinate) used to geocode bins.
Run: python -P app/pipeline/build_pois.py
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
import pandas as pd
from shapely.geometry import Point, Polygon
from shapely.strtree import STRtree

WORK = PIPE / "work"
WORK.mkdir(exist_ok=True)
MAX_PER_AREA = 1500

KIND_16094 = {
    "호프/통닭": "bar", "정종/대포집/소주방": "bar", "감성주점": "bar", "라이브카페": "bar",
    "까페": "cafe", "전통찻집": "cafe", "커피숍": "cafe",
    "출장조리": None, "이동조리": None, "푸드트럭": None, "키즈카페": None,
}
KIND_16095 = {
    "커피숍": "cafe", "다방": "cafe", "전통찻집": "cafe", "기타 휴게음식점": "cafe",
    "과자점": "dessert", "아이스크림": "dessert", "떡카페": "dessert",
    "패스트푸드": "restaurant", "일반조리판매": "restaurant", "호프/통닭": "bar",
}


def load(inf_id, kind_map, default_kind):
    df = read_csv_path(RAW / inf_id / "sheet.csv", low_memory=False, dtype=str)
    df = df[df["영업상태명"].str.strip() == "영업/정상"].copy()
    df["x"] = pd.to_numeric(df["좌표정보(X)"].str.strip(), errors="coerce")
    df["y"] = pd.to_numeric(df["좌표정보(Y)"].str.strip(), errors="coerce")
    df = df.dropna(subset=["x", "y"])
    tf = transformer(5174)
    lng, lat = tf.transform(df["x"].values, df["y"].values)
    df["lat"], df["lng"] = lat, lng
    biz = df["업태구분명"].fillna("기타").str.strip()
    df["biz"] = biz
    df["kind"] = [kind_map.get(b, default_kind) if b in kind_map else default_kind for b in biz]
    df["src"] = inf_id.replace("-", "")
    n0 = len(df)
    df = df.sort_values("최종수정일자").drop_duplicates(subset=["관리번호"], keep="last")
    if len(df) != n0:
        print(f"{inf_id}: dropped {n0 - len(df)} duplicate 관리번호 rows")
    print(f"{inf_id}: {len(df)} operating with coordinates")
    return df


def address_points(df):
    """Map normalized road addresses (구 + 도로명 + 건물번호) and jibun addresses to coordinates."""
    pts = defaultdict(list)
    road_re = re.compile(r"서울특별시\s+(\S+구)\s+(\S+(?:로|길))\s*(\d+)(?:-(\d+))?")
    jibun_re = re.compile(r"서울특별시\s+(\S+구)\s+(\S+동\d*가?)\s+(?:산\s*)?(\d+)(?:-(\d+))?")
    for addr, jib, lat, lng in zip(df["도로명주소"].fillna(""), df["지번주소"].fillna(""), df["lat"], df["lng"]):
        m = road_re.search(addr)
        if m:
            gu, road, b1, b2 = m.groups()
            pts[f"R|{gu}|{road}|{int(b1)}"].append((lat, lng))
        m = jibun_re.search(jib)
        if m:
            gu, dong, b1, b2 = m.groups()
            pts[f"J|{gu}|{dong}|{int(b1)}" + (f"-{int(b2)}" if b2 else "")].append((lat, lng))
            pts[f"J|{gu}|{dong}|{int(b1)}"].append((lat, lng))
    out = {k: [r6(np.median([p[0] for p in v])), r6(np.median([p[1] for p in v]))] for k, v in pts.items()}
    (WORK / "address_points.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"address points: {len(out)}")


def main():
    a = load("OA-16094", KIND_16094, "restaurant")
    b = load("OA-16095", KIND_16095, None)
    df = pd.concat([a, b], ignore_index=True)
    address_points(df)
    df = df[df["kind"].notna()]
    df["area"] = [area_of(la, ln) for la, ln in zip(df["lat"], df["lng"])]
    df = df[df["area"].notna()].copy()

    alleys = read_json("alleys.json")
    polys = [Polygon([(p[1], p[0]) for p in al["polygon"]]) for al in alleys]
    tree = STRtree(polys)
    codes, types = [], []
    for la, ln in zip(df["lat"], df["lng"]):
        pt = Point(ln, la)
        hits = [i for i in tree.query(pt) if polys[i].contains(pt)]
        if hits:
            hits.sort(key=lambda i: 0 if alleys[i]["type"] == "골목상권" else 1)
            codes.append(alleys[hits[0]]["code"])
            types.append(alleys[hits[0]]["type"])
        else:
            codes.append(None)
            types.append(None)
    df["alley_code"] = codes
    df["prio"] = [0 if t else 1 for t in types]

    out = []
    stats = {}
    for area, g in df.groupby("area"):
        chosen = []
        for prio in (0, 1):
            if len(chosen) >= MAX_PER_AREA:
                break
            gp = g[g["prio"] == prio].sort_values(["인허가일자", "관리번호"])
            # round-robin over (alley, kind) buckets
            buckets = defaultdict(list)
            for idx, r in gp.iterrows():
                buckets[(r["alley_code"], r["kind"])].append(r)
            keys = sorted(buckets, key=lambda k: (str(k[0]), k[1]))
            ptr = {k: 0 for k in keys}
            while len(chosen) < MAX_PER_AREA and keys:
                nxt = []
                for k in keys:
                    if len(chosen) >= MAX_PER_AREA:
                        break
                    i = ptr[k]
                    if i < len(buckets[k]):
                        chosen.append(buckets[k][i])
                        ptr[k] += 1
                        if ptr[k] < len(buckets[k]):
                            nxt.append(k)
                keys = nxt
        stats[area] = {"candidates": int(len(g)), "kept": len(chosen),
                       "in_alley": int(sum(1 for r in chosen if r["prio"] == 0)),
                       "alleys_covered": int(len({r["alley_code"] for r in chosen if r["alley_code"]})),
                       "kinds": pd.Series([r["kind"] for r in chosen]).value_counts().to_dict()}
        for r in chosen:
            out.append({"id": f"{r['src']}-{r['관리번호']}", "name": str(r["사업장명"]).strip(), "kind": r["kind"],
                        "lat": r6(r["lat"]), "lng": r6(r["lng"]), "area": area,
                        "alley_code": r["alley_code"], "biz": r["biz"],
                        "since": str(r["인허가일자"])[:10] if isinstance(r["인허가일자"], str) else None})
    write_json("pois.json", out)
    print(json.dumps(stats, ensure_ascii=False))
    (WORK / "pois_stats.json").write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
