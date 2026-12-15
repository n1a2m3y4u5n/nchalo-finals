"""베이스라인을 engine의 퇴장 시뮬레이션 결과(data/scores/exit_waves.json)와 비교한다.

대기 인원 실측이 없어서 그 시뮬레이션의 '한꺼번에 퇴장' 대기열을 기준값으로 쓴다.
engine 코드는 import하지 않고 결과 파일만 읽는다.

    python -m ml.compare
"""
from __future__ import annotations

import json
from pathlib import Path

from .baseline import Params, PredictError, predict
from .evaluate import evaluate

EXIT_WAVES = Path(__file__).resolve().parent.parent / "data" / "scores" / "exit_waves.json"


def compare(params: Params = Params(), path: Path = EXIT_WAVES, horizon_min: int = 120) -> list[dict]:
    """줄이 생기는 행사마다 {event_id, station, ref_max, pred_max, mae, coverage}를 돌려준다."""
    rows = []
    for event_id, plan in json.loads(path.read_text(encoding="utf-8"))["plans"].items():
        if plan["all_at_once"]["queue_max"] <= 0:
            continue
        observed = {pt["t"]: pt["queue_all_at_once"] for pt in plan["timeline"]}
        request = {"station_id": plan["station"]["name"], "event_id": event_id,
                   "start": plan["end_time"], "horizon_min": horizon_min, "step_min": 5}
        try:
            response = predict(request, params=params)
        except PredictError as e:
            rows.append({"event_id": event_id, "station": plan["station"]["name"], "error": e.code})
            continue
        result = evaluate(response, observed)
        rows.append({"event_id": event_id, "station": plan["station"]["name"],
                     "ref_max": max(observed.values()),
                     "pred_max": max(pt["queue_people"] for pt in response["points"]),
                     "mae": result["mae"], "coverage": result["coverage"]})
    return rows


if __name__ == "__main__":
    rows = compare()
    for r in rows:
        print(r)
    ok = [r for r in rows if "mae" in r and r["mae"] is not None]
    if ok:
        print(f"행사 {len(ok)}건 평균 MAE {sum(r['mae'] for r in ok) / len(ok):.0f}명")
