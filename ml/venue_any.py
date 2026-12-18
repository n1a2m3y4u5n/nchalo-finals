"""서울 어느 공연장이든: 좌표로 가까운 역의 행사 밤 확률과 귀가 초과 인원 (#306).

`venue_profile(lat, lng, day)` → 가까운 역(기본 800m, 없으면 1.5km 안 가장 가까운 2곳)마다
- p_event: 그 요일·월에 21~23시 승차가 평소보다 크게 튀는 밤일 확률(2025 판정, 요일×월 계층 빈도),
- excess_q: 튀는 밤의 초과 승차 중앙값·80%·90% 분위(사람 수, 21~23시),
공연장 합산 p_event(역 중 최댓값)와 if_event(초과 승차 합, 중앙값·90% 분위 합, 평소 대비 배수 vs_usual_*).
표는 ml/models/venue_any.json(python -m ml.train_venue_any 로 만든다). 표준 라이브러리만 쓴다.

한계: 서울교통공사 1~8호선(OA-12921)과 9호선 2·3단계(OA-22441)만 있다 → 9호선 1단계·신분당·공항철도·코레일 역은 빠진다.
역의 튀는 밤은 그 역 근처 어떤 행사든 섞인다(공연장 하나만의 값이 아님). 기존 4곳(POI109·106·127·105)은
ml.event_forecast.event_prob 가 더 정확하다(행사장별 2년 판정).
"""
from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parent / "models" / "venue_any.json"
RADIUS_M, FALLBACK_M, FALLBACK_N = 800.0, 1500.0, 2
LOW_HISTORY = 5
COVERAGE_NOTE = "서울교통공사 1~8호선·9호선 2·3단계 역만(9호선 1단계·신분당·공항철도·코레일 등 빠짐)"


@lru_cache(maxsize=1)
def _model() -> dict:
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def _dist_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(a))


def _err(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def nearest_stations(lat: float, lng: float, radius_m: float = RADIUS_M) -> tuple[list[tuple[float, str, dict]], bool]:
    """(거리, 이름, 표) 목록과 대체 여부. radius 안에 없으면 FALLBACK_M 안 가장 가까운 FALLBACK_N 곳."""
    rows = sorted((_dist_m(lat, lng, s["lat"], s["lng"]), n, s) for n, s in _model()["stations"].items())
    near = [r for r in rows if r[0] <= radius_m]
    if near:
        return near, False
    return [r for r in rows[:FALLBACK_N] if r[0] <= FALLBACK_M], True


def venue_profile(lat, lng, day, radius_m: float = RADIUS_M) -> dict:
    try:
        lat, lng = float(lat), float(lng)
        d = day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
        if not (33.0 <= lat <= 39.0 and 124.0 <= lng <= 132.0) or not (0 < float(radius_m) <= 3000):
            raise ValueError
    except (TypeError, ValueError):
        return _err("bad_request", "lat·lng(한국 범위)·day(YYYY-MM-DD)·radius_m(0~3000)을 확인하세요")
    try:
        near, fallback = nearest_stations(lat, lng, float(radius_m))
        if not near:
            return _err("no_station", f"{FALLBACK_M:.0f}m 안에 표가 있는 역이 없습니다({COVERAGE_NOTE})")
        st = []
        for dist, name, s in near:
            st.append({"name": name, "lines": s.get("lines"), "distance_m": round(dist),
                       "p_event": s["p"][d.weekday()][d.month - 1], "events_2025": s["events"],
                       "excess_q": s.get("excess_q"), "base_median": s["base_median"]})
        with_q = [s for s in st if s["excess_q"]]
        if_event = None
        if with_q:
            med = sum(s["excess_q"][0] for s in with_q)
            p90 = sum(s["excess_q"][2] for s in with_q)
            usual = sum(s["base_median"] or 0 for s in with_q)
            # 평소 대비 배수: 사람 수보다 화면에 쓰기 쉽다(서울시 실시간 도시데이터도 평소 대비 단계로 보인다).
            if_event = {"excess_21_23_median": med, "excess_21_23_p90": p90, "usual_21_23": usual,
                        "vs_usual_median": round((usual + med) / usual, 2) if usual > 0 else None,
                        "vs_usual_p90": round((usual + p90) / usual, 2) if usual > 0 else None,
                        "note": "튀는 밤 역별 초과 승차의 합(역끼리 같은 밤이 아닐 수 있어 위쪽으로 넉넉한 값). "
                                "vs_usual 은 평소 밤(같은 역들 21~23시 승차 중앙값) 대비 배수"}
        m = _model()
        return {"model": m["model_id"], "day": d.isoformat(), "p_event": max(s["p_event"] for s in st),
                "if_event": if_event, "stations": st, "fallback": fallback,
                "low_history": sum(s["events_2025"] for s in st) < LOW_HISTORY,
                "unit": "명, 21~23시 승차", "coverage_note": COVERAGE_NOTE}
    except Exception:  # 표 파일 손상 등: 호출한 쪽은 기존 경로로
        return _err("internal", "venue_any 표를 읽지 못했습니다")
