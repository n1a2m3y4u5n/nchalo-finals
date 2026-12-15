"""서울시 실시간 도시데이터(OA-21285) 주기 수집기.

- 대상 지역(잠실·마포·여의도) 안의 장소는 10분마다, 나머지 121곳은 30분마다 호출한다.
- 장소당 1줄(JSONL)로 혼잡도·인구 범위·12시간 예측·지하철/버스 승하차·상권·날씨·행사 수를 저장한다.
- 인증키는 환경변수 SEOUL_API_KEY 에서만 읽는다(파일에 쓰지 않는다).
- 오류가 연달아 나면(호출 한도 등) 1시간 쉬었다가 다시 시도한다. 어떤 예외에도 멈추지 않는다.

실행: python -P app/pipeline/collect_citydata.py --out collect/citydata
출처: 서울 열린데이터광장 서울시 실시간 도시데이터(OA-21285). 재이용 시 출처 표시.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import httpx

KST = dt.timezone(dt.timedelta(hours=9))
URL = "http://openapi.seoul.go.kr:8088/{key}/json/citydata/1/5/{code}"
APP = Path(__file__).resolve().parents[1]


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def summarize(code: str, d: dict) -> dict:
    c = d.get("CITYDATA") or {}
    p = (c.get("LIVE_PPLTN_STTS") or [{}])[0] or {}
    sub = c.get("LIVE_SUB_PPLTN") or {}
    bus = c.get("LIVE_BUS_PPLTN") or {}
    cm = c.get("LIVE_CMRCL_STTS") or {}
    w = (c.get("WEATHER_STTS") or [{}])[0] or {}
    return {
        "code": code,
        "name": c.get("AREA_NM"),
        "ppltn_time": p.get("PPLTN_TIME"),
        "congest": p.get("AREA_CONGEST_LVL"),
        "ppltn_min": _f(p.get("AREA_PPLTN_MIN")),
        "ppltn_max": _f(p.get("AREA_PPLTN_MAX")),
        "resident_rate": _f(p.get("RESNT_PPLTN_RATE")),
        "age_20": _f(p.get("PPLTN_RATE_20")),
        "age_30": _f(p.get("PPLTN_RATE_30")),
        "fcst": [{"t": f.get("FCST_TIME"), "lvl": f.get("FCST_CONGEST_LVL"),
                  "min": _f(f.get("FCST_PPLTN_MIN")), "max": _f(f.get("FCST_PPLTN_MAX"))}
                 for f in (p.get("FCST_PPLTN") or [])],
        "sub_10_on": [_f(sub.get("SUB_10WTHN_GTON_PPLTN_MIN")), _f(sub.get("SUB_10WTHN_GTON_PPLTN_MAX"))],
        "sub_10_off": [_f(sub.get("SUB_10WTHN_GTOFF_PPLTN_MIN")), _f(sub.get("SUB_10WTHN_GTOFF_PPLTN_MAX"))],
        "sub_30_on": [_f(sub.get("SUB_30WTHN_GTON_PPLTN_MIN")), _f(sub.get("SUB_30WTHN_GTON_PPLTN_MAX"))],
        "sub_time": sub.get("SUB_STN_TIME"),
        "bus_10_on": [_f(bus.get("BUS_10WTHN_GTON_PPLTN_MIN")), _f(bus.get("BUS_10WTHN_GTON_PPLTN_MAX"))],
        "cmrcl_lvl": cm.get("AREA_CMRCL_LVL"),
        "cmrcl_pay_cnt": _f(cm.get("AREA_SH_PAYMENT_CNT")),
        "cmrcl_amt": [_f(cm.get("AREA_SH_PAYMENT_AMT_MIN")), _f(cm.get("AREA_SH_PAYMENT_AMT_MAX"))],
        "cmrcl_time": cm.get("CMRCL_TIME"),
        "temp": _f(w.get("TEMP")),
        "pty": w.get("PRECPT_TYPE"),
        "pm10": _f(w.get("PM10")),
        "n_events": len(c.get("EVENT_STTS") or []),
        "accidents": len(c.get("ACDNT_CNTRL_STTS") or []),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(APP.parent / "collect" / "citydata"))
    ap.add_argument("--fast-min", type=int, default=10)
    ap.add_argument("--slow-every", type=int, default=3, help="나머지 장소는 몇 주기마다(기본 3 = 30분)")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    key = os.environ.get("SEOUL_API_KEY")
    if not key:
        sys.exit("SEOUL_API_KEY 환경변수가 없습니다")
    places = json.loads((APP / "data" / "places.json").read_text(encoding="utf-8"))
    fast = [p["code"] for p in places if p.get("area")]
    slow = [p["code"] for p in places if not p.get("area")]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "_collector.log"
    client = httpx.Client(timeout=20, headers={"User-Agent": "nchalo-hackathon-collector"})
    cycle, consecutive_err = 0, 0

    def write_log(msg: str) -> None:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"{dt.datetime.now(KST).isoformat(timespec='seconds')} {msg}\n")

    write_log(f"start fast={len(fast)} slow={len(slow)} every {a.fast_min} min")
    while True:
        t0 = time.time()
        codes = fast + (slow if cycle % a.slow_every == 0 else [])
        now = dt.datetime.now(KST)
        ok = err = 0
        lines = []
        for code in codes:
            try:
                r = client.get(URL.format(key=key, code=code))
                d = r.json()
                res = d.get("RESULT") or {}
                rc = res.get("RESULT.CODE") or res.get("CODE")
                if r.status_code != 200 or (rc and rc != "INFO-000") or "CITYDATA" not in d:
                    err += 1
                    write_log(f"err {code} http={r.status_code} code={rc} msg={str(res.get('RESULT.MESSAGE') or res.get('MESSAGE'))[:80]}")
                else:
                    row = summarize(code, d)
                    row["fetched_at"] = now.isoformat(timespec="seconds")
                    lines.append(json.dumps(row, ensure_ascii=False))
                    ok += 1
            except Exception as e:  # 네트워크·파싱 오류도 기록만 하고 계속
                err += 1
                write_log(f"exc {code} {type(e).__name__}: {str(e)[:80]}")
            time.sleep(0.3)
        if lines:
            with (out / f"{now:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        write_log(f"cycle {cycle} ok={ok} err={err} n={len(codes)}")
        consecutive_err = consecutive_err + 1 if ok == 0 and err > 0 else 0
        cycle += 1
        if a.once:
            break
        wait = 3600 if consecutive_err >= 3 else max(30, a.fast_min * 60 - (time.time() - t0))
        if consecutive_err >= 3:
            write_log("3 failed cycles in a row; sleeping 1h")
        time.sleep(wait)


if __name__ == "__main__":
    main()
