"""transit.json: subway stations (coords, lines, hourly ridership weekday/weekend, last train) + 따릉이.

Inputs (raw/):
  OA-21232 역사마스터 (station coordinates, WGS84)
  OA-12252 호선별 역별 시간대별 승하차 (monthly, all operators) -> level of the latest month
  OA-12921 서울교통공사 역별 일별 시간대별 승하차 (2025, daily)  -> weekday/weekend hourly ratio
  OA-15492 첫차·막차 (서울교통공사)                               -> last_train
  OA-13252 따릉이 대여소 정보 (latest xlsx, has 거치대 수)         -> bike
Hourly method: for each (line, station) the latest month's hourly 승차+하차 total T_h is split into
weekday wd_h and weekend/holiday we_h with r_h = we_h/wd_h measured on the 2025 daily file for that
station (서울교통공사 lines 1-8) or the system-wide 2025 ratio otherwise:
    wd_h = T_h / (W + N * r_h),  we_h = r_h * wd_h   (W/N = working / non-working days of the month)
Station value = sum over its lines.
Run: python -P app/pipeline/build_transit.py
"""
import calendar
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
import pandas as pd

WORK = PIPE / "work"
WORK.mkdir(exist_ok=True)

# Korean public holidays that fall on weekdays (weekends are non-working anyway)
HOLIDAYS = {
    # 2025
    "2025-01-01", "2025-01-27", "2025-01-28", "2025-01-29", "2025-01-30", "2025-03-03", "2025-05-05",
    "2025-05-06", "2025-06-03", "2025-06-06", "2025-08-15", "2025-10-03", "2025-10-06", "2025-10-07",
    "2025-10-08", "2025-10-09", "2025-12-25",
    # 2026
    "2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18", "2026-03-02", "2026-05-05", "2026-05-25",
    "2026-06-03", "2026-08-17", "2026-09-24", "2026-09-25", "2026-10-05", "2026-10-09",
    "2026-12-25",
}


def base_name(s: str) -> str:
    s = str(s).strip()
    s = re.sub(r"\(.*?\)", "", s).strip()
    if s.endswith("역") and len(s) > 2 and s not in ("서울역",):
        s = s[:-1]
    if s == "서울역":
        s = "서울"
    return s.replace(" ", "")


def line_id(s: str) -> str:
    s = str(s).replace(" ", "")
    m = re.match(r"^0?(\d)호선", s)
    if m:
        return m.group(1)
    if s.startswith("9호선"):
        return "9"
    if s in ("경부선", "경인선", "경원선", "장항선"):
        return "1"
    if s in ("경의선", "중앙선", "경의중앙선"):
        return "경의중앙"
    if s.startswith("공항철도"):
        return "공항철도"
    if s in ("분당선", "수인선", "수인분당선"):
        return "수인분당"
    if s.startswith("신분당"):
        return "신분당"
    if s.startswith("수도권광역급행"):
        return "GTX-A"
    if s in ("일산선",):
        return "3"
    if s in ("과천선", "안산선", "진접선"):
        return "4"
    if s in ("별내선",):
        return "8"
    return s.replace("선", "")


def nonworking(d: date) -> bool:
    return d.weekday() >= 5 or d.isoformat() in HOLIDAYS


def hour_cols_12252(cols):
    out = {}
    for c in cols:
        m = re.match(r"(\d\d)시-(\d\d)시\s*(승차|하차)인원", c)
        if m:
            out.setdefault(int(m.group(1)) % 24, []).append(c)
    return out


def hour_cols_12921(cols):
    out = {}
    for c in cols:
        if c.startswith("06시이전"):
            out[5] = c
        elif c.startswith("24시이후"):
            out[0] = c
        else:
            m = re.match(r"(\d\d)-(\d\d)시간대", c)
            if m:
                out[int(m.group(1))] = c
    return out


def ratios_2025():
    f = next((RAW / "OA-12921").glob("*일별 시간대별 승하차인원_2025*.csv"))
    df = read_csv_path(f, low_memory=False)
    hc = hour_cols_12921(df.columns)
    df["date"] = pd.to_datetime(df["수송일자"]).dt.date
    df["nw"] = df["date"].map(nonworking)
    df["key"] = [f"{line_id(l)}|{base_name(n)}" for l, n in zip(df["호선"], df["역명"])]
    hours = sorted(hc)
    # daily totals (승차+하차) per station-line per day
    g = df.groupby(["key", "date", "nw"])[[hc[h] for h in hours]].sum().reset_index()
    prof = g.groupby(["key", "nw"])[[hc[h] for h in hours]].mean()
    ratios = {}
    for key in g["key"].unique():
        try:
            wd = prof.loc[(key, False)].values
            we = prof.loc[(key, True)].values
        except KeyError:
            continue
        r = np.ones(24)
        for i, h in enumerate(hours):
            r[h] = we[i] / wd[i] if wd[i] > 0 else 1.0
        ratios[key] = r
    tot_wd = prof.xs(False, level="nw").sum().values
    tot_we = prof.xs(True, level="nw").sum().values
    sysr = np.ones(24)
    for i, h in enumerate(hours):
        sysr[h] = tot_we[i] / tot_wd[i] if tot_wd[i] > 0 else 1.0
    print(f"2025 weekday/weekend ratios: {len(ratios)} station-lines (file {f.name})")
    return ratios, sysr


def monthly_levels():
    df = read_csv_path(RAW / "OA-12252" / "sheet.csv", low_memory=False)
    month = str(df["사용월"].max())
    df = df[df["사용월"].astype(str) == month]
    hc = hour_cols_12252(df.columns)
    lv = {}
    for _, r in df.iterrows():
        key = f"{line_id(r['호선명'])}|{base_name(r['지하철역'])}"
        arr = lv.setdefault(key, np.zeros(24))
        for h, cs in hc.items():
            arr[h] += sum(float(r[c] or 0) for c in cs)
    y, m = int(month[:4]), int(month[4:])
    ndays = calendar.monthrange(y, m)[1]
    N = sum(1 for d in range(1, ndays + 1) if nonworking(date(y, m, d)))
    W = ndays - N
    print(f"monthly levels: {len(lv)} station-lines for {month} (W={W}, N={N})")
    return lv, month, W, N


def last_trains():
    df = read_csv_path(RAW / "OA-15492" / "sheet.csv", dtype=str)
    out = defaultdict(lambda: {"weekday": [], "saturday": [], "holiday": []})
    dmap = {"1": "weekday", "2": "saturday", "3": "holiday"}
    for _, r in df.iterrows():
        t = str(r["막차시간"]).strip().split(".")[0].zfill(6)
        hh, mm = int(t[:2]), int(t[2:4])
        key = f"{line_id(r['호선'])}|{base_name(r['전철역명'])}"
        out[key][dmap.get(str(r["요일"]).strip(), "weekday")].append(
            {"t": hh * 60 + mm, "to": str(r["막차도착역명"]).strip()})
    return out


def fmt_min(t):
    return f"{(t // 60) % 24:02d}:{t % 60:02d}"


def build_subway():
    st = read_csv_path(RAW / "OA-21232" / "sheet.csv")
    st["area"] = [area_of(a, b) for a, b in zip(st["위도"], st["경도"])]
    st = st[st["area"].notna()].copy()
    st["base"] = st["역사명"].map(base_name)
    st["line"] = st["호선"].map(line_id)
    ratios, sysr = ratios_2025()
    lv, month, W, N = monthly_levels()
    lt = last_trains()
    groups = defaultdict(list)
    for _, r in st.iterrows():
        groups[(r["base"], r["area"])].append(r)
    out = []
    for (bname, area), rows in sorted(groups.items()):
        lines = sorted({r["line"] for r in rows}, key=lambda x: (not x.isdigit(), x))
        wd = np.zeros(24)
        we = np.zeros(24)
        have = []
        src = []
        for ln in lines:
            key = f"{ln}|{bname}"
            if key not in lv:
                continue
            T = lv[key]
            r = ratios.get(key)
            src.append("station" if r is not None else "system")
            r = r if r is not None else sysr
            w = T / (W + N * r)
            wd += w
            we += r * w
            have.append(ln)
        hourly = None
        if have:
            hourly = {"weekday": [int(round(x)) for x in wd], "weekend": [int(round(x)) for x in we]}
        last = []
        last_we = []
        for ln in lines:
            d = lt.get(f"{ln}|{bname}")
            if d:
                last += d["weekday"]
                last_we += d["holiday"] or d["saturday"]
        lat = float(np.mean([r["위도"] for r in rows]))
        lng = float(np.mean([r["경도"] for r in rows]))
        out.append({
            "name": bname, "lines": lines, "lat": r6(lat), "lng": r6(lng), "area": area,
            "hourly": hourly,
            "hourly_lines": have,  # lines included in the hourly sum
            "hourly_ratio_source": src,
            "last_train": fmt_min(max(x["t"] for x in last)) if last else None,
            "last_train_weekend": fmt_min(max(x["t"] for x in last_we)) if last_we else None,
            "last_trains": [{"to": x["to"], "time": fmt_min(x["t"])} for x in sorted(last, key=lambda x: x["t"])][:8] or None,
            "station_ids": [str(r["역사_ID"]) for r in rows],
        })
    print(f"subway stations in areas: {len(out)}, with hourly: {sum(1 for s in out if s['hourly'])}, "
          f"with last train: {sum(1 for s in out if s['last_train'])}")
    meta = {"month": month, "working_days": W, "nonworking_days": N}
    (WORK / "transit_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return out


def build_bike():
    f = sorted((RAW / "OA-13252").glob("*.xlsx"))[-1]
    x = pd.read_excel(f, header=None)
    out = []
    for _, r in x.iterrows():
        try:
            no = int(r[0])
            lat, lng = float(r[4]), float(r[5])
        except Exception:
            continue
        if not (37.3 < lat < 37.8):
            continue
        area = area_of(lat, lng)
        if not area:
            continue
        racks = 0
        anyv = False
        for c in (7, 8):
            try:
                v = float(r[c])
                if not np.isnan(v):
                    racks += int(v)
                    anyv = True
            except Exception:
                pass
        out.append({"id": f"OA13252-{no}", "name": str(r[1]).strip(), "lat": r6(lat), "lng": r6(lng),
                    "area": area, "racks": racks if anyv else None})
    print(f"bike stations in areas: {len(out)} (file {f.name})")
    return out, f.name


def main():
    subway = build_subway()
    bike, bike_file = build_bike()
    write_json("transit.json", {"subway": subway, "bike": bike})
    m = json.loads((WORK / "transit_meta.json").read_text())
    m["bike_file"] = bike_file
    (WORK / "transit_meta.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
