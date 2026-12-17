"""'10.6배' 재계산과 조건별 민감도 (#199, #100). 실행: python -m ml.recompute_10_6 [OA-12921 2025 CSV 경로]

원자료: 서울교통공사 2025년 역별 일별 시간대별 승하차인원(서울시 OA-12921, cp949 CSV).
경로를 주지 않으면 공개 파일을 내려받는다(약 25MB). 확인한 파일 SHA256 은 아래 EXPECTED_SHA256.

발표 문장(기준): 2025년 공휴일을 뺀 화~금, 2호선 종합운동장역 21~23시(21시대+22시대) 승차 중앙값,
4~9월 ÷ 1·2·11·12월 = 9,279 ÷ 878 = 10.568배.
아래는 같은 자료로 기간·요일·통계량·행사 밤 기준을 바꾼 값이다. 결과는 ml/models/recompute_10_6.json.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "models" / "recompute_10_6.json"
EXPECTED_SHA256 = "99591265daf498015499f03913cd3253a57c3ff976ae182f9c4af89fcca4e5ba"
URL = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false"
# engine/linger.py HOLIDAYS[2025] 와 같은 표(코드 import 대신 값만 옮김)
HOLIDAYS_2025 = {"2025-01-01", "2025-01-27", "2025-01-28", "2025-01-29", "2025-01-30", "2025-03-01", "2025-03-03",
                 "2025-05-05", "2025-05-06", "2025-06-03", "2025-06-06", "2025-08-15", "2025-10-03", "2025-10-05",
                 "2025-10-06", "2025-10-07", "2025-10-08", "2025-10-09", "2025-12-25"}
DAYS = [date(2025, 1, 1) + timedelta(days=i) for i in range(365)]


def load(path: str | None) -> tuple[bytes, str]:
    if path:
        content = Path(path).read_bytes()
    else:
        req = Request(URL, data=b"infId=OA-12921&seqNo=&seq=46&infSeq=1", headers={
            "User-Agent": "Mozilla/5.0", "Referer": "https://data.seoul.go.kr/dataList/OA-12921/F/1/datasetView.do"})
        with urlopen(req, timeout=180) as r:
            content = r.read()
    return content, hashlib.sha256(content).hexdigest()


def station_2123(content: bytes, line: str, name_prefix: str) -> np.ndarray:
    """그 역의 날짜별 21시대+22시대 승차(365개). 열 22·23 = 21-22시간대, 22-23시간대."""
    out = {}
    for r in csv.reader(io.StringIO(content.decode("cp949"), newline="")):
        if len(r) > 23 and r[2] == line and r[4].startswith(name_prefix) and r[5] == "승차":
            out[r[1]] = int(r[22]) + int(r[23])
    assert len(out) == 365, f"{line} {name_prefix}: {len(out)}일"
    return np.array([out[d.isoformat()] for d in DAYS], dtype=float)


def event_flags(venue: str) -> np.ndarray:
    s = json.loads((ROOT / "data" / "linger.json").read_text(encoding="utf-8"))["venues"][venue]["daily"]["2025"]
    assert s["start"] == "2025-01-01"
    return np.array([(p or 0) >= 0.5 for p in s["p"][:365]])


def mask(weekdays=(1, 2, 3, 4), months=None, holidays=False):
    return np.array([(d.weekday() in weekdays) and (holidays or d.isoformat() not in HOLIDAYS_2025)
                     and (months is None or d.month in months) for d in DAYS])


def row(label, x, a, b, stat=np.median):
    va, vb = float(stat(x[a])), float(stat(x[b]))
    return {"조건": label, "n_a": int(a.sum()), "n_b": int(b.sum()), "a": round(va), "b": round(vb),
            "배수": round(va / vb, 2) if vb else None}


def main():
    content, sha = load(sys.argv[1] if len(sys.argv) > 1 else None)
    x = station_2123(content, "2호선", "종합운동장")
    SEASON, OFF = (4, 5, 6, 7, 8, 9), (1, 2, 11, 12)
    ev = event_flags("POI109")
    tf = mask()
    rows = [
        row("기준: 화~금·공휴일 제외, 4~9월 ÷ 1·2·11·12월, 중앙값", x, mask(months=SEASON), mask(months=OFF)),
        row("평균으로", x, mask(months=SEASON), mask(months=OFF), np.mean),
        row("4~10월 ÷ 11~3월", x, mask(months=(4, 5, 6, 7, 8, 9, 10)), mask(months=(11, 12, 1, 2, 3))),
        row("월~일 전부(공휴일 제외)", x, mask(range(7), SEASON), mask(range(7), OFF)),
        row("토·일만", x, mask((5, 6), SEASON), mask((5, 6), OFF)),
        row("화~금, 감지된 행사 밤 ÷ 행사 없는 밤(연중)", x, tf & ev, tf & ~ev),
        row("화~금 4~9월, 행사 밤 ÷ 같은 기간 행사 없는 밤", x, mask(months=SEASON) & ev, mask(months=SEASON) & ~ev),
    ]
    k = station_2123(content, "5호선", "올림픽공원")
    evk = event_flags("POI127")
    rows.append(row("참고: 올림픽공원(5호선) 화~금, 감지된 행사 밤 ÷ 행사 없는 밤", k, tf & evk, tf & ~evk))
    out = {"source": "서울시 OA-12921 2025 역별 일별 시간대별 승하차인원", "sha256": sha,
           "sha256_matches_checked_file": sha == EXPECTED_SHA256,
           "window": "21-22시간대 + 22-23시간대 승차", "a_b": "a ÷ b", "rows": rows,
           "note": "행사 밤은 data/linger.json 감지(p_event≥0.5)이고 공식 일정이 아니다. 9호선은 이 자료(서울교통공사)에 없다."}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(f"{r['배수']:>6}배  {r['a']:>6} / {r['b']:<6} ({r['n_a']}밤 / {r['n_b']}밤)  {r['조건']}")
    print("sha256 일치:", out["sha256_matches_checked_file"])


if __name__ == "__main__":
    main()
