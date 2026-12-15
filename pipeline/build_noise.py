"""S-DoT (OA-15969) night-time noise per sensor -> pipeline/work/sdot_night.json (used by build_alleys).

Night = measurement hours 22,23,0..5 (KST). Value = mean of the sensor's "소음 평균(dB)" readings.
One week of data (latest weekly csv in raw/OA-15969) is used.
Run: python -P app/pipeline/build_noise.py
"""
import csv
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import *  # noqa

import numpy as np
import pandas as pd

WORK = PIPE / "work"
WORK.mkdir(exist_ok=True)


def main():
    d = RAW / "OA-15969"
    weeks = sorted(d.glob("S-DoT_NATURE_*.csv"))
    if not weeks:
        print("no S-DoT csv; skip")
        return
    loc = pd.read_excel(next(d.glob("*설치 위치정보*.xlsx")))
    loc.columns = [str(c).strip() for c in loc.columns]
    sercol = [c for c in loc.columns if c.startswith("모델 시리얼")][0]
    pos = {}
    for _, r in loc.iterrows():
        try:
            lat, lng = float(r["위도"]), float(r["경도"])
        except Exception:
            continue
        for c in [sercol, "변경 전 시리얼", "변경 전 시리얼(데이터 상 표기)"]:
            v = r.get(c)
            if isinstance(v, str) and v.strip():
                pos[v.strip()] = (lat, lng, str(r.get("주소", "")))
    acc = {}
    period = []
    for wk in weeks[-1:]:
        period.append(wk.stem.replace("S-DoT_NATURE_", ""))
        raw = wk.read_bytes()
        text = detect_decode(raw)
        rd = csv.reader(io.StringIO(text))
        header = next(rd)
        i_ser, i_t, i_n = header.index("시리얼"), header.index("측정시간"), header.index("소음 평균(dB)")
        for row in rd:
            if len(row) <= i_n:
                continue
            v = row[i_n].strip().rstrip(".")
            if not v:
                continue
            try:
                hh = int(row[i_t][11:13])
                val = float(v)
            except Exception:
                continue
            if hh in (22, 23, 0, 1, 2, 3, 4, 5) and 20 <= val <= 120:
                a = acc.setdefault(row[i_ser].strip(), [0.0, 0])
                a[0] += val
                a[1] += 1
    sensors = []
    miss = 0
    for ser, (s, n) in acc.items():
        if ser not in pos:
            miss += 1
            continue
        lat, lng, addr = pos[ser]
        if n >= 20:
            sensors.append({"serial": ser, "lat": r6(lat), "lng": r6(lng), "noise_db_night": round(s / n, 1), "n": n})
    out = {"period": period, "night_hours": [22, 23, 0, 1, 2, 3, 4, 5], "sensors": sensors}
    (WORK / "sdot_night.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    vals = [x["noise_db_night"] for x in sensors]
    print(f"S-DoT night noise: {len(sensors)} sensors (no location: {miss}), "
          f"median {np.median(vals):.1f} dB, period {period}")


if __name__ == "__main__":
    main()
