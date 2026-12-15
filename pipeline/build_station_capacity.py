"""역별 처리용량 파일: data/station_capacity.json (#26, ML 베이스라인 #4·#12가 읽는다).

engine/exitwave.py가 쓰는 것과 같은 식으로, 역마다 평일 기준 18~25시 15분 간격의
승강장 처리용량(명/분, 호선별)·배경 승하차(명/분)·막차 가용률을 내보낸다.
가정치가 섞여 있다(exitwave.ASSUMPTIONS). 다시 만들기: python pipeline/build_station_capacity.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import data, exitwave  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))
DAY = dt.date(2026, 12, 18)  # 본선 첫날(금). 평일 기준 프로필


def main() -> None:
    stations = (data.load("transit") or {}).get("subway", []) if hasattr(data, "load") else []
    if not stations:
        stations = json.loads((ROOT / "data" / "transit.json").read_text(encoding="utf-8"))["subway"]
    out = []
    for s in stations:
        rows = []
        for m in range(18 * 60, 25 * 60 + 1, 15):
            t = dt.datetime.combine(DAY, dt.time(0, 0), KST) + dt.timedelta(minutes=m)
            per_line = {l: round(exitwave.line_capacity_per_min(l, t), 1) for l in exitwave._lines(s)}
            rows.append({"t": t.isoformat(), "capacity_per_min": round(exitwave.station_capacity_per_min(s, t), 1),
                         "capacity_per_line_per_min": per_line,
                         "background_per_min": round(exitwave.background_per_min(s, t), 1),
                         "availability": round(exitwave._availability(s, t), 3)})
        out.append({"name": s.get("name"), "lines": s.get("lines"), "area": s.get("area"),
                    "lat": s.get("lat"), "lng": s.get("lng"), "last_trains": s.get("last_trains"), "profile": rows})
    doc = {"built_at": dt.datetime.now(KST).replace(microsecond=0).isoformat(), "date_basis": DAY.isoformat(),
           "step_min": 15, "unit": "명/분", "assumptions": list(getattr(exitwave, "ASSUMPTIONS", [])),
           "source": "engine/exitwave.py (OA-12921 승하차 + transit.json 막차)", "stations": out}
    p = ROOT / "data" / "station_capacity.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{p} {len(out)}역 {p.stat().st_size // 1024}KB")


if __name__ == "__main__":
    main()
