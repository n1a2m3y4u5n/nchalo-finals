"""테스트 전용 가짜 엔진. 실제 engine/ 에는 아무것도 쓰지 않는다.

`make_modules()` 가 SPEC §4 함수 이름을 가진 네임스페이스 dict 를 돌려주고,
`EngineBridge(modules=make_modules())` 로 서버에 주입한다. 호출 기록은 CALLS 에 남는다.
"""
from __future__ import annotations

import copy
import math
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

try:
    import numpy as np
except ImportError:  # numpy 가 없어도 테스트는 돈다
    np = None

AREAS = [
    {"id": "jamsil", "name": "잠실·송파", "center": [37.511, 127.098], "bbox": [37.495, 37.530, 127.055, 127.135]},
    {"id": "mapo", "name": "마포·상암", "center": [37.565, 126.91], "bbox": [37.545, 37.585, 126.885, 126.935]},
    {"id": "yeouido", "name": "여의도·영등포", "center": [37.522, 126.917], "bbox": [37.505, 37.540, 126.885, 126.950]},
]
PLACES = [
    {"code": "POI109", "name": "잠실종합운동장", "name_en": "Jamsil Sports Complex", "category": "공원",
     "area": "jamsil", "lat": 37.515, "lng": 127.073, "polygon": [[37.51, 127.07], [37.52, 127.07], [37.52, 127.08]]},
    {"code": "POI106", "name": "월드컵공원", "name_en": "World Cup Park", "category": "공원",
     "area": "mapo", "lat": 37.568, "lng": 126.897, "polygon": [[37.56, 126.89], [37.57, 126.89], [37.57, 126.9]]},
    {"code": "POI009", "name": "광화문·덕수궁", "name_en": "Gwanghwamun", "category": "고궁·문화유산",
     "area": None, "lat": 37.571, "lng": 126.977, "polygon": [[37.57, 126.97], [37.58, 126.97], [37.58, 126.98]]},
]
ALLEYS = [
    {"code": "3110001", "name": "송리단길", "type": "골목상권", "area": "jamsil", "lat": 37.508, "lng": 127.105,
     "polygon": [[37.50, 127.10], [37.51, 127.10], [37.51, 127.11]], "night_sales_share": 0.31},
    {"code": "3110002", "name": "망원동", "type": "골목상권", "area": "mapo", "lat": 37.556, "lng": 126.905,
     "polygon": [[37.55, 126.90], [37.56, 126.90], [37.56, 126.91]], "night_sales_share": 0.22},
]
EVENTS = [
    {"id": "ev-001", "title": "겨울 콘서트", "kind": "concert", "venue_code": "POI109", "venue_name": "잠실종합운동장",
     "area": "jamsil", "start": "2026-12-12T18:00:00+09:00", "end": "2026-12-12T21:30:00+09:00",
     "expected_attendance": 45000, "source": "sample"},
    {"id": "ev-101", "title": "월드컵공원 빛축제", "kind": "festival", "venue_code": "POI106", "venue_name": "월드컵공원",
     "area": "mapo", "start": "2026-12-20T18:00:00+09:00", "end": "2026-12-20T22:00:00+09:00",
     "expected_attendance": 12000, "source": "sample"},
]
SOURCES = [
    {"file": "alleys.json", "datasets": [{"id": "OA-15572", "name": "상권분석서비스", "license": "공공누리 1유형",
                                          "attribution": "출처: 서울 열린데이터광장"}], "method": "test", "built_at": "2026-11-24"},
    {"file": "hourly_profiles.json", "datasets": [{"id": "OA-14979", "name": "생활인구", "license": "공공누리 1유형",
                                                   "attribution": "출처: 서울특별시·KT, 서울시 통신데이터"}],
     "method": "test", "built_at": "2026-11-24"},
]

DATA = {"areas": AREAS, "places": PLACES, "alleys": ALLEYS, "events": EVENTS, "sources": SOURCES}
CALLS: Counter = Counter()

LEVELS = ["여유", "보통", "약간 붐빔", "붐빔"]


def _rec(name):
    CALLS[name] += 1


# ---------------------------------------------------------------- data
def load(name):
    _rec("data.load")
    if name not in DATA:
        raise FileNotFoundError(name)
    return copy.deepcopy(DATA[name])


def data_dir():
    return Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------- alley_score
def score_alleys(alleys, places):
    _rec("alley_score.score_alleys")
    out = []
    for i, a in enumerate(alleys):
        b = dict(a)
        b.update({"potential": 70.0 - i * 10, "predicted_night_share": 0.4, "gap": 0.09,
                  "reasons": ["야간 매출 비중이 예측보다 낮음"]})
        out.append(b)
    return out


def train(features_all):
    return {"r2": 0.5}


# ---------------------------------------------------------------- congestion
def forecast(place_code, when, events=None):
    _rec("congestion.forecast")
    if place_code == "POI009":
        raise KeyError("no profile")  # 대상 지역 밖 장소
    idx = 0.8 if place_code == "POI109" else 0.3
    people = np.int64(30000) if np is not None else 30000  # numpy 값 직렬화 검사
    return {"level": LEVELS[min(3, int(idx * 4))], "index": idx, "people_est": people, "drivers": ["테스트"]}


def timeline(place_code, start, hours=6, events=None):
    _rec("congestion.timeline")
    return [{"t": f"2026-12-12T{(18 + h) % 24:02d}:00:00+09:00", "level": "보통", "index": 0.4, "people_est": 1000}
            for h in range(hours)]


# ---------------------------------------------------------------- nlp / router
def parse_request(text, defaults=None):
    _rec("nlp.parse_request")
    req = {"area": "jamsil", "mode": "event" if "콘서트" in text else "daily", "event_id": None,
           "start": "2026-12-12T21:30:00+09:00", "duration_min": 180, "party_size": 2,
           "budget_per_person": 50000, "prefs": [], "home": None, "gender": None, "lang": "ko"}
    if defaults:
        req.update(defaults)
    # 컨시어지 조건 슬롯(#224)이 읽는 parsed.matched: 실제 파서처럼 문장에 있는 것만 적는다(아주 단순한 규칙)
    matched = {}
    if "콘서트" in text:
        matched["mode"] = "event"
    for word, key, val in (("둘이", "party_size", 2), ("만원", "budget_per_person", 50000),
                           ("시간", "duration_min", 180), ("야경", "prefs", ["야경"])):
        if word in text:
            matched[key] = val
    if "귀가" in text:
        req["home"] = {"lat": 37.56, "lng": 126.825, "name": "마곡"}
        req["home_name"] = matched["home"] = "마곡"
    if "prefs" in matched:
        req["prefs"] = matched["prefs"]
    req["parsed"] = {"matched": matched}
    return req


def plan_packages(req, k=3):
    _rec("router.plan_packages")
    if req.get("event_id") == "ev-missing":
        raise ValueError("없는 행사")
    if req.get("event_id") == "ev-crash":
        raise RuntimeError("boom")
    return [{"id": f"pkg-{i}", "title": f"테스트 {i}", "mode": req["mode"], "area": req["area"],
             "stops": [], "legs": [], "price": {"list_total": 69000, "package_total": 41700, "saving": 27300,
                                                "saving_rate": 0.4, "breakdown": []},
             "ride_home": None, "dispersion": {"slot": "A", "start_offset_min": 0, "why": "-"},
             "explain": ["테스트"], "data_sources": ["OA-21285"], "nan_value": float("nan")}
            for i in range(k)]


def assign_dispersion(packages, n_buyers):
    return packages


# ---------------------------------------------------------------- simulate / grouping
def simulate(area, event_id, n_users=500, seed=7):
    _rec("simulate.simulate")
    m = {"anchor_peak": 100, "station_peak_15min": 50, "alley_visits": {"3110001": 10}, "alley_gini": 0.5,
         "ride_match_rate": 0.0, "avg_saving_won": 0, "timeline": []}
    return {"baseline": m, "nchalo": {**m, "anchor_peak": 70}, "delta": {"anchor_peak": -30},
            "area": area, "n_users": n_users}


def form_groups(buyers, max_size=4):
    _rec("grouping.form_groups")
    groups = []
    for i in range(0, len(buyers), max_size):
        chunk = buyers[i:i + max_size]
        groups.append({"group_id": f"g{i // max_size}", "members": [b["id"] for b in chunk],
                       "vehicle": "중형" if len(chunk) <= 4 else "대형", "end_alley": "3110001",
                       "end_time": chunk[0]["end_window"][1], "bearing_deg": 270.0,
                       "fare_solo_each": 30000, "fare_share_each": 30000 // len(chunk), "detour_ratio": 1.1})
    return groups


# ---------------------------------------------------------------- running / plogging / registry
def run_course(area, start, distance_km=5.0, plogging=True, when=None):
    _rec("running.run_course")
    return {"line": [[start["lat"], start["lng"]], [start["lat"] + 0.01, start["lng"]]], "distance_km": distance_km,
            "safety_score": 80, "lit_ratio": 0.9, "bins_near": 3, "toilets": [], "water": [],
            "drop_points": [], "notes": [f"plogging={plogging}"], "approximate": True, "area": area}


def verify(image_bytes, meta):
    _rec("plogging.verify")
    return {"accepted": True, "fill_ratio": 0.6, "reward_won": 1000, "reasons": [f"{len(image_bytes)} bytes"],
            "model": "heuristic-v0", "meta_echo": meta}


def trash_hotspots(area):
    _rec("plogging.trash_hotspots")
    return [{"lat": 37.5, "lng": 127.0, "risk": 0.7 if area == "jamsil" else 0.2, "why": ["테스트"]}]


def models():
    _rec("registry.models")
    return [{"id": "alley_potential", "name": "골목 잠재력", "purpose": "테스트", "type": "gbm",
             "status": "implemented", "inputs": ["OA-15572"], "score": math.inf}]


def make_modules(drop: tuple[str, ...] = ()) -> dict:
    """drop: 'module' 또는 'module.func' 를 빼서 엔진 미완성 상태를 흉내 낸다."""
    g = globals()
    spec = {
        "data": ["load", "data_dir"],
        "alley_score": ["train", "score_alleys"],
        "congestion": ["forecast", "timeline"],
        "grouping": ["form_groups"],
        "router": ["plan_packages", "assign_dispersion"],
        "simulate": ["simulate"],
        "running": ["run_course"],
        "plogging": ["verify", "trash_hotspots"],
        "nlp": ["parse_request"],
        "registry": ["models"],
    }
    mods = {}
    for mod, funcs in spec.items():
        if mod in drop:
            continue
        mods[mod] = SimpleNamespace(**{f: g[f] for f in funcs if f"{mod}.{f}" not in drop})
    return mods
