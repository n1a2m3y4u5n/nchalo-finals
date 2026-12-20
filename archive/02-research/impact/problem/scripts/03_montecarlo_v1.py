"""과제 2: 채택률별 몬테카를로 용량–반응(불확실성 포함). 엔진 궤적(시뮬레이션) + 재보정 기준선(실측 맞춤) + 가정 분포.

한 번의 추첨(draw):
  1) 채택률 a 의 엔진 실행(engine_runs_ev-002.pkl, 시드 30개) 하나를 고른다 — 구매자 배정·동선·동승은 엔진 그대로.
  2) 불확실 모수를 뽑는다(라벨):
     - 순응률 c ~ Beta(12,4)(주 시나리오, 평균 0.75) | Beta(9,12)(고베 보정, 평균 0.43) | 1.0(엔진 가정)   [가정]
     - 서지 규모 S ~ 종합운동장(2) 감지 행사 밤의 늘어난 승차(≥2,000명) 재표집                            [실측 OA-12921]
     - 2호선 이용 관객 비율 u ~ U(0.35, 0.60) → 관객 N = S/u, 실제 구매자 B = a·N                          [가정]
     - 퇴장 분포 모수: 과제 1 부트스트랩 × 행사 유형 흔들림(θ ×U(0.75,1.25), p_early ×U(0.5,1.5))           [실측 맞춤 + 가정]
     - 종료 시각 흔들림 ΔT ~ U(−30, +60)분(21:00 기준, 막차·체류 창 계산용)                                  [가정]
     - 보행 속도 배수 v ~ U(0.85, 1.15)                                                                      [가정]
     - 역 처리용량 μ ~ U(11,520, 18,966)명/시(엔진 가정 ~ 실측 최대 처리량)                                [가정·실측 상한]
     - 골목 수용: 야간 업종 점포 × 25석 × 빈자리 비율 U(0.2, 0.5)                                            [가정]
     - 대기 유효 면적 A ~ U(1,000, 4,000)㎡                                                                   [가정]
  3) 기준선: 엔진에서 행사장 역으로 가던 에이전트는 재보정 분포 D_i 로 승차(공통 난수), 근처에 남던 4%는 엔진 그대로.
     N차로: 순응한 구매 일행은 엔진의 N차로 동선, 비순응·골목 정원 초과 일행은 기준선 동선.
  4) 지표: 행사장 역 15분 피크, 유체 대기(최대 줄·최대 대기·인·분), Fruin 밀도 초과 인·분, 역 접근 군중 피크,
     골목 방문 지니(엔진이 쓰는 골목 4곳)·확산 골목 비중, 동승 성사율(엔진 구조 + 순응 + 밀도 보정),
     ELI 관측 가능분(잠실새내·잠실 23~01시), 22:30 체류율, 택시 수요, 막차 위험, 정원 초과율.
"""
from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402

C.engine()
from engine import alley_score, geo  # noqa: E402

N_DRAWS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
rng = np.random.default_rng(1124)
R = pickle.load(open(C.OUT / "engine_runs_ev-002.pkl", "rb"))
meta = R["meta"]
runs_by_a: dict = {}
for r in R["runs"]:
    runs_by_a.setdefault(r["adoption"], []).append(r)
ADOPT = sorted(runs_by_a)
ST = meta["stations"]
VENUE = ST.index("종합운동장")
ELI_NB = [ST.index("잠실새내"), ST.index("잠실")]
ELI_EXT = ELI_NB + [ST.index("삼성")]            # OA-12921 로 볼 수 있는 확장(1~8호선)
ELI_EXT9 = ELI_EXT + [ST.index("봉은사")]       # 9호선 봉은사 포함(OA-12921 에는 없고 OA-22441 9호선 2·3단계 일별 시간대에 있음)
LAST_TRAIN = np.array(meta["station_last_train_min"], float)
codes_inv = {v: k for k, v in meta["alley_codes"].items()}
NCODE = len(codes_inv)
info = meta["alley_info"]
ANCHOR_CODES = [i for i in range(NCODE) if (info.get(codes_inv[i]) or {}).get("role") == "anchor"]
night_stores = np.array([float((info.get(codes_inv[i]) or {}).get("night_stores") or 50) for i in range(NCODE)])
scored = {str(a["code"]): a for a in alley_score.scored_alleys("jamsil")}
st_ll = [tuple(x) for x in meta["station_latlng"]]
alley_station = np.zeros(NCODE, int)
alley_walk = np.zeros(NCODE)
for i in range(NCODE):
    a = scored[codes_inv[i]]
    d = [geo.dist_km(a, s) for s in st_ll]
    j = int(np.argmin(d))
    alley_station[i] = j
    alley_walk[i] = geo.walk_minutes(a, st_ll[j])

cal = C.load_json("calibration.json")
BOOT = np.load(C.OUT / "calib_boot_params.npy")
SIM_D = np.load(C.OUT / "sim_baseline_D.npy")
ev_n = pd.read_csv(C.OUT / "calib_event_nights_jonghap.csv")
S_POOL = ev_n.total_pos.values[ev_n.total_pos.values >= 2000]
WALK_VENUE = 9.46            # 행사장→종합운동장역 도보(분), engine geo.walk_minutes
BG = 4.0                     # 배경 승차(명/분), 실측 무행사 밤 21시대
TMIN, TMAX = -90, 330
NT = TMAX - TMIN
SEATS = 25

# 엔진 매칭 곡선(구매자 에이전트 수 → 구매자 중 성사율), 밀도 보정용
curve = sorted((float(np.mean([r["nch"]["adopter"].sum() for r in v])),
                float(np.mean([r["nch"]["matched"][r["nch"]["adopter"]].mean() for r in v]))) for v in runs_by_a.values())
CB = np.log([x[0] for x in curve])
CM = np.array([x[1] for x in curve])


def match_at(B):
    return float(np.interp(np.log(max(B, 1.0)), CB, CM))


def gini(v):
    v = np.sort(np.clip(np.asarray(v, float), 0, None))
    n, s = len(v), v.sum()
    if n == 0 or s == 0:
        return 0.0
    return float(2 * np.sum((np.arange(1, n + 1)) * v) / (n * s) - (n + 1) / n)


def sample_D(n, p_e, k, th):
    u = rng.random(n)
    return np.where(u < p_e, rng.uniform(-60, 0, n), 5.0 + rng.gamma(k, th, n))


def hist(times, w):
    idx = np.floor(np.asarray(times) - TMIN).astype(int)
    m = (idx >= 0) & (idx < NT)
    return np.bincount(idx[m], weights=np.broadcast_to(w, idx.shape)[m] if np.ndim(w) else None,
                       minlength=NT) * (1.0 if np.ndim(w) else w)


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


SCEN = {"main": {"comp": ("beta", 12, 4), "D": "cal"},
        "kobe": {"comp": ("beta", 9, 12), "D": "cal"},
        "full": {"comp": ("fixed", 1.0), "D": "cal"},
        "simbase": {"comp": ("beta", 12, 4), "D": "sim"}}


def one_draw(run, scen):
    sc = SCEN[scen]
    base, nch = run["base"], run["nch"]
    n = len(base["exit"])
    # ---- 모수
    c = rng.beta(sc["comp"][1], sc["comp"][2]) if sc["comp"][0] == "beta" else sc["comp"][1]
    S = float(rng.choice(S_POOL))
    u = rng.uniform(0.35, 0.60)
    N_att = S / u
    a = run["adoption"]
    B_real = a * N_att
    pe, k, th = BOOT[rng.integers(len(BOOT))]
    th *= rng.uniform(0.75, 1.25)
    pe = min(0.4, pe * rng.uniform(0.5, 1.5))
    dT = rng.uniform(-30, 60)
    v = rng.uniform(0.85, 1.15)
    mu = rng.uniform(11520, 18966) / 60.0 - BG
    fseat = rng.uniform(0.2, 0.5)
    A = rng.uniform(1000, 4000)
    # ---- 기준선 동선
    venue_base = base["st"] == VENUE
    n_venue = int(venue_base.sum())
    scale = S / max(1, n_venue)
    D = sample_D(n, pe, k, th) if sc["D"] == "cal" else rng.choice(SIM_D, n)
    D = np.where(D > 5, 5 + (D - 5) * (0.5 + 0.5 / v), D)      # 보행 몫(약 절반)만 속도 배수 반영
    base_t = np.where(venue_base, D, base["st_t"])
    base_st = base["st"].copy()
    # ---- 순응(일행 단위)
    parties = nch["party"]
    npart = parties.max() + 1
    comp_p = rng.random(npart) < c
    adopter = nch["adopter"]
    comp = adopter & comp_p[parties]
    # 골목 정원: 순응 구매자를 첫 골목 도착 순으로 받아들이고 넘치면 기준선으로
    cap = night_stores * SEATS * fseat
    sa, scode, ss, se = nch["stay_agent"], nch["stay_code"], nch["stay_s"], nch["stay_e"]
    keep = comp[sa]
    sa, scode, ss, se = sa[keep], scode[keep], ss[keep], se[keep]
    occ = np.zeros((NCODE, NT))
    # 기준선 근처 체류(엔진 base 의 alley_stays)도 골목 점유에 넣는다
    b_sa, b_code, b_s, b_e = base["stay_agent"], base["stay_code"], base["stay_s"], base["stay_e"]
    for cc, s0, s1 in zip(b_code, b_s, b_e):
        i0, i1 = int(max(0, s0 - TMIN)), int(min(NT, s1 - TMIN))
        occ[cc, i0:i1] += scale
    rejected = np.zeros(n, bool)
    first = {}
    for ag, s0 in zip(sa, ss):
        first[ag] = min(first.get(ag, 1e9), s0)
    order = sorted(first, key=lambda x: first[x])
    stays_of: dict = {}
    for ag, cc, s0, s1 in zip(sa, scode, ss, se):
        stays_of.setdefault(ag, []).append((cc, s0, s1))
    for ag in order:
        st_ = stays_of[ag]
        ok = True
        for cc, s0, s1 in st_:
            i0, i1 = int(max(0, s0 - TMIN)), int(min(NT, s1 - TMIN))
            if i1 > i0 and occ[cc, i0:i1].max() + scale / u > cap[cc]:
                ok = False
                break
        if ok:
            for cc, s0, s1 in st_:
                i0, i1 = int(max(0, s0 - TMIN)), int(min(NT, s1 - TMIN))
                occ[cc, i0:i1] += scale / u
        else:
            rejected[ag] = True
    follow = comp & ~rejected
    # ---- 동승: 엔진 그룹 구조에서 순응한 다른 일행이 1팀 이상 남아야 성사
    grp = nch["group"]
    matched_eng = nch["matched"] & follow
    if matched_eng.any():
        g_ids = grp[matched_eng]
        # 그룹별 따르는 일행 수
        df = pd.DataFrame({"g": grp[follow & (grp >= 0)], "p": parties[follow & (grp >= 0)]}).drop_duplicates()
        gcount = df.groupby("g").size()
        ok_g = gcount[gcount >= 2].index.values
        matched = matched_eng & np.isin(grp, ok_g)
    else:
        matched = matched_eng
    lost = matched_eng & ~matched                     # 상대가 안 와서 깨진 동승 → 마지막 골목 근처 역
    # 마지막 골목·종료 시각
    last_code = np.full(n, -1)
    last_end = np.full(n, np.nan)
    for ag, cc, s1 in zip(nch["stay_agent"], nch["stay_code"], nch["stay_e"]):
        if np.isnan(last_end[ag]) or s1 > last_end[ag]:
            last_end[ag], last_code[ag] = s1, cc
    nch_t = base_t.copy()
    nch_st = base_st.copy()
    fl = follow & ~matched
    has_eng_st = fl & (nch["st"] >= 0)
    nch_t[has_eng_st] = nch["st_t"][has_eng_st] + (v - 1) * 0  # 엔진 시각(보행 포함)
    nch_st[has_eng_st] = nch["st"][has_eng_st]
    need = fl & (nch["st"] < 0) & (last_code >= 0)
    nch_t[need] = last_end[need] + alley_walk[last_code[need]] / v
    nch_st[need] = alley_station[last_code[need]]
    nch_t[follow & matched] = np.nan
    nch_st[follow & matched] = -1
    # ---- 역 도착 시계열(사람)
    out = {"scenario": scen, "adoption": a, "seed": run["seed"], "c": c, "S": S, "u": u, "B_real": B_real,
           "mu_per_h": (mu + BG) * 60, "area": A, "fseat": fseat, "dT": dT, "v": v, "pe": pe, "theta": th}
    res = {}
    mb = (base_st == VENUE) & np.isfinite(base_t)
    arr_b = hist(base_t[mb], scale)
    cs_ = np.concatenate([[0.0], np.cumsum(arr_b)])
    w0 = int(np.argmax(cs_[15:] - cs_[:-15])) + TMIN          # 기준선 피크 15분 창 시작(분)
    for w_name, tt, sst in (("base", base_t, base_st), ("nch", nch_t, nch_st)):
        m = (sst == VENUE) & np.isfinite(tt)
        arr = hist(tt[m], scale)
        inwin = (sst == VENUE) & (tt >= w0) & (tt < w0 + 15) & adopter
        buyer_in_peak = float(inwin.sum() / max(adopter.sum(), 1))
        Q, wmax = fluid(arr + BG, mu)
        walkers = np.convolve(arr, np.ones(int(round(WALK_VENUE / v))), mode="full")[:NT]
        plaza = np.zeros(NT)
        if w_name == "nch":
            pm_ = follow
            for e0, e1 in zip(nch["exit"][pm_], nch["plaza_end"][pm_]):
                i0, i1 = int(max(0, e0 - TMIN)), int(min(NT, e1 - TMIN))
                plaza[i0:i1] += scale
            base_only = ~follow & (base_st == VENUE)
        approach = walkers + Q + plaza
        res[w_name] = {"peak15": roll_max(arr, 15), "peak60": roll_max(arr, 60), "qmax": float(Q.max()),
                       "wmax": wmax, "qpm": float(Q.sum()), "approach_peak": float(approach.max()),
                       "pm_E": float(Q[Q > 3.6 * A].sum()), "pm_S": float(Q[Q > 5.0 * A].sum()),
                       "min_E": int((Q > 3.6 * A).sum()), "dens_peak": float(Q.max() / A),
                       "buyer_in_peak": buyer_in_peak}
        # 다른 역 15분 최대(사람)
        oth = {}
        for j in range(len(ST)):
            if j == VENUE:
                continue
            mm = (sst == j) & np.isfinite(tt)
            if mm.any():
                oth[ST[j]] = roll_max(hist(tt[mm], scale), 15)
        res[w_name]["other_peak15_max"] = max(oth.values()) if oth else 0.0
        res[w_name]["other_peak15_where"] = max(oth, key=oth.get) if oth else None
        # ELI 관측 가능분: 잠실새내·잠실 23~01시(시계) 승차
        lo, hi = 120 - dT, 240 - dT
        mm = np.isin(sst, ELI_NB) & (tt >= lo) & (tt < hi)
        res[w_name]["eli_nb"] = float(mm.sum() * scale)
        for nm, lst in (("eli_ext", ELI_EXT), ("eli_ext9", ELI_EXT9)):
            mm = np.isin(sst, lst) & (tt >= lo) & (tt < hi)
            res[w_name][nm] = float(mm.sum() * scale)
        # 22:30 체류(골목·광장에 남은 사람, 시계 22:30)
        t2230 = 90 - dT
        if w_name == "base":
            stay_mask = (b_s <= t2230) & (b_e > t2230)
            res[w_name]["linger_2230"] = float(stay_mask.sum() * scale)
        else:
            sm = (ss <= t2230) & (se > t2230) & follow[sa]
            bm = (b_s <= t2230) & (b_e > t2230) & ~follow[b_sa]
            res[w_name]["linger_2230"] = float((len(np.unique(sa[sm])) + bm.sum()) * scale)
    for kk in ("peak15", "peak60", "qmax", "wmax", "qpm", "approach_peak", "pm_E", "pm_S", "min_E", "dens_peak",
               "other_peak15_max", "eli_nb", "eli_ext", "eli_ext9", "linger_2230", "buyer_in_peak"):
        out[f"base_{kk}"] = res["base"][kk]
        out[f"nch_{kk}"] = res["nch"][kk]
    out["other_peak15_where"] = res["nch"]["other_peak15_where"]
    # 골목 방문(사용 골목 4곳): 기준선 = 엔진 base 근처 체류, N차로 = 비따름 기준선 + 따름 구매자
    vb = np.bincount(b_code, minlength=NCODE).astype(float)
    keep_b = ~follow[b_sa]
    vn = np.bincount(b_code[keep_b], minlength=NCODE).astype(float) + np.bincount(
        np.array([cc for ag, cc in zip(nch["stay_agent"], nch["stay_code"]) if follow[ag]], int), minlength=NCODE)
    out["base_gini"], out["nch_gini"] = gini(vb), gini(vn)
    disp = [i for i in range(NCODE) if i not in ANCHOR_CODES]
    out["base_disp_share"] = float(vb[disp].sum() / max(vb.sum(), 1))
    out["nch_disp_share"] = float(vn[disp].sum() / max(vn.sum(), 1))
    out["nch_alley_visits_persons"] = float(vn.sum() * scale)
    out["base_alley_visits_persons"] = float(vb.sum() * scale)
    n_ad = int(adopter.sum())
    out["n_adopter_agents"] = n_ad
    out["comp_share"] = float(comp.sum() / max(n_ad, 1))
    out["reject_share"] = float(rejected.sum() / max(comp.sum(), 1))
    out["follow_share_of_pop"] = float(follow.sum() / n)
    out["match_eng_adopters"] = float(nch["matched"][adopter].mean()) if n_ad else 0.0
    out["match_follow_engine_density"] = float(matched.sum() / max(follow.sum(), 1))
    out["match_lost_share"] = float(lost.sum() / max((nch["matched"] & follow).sum(), 1))
    dens_adj = match_at(B_real) / max(match_at(n_ad), 1e-6)
    out["match_follow_real_density"] = float(min(0.95, out["match_follow_engine_density"] * dens_adj))
    out["B_eng"] = n_ad
    # 택시 수요(성사 인원 ÷ 평균 그룹 인원 약 3.5명), 15분 최대 출발 대수
    out["taxi_persons"] = float(matched.sum() * scale)
    # 막차 위험: 따름·미성사 구매자 중 승차 시각이 그 역 막차 이후
    lt = LAST_TRAIN[np.clip(nch_st, 0, None)]          # 엔진 시계(행사 종료 21:00, 토요일 시간표)
    late = np.isfinite(nch_t) & (nch_st >= 0) & (nch_t > lt)
    planned_nomatch = fl & ~lost
    out["lasttrain_risk_planned_share"] = float((late & planned_nomatch).sum() / max(planned_nomatch.sum(), 1))
    out["lasttrain_risk_lostmatch_share"] = float((late & lost).sum() / max(lost.sum(), 1))
    out["lost_match_persons"] = float(lost.sum() * scale)
    out["lasttrain_risk_persons"] = float((late & fl).sum() * scale)
    return out


rows = []
t0 = time.perf_counter()
for scen in ("main", "kobe", "full", "simbase"):
    nd = N_DRAWS if scen == "main" else max(100, N_DRAWS // 2)
    for a in ADOPT:
        rs = runs_by_a[a]
        for d in range(nd):
            rows.append(one_draw(rs[rng.integers(len(rs))], scen))
    print(scen, "done", f"{time.perf_counter() - t0:.0f}s", flush=True)
df = pd.DataFrame(rows)
for kk in ("peak15", "peak60", "qmax", "wmax", "qpm", "approach_peak", "pm_E", "pm_S", "other_peak15_max",
           "linger_2230"):
    df[f"red_{kk}"] = np.where(df[f"base_{kk}"] > 0, 1 - df[f"nch_{kk}"] / df[f"base_{kk}"], np.nan)
df["d_gini"] = df.nch_gini - df.base_gini
df["d_eli_pp"] = 100 * (df.nch_eli_nb - df.base_eli_nb) / df.S
df["d_eli_ext_pp"] = 100 * (df.nch_eli_ext - df.base_eli_ext) / df.S
df["d_eli_ext9_pp"] = 100 * (df.nch_eli_ext9 - df.base_eli_ext9) / df.S
df.to_parquet(C.OUT / "mc_draws.parquet") if False else df.to_csv(C.OUT / "mc_draws.csv.gz", index=False,
                                                                       compression="gzip")
print("saved mc_draws", df.shape, f"{time.perf_counter() - t0:.0f}s")
