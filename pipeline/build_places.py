"""areas.json + places.json (121 real-time city-data places with polygons).

Inputs: data/seoul_121_places.xlsx (project root), raw/OA-21285/서울시 주요 121장소 영역.zip (WGS84 shp).
Run: python -P app/pipeline/build_places.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import pandas as pd
from shapely.geometry import shape as shp_shape


def build_areas():
    out = []
    for a in AREAS:
        la0, la1, ln0, ln1 = a["bbox"]
        out.append({"id": a["id"], "name": a["name"],
                    "center": [r6((la0 + la1) / 2), r6((ln0 + ln1) / 2)], "bbox": a["bbox"]})
    write_json("areas.json", out, indent=1)
    return out


def area_by_overlap(g, min_frac=0.4):
    """Centroid outside every bbox: assign the area whose bbox holds >= 40% of the polygon
    (catches 월드컵공원 POI106 whose centroid sits 70 m west of the mapo bbox)."""
    from shapely.geometry import box
    for a in AREAS:
        la0, la1, ln0, ln1 = a["bbox"]
        if g.area and g.intersection(box(ln0, la0, ln1, la1)).area / g.area >= min_frac:
            return a["id"]
    return None


def build_places():
    xl = pd.read_excel(PROJECT / "data" / "seoul_121_places.xlsx")
    z = RAW / "OA-21285" / "서울시 주요 121장소 영역.zip"
    files = extract_zip(z, z.parent / "x")
    shp = [p for p in files if p.suffix.lower() == ".shp"][0]
    prj = shp.with_suffix(".prj")
    crs = read_prj_crs(prj)
    tf = None
    if crs is not None and not crs.is_geographic:
        tf = transformer(crs.to_wkt())
    r = shp_reader(shp)
    geoms = {}
    for i in range(len(r)):
        rec = r.record(i).as_dict()
        g = shp_shape(r.shape(i).__geo_interface__)
        if tf is not None:
            from shapely.ops import transform
            g = transform(lambda x, y, z=None: tf.transform(x, y), g)
        geoms[rec["AREA_CD"]] = (rec, g)
    out = []
    for _, row in xl.iterrows():
        code = row["AREA_CD"]
        rec, g = geoms.get(code, (None, None))
        if g is None:
            print("no polygon for", code)
            continue
        poly = largest_polygon(g)
        c = g.representative_point() if not g.centroid.within(g) else g.centroid
        lat, lng = c.y, c.x
        out.append({
            "code": code, "name": row["AREA_NM"], "name_en": row["ENG_NM"], "category": row["CATEGORY"],
            "area": area_of(lat, lng) or area_by_overlap(g), "lat": r6(lat), "lng": r6(lng),
            "polygon": simplify_ring_latlng(list(poly.exterior.coords), 60),
            "area_m2": None,
        })
        # polygon area in m2 (EPSG:5181) for crowd-density use
        from shapely.ops import transform  # noqa
        t5181 = transformer(4326, 5181)
        out[-1]["area_m2"] = int(transform(lambda x, y, z=None: t5181.transform(x, y), g).area)
    write_json("places.json", out)
    n_in = sum(1 for p in out if p["area"])
    print(f"places: {len(out)} (in target areas: {n_in})")
    return out


if __name__ == "__main__":
    build_areas()
    build_places()
