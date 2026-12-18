"""추천 후보 거르기(#755, 사용성 시험 N02·N04).

엔진이 만든 패키지 가운데 손님에게 보이면 안 되는 안을 뺀다. /api/plan·상담·상담 도구가 모두 plan_with_demo 를 거치므로 거기서 부른다.

- 골목 가게(kind="alley")가 하나도 없는 안: 늦은 시각에 골목이 매진·영업 끝이면 첫 장소만 남은 0분 코스(23:37–23:37, 1,500원)가 나왔다.
- 골목 가게에 머무는 시간이 0분 이하인 안.
- 귀가 마감(req.home_by)을 넘겨 집에 닿는 안: 집 정거장(kind="home")의 arrive 가 마감보다 늦으면 뺀다.
  모두 넘기면 코스 길이를 넘친 만큼 줄여 한 번 더 계산한다. 그래도 안 되면 이유와 바꿀 조건을 담은 422 를 낸다.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Callable

from .errors import ApiError

MIN_DURATION = 30   # 다시 계산할 때 코스 길이 하한(분)
SLACK_MIN = 10      # 다시 계산할 때 더 줄이는 여유(분)


def _t(s: Any) -> dt.datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return dt.datetime.fromisoformat(s)
    except ValueError:
        return None


def _hm(t: dt.datetime) -> str:
    return t.strftime("%H:%M:%S" if t.second else "%H:%M")


def has_visit(p: dict) -> bool:
    """골목 가게가 한 곳 이상이고, 모든 골목 가게에 1분 이상 머문다."""
    stops = [s for s in p.get("stops") or [] if isinstance(s, dict)]
    if not stops:
        return True   # 정거장 정보가 없는 모양(목 엔진 등)은 거르지 않는다
    shops = [s for s in stops if s.get("kind") == "alley"]
    if not shops:
        return False
    for s in shops:
        a, d = _t(s.get("arrive")), _t(s.get("depart"))
        if a and d and d <= a:
            return False
    return True


def home_arrive(p: dict) -> dt.datetime | None:
    for s in reversed(p.get("stops") or []):
        if isinstance(s, dict) and s.get("kind") == "home":
            return _t(s.get("arrive"))
    return None


def _on_time(p: dict, home_by: dt.datetime) -> bool:
    arrival = home_arrive(p)
    return arrival is None or arrival <= home_by


def guard(packages: Any, req: dict, recompute: Callable[[dict], Any] | None = None) -> Any:
    """거른 패키지 목록. 목록이 아니면 그대로 돌려준다(엔진 오류 모양을 바꾸지 않는다)."""
    if not isinstance(packages, list):
        return packages
    raw = [p for p in packages if isinstance(p, dict)]
    if not raw:
        return packages
    kept = [p for p in raw if has_visit(p)]
    if not kept:
        raise ApiError(422, "이 시간에는 문을 연 골목 가게가 없어요. 시작 시각을 당기거나 다른 동네를 골라 주세요.",
                       {"code": "no_open_shops"})
    home_by = _t(req.get("home_by"))
    if home_by is None:
        return kept
    ok = [p for p in kept if _on_time(p, home_by)]
    if ok:
        return ok
    best = min(home_arrive(p) for p in kept)  # 여기까지 온 후보는 모두 도착 시각을 알고 마감을 넘겼다.
    over = math.ceil((best - home_by).total_seconds() / 60)
    dur = int(req.get("duration_min") or 0)
    if recompute is not None and dur > MIN_DURATION:
        # 여유분을 뺀 값이 30분 미만이어도 최소 코스는 한 번 검사한다. 방문지가 바뀌면 이동도 짧아질 수 있다.
        shorter = max(MIN_DURATION, dur - over - SLACK_MIN)
        again = recompute({**req, "duration_min": shorter})
        if isinstance(again, list):
            visits = [p for p in again if isinstance(p, dict) and has_visit(p)]
            ok = [p for p in visits if _on_time(p, home_by)]
            if ok:
                return ok
            best = min(best, min((home_arrive(p) for p in visits), default=best))
    raise ApiError(422, f"{_hm(home_by)}까지 집에 닿는 코스를 찾지 못했어요. 가장 빠른 안도 {_hm(best)}에 도착해요. "
                        f"시작 시각을 당기거나 귀가 시각을 늦춰 주세요.",
                   {"code": "home_by_unreachable", "home_by": req.get("home_by"), "earliest": best.isoformat()})
