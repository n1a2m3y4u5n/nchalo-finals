"""alleys.json (target-area 상권 with polygons) + alley_features_all.json (all Seoul 상권, centroid only).

Inputs (raw/):
  OA-15560 상권 영역 shp (EPSG:5181 per .prj)      -> geometry, type, 구/행정동
  OA-15572 추정매출-상권 sheet (latest quarter)      -> sales_*, category_sales
  OA-15577 점포-상권 sheet                           -> stores, night_stores, open/close rate
  OA-15568 길단위인구-상권 sheet                     -> footfall_*
  OA-15584 상주인구-상권 / OA-15569 직장인구-상권    -> residential_ratio
  work/sdot_night.json (build_noise.py, optional)    -> noise_db_night
Run: python -P app/pipeline/build_alleys.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
import pandas as pd
from shapely.geometry import shape as shp_shape, Point
from shapely.ops import transform as shp_transform

WORK = PIPE / "work"
WORK.mkdir(exist_ok=True)

FOOD = ["한식음식점", "중식음식점", "일식음식점", "양식음식점", "제과점", "패스트푸드점",
        "치킨전문점", "분식전문점", "호프-간이주점", "커피-음료"]
CATEGORY_KEYS = FOOD + ["편의점", "노래방"]
TYPE_ORDER = {"골목상권": 0, "발달상권": 1, "전통시장": 2, "관광특구": 3}
# 야간 객단가(E1 research/impact/econ/scripts/01_avg_ticket.py 와 같은 정의): 외식업 10개 업종(CS100001~CS100010)
# 21~24시 매출 금액 합 ÷ 21~24시 매출 건수 합. 원자료 열 '시간대_건수~24_매출_건수'가 21~24시 건수다.
FOOD_CODES = {f"CS1000{i:02d}" for i in range(1, 11)}
TICKET_AMT, TICKET_CNT = "시간대_21~24_매출_금액", "시간대_건수~24_매출_건수"


def load_geoms():
    z = RAW / "OA-15560" / "서울시 상권분석서비스(영역-상권).zip"
    files = extract_zip(z, z.parent / "x")
    shp = [p for p in files if p.suffix.lower() == ".shp"][0]
    crs = read_prj_crs(shp.with_suffix(".prj"))  # Korea_2000_Korea_Central_Belt == EPSG:5181
    epsg = crs.to_epsg() if crs is not None else None
    tf = transformer(epsg or crs.to_wkt())
    r = shp_reader(shp)
    out = {}
    for i in range(len(r)):
        rec = r.record(i).as_dict()
        g_tm = shp_shape(r.shape(i).__geo_interface__)
        if not g_tm.is_valid:
            g_tm = g_tm.buffer(0)
        g = shp_transform(lambda x, y, z=None: tf.transform(x, y), g_tm)
        c = g.centroid if g.centroid.within(g) else g.representative_point()
        out[str(rec["TRDAR_CD"])] = {
            "code": str(rec["TRDAR_CD"]), "name": rec["TRDAR_CD_N"], "type": rec["TRDAR_SE_1"],
            "district": rec["SIGNGU_CD_"], "district_code": str(rec["SIGNGU_CD"]),
            "dong": rec["ADSTRD_CD_"], "dong_code": str(rec["ADSTRD_CD"]),
            "area_m2": int(rec["RELM_AR"]) if rec["RELM_AR"] else int(g_tm.area),
            "geom": g, "lat": c.y, "lng": c.x,
        }
    print(f"상권 polygons: {len(out)} (crs EPSG:{epsg})")
    return out


def sheet(inf_id):
    df = read_csv_path(RAW / inf_id / "sheet.csv", low_memory=False)
    df["상권_코드"] = df["상권_코드"].astype(str)
    df["기준_년분기_코드"] = df["기준_년분기_코드"].astype(str)
    return df


def safe_div(a, b):
    try:
        if a is None or b is None or (isinstance(b, float) and np.isnan(b)) or b == 0:
            return None
        v = float(a) / float(b)
        return None if np.isnan(v) else round(v, 4)
    except Exception:
        return None


def num(x):
    if x is None:
        return None
    try:
        if isinstance(x, float) and np.isnan(x):
            return None
        return int(round(float(x)))
    except Exception:
        return None


def build():
    geoms = load_geoms()
    sales = sheet("OA-15572")
    stores = sheet("OA-15577")
    flpop = sheet("OA-15568")
    resid = sheet("OA-15584")
    work = sheet("OA-15569")
    quarters = [set(d["기준_년분기_코드"]) for d in (sales, stores, flpop, resid, work)]
    q = max(set.intersection(*quarters))
    q_prev = str(int(q) - 10)  # same quarter one year earlier
    print("latest common quarter:", q, "prev-year:", q_prev)

    # ---- sales
    s = sales[sales["기준_년분기_코드"] == q]
    g = s.groupby("상권_코드")
    sales_tot = g["당월_매출_금액"].sum()
    s2124 = g["시간대_21~24_매출_금액"].sum()
    s0006 = g["시간대_00~06_매출_금액"].sum()
    s1721 = g["시간대_17~21_매출_금액"].sum()
    s_we = g["주말_매출_금액"].sum()
    s_2030 = g["연령대_20_매출_금액"].sum() + g["연령대_30_매출_금액"].sum()
    food = s[s["서비스_업종_코드_명"].isin(FOOD)].groupby("상권_코드")
    food_tot = food["당월_매출_금액"].sum()
    food_2124 = food["시간대_21~24_매출_금액"].sum()
    cat = s[s["서비스_업종_코드_명"].isin(CATEGORY_KEYS)].pivot_table(
        index="상권_코드", columns="서비스_업종_코드_명", values="당월_매출_금액", aggfunc="sum")
    fc = s[s["서비스_업종_코드"].isin(FOOD_CODES)].groupby("상권_코드")
    ticket_amt, ticket_cnt = fc[TICKET_AMT].sum(), fc[TICKET_CNT].sum()
    last4 = sorted(x for x in sales["기준_년분기_코드"].unique() if x <= q)[-4:]   # E1 대상 골목 표의 최근 4개 분기 합산
    f4 = sales[sales["기준_년분기_코드"].isin(last4) & sales["서비스_업종_코드"].isin(FOOD_CODES)].groupby("상권_코드")
    ticket_amt4, ticket_cnt4 = f4[TICKET_AMT].sum(), f4[TICKET_CNT].sum()
    print("night ticket quarters:", q, "/ last4", last4)
    sp = sales[sales["기준_년분기_코드"] == q_prev].groupby("상권_코드")
    prev_tot = sp["당월_매출_금액"].sum()
    prev_2124 = sp["시간대_21~24_매출_금액"].sum()

    # ---- stores
    t = stores[stores["기준_년분기_코드"] == q]
    gt = t.groupby("상권_코드")
    st_tot = gt["전체_점포_수"].sum()
    st_fr = gt["프랜차이즈_점포_수"].sum()
    st_open = gt["개업_점포_수"].sum()
    st_close = gt["폐업_점포_수"].sum()
    st_night = t[t["서비스_업종_코드_명"].isin(FOOD)].groupby("상권_코드")["전체_점포_수"].sum()
    st_bar = t[t["서비스_업종_코드_명"] == "호프-간이주점"].groupby("상권_코드")["전체_점포_수"].sum()

    # ---- footfall
    f = flpop[flpop["기준_년분기_코드"] == q].set_index("상권_코드")
    # ---- residents / workers
    rr = resid[resid["기준_년분기_코드"] == q].set_index("상권_코드")["총_상주인구_수"]
    ww = work[work["기준_년분기_코드"] == q].set_index("상권_코드")["총_직장_인구_수"]

    # ---- optional noise
    noise = {}
    nf = WORK / "sdot_night.json"
    sensors = []
    if nf.exists():
        sensors = json.loads(nf.read_text(encoding="utf-8"))["sensors"]

    codes = sorted(set(geoms) | set(sales_tot.index) | set(st_tot.index))
    rows = []
    for code in codes:
        geo = geoms.get(code)
        if geo is None:
            continue  # sheet code without polygon (should not happen)
        def gv(series, default=None):
            return series.get(code, default) if series is not None else default
        tot = gv(sales_tot)
        fl = f.loc[code] if code in f.index else None
        res = gv(rr)
        wk = gv(ww)
        cs = {}
        if code in cat.index:
            for k in CATEGORY_KEYS:
                v = cat.loc[code].get(k) if k in cat.columns else None
                if v is not None and not (isinstance(v, float) and np.isnan(v)):
                    cs[k] = int(v)
        row = {
            "code": code, "name": geo["name"], "type": geo["type"],
            "district": geo["district"], "dong": geo["dong"], "dong_code": geo["dong_code"],
            "area": area_of(geo["lat"], geo["lng"]),
            "lat": r6(geo["lat"]), "lng": r6(geo["lng"]), "area_m2": geo["area_m2"],
            "quarter": q,
            "stores": num(gv(st_tot)), "night_stores": num(gv(st_night, 0 if code in st_tot.index else None)),
            "bar_stores": num(gv(st_bar, 0 if code in st_tot.index else None)),
            "franchise_share": safe_div(gv(st_fr), gv(st_tot)),
            "open_rate": safe_div(gv(st_open), gv(st_tot)), "close_rate": safe_div(gv(st_close), gv(st_tot)),
            "sales_total": num(tot), "sales_21_24": num(gv(s2124)), "sales_00_06": num(gv(s0006)),
            "sales_17_21": num(gv(s1721)),
            "night_sales_share": safe_div(gv(s2124), tot),
            "food_sales_total": num(gv(food_tot)), "food_night_sales_share": safe_div(gv(food_2124), gv(food_tot)),
            "food_ticket_21_24": num(safe_div(gv(ticket_amt), gv(ticket_cnt))),
            "food_tx_21_24": num(gv(ticket_cnt)),
            "food_ticket_21_24_4q": num(safe_div(gv(ticket_amt4), gv(ticket_cnt4))),
            "food_tx_21_24_4q": num(gv(ticket_cnt4)),
            "weekend_sales_share": safe_div(gv(s_we), tot), "sales_2030_share": safe_div(gv(s_2030), tot),
            "sales_total_prev_year": num(gv(prev_tot)),
            "night_sales_share_prev_year": safe_div(gv(prev_2124), gv(prev_tot)),
            "footfall_total": num(fl["총_유동인구_수"]) if fl is not None else None,
            "footfall_21_24": num(fl["시간대_21_24_유동인구_수"]) if fl is not None else None,
            "footfall_00_06": num(fl["시간대_00_06_유동인구_수"]) if fl is not None else None,
            "night_footfall_share": safe_div(fl["시간대_21_24_유동인구_수"], fl["총_유동인구_수"]) if fl is not None else None,
            "footfall_2030_share": safe_div(fl["연령대_20_유동인구_수"] + fl["연령대_30_유동인구_수"], fl["총_유동인구_수"]) if fl is not None else None,
            "footfall_weekend_share": safe_div(fl["토요일_유동인구_수"] + fl["일요일_유동인구_수"], fl["총_유동인구_수"]) if fl is not None else None,
            "category_sales": cs,
            "residents": num(res), "workers": num(wk),
            "residential_ratio": safe_div(res, (res or 0) + (wk or 0)) if (res is not None or wk is not None) else None,
            "noise_db_night": None,
        }
        if sensors:
            row["noise_db_night"] = noise_for(geo, sensors)
        rows.append((row, geo))

    feats = [dict(r) for r, _ in rows]
    write_json("alley_features_all.json", feats)
    alleys = []
    for r, geo in rows:
        if r["area"] is None:
            continue
        a = dict(r)
        a["polygon"] = simplify_ring_latlng(list(largest_polygon(geo["geom"]).exterior.coords), 60)
        alleys.append(a)
    alleys.sort(key=lambda a: (a["area"], TYPE_ORDER.get(a["type"], 9), a["code"]))
    write_json("alleys.json", alleys)
    by = {}
    for a in alleys:
        by.setdefault(a["area"], {}).setdefault(a["type"], 0)
        by[a["area"]][a["type"]] += 1
    print("alleys per area/type:", by)
    print("all-Seoul features:", len(feats), "with sales:", sum(1 for x in feats if x["sales_total"]),
          "with noise:", sum(1 for x in feats if x["noise_db_night"] is not None))
    return alleys


def noise_for(geo, sensors, max_m=300):
    """Mean night noise of S-DoT sensors inside the polygon; else nearest sensor within 300 m."""
    g = geo["geom"]
    inside = [s["noise_db_night"] for s in sensors if g.contains(Point(s["lng"], s["lat"]))]
    if inside:
        return round(float(np.mean(inside)), 1)
    best, bd = None, 1e9
    for s in sensors:
        d = haversine_m(geo["lat"], geo["lng"], s["lat"], s["lng"])
        if d < bd:
            best, bd = s, d
    if best is not None and bd <= max_m + (geo["area_m2"] ** 0.5) / 2:
        return round(float(best["noise_db_night"]), 1)
    return None


if __name__ == "__main__":
    build()
