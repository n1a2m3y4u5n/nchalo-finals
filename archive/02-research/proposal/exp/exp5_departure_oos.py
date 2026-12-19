"""exp5: 행사 뒤 역 도착(승차) 시각 모형의 표본 외(out-of-sample) 검증.

대상 모형: research/impact/problem/scripts/01_calibrate.py (과제 1 재보정)
  D = 혼합{p_e: U(−60, 0); 1−p_e: 5 + Gamma(k, θ)} 분, 행사 종료 시각 T 기준.
  T 는 밤마다 모름 → 격자 20:00~23:30(5분)에서 '시간대 비중 제곱오차 + N(21:45, 25분) 사전 벌점'이 최소인 값을 고름(프로파일).
  적합 밤: 종합운동장(2) OA-12921, linger 감지(p_event ≥ 0.5), 4~9월 화~금 비공휴일, 초과 21~23시 ≥ 2,000명.

이 실험:
  1) 2023~2024 밤으로만 (p_e, k, θ) 적합 → 2025 밤에서 평가(시간 분할).
     평가할 때도 T 는 시험 밤마다 다시 프로파일한다. 그래서 '모양(shape) 적합'을 재는 것이지 '종료 시각 예측'을 재는 것이 아니다.
     종료 시각까지 예측하는 정직한 기준으로 T = 21:45 고정(프로파일 없음) 결과도 함께 낸다.
  2) 비교: (a) 전체 연도 표본 내 적합(results.json 모수), (b) 단순 기준선: 2023~24 평균 비중 프로파일, 최다 시간 맞춤 평균 프로파일,
     (c) 옛 시뮬레이터 D_sim = U(0,15)+U(6,16)+도보 9.46분(01_calibrate 가 저장한 out/sim_baseline_D.npy).
  3) 모수 안정성: 2023~24 / 2025 단독 / 전체 / 연도별 / 한 해 빼기(LOYO) 적합, 각 모수의 15분 피크 비중(01 과 같은 계산).
     01 식 적합(시작점 4개)과 여러 시작점 적합을 함께 내고, 부트스트랩도 01 식(시작점 고정)과 여러 시작점 재적합을 함께 낸다.
     k 프로파일(k 고정, p_e·θ 만 적합)로 목적함수가 15분 피크 비중을 얼마나 좁히는지(식별력) 본다.
  4) 공연(07_concert_profile.py, Gamma 꼴): 같은 시간 분할을 간단히.

자료는 01/07 이 만든 밤별 CSV(out/calib_event_nights_jonghap.csv, out/concert_nights.csv)를 읽고 01 과 똑같은 필터를 다시 건다.
원자료(OA-12921 정리본 + linger.json)에서 밤 표를 다시 만들어 CSV 와 같은지도 점검한다(읽기 전용).
research/impact, app/ 아래 파일은 아무것도 쓰지 않는다(바이트코드 캐시도 끔).

실행(프로젝트 루트 dopamine-seoul-24 에서):  python -P -B research/proposal/exp/exp5_departure_oos.py
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # research/impact·app 아래 __pycache__ 를 건드리지 않는다

import json  # noqa: E402
import time  # noqa: E402
import warnings  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import optimize, stats  # noqa: E402

t_start = time.perf_counter()
HERE = Path(__file__).resolve().parent                 # research/proposal/exp
PROJECT = HERE.parents[2]                              # dopamine-seoul-24
PROB = PROJECT / "research" / "impact" / "problem"
OUTDIR = HERE / "out"
OUTDIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(PROB / "scripts"))
import common as C  # noqa: E402  (경로·로더만 씀)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

N_BOOT = 200          # 01 과 같은 방식(시작점 = 원 적합값, Nelder–Mead 1회). 전체가 몇 분 안이라 줄이지 않음
N_BOOT_ROBUST = 200   # 여러 시작점 재적합 부트스트랩(이 실험에서 추가)
rng = np.random.default_rng(20261125)

BINS = ["h18", "h19", "h20", "h21", "h22", "h23", "h24"]
EDGES = np.arange(18, 26) * 60.0
SCOLS = [f"s_{b}" for b in BINS]


# ====================================================================== 01_calibrate.py 에서 그대로 옮김
def cdf_D(x, p_e, k, th, d0=5.0, early=60.0):
    x = np.asarray(x, float)
    ce = np.clip((x + early) / early, 0, 1)
    cm = np.where(x > d0, stats.gamma.cdf(np.maximum(x - d0, 0), k, scale=th), 0.0)
    return p_e * ce + (1 - p_e) * cm


T_GRID = np.arange(20 * 60, 23.5 * 60 + 1, 5.0)
MU_T, SD_T, W_PRIOR = 21.75 * 60, 25.0, 0.002
PEN = W_PRIOR * ((T_GRID - MU_T) / SD_T) ** 2


def pred_shares(params, T):
    p_e, k, th = params
    F = cdf_D(EDGES[None, :] - T[:, None], p_e, k, th)       # (nT, 8)
    m = np.diff(F, axis=1)
    return m / np.maximum(m.sum(axis=1, keepdims=True), 1e-12)


def loss(params, S, return_T=False):
    p_e, k, th = params
    if not (0 <= p_e < 0.6 and 0.3 < k < 30 and 0.5 < th < 120):
        return 1e9
    P = pred_shares(params, T_GRID)                         # (nT, 7)
    sse = ((S[:, None, :] - P[None, :, :]) ** 2).sum(axis=2)   # (nNights, nT)
    pen = W_PRIOR * ((T_GRID - MU_T) / SD_T) ** 2
    tot = sse + pen[None, :]
    j = tot.argmin(axis=1)
    if return_T:
        return T_GRID[j], tot.min(axis=1)
    return float(tot.min(axis=1).sum())


def fit(S, x0=(0.1, 2.0, 12.0)):
    best = None
    for start in (x0, (0.05, 1.5, 20.0), (0.2, 3.0, 8.0), (0.15, 1.2, 30.0)):
        r = optimize.minimize(loss, start, args=(S,), method="Nelder-Mead",
                              options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000})
        if best is None or r.fun < best.fun:
            best = r
    return best


# ---- 이 실험에서 추가: 여러 시작점 적합. T 가 5분 격자에서 argmin 으로 골라져 목적함수가 계단꼴이라
#      Nelder–Mead 가 시작점 근처 국소해에 머무를 수 있다. 01 의 시작점 4개 + k 격자 시작점(주 성분 평균 ≈ 25분).
K_STARTS = [(0.10, k_, 25.0 / k_) for k_ in (1.2, 2.0, 2.6, 3.2, 4.0, 5.0)] + [(0.15, 3.0, 6.0), (0.05, 1.0, 30.0)]


def fit_robust(S):
    best = fit(S)
    for start in K_STARTS:
        r = optimize.minimize(loss, start, args=(S,), method="Nelder-Mead",
                              options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000})
        if r.fun < best.fun:
            best = r
    return best


def sample_D(params, n, rng_):
    p_e, k, th = params
    u = rng_.random(n)
    early = rng_.uniform(-60, 0, n)
    main = 5.0 + rng_.gamma(k, th, n)
    return np.where(u < p_e, early, main)


def peak_window_share(D, w=15.0):
    D = np.sort(D)
    j = np.searchsorted(D, D + w, side="left")
    return float((j - np.arange(len(D))).max() / len(D))


def max_hour_share_dist(Dsampler, n_nights=2000, sd_T=SD_T):
    """T ~ N(μ, sd) 아래에서 밤별 '최다 1시간 비중' 분포(01 과 같음, 밤 수만 4,000 → 2,000)."""
    out = []
    for _ in range(n_nights):
        T = rng.normal(MU_T, sd_T)
        D = Dsampler(3000)
        h, _ = np.histogram(T + D, bins=EDGES)
        if h.sum() == 0:
            continue
        out.append(h.max() / h.sum())
    return np.array(out)


def fitset_filter(ev):  # 01_calibrate.py 71행과 같은 조건
    return ev[(ev.g.isin([1, 2, 3, 4])) & (~ev.holiday) & (ev.month.between(4, 9)) & (ev.ex_21_23 >= 2000)].copy()


# ====================================================================== 평가 도구
def profile_idx(Pgrid, S, pen=PEN):
    """격자 예측 Pgrid(nT,7) 에서 밤마다 SSE+벌점 최소 T 의 색인."""
    tot = ((S[:, None, :] - Pgrid[None, :, :]) ** 2).sum(axis=2) + pen[None, :]
    return tot.argmin(axis=1)


def q(a, lo=25, hi=75):
    return [float(np.percentile(a, lo)), float(np.percentile(a, hi))]


def evaluate(S, P, T=None):
    """밤별 관측 비중 S, 예측 비중 P (n,7). 단위: 퍼센트포인트(pp)."""
    ae = np.abs(S - P) * 100
    night_mae = ae.mean(axis=1)
    peak_err = (P.max(axis=1) - S.max(axis=1)) * 100          # 예측 최다 1시간 비중 − 관측
    ks = np.abs(np.cumsum(S, axis=1) - np.cumsum(P, axis=1)).max(axis=1)
    out = {
        "n_nights": int(len(S)),
        "mae_pp_overall": float(ae.mean()),
        "mae_pp_per_bin": dict(zip(BINS, ae.mean(axis=0).round(3).tolist())),
        "night_mae_pp_median": float(np.median(night_mae)), "night_mae_pp_iqr": q(night_mae),
        "rmse_share": float(np.sqrt(((S - P) ** 2).mean())),
        "peak_share_err_pp_median": float(np.median(peak_err)), "peak_share_err_pp_iqr": q(peak_err),
        "peak_share_abs_err_pp_mean": float(np.abs(peak_err).mean()),
        "peak_share_abs_err_pp_median": float(np.median(np.abs(peak_err))),
        "peak_hour_hit_rate": float((P.argmax(axis=1) == S.argmax(axis=1)).mean()),
        "ks_median": float(np.median(ks)), "ks_iqr": q(ks), "ks_mean": float(ks.mean()),
        "pred_mean_shares": dict(zip(BINS, P.mean(axis=0).round(4).tolist())),
        "obs_mean_shares": dict(zip(BINS, S.mean(axis=0).round(4).tolist())),
    }
    if T is not None:
        out["T_profiled_median_clock"] = f"{int(np.median(T) // 60)}:{int(np.median(T) % 60):02d}"
        out["T_at_grid_edge_share"] = float(np.mean((T <= T_GRID[0]) | (T >= T_GRID[-1])))
    return out


def eval_model(params, S):
    Pg = pred_shares(params, T_GRID)
    j = profile_idx(Pg, S)
    out = evaluate(S, Pg[j], T_GRID[j])
    out["objective_per_night_x1000"] = 1000 * loss(params, S) / len(S)   # 01 의 목적함수(SSE+벌점), 작을수록 좋음
    return out


def marginal_pred(Pgrid, j_train):
    """밤별 정보 없이 예측: 학습 밤에서 프로파일된 T 들의 경험분포로 예측 비중을 평균."""
    return Pgrid[j_train].mean(axis=0)


def eval_fixedT(Pgrid, S, T=MU_T):
    j = int(np.argmin(np.abs(T_GRID - T)))
    return evaluate(S, np.repeat(Pgrid[j][None, :], len(S), axis=0))


def peak_aligned_template(S_tr):
    """학습 밤을 최다 시간 기준으로 맞춰 평균한 틀(상대 위치 −6..+6)."""
    A = np.full((len(S_tr), 13), np.nan)
    pk = S_tr.argmax(axis=1)
    for i, (s, p) in enumerate(zip(S_tr, pk)):
        A[i, 6 - p: 6 - p + 7] = s
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nan_to_num(np.nanmean(A, axis=0))


def place_template(tpl, S_te):
    pk = S_te.argmax(axis=1)                                   # 시험 밤의 관측 최다 시간(밤별 정보 1개 사용)
    P = np.array([tpl[6 - p: 6 - p + 7] for p in pk])
    return P / P.sum(axis=1, keepdims=True)


def implied(params, n=200000, seed=7):
    r_ = np.random.default_rng(seed)
    D = sample_D(params, n, r_)
    return {"peak15_share": peak_window_share(D, 15), "peak30_share": peak_window_share(D, 30),
            "peak60_share": peak_window_share(D, 60),
            "share_within_60min_of_end": float(np.mean((D >= 0) & (D <= 60))),
            "share_before_end": float(np.mean(D < 0)), "median_min_after_end": float(np.median(D))}


def boot_ci(S, theta, n_boot=N_BOOT, robust=False):
    """밤 재표집. robust=False: 01 과 같음(시작점 = 원 적합값, Nelder–Mead 1회).
    robust=True: 매 재표본마다 fit_robust(여러 시작점)로 다시 적합 → 국소해 사이를 옮겨 다니는 불확실성까지 반영."""
    bs = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(S), len(S))
        if robust:
            bs.append(fit_robust(S[idx]).x)
        else:
            rb = optimize.minimize(loss, theta, args=(S[idx],), method="Nelder-Mead",
                                   options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 3000})
            bs.append(rb.x)
    bs = np.array(bs)
    pk, pk60, w60 = [], [], []
    for p in bs:
        D = sample_D(p, 20000, rng)
        pk.append(peak_window_share(D, 15))
        pk60.append(peak_window_share(D, 60))
        w60.append(float(np.mean((D >= 0) & (D <= 60))))
    c = lambda a: [float(np.percentile(a, 5)), float(np.percentile(a, 95))]  # noqa: E731
    return {"n_boot": n_boot, "multistart": robust, "p_early": c(bs[:, 0]), "k": c(bs[:, 1]), "theta_min": c(bs[:, 2]),
            "peak15_share_90ci": c(pk), "peak15_share_median": float(np.median(pk)),
            "peak60_share_90ci": c(pk60), "within60_90ci": c(w60)}


def pdict(x):
    return {"p_early": float(x[0]), "k": float(x[1]), "theta_min": float(x[2]), "mean_main_min": float(5 + x[1] * x[2])}


# ====================================================================== 자료
ev = pd.read_csv(PROB / "out" / "calib_event_nights_jonghap.csv", parse_dates=["date"])
ev["holiday"] = ev["holiday"].astype(str).str.lower().eq("true")
fs = fitset_filter(ev)
fs["year"] = fs.date.dt.year
S_all = fs[SCOLS].values
yr = fs.year.values
tr, te = yr <= 2024, yr == 2025
S_tr, S_te = S_all[tr], S_all[te]
print("fit set", len(fs), "train(2023~24)", tr.sum(), "test(2025)", te.sum())

# 원자료에서 밤 표 재구성 점검(01_calibrate.py 38~69행과 같은 계산, 승객 하차 열은 생략)
rebuild = {}
try:
    C.engine()
    from engine import data as edata  # noqa: E402

    HOL = C.holidays()
    df = C.load_tidy()
    on = df[(df.station == "종합운동장(2)") & (df.kind == "on")].set_index("date").sort_index()
    nights = pd.DataFrame(edata.load("linger")["venues"]["POI109"]["nights"])
    nights["date"] = pd.to_datetime(nights["date"])
    ev_dates = set(nights.loc[nights.p_event >= 0.5, "date"])
    on["g"] = [6 if d in HOL else d.weekday() for d in on.index]
    on["year"] = on.index.year
    on["event"] = [d in ev_dates for d in on.index]
    base = on[~on.event].groupby(["year", "g"])[C.HOURS].median()
    rr = []
    for d, r in on[on.event].iterrows():
        b = base.loc[(r.year, r.g)]
        ex = (r[BINS] - b[BINS]).astype(float)
        pos = ex.clip(lower=0)
        tot = pos.sum()
        if tot <= 0:
            continue
        rr.append({"date": d, "g": r.g, "month": d.month, "holiday": d in HOL,
                   "ex_21_23": float(ex["h21"] + ex["h22"]), **{f"s_{b_}": float(pos[b_] / tot) for b_ in BINS}})
    ev2 = fitset_filter(pd.DataFrame(rr))
    m = fs.merge(ev2, on="date", suffixes=("", "_rb"))
    rebuild = {"rebuilt_fit_nights": int(len(ev2)), "csv_fit_nights": int(len(fs)), "matched_dates": int(len(m)),
               "max_abs_share_diff": float(max(np.abs(m[c] - m[c + "_rb"]).max() for c in SCOLS)) if len(m) else None}
except Exception as e:  # 원자료가 없으면 CSV 만 씀
    rebuild = {"error": repr(e)}
print("rebuild check", rebuild)

R = json.loads((PROB / "results.json").read_text(encoding="utf-8"))["calibration"]
th_rj = np.array([R["params"]["p_early"], R["params"]["k"], R["params"]["theta_min"]])
sim_D = np.sort(np.load(PROB / "out" / "sim_baseline_D.npy"))


def sim_shares(T):
    F = np.searchsorted(sim_D, EDGES[None, :] - T[:, None], side="right") / len(sim_D)
    m_ = np.diff(F, axis=1)
    return m_ / np.maximum(m_.sum(axis=1, keepdims=True), 1e-12)


P_sim_grid = sim_shares(T_GRID)

# ====================================================================== 적합
SUBSETS = {"train_2023_24": tr, "test_2025_alone": te, "all_2023_25": np.ones_like(tr),
           "y2023": yr == 2023, "y2024": yr == 2024, "loyo_fit_2024_25": yr != 2023, "loyo_fit_2023_25": yr != 2024}
fits, fits_r = {}, {}
t0 = time.perf_counter()
for name, mask in SUBSETS.items():
    r = fit(S_all[mask])                                   # 01 과 같은 적합(시작점 4개)
    fits[name] = {"x": r.x, "loss": float(r.fun), "n": int(mask.sum())}
    rr_ = fit_robust(S_all[mask])                          # 여러 시작점
    fits_r[name] = {"x": rr_.x, "loss": float(rr_.fun), "n": int(mask.sum())}
    print("fit", name, int(mask.sum()), np.round(r.x, 4), round(r.fun, 4), "| robust", np.round(rr_.x, 4), round(rr_.fun, 4))
print("fit time", round(time.perf_counter() - t0, 1), "s")
th_tr, th_25, th_all = fits["train_2023_24"]["x"], fits["test_2025_alone"]["x"], fits["all_2023_25"]["x"]
th_tr_r = fits_r["train_2023_24"]["x"]

# ====================================================================== 시험(2025) 평가
test = {}
# 1) T 프로파일(밤별 T 를 시험 자료로 다시 고름) — 모양 적합
test["model_oos_train2324_Tprofiled"] = eval_model(th_tr, S_te)
test["model_oos_train2324_multistart_Tprofiled"] = eval_model(th_tr_r, S_te)
test["model_insample_resultsjson_Tprofiled"] = eval_model(th_rj, S_te)        # (a) 2025 가 적합에 들어간 모수
test["model_insample_2025alone_Tprofiled"] = eval_model(th_25, S_te)           # 2025 만으로 맞춘 상한(01 식 적합)
test["model_insample_2025alone_multistart_Tprofiled"] = eval_model(fits_r["test_2025_alone"]["x"], S_te)
j_sim = profile_idx(P_sim_grid, S_te)
test["simulator_Tprofiled"] = evaluate(S_te, P_sim_grid[j_sim], T_GRID[j_sim])  # (c)
tpl = peak_aligned_template(S_tr)
test["baseline_peak_aligned_mean_profile"] = evaluate(S_te, place_template(tpl, S_te))  # (b2) 시험 밤 최다 시간 사용
# 최다 시간별 조건부 평균(학습 밤 5개 미만인 칸은 맞춤 틀로 대체)
pk_tr = S_tr.argmax(axis=1)
cond = {p: (S_tr[pk_tr == p].mean(axis=0) if (pk_tr == p).sum() >= 5 else None) for p in range(7)}
Pc = np.array([cond[p] if cond[p] is not None else place_template(tpl, s[None])[0] for p, s in zip(S_te.argmax(axis=1), S_te)])
test["baseline_peakhour_conditional_mean"] = evaluate(S_te, Pc)
# 2) 밤별 정보 없음 — 종료 시각까지 예측(학습 자료에서 배운 것만 씀)
Pg_tr = pred_shares(th_tr, T_GRID)
j_tr = profile_idx(Pg_tr, S_tr)                                    # 학습 밤에서 프로파일된 T
j_sim_tr = profile_idx(P_sim_grid, S_tr)
rep = lambda v: np.repeat(np.asarray(v)[None, :], len(S_te), axis=0)  # noqa: E731
test["model_oos_marginal_over_train_T"] = evaluate(S_te, rep(marginal_pred(Pg_tr, j_tr)))
test["model_oos_T_fixed_train_median"] = eval_fixedT(Pg_tr, S_te, T=float(np.median(T_GRID[j_tr])))
test["model_oos_train2324_T_fixed_2145"] = eval_fixedT(Pg_tr, S_te)     # 사전분포 평균(가정)으로 고정
test["baseline_mean_profile_2324"] = evaluate(S_te, rep(S_tr.mean(axis=0)))  # (b1)
test["simulator_marginal_over_train_T"] = evaluate(S_te, rep(marginal_pred(P_sim_grid, j_sim_tr)))
test["simulator_T_fixed_2145"] = eval_fixedT(P_sim_grid, S_te)
T_profile_by_year = {str(y): {"median_clock": (lambda t: f"{int(t // 60)}:{int(t % 60):02d}")(
    float(np.median(T_GRID[profile_idx(pred_shares(th_rj, T_GRID), S_all[yr == y])]))),
    "iqr_min_after_2000": q(T_GRID[profile_idx(pred_shares(th_rj, T_GRID), S_all[yr == y])] - 1200)}
    for y in (2023, 2024, 2025)}

# 교차 목적함수: 각 모수(행)를 각 부분집합(열)에 넣었을 때 밤당 목적함수 ×1000 — 평평함(식별력) 점검
cross_loss = {}
for name in SUBSETS:
    for tag, src in (("", fits), ("_multistart", fits_r)):
        x = src[name]["x"]
        cross_loss[name + tag] = {"peak15_share": implied(x, 100000)["peak15_share"],
                                  **{s: 1000 * loss(x, S_all[m]) / m.sum() for s, m in SUBSETS.items()
                                     if s in ("y2023", "y2024", "test_2025_alone", "train_2023_24", "all_2023_25")}}

# k 프로파일: k 를 고정하고 (p_e, θ) 만 맞췄을 때 밤당 목적함수와 15분 피크 비중
k_profile = {}
for sname in ("all_2023_25", "train_2023_24", "test_2025_alone"):
    S = S_all[SUBSETS[sname]]
    rows_ = []
    for k_ in (1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.3, 2.6, 3.0, 3.5, 4.0, 5.0, 6.0):
        best = None
        for st in ((0.1, 15.0), (0.1, 8.0), (0.15, 5.0), (0.05, 25.0), (0.1, 25.0 / k_)):
            r = optimize.minimize(lambda z: loss((z[0], k_, z[1]), S), st, method="Nelder-Mead",
                                  options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 3000})
            if best is None or r.fun < best.fun:
                best = r
        x = (best.x[0], k_, best.x[1])
        imp = implied(x, 100000)
        rows_.append({"k": k_, "p_early": float(best.x[0]), "theta_min": float(best.x[1]),
                      "objective_per_night_x1000": 1000 * float(best.fun) / len(S),
                      "peak15_share": imp["peak15_share"], "peak60_share": imp["peak60_share"]})
    mn = min(r_["objective_per_night_x1000"] for r_ in rows_)
    for r_ in rows_:
        r_["rel_increase_vs_min"] = r_["objective_per_night_x1000"] / mn - 1
    within2 = [r_["peak15_share"] for r_ in rows_ if r_["rel_increase_vs_min"] <= 0.02]
    k_profile[sname] = {"rows": rows_, "peak15_range_within_2pct_of_min_objective": [min(within2), max(within2)]}
print("k profile ranges", {k: v["peak15_range_within_2pct_of_min_objective"] for k, v in k_profile.items()})

# 표본 내 참고: 전체 연도 모수로 전체 249밤(results.json 과 같은 조건), 학습 모수로 학습 밤
insample = {"resultsjson_params_on_all_nights": eval_model(th_rj, S_all),
            "train_params_on_train_nights": eval_model(th_tr, S_tr),
            "resultsjson_reported_rmse_share_per_bin": R["metrics"]["calibrated"]["rmse_share_per_bin"]}

# 한 해 빼기(LOYO) 표본 외: 나머지 두 해로 적합 → 빠진 해 평가(T 프로파일)
loyo = {}
for held, key in ((2023, "loyo_fit_2024_25"), (2024, "loyo_fit_2023_25"), (2025, "train_2023_24")):
    mk = yr == held
    e_m = eval_model(fits[key]["x"], S_all[mk])
    e_r = eval_model(fits_r[key]["x"], S_all[mk])
    j_sim_h = profile_idx(P_sim_grid, S_all[mk])
    e_s = evaluate(S_all[mk], P_sim_grid[j_sim_h])
    tpl_h = peak_aligned_template(S_all[~mk])
    e_b = evaluate(S_all[mk], place_template(tpl_h, S_all[mk]))
    e_b1 = evaluate(S_all[mk], np.repeat(S_all[~mk].mean(axis=0)[None, :], mk.sum(), axis=0))
    loyo[str(held)] = {"n_test": int(mk.sum()), "params": pdict(fits[key]["x"]),
                       "params_multistart": pdict(fits_r[key]["x"]),
                       "implied_peak15_multistart": implied(fits_r[key]["x"])["peak15_share"],
                       "model_mae_pp": e_m["mae_pp_overall"], "model_ks_median": e_m["ks_median"],
                       "model_peak_abs_err_pp_median": e_m["peak_share_abs_err_pp_median"],
                       "model_multistart_mae_pp": e_r["mae_pp_overall"], "model_multistart_ks_median": e_r["ks_median"],
                       "simulator_mae_pp": e_s["mae_pp_overall"], "simulator_ks_median": e_s["ks_median"],
                       "simulator_peak_abs_err_pp_median": e_s["peak_share_abs_err_pp_median"],
                       "peak_aligned_baseline_mae_pp": e_b["mae_pp_overall"], "peak_aligned_baseline_ks_median": e_b["ks_median"],
                       "mean_profile_baseline_mae_pp": e_b1["mae_pp_overall"], "mean_profile_baseline_ks_median": e_b1["ks_median"],
                       "implied_peak15": implied(fits[key]["x"])["peak15_share"]}

# T 프로파일 없는 분포 점검: T ~ N(21:45, 25분) 아래 '최다 1시간 비중' 분포 vs 2025 관측(2표본 KS)
obs_mh_25 = S_te.max(axis=1)
dist_check = {"obs_2025_max_hour_share_median": float(np.median(obs_mh_25)), "obs_2025_iqr": q(obs_mh_25)}
for name, smp in (("train2324", lambda n: sample_D(th_tr, n, rng)), ("resultsjson", lambda n: sample_D(th_rj, n, rng)),
                  ("simulator", lambda n: rng.choice(sim_D, n))):
    mh = max_hour_share_dist(smp)
    dist_check[name] = {"pred_median": float(np.median(mh)), "pred_iqr": q(mh),
                        "ks2samp_vs_obs2025": float(stats.ks_2samp(mh, obs_mh_25).statistic),
                        "ks2samp_pvalue": float(stats.ks_2samp(mh, obs_mh_25).pvalue)}

# ====================================================================== 모수 안정성 + 15분 피크
t0 = time.perf_counter()
stab = {}
for name in ("train_2023_24", "test_2025_alone", "all_2023_25", "y2023", "y2024"):
    x = fits[name]["x"]
    xr = fits_r[name]["x"]
    stab[name] = {"n_nights": fits[name]["n"], "params": pdict(x), "objective_per_night_x1000": 1000 * fits[name]["loss"] / fits[name]["n"],
                  **implied(x),
                  "multistart": {"params": pdict(xr), "objective_per_night_x1000": 1000 * fits_r[name]["loss"] / fits_r[name]["n"],
                                 **implied(xr)}}
    if name in ("train_2023_24", "test_2025_alone", "all_2023_25"):
        mk = SUBSETS[name]
        stab[name]["boot"] = boot_ci(S_all[mk], x)
        stab[name]["boot_multistart"] = boot_ci(S_all[mk], x, n_boot=N_BOOT_ROBUST, robust=True)
        print("boot", name, stab[name]["boot"]["peak15_share_90ci"], stab[name]["boot_multistart"]["peak15_share_90ci"],
              round(time.perf_counter() - t0, 1), "s")
stab["results_json_all_2023_25"] = {"params": pdict(th_rj), **implied(th_rj),
                                    "boot_200_reported": {"peak15_share_90ci": R["peak15_share_boot_90ci"],
                                                          "within60_90ci": R["within60_boot_90ci"],
                                                          **R["params_boot_90ci"]}}
stab["simulator_D_sim"] = {"peak15_share": peak_window_share(sim_D, 15), "peak60_share": peak_window_share(sim_D, 60)}
stab["refit_all_matches_resultsjson_max_abs_param_diff"] = float(np.abs(th_all - th_rj).max())
print("boot time", round(time.perf_counter() - t0, 1), "s")
# 연도별 관측 평균 비중(분포 이동 확인)
by_year_obs = {str(y): {"n": int((yr == y).sum()), **dict(zip(BINS, S_all[yr == y].mean(axis=0).round(4).tolist())),
                        "max_hour_share_median": float(np.median(S_all[yr == y].max(axis=1)))} for y in (2023, 2024, 2025)}


# ====================================================================== 공연(07_concert_profile.py, Gamma 꼴만) — 간단히
def c_cdf_D(x, p_e, a, b):
    x = np.asarray(x, float)
    ce = np.clip((x + 60) / 60, 0, 1)
    cm = np.where(x > 5, stats.gamma.cdf(np.maximum(x - 5.0, 0), a, scale=b), 0.0)
    return p_e * ce + (1 - p_e) * cm


CT_GRID = np.arange(19 * 60, 24 * 60 + 1, 5.0)


def c_pred(params, T):
    F = c_cdf_D(EDGES[None, :] - T[:, None], *params)
    m_ = np.diff(F, axis=1)
    return m_ / np.maximum(m_.sum(axis=1, keepdims=True), 1e-12)


def c_loss(params, S, mu, sd, return_T=False):
    p_e, a, b = params
    if not (0 <= p_e < 0.6 and 0.3 < a < 30 and 0.5 < b < 120):
        return 1e9
    P = c_pred(params, CT_GRID)
    tot = ((S[:, None, :] - P[None, :, :]) ** 2).sum(axis=2) + W_PRIOR * ((CT_GRID[None, :] - mu[:, None]) / sd[:, None]) ** 2
    j = tot.argmin(axis=1)
    if return_T:
        return j, tot.min(axis=1)
    return float(tot.min(axis=1).sum())


def c_fit(S, mu, sd, multistart=False):
    best = None
    starts = [(0.05, 1.7, 15.0), (0.03, 3.0, 6.0), (0.1, 1.2, 25.0), (0.02, 6.0, 3.0)]
    if multistart:
        starts += [(0.05, k_, 30.0 / k_) for k_ in (0.8, 1.0, 1.5, 2.0, 3.0, 4.0)]
    for st in starts:
        r = optimize.minimize(c_loss, st, args=(S, mu, sd), method="Nelder-Mead",
                              options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000})
        if best is None or r.fun < best.fun:
            best = r
    return best


def c_prior(df):  # 07 의 prior_of 와 같음
    if "start_min" in df and df["start_min"].notna().any():
        mu = df["start_min"].fillna(19 * 60).values + 165.0
        sd = np.where(df["start_min"].notna(), 30.0, 45.0)
    else:
        mu = np.full(len(df), 21.5 * 60)
        sd = np.full(len(df), 45.0)
    return mu.astype(float), sd.astype(float)


def c_eval(params, S, mu, sd):
    j, _ = c_loss(params, S, mu, sd, return_T=True)
    return evaluate(S, c_pred(params, CT_GRID)[j])


concert = {}
try:
    cn = pd.read_csv(PROB / "out" / "concert_nights.csv", parse_dates=["date"])
    CK = cn[cn.set.isin(["KSPO", "잠실공연"])].reset_index(drop=True)   # 07 의 concert_pooled = K + J
    cy = CK.date.dt.year.values
    Sc = CK[SCOLS].values
    mu_c, sd_c = c_prior(CK)
    ctr, cte = cy <= 2024, cy == 2025
    cf = {}
    for name, mk in (("train_2023_24", ctr), ("test_2025_alone", cte), ("all_2023_25", np.ones_like(ctr))):
        cf[name] = c_fit(Sc[mk], mu_c[mk], sd_c[mk]).x
        cf[name + "_multistart"] = c_fit(Sc[mk], mu_c[mk], sd_c[mk], multistart=True).x
    cp = json.loads((PROB / "out" / "concert_profile.json").read_text(encoding="utf-8"))["concert_pooled"]["gamma"]
    tpl_c = peak_aligned_template(Sc[ctr])
    concert = {
        "set": "KSPO돔(올림픽공원 4역) + 잠실 공연(OA-15497) 합산, 07 의 concert_pooled 와 같은 밤, Gamma 꼴",
        "n_train_2023_24": int(ctr.sum()), "n_test_2025": int(cte.sum()),
        "n_test_by_set": CK[cte].set.value_counts().to_dict(),
        "params": {k: {**pdict(v), **{kk: vv for kk, vv in implied(v).items() if kk in ("peak15_share", "peak60_share")}}
                   for k, v in cf.items()},
        "concert_profile_json_gamma": {"params": cp["params"], "peak15_share": cp["peak15_share"],
                                       "peak15_boot_90ci": cp["peak15_boot_90ci"]},
        "test_2025": {
            "model_oos_train2324_Tprofiled": c_eval(cf["train_2023_24"], Sc[cte], mu_c[cte], sd_c[cte]),
            "model_oos_train2324_multistart_Tprofiled": c_eval(cf["train_2023_24_multistart"], Sc[cte], mu_c[cte], sd_c[cte]),
            "model_2025alone_Tprofiled": c_eval(cf["test_2025_alone"], Sc[cte], mu_c[cte], sd_c[cte]),
            "baseball_resultsjson_params_Tprofiled": c_eval(th_rj, Sc[cte], mu_c[cte], sd_c[cte]),
            "baseline_peak_aligned_mean_profile": evaluate(Sc[cte], place_template(tpl_c, Sc[cte])),
            "baseline_mean_profile_2324": evaluate(Sc[cte], np.repeat(Sc[ctr].mean(axis=0)[None, :], cte.sum(), axis=0)),
        },
    }
    print("concert", concert["n_train_2023_24"], concert["n_test_2025"], {k: np.round(v, 4) for k, v in cf.items()})
except Exception as e:
    concert = {"error": repr(e)}

# ====================================================================== 저장
runtime = time.perf_counter() - t_start


def js(o):
    if isinstance(o, dict):
        return {str(k): js(v) for k, v in o.items() if k != "mask"}
    if isinstance(o, (list, tuple)):
        return [js(v) for v in o]
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    return o


out = {
    "experiment": "exp5 퇴장(역 승차) 시각 모형 표본 외 검증",
    "method": ("01_calibrate.py 와 같은 밤 선택·목적함수. 2023~24 밤으로 (p_e,k,θ) 적합 → 2025 밤 평가. "
               "시험 밤마다 T 를 다시 프로파일(SSE + N(21:45,25분) 벌점)하므로 모양 적합 지표이며 종료 시각 예측이 아님. "
               "T=21:45 고정 결과는 밤별 정보 없이 예측한 값. 오차 단위 pp(퍼센트포인트), KS = 7개 구간 누적 비중 최대 차이."),
    "data": {"source": "research/impact/problem/out/calib_event_nights_jonghap.csv (01_calibrate.py 산출, OA-12921 + linger 감지)",
             "n_fit_nights_all": int(len(fs)), "n_train_2023_24": int(tr.sum()), "n_test_2025": int(te.sum()),
             "rebuild_from_raw_check": rebuild, "observed_mean_shares_by_year": by_year_obs,
             "simulator_D": "research/impact/problem/out/sim_baseline_D.npy (01 이 engine.hooks_h.traced_simulate 로 만든 표본)"},
    "test_2025": test, "insample_reference": insample, "loyo_oos": loyo,
    "T_profiled_by_year_resultsjson_params": T_profile_by_year,
    "max_hour_share_distribution_check_no_T_profiling": dist_check,
    "parameter_stability": stab, "cross_objective_per_night_x1000": cross_loss, "k_profile": k_profile,
    "concert": concert,
    "settings": {"N_BOOT": N_BOOT, "N_BOOT_ROBUST": N_BOOT_ROBUST, "T_GRID": [float(T_GRID[0]), float(T_GRID[-1]), 5.0], "MU_T": MU_T, "SD_T": SD_T,
                 "W_PRIOR": W_PRIOR, "peak_share_samples": 200000},
    "runtime_sec": round(runtime, 1),
    "engine_state": C.engine_state(),
}
p = OUTDIR / "exp5_departure_oos.json"
p.write_text(json.dumps(js(out), ensure_ascii=False, indent=1), encoding="utf-8")
print("saved", p, "runtime", round(runtime, 1), "s")

# 요약 출력
for k, v in test.items():
    print(f"{k:45s} MAE {v['mae_pp_overall']:.2f}pp  peakErr med {v['peak_share_err_pp_median']:+.1f} "
          f"|med| {v['peak_share_abs_err_pp_median']:.1f}  KS med {v['ks_median']:.3f} IQR {np.round(v['ks_iqr'], 3)}  hit {v['peak_hour_hit_rate']:.2f}")
for k, v in stab.items():
    if isinstance(v, dict) and "params" in v:
        print(k, {kk: round(vv, 4) for kk, vv in v["params"].items()}, "pk15", round(v["peak15_share"], 4),
              v.get("boot", {}).get("peak15_share_90ci"))
