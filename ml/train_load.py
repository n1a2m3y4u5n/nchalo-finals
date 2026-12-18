"""시험(넣지 않음): 역 처리용량 배수를 실제 차내 혼잡도로 바꿔 보기 (#360). 결과는 README '시험했지만 넣지 않은 공개 데이터'. 실행:
    python -m ml.train_load <서울교통공사_지하철혼잡도정보.csv>  → ml/models/train_load.json

data/station_capacity.json 은 승차 가능 몫을 모든 역·시각에서 0.5(= 승차 한계 혼잡도 1.5 − 도착 열차 탑승률 1.0)로 둔다.
서울교통공사 지하철혼잡도정보(data.go.kr 15071311, 1~8호선, 평일·토·일, 역·방향별 30분 단위, 정원 대비 %)로 그 1.0 을
실제 값으로 바꾼다:
    호선 배수 f_l = Σ_방향 (1.5 − 혼잡도/100) / (2 × 0.5)      (혼잡도 0·없음 → 그 방향은 예전 0.5)
    역 배수   = Σ_l w_l·f_l / Σ_l w_l,   w_l = station_capacity 의 호선별 처리용량(21:00)
자료가 없는 호선(9호선·경의중앙 등)은 f=1(예전과 같음). 배수는 0.2~3.0 으로 자른다.
한계: 분기 평균 혼잡도다(행사 밤 다른 방향에서 오는 열차가 평소와 같다고 본다). 혼잡도가 그 역 승차를 포함한 값이면
도착 탑승률을 과대평가하므로 배수는 보수적이다.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

MODEL_ID = "train-load-0.1"
OUT = Path(__file__).parent / "models" / "train_load.json"
CAPACITY = Path(__file__).parent.parent / "data" / "station_capacity.json"
SLOTS = [f"{h:02d}:{m:02d}" for h in range(18, 24) for m in (0, 30)] + ["00:00", "00:30"]
DAYS = ("평일", "토요일", "일요일")
LIMIT, OLD_SHARE = 1.5, 0.5
CLIP = (0.2, 3.0)


def _col(header: list[str], slot: str) -> int | None:
    h, m = int(slot[:2]), int(slot[3:])
    name = f"{h:02d}시{m:02d}분" if h == 0 else f"{h}시{m:02d}분"
    return header.index(name) if name in header else None


def build(rows: list[list[str]], capacity: dict) -> dict:
    header = rows[0]
    load: dict = {}
    for r in rows[1:]:
        if len(r) < 6 or r[0] not in DAYS:
            continue
        line = r[1].replace("호선", "")
        name = r[3].split("(")[0].strip()
        for s in SLOTS:
            c = _col(header, s)
            try:
                v = float(r[c]) if c is not None and r[c] not in ("", None) else 0.0
            except ValueError:
                v = 0.0
            load.setdefault((name, line, r[0], s), []).append(v)
    stations = {}
    for st in capacity["stations"]:
        row = next((p for p in st["profile"] if p["t"][11:16] == "21:00"), None)
        w = {str(k): float(v) for k, v in ((row or {}).get("capacity_per_line_per_min") or {}).items() if v}
        if not w:
            continue
        name, per_day, covered = st["name"], {}, sorted(l for l in w if any(k[0] == st["name"] and k[1] == l for k in load))
        if not covered:
            continue
        for d in DAYS:
            fs = []
            for s in SLOTS:
                tot = 0.0
                for l, wl in w.items():
                    dirs = load.get((name, l, d, s))
                    if not dirs:
                        f = 1.0
                    else:
                        two = (dirs + [0.0, 0.0])[:2]  # 방향 둘(상·하 또는 내·외)
                        f = sum((LIMIT - v / 100) if v > 0 else OLD_SHARE for v in two) / (2 * OLD_SHARE)
                    tot += wl * f
                fs.append(round(min(CLIP[1], max(CLIP[0], tot / sum(w.values()))), 3))
            per_day[d] = fs
        stations[name] = {"lines_with_data": covered, "factor": per_day}
    return {"model_id": MODEL_ID, "source": "서울교통공사 지하철혼잡도정보(data.go.kr 15071311)", "slots": SLOTS,
            "days": list(DAYS), "limit": LIMIT, "old_share": OLD_SHARE, "stations": stations}


def main(argv: list[str]) -> int:
    raw = Path(argv[1]).read_bytes()
    text = raw.decode("utf-8-sig") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("cp949")
    table = build(list(csv.reader(io.StringIO(text))), json.loads(CAPACITY.read_text(encoding="utf-8")))
    table["source_file"] = Path(argv[1]).name
    OUT.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(table['stations'])} stations → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
