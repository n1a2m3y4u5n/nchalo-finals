"""hourly_profiles.json: 24-hour crowd profiles (0-1) for the 121-place anchors inside target areas.

Method (per place):
  S = subway curve: sum of hourly 승차+하차 (transit.json) of stations within 600 m of the place
      polygon (nearest station within 1.5 km if none); weekday / weekend separately.
  F = street-footfall curve: 길단위인구-상권 (OA-15568, latest quarter) time bands
      (00-06, 06-11, 11-14, 14-17, 17-21, 21-24) of 상권 polygons overlapping the place, spread evenly
      over the hours of each band, area-weighted by overlap; weekday/weekend scaled by the
      day-of-week columns (mean Mon-Fri vs mean Sat-Sun relative to the 7-day mean).
  Each curve is divided by its max over both day types, combined 0.5*S + 0.5*F (or the one
  available) and re-scaled so that the max over weekday+weekend = 1 (weekday/weekend levels kept).
  base_people = peak hourly 승차+하차 of the included stations (people/hour; a scale reference,
  not an on-site head count).
Run after build_transit.py and build_alleys.py.
Run: python -P app/pipeline/build_profiles.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
from shapely.geometry import Polygon, Point
from shapely.ops import transform as shp_transform

BANDS = [("시간대_00_06_유동인구_수", range(0, 6)), ("시간대_06_11_유동인구_수", range(6, 11)),
         ("시간대_11_14_유동인구_수", range(11, 14)), ("시간대_14_17_유동인구_수", range(14, 17)),
         ("시간대_17_21_유동인구_수", range(17, 21)), ("시간대_21_24_유동인구_수", range(21, 24))]
DAYS_WD = ["월요일_유동인구_수", "화요일_유동인구_수", "수요일_유동인구_수", "목요일_유동인구_수", "금요일_유동인구_수"]
DAYS_WE = ["토요일_유동인구_수", "일요일_유동인구_수"]


def main():
    places = [p for p in read_json("places.json") if p["area"]]
    transit = read_json("transit.json")["subway"]
    alleys = read_json("alley_features_all.json")
    import pandas as pd
    fl = read_csv_path(RAW / "OA-15568" / "sheet.csv", low_memory=False)
    fl["상권_코드"] = fl["상권_코드"].astype(str)
    q = str(fl["기준_년분기_코드"].max())
    fl = fl[fl["기준_년분기_코드"].astype(str) == q].set_index("상권_코드")
    # 상권 polygons (full set) for overlap
    import build_alleys as BA
    geoms = BA.load_geoms()
    t5181 = transformer(4326, 5181)
    to_m = lambda g: shp_transform(lambda x, y, z=None: t5181.transform(x, y), g)
    geoms_m = {c: to_m(v["geom"]) for c, v in geoms.items()}

    out = {}
    for p in places:
        poly = Polygon([(ln, la) for la, ln in p["polygon"]])
        pm = to_m(poly)
        # --- subway
        near = []
        for s in transit:
            if not s["hourly"]:
                continue
            d = pm.distance(to_m(Point(s["lng"], s["lat"])))
            near.append((d, s))
        near.sort(key=lambda x: x[0])
        sts = [s for d, s in near if d <= 600] or [s for d, s in near[:1] if d <= 1500]
        S_wd = np.sum([s["hourly"]["weekday"] for s in sts], axis=0) if sts else None
        S_we = np.sum([s["hourly"]["weekend"] for s in sts], axis=0) if sts else None
        # --- footfall
        F_wd = np.zeros(24)
        F_we = np.zeros(24)
        used = []
        for code, gm in geoms_m.items():
            if code not in fl.index or not gm.intersects(pm):
                continue
            inter = gm.intersection(pm).area
            if inter <= 0:
                continue
            w = inter / gm.area
            r = fl.loc[code]
            mean7 = sum(float(r[c]) for c in DAYS_WD + DAYS_WE) / 7
            if mean7 <= 0:
                continue
            fwd = (sum(float(r[c]) for c in DAYS_WD) / 5) / mean7
            fwe = (sum(float(r[c]) for c in DAYS_WE) / 2) / mean7
            for col, hrs in BANDS:
                per = float(r[col]) / len(hrs) * w
                for h in hrs:
                    F_wd[h] += per * fwd
                    F_we[h] += per * fwe
            used.append(code)
        has_f = F_wd.sum() > 0
        parts_wd, parts_we, srcs = [], [], []
        if S_wd is not None and S_wd.max() > 0:
            m = max(S_wd.max(), S_we.max())
            parts_wd.append(S_wd / m)
            parts_we.append(S_we / m)
            srcs.append("subway")
        if has_f:
            m = max(F_wd.max(), F_we.max())
            parts_wd.append(F_wd / m)
            parts_we.append(F_we / m)
            srcs.append("footfall")
        if not parts_wd:
            continue
        wd = np.mean(parts_wd, axis=0)
        we = np.mean(parts_we, axis=0)
        m = max(wd.max(), we.max())
        wd, we = wd / m, we / m
        base = int(max(S_wd.max(), S_we.max())) if S_wd is not None else None
        out[p["code"]] = {
            "name": p["name"], "area": p["area"],
            "weekday": [round(float(x), 3) for x in wd], "weekend": [round(float(x), 3) for x in we],
            "base_people": base,
            "base_people_def": "주변 600m 지하철역 피크 시간 승하차 인원(명/시간)" if base else None,
            "stations": [s["name"] for s in sts], "alleys": used[:12], "quarter": q,
            "sources": srcs,
            "method": ("0.5*subway(OA-12252 2026-10 level, OA-12921 2025 weekday/weekend split, stations within 600m) "
                       "+ 0.5*footfall(OA-15568 %s time bands of overlapping 상권, day-of-week scaled); max=1" % q)
                      if len(srcs) == 2 else f"{srcs[0]} only; max=1",
        }
    write_json("hourly_profiles.json", out)
    print(f"profiles: {len(out)} / {len(places)} anchors;",
          {k: (v['sources'], v['base_people']) for k, v in list(out.items())[:5]})


if __name__ == "__main__":
    main()
