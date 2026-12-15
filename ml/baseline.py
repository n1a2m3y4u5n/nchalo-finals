"""역 앞 대기 인원 예측 베이스라인 (이슈 #4).

입출력은 contracts/predict.schema.json을 따른다. 표준 라이브러리만 쓴다.

모델: 1분 단위 유체 대기열.
  대기(t+1) = max(0, 대기(t) + 도착(t) - 처리용량)
  도착 = 평소 시간대별 이용객 + 행사 종료 후 귀가 인파
  처리용량 = 그 역의 평소 최대 시간대 이용객 (평소에는 줄이 안 생긴다고 가정)

Params의 값은 전부 가정치다. 정답 데이터가 생기면 evaluate.py로 맞춘다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

MODEL_VERSION = "baseline-0.1"
_ROOT = Path(__file__).resolve().parent.parent
_FIXTURES = Path(__file__).resolve().parent / "fixtures"


@dataclass(frozen=True)
class Params:
    transit_share: float = 0.5   # 관객 중 이 역으로 오는 비율
    share_spread: float = 0.3    # p10/p90용: transit_share를 ±30% 흔든다
    egress_min: int = 45         # 행사 종료 후 귀가 인파가 이어지는 시간(분)
    egress_peak_min: int = 10    # 종료 후 인파가 가장 몰리는 시점(분)
    capacity_factor: float = 1.0  # 처리용량 = 평소 최대 시간대 이용객 x 이 값
    warmup_min: int = 180        # start 이전부터 미리 돌려 쌓인 줄을 반영


class PredictError(ValueError):
    """code: bad_request | unknown_station | unknown_event"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _norm_id(station_id: str) -> str:
    return str(station_id).lstrip("0") or "0"


def _pick(name: str) -> Path:
    real = _ROOT / "data" / name
    return real if real.exists() else _FIXTURES / name.replace(".json", ".sample.json")


@lru_cache(maxsize=None)
def load_stations(path: str | None = None) -> dict:
    """transit.json 형식({"subway": [...]})을 읽어 역 코드 -> 역 정보로 만든다."""
    raw = json.loads(Path(path or _pick("transit.json")).read_text(encoding="utf-8"))
    out = {}
    for s in raw["subway"]:
        for sid in s.get("station_ids", []):
            out[_norm_id(sid)] = s
    return out


@lru_cache(maxsize=None)
def load_events(path: str | None = None) -> dict:
    """events.json 형식(행사 목록)을 읽어 행사 ID -> 행사로 만든다."""
    raw = json.loads(Path(path or _pick("events.json")).read_text(encoding="utf-8"))
    return {e["id"]: e for e in raw}


def _event_ends(event: dict) -> list[datetime]:
    end = datetime.fromisoformat(event["end"])
    days = event.get("occurrences") or [end.date().isoformat()]
    return [datetime.combine(datetime.fromisoformat(d).date(), end.timetz()) for d in days]


def _wave(minute: datetime, ends: list[datetime], people: float, p: Params) -> float:
    """행사 종료 후 귀가 인파의 분당 도착 인원. 종료 직후 늘다가 줄어드는 삼각형."""
    total = 0.0
    for end in ends:
        x = (minute - end).total_seconds() / 60
        if 0 <= x < p.egress_min:
            if x < p.egress_peak_min:
                h = x / p.egress_peak_min
            else:
                h = (p.egress_min - x) / (p.egress_min - p.egress_peak_min)
            total += people * h * 2 / p.egress_min  # 삼각형 넓이가 people이 되게
    return total


def _simulate(station: dict, event: dict | None, start: datetime, n: int, step: int, p: Params) -> list[float]:
    hourly = station["hourly"]
    capacity = p.capacity_factor * max(max(hourly["weekday"]), max(hourly["weekend"])) / 60
    ends = _event_ends(event) if event else []
    people = (event or {}).get("expected_attendance", 0) * p.transit_share
    queue, sums = 0.0, [0.0] * n
    for m in range(-p.warmup_min, n * step):
        t = start + timedelta(minutes=m)
        base = hourly["weekend" if t.weekday() >= 5 else "weekday"][t.hour] / 60
        queue = max(0.0, queue + base + _wave(t, ends, people, p) - capacity)
        if m >= 0:
            sums[m // step] += queue
    return [round(s / step, 1) for s in sums]  # 구간 [t, t+step) 평균


def predict(request: dict, *, params: Params = Params(), stations: dict | None = None,
            events: dict | None = None) -> dict:
    """contracts/predict.schema.json의 request를 받아 response를 돌려준다."""
    try:
        start = datetime.fromisoformat(request["start"])
        horizon = int(request["horizon_min"])
        step = int(request.get("step_min") or 5)
        station_id = request["station_id"]
    except (KeyError, TypeError, ValueError) as e:
        raise PredictError("bad_request", f"요청 형식 오류: {e}") from e
    if start.tzinfo is None:
        raise PredictError("bad_request", "start에 시간대 오프셋이 없다 (예: +09:00)")
    if not 5 <= horizon <= 240 or step not in (5, 10, 15):
        raise PredictError("bad_request", "horizon_min은 5~240, step_min은 5/10/15")

    station = (load_stations() if stations is None else stations).get(_norm_id(station_id))
    if station is None:
        raise PredictError("unknown_station", f"모르는 역 코드: {station_id}")
    event = None
    if request.get("event_id") is not None:
        event = (load_events() if events is None else events).get(request["event_id"])
        if event is None:
            raise PredictError("unknown_event", f"모르는 행사 ID: {request['event_id']}")

    n = max(1, horizon // step)
    lo = replace(params, transit_share=params.transit_share * (1 - params.share_spread))
    hi = replace(params, transit_share=params.transit_share * (1 + params.share_spread))
    mid, p10, p90 = (_simulate(station, event, start, n, step, q) for q in (params, lo, hi))
    return {
        "station_id": station_id,
        "model_version": MODEL_VERSION,
        "points": [
            {"t": (start + timedelta(minutes=i * step)).isoformat(),
             "queue_people": mid[i], "p10": p10[i], "p90": p90[i]}
            for i in range(n)
        ],
    }
