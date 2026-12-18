"""장소 활성 등급: 핫플 · 숨은 핫플 · 보통 (방법: docs/HIDDEN-HOT.md, 기준값: engine/place_tier.json).

붐빔 점수(0~1) = 그 가게가 속한 서울 상권의 실측 네 값을 서울 상권 1,650곳 안 백분위로 바꿔 가중 평균한 값.
  - 21~24시 유동인구 밀도 = footfall_21_24 / area_m2 (서울시 상권분석서비스 길단위 유동인구, OA-15568) 35%
  - 21~24시 추정매출 밀도 = sales_21_24 / area_m2 (서울시 상권분석서비스 추정매출, OA-15572) 35%
  - 하루 전체 유동인구 밀도 = footfall_total / area_m2 15%, 하루 전체 추정매출 밀도 = sales_total / area_m2 15%
    (낮에 유명한 곳도 '핫플'로 보도록)
가게 자체의 평점·리뷰 자료는 없다. 평점을 지어내지 않고, 등급은 상권 단위 실측값으로만 매긴다.

등급
  - 핫플: 붐빔 점수가 서울 상위 20% 이상(hot_min_score), 또는 alley_score 가 '이미 밤 상권'(앵커)으로 본 곳.
  - 숨은 핫플: 붐빔 점수가 같은 지역(지도 범위) 상권 중앙값보다 낮고, 아래 품질 조건을 모두 만족.
      · 밤에 문 연 근거가 있다(capacity.night_status: 21~24시 외식 매출 하한·밤 영업 점포 1곳 이상)
      · 상권 폐업률이 hidden_max_close_rate 이하
      · 가게 인허가일(since)이 있으면 hidden_min_open_days 이상 영업(카카오 가게는 이 값이 없어 상권 조건만 본다)
    영업시간 안에 들르는지는 동선 평가(_evaluate)가 따로 지킨다.
  - 보통: 그 밖(자료가 모자란 곳 포함).
"""
from __future__ import annotations

import bisect
import json
import math
import statistics
import threading
from datetime import date
from pathlib import Path

from . import capacity, data, geo

HOT, HIDDEN, NORMAL = "hot", "hidden", "normal"
LABEL_KO = {HOT: "핫플", HIDDEN: "숨은 핫플", NORMAL: None}
LABEL_EN = {HOT: "Hot spot", HIDDEN: "Hidden gem", NORMAL: None}

_CFG_PATH = Path(__file__).with_name("place_tier.json")
_lock = threading.Lock()
_ref: dict | None = None
_median: dict = {}
_near: dict = {}


def config() -> dict:
    with _lock:
        c = getattr(config, "_c", None)
        if c is None:
            c = json.loads(_CFG_PATH.read_text(encoding="utf-8"))
            config._c = c
    return c


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _densities(a: dict) -> dict:
    m2 = _num(a.get("area_m2"))
    if not m2 or m2 <= 0:
        return {}
    out = {}
    for key, field in (("night_footfall_density", "footfall_21_24"), ("night_sales_density", "sales_21_24"),
                       ("day_footfall_density", "footfall_total"), ("day_sales_density", "sales_total")):
        v = _num(a.get(field))
        if v is not None and v >= 0:
            out[key] = v / m2
    return out


def _reference() -> dict:
    """서울 상권 전체(alley_features_all) 기준 분포 + 코드 색인. 없으면 지역 상권(alleys.json)."""
    global _ref
    with _lock:
        if _ref is not None:
            return _ref
    rows = [r for r in (data.load_or("alley_features_all", []) or []) if isinstance(r, dict)] or data.alleys()
    dist: dict = {}
    for r in rows:
        for k, v in _densities(r).items():
            dist.setdefault(k, []).append(v)
    for v in dist.values():
        v.sort()
    ref = {"rows": [r for r in rows if r.get("lat") is not None and r.get("lng") is not None],
           "by_code": {str(r.get("code")): r for r in rows}, "dist": dist}
    with _lock:
        _ref = ref
    return ref


def reset() -> None:
    """테스트용 캐시 비우기."""
    global _ref
    with _lock:
        _ref = None
        _median.clear()
        _near.clear()
        if hasattr(config, "_c"):
            del config._c


def _pct(sorted_vals: list, x: float) -> float:
    if not sorted_vals:
        return 0.5
    lo, hi = bisect.bisect_left(sorted_vals, x), bisect.bisect_right(sorted_vals, x)
    return (lo + (hi - lo) / 2) / len(sorted_vals)


def busy_score(alley: dict | None) -> float | None:
    """붐빔 점수 0~1(서울 상권 백분위 가중 평균). 자료가 없으면 None."""
    if not alley:
        return None
    ref, w = _reference(), config()["weights"]
    num = den = 0.0
    for k, v in _densities(alley).items():
        if k in w and ref["dist"].get(k):
            num += w[k] * _pct(ref["dist"][k], v)
            den += w[k]
    return round(num / den, 3) if den > 0 else None


def seoul_alley(code=None, lat=None, lng=None) -> dict | None:
    """상권 코드가 서울 상권이면 그 행, 아니면 좌표에서 match_km 안 가장 가까운 서울 상권(임시 지역·놀거리용)."""
    ref = _reference()
    if code is not None and str(code) in ref["by_code"]:
        return ref["by_code"][str(code)]
    if lat is None or lng is None:
        return None
    key = (round(float(lat), 4), round(float(lng), 4))
    if key in _near:
        return _near[key]
    best, bd = None, float("inf")
    for r in ref["rows"]:
        if abs(float(r["lat"]) - key[0]) > 0.01 or abs(float(r["lng"]) - key[1]) > 0.012:
            continue
        d = geo.dist_km((key[0], key[1]), r)
        if d < bd:
            best, bd = r, d
    hit = best if bd <= float(config()["match_km"]) else None
    _near[key] = hit
    return hit


def area_median(area: str) -> float | None:
    """같은 지역(지도 범위 bbox) 안 서울 상권 붐빔 점수 중앙값."""
    if area in _median:
        return _median[area]
    try:
        b = data.area(area)["bbox"]
    except (KeyError, TypeError):
        return None
    vals = [s for s in (busy_score(r) for r in _reference()["rows"]
                        if geo.in_bbox(float(r["lat"]), float(r["lng"]), b)) if s is not None]
    m = round(statistics.median(vals), 3) if vals else None
    _median[area] = m
    return m


def _open_days(since, today: date | None) -> int | None:
    try:
        d0 = date.fromisoformat(str(since)[:10])
    except (TypeError, ValueError):
        return None
    return ((today or date.today()) - d0).days


def classify(area: str, node: dict, poi: dict | None = None, anchor: bool | None = None,
             today: date | None = None) -> dict:
    """가게 정거장 하나의 등급. node: {alley_code, lat, lng, role, ...}, poi: 원본 가게(since 등).

    -> {"tier", "score", "area_median", "why"}  (why 는 화면·문서용 한국어 한 줄)
    """
    cfg = config()
    a = seoul_alley(node.get("alley_code"), node.get("lat"), node.get("lng"))
    sc = busy_score(a)
    med = area_median(area)
    if anchor is None:
        anchor = node.get("role") == "popular"
    out = {"tier": NORMAL, "score": sc, "area_median": med, "why": "붐빔 자료 부족" if sc is None else ""}
    if (cfg.get("hot_if_anchor") and anchor) or (sc is not None and sc >= cfg["hot_min_score"]):
        out.update(tier=HOT, why=(f"밤 9시~자정 유동인구·매출 서울 상위 {max(1, round((1 - sc) * 100))}%" if sc is not None
                                  else "이미 밤 상권"))
        return out
    if sc is None or med is None or sc >= med * float(cfg["hidden_max_score_vs_area_median"]):
        if sc is not None:
            out["why"] = "지역 중간 수준"
        return out
    ok, _why = capacity.night_status(a)
    if not ok:
        out["why"] = "밤 영업 근거 부족"
        return out
    cr = _num(a.get("close_rate"))
    if cr is not None and cr > cfg["hidden_max_close_rate"]:
        out["why"] = "상권 폐업률 높음"
        return out
    days = _open_days((poi or {}).get("since"), today)
    if days is not None and days < cfg["hidden_min_open_days"]:
        out["why"] = "영업 1년 미만"
        return out
    out.update(tier=HIDDEN, why=f"밤에 문 열고 아직 덜 알려진 곳(붐빔 {sc * 100:.0f}, 지역 중앙값 {med * 100:.0f})")
    return out


def label(tier: str | None, lang: str = "ko") -> str | None:
    return (LABEL_EN if lang == "en" else LABEL_KO).get(tier or NORMAL)


def stop_discount(dyn: float, tier: str | None, mixed: bool, activity_cap: float | None = None) -> tuple[float, float]:
    """등급별 할인 → (총 할인율, 가게 몫). 나머지(총 − 가게 몫)는 제휴·정책 지원 재원이 낸다.

    - 숨은 핫플: 총 = clamp(max(동적 할인, hidden_min), ≤ hidden_max). 가게 몫 = 동적 할인(지금과 같음).
    - 핫플: 패키지에 숨은 핫플이 있으면 총 = hot_with_hidden(대가), 없으면 min(동적, hot_alone_max). 가게 몫 = min(동적, 총, hot_alone_max).
    - 보통: 동적 할인 그대로(가게 몫 전부).
    activity_cap: 놀거리 이용권의 가게 몫 상한(activities.DISCOUNT_CAP).
    """
    d = cfg = config()["discount"]
    dyn = max(0.0, float(dyn or 0.0))
    shop = min(dyn, activity_cap) if activity_cap is not None else dyn
    if tier == HIDDEN:
        total = min(float(d["hidden_max"]), max(shop, float(d["hidden_min"])))
        return round(total, 2), round(min(shop, total), 2)
    if tier == HOT:
        cap = float(cfg["hot_alone_max"])
        total = float(d["hot_with_hidden"]) if mixed else min(shop, cap)
        return round(total, 2), round(min(shop, total, cap), 2)
    return round(shop, 2), round(shop, 2)


def item_discount(stop: dict, congestion_index: float, mixed: bool) -> tuple[float, float]:
    """가게 정거장 하나의 (총 할인율, 가게 몫). router._items(가격)와 externality(콘솔 현행 할인 예산)가 같이 쓴다.

    동적 할인 = pricing.dynamic_discount(도착 시각 혼잡, 골목 잠재력) — 지금까지의 가게 할인.
    뜬 상권 1차(popular)는 가게 몫 10% 상한, 놀거리 이용권은 activities.DISCOUNT_CAP 상한(이전과 같음).
    """
    from . import activities, pricing
    dyn = pricing.dynamic_discount(congestion_index, stop.get("potential") or 0)
    if stop.get("role") == "popular":
        dyn = min(dyn, 0.1)
    cap = activities.DISCOUNT_CAP if stop.get("activity") else None
    return stop_discount(dyn, stop.get("tier"), bool(mixed if mixed is not None else stop.get("tier_mixed")), cap)
