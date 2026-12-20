"""공연 밤 퇴장 분포 재보정 (오케스트레이터 후속 요청: engine calibration="fitted-concert").

과제 1(01_calibrate.py, 평일 프로야구)과 같은 방법을 프로야구가 아닌 행사 밤에 쓴다.
  K  KSPO돔·올림픽공원: 올림픽공원(5)+몽촌토성(8)[OA-12921] + 올림픽공원(9)+한성백제(9)[OA-22441, 00~01시 = 같은 운행일].
     linger v2 감지 밤(p_event ≥ 0.5), 늘어난 승차 S ≥ 1,500, 17~20시 하차 배수 ≥ 1.3(도착 확인), 성탄 전야·제야 제외.
     공식 일정이 없어(OA-15497 은 잠실 시설만, OA-15486 에는 KSPO DOME 공연이 거의 없음) 행사 종류는 '공연 위주'로 본다.
  J  잠실실내체육관·올림픽주경기장 공연: OA-15497 '공연'(16시 이후 시작 시각을 파싱, app/pipeline/build_events 의 파서를
     읽기 전용으로 씀). 같은 밤 잠실 시설 스포츠경기가 없고, 프로야구가 없는 밤(11~3월 단 10/15~11/15 포스트시즌 제외,
     또는 월요일)만. 종합운동장(2)[OA-12921]+종합운동장(9)[OA-22441]. S ≥ 1,000.
     종료 시각 사전분포 = 시작 + N(165, 30)분(가정: 공연 2시간 30분~3시간, 앙코르 포함).
  W  서울월드컵경기장(6): 축구·공연이 섞여 있어(일정 자료 없음) 참고용으로만 같은 방법 적용.
모형 두 가지(같은 이른 퇴장 성분 U(−60,0), 비율 p_e):
  F1  주 성분 5 + Gamma(k, θ)   (프로야구와 같은 꼴 — 엔진에 그대로 넣을 수 있음)
  F2  주 성분 5 + Lognormal(m, s)
목적함수·부트스트랩은 과제 1과 같다(시간대 비중 제곱오차, 밤별 종료 시각 프로파일 + 사전 벌점, 밤 재표집 200회).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datetime as dt  # noqa: E402
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import optimize, stats  # noqa: E402

import common as C  # noqa: E402

C.style()
import matplotlib.pyplot as plt  # noqa: E402

rng = np.random.default_rng(20261125)
E = C.engine()
from engine import data  # noqa: E402

_mine = sys.modules.pop("common")                  # app/pipeline 에도 common.py 가 있어 잠시 바꿔 끼운다
sys.path.insert(0, str(C.APP / "pipeline"))
import build_events as BE  # noqa: E402  (읽기 전용: 일정 파서만 씀)
sys.modules["pipeline_common"] = sys.modules.pop("common")
sys.modules["common"] = _mine
sys.path.remove(str(C.APP / "pipeline"))

BINS = ["h18", "h19", "h20", "h21", "h22", "h23", "h24"]
EDGES = np.arange(18, 26) * 60.0
HOL = C.holidays()
HRS = ["h15", "h16", "h17", "h18", "h19", "h20", "h21", "h22", "h23", "h24"]

# ---------------------------------------------------------------- 자료: OA-12921 + OA-22441
t12 = C.load_tidy()


def load_line9():
    out = []
    for y in (2023, 2024, 2025):
        fp = next((C.APP / "pipeline/raw/OA-22441").glob(f"*{y}1231*.csv"))
        t = pd.read_csv(fp, encoding="cp949", thousands=",")
        cols = list(t.columns)
        t = t.rename(columns={cols[1]: "date", cols[4]: "name", cols[5]: "kind"})
        t["kind"] = t["kind"].map(lambda s: "on" if "승차" in str(s) else "off")
        for h in range(15, 24):
            t[f"h{h:02d}"] = t[f"{h:02d}시-{h + 1:02d}시"].astype(float)
        t["h24"] = t["00시-01시"].astype(float)          # 같은 운행일(README: 금 33 vs 토·일 0.2)
        t["station"] = t["name"].astype(str) + "(9)"
        t["date"] = pd.to_datetime(t["date"])
        out.append(t[["date", "station", "kind", *HRS]])
    return pd.concat(out).groupby(["date", "station", "kind"], as_index=False)[HRS].sum()


t9 = load_line9()
ALL = pd.concat([t12[["date", "station", "kind", *HRS]], t9], ignore_index=True)


def venue_series(stations, kind):
    s = ALL[ALL.station.isin(stations) & (ALL.kind == kind)].groupby("date")[HRS].sum()
    return s.sort_index()


L = data.load("linger")


def flags(code):
    n = pd.DataFrame(L["venues"][code]["nights"])
    n["date"] = pd.to_datetime(n["date"])
    return n


def wd_group(d):
    return 6 if d in HOL else d.weekday()


def excess_table(stations, code, keep_dates=None, min_S=1500, arrival_min=None):
    on = venue_series(stations, "on")
    off = venue_series(stations, "off")
    nn = flags(code)
    evset = set(nn.loc[nn.p_event >= 0.5, "date"])
    on["g"] = [wd_group(d) for d in on.index]
    on["year"] = on.index.year
    on["event"] = [d in evset for d in on.index]
    off["g"], off["year"], off["event"] = on["g"], on["year"], on["event"]
    base = on[~on.event].groupby(["year", "g"])[HRS].median()
    base_off = off[~off.event].groupby(["year", "g"])[HRS].median()
    dates = keep_dates if keep_dates is not None else sorted(evset)
    rows = []
    for d in dates:
        if d not in on.index or (d.month, d.day) in ((12, 24), (12, 31)):
            continue
        r = on.loc[d]
        b = base.loc[(r.year, r.g)]
        ex = (r[BINS] - b[BINS]).astype(float)
        pos = ex.clip(lower=0)
        tot = float(pos.sum())
        arr = float(off.loc[d, ["h17", "h18", "h19"]].sum())
        arr_b = float(base_off.loc[(r.year, r.g)][["h17", "h18", "h19"]].sum())
        if tot < min_S:
            continue
        mult = arr / max(arr_b, 1.0)
        if arrival_min is not None and mult < arrival_min:
            continue
        rows.append({"date": d, "S": tot, "arr_mult": mult, "max_hour_share": float(pos.max() / tot),
                     "peak_hour": BINS[int(np.argmax(pos.values))],
                     **{f"s_{b}": float(pos[b] / tot) for b in BINS}})
    return pd.DataFrame(rows)


# K: KSPO
K = excess_table(["올림픽공원(5)", "몽촌토성(8)", "올림픽공원(9)", "한성백제(9)"], "POI127", min_S=1500, arrival_min=1.3)
K["set"] = "KSPO"

# J: 잠실 공연(OA-15497)
rows = json.loads(next((C.APP / "pipeline/raw/OA-15497").glob("stadiumScheduleInfo_*.json")).read_text(encoding="utf-8"))
JAMSIL_FAC = {"잠실실내체육관", "올림픽주경기장", "잠실학생체육관", "잠실종합운동장", "잠실야구장", "잠실보조경기장"}
lo, hi = dt.date(2023, 1, 1), dt.date(2025, 12, 31)
concert_start: dict = {}
sport_nights: set = set()
for r in rows:
    fac = str(r.get("CODE_TITLE_B") or "").strip()
    if fac not in JAMSIL_FAC:
        continue
    cat, title = str(r.get("CODE_TITLE_A") or ""), str(r.get("TITLE") or "")
    a, b = BE._date8(r.get("SDATE")), BE._date8(r.get("EDATE"))
    if not a or not b or b < lo or a > hi:
        continue
    segs = BE.parse_schedule(r.get("USE_TIME"))
    for d in BE.nights(segs, a, b, lo, hi):
        if cat == "스포츠경기":
            sport_nights.add(d)
            continue
        if cat != "공연" or fac not in ("잠실실내체육관", "올림픽주경기장"):
            continue
        st, _en, known, _ea = BE.night_times(segs, d, "concert")
        if not known or st.hour < 16:
            continue
        concert_start[d] = max(concert_start.get(d, 0), st.hour * 60 + st.minute)


def no_baseball(d: dt.date) -> bool:
    if d.weekday() == 0:
        return True
    if (d.month == 10 and d.day >= 15) or (d.month == 11 and d.day <= 15):
        return False
    return d.month in (11, 12, 1, 2, 3)


jdates = sorted(pd.Timestamp(d) for d in concert_start if d not in sport_nights and no_baseball(d))
J = excess_table(["종합운동장(2)", "종합운동장(9)"], "POI109", keep_dates=jdates, min_S=1000)
J["set"] = "잠실공연"
J["start_min"] = [concert_start[d.date()] for d in J.date]
nnJ = flags("POI109").set_index("date")
J["detected"] = [bool(nnJ.loc[d, "p_event"] >= 0.5) if d in nnJ.index else False for d in J.date]
cal_check = {"OA15497_concert_nights_parsed": len(concert_start),
             "after_filters_no_sport_no_baseball": len(jdates), "with_S_ge_1000": int(len(J)),
             "detected_by_linger_share": float(J.detected.mean()) if len(J) else None}
print("K nights", len(K), "J nights", len(J), cal_check)

# W: 월드컵경기장(참고)
W = excess_table(["월드컵경기장(6)"], "POI106", min_S=3000, arrival_min=1.3)
W["set"] = "월드컵(참고)"


# ---------------------------------------------------------------- 모형
def cdf_main(x, fam, a, b):
    x = np.maximum(np.asarray(x, float) - 5.0, 0)
    if fam == "gamma":
        return stats.gamma.cdf(x, a, scale=b)
    return stats.lognorm.cdf(x, b, scale=np.exp(a))


def cdf_D(x, p_e, a, b, fam):
    x = np.asarray(x, float)
    ce = np.clip((x + 60) / 60, 0, 1)
    cm = np.where(x > 5, cdf_main(x, fam, a, b), 0.0)
    return p_e * ce + (1 - p_e) * cm


T_GRID = np.arange(19 * 60, 24 * 60 + 1, 5.0)
W_PRIOR = 0.002


def pred_shares(params, T, fam):
    p_e, a, b = params
    F = cdf_D(EDGES[None, :] - T[:, None], p_e, a, b, fam)
    m = np.diff(F, axis=1)
    return m / np.maximum(m.sum(axis=1, keepdims=True), 1e-12)


def valid(params, fam):
    p_e, a, b = params
    if not 0 <= p_e < 0.6:
        return False
    if fam == "gamma":
        return 0.3 < a < 30 and 0.5 < b < 120
    return 0.5 < a < 5.5 and 0.05 < b < 3.0


def loss(params, S, mu, sd, fam, return_T=False):
    if not valid(params, fam):
        return 1e9
    P = pred_shares(params, T_GRID, fam)
    sse = ((S[:, None, :] - P[None, :, :]) ** 2).sum(axis=2)
    pen = W_PRIOR * ((T_GRID[None, :] - mu[:, None]) / sd[:, None]) ** 2
    tot = sse + pen
    j = tot.argmin(axis=1)
    if return_T:
        return T_GRID[j], tot.min(axis=1)
    return float(tot.min(axis=1).sum())


STARTS = {"gamma": [(0.05, 1.7, 15.0), (0.03, 3.0, 6.0), (0.1, 1.2, 25.0), (0.02, 6.0, 3.0)],
          "lognorm": [(0.05, 3.0, 0.6), (0.03, 2.5, 0.4), (0.1, 3.3, 0.9)]}


def fit(S, mu, sd, fam, x0=None):
    best = None
    for st in ([x0] if x0 is not None else STARTS[fam]):
        r = optimize.minimize(loss, st, args=(S, mu, sd, fam), method="Nelder-Mead",
                              options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000})
        if best is None or r.fun < best.fun:
            best = r
    return best


def prior_of(df):
    if "start_min" in df and df["start_min"].notna().any():
        mu = df["start_min"].fillna(19 * 60).values + 165.0
        sd = np.where(df["start_min"].notna(), 30.0, 45.0)
    else:
        mu = np.full(len(df), 21.5 * 60)
        sd = np.full(len(df), 45.0)
    return mu.astype(float), sd.astype(float)


def sample_D(params, n, fam):
    p_e, a, b = params
    u = rng.random(n)
    main = rng.gamma(a, b, n) if fam == "gamma" else rng.lognormal(a, b, n)
    return np.where(u < p_e, rng.uniform(-60, 0, n), 5.0 + main)


def peak_window_share(D, w):
    D = np.sort(D)
    j = np.searchsorted(D, D + w, side="left")
    return float((j - np.arange(len(D))).max() / len(D))


def max_hour_dist(params, fam, mu, sd, n=3000):
    out = []
    for _ in range(n):
        i = rng.integers(len(mu))
        T = rng.normal(mu[i], sd[i])
        h, _ = np.histogram(T + sample_D(params, 2000, fam), bins=EDGES)
        if h.sum():
            out.append(h.max() / h.sum())
    return np.array(out)


def summarize(name, df, n_boot=200):
    S = df[[f"s_{b}" for b in BINS]].values
    mu, sd = prior_of(df)
    res = {}
    for fam in ("gamma", "lognorm"):
        r = fit(S, mu, sd, fam)
        Th, _ = loss(r.x, S, mu, sd, fam, return_T=True)
        P = pred_shares(r.x, Th, fam)
        res[fam] = {"params": r.x.tolist(), "loss": float(r.fun), "rmse": float(np.sqrt(((S - P) ** 2).mean())),
                    "T_hat_median_clock": f"{int(np.median(Th) // 60)}:{int(np.median(Th) % 60):02d}"}
    fam_best = min(res, key=lambda f: res[f]["loss"])
    out = {"n_nights": int(len(df)), "families": res, "best_family": fam_best}
    for fam in ("gamma",) + (("lognorm",) if fam_best == "lognorm" else ()):
        x = np.array(res[fam]["params"])
        boot = []
        for _ in range(n_boot):
            idx = rng.integers(0, len(S), len(S))
            rb = optimize.minimize(loss, x, args=(S[idx], mu[idx], sd[idx], fam), method="Nelder-Mead",
                                   options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 3000})
            boot.append(rb.x)
        boot = np.array(boot)
        D = sample_D(x, 200000, fam)
        pk15 = [peak_window_share(sample_D(p, 20000, fam), 15) for p in boot]
        pk60 = [peak_window_share(sample_D(p, 20000, fam), 60) for p in boot]
        mh = max_hour_dist(x, fam, mu, sd)
        q = lambda a: [float(np.percentile(a, 5)), float(np.percentile(a, 95))]  # noqa: E731
        out[fam] = {
            "params": {"p_early": float(x[0]), **({"k": float(x[1]), "theta_min": float(x[2]),
                                                   "mean_main_min": float(5 + x[1] * x[2])} if fam == "gamma" else
                                                  {"log_mu": float(x[1]), "log_sigma": float(x[2]),
                                                   "median_main_min": float(5 + np.exp(x[1]))}), "offset_min": 5.0},
            "params_boot_90ci": {"p_early": q(boot[:, 0]), ("k" if fam == "gamma" else "log_mu"): q(boot[:, 1]),
                                 ("theta_min" if fam == "gamma" else "log_sigma"): q(boot[:, 2])},
            "peak15_share": peak_window_share(D, 15), "peak15_boot_90ci": q(pk15),
            "peak30_share": peak_window_share(D, 30), "peak60_share": peak_window_share(D, 60),
            "peak60_boot_90ci": q(pk60),
            "share_before_end": float(np.mean(D < 0)), "share_within_0_60": float(np.mean((D >= 0) & (D <= 60))),
            "median_min_after_end": float(np.median(D)), "p10_p90_min": [float(np.percentile(D, 10)), float(np.percentile(D, 90))],
            "max_hour_share_pred_median": float(np.median(mh)),
            "max_hour_share_pred_iqr": [float(np.percentile(mh, 25)), float(np.percentile(mh, 75))],
            "ks_vs_observed": float(stats.ks_2samp(mh, df.max_hour_share.values).statistic)}
        out[fam]["_boot"] = boot.tolist()
    out["observed"] = {"max_hour_share_median": float(df.max_hour_share.median()),
                       "max_hour_share_iqr": [float(df.max_hour_share.quantile(0.25)), float(df.max_hour_share.quantile(0.75))],
                       "S_median": float(df.S.median()), "mean_bin_shares": {b: float(df[f"s_{b}"].mean()) for b in BINS}}
    print(name, out["n_nights"], {f: res[f]["params"] for f in res}, fam_best,
          {k: out["gamma"][k] for k in ("peak15_share", "peak60_share", "max_hour_share_pred_median")},
          out["observed"]["max_hour_share_median"])
    return out


CK = pd.concat([K, J], ignore_index=True)
res = {"KSPO": summarize("KSPO", K), "Jamsil_concert": summarize("잠실공연", J) if len(J) >= 8 else None,
       "concert_pooled": summarize("공연 합산", CK), "WorldCup_reference": summarize("월드컵(참고)", W)}
base = C.load_json("calibration.json")
bb = base["metrics"]["calibrated"]
res["baseball_reference"] = {"params": base["params"], "peak15_share": bb["peak15_share"], "peak60_share": bb["peak60_share"],
                             "share_before_end": bb["share_before_end"], "median_min_after_end": bb["median_min_after_end"],
                             "max_hour_share_pred_median": bb["max_hour_share_median_pred"],
                             "max_hour_share_obs_median": base["metrics"]["observed"]["max_hour_share_median"]}
res["calendar_check"] = cal_check
res["sets"] = {"KSPO": "올림픽공원(5)+몽촌토성(8)+올림픽공원(9)+한성백제(9), linger 감지, S≥1,500, 도착 배수≥1.3",
               "Jamsil_concert": "OA-15497 공연(잠실실내체육관·올림픽주경기장, 시작 시각 파싱), 스포츠·프로야구 없는 밤, 종합운동장(2)+(9), S≥1,000",
               "WorldCup_reference": "월드컵경기장(6) 감지 밤, S≥3,000, 도착 배수≥1.3 (축구·공연 혼합)"}
res["engine_state"] = C.engine_state()
res["label"] = "실측 맞춤(OA-12921·OA-22441·OA-15497) + 가정(종료 시각 사전분포, 최소 지연 5분)"
pd.concat([K, J, W], ignore_index=True).to_csv(C.OUT / "concert_nights.csv", index=False, encoding="utf-8")


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if not str(k).startswith("_")}
    return o


C.dump(strip(res), "concert_profile.json")
full = res
np.save(C.OUT / "concert_boot_params_gamma.npy", np.array(full["concert_pooled"]["gamma"]["_boot"]))

# ---------------------------------------------------------------- 그림
fig, axes = plt.subplots(1, 3, figsize=(15, 4.4))
ax = axes[0]
grid = np.linspace(-60, 150, 421)
bp = base["params"]
d_base = np.gradient(cdf_D(grid, bp["p_early"], bp["k"], bp["theta_min"], "gamma"), grid)
ax.plot(grid, 15 * d_base, color=C.BLUE, lw=2, label=f"프로야구 평일: 15분 피크 {bb['peak15_share']:.0%}")
for key, col, lab in (("concert_pooled", C.ORANGE, "공연 합산"), ("KSPO", C.PURPLE, "KSPO돔"),
                      ("Jamsil_concert", C.AQUA, "잠실실내체육관 공연")):
    r = res.get(key)
    if not r:
        continue
    p = r["gamma"]["params"]
    dd = np.gradient(cdf_D(grid, p["p_early"], p["k"], p["theta_min"], "gamma"), grid)
    ax.plot(grid, 15 * dd, color=col, lw=2 if key == "concert_pooled" else 1.2,
            ls="-" if key in ("concert_pooled",) else "--",
            label=f"{lab}(n={r['n_nights']}): 15분 피크 {r['gamma']['peak15_share']:.0%}")
ax.set_xlabel("행사 종료 후 개찰 시각(분)")
ax.set_ylabel("15분당 비중")
lp = res["concert_pooled"]["lognorm"]["params"]
dl = np.gradient(cdf_D(grid, lp["p_early"], lp["log_mu"], lp["log_sigma"], "lognorm"), grid)
ax.plot(grid, 15 * dl, color=C.RED, lw=1.2, ls=":",
        label=f"공연 합산, 로그정규 꼴: 15분 피크 {res['concert_pooled']['lognorm']['peak15_share']:.0%}")
ax.set_ylim(0, 0.7)
ax.set_title("A. 퇴장 후 역 도착 분포 (월드컵경기장은 적합 실패로 제외)")
ax.legend(fontsize=7)
ax = axes[1]
bins = np.linspace(0.3, 1.0, 29)
ax.hist(CK.max_hour_share, bins=bins, density=True, color=C.GRAY_MARK, label=f"공연 밤 실측(n={len(CK)})")
bt = pd.read_csv(C.OUT / "calib_event_nights_jonghap.csv")
bt = bt[(bt.g.isin([1, 2, 3, 4])) & (~bt.holiday) & (bt.month.between(4, 9)) & (bt.ex_21_23 >= 2000)]
ax.hist(bt.max_hour_share, bins=bins, density=True, histtype="step", lw=2, color=C.BLUE, label=f"프로야구 평일 실측(n={len(bt)})")
ax.set_xlabel("최다 1시간 비중(늘어난 승차 중)")
ax.set_title("B. 밤별 최다 1시간 비중: 공연 vs 프로야구")
ax.legend(fontsize=8)
ax = axes[2]
xs = np.arange(len(BINS))
ax.bar(xs - 0.2, CK[[f"s_{b}" for b in BINS]].mean().values, 0.4, color=C.ORANGE, label="공연 밤 평균")
ax.bar(xs + 0.2, bt[[f"s_{b}" for b in BINS]].mean().values, 0.4, color=C.BLUE, label="프로야구 평일 평균")
ax.set_xticks(xs, ["18", "19", "20", "21", "22", "23", "24+"])
ax.set_xlabel("시간대(시)")
ax.set_ylabel("초과 승차 비중")
ax.set_title("C. 시간대별 초과 승차 비중")
ax.legend(fontsize=8)
fig.suptitle("공연 밤 퇴장 분포 재보정 (OA-12921 + OA-22441 9호선, OA-15497 일정 대조)", fontsize=12)
C.save(fig, "fig07_concert_profile.png")
