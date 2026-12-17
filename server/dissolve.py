"""콘솔 '해산 시뮬레이션' 화면 한 장에 필요한 숫자를 모아 주는 읽기 전용 API (#283).

GET /api/dissolve-sim
  queue  : 올림픽공원(KSPO DOME, ev-001) 이용자 시뮬레이션의 역 앞 줄 — 지금(한꺼번에 퇴장) vs N차로, 1분 간격 곡선.
           engine.simulate.simulate(area, event, n_users=500) 기본값 그대로(/api/simulate 와 같은 숫자).
  clear  : 같은 시뮬레이션의 절반·90% 귀가 시각(clear_T50_min·clear_T90_min).
  alt    : 종합운동장(POI109, ev-002) 관객 4만 명 가정에서 9호선 봉은사역으로 0·10·25% 를 보낼 때 줄이 다 빠지는 시각
           (engine.exitwave.plan_exit_waves alt_station 레버, 퇴장 파동 적용). 같은 2호선 옆 역(잠실새내)은 비교용.
  real   : 실측 귀가 T90(pipeline/work/dispersal_labels.json, quality ok 공연 밤) vs 엔진 개찰 분포 T90.

엔진 계산이 무거워(첫 호출 약 1분) 결과를 6시간 캐시한다. 동시에 들어온 첫 요청은 잠금으로 한 번만 계산한다.
"""
from __future__ import annotations

import json
import logging
import statistics
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from .jsonutil import ok
from .v2 import call_v2

log = logging.getLogger("nchalo.dissolve")

APP_DIR = Path(__file__).resolve().parents[1]
LABELS_FILE = APP_DIR / "pipeline" / "work" / "dispersal_labels.json"
TTL = 6 * 3600

# 화면이 보여 주는 시나리오(설계 고정값). 숫자는 모두 엔진이 이 입력으로 계산한다.
QUEUE_SCENARIO = {"area": "jamsil", "event_id": "ev-001", "n_users": 500, "seed": 7}
ALT_SCENARIO = {"venue_code": "POI109", "event_id": "ev-002", "attendance": 40000,
                "alt_station": "봉은사", "same_line_station": "잠실새내", "shares": [0.0, 0.10, 0.25], "cap": 0.40}

# 정적 값(배포 이미지에는 pipeline/ 이 빠진다: .dockerignore). 2026-12-17 수집기 이력으로 만든 실측 라벨 중
# quality ok 공연 밤 8회의 T90(분). 파일이 있으면 파일 값을 쓰고, 없을 때만 이 값을 쓴다.
STATIC_REAL_NIGHTS = [
    {"venue_code": "POI086", "date": "2026-12-06", "T90_min": 40.0},
    {"venue_code": "POI109", "date": "2026-11-28", "T90_min": 50.0},
    {"venue_code": "POI127", "date": "2026-11-28", "T90_min": 60.0},
    {"venue_code": "POI127", "date": "2026-11-29", "T90_min": 60.0},
    {"venue_code": "POI127", "date": "2026-12-06", "T90_min": 60.0},
    {"venue_code": "POI127", "date": "2026-12-04", "T90_min": 70.0},
    {"venue_code": "POI127", "date": "2026-12-05", "T90_min": 70.0},
    {"venue_code": "POI127", "date": "2026-11-27", "T90_min": 110.0},
]


def real_nights(path: Path = LABELS_FILE) -> tuple[list[dict], str]:
    """실측 공연 밤(quality ok, T90 있음). (밤 목록, 'file'|'static')."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        out = []
        for code, p in (doc.get("places") or {}).items():
            if (p.get("kind") or "concert") != "concert":
                continue
            for n in p.get("nights") or []:
                if n.get("quality") == "ok" and n.get("T90_min") is not None:
                    out.append({"venue_code": code, "venue": p.get("venue"), "date": n.get("date"),
                                "T90_min": float(n["T90_min"])})
        if out:
            return sorted(out, key=lambda r: (r["T90_min"], r["date"] or "")), "file"
    except (OSError, ValueError, AttributeError):
        pass
    return [dict(r) for r in STATIC_REAL_NIGHTS], "static"


def _station_side(m: dict, station: str) -> dict:
    series = (m.get("station_queue_series") or {}).get(station) or []
    return {"peak": int((m.get("station_queue_max") or {}).get(station, 0)),
            "series": [{"min": int(p["min"]), "queue": int(p["queue"])} for p in series],
            "t50_min": m.get("clear_T50_min"), "t90_min": m.get("clear_T90_min")}


def build(st) -> dict:
    q = QUEUE_SCENARIO
    sim = st.engine.call("simulate", "simulate", q["area"], q["event_id"], n_users=q["n_users"], seed=q["seed"])
    params = sim.get("params") or {}
    base, nch = sim.get("baseline") or {}, sim.get("nchalo") or {}
    station = params.get("venue_station") or next(iter(base.get("station_queue_max") or {}), None)
    b, n = _station_side(base, station), _station_side(nch, station)

    a = ALT_SCENARIO
    rows = []
    no_lever = None
    for share in [s for s in a["shares"] if s > 0]:
        plan = call_v2(st, "exitwave", "plan_exit_waves", a["venue_code"], a["attendance"], None,
                       event_id=a["event_id"], alt_station=a["alt_station"], alt_share_max=share)
        lev = plan.get("alt_station") or {}
        no_lever = no_lever or (lev.get("without_lever") or {}).get("waves_clear_min")
        rows.append({"share": float(lev.get("share", share)), "clear_min": int((lev.get("waves") or {}).get("clear_min")),
                     "station": (lev.get("station") or {}).get("name"), "lines": (lev.get("station") or {}).get("lines")})
        venue_name = plan.get("venue_name")
        main_station = (plan.get("station") or {}).get("name")
    rows.insert(0, {"share": 0.0, "clear_min": int(no_lever), "station": None, "lines": None})
    # 상한(40%)까지 열어 줘도 엔진이 고르는 몫과 그때 시각: '25%를 넘겨도 그대로' 문장의 근거
    plan_cap = call_v2(st, "exitwave", "plan_exit_waves", a["venue_code"], a["attendance"], None,
                       event_id=a["event_id"], alt_station=a["alt_station"], alt_share_max=a["cap"])
    lev_cap = plan_cap.get("alt_station") or {}
    cap = {"share_max": a["cap"], "best_share": float(lev_cap.get("share", 0.0)),
           "clear_min": int((lev_cap.get("waves") or {}).get("clear_min"))}
    plan2 = call_v2(st, "exitwave", "plan_exit_waves", a["venue_code"], a["attendance"], None,
                    event_id=a["event_id"], alt_station=a["same_line_station"], alt_share_max=max(a["shares"]))
    lev2 = plan2.get("alt_station") or {}
    same_line = {"station": (lev2.get("station") or {}).get("name"), "lines": (lev2.get("station") or {}).get("lines"),
                 "best_share": float(lev2.get("share", 0.0)),
                 "clear_min": int((lev2.get("waves") or {}).get("clear_min")),
                 "note": "같은 호선이라 열차 빈자리를 나눠 써서 줄지 않는다(line_aware)"}

    nights, src = real_nights()
    t90s = [r["T90_min"] for r in nights]
    calib = params.get("calibration") or "fitted-concert"
    try:
        engine_t90 = float(st.engine.call("simulate", "exit_quantile", "fitted-concert", 0.9))
    except Exception as e:  # noqa: BLE001 - 엔진에 함수가 없으면 비교선만 뺀다
        log.info("exit_quantile 없음: %s", e)
        engine_t90 = None

    def pct(x0, x1):
        return round((x0 - x1) / x0, 3) if x0 else 0.0

    return {
        "queue": {"event_id": params.get("event_id"), "event_title": params.get("event_title"),
                  "station": station, "n_users": params.get("n_users"),
                  "scale_people_per_agent": params.get("scale_people_per_agent"), "calibration": calib,
                  "baseline": {"peak": b["peak"], "series": b["series"]},
                  "nchalo": {"peak": n["peak"], "series": n["series"]},
                  "fewer": b["peak"] - n["peak"], "reduction_pct": pct(b["peak"], n["peak"])},
        "clear": {"baseline": {"t50_min": b["t50_min"], "t90_min": b["t90_min"]},
                  "nchalo": {"t50_min": n["t50_min"], "t90_min": n["t90_min"]}},
        "alt": {"venue_code": a["venue_code"], "venue_name": venue_name, "station": main_station,
                "event_id": a["event_id"], "attendance": a["attendance"], "rows": rows, "same_line": same_line, "cap": cap,
                "metric": "퇴장 파동을 적용했을 때 역 앞 줄이 다 빠지는 시각(종료 기준 분)"},
        "real": {"nights": nights, "n": len(nights), "median_t90_min": statistics.median(t90s) if t90s else None,
                 "engine_t90_min": engine_t90, "engine_calibration": "fitted-concert", "source": src,
                 "note": "실측은 지역 인구 초과분이 10% 이하로 줄어든 시각, 엔진은 역 개찰 분포의 90% 분위라 정의가 다르다."},
        "simulated": True,
    }


def register_dissolve_routes(app: FastAPI, st: Any) -> None:
    lock = threading.Lock()

    @app.get("/api/dissolve-sim")
    def dissolve_sim():
        """해산 시뮬레이션 화면 숫자(역 앞 줄 곡선, 귀가 시각, 봉은사 분산, 실측 대조). 6시간 캐시."""
        key = ("dissolve-sim",)
        hit = st.cache.get(key)
        if hit is None:
            with lock:
                hit = st.cache.get(key)
                if hit is None:
                    hit = build(st)
                    st.cache.put(key, hit, ttl=TTL)
        return ok(hit)
