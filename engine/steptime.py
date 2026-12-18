"""동선 계산(plan_packages) 한 번 안의 단계별 실제 걸린 시간(12-19, AI 답 위 '계산 N가지' 줄).

collect() 안에서 plan_packages 를 부르면, 감싼 함수들(혼잡 예측·막차 확인·귀가 경로·분산 배정)이 이 스레드에서 쓴 시간을
단계마다 모은다. 겹쳐 불리면(분산 배정 안의 막차 확인 등) 안쪽 시간은 바깥에서 빼서 두 번 세지 않는다(배타 시간).
단계 순서는 처음 불린 순서다. collect() 밖(다른 요청·데우기 스레드)에서는 아무것도 하지 않는다.
"""
from __future__ import annotations

import functools
import threading
import time
from contextlib import contextmanager

_tl = threading.local()
_installed = False
_lock = threading.Lock()


def _rec():
    return getattr(_tl, "rec", None)


@contextmanager
def collect(on_step=None):
    """with collect() as steps: ... → steps = [{"name", "ms"}] (처음 불린 순서, 배타 시간).

    on_step(event, name): 단계가 처음 불릴 때 ("start", 이름), 다음 단계가 시작되거나 collect 가 끝날 때 앞 단계 ("done", 이름).
    진행 화면이 '막차 확인 중 → 확인했어요 → 혼잡 예측 중 …'을 차례로 보이게 한다(12-19). 콜백 오류는 계산을 막지 않는다.
    """
    rec = {"order": [], "ms": {}, "stack": [], "on": on_step, "open": None}
    prev = _rec()
    _tl.rec = rec
    out: list[dict] = []
    try:
        yield out
    finally:
        _tl.rec = prev
        if rec["open"]:
            _notify(rec, "done", rec["open"])
        out.extend({"name": n, "ms": int(round(rec["ms"][n]))} for n in rec["order"])


def _notify(rec, event: str, name: str) -> None:
    f = rec.get("on")
    if f is None:
        return
    try:
        f(event, name)
    except Exception:  # noqa: BLE001 - 화면 알림 실패가 계산을 막지 않게
        pass


def _wrap(fn, step: str):
    if getattr(fn, "__steptime__", None):
        return fn

    @functools.wraps(fn)
    def inner(*a, **k):
        rec = _rec()
        if rec is None:
            return fn(*a, **k)
        now = time.perf_counter()
        st = rec["stack"]
        if st:                                   # 바깥 단계는 잠깐 멈춘다
            outer = st[-1]
            rec["ms"][outer[0]] += (now - outer[1]) * 1000.0
        if step not in rec["ms"]:
            rec["ms"][step] = 0.0
            rec["order"].append(step)
            if rec["open"]:
                _notify(rec, "done", rec["open"])
            rec["open"] = step
            _notify(rec, "start", step)
            now = time.perf_counter()             # 알리는 데 쓴 시간은 단계 시간에 넣지 않는다
        st.append([step, now])
        try:
            return fn(*a, **k)
        finally:
            end = time.perf_counter()
            name, t0 = st.pop()
            rec["ms"][name] += (end - t0) * 1000.0
            if st:
                st[-1][1] = end                  # 바깥 단계 다시 잰다
    inner.__steptime__ = True
    return inner


def install() -> None:
    """감쌀 함수: 혼잡(_Ctx.cong) · 막차(homeplan.last_ride) · 귀가 경로(transit_route.apply) · 분산(router.assign_dispersion)."""
    global _installed
    with _lock:
        if _installed:
            return
        from . import homeplan, router, transit_route
        router._Ctx.cong = _wrap(router._Ctx.cong, "forecast_congestion")
        homeplan.last_ride = _wrap(homeplan.last_ride, "subway_arrivals")
        transit_route.apply = _wrap(transit_route.apply, "home_route")
        router.assign_dispersion = _wrap(router.assign_dispersion, "simulate_dispersion")
        _installed = True
