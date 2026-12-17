"""골목 잠재력 공간 외부검증 (#194, 리서치 15절). 실행: python -m ml.alley_validate

engine/alley_score.py 의 야간 매출 비중 모델(HGB, 35변수, 무작위 5겹 R² 0.536)을 같은 특징·같은 설정으로
다시 만들어(코드는 import 하지 않고 정의만 옮김) 다음을 잰다.

1. 무작위 5겹 vs 구(區) 단위 GroupKFold: 처음 보는 구에서도 예측이 되는가
2. 송파 + 인접 구(강남·강동·광진) 전부 빼고 학습 → 송파 골목 R²·MAE
3. 잠재력의 핵심 항 gap = 예측 − 실제 의 송파 상위 10곳이 (무작위 OOF ↔ 송파 보류) 사이에서 얼마나 겹치는가
4. 같은 특징으로 작년 야간 비중과의 gap 을 다시 잰 상위 10곳 겹침(기간 안정성)
5. 같은 시기 매출에서 파생한 특징(sales_2030_share·업종 매출 비중·식음 비중)을 뺀 모델 성적
결과는 ml/models/alley_validation.json.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold, KFold

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "models" / "alley_validation.json"
TYPE_LIST = ["골목상권", "발달상권", "전통시장", "관광특구"]
CAT_KEYS = ["한식음식점", "편의점", "커피-음료", "호프-간이주점", "분식전문점", "제과점", "중식음식점",
            "양식음식점", "패스트푸드점", "치킨전문점", "노래방", "일식음식점"]
NUM = ["log_stores", "log_store_density", "night_store_share", "bar_store_share", "franchise_share",
       "open_rate", "close_rate", "log_footfall", "night_footfall_share", "owl_footfall_share",
       "footfall_2030_share", "footfall_weekend_share", "sales_2030_share", "residential_ratio",
       "log_residents", "log_workers", "food_sales_ratio", "bar_share", "cafe_share"]
NAMES = NUM + [f"cat:{k}" for k in CAT_KEYS] + [f"type:{t}" for t in TYPE_LIST]
SAME_PERIOD_SALES = {"sales_2030_share", "food_sales_ratio", "bar_share", "cafe_share"} | {f"cat:{k}" for k in CAT_KEYS}
HOLDOUT = {"송파구", "강남구", "강동구", "광진구"}
TOP = 10


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def _ratio(a, b):
    a, b = _f(a), _f(b)
    return a / b if not math.isnan(a) and not math.isnan(b) and b > 0 else math.nan


def _log(x):
    v = _f(x)
    return math.log1p(v) if not math.isnan(v) and v >= 0 else math.nan


def featurize(r: dict) -> list[float]:
    cs = r.get("category_sales") or {}
    tot = sum(max(0.0, _f(v) if not math.isnan(_f(v)) else 0.0) for v in cs.values())

    def share(*keys):
        if tot <= 0:
            return math.nan
        return sum(max(0.0, _f(cs.get(k)) if not math.isnan(_f(cs.get(k))) else 0.0) for k in keys) / tot

    bar = share(*[k for k in cs if "주점" in k or "호프" in k])
    cafe = share(*[k for k in cs if "커피" in k or "제과" in k or "디저트" in k])
    food = _ratio(r.get("food_sales_total"), r.get("sales_total"))
    if math.isnan(food):
        food = _ratio(tot, r.get("sales_total")) if tot > 0 else math.nan
    area = _f(r.get("area_m2"))
    dens = _f(r.get("stores")) / area * 1e4 if not math.isnan(area) and area > 0 else math.nan
    num = [_log(r.get("stores")), _log(dens), _ratio(r.get("night_stores"), r.get("stores")),
           _ratio(r.get("bar_stores"), r.get("stores")), _f(r.get("franchise_share")), _f(r.get("open_rate")),
           _f(r.get("close_rate")), _log(r.get("footfall_total")), _f(r.get("night_footfall_share")),
           _ratio(r.get("footfall_00_06"), r.get("footfall_total")), _f(r.get("footfall_2030_share")),
           _f(r.get("footfall_weekend_share")), _f(r.get("sales_2030_share")), _f(r.get("residential_ratio")),
           _log(r.get("residents")), _log(r.get("workers")), food, bar, cafe]
    return num + [share(k) for k in CAT_KEYS] + [1.0 if r.get("type") == t else 0.0 for t in TYPE_LIST]


def target(r: dict, key: str = "night_sales_share") -> float:
    y = _f(r.get(key))
    if math.isnan(y) and key == "night_sales_share":
        y = _ratio(r.get("sales_21_24"), r.get("sales_total"))
    return y


def model(n):
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                         min_samples_leaf=max(5, min(20, n // 40)), l2_regularization=1.0,
                                         early_stopping=False, random_state=42)


def oof(X, y, splits):
    p = np.full(len(y), np.nan)
    for tr, te in splits:
        p[te] = model(len(tr)).fit(X[tr], y[tr]).predict(X[te])
    return p


def score(y, p):
    return {"n": int(len(y)), "r2": round(float(r2_score(y, p)), 4), "mae": round(float(mean_absolute_error(y, p)), 4)}


def top_overlap(codes, gap_a, gap_b, k=TOP):
    a = {codes[i] for i in np.argsort(-gap_a)[:k]}
    b = {codes[i] for i in np.argsort(-gap_b)[:k]}
    return {"k": k, "overlap": len(a & b), "a_only": sorted(a - b), "b_only": sorted(b - a)}


def main():
    rows = [r for r in json.loads((ROOT / "data" / "alley_features_all.json").read_text(encoding="utf-8"))
            if not math.isnan(target(r))]
    X = np.array([featurize(r) for r in rows], dtype=float)
    y = np.array([target(r) for r in rows])
    gu = np.array([r.get("district") or "?" for r in rows])
    codes = [r["code"] for r in rows]
    res = {"n": len(rows), "n_districts": int(len(set(gu)))}

    p_rand = oof(X, y, KFold(5, shuffle=True, random_state=42).split(X))
    p_gu = oof(X, y, GroupKFold(5).split(X, y, gu))
    res["random_5fold"] = score(y, p_rand)
    res["district_groupkfold_5"] = score(y, p_gu)
    res["mean_predictor_mae"] = round(float(np.mean(np.abs(y - y.mean()))), 4)

    hold = np.isin(gu, list(HOLDOUT))
    sp = gu == "송파구"
    m = model(int((~hold).sum())).fit(X[~hold], y[~hold])
    p_hold = m.predict(X[sp])
    res["songpa_holdout"] = {"excluded_districts": sorted(HOLDOUT), "train_n": int((~hold).sum()),
                             "songpa": score(y[sp], p_hold), "songpa_random_oof": score(y[sp], p_rand[sp])}
    sp_codes = [c for c, s in zip(codes, sp) if s]
    res["songpa_top_gap_overlap_random_vs_holdout"] = top_overlap(sp_codes, p_rand[sp] - y[sp], p_hold - y[sp])

    y_prev = np.array([target(r, "night_sales_share_prev_year") for r in rows])
    ok = sp & ~np.isnan(y_prev)
    res["songpa_top_gap_overlap_this_vs_prev_year"] = {
        "n": int(ok.sum()), **top_overlap([c for c, s in zip(codes, ok) if s], p_rand[ok] - y[ok], p_rand[ok] - y_prev[ok])}
    okall = ~np.isnan(y_prev)
    res["persistence_prev_year_r2_all"] = round(float(r2_score(y[okall], y_prev[okall])), 4)

    keep = [i for i, n in enumerate(NAMES) if n not in SAME_PERIOD_SALES]
    Xs = X[:, keep]
    res["without_same_period_sales_features"] = {
        "dropped": sorted(SAME_PERIOD_SALES),
        "random_5fold": score(y, oof(Xs, y, KFold(5, shuffle=True, random_state=42).split(Xs))),
        "district_groupkfold_5": score(y, oof(Xs, y, GroupKFold(5).split(Xs, y, gu)))}
    res["note"] = ("engine/alley_score.py 모델을 같은 특징·설정으로 다시 만든 것이다. 원 모델 무작위 5겹 R²는 0.536"
                   "(data/models/alley_model_metrics.json)이고, 여기서 다시 잰 값과 비교해 재현 여부를 본다.")
    OUT.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
