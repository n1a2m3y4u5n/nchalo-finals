"""화면용 표 내보내기 (#374): ml/models/venue_any.json → web/data/venue_any.json (웹이 그대로 읽는 작은 판).

    python -m ml.export_web [--recent 2025파일 2026파일 ...]

--recent: 역별 승하차 원자료(OA-12921 2025, data.go.kr 15099330 2026-01~06, OA-22441)를 주면 역마다 2026 최근 평소 밤
(21~23시 승차 중앙값)과 전년 같은 달 대비 비율을 recent 로 붙인다(화면의 '최신 이용 통계'). 호선마다 2026 자료가 있는 달만,
그 달들의 2025 값과 비교한다.

필드는 web/js/venue-now.js predict 가 쓰는 것만(lat·lng·lines·p·base_median·excess_q), p 는 소수 둘째 자리.
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "ml" / "models" / "venue_any.json"
OUT = ROOT / "web" / "data" / "venue_any.json"
KEEP = ("lat", "lng", "lines", "base_median", "excess_q")


def _collect(files: list[bytes]) -> dict:
    """(역, 호선) → {날짜: 21~23시 승차}. 머리글로 형식을 알아본다.
    OA-12921: 승하차구분 '승차', 열 22·23 / 15099330(승객유형별): '승차' 행 합, 열 23·24 / OA-22441: '순승차', 열 27·28."""
    import csv
    import io
    from ml.train_venue_any import norm
    acc: dict = defaultdict(lambda: defaultdict(float))
    for content in files:
        rd = csv.reader(io.StringIO(content.decode("cp949"), newline=""))
        head = next(rd)
        cols, kind, line9 = ((23, 24), "승차", False) if "승객유형" in head else ((27, 28), "순승차", True) if head[5] == "구분" else ((22, 23), "승차", False)
        for r in rd:
            if len(r) > max(cols) and r[5] == kind:
                try:
                    acc[(norm(r[4]), "9호선" if line9 else r[2])][r[1]] += float(r[cols[0]] or 0) + float(r[cols[1]] or 0)
                except ValueError:
                    continue
    return acc


def recent(files: list[bytes]) -> dict:
    """{역: {"months": [첫 달, 끝 달], "lines", "usual": 2026 21~23시 승차 중앙값(호선 합), "vs_prev": 2026/2025 같은 달}}."""
    acc = _collect(files)
    per: dict = defaultdict(list)   # 역 → [(호선, 2026 달들, 2026 중앙값, 2025 같은 달 중앙값)]
    for (name, line), by in acc.items():
        months = tuple(sorted({d[:7] for d in by if d.startswith("2026")}))
        prev_months = {m.replace("2026", "2025") for m in months}
        now = [v for d, v in by.items() if d[:7] in months]
        prev = [v for d, v in by.items() if d[:7] in prev_months]
        if len(now) >= 20 and len(prev) >= 20:
            per[name].append((line, months, statistics.median(now), statistics.median(prev)))
    out = {}
    for name, rows in per.items():
        # 호선마다 2026 자료 기간이 다르다(1~8호선 1~6월, 9호선 2·3단계 1월) → 가장 긴 기간의 호선끼리만 더한다.
        best = max(len(r[1]) for r in rows)
        use = [r for r in rows if len(r[1]) == best]
        now, prev = sum(r[2] for r in use), sum(r[3] for r in use)
        out[name] = {"months": [use[0][1][0], use[0][1][-1]], "lines": sorted(r[0] for r in use), "usual": round(now),
                     "vs_prev": round(now / prev, 3) if prev > 0 else None}
    return out


def export(rec: dict | None = None) -> dict:
    m = json.loads(SRC.read_text(encoding="utf-8"))
    st = {n: {**{k: s.get(k) for k in KEEP}, "p": [[round(v, 2) for v in row] for row in s["p"]],
              **({"recent": rec[n]} if rec and n in rec else {})} for n, s in m["stations"].items()}
    return {"model_id": m["model_id"], "built_from": m.get("built_from"), "period": m.get("period", ["2025-01-01", "2025-12-31"]),
            "stations": st}


if __name__ == "__main__":
    files = [Path(a).read_bytes() for a in sys.argv[sys.argv.index("--recent") + 1:]] if "--recent" in sys.argv else []
    out = export(recent(files) if files else None)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text, encoding="utf-8")
    print(out["model_id"], len(out["stations"]), "stations", sum("recent" in s for s in out["stations"].values()), "with recent",
          len(text), "bytes")
