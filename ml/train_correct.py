"""서울시 예측 보정 학습·검증 (#133).

    python -m ml.train_correct ml/data/fcst_pairs.csv.gz [--val-days 4] [--focus POI127,POI109] [--hgb]

- 분할: issued 시간 순. 마지막 val-days 일이 검증, 그 앞이 학습. 무작위 분할 안 함.
- 모델: 로그 편향 계층 축소(전체 → 장소 → 장소×시간대×h 묶음). 축소 강도 k (기본 20쌍).
- 비교: 서울시 예측 그대로, 지속성(발행 시점 관측을 그대로), 보정, (--hgb) HistGradientBoosting 분위수.
- 결과: ml/models/fcst_correct.json(실행용, 학습+검증 전체로 다시 적합), ml/models/fcst_correct_metrics.json.
  검증 MAE가 서울시 예측보다 나쁘면 use=false 로 저장한다(실행 시 서울시 값 그대로).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics as st
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .correct import MODEL_ID, MODEL_PATH, cell_key, h_group, hour_bin

METRICS_PATH = MODEL_PATH.parent / "fcst_correct_metrics.json"
KST = timezone(timedelta(hours=9))


def _f(x: str | None) -> float | None:
    try:
        return float(x) if x not in (None, "") else None
    except ValueError:
        return None


def _t(x: str) -> datetime:
    t = datetime.fromisoformat(x)
    return t if t.tzinfo else t.replace(tzinfo=KST)  # 짝 표(#139)는 시간대 없는 서울 시각


def _mid(r: dict, mid: str, lo: str, hi: str) -> float | None:
    if _f(r.get(mid)) is not None:
        return _f(r[mid])
    a, b = _f(r.get(lo)), _f(r.get(hi))
    return (a + b) / 2 if a is not None and b is not None else None


def load_pairs(path: str) -> list[dict]:
    """짝 표. #139 열(seoul_mid, obs_mid, obs_at_issue_mid, target_t)과 #138 제안 열(fcst_*, obs_*, target) 모두 받는다."""
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as fh:
        rows = []
        for r in csv.DictReader(fh):
            fmid = _mid(r, "seoul_mid", "fcst_min", "fcst_max") or _mid(r, "", "seoul_min", "seoul_max")
            omid = _mid(r, "obs_mid", "obs_min", "obs_max")
            if not fmid or not omid or fmid <= 0 or omid <= 0:
                continue
            t = _t(r.get("target_t") or r["target"])
            h = int(float(r["h"]))
            rows.append({"place": r["place_code"], "issued": _t(r["issued"]), "t": t, "h": h,
                         "hbin": hour_bin(t.hour), "hg": h_group(h), "fmid": fmid, "omid": omid,
                         "pmid": _mid(r, "obs_at_issue_mid", "obs_issued_min", "obs_issued_max"),
                         "lvl": r.get("seoul_lvl") or r.get("fcst_lvl") or "", "temp": _f(r.get("temp")),
                         "precip": _f(r.get("precip")), "n_events": _f(r.get("n_events")),
                         "y": math.log(omid) - math.log(fmid)})
    return sorted(rows, key=lambda r: (r["issued"], r["place"], r["h"]))


def fit(rows: list[dict], k: float = 20.0) -> dict:
    """계층 축소 로그 편향과 h묶음별 잔차 분위수."""
    g = st.fmean(r["y"] for r in rows)
    by_place: dict[str, list] = {}
    by_cell: dict[str, list] = {}
    for r in rows:
        by_place.setdefault(r["place"], []).append(r["y"])
        by_cell.setdefault(cell_key(r["place"], r["hbin"], r["hg"]), []).append(r["y"])
    place = {p: (sum(ys) + k * g) / (len(ys) + k) for p, ys in by_place.items()}
    cell = {c: (sum(ys) + k * place[c.split("|")[0]]) / (len(ys) + k) for c, ys in by_cell.items()}
    model = {"model": MODEL_ID, "k": k, "global": g, "place": place, "cell": cell, "n": len(rows)}
    res: dict[str, list] = {}
    for r in rows:
        res.setdefault(str(r["hg"]), []).append(r["y"] - predict_log(model, r))
    model["resid_q"] = {hg: [_q(sorted(v), 0.1), _q(sorted(v), 0.9)] for hg, v in res.items()}
    for hg in ("0", "1", "2"):
        model["resid_q"].setdefault(hg, [-0.3, 0.3])
    return model


def _q(xs: list[float], q: float) -> float:
    i = q * (len(xs) - 1)
    lo = int(i)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (i - lo)


def predict_log(model: dict, r: dict) -> float:
    return model["cell"].get(cell_key(r["place"], r["hbin"], r["hg"]), model["place"].get(r["place"], model["global"]))


def _hgb(train: list[dict], val: list[dict]) -> dict | None:
    """선택 비교: HistGradientBoosting 분위수(q10·q50·q90) 로그 잔차. sklearn 없으면 None."""
    try:
        import numpy as np
        from sklearn.ensemble import HistGradientBoostingRegressor
    except ImportError:
        return None
    places = sorted({r["place"] for r in train})
    lv = sorted({r["lvl"] for r in train})

    def X(rows):
        return np.array([[r["h"], r["t"].hour, r["t"].weekday(), places.index(r["place"]) if r["place"] in places else -1,
                          math.log(r["pmid"] / r["fmid"]) if r["pmid"] else np.nan,
                          lv.index(r["lvl"]) if r["lvl"] in lv else -1,
                          np.nan if r["temp"] is None else r["temp"], np.nan if r["precip"] is None else r["precip"],
                          np.nan if r["n_events"] is None else r["n_events"]] for r in rows], dtype=float)

    y = np.array([r["y"] for r in train])
    xt, xv = X(train), X(val)
    keep = ~np.all(np.isnan(xt), axis=0)          # 비어 있는 열(기온 등 미수집)은 뺀다
    cat = np.array([False, False, False, True, False, True, False, False, False])[keep]
    xt, xv = xt[:, keep], xv[:, keep]
    out = {}
    for q in (0.1, 0.5, 0.9):
        m = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=200, learning_rate=0.05,
                                          min_samples_leaf=40, categorical_features=cat, random_state=0)
        out[q] = m.fit(xt, y).predict(xv)
    return out


def _mae(pairs: list[tuple[float, float]]) -> float | None:
    return round(st.fmean(abs(a - b) for a, b in pairs), 1) if pairs else None


def evaluate(train: list[dict], val: list[dict], focus: set[str], use_hgb: bool) -> dict:
    model = fit(train)
    hgb = _hgb(train, val) if use_hgb else None
    pred = []
    for i, r in enumerate(val):
        b = predict_log(model, r)
        q10, q90 = model["resid_q"][str(r["hg"])]
        p = {"r": r, "seoul": r["fmid"], "corr": r["fmid"] * math.exp(b),
             "lo": r["fmid"] * math.exp(b + q10), "hi": r["fmid"] * math.exp(b + q90), "pers": r["pmid"]}
        if hgb is not None:
            p.update(hgb=r["fmid"] * math.exp(hgb[0.5][i]), hlo=r["fmid"] * math.exp(hgb[0.1][i]),
                     hhi=r["fmid"] * math.exp(hgb[0.9][i]))
        pred.append(p)

    def block(ps):
        if not ps:
            return None
        o = {"n": len(ps), "mae_seoul": _mae([(p["seoul"], p["r"]["omid"]) for p in ps]),
             "mae_corrected": _mae([(p["corr"], p["r"]["omid"]) for p in ps]),
             "mae_persistence": _mae([(p["pers"], p["r"]["omid"]) for p in ps if p["pers"] is not None]),
             "coverage_p10_p90": round(st.fmean(p["lo"] <= p["r"]["omid"] <= p["hi"] for p in ps), 3)}
        if "hgb" in ps[0]:
            o["mae_hgb"] = _mae([(p["hgb"], p["r"]["omid"]) for p in ps])
            o["coverage_hgb"] = round(st.fmean(p["hlo"] <= p["r"]["omid"] <= p["hhi"] for p in ps), 3)
        if o["mae_seoul"]:
            o["change_vs_seoul_pct"] = round(100 * (o["mae_corrected"] - o["mae_seoul"]) / o["mae_seoul"], 1)
        return o

    by_h = {h: block([p for p in pred if p["r"]["h"] == h]) for h in range(1, 13)}
    return {"all": block(pred), "by_h": {str(h): v for h, v in by_h.items() if v},
            "by_place": {pl: block([p for p in pred if p["r"]["place"] == pl]) for pl in sorted({p["r"]["place"] for p in pred})},
            "focus_evening_18_23": block([p for p in pred if p["r"]["place"] in focus and 18 <= p["r"]["t"].hour <= 23]) if focus else None}


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("--val-days", type=int, default=4)
    ap.add_argument("--focus", default="", help="따로 볼 장소 코드(쉼표). 예: 잠실 4곳")
    ap.add_argument("--hgb", action="store_true")
    ap.add_argument("--out-dir", default=str(MODEL_PATH.parent))
    a = ap.parse_args(argv)
    rows = load_pairs(a.pairs)
    if len(rows) < 50:
        raise SystemExit(f"짝이 너무 적다: {len(rows)}")
    cut = rows[-1]["issued"] - timedelta(days=a.val_days)
    train = [r for r in rows if r["issued"] < cut]
    # 학습 쪽 대상 시각이 검증 구간으로 넘어간 짝은 버린다(누수 방지)
    train = [r for r in train if r["t"] < cut]
    val = [r for r in rows if r["issued"] >= cut]
    ev = evaluate(train, val, {x for x in a.focus.split(",") if x}, a.hgb)
    use = bool(ev["all"] and ev["all"]["mae_corrected"] < ev["all"]["mae_seoul"])
    final = fit(rows)
    final.update(use=use, trained_through=rows[-1]["issued"].isoformat())
    metrics = {"model": MODEL_ID, "use": use, "n_pairs": len(rows), "n_train": len(train), "n_val": len(val),
               "split": {"val_from": cut.isoformat(), "first": rows[0]["issued"].isoformat(),
                         "last": rows[-1]["issued"].isoformat()},
               "note": "시간 순 분할. 겨울 한 시즌·짧은 기간이라 계절 일반화는 확인하지 못함.", "val": ev}
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / MODEL_PATH.name).write_text(json.dumps(final, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (out / METRICS_PATH.name).write_text(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return metrics


if __name__ == "__main__":
    m = main()
    print(json.dumps({k: m[k] for k in ("use", "n_pairs", "n_train", "n_val")}, ensure_ascii=False),
          json.dumps(m["val"]["all"], ensure_ascii=False))
