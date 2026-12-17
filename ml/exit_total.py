"""행사 귀가 총량 예측과 밤 단위 conformal 구간 (#193, 리서치 04절 1단계·06절). 실행 시 표준 라이브러리만 쓴다.

    log N = 장소 → 장소×주말 → 장소×주말×시즌 축소 평균            (전날: 달력만)
          + (a_v + b_v · log 도착배수)                              (당일: 행사 전 17~20시 하차 배수)

N 은 행사장 역 21~23시 초과 승차(실측 − 기준선, data/linger.json nights.venue_excess)다. 퇴장 곡선의
모양은 baseline.py 그대로 두고 총량만 예측한다(리서치 04절). 도착배수는 같은 밤 17~20시 하차 ÷ 기준선이다.
장소별 기울기 (a_v, b_v)는 전체 기울기로 당긴 릿지다.

구간은 split conformal: 모델을 고정하고 별도 보정 밤의 |log 잔차| 순위 ceil((n+1)(1−α)) 번째 값 q 로
[N·e^−q, N·e^q] 를 만든다. 학습은 ml/train_exit_total.py, 표는 ml/models/exit_total.json.
"""
from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

MODEL_ID = "exit-total-0.1"
MODEL_PATH = Path(__file__).resolve().parent / "models" / "exit_total.json"


def cells(venue: str, d: date, holiday: bool) -> list[str]:
    we = int(d.weekday() >= 5 or bool(holiday))
    se = int(4 <= d.month <= 10)
    return [venue, f"{venue}|{we}", f"{venue}|{we}|{se}"]


def fit_means(rows, k: float) -> dict:
    """rows: [(venue, date, holiday, log_n)]. 반환 {"global", "cells": {key: [sum, n]}, "k"}."""
    st: dict[str, list[float]] = {}
    for v, d, h, y in rows:
        for c in cells(v, d, h):
            s = st.setdefault(c, [0.0, 0])
            s[0] += y
            s[1] += 1
    g = sum(r[3] for r in rows) / len(rows)
    return {"global": g, "cells": st, "k": k}


def mean_log(m: dict, venue: str, d: date, holiday: bool) -> float:
    mu = m["global"]
    for c in cells(venue, d, holiday):
        s, n = m["cells"].get(c, (0.0, 0))
        mu = (s + m["k"] * mu) / (n + m["k"])
    return mu


def conformal_q(scores, alpha: float) -> float | None:
    """|잔차| 목록의 ceil((n+1)(1−α)) 번째 값. n 이 모자라면 None(유한 상한 없음)."""
    s = sorted(scores)
    k = math.ceil((len(s) + 1) * (1 - alpha))
    return None if k > len(s) else s[k - 1]


@lru_cache(maxsize=1)
def _model():
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def exit_total(venue_code: str, day: str, holiday: bool = False, arrival_mult: float | None = None) -> dict:
    """전날(arrival_mult 없음) 또는 당일(있음) 총량 예측. 예외 없이 {"error": {code, message}}."""
    try:
        d = date.fromisoformat(str(day)[:10])
    except ValueError:
        return {"error": {"code": "bad_request", "message": f"날짜 형식이 아니다: {day!r}"}}
    if arrival_mult is not None and not (isinstance(arrival_mult, (int, float)) and arrival_mult > 0):
        return {"error": {"code": "bad_request", "message": "arrival_mult 는 양수여야 한다"}}
    try:
        m = _model()
    except (OSError, ValueError) as e:
        return {"error": {"code": "internal", "message": f"모델 파일을 읽지 못했다: {e}"}}
    if venue_code not in m["venues"]:
        return {"error": {"code": "unknown_venue", "message": f"학습하지 않은 장소: {venue_code}"}}
    stage = "day_before" if arrival_mult is None else "same_day"
    sm = m["stages"][stage]
    mu = mean_log(sm["means"], venue_code, d, holiday)
    if arrival_mult is not None:
        a, b = sm["slopes"][venue_code]
        mu += a + b * math.log(arrival_mult)
    out = {"total": round(math.exp(mu)), "stage": stage, "model": MODEL_ID,
           "unit": "행사장 역 21~23시 초과 승차(명)"}
    for lvl, q in sm["q"].items():
        out[f"lo{lvl}"] = None if q is None else round(math.exp(mu - q))
        out[f"hi{lvl}"] = None if q is None else round(math.exp(mu + q))
    return out
