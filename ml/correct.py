"""서울시 인구 예측 보정 (#133). 실행 시에는 표준 라이브러리만 쓴다.

    보정값 = 서울시 예측 중간값 × exp(b[장소, 대상 시간대, h])

b 는 자체 수집 짝(서울시 예측 ↔ 이후 관측)으로 잰 로그 편향을 계층 축소한 값이다
(전체 → 장소 → 장소×시간대×h). 자료가 적은 칸은 위 단계 값으로 당겨진다.
p10·p90 은 학습 잔차의 h별 분위수다. 학습은 ml/train_correct.py, 결과표는 ml/models/fcst_correct.json.

검증 기간에 서울시 예측보다 나아지지 않았으면 모델 파일의 use 가 false 이고, 그때는 서울시 값을
그대로 돌려준다(fallback: true). 학습하지 않은 장소도 같다.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path

MODEL_ID = "fcst-correct-0.1"
MODEL_PATH = Path(__file__).resolve().parent / "models" / "fcst_correct.json"
HOUR_BINS = (0, 6, 11, 17, 21)  # 새벽·오전·낮·저녁(17~20)·밤(21~23)


def hour_bin(hour: int) -> int:
    return max(i for i, b in enumerate(HOUR_BINS) if hour >= b)


def h_group(h: int) -> int:
    return 0 if h <= 2 else 1 if h <= 5 else 2  # 1~2, 3~5, 6~12시간 앞


def cell_key(place: str, hbin: int, hg: int) -> str:
    return f"{place}|{hbin}|{hg}"


class CorrectError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@lru_cache(maxsize=None)
def load_model(path: str | None = None) -> dict | None:
    p = Path(path) if path else MODEL_PATH
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def bias(model: dict, place: str, hbin: int, hg: int) -> float | None:
    """장소×시간대×h 칸의 축소 로그 편향. 학습하지 않은 장소는 None."""
    if place not in model["place"]:
        return None
    return model["cell"].get(cell_key(place, hbin, hg), model["place"][place])


def _correct(request: dict, model: dict | None) -> dict:
    try:
        place = str(request["place_code"])
        issued = datetime.fromisoformat(request["issued"])
        rows = [(datetime.fromisoformat(f["t"]), float(f["min"]), float(f["max"])) for f in request["fcst"]]
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise CorrectError("bad_request", f"요청 형식 오류: {e}") from e
    if issued.tzinfo is None:
        raise CorrectError("bad_request", "issued에 시간대 오프셋이 없다 (예: +09:00)")
    usable = bool(model and model.get("use") and place in model["place"])  # 학습 안 한 장소는 서울시 값 그대로
    points = []
    for t, lo, hi in rows:
        mid = (lo + hi) / 2
        pt = {"t": t.isoformat(), "seoul_mid": round(mid), "corrected": round(mid), "p10": None, "p90": None}
        if usable and mid > 0:
            h = min(12, max(1, round((t - issued).total_seconds() / 3600)))
            b = bias(model, place, hour_bin(t.hour), h_group(h))
            q10, q90 = model["resid_q"][str(h_group(h))]
            pt.update(corrected=round(mid * math.exp(b)), p10=round(mid * math.exp(b + q10)),
                      p90=round(mid * math.exp(b + q90)))
        points.append(pt)
    out = {"points": points, "model": MODEL_ID}
    if not usable:
        out["fallback"] = True
    return out


def correct(request: dict, *, model: dict | None = None) -> dict:
    """서울시 예측을 보정한다. 예외를 던지지 않는다. 쓸 모델이 없으면 서울시 값 그대로(fallback)."""
    m = load_model() if model is None else model
    try:
        return _correct(request if isinstance(request, dict) else {}, m)
    except CorrectError as e:
        return {"error": {"code": e.code, "message": str(e)}}
    except Exception as e:  # 호출한 쪽은 error 키만 본다
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
