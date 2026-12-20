"""실험 1 보조: 클라우드 수집기(nchalo-collector) 이력을 main 앱 공개 API /api/history 로 내려받는다.

121곳 × 1요청(필드 제한, 1초 간격). 이미 받은 파일이 있으면 마지막 ppltn_time 이후만 이어 받는다.
사용: python -P research/proposal/exp/exp1_fetch_cloud.py [--from 2026-11-24T00:00]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "data" / "cloud"
API = "https://nchalo-seoul-night.fly.dev/api/history"
FIELDS = "code,ppltn_time,congest,ppltn_min,ppltn_max,fcst"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="t_from", default="2026-11-24T00:00")
    ap.add_argument("--delay", type=float, default=1.0)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    places = json.load(open(ROOT / "app" / "data" / "places.json", encoding="utf-8"))
    codes = sorted(p["code"] for p in places)
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%dT%H:%M")
    n_req = n_rows = 0
    with httpx.Client(timeout=40.0, headers={"User-Agent": "nchalo-x1-experiment/1.0"}) as c:
        for code in codes:
            f = OUT / f"{code}.json"
            old = json.load(open(f, encoding="utf-8")) if f.exists() else []
            t_from = a.t_from
            if old:
                last = max(r["fetched_at"] for r in old)[:16]
                t_from = last
            r = c.get(API, params={"code": code, "from": t_from, "to": now, "fields": FIELDS, "limit": 20000})
            n_req += 1
            if r.status_code != 200:
                print(code, "HTTP", r.status_code, r.text[:200], file=sys.stderr)
                time.sleep(a.delay * 3)
                continue
            rows = r.json().get("rows", [])
            seen = {(x["ppltn_time"], x.get("fetched_at")) for x in old}
            new = [x for x in rows if (x["ppltn_time"], x.get("fetched_at")) not in seen]
            json.dump(old + new, open(f, "w", encoding="utf-8"), ensure_ascii=False)
            n_rows += len(new)
            time.sleep(a.delay)
    print(f"requests={n_req} new_rows={n_rows} to={now}")


if __name__ == "__main__":
    main()
