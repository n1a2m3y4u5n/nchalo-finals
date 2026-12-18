"""실시간 지하철 승차의 '평소 값' 표 (#374).

서울시 실시간 도시데이터(OA-21285)의 장소별 지하철 승차(최근 30분·10분, 범위로 옴)를 우리 수집기
(nchalo-collector /history)에서 받아, 장소 × 평일/주말 × 시(0~23)마다 중앙값을 낸다.
화면은 지금 값 / 같은 칸 평소 값 = '평소 대비 배수'로 보여 준다.

    python -m ml.train_realtime_usual [--days 28] [--cache 폴더] [--offline]   → ml/models/realtime_usual.json, web/data/realtime_usual.json

한계: 수집 기간이 짧다(2026-11-24 부터, 12-11~13 빔). 칸마다 표본 수 n 을 같이 남기고 n < MIN_N 이면 비운다.
범위 [하한, 상한]은 가운데 값으로 쓴다. 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import json
import statistics
import sys
import urllib.parse
import urllib.request
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://nchalo-collector.fly.dev/history"
OUT = ROOT / "ml" / "models" / "realtime_usual.json"
OUT_WEB = ROOT / "web" / "data" / "realtime_usual.json"
MIN_N = 4                      # 칸 하나에 필요한 서로 다른 시각 수
FIELDS = "ppltn_time,sub_30_on,sub_10_on"


def mid(r) -> float | None:
    if isinstance(r, (list, tuple)) and len(r) == 2 and r[0] is not None and r[1] is not None:
        return (float(r[0]) + float(r[1])) / 2
    return None


def fetch(code: str, start: date, end: date, cache: Path | None = None, offline: bool = False) -> list[dict]:
    """한 곳씩 차례로(수집기는 상시 수집 중인 작은 서버라 동시에 몰지 않는다). cache 가 있으면 거기 저장·재사용."""
    f = cache / f"{code}.json" if cache else None
    if f and f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if offline:
        return []
    q = urllib.parse.urlencode({"code": code, "from": f"{start.isoformat()}T00:00:00+09:00",
                                "to": f"{end.isoformat()}T23:59:59+09:00", "fields": FIELDS})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{BASE}?{q}", timeout=240) as r:
                rows = json.loads(r.read().decode("utf-8")).get("rows") or []
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(10)
    if f:
        f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    time.sleep(1)
    return rows


def table(rows: list[dict]) -> dict:
    """{wd|we: {hour: {s30, s10, n}}}. 같은 ppltn_time 은 한 번만 센다."""
    seen, cells = set(), {}
    for r in rows:
        t = r.get("ppltn_time")
        if not t or t in seen:
            continue
        seen.add(t)
        dt = datetime.strptime(t, "%Y-%m-%d %H:%M")
        key = ("we" if dt.weekday() >= 5 else "wd", dt.hour)
        c = cells.setdefault(key, {"s30": [], "s10": []})
        for f, k in (("sub_30_on", "s30"), ("sub_10_on", "s10")):
            v = mid(r.get(f))
            if v is not None:
                c[k].append(v)
    out: dict = {"wd": {}, "we": {}}
    for (dt, h), c in sorted(cells.items()):
        if len(c["s30"]) >= MIN_N:
            out[dt][str(h)] = {"s30": round(statistics.median(c["s30"])), "s10": round(statistics.median(c["s10"])) if c["s10"] else None,
                               "n": len(c["s30"])}
    return out


def build(days: int = 28, cache: Path | None = None, offline: bool = False) -> dict:
    places = json.loads((ROOT / "data" / "places.json").read_text(encoding="utf-8"))
    end = date.today()
    start = end - timedelta(days=days)
    got = {p["code"]: fetch(p["code"], start, end, cache, offline) for p in places}
    span = sorted(r["ppltn_time"][:10] for rows in got.values() for r in rows if r.get("ppltn_time"))
    out = {}
    for p in places:
        # 표가 빈 곳도 좌표는 남긴다: 화면이 지금 값(평소 대비 없이)은 보여 줄 수 있다.
        out[p["code"]] = {"name": p["name"], "lat": p["lat"], "lng": p["lng"], **table(got[p["code"]])}
    return {"model_id": "realtime-usual-0.1", "source": "서울시 실시간 도시데이터(OA-21285), nchalo-collector 수집",
            "period": [span[0], span[-1]] if span else None, "days_with_data": len(set(span)),
            "value": "지하철 승차(최근 30분·10분 범위의 가운데 값) 중앙값, 장소 × 평일/주말 × 시", "min_n": MIN_N,
            "places_with_usual": sum(1 for v in out.values() if v["wd"] or v["we"]), "places": out}


def main(argv: list[str]) -> None:
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 28
    cache = Path(argv[argv.index("--cache") + 1]) if "--cache" in argv else None   # 받은 원자료를 둘 폴더(재실행용)
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    m = build(days, cache, "--offline" in argv)   # --offline: 캐시에 있는 곳만(수집기를 부르지 않는다)
    text = json.dumps(m, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text, encoding="utf-8")
    OUT_WEB.parent.mkdir(parents=True, exist_ok=True)
    OUT_WEB.write_text(text, encoding="utf-8")
    print(m["model_id"], m["period"], "days", m["days_with_data"], "places", len(m["places"]), "with usual", m["places_with_usual"], "bytes", len(text))


if __name__ == "__main__":
    main(sys.argv)
