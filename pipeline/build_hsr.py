"""고속철도(KTX) 하행 시간표·운임 → data/hsr_lasttrains.json (#628).

원본(공공데이터포털 파일데이터, (주)에스알 '열차운임 및 시간표', 데이터 15154727, 이용허락범위 제한 없음):
  시간표 '시간표(2026.9.1.).xlsx'  https://www.srail.or.kr/cms/attach/download.do?pageId=TK0402050000&atchNo=29
  운임표 '운임표(2026.9.1.).xls'   https://www.srail.or.kr/cms/attach/download.do?pageId=TK0402050000&atchNo=28
사용: python -m pipeline.build_hsr 시간표.xlsx 운임표.xls [--coords coords.json]
시각·운임은 원본 값 그대로이고(없는 값은 지어내지 않는다), 서울 방면 출발(하행)만 담는다.
자정을 넘는 정차는 그 열차 출발일 기준 분(1440 이상)으로 둔다. 00:00:00 은 '정차 안 함'이다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "hsr_lasttrains.json"
DAYS = "월화수목금토일"
SEOUL_AREA = ["행신", "서울", "용산", "영등포", "광명", "수서", "청량리", "수원", "상봉", "판교(경기)"]


def _mins(v):
    if isinstance(v, dt.datetime):
        v = v.time()
    if isinstance(v, dt.time):
        return v.hour * 60 + v.minute if (v.hour or v.minute) else None
    if isinstance(v, str) and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", v.strip()):
        h, m = v.strip().split(":")[:2]
        return int(h) * 60 + int(m) if (int(h) or int(m)) else None
    return None


def _days(note: str):
    note = (note or "").strip()
    if note in ("매일", ""):
        return list(DAYS) if note else None
    if re.fullmatch(f"[{DAYS}]+", note):
        return [c for c in DAYS if c in note]
    return None


def parse_timetable(path: str) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    trains = []
    for ws in wb:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        hdr = next((i for i, r in enumerate(rows) if "열차번호" in r), None)
        if hdr is None:
            continue
        h = rows[hdr]
        c0 = h.index("열차번호")
        end = next(j for j in range(c0, len(h)) if h[j] == "비고")      # 하행 블록: 첫 '비고'까지
        names = [str(x).strip() if x else "" for x in h[c0 + 2:end]]
        for r in rows[hdr + 1:]:
            no = str(r[c0]).strip() if r[c0] is not None else ""
            if not no.isdigit():
                continue
            kind = str(r[c0 + 1] or "").strip()
            stops, prev = [], -1
            for nm, v in zip(names, r[c0 + 2:end]):
                m = _mins(v)
                if m is None or not nm:
                    continue
                while m < prev:
                    m += 1440
                prev = m
                stops.append([nm, m])
            if len(stops) < 2:
                continue
            note = str(r[end] or "").strip()
            trains.append({"no": no, "kind": kind, "line": ws.title, "note": note, "days": _days(note), "stops": stops})
    return trains


def parse_fares(path: str, stations: set[str]) -> list[dict]:
    """운임표 시트 → [{route, stations, fare{출발: {도착: 일반실 운임}}}]. 출발은 서울 방면 역(SEOUL_AREA)만."""
    import xlrd
    wb = xlrd.open_workbook(path)
    out = []
    for sh in wb.sheets():
        fare, st = {}, set()
        for r in range(sh.nrows):
            row = [c.value for c in sh.row(r)]
            if len(row) > 3 and isinstance(row[3], float) and row[1] and row[2]:
                a, b = str(row[1]).strip(), str(row[2]).strip()
                st.update((a, b))
                if a in SEOUL_AREA:
                    fare.setdefault(a, {})[b] = int(row[3])
        if fare:
            out.append({"route": sh.name.strip(), "stations": sorted(st), "fare": fare})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("timetable")
    ap.add_argument("fares")
    ap.add_argument("--coords", help="역 좌표 JSON({역: [lat,lng]}) — 있으면 그대로 담는다")
    a = ap.parse_args(argv)
    trains = parse_timetable(a.timetable)
    stations = {s for t in trains for s, _ in t["stops"]}
    doc = {
        "source": {"name": "(주)에스알 열차운임 및 시간표", "portal": "https://www.data.go.kr/data/15154727/fileData.do",
                   "license": "이용허락범위 제한 없음", "timetable_file": "시간표(2026.9.1.).xlsx",
                   "fare_file": "운임표(2026.9.1.).xls", "effective": "2026-09-01",
                   "note": "서울 방면 출발(하행) 열차만. 시각은 분(0~1439 당일, 1440 이상은 자정 넘김). 운임은 일반실 운임(원)."},
        "trains": trains,
        "fares": parse_fares(a.fares, stations),
    }
    if a.coords:
        doc["coords"] = json.loads(Path(a.coords).read_text(encoding="utf-8"))
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"trains={len(trains)} stations={len(stations)} fare_sheets={len(doc['fares'])} -> {OUT}")


if __name__ == "__main__":
    sys.exit(main())
