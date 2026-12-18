"""서울 열린데이터광장 OA-109 '역코드로 지하철역별 막차시간' 수집 → 방향(종착)별 평일·토·휴일 막차 원자료.

SearchSTNBySubwayLineInfo(노선별 역 목록)로 역코드를 받고, 역마다 요일(1 평일, 2 토, 3 휴일) × 상하행(1, 2)
6번 SearchLastTrainTimeByIDService 를 부른다. 응답은 출발 시각 내림차순이라 앞 40행만 보면 종착마다 가장 늦은 열차가 다 나온다.
범위(2026-12 확인): 1~9호선 역코드만 자료가 있다. 1호선 코레일 구간(경부·경인·경원·장항선 역)과 3호선 일산선, 4호선 과천·안산선처럼
'01~09호선'으로 등록된 코레일 역도 나온다. 경의중앙·수인분당·경춘·서해·신분당·공항철도·우이신설·신림·GTX-A·김포골드는
'해당 데이터 없음'(INFO-200) → KRIC(철도산업정보센터) 키가 있어야 한다(README·PR 참고).

표준 라이브러리만 쓴다(Fly 머신에서 그대로 돌릴 수 있게). 키는 환경변수 SEOUL_API_KEY. 키 값은 출력하지 않는다.
Run: SEOUL_API_KEY=... python -P pipeline/fetch_last_trains_seoul.py [--out pipeline/raw/OA-109/last_trains.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "http://openapi.seoul.go.kr:8088/{key}/json"
LINES = {f"0{i}호선" for i in range(1, 10)}
WEEK = {"1": "weekday", "2": "saturday", "3": "holiday"}


def _get(key: str, path: str, tries: int = 3) -> dict:
    url = BASE.format(key=key) + path
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            err = str(e).replace(key, "***")
            if i == tries - 1:
                return {"RESULT": {"CODE": "ERR", "MESSAGE": err}}
            time.sleep(1.0 + i)
    return {}


def _rows(doc: dict) -> list[dict]:
    if "RESULT" in doc and len(doc) == 1:
        return []
    v = next(iter(doc.values()), {}) if doc else {}
    return v.get("row") or [] if isinstance(v, dict) else []


def latest_per_dest(rows: list[dict]) -> list[dict]:
    """같은 요일·방향 행들 → 종착마다 가장 늦은 출발 [{to, time}] (time 은 'HH:MM', 24 이상 허용)."""
    best: dict[str, str] = {}
    for r in rows:
        t = str(r.get("LEFTTIME") or "")[:5]
        to = str(r.get("SUBWAYENAME") or "").strip()
        if not to or len(t) != 5 or t == "00:00":
            continue
        if to not in best or t > best[to]:
            best[to] = t
    return [{"to": k, "time": v} for k, v in sorted(best.items(), key=lambda x: x[1])]


def fetch_station(key: str, cd: str) -> dict:
    out: dict = {}
    for w, wname in WEEK.items():
        for io in ("1", "2"):
            got = latest_per_dest(_rows(_get(key, f"/SearchLastTrainTimeByIDService/1/40/{cd}/{w}/{io}/")))
            if got:
                out.setdefault(wname, {})[io] = got
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="-")
    ap.add_argument("--limit", type=int, default=0, help="역 수 제한(시험용)")
    a = ap.parse_args()
    key = os.environ.get("SEOUL_API_KEY", "").strip()
    if not key:
        sys.exit("SEOUL_API_KEY 없음")
    sts = [r for r in _rows(_get(key, "/SearchSTNBySubwayLineInfo/1/1000/")) if r.get("LINE_NUM") in LINES]
    if a.limit:
        sts = sts[: a.limit]
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda r: fetch_station(key, str(r["STATION_CD"])), sts))
    rows = [{"station_cd": str(r["STATION_CD"]), "name": r["STATION_NM"], "line": r["LINE_NUM"], "fr_code": r.get("FR_CODE"),
             "last": got} for r, got in zip(sts, res)]
    doc = {"source": "OA-109 SearchLastTrainTimeByIDService", "fetched_at": time.strftime("%Y-%m-%d %H:%M"),
           "stations": rows}
    txt = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    if a.out == "-":
        sys.stdout.write(txt)
    else:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    print(f"stations {len(rows)}, with data {sum(1 for r in rows if r['last'])}", file=sys.stderr)


if __name__ == "__main__":
    main()
