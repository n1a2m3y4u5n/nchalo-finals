"""데이터 로더: app/data/{name}.json 이 있으면 그것을, 없으면 engine/fixtures/{name}.json 을 쓴다.

파일 단위로 대체되므로(A가 일부 파일만 만든 상태) 서로 다른 출처가 섞일 수 있다. 엔진 코드는
alley_code 가 맞지 않아도 거리로 다시 연결하는 등 방어적으로 동작한다.
`source_of(name)` 으로 어떤 출처를 썼는지 확인할 수 있다.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from . import geo

_ENGINE_DIR = Path(__file__).resolve().parent
_APP_DIR = _ENGINE_DIR.parent

_cache: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()
_resolve: dict[str, tuple[float, Path | None, float]] = {}   # name -> (checked_at, path, mtime)
_TTL = 2.0


def _resolved(name: str):
    """경로·mtime 확인을 2초 동안 재사용(파일 시스템 stat 호출 절약)."""
    now = time.monotonic()
    hit = _resolve.get(name)
    if hit and now - hit[0] < _TTL:
        return hit[1], hit[2]
    p = path_of(name)
    m = p.stat().st_mtime if p is not None else 0.0
    _resolve[name] = (now, p, m)
    return p, m


def data_dir() -> Path:
    """app/data (환경변수 NCHALO_DATA_DIR 로 바꿀 수 있다)."""
    env = os.environ.get("NCHALO_DATA_DIR")
    return Path(env) if env else _APP_DIR / "data"


def fixtures_dir() -> Path:
    return _ENGINE_DIR / "fixtures"


def models_dir() -> Path:
    return data_dir() / "models"


def scores_dir() -> Path:
    return data_dir() / "scores"


def _use_fixtures_only() -> bool:
    return os.environ.get("NCHALO_FIXTURES_ONLY", "") not in ("", "0", "false")


def path_of(name: str) -> Path | None:
    name = name[:-5] if name.endswith(".json") else name
    if not _use_fixtures_only():
        p = data_dir() / f"{name}.json"
        if p.is_file() and p.stat().st_size > 2:
            return p
    p = fixtures_dir() / f"{name}.json"
    if p.is_file():
        return p
    return None


def source_of(name: str) -> str:
    p = path_of(name)
    if p is None:
        return "missing"
    return "fixture" if p.parent == fixtures_dir() else "data"


def load(name: str):
    """app/data/{name}.json, 없으면 engine/fixtures/{name}.json. 둘 다 없으면 FileNotFoundError."""
    p, mtime = _resolved(name[:-5] if name.endswith(".json") else name)
    if p is None:
        raise FileNotFoundError(f"데이터 파일 없음: {name}.json (app/data, engine/fixtures 모두)")
    key = str(p)
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
    with p.open(encoding="utf-8") as f:
        value = json.load(f)
    with _lock:
        _cache[key] = (mtime, value)
    return value


def load_or(name: str, default):
    try:
        return load(name)
    except (FileNotFoundError, ValueError, OSError):
        return default


_fp_cache: dict[tuple, str] = {}


def fingerprint(name: str) -> str:
    """파일 내용 기준 지문. 수정 시각을 쓰면 새로 clone할 때마다 모델을 다시 학습·저장해 작업 트리가 더러워진다(#31)."""
    p, mtime = _resolved(name)
    if p is None:
        return "missing"
    src = "fixture" if p.parent == fixtures_dir() else "data"
    key = (str(p), mtime)
    h = _fp_cache.get(key)
    if h is None:
        import hashlib
        h = hashlib.sha1(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
        _fp_cache[key] = h
    return f"{src}:{p.name}:{h}"


def reset_cache() -> None:
    """테스트용: 경로·내용 캐시 비우기."""
    with _lock:
        _cache.clear()
    _resolve.clear()


# ---- 지역 단위 접근자 ---------------------------------------------------------

DEFAULT_AREAS = [
    {"id": "jamsil", "name": "잠실·송파", "center": [37.511, 127.098], "bbox": [37.495, 37.530, 127.055, 127.135]},
    {"id": "mapo", "name": "마포·상암", "center": [37.563, 126.912], "bbox": [37.545, 37.585, 126.885, 126.935]},
    {"id": "yeouido", "name": "여의도·영등포", "center": [37.522, 126.920], "bbox": [37.505, 37.540, 126.885, 126.950]},
]


def areas() -> list[dict]:
    return load_or("areas", DEFAULT_AREAS) or DEFAULT_AREAS


# ---- 임시 지역(3개 지역 밖 '기본 모드', engine.anywhere 가 등록) --------------------------
# id 는 "g_" 로 시작한다. 메모리에만 두고 TEMP_MAX 개를 넘으면 오래 안 쓴 것부터 버린다.
TEMP_MAX = 32
_temp: "OrderedDict[str, dict]" = OrderedDict()


def register_temp_area(area_row: dict, alleys_rows: list[dict], pois_rows: list[dict]) -> None:
    with _lock:
        _temp[area_row["id"]] = {"area": area_row, "alleys": list(alleys_rows), "pois": list(pois_rows),
                                 "alley_idx": {str(a["code"]): a for a in alleys_rows}}
        _temp.move_to_end(area_row["id"])
        while len(_temp) > TEMP_MAX:
            _temp.popitem(last=False)


def temp_area(area_id) -> dict | None:
    with _lock:
        hit = _temp.get(str(area_id)) if str(area_id).startswith("g_") else None
        if hit is not None:
            _temp.move_to_end(str(area_id))
        return hit


def is_temp(area_id) -> bool:
    return str(area_id or "").startswith("g_")


def seoul_stations() -> list[dict]:
    """stations_seoul.json(서울 전 역 좌표·막차, 시간대별 승하차 없음). 없으면 []."""
    doc = load_or("stations_seoul", {}) or {}
    return [s for s in (doc.get("subway") or []) if _has_ll(s)]


def capital_stations() -> list[dict]:
    """stations_seoul.json 의 capital(서울 밖 수도권 역, 방향별 막차 OA-109). 없으면 []."""
    doc = load_or("stations_seoul", {}) or {}
    return [s for s in (doc.get("capital") or []) if _has_ll(s)]


def area(area_id: str) -> dict:
    t = temp_area(area_id)
    if t is not None:
        return t["area"]
    for a in areas():
        if a.get("id") == area_id:
            return a
    for a in DEFAULT_AREAS:
        if a["id"] == area_id:
            return a
    raise KeyError(f"알 수 없는 지역: {area_id}")


def area_center(area_id: str) -> tuple[float, float]:
    a = area(area_id)
    c = a.get("center")
    if c:
        return float(c[0]), float(c[1])
    b = a["bbox"]
    return (b[0] + b[1]) / 2, (b[2] + b[3]) / 2


def _has_ll(x: dict) -> bool:
    return isinstance(x, dict) and x.get("lat") is not None and x.get("lng") is not None


def _in_area(x: dict, area_id: str) -> bool:
    if x.get("area") == area_id:
        return True
    if x.get("area") not in (None, "") or not _has_ll(x):
        return False
    try:
        return geo.in_bbox(float(x["lat"]), float(x["lng"]), area(area_id)["bbox"])
    except KeyError:
        return False


def places(area_id: str | None = None) -> list[dict]:
    rows = [p for p in load_or("places", []) if _has_ll(p)]
    if area_id is None:
        return rows
    return [p for p in rows if _in_area(p, area_id)]


def _index(name: str, key: str) -> dict:
    rows = load_or(name, []) or []
    tag = (name, key, id(rows))
    hit = _idx_cache.get(tag)
    if hit is None:
        hit = {str(r.get(key)): r for r in rows if isinstance(r, dict)}
        _idx_cache.clear() if len(_idx_cache) > 20 else None
        _idx_cache[tag] = hit
    return hit


_idx_cache: dict = {}


def place(code: str) -> dict | None:
    return _index("places", "code").get(str(code))


def alleys(area_id: str | None = None) -> list[dict]:
    t = temp_area(area_id) if area_id is not None else None
    if t is not None:
        return list(t["alleys"])
    rows = [a for a in load_or("alleys", []) if _has_ll(a)]
    if area_id is None:
        return rows
    return [a for a in rows if _in_area(a, area_id)]


def alley(code: str) -> dict | None:
    hit = _index("alleys", "code").get(str(code))
    if hit is None and str(code).startswith("g_"):
        t = temp_area(str(code).split("-")[0])
        hit = t["alley_idx"].get(str(code)) if t else None
    return hit


_SPOT_KINDS = ("walk", "exhibit", "popup")


def _activity_rows() -> list[dict]:
    """data/activities.json(놀거리·문화, #activities). 없으면 []."""
    doc = load_or("activities", {}) or {}
    rows = doc.get("places") if isinstance(doc, dict) else doc
    return [p for p in (rows or []) if isinstance(p, dict) and _has_ll(p)]


def activity_spots(area_id: str | None = None) -> list[dict]:
    """골목에 붙지 않는 무료 정거장(산책·전시·팝업). 지역 bbox(임시 지역 포함) 안만."""
    rows = [p for p in _activity_rows() if p.get("kind") in _SPOT_KINDS]
    if area_id is None:
        return rows
    b = area(area_id)["bbox"]
    return [p for p in rows if geo.in_bbox(float(p["lat"]), float(p["lng"]), b)]


def pois(area_id: str | None = None) -> list[dict]:
    """가게(pois.json) + 돈 내는 놀거리(activities.json: 노래방·보드게임 등, LP·재즈바)."""
    acts = [p for p in _activity_rows() if p.get("kind") not in _SPOT_KINDS]
    t = temp_area(area_id) if area_id is not None else None
    if t is not None:
        b = t["area"]["bbox"]
        have = {p.get("id") for p in t["pois"]}
        return list(t["pois"]) + [p for p in acts if p.get("id") not in have
                                  and geo.in_bbox(float(p["lat"]), float(p["lng"]), b)]
    rows = [p for p in load_or("pois", []) if _has_ll(p)] + acts
    if area_id is None:
        return rows
    b = area(area_id)["bbox"]
    return [p for p in rows if geo.in_bbox(float(p["lat"]), float(p["lng"]), b)]


def transit() -> dict:
    t = load_or("transit", {}) or {}
    return {"subway": [s for s in t.get("subway", []) if _has_ll(s)],
            "bike": [b for b in t.get("bike", []) if _has_ll(b)]}


def subway(area_id: str | None = None, margin_km: float = 0.8) -> list[dict]:
    rows = transit()["subway"]
    if area_id is None:
        return rows
    b = area(area_id)["bbox"]
    if is_temp(area_id):                  # 임시 지역: 서울 전 역 자료를 합친다(같은 이름은 transit.json 우선)
        have = {s.get("name") for s in rows}
        rows = rows + [s for s in seoul_stations() if s.get("name") not in have]
    m = margin_km / 111.0
    return [s for s in rows if s.get("area") == area_id
            or geo.in_bbox(float(s["lat"]), float(s["lng"]), [b[0] - m, b[1] + m, b[2] - m, b[3] + m])]


def bikes(area_id: str | None = None) -> list[dict]:
    rows = transit()["bike"]
    if area_id is None:
        return rows
    b = area(area_id)["bbox"]
    return [s for s in rows if s.get("area") == area_id or geo.in_bbox(float(s["lat"]), float(s["lng"]), b)]


SAFETY_KEYS = ("streetlights", "safe_routes", "toilets", "water", "bins", "lockers", "trails")


def safety(area_id: str | None = None) -> dict:
    s = load_or("safety", {}) or {}
    out = {k: list(s.get(k, []) or []) for k in SAFETY_KEYS}
    if area_id is None:
        return out
    b = area(area_id)["bbox"]

    def pin(x):
        return _has_ll(x) and geo.in_bbox(float(x["lat"]), float(x["lng"]), b)

    def lin(x):
        line = x.get("line") or []
        return any(geo.in_bbox(float(p[0]), float(p[1]), b) for p in line)

    for k in ("streetlights", "toilets", "water", "bins", "lockers"):
        out[k] = [x for x in out[k] if pin(x)]
    for k in ("safe_routes", "trails"):
        out[k] = [x for x in out[k] if lin(x)]
    return out


def hourly_profiles() -> dict:
    return load_or("hourly_profiles", {}) or {}


def events(area_id: str | None = None) -> list[dict]:
    rows = load_or("events", []) or []
    if area_id is None:
        return rows
    return [e for e in rows if e.get("area") == area_id]


def event(event_id: str) -> dict:
    for e in load_or("events", []) or []:
        if e.get("id") == event_id:
            return e
    raise KeyError(f"알 수 없는 행사 id: {event_id}")


def od_demand(area_id: str) -> list[dict]:
    od = load_or("od_demand", {}) or {}
    rows = od.get(area_id) or []
    return [r for r in rows if _has_ll(r) and (r.get("share") or 0) > 0]


def sources() -> list[dict]:
    return load_or("sources", []) or []


def status() -> dict:
    names = ["areas", "places", "alleys", "alley_features_all", "pois", "transit", "safety",
             "hourly_profiles", "events", "od_demand", "sources"]
    return {n: source_of(n) for n in names}
