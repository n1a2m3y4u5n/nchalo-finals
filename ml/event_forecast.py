"""행사 밤 연간 예측 (#192, 자문 #104 5번, 리서치 06절). 실행 시에는 표준 라이브러리만 쓴다.

    P(행사 밤 | 장소, 날짜) = 장소×요일×월 빈도를 장소×요일×시즌 → 장소×시즌 빈도로 당긴 값

라벨은 data/linger.json 의 날짜별 감지 확률 p_event ≥ 0.5(행사장 대표 역 21~23시 승차 기준)다.
축소 세기 a1(요일×시즌), a2(요일×월)는 2023→2024 예측의 Brier 로 고르고, 2023+2024→2025 로 검증했다.
배포표는 2023~2025 전부로 다시 만든다. 학습은 ml/train_event_forecast.py, 표는 ml/models/event_forecast.json.

검증에서 기준선(2024 요일×시즌 빈도)을 AUC·Brier 둘 다 이기지 못하면 use 가 false 이고,
그때 event_prob 은 오류 대신 기준선 표 값을 돌려준다(fallback: true).
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

MODEL_ID = "event-forecast-0.1"
MODEL_PATH = Path(__file__).resolve().parent / "models" / "event_forecast.json"


def in_season(month: int) -> bool:
    return 4 <= month <= 10


def hier_table(rows, a1: float, a2: float, decay: float = 1.0):
    """rows: [(venue, date, label)]. 반환 {venue: [[p]*12 for 요일 0..6]}.

    가장 최근 해 가중치 1, 한 해 전 decay, 두 해 전 decay² … 로 센다.
    키에 층 이름을 넣는다(True == 1 이라 이름이 없으면 시즌 칸과 1월 칸이 섞인다).
    """
    last = max(d.year for _, d, _ in rows)
    s: dict[tuple, list[float]] = {}
    for v, d, y in rows:
        w = decay ** (last - d.year)
        se = in_season(d.month)
        for k in ((v, "s", se), (v, "ws", d.weekday(), se), (v, "wm", d.weekday(), d.month)):
            c = s.setdefault(k, [0.0, 0.0])
            c[0] += w * y
            c[1] += w
    out = {}
    for v in sorted({r[0] for r in rows}):
        tab = []
        for wd in range(7):
            row = []
            for m in range(1, 13):
                se = in_season(m)
                n0 = s.get((v, "s", se), [0.0, 0.0])
                p0 = (n0[0] + 1) / (n0[1] + 2)
                n1 = s.get((v, "ws", wd, se), [0.0, 0.0])
                p1 = (n1[0] + a1 * p0) / (n1[1] + a1)
                n2 = s.get((v, "wm", wd, m), [0.0, 0.0])
                row.append((n2[0] + a2 * p1) / (n2[1] + a2))
            tab.append(row)
        out[v] = tab
    return out


def lookup(table, venue: str, d: date) -> float | None:
    t = table.get(venue)
    return None if t is None else t[d.weekday()][d.month - 1]


@lru_cache(maxsize=1)
def _model():
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def event_prob(venue_code: str, day: str) -> dict:
    """{"p", "model", "fallback"} 또는 {"error": {code, message}}. day 는 YYYY-MM-DD."""
    try:
        d = date.fromisoformat(str(day)[:10])
    except ValueError:
        return {"error": {"code": "bad_request", "message": f"날짜 형식이 아니다: {day!r}"}}
    try:
        m = _model()
    except (OSError, ValueError) as e:
        return {"error": {"code": "internal", "message": f"모델 파일을 읽지 못했다: {e}"}}
    use = bool(m.get("use"))
    p = lookup(m["table"] if use else m["baseline_table"], venue_code, d)
    if p is None:
        return {"error": {"code": "unknown_venue", "message": f"학습하지 않은 장소: {venue_code}"}}
    return {"p": round(p, 4), "model": MODEL_ID if use else m["baseline_id"], "fallback": not use}
