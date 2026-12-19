"""상권 영역(OA-15560) DBF reader and venue coordinates."""
import struct

import numpy as np
import pandas as pd
from pyproj import Transformer

from common import RAW

AREA_DBF = RAW / "OA-15560" / "area.dbf"  # 서울시 상권분석서비스(영역-상권).dbf, EPSG:5181

# Venue reference points (WGS84, approximate centre of the venue; checked against nearby 상권 names)
VENUES = {
    "잠실종합운동장": (37.5145, 127.0730),   # 잠실야구장~주경기장 사이
    "올림픽공원(KSPO돔)": (37.5194, 127.1273),
    "서울월드컵경기장": (37.5683, 126.8972),
    "여의도한강공원": (37.5280, 126.9325),   # 여의나루역 앞 물빛광장 일대
    "고척스카이돔": (37.4982, 126.8671),     # 참고용(역 분석에는 없음)
}
MAIN_VENUES = ["잠실종합운동장", "올림픽공원(KSPO돔)", "서울월드컵경기장", "여의도한강공원"]

TO_WGS = Transformer.from_crs("EPSG:5181", "EPSG:4326", always_xy=True)
TO_TM = Transformer.from_crs("EPSG:4326", "EPSG:5181", always_xy=True)


def read_dbf(path=AREA_DBF):
    b = path.read_bytes()
    n = struct.unpack("<I", b[4:8])[0]
    hl, rl = struct.unpack("<HH", b[8:12])
    fields, p = [], 32
    while b[p] != 0x0D:
        fields.append((b[p:p + 11].split(b"\0")[0].decode(), chr(b[p + 11]), b[p + 16]))
        p += 32
    rows = []
    for r in range(n):
        rec = b[hl + r * rl: hl + (r + 1) * rl]
        if rec[:1] == b"*":
            continue
        o, out = 1, {}
        for name, t, ln in fields:
            v = rec[o:o + ln].decode("utf-8", errors="replace").strip()
            out[name] = float(v) if t == "N" and v else v
            o += ln
        rows.append(out)
    return pd.DataFrame(rows)


def load_areas():
    a = read_dbf().rename(columns={
        "TRDAR_SE_C": "type_cd", "TRDAR_SE_1": "type", "TRDAR_CD": "code", "TRDAR_CD_N": "name",
        "XCNTS_VALU": "x", "YDNTS_VALU": "y", "SIGNGU_CD_": "gu", "ADSTRD_CD_": "dong", "RELM_AR": "area_m2"})
    a["code"] = a["code"].astype(str)
    lon, lat = TO_WGS.transform(a["x"].values, a["y"].values)
    a["lon"], a["lat"] = lon, lat
    for v, (vlat, vlon) in VENUES.items():
        vx, vy = TO_TM.transform(vlon, vlat)
        a[f"d_{v}"] = np.hypot(a["x"] - vx, a["y"] - vy)
    dcols = [f"d_{v}" for v in MAIN_VENUES]
    a["nearest_venue"] = a[dcols].idxmin(axis=1).str[2:]
    a["dist_nearest_m"] = a[dcols].min(axis=1)
    return a
