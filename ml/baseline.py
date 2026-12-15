"""역 앞 대기 인원 예측 베이스라인 (이슈 #4, #45).

입출력은 contracts/predict.schema.json을 따른다. 표준 라이브러리만 쓴다.

모델: 1분 단위 유체 대기열.
  대기(t+1) = max(0, 대기(t) + 도착(t) - 처리용량(t))
  도착 = 평소 승차 인원 + 행사 종료 후 귀가 인파
  처리용량, 평소 승차 = data/station_capacity.json의 시간대별 값(18:00~25:00). 막차 뒤에는 0.
  그 파일에 없는 역·시간대는 data/transit.json의 평소 이용객으로 대신한다.

대기 인원 실측은 없다. Params는 engine 퇴장 시뮬레이션 결과에 맞춘 값이다(compare.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

MODEL_VERSION = "baseline-0.2"
_ROOT = Path(__file__).resolve().parent.parent
_FIXTURES = Path(__file__).resolve().parent / "fixtures"


@dataclass(frozen=True)
class Params:
    # 앞의 세 값은 ml/compare.py로 engine 퇴장 시뮬레이션에 가장 가깝게 고른 값이다.
    transit_share: float = 1.0   # 관객 중 이 역으로 오는 비율 (기준 시뮬레이션도 전원으로 본다)
    egress_min: int = 20         # 행사 종료 후 귀가 인파가 이어지는 시간(분)
    egress_peak_min: int = 10    # 종료 후 인파가 가장 몰리는 시점(분)
    share_spread: float = 0.3    # p10/p90용: 역으로 오는 인원을 ±30% 흔든다
    warmup_min: int = 180        # start 이전부터 미리 돌려 쌓인 줄을 반영
    fallback_capacity_factor: float = 3.0  # 처리용량 파일에 없을 때: 평소 최대 시간대 이용객 x 이 값


class PredictError(ValueError):
    """code: bad_request | unknown_station | unknown_event | out_of_range | internal"""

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
    """transit.json 형식({"subway": [...]})을 읽어 역 이름·역 코드 -> 역 정보로 만든다."""
    raw = json.loads(Path(path or _pick("transit.json")).read_text(encoding="utf-8"))
    out = {}
    for s in raw["subway"]:
        out[s["name"]] = s
        for sid in s.get("station_ids", []):
            out[_norm_id(sid)] = s
    return out


@lru_cache(maxsize=None)
def load_events(path: str | None = None) -> dict:
    """events.json 형식(행사 목록)을 읽어 행사 ID -> 행사로 만든다."""
    raw = json.loads(Path(path or _pick("events.json")).read_text(encoding="utf-8"))
    return {e["id"]: e for e in raw}


def _service_minute(t: datetime) -> int:
    """하루를 05:00에 끊은 분. 00:30은 전날 영업의 24:30으로 센다."""
    return t.hour * 60 + t.minute + (1440 if t.hour < 5 else 0)


@lru_cache(maxsize=None)
def load_capacity(path: str | None = None) -> dict:
    """station_capacity.json을 읽어 역 이름 -> [(분, 처리용량/분, 평소 승차/분)] (분 오름차순)으로 만든다."""
    raw = json.loads(Path(path or _pick("station_capacity.json")).read_text(encoding="utf-8"))
    out = {}
    for s in raw["stations"]:
        rows = [(_service_minute(datetime.fromisoformat(p["t"])), p["capacity_per_min"] * p.get("availability", 1.0),
                 p["background_per_min"]) for p in s["profile"]]
        out[s["name"]] = sorted(rows)
    return out


def _flow(station: dict, profile: list | None, t: datetime, p: Params) -> tuple[float, float]:
    """시각 t의 (평소 승차/분, 처리용량/분)."""
    m = _service_minute(t)
    if profile and m >= profile[0][0]:
        row = next((r for r in reversed(profile) if r[0] <= m), profile[0])  # 마지막 값(막차 뒤 0)이 그 뒤로 이어진다
        return row[2], row[1]
    hourly = station["hourly"]
    cap = p.fallback_capacity_factor * max(max(hourly["weekday"]), max(hourly["weekend"])) / 60
    return hourly["weekend" if t.weekday() >= 5 else "weekday"][t.hour] / 60, cap


def _wave(minute: datetime, end: datetime | None, people: float, p: Params) -> float:
    """행사 종료 후 귀가 인파의 분당 도착 인원. 종료 직후 늘다가 줄어드는 삼각형."""
    if end is None:
        return 0.0
    x = (minute - end).total_seconds() / 60
    if not 0 <= x < p.egress_min:
        return 0.0
    if x < p.egress_peak_min:
        h = x / p.egress_peak_min
    else:
        h = (p.egress_min - x) / (p.egress_min - p.egress_peak_min)
    return people * h * 2 / p.egress_min  # 삼각형 넓이가 people이 되게


def _simulate(station: dict, profile: list | None, event: dict | None, start: datetime, n: int, step: int,
              p: Params) -> list[float]:
    end = datetime.fromisoformat(event["end"]) if event else None  # 행사 ID는 회차마다 따로다
    people = float((event or {}).get("expected_attendance") or 0) * p.transit_share
    queue, sums = 0.0, [0.0] * n
    for m in range(-p.warmup_min, n * step):
        t = start + timedelta(minutes=m)
        base, capacity = _flow(station, profile, t, p)
        queue = max(0.0, queue + base + _wave(t, end, people, p) - capacity)
        if m >= 0:
            sums[m // step] += queue
    return [round(s / step, 1) for s in sums]  # 구간 [t, t+step) 평균


def _predict(request: dict, params: Params, stations: dict | None, events: dict | None, capacity: dict | None) -> dict:
    try:
        start = datetime.fromisoformat(request["start"])
        horizon = int(request["horizon_min"])
        step = int(request.get("step_min") or 5)
        station_id = request["station_id"]
        inline = request.get("event")
        if inline is not None:  # 요청에 실려 온 행사 정보(#46). data/events.json에 없는 시연 행사용
            inline = {"end": datetime.fromisoformat(inline["end"]).isoformat(),
                      "expected_attendance": float(inline["expected_attendance"])}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise PredictError("bad_request", f"요청 형식 오류: {e}") from e
    if start.tzinfo is None:
        raise PredictError("bad_request", "start에 시간대 오프셋이 없다 (예: +09:00)")
    if not 5 <= horizon <= 240 or step not in (5, 10, 15) or horizon % step:
        raise PredictError("bad_request", "horizon_min은 5~240이고 step_min(5/10/15)의 배수여야 한다")

    table = load_stations() if stations is None else stations
    station = table.get(station_id) or table.get(_norm_id(station_id))  # 역 이름. 역 코드도 받는다
    if station is None:
        raise PredictError("unknown_station", f"모르는 역 이름: {station_id}")
    event = inline
    if event is None and request.get("event_id") is not None:
        event = (load_events() if events is None else events).get(request["event_id"])
        if event is None:
            raise PredictError("unknown_event", f"모르는 행사 ID: {request['event_id']}")

    profile = (load_capacity() if capacity is None else capacity).get(station["name"])
    n = horizon // step
    lo = replace(params, transit_share=params.transit_share * (1 - params.share_spread))
    hi = replace(params, transit_share=params.transit_share * (1 + params.share_spread))
    mid, p10, p90 = (_simulate(station, profile, event, start, n, step, q) for q in (params, lo, hi))
    return {
        "station_id": station_id,
        "model_version": MODEL_VERSION,
        "points": [
            {"t": (start + timedelta(minutes=i * step)).isoformat(),
             "queue_people": mid[i], "p10": p10[i], "p90": p90[i]}
            for i in range(n)
        ],
    }


def predict(request: dict, *, params: Params = Params(), stations: dict | None = None,
            events: dict | None = None, capacity: dict | None = None) -> dict:
    """contracts/predict.schema.json의 request를 받아 response 또는 error를 돌려준다. 예외를 던지지 않는다."""
    try:
        return _predict(request if isinstance(request, dict) else {}, params, stations, events, capacity)
    except PredictError as e:
        return {"error": {"code": e.code, "message": str(e)}}
    except Exception as e:  # 규격상 호출한 쪽은 error 키만 본다
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
