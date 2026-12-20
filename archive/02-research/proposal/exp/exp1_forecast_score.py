"""실험 1: 서울시 실시간 도시데이터(OA-21285) 12시간 인구 예측(FCST_PPLTN) 성적 — 우리 수집분으로 채점.

데이터
  - 로컬 수집기 collect/citydata/*.jsonl (2026-11-24 13:45~, 121곳; 대상 23곳 10분·그 밖 30분)
  - 클라우드 수집기 이력 research/proposal/exp/data/cloud/POI*.json (exp1_fetch_cloud.py 로 받음; 10·20분)
  두 출처를 (장소, PPLTN_TIME) 기준으로 합치고 중복을 뺀다. 이어 쓰는 중인 마지막 줄(잘린 JSON)은 건너뛴다.

정의
  - 발행 시각 = 그 응답의 PPLTN_TIME, h = FCST 목록 순번(1~12). 한 '발행 회차' = (장소, h=1 목표 시각) 이 같은 응답들
    → 회차마다 가장 이른 응답 하나만 쓴다(10분 간격 중복 응답이 같은 예측을 여러 번 세지 않게, 장소 간 가중치 동일).
  - 관측값 = 목표 시각 ±10분 안의 가장 가까운 같은 장소 관측. 인구 = (ppltn_min + ppltn_max)/2.
  - 기준선: 지속(persistence, 발행 시점 관측을 그대로), 어제 같은 시각(목표 −24h ±10분 관측, 있을 때만).
  - 지표: MAE(명), MAPE(%), WAPE(=Σ|e|/Σ관측, %), 편향(예측−관측), 혼잡 단계 일치율·±1단계 일치율.
  - 보정 1(요청안): 발행 시각 기준 전반부/후반부로 나눠, 전반부에서 목표 시각이 전반부 안에 끝난 쌍만으로 장소별 편향을
    적합(가법: 평균 오차, 승법: 로그비 중앙값), 후반부 발행 쌍에서 평가. 보정 2(인과 온라인): 각 쌍의 발행 시각까지
    이미 관측으로 확정된 쌍만으로 장소별 승법 편향을 적합(축소 추정: n/(n+5))해 적용, 처음 6시간은 예열로 뺀다.
  - 신뢰구간: 장소 단위 군집 부트스트랩 1,000회(95%).
사용: python -P research/proposal/exp/exp1_forecast_score.py   → out/exp1_forecast.json, fig/fig1_forecast_horizon.png
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import glob
import json
import math
import sys
from pathlib import Path

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

EXP = Path(__file__).resolve().parent
ROOT = EXP.parents[2]
OUT = EXP / "out"
FIG = EXP / "fig"
LEVELS = {"여유": 1, "보통": 2, "약간 붐빔": 3, "붐빔": 4}
TOL = 10            # 관측 매칭 허용(분)
RNG = np.random.default_rng(20261125)


def tmin(s: str | None) -> int | None:
    if not s:
        return None
    try:
        t = dt.datetime.strptime(s[:16].replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return int(t.replace(tzinfo=dt.timezone.utc).timestamp() // 60)


def mstr(m: int) -> str:
    return dt.datetime.fromtimestamp(m * 60, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def mid(a, b):
    if a is None or b is None:
        return None
    return (float(a) + float(b)) / 2.0


# ------------------------------------------------------------------ 적재
def load_rows():
    rows, n_local, n_cloud, bad = [], 0, 0, 0
    for f in sorted(glob.glob(str(ROOT / "collect" / "citydata" / "*.jsonl"))):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                r["_src"] = "local"
                rows.append(r)
                n_local += 1
    for f in sorted(glob.glob(str(EXP / "data" / "cloud" / "POI*.json"))):
        for r in json.load(open(f, encoding="utf-8")):
            r["_src"] = "cloud"
            rows.append(r)
            n_cloud += 1
    return rows, {"local_rows": n_local, "cloud_rows": n_cloud, "truncated_lines_skipped": bad}


def build(rows):
    obs = collections.defaultdict(dict)        # code -> minute -> (mid, lvl)
    issues = collections.defaultdict(dict)     # code -> issue minute -> fcst list
    for r in rows:
        code, pt = r.get("code"), r.get("ppltn_time")
        m = tmin(pt)
        if not code or m is None:
            continue
        v = mid(r.get("ppltn_min"), r.get("ppltn_max"))
        if v is not None and m not in obs[code]:
            obs[code][m] = (v, LEVELS.get(r.get("congest")))
        fc = r.get("fcst") or []
        if fc and m not in issues[code]:
            issues[code][m] = fc
    idx = {c: (sorted(d), [d[k] for k in sorted(d)]) for c, d in obs.items()}
    return idx, issues


def nearest(idx, m, tol=TOL):
    if idx is None:
        return None
    ks, vs = idx
    i = bisect.bisect_left(ks, m)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(ks) and abs(ks[j] - m) <= tol and (best is None or abs(ks[j] - m) < best[0]):
            best = (abs(ks[j] - m), vs[j])
    return best[1] if best else None


def make_pairs(idx, issues, cat):
    pairs = []
    pending = unmatched = dup = 0
    for code, iss in issues.items():
        seen_cycle = set()
        last_obs = idx[code][0][-1] if code in idx else None
        for im in sorted(iss):
            fc = iss[im]
            t1 = tmin(fc[0]["t"])
            if t1 in seen_cycle:
                dup += 1
                continue
            seen_cycle.add(t1)
            p_now = nearest(idx.get(code), im, 0)
            for k, f in enumerate(fc[:12], start=1):
                h = int(f.get("h") or k)
                tm = tmin(f["t"])
                if last_obs is None or tm > last_obs + TOL:
                    pending += 1
                    continue
                o = nearest(idx.get(code), tm)
                if o is None:
                    unmatched += 1
                    continue
                y = nearest(idx.get(code), tm - 24 * 60)
                fv = mid(f.get("min"), f.get("max"))
                if fv is None:
                    continue
                pairs.append({"code": code, "cat": cat.get(code, "?"), "issue": im, "target": tm, "h": h,
                              "lead_min": tm - im, "f": fv, "f_lvl": LEVELS.get(f.get("lvl")),
                              "o": o[0], "o_lvl": o[1],
                              "p": p_now[0] if p_now else None, "p_lvl": p_now[1] if p_now else None,
                              "y": y[0] if y else None, "y_lvl": y[1] if y else None})
    return pairs, {"pending_future_targets": pending, "unmatched_no_obs_within_tol": unmatched,
                   "duplicate_issues_dropped": dup}


# ------------------------------------------------------------------ 지표
def metrics(P, key="f", lkey="f_lvl"):
    e = [(p[key] - p["o"], p["o"]) for p in P if p.get(key) is not None]
    if not e:
        return None
    ae = np.array([abs(a) for a, _ in e])
    ob = np.array([o for _, o in e])
    err = np.array([a for a, _ in e])
    pos = ob > 0
    lv = [(p[lkey], p["o_lvl"]) for p in P if lkey and p.get(lkey) and p.get("o_lvl") and p.get(key) is not None]
    out = {"n": len(e), "mae": float(ae.mean()), "mape_pct": float(100 * (ae[pos] / ob[pos]).mean()),
           "wape_pct": float(100 * ae.sum() / ob.sum()), "bias": float(err.mean()),
           "median_ape_pct": float(100 * np.median(ae[pos] / ob[pos]))}
    if lv:
        out["level_acc"] = float(np.mean([a == b for a, b in lv]))
        out["level_within1"] = float(np.mean([abs(a - b) <= 1 for a, b in lv]))
        out["n_level"] = len(lv)
    return out


def boot_ci(P, fn, n=1000):
    """장소 단위 군집 부트스트랩."""
    by = collections.defaultdict(list)
    for p in P:
        by[p["code"]].append(p)
    codes = list(by)
    vals = []
    for _ in range(n):
        pick = RNG.choice(len(codes), len(codes), replace=True)
        Q = [p for i in pick for p in by[codes[i]]]
        v = fn(Q)
        if v is not None and not math.isnan(v):
            vals.append(v)
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))] if vals else None


def wape(P, key):
    Q = [p for p in P if p.get(key) is not None]
    s = sum(p["o"] for p in Q)
    return 100 * sum(abs(p[key] - p["o"]) for p in Q) / s if s else float("nan")


def skill(P, a="f", b="p"):
    Q = [p for p in P if p.get(a) is not None and p.get(b) is not None]
    ma = sum(abs(p[a] - p["o"]) for p in Q)
    mb = sum(abs(p[b] - p["o"]) for p in Q)
    return 1 - ma / mb if mb else float("nan")


# ------------------------------------------------------------------ 보정
def fit_bias(train):
    by = collections.defaultdict(list)
    for p in train:
        if p["f"] > 0 and p["o"] > 0:
            by[p["code"]].append(p)
    add = {c: float(np.mean([p["o"] - p["f"] for p in L])) for c, L in by.items()}
    mul = {c: float(np.exp(np.median([math.log(p["o"] / p["f"]) for p in L]))) for c, L in by.items()}
    n = {c: len(L) for c, L in by.items()}
    by_ch = collections.defaultdict(list)
    for p in train:
        if p["f"] > 0 and p["o"] > 0:
            by_ch[(p["code"], p["h"])].append(math.log(p["o"] / p["f"]))
    mul_h = {k: float(np.exp(np.median(v))) for k, v in by_ch.items()}
    return add, mul, n, mul_h


def main():
    places = json.load(open(ROOT / "app" / "data" / "places.json", encoding="utf-8"))
    cat = {p["code"]: p.get("category") or "?" for p in places}
    rows, load_info = load_rows()
    idx, issues = build(rows)
    pairs, pair_info = make_pairs(idx, issues, cat)
    obs_min = min(k for ks, _ in idx.values() for k in ks[:1])
    obs_max = max(ks[-1] for ks, _ in idx.values())
    print(f"rows local={load_info['local_rows']} cloud={load_info['cloud_rows']} | obs {mstr(obs_min)}~{mstr(obs_max)} "
          f"| places obs={len(idx)} issues={len(issues)} | pairs={len(pairs)} {pair_info}")
    res = {"data": {**load_info, **pair_info, "obs_period": [mstr(obs_min), mstr(obs_max)],
                    "hours_observed": round((obs_max - obs_min) / 60, 1), "n_places": len(idx),
                    "n_issue_cycles": len({(p['code'], p['issue']) for p in pairs}), "n_pairs": len(pairs),
                    "match_tol_min": TOL}}

    # 종합 + 지평별
    res["overall"] = {"seoul": metrics(pairs), "persistence": metrics(pairs, "p", "p_lvl")}
    res["overall"]["seoul"]["wape_ci"] = boot_ci(pairs, lambda Q: wape(Q, "f"))
    res["overall"]["persistence"]["wape_ci"] = boot_ci(pairs, lambda Q: wape(Q, "p"))
    res["overall"]["skill_vs_persistence"] = skill(pairs)
    res["overall"]["skill_ci"] = boot_ci(pairs, skill)
    by_h = []
    for h in range(1, 13):
        P = [p for p in pairs if p["h"] == h]
        if not P:
            continue
        row = {"h": h, "n": len(P), "lead_min_mean": float(np.mean([p["lead_min"] for p in P])),
               "seoul": metrics(P), "persistence": metrics(P, "p", "p_lvl"),
               "skill_vs_persistence": skill(P), "skill_ci": boot_ci(P, skill, 400)}
        Y = [p for p in P if p["y"] is not None]
        if Y:
            row["yesterday"] = {"n": len(Y), "seoul_on_same": metrics(Y), "yesterday": metrics(Y, "y", "y_lvl"),
                                "persistence_on_same": metrics(Y, "p", "p_lvl")}
        by_h.append(row)
    res["by_horizon"] = by_h
    Y = [p for p in pairs if p["y"] is not None]
    res["yesterday_baseline"] = ({"n": len(Y), "n_places": len({p['code'] for p in Y}),
                                  "targets": sorted({mstr(p['target']) for p in Y}),
                                  "seoul": metrics(Y), "yesterday": metrics(Y, "y", "y_lvl"),
                                  "persistence": metrics(Y, "p", "p_lvl")} if Y else {"n": 0})
    # 장소 유형별
    res["by_category"] = {}
    for c in sorted({p["cat"] for p in pairs}):
        P = [p for p in pairs if p["cat"] == c]
        res["by_category"][c] = {"n_places": len({p['code'] for p in P}), "seoul": metrics(P),
                                 "persistence": metrics(P, "p", "p_lvl"), "skill_vs_persistence": skill(P)}
    # N차로 서비스 지역별(places.json area: jamsil·mapo·yeouido, 그 밖은 기타)
    area = {pl["code"]: (pl.get("area") or "기타") for pl in places}
    res["by_area"] = {}
    for a in sorted({area.get(p["code"], "기타") for p in pairs}):
        P = [p for p in pairs if area.get(p["code"], "기타") == a]
        res["by_area"][a] = {"n_places": len({p['code'] for p in P}), "seoul": metrics(P),
                             "persistence": metrics(P, "p", "p_lvl"), "skill_vs_persistence": skill(P)}
        # 저녁·밤(목표 18~24시) 만
        Q = [p for p in P if 18 <= int(mstr(p["target"])[11:13]) <= 23]
        if Q:
            res["by_area"][a]["evening_18_24"] = {"seoul": metrics(Q), "persistence": metrics(Q, "p", "p_lvl")}
    # 시간대별(목표 시각 KST 시)
    res["by_target_hour_block"] = {}
    for name, hs in {"00-06": range(0, 6), "06-12": range(6, 12), "12-18": range(12, 18), "18-24": range(18, 24)}.items():
        P = [p for p in pairs if int(mstr(p["target"])[11:13]) in hs]
        if P:
            res["by_target_hour_block"][name] = {"seoul": metrics(P), "persistence": metrics(P, "p", "p_lvl"),
                                                 "skill_vs_persistence": skill(P)}
    # 단계 표기 일관성: 예측 범위 == 관측 범위인데 단계가 다른 비율
    same = [p for p in pairs if abs(p["f"] - p["o"]) < 1e-6 and p["f_lvl"] and p["o_lvl"]]
    res["level_label_consistency"] = {"n_same_population": len(same),
                                      "level_differs_share": float(np.mean([p["f_lvl"] != p["o_lvl"] for p in same]))
                                      if same else None,
                                      "forecast_level_higher_share": float(np.mean([p["f_lvl"] > p["o_lvl"] for p in same]))
                                      if same else None}

    # ---- 보정 1: 전반/후반
    t0 = min(p["issue"] for p in pairs)
    t1 = max(p["issue"] for p in pairs)
    split = t0 + (t1 - t0) // 2
    train = [p for p in pairs if p["issue"] < split and p["target"] <= split]
    test = [p for p in pairs if p["issue"] >= split]
    add, mul, n_tr, mul_h = fit_bias(train)
    for p in test:
        c = p["code"]
        p["f_add"] = max(0.0, p["f"] + add[c]) if c in add else p["f"]
        p["f_mul"] = p["f"] * mul[c] if c in mul else p["f"]
        p["f_mulh"] = p["f"] * mul_h[(c, p["h"])] if (c, p["h"]) in mul_h else p["f_mul"]
    # 지평별 예측·지속 혼합 가중(전반부 적합): f' = w f + (1−w) p
    w_h = {}
    for h in range(1, 13):
        T = [p for p in train if p["h"] == h and p["p"] is not None]
        best = min(np.linspace(0, 1, 21), key=lambda w: sum(abs(w * p["f"] + (1 - w) * p["p"] - p["o"]) for p in T)) \
            if T else 1.0
        w_h[h] = float(best)
    for p in test:
        p["f_blend"] = (w_h[p["h"]] * p["f"] + (1 - w_h[p["h"]]) * p["p"]) if p["p"] is not None else p["f"]
        p["f_mul_blend"] = (w_h[p["h"]] * p["f_mul"] + (1 - w_h[p["h"]]) * p["p"]) if p["p"] is not None else p["f_mul"]
    corr = {"split_issue_time": mstr(split), "train_pairs": len(train), "test_pairs": len(test),
            "train_places": len(n_tr), "blend_weight_on_seoul_by_h": w_h}
    for key, name in [("f", "seoul_raw"), ("p", "persistence"), ("f_add", "bias_additive_per_place"),
                      ("f_mul", "bias_multiplicative_per_place"), ("f_mulh", "bias_mult_per_place_x_h"),
                      ("f_blend", "blend_seoul_persistence_by_h"), ("f_mul_blend", "mult_bias_then_blend")]:
        corr[name] = metrics(test, key, "f_lvl" if key == "f" else ("p_lvl" if key == "p" else None))
        corr[name]["wape_ci"] = boot_ci(test, lambda Q, k=key: wape(Q, k), 500)
        if key != "f":
            corr[name]["improve_vs_raw_ci"] = boot_ci(test, lambda Q, k=key: wape(Q, "f") - wape(Q, k), 500)
    corr["by_h_test"] = [{"h": h, "seoul": metrics([p for p in test if p["h"] == h])["wape_pct"],
                          "persistence": metrics([p for p in test if p["h"] == h], "p", None)["wape_pct"],
                          "mult": metrics([p for p in test if p["h"] == h], "f_mul", None)["wape_pct"],
                          "mult_blend": metrics([p for p in test if p["h"] == h], "f_mul_blend", None)["wape_pct"]}
                         for h in range(1, 13) if any(p["h"] == h for p in test)]
    # 반대 방향(후반 적합 → 전반 평가)으로 강건성: 시간대 구성이 달라 결과가 뒤집히는지
    train2 = [p for p in pairs if p["issue"] >= split]
    test2 = [p for p in pairs if p["issue"] < split and p["target"] <= split]
    _, mul2, _, _ = fit_bias(train2)
    for p in test2:
        p["f_mul2"] = p["f"] * mul2.get(p["code"], 1.0)
    corr["reverse_split"] = {"test_pairs": len(test2), "seoul_raw_wape": wape(test2, "f"),
                             "mult_wape": wape(test2, "f_mul2"), "persistence_wape": wape(test2, "p")}
    res["correction_half_split"] = corr

    # ---- 보정 2: 인과 온라인(확정된 쌍만으로 장소별 승법 편향, 축소)
    resolved = sorted(pairs, key=lambda p: p["target"])
    tgt = [p["target"] for p in resolved]
    warm = t0 + 6 * 60
    online = []
    cache = {}
    for p in sorted(pairs, key=lambda q: q["issue"]):
        if p["issue"] < warm:
            continue
        k = bisect.bisect_right(tgt, p["issue"])
        key = (p["code"], k)
        if key not in cache:
            L = [math.log(q["o"] / q["f"]) for q in resolved[:k] if q["code"] == p["code"] and q["f"] > 0 and q["o"] > 0]
            cache[key] = (math.exp(np.median(L) * len(L) / (len(L) + 5)) if L else 1.0)
        q = dict(p, f_on=p["f"] * cache[key])
        online.append(q)
    res["correction_online_causal"] = {"warmup_h": 6, "n": len(online), "seoul_raw": metrics(online),
                                       "online_mult": metrics(online, "f_on", None),
                                       "persistence": metrics(online, "p", "p_lvl"),
                                       "improve_wape_ci": boot_ci(online, lambda Q: wape(Q, "f") - wape(Q, "f_on"), 500)}

    # ---- 보정 3: 혼잡 단계 재산출 — 서울시 예측 '단계' 대신 예측 인구를 그 장소의 관측 (인구→단계) 대응으로 다시 단계화.
    # 대응은 전반부(split 이전) 관측만으로 배운다(1-최근접: 인구가 가장 가까운 관측의 단계, 동률이면 다수결).
    # 같은 인구 구간이 여러 단계로 관측된 비율(단계 규칙의 결정성)도 함께 잰다.
    obs_rows = collections.defaultdict(list)
    for code, (ks, vs) in idx.items():
        for m, (v, lv) in zip(ks, vs):
            if lv:
                obs_rows[code].append((m, v, lv))
    det_n = det_amb = 0
    for code, L in obs_rows.items():
        by_v = collections.defaultdict(set)
        for _, v, lv in L:
            by_v[v].add(lv)
        det_n += len(by_v)
        det_amb += sum(1 for s_ in by_v.values() if len(s_) > 1)
    maps = {}
    for code, L in obs_rows.items():
        cnt = collections.defaultdict(collections.Counter)
        for m, v, lv in L:
            if m < split:
                cnt[v][lv] += 1
        if cnt:
            maps[code] = sorted((v, c.most_common(1)[0][0]) for v, c in cnt.items())

    def relevel(code, f):
        M = maps.get(code)
        if not M:
            return None
        return min(M, key=lambda vl: (abs(vl[0] - f), -vl[1]))[1]

    lv_test = [p for p in pairs if p["issue"] >= split and p["f_lvl"] and p["o_lvl"]]
    for p in lv_test:
        p["f_relvl"] = relevel(p["code"], p["f"])
    ok = [p for p in lv_test if p["f_relvl"]]
    res["level_recalibration"] = {
        "method": "전반부 관측의 장소별 (인구 중간값→단계) 1-최근접 대응으로 예측 인구를 다시 단계화, 후반부 발행분에서 평가",
        "n": len(ok), "coverage": len(ok) / max(1, len(lv_test)),
        "observed_level_rule_ambiguous_share": det_amb / max(1, det_n),
        "seoul_label_acc": float(np.mean([p["f_lvl"] == p["o_lvl"] for p in ok])),
        "relevel_acc": float(np.mean([p["f_relvl"] == p["o_lvl"] for p in ok])),
        "persistence_acc": float(np.mean([p["p_lvl"] == p["o_lvl"] for p in ok if p["p_lvl"]])),
        "seoul_label_acc_ci": boot_ci(ok, lambda Q: float(np.mean([p["f_lvl"] == p["o_lvl"] for p in Q])), 500),
        "relevel_acc_ci": boot_ci(ok, lambda Q: float(np.mean([p["f_relvl"] == p["o_lvl"] for p in Q])), 500),
        "by_h": [{"h": h,
                  "seoul_label": float(np.mean([p["f_lvl"] == p["o_lvl"] for p in ok if p["h"] == h])),
                  "relevel": float(np.mean([p["f_relvl"] == p["o_lvl"] for p in ok if p["h"] == h])),
                  "persistence": float(np.mean([p["p_lvl"] == p["o_lvl"] for p in ok if p["h"] == h and p["p_lvl"]]))}
                 for h in range(1, 13) if any(p["h"] == h for p in ok)],
        # 관측 단계가 '보통 이상'인 경우(혼잡 경보에 쓰는 쪽)만 따로
        "busy_obs_n": sum(1 for p in ok if p["o_lvl"] >= 3),
        "busy_recall_seoul_label": float(np.mean([p["f_lvl"] >= 3 for p in ok if p["o_lvl"] >= 3]))
        if any(p["o_lvl"] >= 3 for p in ok) else None,
        "busy_recall_relevel": float(np.mean([p["f_relvl"] >= 3 for p in ok if p["o_lvl"] >= 3]))
        if any(p["o_lvl"] >= 3 for p in ok) else None,
        "busy_precision_seoul_label": float(np.mean([p["o_lvl"] >= 3 for p in ok if p["f_lvl"] >= 3]))
        if any(p["f_lvl"] >= 3 for p in ok) else None,
        "busy_precision_relevel": float(np.mean([p["o_lvl"] >= 3 for p in ok if p["f_relvl"] >= 3]))
        if any(p["f_relvl"] >= 3 for p in ok) else None,
    }
    print("level recal", {k: v for k, v in res["level_recalibration"].items() if k not in ("by_h", "method")})

    OUT.mkdir(exist_ok=True)
    (OUT / "exp1_forecast.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"overall": res["overall"], "yesterday": res["yesterday_baseline"].get("n"),
                      "half": {k: (v.get("wape_pct") if isinstance(v, dict) and "wape_pct" in v else None)
                               for k, v in corr.items()},
                      "online": {k: (v.get("wape_pct") if isinstance(v, dict) else v)
                                 for k, v in res["correction_online_causal"].items()}}, ensure_ascii=False, indent=1))
    for r in by_h:
        print(f"h{r['h']:2d} n={r['n']:4d} lead={r['lead_min_mean']:.0f}m seoul MAE={r['seoul']['mae']:.0f} "
              f"WAPE={r['seoul']['wape_pct']:.1f}% MAPE={r['seoul']['mape_pct']:.1f}% lvl={r['seoul']['level_acc']:.3f} | "
              f"persist WAPE={r['persistence']['wape_pct']:.1f}% lvl={r['persistence']['level_acc']:.3f} "
              f"skill={r['skill_vs_persistence']:+.3f}")
    for c, v in res["by_category"].items():
        print(c, v["n_places"], f"seoul WAPE {v['seoul']['wape_pct']:.1f}% MAPE {v['seoul']['mape_pct']:.1f}% "
              f"lvl {v['seoul']['level_acc']:.3f} | persist WAPE {v['persistence']['wape_pct']:.1f}% skill {v['skill_vs_persistence']:+.3f}")
    plot(res)


def plot(res):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for f in ("Malgun Gothic", "NanumGothic", "AppleGothic"):
        if any(f in x.name for x in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = f
            break
    plt.rcParams["axes.unicode_minus"] = False
    H = res["by_horizon"]
    hs = [r["h"] for r in H]
    BLUE, GREY, ORANGE = "#1f5fbf", "#9a9a9a", "#d9730d"
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 3.1), dpi=200)
    a1.plot(hs, [r["seoul"]["wape_pct"] for r in H], "-o", color=BLUE, lw=2, ms=3.5, label="서울시 예측")
    a1.plot(hs, [r["persistence"]["wape_pct"] for r in H], "--s", color=GREY, lw=1.5, ms=3, label="지속(현재값 유지)")
    a1.set_ylabel("인구 오차 WAPE (%)")
    a1.set_ylim(0, 100)
    a1.set_title("① 인구(명) 오차", fontsize=9, loc="left")
    L = res["level_recalibration"]["by_h"]
    a2.plot([r["h"] for r in L], [100 * r["relevel"] for r in L], "-^", color=ORANGE, lw=2, ms=3.5,
            label="예측 인구 → 장소별 단계 재산출")
    a2.plot([r["h"] for r in L], [100 * r["seoul_label"] for r in L], "-o", color=BLUE, lw=1.5, ms=3,
            label="서울시 예측 단계 그대로")
    a2.plot([r["h"] for r in L], [100 * r["persistence"] for r in L], "--s", color=GREY, lw=1.5, ms=3,
            label="지속(현재 단계 유지)")
    a2.set_ylabel("혼잡 4단계 일치율 (%)")
    a2.set_ylim(30, 100)
    a2.set_title("② 혼잡 단계 일치(후반부 검증)", fontsize=9, loc="left")
    for ax in (a1, a2):
        ax.set_xlabel("예측 지평 h (약 h시간 뒤)", fontsize=8)
        ax.set_xticks([1, 3, 6, 9, 12])
        ax.tick_params(labelsize=7.5)
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)
        for s_ in ("top", "right"):
            ax.spines[s_].set_visible(False)
        ax.legend(fontsize=6.8, frameon=False, loc="best")
    d = res["data"]
    fig.suptitle(f"서울 실시간 도시데이터 121곳 12시간 예측 채점 — 자체 수집 {d['hours_observed']:.0f}시간"
                 f"({d['obs_period'][0][5:]}~{d['obs_period'][1][5:]} KST), 쌍 {d['n_pairs']:,}개",
                 fontsize=8.5, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / "fig1_forecast_horizon.png")
    print("saved", FIG / "fig1_forecast_horizon.png")


if __name__ == "__main__":
    main()
