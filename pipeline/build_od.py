"""od_demand.json: where people leaving each target area at night (22:00-01:59 departures) go.

Input: raw/OA-22300/seoul_purpose_admdong3_YYYYMMDD.zip (수도권 생활이동, 출발-도착 행정동, KT).
  Days used: every daily file present in raw/OA-22300 (default download: Fri 2026-10-30, Sat 2026-10-31).
  Origins: 행정동 (OA-22160 polygons) whose centroid lies in the area bbox.
  Time: st_time_cd in 22, 23, 00, 01 (hour codes; 4-digit codes are 20-min peak slots, not night).
  All 7 travel purposes are counted (cnt summed); purpose 3 (inferred = 귀가, the largest
  non-기타 class at night) is reported separately as home_share.
  Destinations: Seoul -> 구 (centroid of the union of its 행정동 polygons, real geometry);
  경기 -> 시 (4-digit code), 인천 -> one entry; centroids of non-Seoul cities are APPROXIMATE
  city-hall coordinates hard-coded below (display only). Other regions -> "기타 지역" (lat/lng null).
Run: python -P app/pipeline/build_od.py
"""
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import pandas as pd
from shapely.geometry import shape as shp_shape
from shapely.ops import transform as shp_transform, unary_union

WORK = PIPE / "work"
WORK.mkdir(exist_ok=True)
NIGHT = {"22", "23", "00", "01"}

# approximate city-hall coordinates (display only; documented in sources.json)
NON_SEOUL = {
    "4111": ("수원시", 37.2636, 127.0286), "4113": ("성남시", 37.4201, 127.1265),
    "4115": ("의정부시", 37.7381, 127.0337), "4117": ("안양시", 37.3943, 126.9568),
    "4119": ("부천시", 37.5034, 126.7660), "4121": ("광명시", 37.4786, 126.8646),
    "4122": ("평택시", 36.9921, 127.1129), "4125": ("동두천시", 37.9036, 127.0606),
    "4127": ("안산시", 37.3219, 126.8309), "4128": ("고양시", 37.6584, 126.8320),
    "4129": ("과천시", 37.4292, 126.9876), "4131": ("구리시", 37.5943, 127.1296),
    "4136": ("남양주시", 37.6360, 127.2165), "4137": ("오산시", 37.1499, 127.0775),
    "4139": ("시흥시", 37.3800, 126.8031), "4141": ("군포시", 37.3617, 126.9352),
    "4143": ("의왕시", 37.3448, 126.9683), "4145": ("하남시", 37.5393, 127.2149),
    "4146": ("용인시", 37.2411, 127.1776), "4148": ("파주시", 37.7600, 126.7800),
    "4150": ("이천시", 37.2722, 127.4350), "4155": ("안성시", 37.0080, 127.2797),
    "4157": ("김포시", 37.6153, 126.7156), "4159": ("화성시", 37.1996, 126.8312),
    "4161": ("광주시", 37.4294, 127.2551), "4163": ("양주시", 37.7853, 127.0458),
    "4165": ("포천시", 37.8949, 127.2003), "4167": ("여주시", 37.2983, 127.6370),
    "28": ("인천광역시", 37.4563, 126.7052),
}


def dong_polygons():
    z = RAW / "OA-22160" / "서울시 상권분석서비스(영역-행정동).zip"
    shp = [p for p in extract_zip(z, z.parent / "x") if p.suffix == ".shp"][0]
    tf = transformer(read_prj_crs(shp.with_suffix(".prj")).to_epsg() or 5181)
    r = shp_reader(shp)
    out = {}
    for i in range(len(r)):
        rec = r.record(i).as_dict()
        g = shp_transform(lambda x, y, z=None: tf.transform(x, y), shp_shape(r.shape(i).__geo_interface__).buffer(0))
        out[str(rec["ADSTRD_CD"])] = (rec["ADSTRD_NM"], g)
    return out


def gu_names():
    z = RAW / "OA-15560" / "서울시 상권분석서비스(영역-상권).zip"
    shp = [p for p in extract_zip(z, z.parent / "x") if p.suffix == ".shp"][0]
    r = shp_reader(shp)
    return {str(r.record(i)["SIGNGU_CD"]): r.record(i)["SIGNGU_CD_"] for i in range(len(r))}


def main():
    files = sorted((RAW / "OA-22300").glob("seoul_purpose_admdong3_*.zip"))
    if not files:
        print("no OA-22300 files; skip")
        return
    dongs = dong_polygons()
    names = gu_names()
    gu_geom = defaultdict(list)
    for code, (nm, g) in dongs.items():
        gu_geom[code[:5]].append(g)
    gu_centroid = {}
    for gc, gs in gu_geom.items():
        c = unary_union(gs).centroid
        gu_centroid[gc] = (c.y, c.x)
    origins = {}
    for a in AREAS:
        la0, la1, ln0, ln1 = a["bbox"]
        for code, (nm, g) in dongs.items():
            c = g.centroid
            if la0 <= c.y <= la1 and ln0 <= c.x <= ln1:
                origins[code] = a["id"]
    print("origin dongs per area:", {a["id"]: sum(1 for v in origins.values() if v == a["id"]) for a in AREAS})

    agg = defaultdict(lambda: defaultdict(float))
    home = defaultdict(lambda: defaultdict(float))
    days = []
    for f in files:
        days.append(f.stem.split("_")[-1])
        with zipfile.ZipFile(f) as z:
            info = z.infolist()[0]
            with z.open(info) as fh:
                for ch in pd.read_csv(fh, chunksize=2_000_000, usecols=["o_admdong_cd", "d_admdong_cd", "st_time_cd", "move_purpose", "cnt"],
                                      dtype={"o_admdong_cd": str, "d_admdong_cd": str, "st_time_cd": str}):
                    ch = ch[ch["st_time_cd"].isin(NIGHT) & ch["o_admdong_cd"].isin(origins.keys())]
                    if ch.empty:
                        continue
                    ch = ch.assign(area=ch["o_admdong_cd"].map(origins))
                    for (area, d, p), v in ch.groupby(["area", "d_admdong_cd", "move_purpose"])["cnt"].sum().items():
                        agg[area][d] += v
                        if int(p) == 3:
                            home[area][d] += v
        print("processed", f.name)

    def dest_key(d):
        d = str(d)
        if d.startswith("11"):
            gc = d[:5]
            lat, lng = gu_centroid.get(gc, (None, None))
            return names.get(gc, gc), lat, lng
        if d.startswith("28"):
            nm, lat, lng = NON_SEOUL["28"]
            return nm, lat, lng
        if d.startswith("41") and d[:4] in NON_SEOUL:
            nm, lat, lng = NON_SEOUL[d[:4]]
            return nm, lat, lng
        return "기타 지역", None, None

    out = {}
    meta = {"days": days, "night_departure_hours": sorted(NIGHT), "areas": {}}
    for a in AREAS:
        aid = a["id"]
        tot = sum(agg[aid].values())
        dd = defaultdict(lambda: [0.0, 0.0, None, None])
        for d, v in agg[aid].items():
            nm, lat, lng = dest_key(d)
            e = dd[nm]
            e[0] += v
            e[1] += home[aid].get(d, 0.0)
            e[2], e[3] = lat, lng
        rows = []
        for nm, (v, h, lat, lng) in dd.items():
            rows.append({"dest": nm, "lat": r6(lat) if lat is not None else None, "lng": r6(lng) if lng is not None else None,
                         "share": round(v / tot, 4) if tot else 0.0, "trips_per_night": round(v / max(len(days), 1), 1),
                         "home_share": round(h / v, 3) if v else None})
        rows.sort(key=lambda r: -r["share"])
        out[aid] = rows
        meta["areas"][aid] = {"trips": round(tot, 1), "destinations": len(rows),
                              "home_purpose_share": round(sum(home[aid].values()) / tot, 3) if tot else None}
        print(aid, round(tot), [(r["dest"], r["share"]) for r in rows[:6]])
    write_json("od_demand.json", out)
    (WORK / "od_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
