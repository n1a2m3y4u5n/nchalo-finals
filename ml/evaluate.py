"""평가 지표 (이슈 #4). 관측값이 생기면 predict() 결과와 비교한다."""
from __future__ import annotations


def evaluate(response: dict, observed: dict[str, float]) -> dict:
    """response의 points를 관측값({시각 문자열: 대기 인원})과 비교한다.

    돌려주는 값:
      n        비교한 시점 수 (관측값이 있는 시점만)
      mae      평균 절대 오차 (명)
      coverage 관측값이 p10~p90 안에 든 비율. 잘 맞으면 0.8 근처.
    """
    pairs = [(pt, observed[pt["t"]]) for pt in response["points"] if pt["t"] in observed]
    if not pairs:
        return {"n": 0, "mae": None, "coverage": None}
    mae = sum(abs(pt["queue_people"] - y) for pt, y in pairs) / len(pairs)
    banded = [(pt, y) for pt, y in pairs if "p10" in pt and "p90" in pt]
    coverage = (sum(pt["p10"] <= y <= pt["p90"] for pt, y in banded) / len(banded)) if banded else None
    return {"n": len(pairs), "mae": round(mae, 2), "coverage": coverage}
