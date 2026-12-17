"""stations_seoul.json: 서울 시내 전 지하철역(좌표·노선·방향별 막차). 3개 지역 밖 '기본 모드' 막차 계산용(#227).

transit.json 은 3개 대상 지역 안 47개 역만 담고 시간대별 승하차까지 붙는다. 이 파일은 서울 전역을 덮는 대신
막차만 담는다(시간대별 승하차 없음). 엔진(engine/data.subway)은 임시 지역에서만 이 파일을 합쳐 쓴다.

Inputs (raw/, pipeline/download.py `sheet OA-21232 OA-15492` 로 받는다):
  OA-21232 역사마스터 (역 좌표, WGS84)
  OA-15492 서울교통공사 첫차·막차 (1~8호선) -> build_transit.last_trains()
범위: 서울 경계 상자(위도 37.41~37.72, 경도 126.76~127.19). 경계 바로 바깥 경기 역 일부가 들어갈 수 있다.
막차 자료가 없는 노선(9호선·경의중앙·신분당 등 다른 운영사)의 역은 last_train=None 으로 남긴다 → 엔진은 막차 모름.
Run: python -P pipeline/build_stations_seoul.py [--raw <raw 폴더>]
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RAW, r6, read_csv_path, write_json  # noqa: E402

import build_transit as bt  # noqa: E402

SEOUL_BOX = (37.41, 37.72, 126.76, 127.19)


def in_seoul(lat: float, lng: float) -> bool:
    return SEOUL_BOX[0] <= lat <= SEOUL_BOX[1] and SEOUL_BOX[2] <= lng <= SEOUL_BOX[3]


def build(raw: Path) -> list[dict]:
    bt.RAW = raw                                   # build_transit.last_trains() 는 모듈 전역 RAW 를 읽는다
    st = read_csv_path(raw / "OA-21232" / "sheet.csv")
    lt = bt.last_trains()
    groups: dict[str, list] = defaultdict(list)
    for _, r in st.iterrows():
        try:
            lat, lng = float(r["위도"]), float(r["경도"])
        except (TypeError, ValueError):
            continue
        if not in_seoul(lat, lng):
            continue
        groups[bt.base_name(r["역사명"])].append((r, lat, lng))
    out = []
    for name, rows in sorted(groups.items()):
        lines = sorted({bt.line_id(r["호선"]) for r, _, _ in rows}, key=lambda x: (not x.isdigit(), x))
        last, last_we = [], []
        for ln in lines:
            d = lt.get(f"{ln}|{name}")
            if d:
                last += d["weekday"]
                last_we += d["holiday"] or d["saturday"]
        lat = sum(x[1] for x in rows) / len(rows)
        lng = sum(x[2] for x in rows) / len(rows)
        out.append({
            "name": name, "lines": lines, "lat": r6(lat), "lng": r6(lng),
            "last_train": bt.fmt_min(max(x["t"] for x in last)) if last else None,
            "last_train_weekend": bt.fmt_min(max(x["t"] for x in last_we)) if last_we else None,
            "last_trains": [{"to": x["to"], "time": bt.fmt_min(x["t"])}
                            for x in sorted(last, key=lambda x: x["t"])][:8] or None,
            "station_ids": sorted({str(r["역사_ID"]) for r, _, _ in rows}),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=RAW)
    a = ap.parse_args()
    rows = build(a.raw)
    write_json("stations_seoul.json", {
        "source": ["OA-21232", "OA-15492"],
        "note": "서울 전 지하철역 좌표·막차(서울교통공사 1~8호선만 막차 있음). 시간대별 승하차 없음.",
        "subway": rows})
    print(f"stations_seoul: {len(rows)} stations, with last train {sum(1 for s in rows if s['last_train'])}")


if __name__ == "__main__":
    main()
