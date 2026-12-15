"""Validate app/data/*.json against SPEC §3 and print counts / sizes.

Exit code 0 when every P0 file passes (P1 files are reported but only warn).
Run: python -P app/pipeline/validate.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, AREAS  # noqa

P0 = ["areas.json", "places.json", "alleys.json", "alley_features_all.json", "pois.json", "transit.json",
      "safety.json", "events.json", "sources.json"]
P1 = ["hourly_profiles.json", "od_demand.json"]
AREA_IDS = {a["id"] for a in AREAS}
BBOX = {a["id"]: a["bbox"] for a in AREAS}


class Check:
    def __init__(self, name):
        self.name, self.errors, self.warn, self.info = name, [], [], []

    def req(self, cond, msg):
        if not cond:
            self.errors.append(msg)
        return cond


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def num_or_null(x):
    return x is None or is_num(x)


def in_bbox(lat, lng, area=None):
    for aid, (a0, a1, b0, b1) in BBOX.items():
        if (area is None or area == aid) and a0 <= lat <= a1 and b0 <= lng <= b1:
            return True
    return False


def latlng_ok(c, lat, lng, where):
    ok = is_num(lat) and is_num(lng) and 37.0 < lat < 38.2 and 126.3 < lng < 127.9
    c.req(ok, f"{where}: bad lat/lng {lat},{lng}")
    if ok and (round(lat, 6) != lat or round(lng, 6) != lng):
        c.errors.append(f"{where}: coordinates not rounded to 6 decimals")
    return ok


def poly_ok(c, poly, where):
    if not c.req(isinstance(poly, list) and 3 <= len(poly) <= 60, f"{where}: polygon size {len(poly) if isinstance(poly, list) else poly}"):
        return
    for p in poly[:3]:
        c.req(isinstance(p, list) and len(p) == 2 and 37 < p[0] < 38.2 and 126 < p[1] < 128, f"{where}: polygon point not [lat,lng]: {p}")


def v_areas(d, c):
    c.req(isinstance(d, list) and {a.get("id") for a in d} == AREA_IDS, "areas must be the 3 SPEC ids")
    for a in d:
        c.req(set(a) >= {"id", "name", "center", "bbox"} and len(a["bbox"]) == 4 and len(a["center"]) == 2, f"area keys {a.get('id')}")
    c.info.append(f"{len(d)} areas")


def v_places(d, c):
    c.req(len(d) == 121, f"places must be 121, got {len(d)}")
    codes = set()
    for p in d:
        w = p.get("code")
        c.req(set(p) >= {"code", "name", "name_en", "category", "area", "lat", "lng", "polygon"}, f"{w}: keys")
        c.req(p.get("area") in AREA_IDS | {None}, f"{w}: area")
        latlng_ok(c, p.get("lat"), p.get("lng"), w)
        poly_ok(c, p.get("polygon"), w)
        codes.add(w)
    c.req(len(codes) == len(d), "duplicate place codes")
    for need in ("POI109", "POI127", "POI120", "POI121", "POI118", "POI119", "POI106", "POI105", "POI072"):
        c.req(need in codes, f"missing {need}")
    c.info.append(f"{len(d)} places, {sum(1 for p in d if p['area'])} in target areas")


ALLEY_NUM = ["stores", "night_stores", "sales_total", "sales_21_24", "sales_00_06", "night_sales_share",
             "footfall_total", "footfall_21_24", "night_footfall_share", "residential_ratio", "noise_db_night"]


def v_alley_common(c, a, w):
    c.req(isinstance(a.get("code"), str) and a.get("name") and a.get("type") in {"골목상권", "발달상권", "전통시장", "관광특구"}, f"{w}: code/name/type")
    c.req(isinstance(a.get("quarter"), str) and len(a["quarter"]) == 5, f"{w}: quarter")
    for k in ALLEY_NUM:
        c.req(k in a and num_or_null(a[k]), f"{w}: {k} must be number|null")
    for k in ("night_sales_share", "night_footfall_share", "residential_ratio"):
        if is_num(a.get(k)):
            c.req(0 <= a[k] <= 1, f"{w}: {k} out of 0..1")
    c.req(isinstance(a.get("category_sales"), dict) and all(is_num(v) for v in a["category_sales"].values()), f"{w}: category_sales")
    latlng_ok(c, a.get("lat"), a.get("lng"), w)


def v_alleys(d, c):
    c.req(len(d) > 0, "no alleys")
    per = {}
    for a in d:
        w = a.get("code")
        v_alley_common(c, a, w)
        c.req(a.get("area") in AREA_IDS, f"{w}: area must be a target id")
        if a.get("area") in AREA_IDS:
            c.req(in_bbox(a["lat"], a["lng"], a["area"]), f"{w}: centroid outside its bbox")
        poly_ok(c, a.get("polygon"), w)
        per.setdefault(a.get("area"), {}).setdefault(a.get("type"), 0)
        per[a["area"]][a["type"]] += 1
    for aid in AREA_IDS:
        c.req(per.get(aid, {}).get("골목상권", 0) > 0, f"{aid}: no 골목상권")
    filled = {k: sum(1 for a in d if a.get(k) is not None) for k in ALLEY_NUM}
    c.info.append(f"{len(d)} alleys {per}; non-null: {filled}")
    c.info.append(f"quarter(s): {sorted({a['quarter'] for a in d})}")


def v_features(d, c):
    c.req(len(d) > 1000, f"expected all Seoul 상권 (>1000), got {len(d)}")
    for a in d:
        v_alley_common(c, a, a.get("code"))
        c.req("polygon" not in a, f"{a.get('code')}: polygon must not be included")
    c.info.append(f"{len(d)} 상권; with sales {sum(1 for a in d if a['sales_total'])}, footfall {sum(1 for a in d if a['footfall_total'])}, "
                  f"noise {sum(1 for a in d if a['noise_db_night'] is not None)}, residential_ratio {sum(1 for a in d if a['residential_ratio'] is not None)}")


def v_pois(d, c):
    ids = set()
    per = {}
    for p in d:
        w = p.get("id")
        c.req(set(p) >= {"id", "name", "kind", "lat", "lng", "alley_code", "biz"}, f"{w}: keys")
        c.req(p.get("kind") in {"restaurant", "bar", "cafe", "dessert"}, f"{w}: kind {p.get('kind')}")
        if latlng_ok(c, p.get("lat"), p.get("lng"), w):
            c.req(in_bbox(p["lat"], p["lng"]), f"{w}: outside target bboxes")
        ids.add(w)
        per[p.get("area")] = per.get(p.get("area"), 0) + 1
    c.req(len(ids) == len(d), "duplicate poi ids")
    for aid, n in per.items():
        c.req(n <= 1500, f"{aid}: {n} > 1500 pois")
    c.info.append(f"{len(d)} pois per area {per}; in alleys {sum(1 for p in d if p['alley_code'])}")


def v_transit(d, c):
    c.req(set(d) >= {"subway", "bike"}, "transit keys")
    for s in d.get("subway", []):
        w = s.get("name")
        c.req(set(s) >= {"name", "lines", "lat", "lng", "area", "hourly", "last_train"}, f"{w}: keys")
        latlng_ok(c, s.get("lat"), s.get("lng"), w)
        c.req(s.get("area") in AREA_IDS, f"{w}: area")
        h = s.get("hourly")
        if c.req(h is None or (len(h.get("weekday", [])) == 24 and len(h.get("weekend", [])) == 24), f"{w}: hourly 24x2"):
            if h:
                c.req(all(is_num(x) and x >= 0 for x in h["weekday"] + h["weekend"]), f"{w}: hourly values")
        lt = s.get("last_train")
        c.req(lt is None or (isinstance(lt, str) and len(lt) == 5 and lt[2] == ":"), f"{w}: last_train format")
    for b in d.get("bike", []):
        w = b.get("id")
        c.req(set(b) >= {"id", "name", "lat", "lng", "area", "racks"}, f"{w}: keys")
        if latlng_ok(c, b.get("lat"), b.get("lng"), w):
            c.req(in_bbox(b["lat"], b["lng"], b.get("area")), f"{w}: outside bbox")
        c.req(b.get("racks") is None or (isinstance(b["racks"], int) and b["racks"] >= 0), f"{w}: racks")
    sub = d.get("subway", [])
    c.info.append(f"subway {len(sub)} (hourly {sum(1 for s in sub if s['hourly'])}, last_train {sum(1 for s in sub if s['last_train'])}), "
                  f"bike {len(d.get('bike', []))}")


def v_safety(d, c):
    keys = ["streetlights", "safe_routes", "toilets", "water", "bins", "lockers", "trails"]
    c.req(set(d) >= set(keys), "safety keys")
    for k in keys:
        for i, it in enumerate(d.get(k, [])):
            w = f"{k}[{i}]"
            if k in ("safe_routes", "trails"):
                ok = c.req(isinstance(it.get("name"), str) and isinstance(it.get("line"), list) and len(it["line"]) >= 1, f"{w}: name/line")
                if ok:
                    c.req(any(in_bbox(p[0], p[1]) for p in it["line"]), f"{w}: no vertex in bbox")
            else:
                if latlng_ok(c, it.get("lat"), it.get("lng"), w):
                    c.req(in_bbox(it["lat"], it["lng"]), f"{w}: outside bbox")
                if k == "streetlights":
                    c.req(isinstance(it.get("n"), int) and it["n"] > 0, f"{w}: n")
                if k == "toilets":
                    c.req("name" in it, f"{w}: name")
                if k == "lockers":
                    c.req(isinstance(it.get("station"), str), f"{w}: station")
    c.info.append(", ".join(f"{k} {len(d.get(k, []))}" for k in keys) +
                  f"; lamps aggregated {sum(x['n'] for x in d.get('streetlights', []))}")


EVENT_SOURCES = {"sample", "seoul-culture", "seoul-stadium", "kopis"}


def v_events(d, c):
    """build_events.py: real rows (seoul-culture / seoul-stadium) + labelled samples (ids ev-*)."""
    per, src = {}, {}
    places = {p["code"]: p for p in json.loads((DATA / "places.json").read_text(encoding="utf-8"))}
    ids = [e.get("id") for e in d]
    c.req(len(ids) == len(set(ids)), "duplicate ids")
    for e in d:
        w = e.get("id")
        c.req(set(e) >= {"id", "title", "kind", "venue_code", "venue_name", "area", "start", "end", "expected_attendance",
                         "source", "times_known", "attendance_basis"}, f"{w}: keys")
        c.req(e.get("source") in EVENT_SOURCES, f"{w}: source {e.get('source')!r}")
        c.req((e.get("source") == "sample") == str(w).startswith("ev-"), f"{w}: sample ids are ev-*, real ids are not")
        c.req(e.get("source") != "sample" or str(e.get("title", "")).startswith("[샘플]"), f"{w}: sample title label")
        c.req(e.get("kind") in {"concert", "baseball", "festival"}, f"{w}: kind")
        c.req(is_num(e.get("expected_attendance")) and e["expected_attendance"] > 0, f"{w}: expected_attendance")
        c.req(isinstance(e.get("attendance_basis"), dict) and e["attendance_basis"].get("method"), f"{w}: attendance_basis")
        p = places.get(e.get("venue_code"))
        c.req(p is not None and p.get("area") == e.get("area"), f"{w}: venue_code not a place of its area")
        try:
            st = datetime.fromisoformat(e["start"])
            en = datetime.fromisoformat(e["end"])
            c.req(en > st and e["start"].endswith("+09:00") and e["end"].endswith("+09:00"), f"{w}: start/end")
        except Exception as ex:
            c.errors.append(f"{w}: bad datetime {ex}")
        per[e.get("area")] = per.get(e.get("area"), 0) + 1
        src[e.get("source")] = src.get(e.get("source"), 0) + 1
    for aid in AREA_IDS:
        c.req(per.get(aid, 0) >= 1, f"{aid}: no events")
    c.info.append(f"{len(d)} events {per} by source {src}")


def v_sources(d, c):
    files = {s.get("file") for s in d}
    for f in P0 + P1:
        c.req(f in files or f == "sources.json", f"sources.json missing entry for {f}")
    for s in d:
        c.req(set(s) >= {"file", "datasets", "method", "built_at"}, f"{s.get('file')}: keys")
        for ds in s.get("datasets", []):
            c.req(set(ds) >= {"id", "name", "license", "attribution"}, f"{s.get('file')}: dataset keys {ds.get('id')}")
            if ds.get("id") in ("OA-22300", "OA-22657", "OA-23016", "OA-22784"):
                c.req("서울특별시·KT" in ds.get("attribution", ""), f"{ds['id']}: KT attribution missing")
    c.info.append(f"{len(d)} file entries")


def v_profiles(d, c):
    for k, v in d.items():
        c.req(len(v.get("weekday", [])) == 24 and len(v.get("weekend", [])) == 24, f"{k}: 24x2")
        c.req(all(0 <= x <= 1 for x in v["weekday"] + v["weekend"]), f"{k}: values 0..1")
        c.req("method" in v and "base_people" in v, f"{k}: method/base_people")
    c.info.append(f"{len(d)} anchors")


def v_od(d, c):
    for aid in AREA_IDS:
        rows = d.get(aid, [])
        c.req(len(rows) > 0, f"{aid}: empty")
        s = sum(r.get("share", 0) for r in rows)
        c.req(abs(s - 1) < 0.02, f"{aid}: shares sum {s:.3f}")
        for r in rows:
            c.req(set(r) >= {"dest", "lat", "lng", "share"}, f"{aid}: keys")
    c.info.append(", ".join(f"{a} {len(d.get(a, []))} dests" for a in sorted(AREA_IDS)))


VALIDATORS = {"areas.json": v_areas, "places.json": v_places, "alleys.json": v_alleys,
              "alley_features_all.json": v_features, "pois.json": v_pois, "transit.json": v_transit,
              "safety.json": v_safety, "events.json": v_events, "sources.json": v_sources,
              "hourly_profiles.json": v_profiles, "od_demand.json": v_od}


def main():
    ok_all = True
    total = 0
    print(f"validating {DATA}")
    for f in P0 + P1:
        p = DATA / f
        c = Check(f)
        tier = "P0" if f in P0 else "P1"
        if not p.exists():
            print(f"[{'FAIL' if tier == 'P0' else 'MISS'}] {tier} {f}: missing")
            ok_all &= tier != "P0"
            continue
        size = p.stat().st_size
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            VALIDATORS[f](d, c)
        except Exception as ex:
            c.errors.append(f"exception {ex!r}")
        status = "OK  " if not c.errors else ("FAIL" if tier == "P0" else "WARN")
        if c.errors and tier == "P0":
            ok_all = False
        print(f"[{status}] {tier} {f:<24} {size/1024:8.1f} KB  " + " | ".join(c.info))
        for e in c.errors[:8]:
            print(f"        - {e}")
        if len(c.errors) > 8:
            print(f"        ... {len(c.errors) - 8} more errors")
    for p in DATA.rglob("*"):
        if p.is_file():
            total += p.stat().st_size
    print(f"app/data total size: {total/1e6:.2f} MB (limit 30 MB) -> {'OK' if total <= 30e6 else 'FAIL'}")
    ok_all &= total <= 30e6
    print("RESULT:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
