"""서울 따릉이(공공자전거) 대여소 전체 목록을 data/bike_docks.json 으로 한 번 받아 둔다.

원천: 서울 열린데이터광장 '공공자전거 실시간 대여정보'(bikeList) 의 대여소 이름·좌표·거치대 수.
키는 환경변수 SEOUL_API_KEY 에서만 읽고 출력하지 않는다.

사용: SEOUL_API_KEY=... python tools/fetch_bike_docks.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "bike_docks.json"
URL = "http://openapi.seoul.go.kr:8088/{key}/json/bikeList/{a}/{b}/"
PAGE = 1000


def parse_row(r: dict) -> dict | None:
    """bikeList 한 줄 → {id,name,lat,lng,racks,sid}. 좌표가 없거나 서울 밖이면 None."""
    m = re.match(r"\s*(\d+)\.\s*(.+)$", str(r.get("stationName") or ""))
    if not m:
        return None
    try:
        lat, lng = float(r["stationLatitude"]), float(r["stationLongitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (37.3 < lat < 37.8 and 126.6 < lng < 127.3):
        return None
    try:
        racks = int(r.get("rackTotCnt") or 0)
    except ValueError:
        racks = 0
    return {"id": f"OA13252-{int(m.group(1))}", "name": m.group(2).strip(), "lat": round(lat, 6),
            "lng": round(lng, 6), "racks": racks, "sid": str(r.get("stationId") or "")}


def main() -> int:
    key = os.environ.get("SEOUL_API_KEY", "").strip()
    if not key:
        print("SEOUL_API_KEY 환경변수가 없습니다.", file=sys.stderr)
        return 1
    rows: dict[str, dict] = {}
    a = 1
    while True:
        b = a + PAGE - 1
        try:
            with urllib.request.urlopen(URL.format(key=key, a=a, b=b), timeout=30) as f:
                body = json.loads(f.read().decode("utf-8"))
        except Exception as e:  # 키가 메시지에 섞이지 않게 형식만 알린다
            print(f"{a}-{b} 호출 실패: {type(e).__name__}", file=sys.stderr)
            return 1
        got = (body.get("rentBikeStatus") or {}).get("row") or []
        for r in got:
            d = parse_row(r)
            if d:
                rows[d["id"]] = d
        print(f"{a}-{b}: {len(got)}곳")
        if len(got) < PAGE:
            break
        a += PAGE
    out = sorted(rows.values(), key=lambda d: int(d["id"].rsplit("-", 1)[1]))
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장: {OUT} ({len(out)}곳)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
