"""H 연결 함수 (SPEC-v2 §0: 기존 파일 수정 금지 기간의 '연결 함수'). **어디에도 자동으로 연결되지 않는다.**

1. traced_simulate: engine.simulate.simulate 를 **그대로** 실행하면서 내부 에이전트(기존·N차로)와
   router._dispatch 배정 결과를 함께 돌려준다. O4(externality)·O5(bench)가 쓴다.
   구현: 실행하는 동안 simulate._metrics / router._dispatch / router.plan_packages 를 감시 래퍼로 잠시 바꾼다
   (전역 잠금 + 호출 스레드만 기록). 통합 후에는 simulate(..., return_internals=True) 같은 공식 인자로 바꾸면 된다.
2. 라우터 후보 점수에 프론티어 gap 반영: apply_frontier(cands, area) / candidates_with_frontier(...)
3. 패키지 가격에 역혼잡통행료(피구세형) 할인 반영: apply_pigouvian(pkg) / pigouvian_dynamic_discount(...)
4. patched(): 테스트·데모용 컨텍스트 관리자(블록 안에서만 router 에 2·3을 끼운다).

통합 방법(오케스트레이터, B 완료 후):
  router.plan_packages 의 `cands = _candidates(...)` → `cands = hooks_h.apply_frontier(_candidates(...), q["area"])`
  router._finalize 끝(가격 계산 직후) → `pkg = hooks_h.apply_pigouvian(pkg)` (행사 모드만 바뀌고 나머지는 그대로)
"""
from __future__ import annotations

import contextlib
import copy
import threading
import time

from . import geo

_SPY_LOCK = threading.RLock()

# ---------------------------------------------------------------- 1. simulate 내부 엿보기
def traced_simulate(area: str, event_id: str | None, n_users: int = 500, seed: int = 7, adoption: float = 0.3,
                    **kw) -> dict:
    """{"result": simulate 결과, "baseline_agents", "nchalo_agents", "dispatch": [{"pkg","buyers","win","D",
    "elapsed_s"}], "elapsed_s"}. 에이전트 = simulate 내부 dict(anchor, alley_stays, station_t, station, ...)."""
    from . import router, simulate
    me = threading.get_ident()
    rec: dict = {"agents": [], "dispatch": [], "in_plan": 0}
    with _SPY_LOCK:
        om, od, op = simulate._metrics, router._dispatch, router.plan_packages

        def spy_metrics(agents, *a, **k):
            # plan_packages 안의 중첩 simulate(예: 외부비용 캐시가 없을 때 피구 할인이 compute_event 를 부름)는 빼고
            # 바깥 simulate 의 두 번(기존·N차로)만 기록한다 — spy_dispatch 와 같은 규칙
            if threading.get_ident() == me and not rec["in_plan"]:
                rec["agents"].append(agents)
            return om(agents, *a, **k)

        def spy_dispatch(pkg, buyers, win, *a, **k):
            t = time.perf_counter()
            D = od(pkg, buyers, win, *a, **k)
            if threading.get_ident() == me and not rec["in_plan"]:
                rec["dispatch"].append({"pkg": pkg, "buyers": buyers, "win": win, "D": D,
                                        "elapsed_s": time.perf_counter() - t})
            return D

        def spy_plan(*a, **k):
            if threading.get_ident() == me:
                rec["in_plan"] += 1
            try:
                return op(*a, **k)
            finally:
                if threading.get_ident() == me:
                    rec["in_plan"] -= 1

        simulate._metrics, router._dispatch, router.plan_packages = spy_metrics, spy_dispatch, spy_plan
        try:
            t0 = time.perf_counter()
            res = simulate.simulate(area, event_id, n_users=n_users, seed=seed, adoption=adoption, **kw)
            el = time.perf_counter() - t0
        finally:
            simulate._metrics, router._dispatch, router.plan_packages = om, od, op
    if len(rec["agents"]) < 2:
        raise RuntimeError("simulate 내부 에이전트를 읽지 못했습니다(simulate 구조 변경?)")
    return {"result": res, "baseline_agents": rec["agents"][0], "nchalo_agents": rec["agents"][1],
            "dispatch": rec["dispatch"], "elapsed_s": el}


# ---------------------------------------------------------------- 2. 프론티어 → 라우터 후보 점수
FRONTIER_WEIGHT = 0.5       # 효용 가점 = W × clamp(gap / 0.10, −0.3, 1) × 규모 계수 — 가정
FRONTIER_GAP_SCALE = 0.10   # gap 10%p = 가점 최대
FRONTIER_MIN_NIGHT_STORES = 25


def frontier_bonus(alley_code, night_stores: float | None = None, weight: float = FRONTIER_WEIGHT) -> dict:
    """상권 코드 → {"bonus", "gap", "efficiency", "q90", "actual"} (프론티어 점수 없으면 bonus 0, fallback)."""
    from . import frontier
    row = frontier.gap_of(str(alley_code)) if alley_code is not None else None
    if not row:
        return {"bonus": 0.0, "gap": None, "efficiency": None, "fallback": True}
    g = geo.clamp(float(row["gap"]) / FRONTIER_GAP_SCALE, -0.3, 1.0)
    ns = night_stores
    if ns is None:
        try:
            from . import data
            ns = (data.alley(str(alley_code)) or {}).get("night_stores")
        except Exception:
            ns = None
    # 잠재력과 같은 규모 감점: 야간 업종 점포 25곳 미만은 비례(0.3~1)
    size = geo.clamp(float(ns) / FRONTIER_MIN_NIGHT_STORES, 0.3, 1.0) if ns is not None else 1.0
    return {"bonus": round(weight * g * size, 4), "gap": row["gap"], "efficiency": row.get("efficiency"),
            "q90": row.get("q90"), "actual": row.get("actual"), "position": row.get("position"), "fallback": False}


def apply_frontier(cands: list[dict], area: str | None = None, weight: float = FRONTIER_WEIGHT) -> list[dict]:
    """router._candidates 결과(노드 목록)의 'util' 에 프론티어 gap 가점을 더한 **새** 목록.

    골목 가게 노드(role == 'poi', alley_code 있음)만 바뀐다. 각 노드에 'frontier' 요약을 붙인다."""
    out = []
    for n in cands or []:
        m = dict(n)
        if m.get("role") == "poi" and m.get("alley_code"):
            fb = frontier_bonus(m["alley_code"], weight=weight)
            m["util"] = round(float(m.get("util") or 0.0) + fb["bonus"], 4)
            m["frontier"] = fb
        out.append(m)
    return out


def candidates_with_frontier(ctx, start, theme, used, weight: float = FRONTIER_WEIGHT, **kw) -> list[dict]:
    """router._candidates 와 같은 시그니처의 대체 함수."""
    from . import router
    return apply_frontier(router._candidates(ctx, start, theme, used, **kw), getattr(ctx, "area", None), weight)


# ---------------------------------------------------------------- 3. 역혼잡통행료 할인 → 패키지 가격
def _item_lines(pkg: dict) -> list[int]:
    return [i for i, s in enumerate(pkg.get("stops", [])) if s.get("item") and (s.get("list_price") or 0) > 0]


def apply_pigouvian(pkg: dict, mode: str = "replace", refund_rate: float | None = None,
                    cap_won: int | None = None) -> dict:
    """행사 패키지의 가게 할인을 한계 외부비용 기반 할인으로 바꾼(replace) / 더한(add) **새** 패키지.

    - 동선 전체의 완화 외부비용 relief = E_ref(기본 동선: 종료 직후 광장→행사장 역) − Σ(이 동선 거점·시각 MEC)
      − (마지막 거점 근처 역 승차 MEC), 할인 총액 = min(환급률 × relief, 상한) 을 가게 항목 정가 비례로 나눈다.
    - replace: 가게 항목 할인 = 피구 할인 몫(정책 재원), add: 기존 동적 할인 + 피구 할인 몫.
    - 행사 모드가 아니거나 외부비용 표가 없으면 원래 패키지를 복사해 "pigouvian": {"fallback": true} 만 붙인다.
    """
    from . import externality, pricing
    out = copy.deepcopy(pkg)
    meta = out.get("meta") or {}
    ev_id = meta.get("event_id")
    if out.get("mode") != "event" or not ev_id:
        out["pigouvian"] = {"fallback": True, "reason": "행사 모드 아님 — 기존 동적 할인 유지"}
        return out
    try:
        quote = externality.itinerary_discount(out["area"], ev_id, out["stops"], refund_rate=refund_rate,
                                               cap_won=cap_won)
    except Exception as ex:      # 표가 없거나 계산 실패 → 기존 가격 유지
        out["pigouvian"] = {"fallback": True, "reason": f"외부비용 표 없음: {ex}"}
        return out
    idx = _item_lines(out)
    total_list = sum(int(out["stops"][i]["list_price"]) for i in idx) or 1
    remaining = quote["discount_won"]
    shares = {}
    for j, i in enumerate(idx):
        lp = int(out["stops"][i]["list_price"])
        sh = remaining if j == len(idx) - 1 else int(round(quote["discount_won"] * lp / total_list / 100.0)) * 100
        sh = max(0, min(sh, remaining, lp))
        shares[i] = sh
        remaining -= sh
    items = []
    for i, s in enumerate(out["stops"]):
        it = s.get("item")
        if not it:
            continue
        lp = int(it.get("list") or 0)
        base_pkg = int(it.get("package") if it.get("package") is not None else lp)
        pg = shares.get(i, 0)
        if mode == "add":
            pk = max(0, base_pkg - pg)
            fb = " + ".join(x for x in [it.get("funded_by") or "", f"혼잡 완화 환급 {pg:,}원(정책)" if pg else ""] if x)
        else:
            pk = max(0, lp - pg)
            fb = f"혼잡 완화 환급 {pg:,}원(정책·한계외부비용 기반)" if pg else ""
        it2 = dict(it, package=pk, funded_by=fb, pigouvian_won=pg,
                   discount_rate=round((lp - pk) / lp, 3) if lp else 0.0)
        s["item"] = it2
        items.append({"name": f"{s.get('name')} · {it.get('name')}", "list": lp, "package": pk, "funded_by": fb})
    # 가게 외 항목(따릉이·서비스료 등)은 원래 가격표에서 그대로 가져온다
    stop_names = {f"{s.get('name')} · {(s.get('item') or {}).get('name')}" for s in out["stops"] if s.get("item")}
    old = (pkg.get("price") or {}).get("breakdown") or []
    ride_names = ("귀가 택시", "Shared taxi", "Taxi home")
    for b in old:
        if b.get("name") in stop_names or str(b.get("name", "")).startswith(ride_names):
            continue
        items.append(dict(b))
    ride = out.get("ride_home") or {}
    ride_for_price = None
    if ride.get("fare_solo"):
        ride_for_price = {"fare_solo": ride["fare_solo"], "fare_each": ride["fare_each"],
                          "group_size": ride.get("group_size"), "vehicle": ride.get("vehicle")}
    out["price"] = pricing.price_package(items, ride_for_price)
    out["price"]["per_person"] = True
    out["pigouvian"] = {**quote, "mode": mode, "fallback": False,
                        "old_package_total": (pkg.get("price") or {}).get("package_total")}
    return out


def pigouvian_dynamic_discount(congestion_index: float, alley_potential: float, *, area: str | None = None,
                               event_id: str | None = None, stop_ref: str | None = None,
                               slot_start: str | None = None, list_price: int | None = None) -> float:
    """pricing.dynamic_discount 와 같은 앞 두 인자 + 문맥. 문맥이 있으면 피구 할인율(정가 대비, 0~0.5),
    없으면 기존 휴리스틱을 그대로 돌려준다(대체 가능)."""
    from . import externality, pricing
    if not (area and event_id and stop_ref and slot_start and list_price):
        return pricing.dynamic_discount(congestion_index, alley_potential)
    try:
        q = externality.pigouvian_discount(area, event_id, stop_ref, slot_start, list_price=list_price)
    except Exception:
        return pricing.dynamic_discount(congestion_index, alley_potential)
    return round(min(0.5, q.get("discount_rate") or 0.0), 3)


# ---------------------------------------------------------------- 4. 테스트·데모용 임시 연결
@contextlib.contextmanager
def patched(frontier: bool = True, pigouvian: bool = False):
    """with hooks_h.patched(): router.plan_packages(...)  — 블록 안에서만 연결(자동 연결 아님)."""
    from . import router
    with _SPY_LOCK:
        oc, ofin = router._candidates, router._finalize

        def cand(ctx, start, theme, used, **kw):
            return apply_frontier(oc(ctx, start, theme, used, **kw), getattr(ctx, "area", None))

        def fin(pkg, ctx=None):
            p = ofin(pkg, ctx)
            return apply_pigouvian(p) if pigouvian else p

        if frontier:
            router._candidates = cand
        if pigouvian:
            router._finalize = fin
        try:
            yield
        finally:
            router._candidates, router._finalize = oc, ofin
