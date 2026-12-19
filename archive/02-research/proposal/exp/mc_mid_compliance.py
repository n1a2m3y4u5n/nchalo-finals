# 준수율 중앙 시나리오(Beta(9,6), 평균 0.60) 추가 실행. 원본: research/impact/problem/scripts/03_montecarlo.py
"""과제 2 (v2, 엔진 23ee441): 채택률·순응별 몬테카를로 용량–반응.

v1(03_montecarlo_v1.py)과 달라진 점: 엔진이 이제 순응(일행 단위), 골목 좌석 정원 + 재배정, 막차 가드레일(homeplan),
동승 미성사 구매자의 행사장 역 줄 회피, 송파구 안 골목(same_gu), 행사 종류별 퇴장 분포를 직접 한다.
그래서 래퍼는 (1) 순응 c 를 엔진 격자(0.3·0.43·0.6·0.75·0.9·1.0)에서 Beta 로 뽑아 가장 가까운 실행을 쓰고,
(2) 골목 정원·동승 깨짐·막차는 엔진 결과를 그대로 쓰며, (3) 행사장 역 기준선 개찰 시각만 부트스트랩 모수로 다시 뽑아
퇴장 분포·서지 규모·처리용량의 불확실성을 넣는다(공통 난수: 따르지 않는 사람은 기준선과 같은 시각).

한 번의 추첨:
  - 행사 종류 kind ∈ {concert, baseball}: 퇴장 분포 = §8 공연 부트스트랩 / §1 프로야구 부트스트랩 × 흔들림   [실측 맞춤]
  - 서지 S: 공연 = concert_nights.csv(KSPO·잠실 공연), 프로야구 = 종합운동장 감지 밤(S ≥ 2,000)            [실측]
  - 순응 c: Beta(12,4)(주) | Beta(9,12)(고베) | 1(완전) → 엔진 격자 중 가장 가까운 값의 실행                   [가정]
  - 처리용량 μ ~ U(13,175, 20,000)명/시 (실측 99% 분위 처리량 ~ 엔진 최종값)                                 [실측·가정]
  - u ~ U(0.35, 0.60), ΔT ~ U(−30, 60), 보행 배수 U(0.85, 1.15), 대기 면적 U(1,000, 4,000)㎡                    [가정]
"""
from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "impact" / "problem" / "scripts"))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402

N_DRAWS = int(sys.argv[1]) if len(sys.argv) > 1 else 600
rng = np.random.default_rng(1125)
R = pickle.load(open(C.OUT / "engine_runs_ev-002.pkl", "rb"))
meta = R["meta"]
runs_by: dict = {}
for r in R["runs"]:
    runs_by.setdefault((r["adoption"], r["compliance"]), []).append(r)
ADOPT = sorted({k[0] for k in runs_by})
CGRID = np.array(sorted({k[1] for k in runs_by}))
ST = meta["stations"]
VENUE = ST.index("종합운동장")
ELI_NB = [ST.index(s) for s in ("잠실새내", "잠실")]
ELI_V1 = ELI_NB + [ST.index(s) for s in ("삼성", "봉은사")]
ELI_V2_NAMES = ("잠실새내", "잠실", "잠실나루", "석촌", "석촌고분", "삼전", "송파", "송파나루")
ELI_V2 = [ST.index(s) for s in ELI_V2_NAMES if s in ST]
# v3: K2 의 eli_dest(linger.json) 와 같은 역 — 엔진 귀가 계획 역: 삼전(9)·석촌고분(9)·석촌(8·9)·송파(8)·송파나루(9)
DEST_NAMES = ("삼전", "석촌고분", "석촌", "송파", "송파나루")
ELI_DEST = [ST.index(s) for s in DEST_NAMES if s in ST]
LOAD_STATIONS = ("석촌고분", "삼전", "석촌", "송파", "송파나루")
codes_inv = {v: k for k, v in meta["alley_codes"].items()}
NCODE = len(codes_inv)
info = meta["alley_info"]
ANCHOR = [i for i in range(NCODE) if (info.get(codes_inv[i]) or {}).get("role") == "anchor"]

BOOT_B = np.load(C.OUT / "calib_boot_params.npy")
BOOT_C = np.load(C.OUT / "concert_boot_params_gamma.npy")
evb = pd.read_csv(C.OUT / "calib_event_nights_jonghap.csv")
S_BASE = evb.total_pos.values[evb.total_pos.values >= 2000]
evc = pd.read_csv(C.OUT / "concert_nights.csv")
S_CONC = evc.loc[evc["set"].isin(["KSPO", "잠실공연"]), "S"].values
WALK_VENUE = 9.46
BG = 4.0
TMIN, TMAX = -90, 330
NT = TMAX - TMIN

# 엔진 매칭 곡선(c=1): 구매자 에이전트 수 → 구매자 중 성사율
curve = []
for a in ADOPT:
    rs = runs_by.get((a, 1.0), [])
    if rs:
        curve.append((np.mean([r["nch"]["follower"].sum() for r in rs]),
                      np.mean([r["nch"]["matched"][r["nch"]["follower"]].mean() for r in rs])))
curve.sort()
CB, CM = np.log([x[0] for x in curve]), np.array([x[1] for x in curve])


def match_at(B):
    return float(np.interp(np.log(max(B, 1.0)), CB, CM))


def gini(v):
    v = np.sort(np.clip(np.asarray(v, float), 0, None))
    n, s = len(v), v.sum()
    if n == 0 or s == 0:
        return 0.0
    return float(2 * np.sum((np.arange(1, n + 1)) * v) / (n * s) - (n + 1) / n)


def sample_D(n, pe, k, th):
    u = rng.random(n)
    return np.where(u < pe, rng.uniform(-60, 0, n), 5.0 + rng.gamma(k, th, n))


def hist(times, w):
    idx = np.floor(np.asarray(times) - TMIN).astype(int)
    m = (idx >= 0) & (idx < NT)
    return np.bincount(idx[m], minlength=NT) * w


def fluid(arr, mu):
    Q = np.empty_like(arr)
    served = np.empty_like(arr)
    q = 0.0
    for i in range(len(arr)):
        x = q + arr[i]
        s = x if x < mu else mu
        q = x - s
        Q[i] = q
        served[i] = s
    ca, cs = np.cumsum(arr), np.cumsum(served)
    j = np.searchsorted(cs - 1e-6, ca, side="left")
    waits = np.where(arr > 1e-6, j - np.arange(len(arr)), 0)
    return Q, float(waits.max())


def roll_max(x, w):
    c = np.concatenate([[0.0], np.cumsum(x)])
    return float((c[w:] - c[:-w]).max())


SCEN = {"mid_concert": (("beta", 9, 6), "concert"), "mid_baseball": (("beta", 9, 6), "baseball"),
        "main_baseball": (("beta", 12, 4), "baseball"), "kobe_baseball": (("beta", 9, 12), "baseball")}


def one_draw(a, scen):
    comp, kind = SCEN[scen]
    c = rng.beta(comp[1], comp[2]) if comp[0] == "beta" else comp[1]
    cg = float(CGRID[np.argmin(np.abs(CGRID - c))])
    rs = runs_by[(a, cg)]
    run = rs[rng.integers(len(rs))]
    base, nch = run["base"], run["nch"]
    n = len(base["exit"])
    if kind == "baseball":
        S = float(rng.choice(S_BASE))
        pe, k, th = BOOT_B[rng.integers(len(BOOT_B))]
    else:
        S = float(rng.choice(S_CONC)) if kind == "concert" else float(rng.choice(S_CONC))
        pe, k, th = BOOT_C[rng.integers(len(BOOT_C))]
    th *= rng.uniform(0.85, 1.15)
    pe = min(0.4, pe * rng.uniform(0.7, 1.3))
    u = rng.uniform(0.35, 0.60)
    dT = rng.uniform(-30, 60)
    v = rng.uniform(0.85, 1.15)
    mu = rng.uniform(13175, 20000) / 60.0 - BG
    A = rng.uniform(1000, 4000)
    venue_base = base["st"] == VENUE
    scale = S / max(1, int(venue_base.sum()))
    if kind == "engine":
        base_t = base["st_t"].copy()
    else:
        D = sample_D(n, pe, k, th)
        D = np.where(D > 5, 5 + (D - 5) * (0.5 + 0.5 / v), D)
        base_t = np.where(venue_base, D, base["st_t"])
    base_st = base["st"].copy()
    fol = nch["follower"]
    buyers = nch["adopter"]
    nch_t = base_t.copy()
    nch_st = base_st.copy()
    nch_t[fol] = nch["st_t"][fol]
    nch_st[fol] = nch["st"][fol]
    taxi = fol & nch["matched"]
    nch_t[taxi] = np.nan
    nch_st[taxi] = -1
    out = {"scenario": scen, "kind": kind, "adoption": a, "c_draw": c, "c_grid": cg, "seed": run["seed"], "S": S,
           "u": u, "B_real": a * S / u, "mu_per_h": (mu + BG) * 60, "area": A, "dT": dT, "pe": pe, "theta": th, "k": k}
    mb = (base_st == VENUE) & np.isfinite(base_t)
    arr_b = hist(base_t[mb], scale)
    cs_ = np.concatenate([[0.0], np.cumsum(arr_b)])
    w0 = int(np.argmax(cs_[15:] - cs_[:-15])) + TMIN
    for w_name, tt, sst in (("base", base_t, base_st), ("nch", nch_t, nch_st)):
        m = (sst == VENUE) & np.isfinite(tt)
        arr = hist(tt[m], scale)
        Q, wmax = fluid(arr + BG, mu)
        walkers = np.convolve(arr, np.ones(int(round(WALK_VENUE / v))), mode="full")[:NT]
        plaza = np.zeros(NT)
        if w_name == "nch":
            for e0, e1 in zip(nch["exit"][fol], nch["plaza_end"][fol]):
                i0, i1 = int(max(0, e0 - TMIN)), int(min(NT, e1 - TMIN))
                plaza[i0:i1] += scale
        inwin = (sst == VENUE) & (tt >= w0) & (tt < w0 + 15) & buyers
        oth = {}
        for j in range(len(ST)):
            if j == VENUE:
                continue
            mm = (sst == j) & np.isfinite(tt)
            if mm.any():
                oth[ST[j]] = roll_max(hist(tt[mm], scale), 15)
        lo, hi = 120 - dT, 240 - dT
        r_ = {"peak15": roll_max(arr, 15), "peak60": roll_max(arr, 60), "total": float(arr.sum()),
              "qmax": float(Q.max()), "wmax": wmax, "qpm": float(Q.sum()),
              "approach_peak": float((walkers + Q + plaza).max()),
              "pm_E": float(Q[Q > 3.6 * A].sum()), "pm_S": float(Q[Q > 5.0 * A].sum()),
              "buyer_in_peak": float(inwin.sum() / max(buyers.sum(), 1)),
              "other_peak15_max": max(oth.values()) if oth else 0.0,
              "other_peak15_where": max(oth, key=oth.get) if oth else None}
        for stn in LOAD_STATIONS:                     # 확산 역 승차 15분 최대(사람, 2호선 이용 관객 기준)와 그 시각
            if stn in ST:
                mm = (sst == ST.index(stn)) & np.isfinite(tt)
                h_ = hist(tt[mm], scale)
                c_ = np.concatenate([[0.0], np.cumsum(h_)])
                r_[f"pk15_{stn}"] = float((c_[15:] - c_[:-15]).max()) if mm.any() else 0.0
                r_[f"pk15t_{stn}"] = float(np.argmax(c_[15:] - c_[:-15]) + TMIN + dT) if mm.any() else np.nan
        for nm, lst in (("eli_nb", ELI_NB), ("eli_v1", ELI_V1), ("eli_v2", ELI_V2), ("eli_dest", ELI_DEST)):
            mm = np.isin(sst, lst) & (tt >= lo) & (tt < hi)
            r_[nm] = float(mm.sum() * scale)
        for kk, vv in r_.items():
            out[f"{w_name}_{kk}"] = vv
    # 골목(엔진 사용 골목 전체)
    b_code = base["stay_code"]
    vb = np.bincount(b_code, minlength=NCODE).astype(float)
    keep_b = ~fol[base["stay_agent"]]
    fol_st = fol[nch["stay_agent"]]
    vn = np.bincount(b_code[keep_b], minlength=NCODE).astype(float) + np.bincount(nch["stay_code"][fol_st],
                                                                                   minlength=NCODE)
    out["base_gini"], out["nch_gini"] = gini(vb), gini(vn)
    disp = [i for i in range(NCODE) if i not in ANCHOR]
    out["nch_disp_share"] = float(vn[disp].sum() / max(vn.sum(), 1))
    n_b = int(buyers.sum())
    n_f = int(fol.sum())
    out["n_buyer_agents"], out["n_follower_agents"] = n_b, n_f
    out["follow_share_of_pop"] = n_f / n
    out["comp_realized"] = n_f / max(n_b + int(nch["turned"].sum()), 1)
    out["turned_share"] = float(run["nch_metrics"].get("turned_away_share") or 0.0)
    out["match_follow_engine"] = float(nch["matched"][fol].mean()) if n_f else 0.0
    out["lost_share"] = float(nch["lost"][fol].sum() / max((nch["lost"] | nch["matched"])[fol].sum(), 1))
    dens = match_at(a * S / u * (n_f / max(n_b, 1))) / max(match_at(n_f), 1e-6)
    out["match_follow_real"] = float(min(0.95, out["match_follow_engine"] * dens))
    sub = fol & ~nch["matched"] & (nch["st"] >= 0)
    out["lasttrain_after_share"] = float(nch["after_lt"][sub].mean()) if sub.any() else 0.0
    out["retimed_share"] = float(nch["retimed"][fol].mean()) if n_f else 0.0
    out["avoided_share"] = float(nch["avoided"][sub].mean()) if sub.any() else 0.0
    out["taxi_persons_all_modes"] = float(taxi.sum() * scale / u)
    return out


rows = []
t0 = time.perf_counter()
for scen in SCEN:
    nd = N_DRAWS
    for a in ADOPT:
        for _ in range(nd):
            rows.append(one_draw(a, scen))
    print(scen, "done", f"{time.perf_counter() - t0:.0f}s", flush=True)
df = pd.DataFrame(rows)
for kk in ("peak15", "peak60", "total", "qmax", "wmax", "qpm", "approach_peak", "pm_E", "pm_S", "other_peak15_max"):
    df[f"red_{kk}"] = np.where(df[f"base_{kk}"] > 0, 1 - df[f"nch_{kk}"] / df[f"base_{kk}"], np.nan)
df["d_gini"] = df.nch_gini - df.base_gini
for nm in ("eli_nb", "eli_v1", "eli_v2", "eli_dest"):
    df[f"d_{nm}_pp"] = 100 * (df[f"nch_{nm}"] - df[f"base_{nm}"]) / df.S
OUTF = Path(__file__).resolve().parent / "out" / "mc_mid_draws.csv.gz"; OUTF.parent.mkdir(exist_ok=True)
df.to_csv(OUTF, index=False, compression="gzip")
summ = df.groupby(["scenario", "adoption"])[["red_peak15", "red_qmax"]].median().reset_index() if "scenario" in df.columns else None
print(summ.to_string() if summ is not None else df.columns.tolist()[:20])
print("saved mc_draws", df.shape, f"{time.perf_counter() - t0:.0f}s")
