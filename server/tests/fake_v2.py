"""테스트 전용 가짜 SPEC-v2 엔진 모듈(linger·frontier·externality·exitwave·hooks_walknet).

`env.engine._modules.update(make_modules())` 로 helpers.Env 의 가짜 엔진에 붙인다. 호출 기록은 CALLS.
"""
from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

CALLS: Counter = Counter()
STATE: dict = {"installed": False}

VENUES = [
    {"code": "POI109", "slug": "jamsil-sports", "name": "잠실종합운동장", "name_en": "Jamsil Sports Complex",
     "area": "jamsil", "venue_stations": ["종합운동장(2)"], "primary_station": "종합운동장(2)",
     "neighbour_stations": ["잠실새내(2)"], "missing_stations": []},
    {"code": "POI127", "slug": "olympic-park", "name": "올림픽공원(KSPO돔)", "name_en": "Olympic Park",
     "area": "jamsil", "venue_stations": ["올림픽공원(5)"], "primary_station": "올림픽공원(5)",
     "neighbour_stations": ["방이(5)"], "missing_stations": []},
]


def _venue(v):
    for x in VENUES:
        if v in (x["code"], x["slug"], x["name"]):
            return x
    raise KeyError(f"알 수 없는 행사장: {v}")


# ---------------------------------------------------------------- linger
def eli_table(period_type=None):
    CALLS["linger.eli_table"] += 1
    return [{"venue_code": "POI109", "venue": "잠실종합운동장", "area": "jamsil", "period_type": "all",
             "period": "all", "eli": 0.0367, "ci": [0.0287, 0.0447], "n_nights": 604}]


def model_card():
    CALLS["linger.model_card"] += 1
    return {"id": "linger-eli-v1", "status": "implemented", "fallback": False,
            "eli": {"headline": [{"venue_code": "POI109", "eli": 0.0367}]},
            "forecaster": {"validation": {
                "annual": {"logit_C0.03": {"auc": 0.8404, "f1": 0.59, "base_rate": 0.24},
                           "baseline_last_year_rate": {"auc": 0.8082},
                           "baseline_weekday_season_freq_2024": {"auc": 0.8581}},
                "short": {"logit_C0.01": {"auc": 0.8644}}}}}


def venues():
    return [dict(v) for v in VENUES]


def venue_report(venue_code, year=None):
    CALLS["linger.venue_report"] += 1
    v = _venue(venue_code)
    if year == 2099:
        raise ValueError(f"알 수 없는 기간: {year}")
    return {"venue": v, "eli": {"venue_code": v["code"], "period": year or "all", "eli": 0.04},
            "eli_by_month": [], "eli_by_weekday": [], "eli_by_year": [], "events": [{"date": "2025-07-01"}],
            "data_sources": ["OA-12921", "OA-12252"]}


# ---------------------------------------------------------------- frontier
def frontier_scores(area=None):
    CALLS["frontier.frontier_scores"] += 1
    rows = [{"code": "3110001", "area": "jamsil", "actual": 0.2, "q50": 0.25, "q90": 0.4, "gap": 0.2,
             "efficiency": 0.5, "interval": [0.1, 0.4]},
            {"code": "3110002", "area": "mapo", "actual": 0.3, "q50": 0.3, "q90": 0.35, "gap": 0.05,
             "efficiency": 0.86, "interval": [0.2, 0.35]}]
    return [r for r in rows if area is None or r["area"] == area]


def frontier_payload(area):
    CALLS["frontier.api_payload"] += 1
    return {"area": area, "alleys": frontier_scores(area), "model": {"id": "frontier-qgbm-v1"},
            "data_sources": ["OA-15572"], "fallback": False}


# ---------------------------------------------------------------- externality
def externality_table(area, event_id=None, scenario=None):
    CALLS["externality.externality_table"] += 1
    if event_id == "ev-nope":
        raise KeyError(f"알 수 없는 행사 id: {event_id}")
    return [{"stop_ref": "POI109", "kind": "station", "slot_start": "2026-12-12T21:30:00+09:00",
             "mec_won": 1200, "discount_won": 600, "scenario": "nchalo", "event": event_id or "ev-002"}]


def externality_payload(area, event_id=None):
    CALLS["externality.api_payload"] += 1
    if event_id == "ev-nope":
        raise KeyError(f"알 수 없는 행사 id: {event_id}")
    return {"area": area, "event_id": event_id or "ev-002", "table": externality_table(area, event_id),
            "budget": {"pigouvian": 1}, "simulated": True}


# ---------------------------------------------------------------- exitwave
def plan_exit_waves(venue_code="POI109", attendance=None, end_time=None, sections=6, **kw):
    CALLS["exitwave.plan_exit_waves"] += 1
    if venue_code == "POI999":
        raise KeyError(f"알 수 없는 행사장: {venue_code}")
    return {"venue_code": venue_code, "attendance": attendance, "end_time": end_time, "n_sections": sections,
            "kwargs": kw, "waves": [{"section": 1, "release_min": 0}], "simulated": True}


# ---------------------------------------------------------------- bench
BENCH_DEFAULT = {"area": "jamsil", "event_id": "ev-002", "n_users": 500, "seeds": list(range(1, 21))}


def run_benchmark(area="jamsil", event_id="ev-002", n_users=500, seeds=None):
    CALLS["bench.run_benchmark"] += 1
    seeds = list(seeds) if seeds is not None else list(range(1, 21))
    params = {"area": area, "event_id": event_id, "n_users": n_users, "seeds": seeds}
    if event_id == "ev-nope":
        raise KeyError(f"알 수 없는 행사 id: {event_id}")
    return {"params": params, "summary": {"gfbr": {"ride_match_rate": {"mean": 0.211, "sd": 0.02}}},
            "notes": ["가상 이용자 시뮬레이션(실측 아님)."], "cached": params == BENCH_DEFAULT}


# ---------------------------------------------------------------- hooks_walknet
def install():
    CALLS["hooks_walknet.install"] += 1
    STATE["installed"] = True
    return {"leg_between": True, "run_course": True, "graphs": {"jamsil": True}}


def warm(areas=None):
    CALLS["hooks_walknet.warm"] += 1
    return {"jamsil": True, "mapo": True, "yeouido": False}


def installed():
    return {"leg_between": STATE["installed"], "run_course": STATE["installed"], "graphs": {"jamsil": True}}


def route(req):
    CALLS["hooks_walknet.route"] += 1
    if req["a"]["lat"] < 37.4:
        raise ValueError("출발 지점이 보행 네트워크에서 너무 멉니다")
    return {"area": req["area"], "mode": req["mode"], "line": [[req["a"]["lat"], req["a"]["lng"]],
                                                                [req["b"]["lat"], req["b"]["lng"]]],
            "distance_km": 0.5, "minutes": 7.0, "lit_ratio": 0.8, "fallback": False, "echo": req}


def make_modules(drop: tuple[str, ...] = ()) -> dict:
    CALLS.clear()
    STATE["installed"] = False
    mods = {
        "linger": SimpleNamespace(eli_table=eli_table, model_card=model_card, venues=venues, venue_report=venue_report),
        "frontier": SimpleNamespace(frontier_scores=frontier_scores, api_payload=frontier_payload),
        "externality": SimpleNamespace(externality_table=externality_table, api_payload=externality_payload),
        "exitwave": SimpleNamespace(plan_exit_waves=plan_exit_waves),
        "bench": SimpleNamespace(run_benchmark=run_benchmark),
        "hooks_walknet": SimpleNamespace(install=install, warm=warm, installed=installed, route=route),
    }
    return {k: v for k, v in mods.items() if k not in drop}
