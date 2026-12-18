"""stations_seoul.json 에 OA-109(역코드별 막차, fetch_last_trains_seoul.py 결과)를 합친다. 기존 값은 그대로 둔다.

- 역마다 last_by_line = {노선: {"source", "weekday"|"saturday"|"holiday": [{to, time}]}} (방향·종착별, 노선별).
- 기존 막차(OA-15492)가 없는 역만 최상위 last_train·last_train_weekend·last_trains 를 채우고
  last_trains_saturday·last_trains_weekend(휴일) 도 단다. last_source 로 어느 자료인지 적는다.
- 서울 경계 상자 밖 수도권 역(1호선 경부·경인·경원선, 3호선 일산선, 4호선 과천·안산선 등)은 "capital" 목록에 같은 모양으로 넣는다
  (engine/farhome 이 환승 사슬 막차에 쓴다). 좌표는 OA-21232 역사마스터.
Inputs: data/stations_seoul.json, raw/OA-109/last_trains.json, raw/OA-21232/sheet.csv
Run: python -P pipeline/merge_last_trains_seoul.py [--raw <raw 폴더>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RAW, r6, read_csv_path, read_json, write_json  # noqa: E402


# build_transit·build_stations_seoul 은 pandas 를 들여와 CI(테스트)에서 못 읽는다 → 같은 규칙을 여기 둔다.
SEOUL_BOX = (37.41, 37.72, 126.76, 127.19)   # build_stations_seoul.SEOUL_BOX 와 같다


def in_seoul(lat: float, lng: float) -> bool:
    return SEOUL_BOX[0] <= lat <= SEOUL_BOX[1] and SEOUL_BOX[2] <= lng <= SEOUL_BOX[3]


class bt:  # noqa: N801 - build_transit.base_name·line_id 와 같은 규칙
    @staticmethod
    def base_name(s: str) -> str:
        s = re.sub(r"\(.*?\)", "", str(s).strip()).strip()
        if s.endswith("역") and len(s) > 2 and s != "서울역":
            s = s[:-1]
        return ("서울" if s == "서울역" else s).replace(" ", "")

    @staticmethod
    def line_id(s: str) -> str:
        s = str(s).replace(" ", "")
        m = re.match(r"^0?(\d)호선", s)
        if m:
            return m.group(1)
        table = {"경부선": "1", "경인선": "1", "경원선": "1", "장항선": "1", "경의선": "경의중앙", "중앙선": "경의중앙",
                 "경의중앙선": "경의중앙", "분당선": "수인분당", "수인선": "수인분당", "수인분당선": "수인분당",
                 "일산선": "3", "과천선": "4", "안산선": "4", "진접선": "4", "별내선": "8"}
        if s in table:
            return table[s]
        for pre, v in (("9호선", "9"), ("공항철도", "공항철도"), ("신분당", "신분당"), ("수도권광역급행", "GTX-A")):
            if s.startswith(pre):
                return v
        return s.replace("선", "")

SRC = "OA-109"
DAYS = ("weekday", "saturday", "holiday")
KEEP = 12   # 역마다 방향(종착) 최대 개수


def hm(t: str) -> str:
    """'24:09' → '00:09' (엔진은 12시 전 값을 다음 날 새벽으로 읽는다)."""
    h, m = int(t[:2]), int(t[3:5])
    return f"{h % 24:02d}:{m:02d}"


def _night(t: str) -> int:
    h, m = int(t[:2]), int(t[3:5])
    return (h + 24 if h < 12 else h) * 60 + m


def by_line(raw_rows: list[dict]) -> dict[str, dict]:
    """OA-109 원자료 → {역코드: {노선: {"source", day: [{to,time}]}}}. 같은 종착이 상·하행에 다 있으면 늦은 쪽."""
    out: dict[str, dict] = {}
    for r in raw_rows:
        last = r.get("last") or {}
        if not last:
            continue
        ln = bt.line_id(r.get("line") or "")
        ent = {"source": SRC}
        for d in DAYS:
            best: dict[str, str] = {}
            for dirs in (last.get(d) or {}).values():
                for x in dirs:
                    if x["to"] not in best or _night(x["time"]) > _night(best[x["to"]]):
                        best[x["to"]] = x["time"]
            if best:
                ent[d] = [{"to": k, "time": hm(v)} for k, v in sorted(best.items(), key=lambda kv: _night(kv[1]))][-KEEP:]
        if len(ent) > 1:
            out.setdefault(str(r["station_cd"]), {})[ln] = ent
    return out


def _flat(lines: dict, day: str) -> list[dict]:
    xs = [dict(x, line=ln) for ln, e in lines.items() for x in e.get(day) or []]
    return sorted(xs, key=lambda x: _night(x["time"]))[-KEEP:]


def _max(xs: list[dict]) -> str | None:
    return max((x["time"] for x in xs), key=_night) if xs else None


def apply(st: dict, lines: dict) -> dict:
    """역 하나에 노선별 막차를 붙인다. 기존 최상위 막차 값이 있으면 그대로 둔다."""
    if not lines:
        st.setdefault("last_source", "OA-15492" if st.get("last_train") else None)
        return st
    st["last_by_line"] = {**(st.get("last_by_line") or {}), **lines}
    if st.get("last_train") and st.get("last_source", "OA-15492") != SRC:
        st["last_source"] = "OA-15492"
        return st
    wk, sa, ho = (_flat(st["last_by_line"], d) for d in DAYS)
    st.update({"last_train": _max(wk), "last_train_weekend": _max(ho or sa), "last_trains": wk or None,
               "last_trains_saturday": sa or None, "last_trains_weekend": ho or sa or None, "last_source": SRC})
    return st


def merge(doc: dict, raw_rows: list[dict], master_rows: list[tuple]) -> dict:
    """doc(stations_seoul.json) + OA-109 + 역사마스터[(역사_ID, 역사명, 호선, lat, lng)] → 새 doc."""
    idx = by_line(raw_rows)
    seen = set()
    for st in doc.get("subway") or []:
        lines: dict = {}
        for cd in st.get("station_ids") or []:
            lines.update(idx.get(str(cd), {}))
            seen.add(str(cd))
        apply(st, lines)
    groups: dict[str, list] = defaultdict(list)
    for cd, name, line, lat, lng in master_rows:
        if str(cd) in idx and str(cd) not in seen and not in_seoul(lat, lng):
            groups[bt.base_name(name)].append((str(cd), line, lat, lng))
    cap = []
    for name, rows in sorted(groups.items()):
        lines: dict = {}
        for cd, _, _, _ in rows:
            lines.update(idx[cd])
        st = {"name": name, "lines": sorted({bt.line_id(x[1]) for x in rows}, key=lambda x: (not x.isdigit(), x)),
              "lat": r6(sum(x[2] for x in rows) / len(rows)), "lng": r6(sum(x[3] for x in rows) / len(rows)),
              "last_train": None, "last_train_weekend": None, "last_trains": None,
              "station_ids": sorted({x[0] for x in rows})}
        cap.append(apply(st, lines))
    doc["capital"] = cap
    src = list(doc.get("source") or [])
    doc["source"] = src + [s for s in (SRC,) if s not in src]
    doc["note"] = ("서울 전 지하철역 좌표·막차. 막차: OA-15492(서울교통공사 1~8호선) + OA-109(역코드별 막차, 1~9호선과 "
                   "1·3·4호선 코레일 구간). 경의중앙·수인분당·경춘·서해·신분당·공항철도·경전철은 아직 없음(KRIC 키 필요). "
                   "capital = 서울 밖 수도권 역(OA-109 자료 있는 역만). 시간대별 승하차 없음.")
    return doc


def coverage(doc: dict) -> dict[str, tuple[int, int]]:
    """노선 → (그 노선 막차가 있는 역 수, 역 수). 노선별 값이 없으면 최상위 막차 유무로 센다(기존 자료)."""
    out: dict[str, list] = defaultdict(lambda: [0, 0])
    for st in doc.get("subway") or []:
        for ln in st.get("lines") or []:
            out[ln][1] += 1
            if (st.get("last_by_line") or {}).get(ln) or (st.get("last_source") == "OA-15492" and ln in "12345678"
                                                         and len(ln) == 1):
                out[ln][0] += 1
    return {k: tuple(v) for k, v in sorted(out.items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=RAW)
    a = ap.parse_args()
    raw = json.loads((a.raw / "OA-109" / "last_trains.json").read_text(encoding="utf-8"))
    m = read_csv_path(a.raw / "OA-21232" / "sheet.csv")
    master = []
    for _, r in m.iterrows():
        try:
            master.append((r["역사_ID"], r["역사명"], r["호선"], float(r["위도"]), float(r["경도"])))
        except (TypeError, ValueError):
            continue
    doc = merge(read_json("stations_seoul.json"), raw["stations"], master)
    write_json("stations_seoul.json", doc)
    for ln, (c, n) in coverage(doc).items():
        print(f"  {ln}: {c}/{n}")
    print(f"capital stations: {len(doc['capital'])}")


if __name__ == "__main__":
    main()
