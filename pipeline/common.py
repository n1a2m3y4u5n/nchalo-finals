"""Shared helpers for the N차로 data pipeline (agent A).

Run every script with `python -P app/pipeline/<script>.py` (never cd into raw/).
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

PIPE = Path(__file__).resolve().parent
APP = PIPE.parent
RAW = PIPE / "raw"
PAGES = RAW / "pages"
DATA = APP / "data"
PROJECT = APP.parent  # dopamine-seoul-24/
KST = timezone(timedelta(hours=9))

for _p in (RAW, PAGES, DATA):
    _p.mkdir(parents=True, exist_ok=True)

try:  # Windows console
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# SPEC §2 target areas: bbox = (lat_min, lat_max, lng_min, lng_max)
AREAS = [
    {"id": "jamsil", "name": "잠실·송파", "bbox": [37.495, 37.530, 127.055, 127.135]},
    {"id": "mapo", "name": "마포·상암", "bbox": [37.545, 37.585, 126.885, 126.935]},
    {"id": "yeouido", "name": "여의도·영등포", "bbox": [37.505, 37.540, 126.885, 126.950]},
]


def area_of(lat, lng):
    """Return the area id whose bbox contains the point (first match), else None."""
    if lat is None or lng is None:
        return None
    for a in AREAS:
        la0, la1, ln0, ln1 = a["bbox"]
        if la0 <= lat <= la1 and ln0 <= lng <= ln1:
            return a["id"]
    return None


def in_any_area(lat, lng, pad=0.0):
    for a in AREAS:
        la0, la1, ln0, ln1 = a["bbox"]
        if la0 - pad <= lat <= la1 + pad and ln0 - pad <= lng <= ln1 + pad:
            return True
    return False


def now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


def r6(x):
    return None if x is None else round(float(x), 6)


def write_json(name: str, obj, indent=None):
    path = DATA / name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent, separators=(",", ":") if indent is None else None)
    print(f"wrote {path.relative_to(APP)} ({path.stat().st_size/1024:.1f} KB)")
    return path


def read_json(name: str):
    with open(DATA / name, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- encodings
def detect_decode(b: bytes) -> str:
    if b.startswith(b"\xef\xbb\xbf"):
        return b[3:].decode("utf-8")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp949", errors="replace")


def read_csv_bytes(b: bytes, **kw):
    import pandas as pd
    text = detect_decode(b)
    return pd.read_csv(io.StringIO(text), **kw)


def read_csv_path(path: Path, **kw):
    return read_csv_bytes(Path(path).read_bytes(), **kw)


def zip_members(path: Path):
    with zipfile.ZipFile(path) as z:
        return [i.filename for i in z.infolist()]


def zip_name(info: zipfile.ZipInfo) -> str:
    """Decode a zip member name that may be cp949 encoded without the utf-8 flag."""
    name = info.filename
    if info.flag_bits & 0x800:
        return name
    try:
        return name.encode("cp437").decode("cp949")
    except Exception:
        return name


def extract_zip(path: Path, dest: Path) -> list[Path]:
    """Extract zip with Korean filenames; skip if already extracted. Refuse path traversal."""
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = zip_name(info)
            if info.is_dir():
                continue
            target = (dest / name).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise RuntimeError(f"unsafe zip member {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.stat().st_size != info.file_size:
                with z.open(info) as src, open(target, "wb") as dst:
                    dst.write(src.read())
            out.append(target)
    return out


# ---------------------------------------------------------------- geometry
_transformers = {}


def transformer(epsg_from: int | str, epsg_to: int = 4326):
    from pyproj import Transformer
    key = (str(epsg_from), epsg_to)
    if key not in _transformers:
        src = epsg_from if isinstance(epsg_from, str) and not str(epsg_from).isdigit() else f"EPSG:{epsg_from}"
        _transformers[key] = Transformer.from_crs(src, f"EPSG:{epsg_to}", always_xy=True)
    return _transformers[key]


def simplify_ring_latlng(coords_xy, max_pts=60):
    """coords_xy: list of (lng, lat). Returns [[lat,lng],...] with <= max_pts points."""
    from shapely.geometry import Polygon, LineString
    pts = list(coords_xy)
    if len(pts) <= max_pts:
        return [[r6(y), r6(x)] for x, y in pts]
    geom = Polygon(pts) if len(pts) >= 4 else LineString(pts)
    tol = 0.00002
    s = geom
    for _ in range(40):
        s = geom.simplify(tol, preserve_topology=True)
        n = len(s.exterior.coords) if s.geom_type == "Polygon" else len(s.coords)
        if n <= max_pts:
            break
        tol *= 1.6
    c = list(s.exterior.coords) if s.geom_type == "Polygon" else list(s.coords)
    if len(c) > max_pts:  # hard cap
        step = math.ceil(len(c) / max_pts)
        c = c[::step][: max_pts - 1] + [c[0]]
    return [[r6(y), r6(x)] for x, y in c]


def simplify_line_latlng(coords_xy, max_pts=200, tol=0.00003):
    from shapely.geometry import LineString
    pts = list(coords_xy)
    if len(pts) < 2:
        return [[r6(y), r6(x)] for x, y in pts]
    s = LineString(pts).simplify(tol, preserve_topology=False)
    c = list(s.coords)
    while len(c) > max_pts:
        tol *= 1.6
        c = list(LineString(pts).simplify(tol).coords)
    return [[r6(y), r6(x)] for x, y in c]


def largest_polygon(geom):
    if geom.geom_type == "MultiPolygon":
        return max(geom.geoms, key=lambda g: g.area)
    return geom


def haversine_m(lat1, lng1, lat2, lng2):
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def read_prj_crs(prj_path: Path):
    """Return a pyproj CRS from a .prj (WKT). Falls back to EPSG:5181 guess if absent."""
    from pyproj import CRS
    if prj_path and Path(prj_path).exists():
        wkt = detect_decode(Path(prj_path).read_bytes())
        return CRS.from_wkt(wkt)
    return None


def shp_reader(shp_path: Path):
    import shapefile
    p = Path(shp_path)
    cpg = p.with_suffix(".cpg")
    enc = None
    if cpg.exists():
        enc = cpg.read_text(errors="ignore").strip() or None
    for e in ([enc] if enc else []) + ["utf-8", "cp949"]:
        try:
            r = shapefile.Reader(str(p), encoding=e)
            _ = r.record(0) if len(r) else None
            # check decode for a sample of records
            for i in range(min(len(r), 50)):
                r.record(i)
            return r
        except UnicodeDecodeError:
            continue
    return shapefile.Reader(str(p), encoding="cp949", encodingErrors="replace")
