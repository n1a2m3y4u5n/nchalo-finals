"""OA-12921(2023~2025) 원본에서 분석 대상 역만 뽑아 out/subway_hourly_selected.csv 로 저장.

원본: app/pipeline/raw/OA-12921/OA-12921_seq45_2023.csv, research/evidence/raw/OA-12921_seq44.csv(2024),
      research/evidence/raw/OA-12921_seq46.csv(2025). cp949. 읽기만 한다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pandas as pd  # noqa: E402

from common import HOURS, RAW_12921, STATIONS, tidy_path

rows = []
for year, path in RAW_12921.items():
    df = pd.read_csv(path, encoding="cp949")
    cols = list(df.columns)
    date_c, line_c, name_c, kind_c = cols[1], cols[2], cols[4], cols[5]
    hour_cols = cols[6:26]
    assert len(hour_cols) == 20, hour_cols
    df[name_c] = df[name_c].astype(str).str.split("(").str[0].str.strip()
    df[line_c] = df[line_c].astype(str).str.strip()
    keep = set(STATIONS.values())
    m = [(n, l) in keep for n, l in zip(df[name_c], df[line_c])]
    sub = df.loc[m, [date_c, line_c, name_c, kind_c, *hour_cols]].copy()
    sub.columns = ["date", "line", "name", "kind", *HOURS]
    sub["kind"] = sub["kind"].map({"승차": "on", "하차": "off"})
    inv = {v: k for k, v in STATIONS.items()}
    sub["station"] = [inv[(n, l)] for n, l in zip(sub["name"], sub["line"])]
    sub["date"] = pd.to_datetime(sub["date"])
    rows.append(sub[["date", "station", "kind", *HOURS]])
    print(year, len(sub), sub["station"].nunique(), "stations")

out = pd.concat(rows, ignore_index=True)
out = out.groupby(["date", "station", "kind"], as_index=False)[HOURS].sum()
out.to_csv(tidy_path(), index=False, encoding="utf-8")
print("saved", tidy_path(), out.shape)
