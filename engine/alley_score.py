"""골목 야간 잠재력 점수 (concept §6-1, 데이터 기반).

1) 지도학습: 서울 전체 상권(alley_features_all)의 **구조 변수**로 `night_sales_share` 를 예측하는
   HistGradientBoostingRegressor. 5겹 교차검증 R²/MAE 를 data/models/alley_model_metrics.json 에 남긴다.
   - 쓰는 변수: 점포 수·밀도, 야간 업종 점포 비중, 주점 점포 비중, 프랜차이즈·개폐업률, 업종 매출 구성,
     유동인구(총량·21~24시·00~06시·20~30대·주말 비중), 매출 고객 20~30대 비중, 주거 비율·상주/직장 인구, 상권 유형.
   - 빼는 변수(타깃 누설): 시간대 매출(sales_21_24, sales_00_06, sales_17_21), 전년 야간 비중,
     외식업 야간 비중, 주말 매출 비중.
   - 학습에 들어간 상권의 '구조상 기대치'는 out-of-fold 예측을 쓴다(자기 값을 외운 예측 금지).
2) 분류: 같은 유형(골목·발달·전통시장·관광특구) 서울 분포에서 실제 야간 비중 백분위가 75 이상이거나
   121곳 실시간 장소 자체인 상권은 **이미 뜬 곳 → 앵커 후보(role="anchor")**. 잠재력은 30 이하로 묶는다.
3) 잠재력(0~100, 확산 거점용) = [0.30·갭(예측−실제) + 0.20·구조 적합도(예측값의 유형 내 백분위)
   + 0.20·접근성(121곳 앵커에서 도보 또는 따릉이 분) + 0.15·야간 업종 점포 + 0.15·기존 유동(지역 내 백분위)
   − 25·주거·소음 벌점] × 최소 규모(야간 업종 점포 25곳 미만이면 비례 감점).
"""
from __future__ import annotations

import bisect
import json
import math
import re
import threading

from . import data, geo
from .textutil import fmt_dur

TYPE_LIST = ["골목상권", "발달상권", "전통시장", "관광특구"]
MODEL_FILE = "alley_model.joblib"
METRICS_FILE = "alley_model_metrics.json"
MAX_CAT_KEYS = 12
ANCHOR_PCT = 0.75           # 유형 내 야간 비중 백분위가 이 이상이면 앵커 후보
ANCHOR_CAP = 30.0
CLOSE_RES = 0.80            # 주거 비율이 이 이상이면 23:00 종료 골목
PEN_RES_LO, PEN_RES_HI = 0.50, 0.95
LEAK_FIELDS = ("sales_21_24", "sales_00_06", "sales_17_21", "night_sales_share_prev_year",
               "food_night_sales_share", "weekend_sales_share")

_lock = threading.Lock()
_model_cache: dict = {}
_score_cache: dict = {}
_ref_cache: dict = {}


# ---------------------------------------------------------------- 특징
def _f(x, default=math.nan) -> float:
    try:
        if x is None:
            return default
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _ok(v) -> bool:
    return v == v


def _cat_total(cs: dict) -> float:
    return sum(max(0.0, _f(v, 0.0)) for v in (cs or {}).values())


def choose_cat_keys(rows: list[dict], k: int = MAX_CAT_KEYS) -> list[str]:
    """업종 매출 구성 중 평균 비중이 큰 상위 k개 업종(A의 업종 키에 맞춰 자동 선택)."""
    acc: dict[str, float] = {}
    for r in rows:
        cs = r.get("category_sales") or {}
        tot = _cat_total(cs)
        if tot <= 0:
            continue
        for key, v in cs.items():
            acc[key] = acc.get(key, 0.0) + max(0.0, _f(v, 0.0)) / tot
    return [key for key, _ in sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


NUM_FEATURES = ["log_stores", "log_store_density", "night_store_share", "bar_store_share", "franchise_share",
                "open_rate", "close_rate", "log_footfall", "night_footfall_share", "owl_footfall_share",
                "footfall_2030_share", "footfall_weekend_share", "sales_2030_share", "residential_ratio",
                "log_residents", "log_workers", "food_sales_ratio", "bar_share", "cafe_share"]


def feature_names(cat_keys: list[str]) -> list[str]:
    return NUM_FEATURES + [f"cat:{k}" for k in cat_keys] + [f"type:{t}" for t in TYPE_LIST]


def _ratio(a, b):
    a, b = _f(a), _f(b)
    return a / b if _ok(a) and _ok(b) and b > 0 else math.nan


def _log(x):
    v = _f(x)
    return math.log1p(v) if _ok(v) and v >= 0 else math.nan


def featurize(row: dict, cat_keys: list[str]) -> list[float]:
    cs = row.get("category_sales") or {}
    tot = _cat_total(cs)

    def share(*keys):
        if tot <= 0:
            return math.nan
        return sum(max(0.0, _f(cs.get(k), 0.0)) for k in keys) / tot

    bar = share(*[k for k in cs if "주점" in k or "호프" in k])
    cafe = share(*[k for k in cs if "커피" in k or "제과" in k or "디저트" in k])
    food = _ratio(row.get("food_sales_total"), row.get("sales_total"))
    if not _ok(food):
        food = _ratio(tot, row.get("sales_total")) if tot > 0 else math.nan
    area_m2 = _f(row.get("area_m2"))
    dens = _f(row.get("stores")) / area_m2 * 1e4 if _ok(area_m2) and area_m2 > 0 else math.nan
    typ = str(row.get("type") or "")
    num = [
        _log(row.get("stores")), _log(dens), _ratio(row.get("night_stores"), row.get("stores")),
        _ratio(row.get("bar_stores"), row.get("stores")), _f(row.get("franchise_share")),
        _f(row.get("open_rate")), _f(row.get("close_rate")), _log(row.get("footfall_total")),
        _f(row.get("night_footfall_share")), _ratio(row.get("footfall_00_06"), row.get("footfall_total")),
        _f(row.get("footfall_2030_share")), _f(row.get("footfall_weekend_share")), _f(row.get("sales_2030_share")),
        _f(row.get("residential_ratio")), _log(row.get("residents")), _log(row.get("workers")),
        food, bar, cafe,
    ]
    return num + [share(k) for k in cat_keys] + [1.0 if typ == t else 0.0 for t in TYPE_LIST]


def target(row: dict) -> float:
    y = _f(row.get("night_sales_share"))
    if not _ok(y):
        st = _f(row.get("sales_total"))
        if _ok(st) and st > 0 and row.get("sales_21_24") is not None:
            y = _f(row.get("sales_21_24"), 0.0) / st
    return y


# ---------------------------------------------------------------- 학습
def train(features_all: list[dict], save: bool = True, seed: int = 42, trained_on: str | None = None) -> dict:
    """HistGradientBoosting 학습 + 5겹 CV 지표. save=True 면 data/models/ 에 모델·지표를 쓴다."""
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.inspection import permutation_importance
    from sklearn.linear_model import Ridge
    from sklearn.model_selection import KFold, cross_validate
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    allrows = [r for r in features_all or [] if isinstance(r, dict)]
    rows = [r for r in allrows if _ok(target(r)) and 0.0 <= target(r) <= 1.0 and _f(r.get("stores"), 0) > 0]
    dropped = len(allrows) - len(rows)
    if len(rows) < 30:
        raise ValueError(f"학습 표본이 너무 적습니다: {len(rows)}건")
    cat_keys = choose_cat_keys(rows)
    names = feature_names(cat_keys)
    X = np.array([featurize(r, cat_keys) for r in rows], dtype=float)
    y = np.array([target(r) for r in rows], dtype=float)
    # 데이터에 아예 없는(전부 결측) 변수는 뺀다(예: fixture 에는 00~06시 유동·고객 연령 비중이 없다)
    keep = [bool(np.any(~np.isnan(X[:, j]))) for j in range(X.shape[1])]
    X = X[:, keep]
    names = [n for n, k in zip(names, keep) if k]

    def make_model():
        return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                             min_samples_leaf=max(5, min(20, len(rows) // 40)),
                                             l2_regularization=1.0, early_stopping=False, random_state=seed)

    folds = 5 if len(rows) >= 50 else 3
    kf = KFold(n_splits=folds, shuffle=True, random_state=seed)
    oof = np.zeros(len(rows))
    fold_r2, fold_mae, base_mae = [], [], []
    for tr, te in kf.split(X):
        m = make_model().fit(X[tr], y[tr])
        pr = m.predict(X[te])
        oof[te] = pr
        ss_res = float(np.sum((y[te] - pr) ** 2))
        ss_tot = float(np.sum((y[te] - y[te].mean()) ** 2)) or 1e-12
        fold_r2.append(1.0 - ss_res / ss_tot)
        fold_mae.append(float(np.mean(np.abs(y[te] - pr))))
        base_mae.append(float(np.mean(np.abs(y[te] - y[tr].mean()))))
    ridge = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=1.0))
    cv_ridge = cross_validate(ridge, X, y, cv=kf, scoring=("r2", "neg_mean_absolute_error"))

    model = make_model().fit(X, y)
    rng = np.random.RandomState(seed)
    idx = rng.permutation(len(rows))[: min(len(rows), 600)]
    pi = permutation_importance(model, X[idx], y[idx], n_repeats=2, random_state=seed, scoring="r2")
    order = np.argsort(-pi.importances_mean)[:10]
    top = [{"feature": names[i], "importance": round(float(pi.importances_mean[i]), 4)} for i in order]
    oof_map = {str(r.get("code")): float(v) for r, v in zip(rows, oof) if r.get("code") is not None}

    # 참고: 작년 같은 분기 야간 비중으로 그대로 맞히면(지속성 기준선) — 모델 입력에는 쓰지 않는다
    prev = [(_f(r.get("night_sales_share_prev_year")), target(r)) for r in rows]
    prev = [(a, b) for a, b in prev if _ok(a)]
    persist_r2 = None
    if len(prev) >= 30:
        pa = np.array(prev)
        persist_r2 = round(float(1 - np.sum((pa[:, 1] - pa[:, 0]) ** 2) / np.sum((pa[:, 1] - pa[:, 1].mean()) ** 2)), 4)

    fp = data.fingerprint("alley_features_all")
    src = trained_on or ("data" if data.source_of("alley_features_all") == "data" else "fixture")
    metrics = {
        "model": "HistGradientBoostingRegressor",
        "target": "night_sales_share",
        "trained_on": src,
        "trained_on_note": ("실제 데이터 app/data/alley_features_all.json (서울 전체 상권)" if src == "data"
                            else "합성 fixture(engine/fixtures) — 실제 성능 아님"),
        "n_samples": int(len(rows)),
        "n_dropped_null_target": int(dropped),
        "n_features": len(names),
        "features": names,
        "excluded_leak_fields": list(LEAK_FIELDS),
        "cv_folds": folds,
        "cv_r2_mean": round(float(np.mean(fold_r2)), 4),
        "cv_r2_std": round(float(np.std(fold_r2)), 4),
        "cv_mae_mean": round(float(np.mean(fold_mae)), 4),
        "fold_r2": [round(float(v), 4) for v in fold_r2],
        "oof_r2": round(float(1 - np.sum((y - oof) ** 2) / (np.sum((y - y.mean()) ** 2) or 1e-12)), 4),
        "baseline_mae_mean_predictor": round(float(np.mean(base_mae)), 4),
        "ridge_cv_r2_mean": round(float(np.mean(cv_ridge["test_r2"])), 4),
        "ridge_cv_mae_mean": round(float(-np.mean(cv_ridge["test_neg_mean_absolute_error"])), 4),
        "persistence_r2_prev_year_reference": persist_r2,
        "target_mean": round(float(y.mean()), 4),
        "top_features": top,
        "anchor_rule": f"유형 내 야간 비중 백분위 ≥ {int(ANCHOR_PCT*100)} 또는 121곳 장소 자체 → 앵커 후보",
        "data_fingerprint": fp,
        "trained_at": geo.iso(geo.now_kst()),
        "inputs": ["OA-15572", "OA-15568", "OA-15577", "OA-15560", "OA-15584", "OA-15569"],
    }
    bundle = {"model": model, "cat_keys": cat_keys, "features": names, "metrics": metrics, "fingerprint": fp,
              "oof": oof_map, "keep": keep}
    with _lock:
        _model_cache.clear()
        _model_cache[fp] = bundle
        _score_cache.clear()
    if save:
        try:
            import joblib
            d = data.models_dir()
            d.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, d / MODEL_FILE)
            with (d / METRICS_FILE).open("w", encoding="utf-8") as f:
                json.dump(metrics, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return metrics


def _get_model():
    fp = data.fingerprint("alley_features_all")
    with _lock:
        if fp in _model_cache:
            return _model_cache[fp]
    try:
        import joblib
        p = data.models_dir() / MODEL_FILE
        if p.is_file():
            bundle = joblib.load(p)
            if isinstance(bundle, dict) and bundle.get("fingerprint") == fp:
                with _lock:
                    _model_cache[fp] = bundle
                return bundle
    except Exception:
        pass
    feats = data.load_or("alley_features_all", None)
    if not feats:
        return None
    try:
        # 실제 데이터면 파일로 저장, fixture 면 메모리에만(실제 데이터가 오면 다시 학습)
        train(feats, save=data.source_of("alley_features_all") == "data")
    except Exception:
        return None
    with _lock:
        return _model_cache.get(fp)


def model_metrics() -> dict | None:
    b = _get_model()
    return b["metrics"] if b else None


def predict(rows: list[dict]) -> list[float | None]:
    b = _get_model()
    if not b or not rows:
        return [None] * len(rows)
    import numpy as np
    X = np.array([featurize(r, b["cat_keys"]) for r in rows], dtype=float)
    if b.get("keep") is not None:
        X = X[:, b["keep"]]
    raw = b["model"].predict(X)
    oof = b.get("oof") or {}
    return [float(min(1.0, max(0.0, oof.get(str(r.get("code")), v)))) for r, v in zip(rows, raw)]


# ---------------------------------------------------------------- 유형 내 백분위 (서울 전체 기준)
def _type_reference() -> dict[str, list[float]]:
    fp = data.fingerprint("alley_features_all")
    with _lock:
        if fp in _ref_cache:
            return _ref_cache[fp]
    ref: dict[str, list[float]] = {}
    for r in data.load_or("alley_features_all", []) or []:
        y = target(r)
        if _ok(y):
            ref.setdefault(str(r.get("type") or ""), []).append(y)
    for k in ref:
        ref[k].sort()
    with _lock:
        _ref_cache[fp] = ref
    return ref


def type_percentile(value: float, typ: str) -> float | None:
    vals = _type_reference().get(str(typ or ""))
    if not vals or not _ok(value):
        return None
    lo = bisect.bisect_left(vals, value)
    hi = bisect.bisect_right(vals, value)
    return (lo + hi) / 2.0 / len(vals)


# ---------------------------------------------------------------- 점수
def _core(name: str) -> str:
    s = re.sub(r"\(.*?\)", "", str(name or ""))
    s = s.replace(" ", "")
    return s[:-1] if s.endswith("역") else s


def _paren(name: str) -> list[str]:
    return [x.replace(" ", "") for x in re.findall(r"\((.*?)\)", str(name or ""))]


def is_place_itself(alley: dict, place: dict) -> bool:
    """상권이 121곳 장소 그 자체인지(이름 핵심어가 같을 때만). 예: '잠실새내역(신천)' = '잠실새내역'."""
    a_core = _core(alley.get("name"))
    parts = [_core(p) for p in re.split(r"[·,/]", str(place.get("name") or "")) if p.strip()]
    return any(len(p) >= 2 and p == a_core for p in parts)


def _pct_rank(values: list[float]) -> list[float]:
    idx = sorted(range(len(values)), key=lambda i: values[i])
    n = len(values)
    out = [0.0] * n
    for r, i in enumerate(idx):
        out[i] = (r + 0.5) / n if n else 0.0
    return out


def score_alleys(alleys: list[dict], places: list[dict]) -> list[dict]:
    """각 alley 에 potential(0~100), predicted_night_share, gap, reasons 를 더한 새 목록.

    추가 필드: role("anchor"|"dispersal"), anchor_eligible, night_share_pct(유형 내 백분위),
    potential_parts, nearest_anchor, residential, close_by("23:00"|None).
    """
    alleys = [a for a in (alleys or []) if isinstance(a, dict) and a.get("lat") is not None]
    places = [p for p in (places or []) if isinstance(p, dict) and p.get("lat") is not None]
    preds = predict(alleys)
    by_area: dict = {}
    for i, a in enumerate(alleys):
        by_area.setdefault(a.get("area"), []).append(i)
    demand = [0.5] * len(alleys)
    for idxs in by_area.values():
        vals = [_f(alleys[i].get("footfall_total"), 0.0) for i in idxs]
        for i, r in zip(idxs, _pct_rank(vals)):
            demand[i] = r

    out = []
    for i, a in enumerate(alleys):
        actual = target(a)
        pred = preds[i]
        has_pred = pred is not None and _ok(actual)
        gap = (pred - actual) if has_pred else 0.0
        g = geo.clamp((gap + 0.02) / 0.12)
        pct = type_percentile(actual, a.get("type")) if _ok(actual) else None
        fit_pct = type_percentile(pred, a.get("type")) if pred is not None else None
        fit = fit_pct if fit_pct is not None else 0.5

        same_area = [p for p in places if a.get("area") is None or p.get("area") in (a.get("area"), None)]
        itself = [p for p in same_area if is_place_itself(a, p)]
        cands = [p for p in same_area if p not in itself]
        best, best_d = None, float("inf")
        for p in cands:
            d = geo.dist_km(a, p)
            if d < best_d:
                best, best_d = p, d
        walk_min = geo.walk_minutes(a, best) if best else 99.0
        bike_min = geo.bike_minutes(a, best) if best else 99.0
        access_min = walk_min if walk_min <= 15 else min(walk_min, bike_min)
        access = geo.clamp((28.0 - access_min) / 20.0) if best and best_d < 6 else 0.0

        ns_n = _f(a.get("night_stores"), 0.0)
        stores = _f(a.get("stores"), 0.0)
        ns = geo.clamp(math.log1p(ns_n) / math.log1p(120))

        res = _f(a.get("residential_ratio"))
        res_v = res if _ok(res) else 0.5
        pen = geo.clamp((res_v - PEN_RES_LO) / (PEN_RES_HI - PEN_RES_LO))
        noise = _f(a.get("noise_db_night"))
        if _ok(noise):
            pen = geo.clamp(pen + 0.4 * geo.clamp((noise - 50.0) / 10.0) * res_v)

        viability = geo.clamp(ns_n / 25.0, 0.3, 1.0)
        potential = (100.0 * (0.30 * g + 0.20 * fit + 0.20 * access + 0.15 * ns + 0.15 * demand[i])
                     - 25.0 * pen) * viability
        potential = geo.clamp(potential, 0.0, 100.0)
        anchor = bool((pct is not None and pct >= ANCHOR_PCT) or itself)
        if anchor:
            potential = min(potential, ANCHOR_CAP)
        potential = round(potential, 1)

        typ = a.get("type") or "상권"
        reasons = []
        if anchor:
            if pct is not None and pct >= ANCHOR_PCT:
                reasons.append(f"야간 매출 비중 {actual*100:.1f}%: 서울 {typ} 상위 {max(1, round((1-pct)*100))}% "
                               f"→ 이미 밤 상권(앵커 후보)")
            if itself:
                reasons.append(f"실시간 도시데이터 121곳 '{itself[0].get('name')}' 자체 → 앵커 후보")
        if has_pred:
            if gap >= 0.015:
                reasons.append(f"구조상 야간 매출 비중 예측 {pred*100:.0f}% vs 실제 {actual*100:.0f}% "
                               f"(+{gap*100:.0f}%p 여지)")
            elif gap <= -0.015:
                reasons.append(f"야간 매출 비중 실제 {actual*100:.0f}%로 구조상 예측({pred*100:.0f}%)보다 높음")
            else:
                reasons.append(f"야간 매출 비중 실제 {actual*100:.0f}%, 구조상 예측 {pred*100:.0f}%와 비슷")
        if pct is not None and not anchor:
            reasons.append(f"서울 {typ} 중 야간 비중 백분위 {pct*100:.0f} (아직 여유)"
                           + (f", 구조는 백분위 {fit_pct*100:.0f} 수준" if fit_pct is not None and fit_pct > pct + 0.05
                              else ""))
        if best:
            if walk_min <= 15:
                reasons.append(f"{best.get('name')}에서 도보 {fmt_dur(walk_min)}")
            else:
                reasons.append(f"{best.get('name')}에서 따릉이 {fmt_dur(bike_min)} (도보 {fmt_dur(walk_min)}, "
                               f"{best_d:.1f}km)")
        if ns_n:
            share = f" (전체 {int(stores)}곳의 {ns_n/stores*100:.0f}%)" if stores else ""
            reasons.append(f"야간 업종 점포 {int(ns_n)}곳{share}")
        nfs = _f(a.get("night_footfall_share"))
        if _ok(nfs):
            reasons.append(f"21~24시 유동인구 비중 {nfs*100:.0f}%")
        if _ok(res) and res >= CLOSE_RES:
            reasons.append(f"주거 비율 {res*100:.0f}%: 소음 민원 위험, 23시 이전 동선 종료")
        elif _ok(res) and pen > 0.25:
            reasons.append(f"주거 비율 {res*100:.0f}%: 조용한 밤 가맹점 우선")
        if _ok(noise) and noise >= 55:
            reasons.append(f"야간 소음 {noise:.0f}dB (S-DoT 22~05시)")

        b = dict(a)
        b.update({
            "potential": potential,
            "predicted_night_share": round(pred, 4) if pred is not None else None,
            "gap": round(gap, 4) if has_pred else None,
            "reasons": reasons,
            "role": "anchor" if anchor else "dispersal",
            "anchor_eligible": anchor,
            "night_share_pct": round(pct, 3) if pct is not None else None,
            "potential_parts": {"gap": round(g, 3), "structural_fit": round(fit, 3), "access": round(access, 3),
                                "night_stores": round(ns, 3), "demand": round(demand[i], 3),
                                "residential_penalty": round(pen, 3), "viability": round(viability, 3)},
            "nearest_anchor": ({"code": best.get("code"), "name": best.get("name"), "km": round(best_d, 2),
                                "walk_min": round(walk_min, 1), "bike_min": round(bike_min, 1)} if best else None),
            "residential": bool(_ok(res) and res >= CLOSE_RES),
            "close_by": "23:00" if (_ok(res) and res >= CLOSE_RES) else None,
            "model": "alley-gbm-v2" if pred is not None else "heuristic (모델 없음)",
        })
        out.append(b)
    return out


def scored_alleys(area: str) -> list[dict]:
    """지역별 점수 캐시(router·grouping 이 쓴다). potential 내림차순."""
    key = (area, data.fingerprint("alleys"), data.fingerprint("places"), data.fingerprint("alley_features_all"))
    with _lock:
        hit = _score_cache.get(key)
    if hit is not None:
        return hit
    rows = score_alleys(data.alleys(area), data.places(area))
    rows.sort(key=lambda a: (-a["potential"], str(a.get("code"))))
    with _lock:
        _score_cache[key] = rows
    return rows


def dispersal_alleys(area: str) -> list[dict]:
    return [a for a in scored_alleys(area) if a.get("role") != "anchor"]


def write_scores() -> dict:
    """모든 대상 지역 점수를 data/scores/alley_scores.json 으로 쓴다."""
    allrows = []
    for ar in data.areas():
        allrows.extend(scored_alleys(ar["id"]))
    m = model_metrics() or {}
    doc = {"built_at": geo.iso(geo.now_kst()), "trained_on": m.get("trained_on"),
           "model": {**{k: m.get(k) for k in ("model", "cv_r2_mean", "cv_mae_mean", "n_samples", "anchor_rule")},
                     "persistence_r2_prev_year_reference": m.get("persistence_r2_prev_year_reference"),
                     "note": ("구조 특징(상권 구성·유동·업종)만으로 밤 매출 비중의 54%를 설명, 작년 값을 쓰는 단순 기준선(0.74)보다 "
                              "예측력은 낮음 - 잠재력 비교용")},
           "alleys_source": data.source_of("alleys"), "alleys": allrows}
    d = data.scores_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / "alley_scores.json").open("w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    return {"n": len(allrows), "path": str(d / "alley_scores.json"), "trained_on": m.get("trained_on")}
