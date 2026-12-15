"""safety.json: streetlights (100 m grid), safe_routes, toilets, water, bins, lockers, trails.

All items are clipped to the target-area bboxes (SPEC §2).
Inputs (raw/):
  OA-22205 가로등 위치 (WGS84)                -> streetlights, aggregated to a 100 m grid in EPSG:5181
  OA-21695 안심귀갓길 경로 shp (WGS84)         -> safe_routes
  OA-22586 공중화장실 (WGS84 x/y)             -> toilets
  OA-20884 공원음수대 (WGS84)                 -> water
  OA-15069 가로휴지통 설치정보 (addresses only) -> bins, geocoded (see geocode_bin) with
           OA-15067 bus-stop coordinates (ARS ids in the text), road/jibun addresses of OA-16094/16095
           licence records, OA-21232 station coordinates; results outside the stated 구 (OA-22160
           행정동 union + 250 m) are rejected
  OA-22489 물품보관함 위치정보 (station names)  -> lockers at station coordinates (OA-21232)
  OA-11994/OA-11986/OA-12000 길 선형 (sheet)  -> trails: the sheet export drops the SHAPE column
                                                ("[B@..."), so only one representative point/trail
Run after build_pois.py (needs pipeline/work/address_points.json).
Run: python -P app/pipeline/build_safety.py
"""
import json
import re
import sys
from collections import defaultdict, Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
import pandas as pd

WORK = PIPE / "work"


def in_area(lat, lng):
    return area_of(lat, lng)


def streetlights():
    f = next((RAW / "OA-22205").glob("*.csv"))
    df = read_csv_path(f)
    df = df.rename(columns={"위도": "lat", "경도": "lng"})
    df = df[[in_area(a, b) is not None for a, b in zip(df["lat"], df["lng"])]]
    t = transformer(4326, 5181)
    x, y = t.transform(df["lng"].values, df["lat"].values)
    gx, gy = np.floor(x / 100).astype(int), np.floor(y / 100).astype(int)
    cnt = Counter(zip(gx, gy))
    back = transformer(5181)
    out = []
    for (i, j), n in sorted(cnt.items()):
        lng, lat = back.transform(i * 100 + 50, j * 100 + 50)
        if in_area(lat, lng) is None:  # edge cell: clamp the centre onto the nearest bbox (<= 50 m)
            best = min(AREAS, key=lambda a: abs(min(max(lat, a["bbox"][0]), a["bbox"][1]) - lat)
                       + abs(min(max(lng, a["bbox"][2]), a["bbox"][3]) - lng))
            la0, la1, ln0, ln1 = best["bbox"]
            lat, lng = min(max(lat, la0), la1), min(max(lng, ln0), ln1)
        out.append({"lat": r6(lat), "lng": r6(lng), "n": int(n)})
    print(f"streetlights: {len(df)} lamps -> {len(out)} grid cells ({f.name})")
    return out, len(df)


def safe_routes():
    z = RAW / "OA-21695" / "안심귀갓길 경로 데이터_SHP.zip"
    files = extract_zip(z, z.parent / "x")
    shp = [p for p in files if p.suffix.lower() == ".shp"][0]
    r = shp_reader(shp)
    flds = [f[0] for f in r.fields[1:]]
    out = []
    for i in range(len(r)):
        rec = dict(zip(flds, r.record(i)))
        sh = r.shape(i)
        parts = list(sh.parts) + [len(sh.points)]
        for k in range(len(parts) - 1):
            pts = sh.points[parts[k]:parts[k + 1]]
            if not pts or not any(in_area(p[1], p[0]) for p in pts):
                continue
            name = f"{rec.get('시군구명', '').replace('서울특별시 ', '')} {rec.get('읍면동명', '')} {rec.get('세부위치', '')}".strip()
            out.append({"name": name, "id": rec.get("안심귀갓_4") or rec.get("안심귀갓_3"),
                        "length_m": float(rec.get("길이") or 0) or None,
                        "cctv": int(rec["CCTV"]) if str(rec.get("CCTV", "")).isdigit() else None,
                        "lamps": int(rec["보안등"]) if str(rec.get("보안등", "")).isdigit() else None,
                        "bells": int(rec["안심벨"]) if str(rec.get("안심벨", "")).isdigit() else None,
                        "line": simplify_line_latlng(pts, 80, 0.00001)})
    print(f"safe_routes: {len(out)}")
    return out


def toilets():
    df = read_csv_path(RAW / "OA-22586" / "sheet.csv")
    df.columns = [c.strip() for c in df.columns]
    out = []
    for _, r in df.iterrows():
        try:
            lng, lat = float(r["x 좌표"]), float(r["y 좌표"])
        except Exception:
            continue
        if lat < lng and 30 < lng < 40:  # swapped columns guard
            lat, lng = lng, lat
        if in_area(lat, lng):
            hours = str(r.get("개방시간", "")).strip("|").strip()
            out.append({"lat": r6(lat), "lng": r6(lng), "name": str(r.get("건물명", "")).strip(),
                        "hours": hours or None, "type": str(r.get("유형", "")).strip("| ") or None})
    print(f"toilets: {len(out)}")
    return out


def water():
    df = read_csv_path(RAW / "OA-20884" / "sheet.csv")
    out = []
    for _, r in df.iterrows():
        try:
            lng, lat = float(r["X좌표(LNG)"]), float(r["Y좌표(LAT)"])
        except Exception:
            continue
        if in_area(lat, lng):
            out.append({"lat": r6(lat), "lng": r6(lng), "name": str(r.get("공원 명", "")).strip()})
    print(f"water: {len(out)}")
    return out


# ------------------------------------------------------------------ bins
def load_stations_all():
    st = read_csv_path(RAW / "OA-21232" / "sheet.csv")
    by = defaultdict(list)
    for _, r in st.iterrows():
        nm = re.sub(r"\(.*?\)", "", str(r["역사명"])).strip()
        by[nm].append((float(r["위도"]), float(r["경도"])))
    return {k: (float(np.mean([p[0] for p in v])), float(np.mean([p[1] for p in v]))) for k, v in by.items()}


def load_bus_stops():
    f = sorted((RAW / "OA-15067").glob("*위치정보(*.xlsx"))[-1]
    x = pd.read_excel(f)
    out = {}
    for _, r in x.iterrows():
        try:
            out[int(r["ARS_ID"])] = (float(r["Y좌표"]), float(r["X좌표"]))
        except Exception:
            pass
    return out, f.name


ROAD_RE = re.compile(r"([가-힣0-9]+(?:대로|로|길))\s*(\d+)(?:-(\d+))?")
JIBUN_RE = re.compile(r"([가-힣]+\d*동\d*가?)\s*(\d+)(?:-(\d+))?")
ARS_RE = [re.compile(r"(?<![\d-])(\d{2})-(\d{3})(?![\d-])"), re.compile(r"\((\d{5})\)"),
          re.compile(r"(?:정류장|정류소|ID:?)\s*(\d{5})(?!\d)")]
STN_RE = re.compile(r"([가-힣A-Za-z]+?)역\s*(\d+)?")


def geocode_bin(gu, loc, detail, addr, roads, stops, stations):
    loc = str(loc or "").replace("\n", " ")
    detail = str(detail or "").replace("\n", " ")
    text = f"{loc} {detail}"
    # 1) bus-stop ARS id written in the description, e.g. "(24-154)", "(19126)", "ID:22-027"
    for rx in ARS_RE:
        for m in rx.finditer(detail):
            ars = int("".join(m.groups()))
            if ars in stops:
                return stops[ars], "bus_stop_ars"
    # 2) exact road-name address
    for src in (loc, detail):
        for m in ROAD_RE.finditer(src.replace(" 길", "길")):
            road, b1 = m.group(1), int(m.group(2))
            k = f"R|{gu}|{road}|{b1}"
            if k in addr:
                return tuple(addr[k]), "road_address"
    # 3) exact jibun address
    for m in JIBUN_RE.finditer(loc):
        dong, b1, b2 = m.group(1), int(m.group(2)), m.group(3)
        for k in ([f"J|{gu}|{dong}|{b1}-{int(b2)}"] if b2 else []) + [f"J|{gu}|{dong}|{b1}"]:
            if k in addr:
                return tuple(addr[k]), "jibun_address"
    # 4) same road, nearest building number within +-10
    for src in (loc, detail):
        for m in ROAD_RE.finditer(src.replace(" 길", "길")):
            road, b1 = m.group(1), int(m.group(2))
            nums = roads.get((gu, road))
            if nums:
                n = min(nums, key=lambda v: abs(v - b1))
                if abs(n - b1) <= 10:
                    return tuple(addr[f"R|{gu}|{road}|{n}"]), "road_nearest_number"
    # 5) subway station mentioned ("잠실역 5번출구")
    for m in STN_RE.finditer(text):
        nm = m.group(1)
        for cand in (nm, nm[-4:], nm[-3:], nm[-2:]):
            if cand in stations and len(cand) >= 2:
                return stations[cand], "subway_station"
    return None, None


def gu_polygons():
    """구 boundaries = union of 행정동 polygons (OA-22160), WGS84; name from 상권 shp (OA-15560)."""
    from shapely.geometry import shape as shp_shape
    from shapely.ops import transform as shp_transform, unary_union
    names = {}
    z = RAW / "OA-15560" / "서울시 상권분석서비스(영역-상권).zip"
    shp = [p for p in extract_zip(z, z.parent / "x") if p.suffix == ".shp"][0]
    r = shp_reader(shp)
    for i in range(len(r)):
        rec = r.record(i).as_dict()
        names[str(rec["SIGNGU_CD"])] = rec["SIGNGU_CD_"]
    z = RAW / "OA-22160" / "서울시 상권분석서비스(영역-행정동).zip"
    shp = [p for p in extract_zip(z, z.parent / "x") if p.suffix == ".shp"][0]
    tf = transformer(read_prj_crs(shp.with_suffix(".prj")).to_epsg() or 5181)
    r = shp_reader(shp)
    parts = defaultdict(list)
    for i in range(len(r)):
        rec = r.record(i).as_dict()
        g = shp_shape(r.shape(i).__geo_interface__).buffer(0)
        parts[str(rec["ADSTRD_CD"])[:5]].append(g)
    out = {}
    for code, gs in parts.items():
        g = shp_transform(lambda x, y, z=None: tf.transform(x, y), unary_union(gs))
        out[names.get(code, code)] = g.buffer(0.0025)  # ~250 m tolerance
    return out


def bins():
    x = pd.read_excel(next((RAW / "OA-15069").glob("*설치정보_*.xlsx")), header=None, skiprows=4)
    x = x.iloc[:, :6]
    x.columns = ["no", "gu", "loc", "detail", "place", "trash"]
    x = x[x["gu"].notna() & (x["gu"] != "자치구명")]
    addr = json.loads((WORK / "address_points.json").read_text(encoding="utf-8"))
    roads = defaultdict(list)
    for k in addr:
        if k.startswith("R|"):
            _, gu, road, n = k.split("|")
            roads[(gu, road)].append(int(n))
    stops, stop_file = load_bus_stops()
    stations = load_stations_all()
    # one bin site per (구, 설치위치, 세부위치); trash kinds merged
    sites = {}
    for _, r in x.iterrows():
        key = (r["gu"], str(r["loc"]).strip(), str(r["detail"]).strip())
        s = sites.setdefault(key, {"trash": set(), "place": r["place"]})
        if isinstance(r["trash"], str):
            s["trash"].add(r["trash"].strip())
    gus = gu_polygons()
    from shapely.geometry import Point
    stat = Counter()
    out = []
    for (gu, loc, detail), s in sites.items():
        pt, how = geocode_bin(gu, loc, detail, addr, roads, stops, stations)
        if pt is not None and gu in gus and not gus[gu].contains(Point(pt[1], pt[0])):
            pt, how = None, "rejected_outside_gu"
        stat[how or "unmatched"] += 1
        if pt is None:
            continue
        lat, lng = pt
        if in_area(lat, lng):
            out.append({"lat": r6(lat), "lng": r6(lng), "where": f"{loc} {detail}".strip(),
                        "trash": sorted(s["trash"]) or None,
                        "place": s["place"] if isinstance(s["place"], str) else None, "geocode": how})
    print(f"bins: {len(sites)} sites Seoul-wide, geocode {dict(stat)}, in areas {len(out)}")
    return out, dict(stat), len(sites), stop_file


def lockers():
    df = read_csv_path(next((RAW / "OA-22489").glob("*.csv")))
    st = read_csv_path(RAW / "OA-21232" / "sheet.csv")
    coords = defaultdict(list)
    for _, r in st.iterrows():
        nm = re.sub(r"\(.*?\)", "", str(r["역사명"])).strip()
        m = re.match(r"0?(\d)호선", str(r["호선"]))
        ln = m.group(1) if m else ("9" if str(r["호선"]).startswith("9호선") else str(r["호선"]))
        coords[(nm, ln)].append((float(r["위도"]), float(r["경도"])))
    agg = defaultdict(lambda: {"n": 0, "where": []})
    miss = set()
    for _, r in df.iterrows():
        nm = re.sub(r"[\d~,\s\-]+$", "", str(r["보관함명"]).strip())
        nm = re.sub(r"\(.*?\)", "", nm).strip()
        if nm.endswith("역") and nm != "서울역":
            nm = nm[:-1]
        if nm == "서울역":
            nm = "서울"
        ln = str(r["호선"]).strip()
        c = coords.get((nm, ln)) or next((v for (k, l), v in coords.items() if k == nm), None)
        if not c:
            miss.add(nm)
            continue
        lat, lng = c[0]
        if not in_area(lat, lng):
            continue
        a = agg[(nm, ln)]
        a["lat"], a["lng"] = lat, lng
        a["n"] += 1
        a["where"].append(str(r["상세위치"]).strip())
    out = [{"lat": r6(v["lat"]), "lng": r6(v["lng"]), "station": k[0], "line": k[1],
            "banks": v["n"], "where": v["where"][:4], "location_precision": "station"}
           for k, v in sorted(agg.items())]
    print(f"lockers: {len(out)} station/line entries in areas (unmatched names: {len(miss)})")
    return out


def trails():
    out = []
    for inf, kind in (("OA-11994", "지천길"), ("OA-11986", "서울둘레길"), ("OA-12000", "한양도성길")):
        p = RAW / inf / "sheet.csv"
        if not p.exists():
            continue
        df = read_csv_path(p)
        for _, r in df.iterrows():
            try:
                lat, lng = float(r["위도"]), float(r["경도"])
            except Exception:
                continue
            if in_area(lat, lng):
                out.append({"name": f"{str(r['명칭']).strip()} ({kind})", "line": [[r6(lat), r6(lng)]],
                            "geometry": "point_only", "source": inf})
    print(f"trails: {len(out)} (representative points only)")
    return out


def main():
    sl, n_lamps = streetlights()
    b, bstat, nsites, stop_file = bins()
    data = {"streetlights": sl, "safe_routes": safe_routes(), "toilets": toilets(), "water": water(),
            "bins": b, "lockers": lockers(), "trails": trails()}
    write_json("safety.json", data)
    meta = {"lamps_in_areas": n_lamps, "bin_sites_seoul": nsites, "bin_geocode": bstat, "bus_stop_file": stop_file}
    (WORK / "safety_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    for k, v in data.items():
        if k != "streetlights":
            by = Counter(area_of(*((v_["lat"], v_["lng"]) if "lat" in v_ else v_["line"][0])) for v_ in v)
            print(f"  {k}: {dict(by)}")


if __name__ == "__main__":
    main()
