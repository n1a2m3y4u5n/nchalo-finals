"""과제 3 이론 점검: 동승 성사율의 공유가능성(shareability) 모형 — 시뮬레이터와 독립.

구조(이론): Santi et al.(2014, PNAS)의 공유가능성 네트워크처럼, 두 귀가 수요가 '같이 탈 수 있는가'를 쌍 단위로 판정해
그래프를 만들고, 성사율 = 그래프에서 짝을 찾는 비율로 본다. 쌍 판정 규칙은 엔진(grouping)과 같은 규칙을 쓰되
그룹 편성 알고리즘은 쓰지 않는다(방위 ±35°, 가까운 쪽 거리 ≤ 먼 쪽×1.05+0.5km, 우회율 ≤ 1.35, 일행마다 단독 대비
20% 이상 절감, 중형 = 같은 성별 ≤4명, 대형 = 성별 아는 혼성 ≤6명). 구매자 분포 = 생활이동(OA-22657 가공, od_demand).

예측 두 가지:
  (a) 포아송·이질성 근사: 일행 i 의 기대 호환 상대 수 λ_i = (U_B − 1)·q_i·P_st, P(i 성사) = 1 − exp(−λ_i)
      (q_i = 무작위 상대가 호환일 확률, P_st = 같은 장소·시간창에 있을 확률, U_B = 구매자 B 명의 일행 수)
  (b) 그래프 최대 짝짓기(networkx): U_B 개 일행을 뽑아 호환 그래프의 최대 매칭 비율(쌍만, 3~4인 묶음은 무시 → 하한 쪽)
GFBR 은 구매 시점에 전체 구매자 B 명 안에서 묶고 마지막 골목·종료 시각을 맞추므로 P_st = 1.
실시간·사후 매칭은 끝난 장소·시각이 흩어져 P_st ≪ 1 (엔진 실행 결과의 종료 골목·종료 시각 분포로 추정).
"""
from __future__ import annotations

import pickle
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import common as C  # noqa: E402

C.style()
C.engine()
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
from engine import alley_score, data, geo, grouping, router  # noqa: E402

rng = np.random.default_rng(7)
ev = data.event("ev-002")
T_END = geo.parse_iso(ev["end"])
DEPART = geo.iso(T_END.replace(hour=23, minute=0))
scored = {str(a["code"]): a for a in alley_score.scored_alleys("jamsil")}

# 종료 골목 중심 = 엔진 ev-002 패키지의 확산 골목(엔진 실행 결과에서 가장 많이 쓰인 3곳)
runs = pickle.load(open(C.OUT / "engine_runs_ev-002.pkl", "rb"))
meta = runs["meta"]
inv_codes = {v: k for k, v in meta["alley_codes"].items()}
cnt = {}
runs["runs"] = [r for r in runs["runs"] if r.get("compliance", 1.0) == 1.0]   # v2: 순응 1 실행만(밀도 곡선)
for r in runs["runs"]:
    if r["adoption"] != 0.10:
        continue
    n = r["nch"]
    for c in n["stay_code"][np.isin(n["stay_agent"], np.nonzero(n["adopter"])[0])]:
        cnt[inv_codes[int(c)]] = cnt.get(inv_codes[int(c)], 0) + 1
top = sorted(cnt, key=lambda c: -cnt[c])[:3]
origin = (float(np.mean([scored[c]["lat"] for c in top])), float(np.mean([scored[c]["lng"] for c in top])))
print("end alleys", [(c, scored[c]["name"], cnt[c]) for c in top], origin)

buyers = router.synth_buyers("jamsil", 6000, 11, (T_END, T_END + timedelta(hours=3)), prefix="s")
parties: dict = {}
for b in buyers:
    parties.setdefault(b["party_id"], []).append(b)
win = (T_END, T_END + timedelta(hours=3))
units = [grouping._Unit(m, origin, win) for m in parties.values()]
U = len(units)
mean_size = np.mean([u.size for u in units])
print("units", U, "mean party size", mean_size)


def pair_ok(a, b) -> tuple[bool, str]:
    if geo.ang_diff(a.bearing, b.bearing) > grouping.ANGLE_WINDOW:
        return False, "방향"
    far, near = (a, b) if a.dist >= b.dist else (b, a)
    if near.dist > far.dist * 1.05 + 0.5:
        return False, "방향"
    same = (a.genders == b.genders) and len(a.genders) == 1 and "U" not in a.genders
    if same and a.size + b.size <= grouping.CAP_MID:
        ev_ = grouping.evaluate([far, near], origin, DEPART, "중형")
        return (ev_["ok"], "요금·우회" if not ev_["ok"] else "")
    if "U" in a.genders or "U" in b.genders or a.size + b.size > grouping.CAP_LARGE:
        return False, "성별"
    ev_ = grouping.evaluate([far, near], origin, DEPART, "대형")
    return (ev_["ok"], "대형 요금·우회" if not ev_["ok"] else "")


# q_i: 일행 i 와 무작위 상대가 호환일 확률
N_FOCAL, N_PART = 700, 500
focal = rng.choice(U, N_FOCAL, replace=False)
q = np.zeros(N_FOCAL)
fail = {}
for ii, i in enumerate(focal):
    js = rng.choice(U, N_PART + 1, replace=False)
    js = [j for j in js if j != i][:N_PART]
    ok = 0
    for j in js:
        r, why = pair_ok(units[i], units[j])
        ok += r
        if not r:
            fail[why] = fail.get(why, 0) + 1
    q[ii] = ok / len(js)
w_size = np.array([units[i].size for i in focal], float)
print("q mean", q.mean(), "share q=0", (q == 0).mean(), "fail reasons", fail)

# P_st: 실시간(종료 골목 같음 & 끝난 시각 ±10분) — 엔진 GFBR 실행의 종료 골목·시각 분포를 '조율하지 않았다면'으로 근사
pst = {}
for a_ in (0.05, 0.10, 0.30):
    vals = []
    for r in runs["runs"]:
        if r["adoption"] != a_:
            continue
        n = r["nch"]
        ad = np.nonzero(n["adopter"])[0]
        last = {}
        for ag, c, e in zip(n["stay_agent"], n["stay_code"], n["stay_e"]):
            if n["adopter"][ag]:
                if ag not in last or e > last[ag][1]:
                    last[ag] = (int(c), float(e))
        L = np.array([last[a] for a in ad if a in last])
        if len(L) < 10:
            continue
        # 조율 없음: 종료 골목은 그대로, 종료 시각은 같은 골목 안에서 섞고 ±U(−20,20)분 흔들기(스태거 해제)
        codes, ends = L[:, 0], L[:, 1] + rng.uniform(-20, 20, len(L))
        same = codes[:, None] == codes[None, :]
        close = np.abs(ends[:, None] - ends[None, :]) <= 10
        m = same & close
        np.fill_diagonal(m, False)
        vals.append(m.sum() / (len(L) * (len(L) - 1)))
    pst[a_] = float(np.mean(vals)) if vals else None
P_ST_RT = float(np.mean([v for v in pst.values() if v]))
print("P_st realtime", pst, P_ST_RT)


def poisson_curve(Bs, pst_):
    out = []
    for B in Bs:
        UB = B / mean_size
        lam = np.maximum(UB - 1, 0) * q * pst_
        out.append(float(np.sum(w_size * (1 - np.exp(-lam))) / w_size.sum()))
    return np.array(out)


def matching_curve(Bs, pst_, reps=6):
    """U_B 개 일행 표본의 호환 그래프 최대 매칭(사람 가중). P_st<1 이면 간선을 P_st 확률로 남김."""
    res = []
    for B in Bs:
        UB = max(2, int(round(B / mean_size)))
        vals = []
        for _ in range(reps):
            idx = rng.choice(U, UB, replace=False)
            G = nx.Graph()
            G.add_nodes_from(range(UB))
            for a in range(UB):
                for b in range(a + 1, UB):
                    ua, ub = units[idx[a]], units[idx[b]]
                    if geo.ang_diff(ua.bearing, ub.bearing) > grouping.ANGLE_WINDOW:
                        continue
                    if pst_ < 1 and rng.random() > pst_:
                        continue
                    if pair_ok(ua, ub)[0]:
                        G.add_edge(a, b)
            M = nx.max_weight_matching(G, maxcardinality=True)
            matched = {x for e in M for x in e}
            sizes = np.array([units[i].size for i in idx], float)
            vals.append(float(sizes[list(matched)].sum() / sizes.sum()) if matched else 0.0)
        res.append((float(np.mean(vals)), float(np.std(vals))))
    return np.array(res)


Bs = np.array([25, 50, 110, 150, 220, 330, 550, 800, 1100, 1500])
gfbr_pois = poisson_curve(Bs, 1.0)
rt_pois = poisson_curve(Bs, P_ST_RT)
Bs_m = np.array([25, 50, 110, 220, 330, 550])
gfbr_mm = matching_curve(Bs_m, 1.0)
rt_mm = matching_curve(Bs_m, P_ST_RT, reps=4)
ceiling = float(np.sum(w_size * (q > 0)) / w_size.sum())

# 엔진 곡선(시뮬레이션): 구매자 B(에이전트) 대비 동승 성사(구매자 중)
eng = {}
for r in runs["runs"]:
    n = r["nch"]
    fo = n["follower"] if "follower" in n else n["adopter"]
    B = int(fo.sum())
    eng.setdefault(r["adoption"], []).append((B, float(n["matched"][fo].mean()) if B else 0))
eng_pts = {a: (float(np.mean([x[0] for x in v])), float(np.mean([x[1] for x in v])),
               float(np.percentile([x[1] for x in v], 5)), float(np.percentile([x[1] for x in v], 95)))
           for a, v in sorted(eng.items())}
print("engine", eng_pts)

# 유효 밀도(기대 호환 상대 수)로 한 줄에 놓기
def eff_density(B, pst_):
    return float((B / mean_size - 1) * q.mean() * pst_)


bench = C.json.load(open(C.APP / "data/scores/gfbr_benchmark.json", encoding="utf-8"))
bsum = bench["summary"]
bench_pts = {"built_at": bench["built_at"], "B_mean": float(np.mean([s["n_adopters"] for s in bench["per_seed"]])),
             "gfbr": bsum["gfbr"]["match_rate_requesters"]["mean"],
             "posthoc": bsum["independent_posthoc"]["match_rate_requesters"]["mean"],
             "realtime": bsum["realtime_pooling"]["match_rate_requesters"]["mean"]}

out = {"origin_end_alleys": [{"code": c, "name": scored[c]["name"]} for c in top], "mean_party_size": float(mean_size),
       "q_mean": float(q.mean()), "q_quantiles": np.percentile(q, [10, 25, 50, 75, 90]).tolist(),
       "share_unmatchable_q0": float((q == 0).mean()), "ceiling_person_share_q_gt_0": ceiling,
       "pair_fail_reasons": fail, "P_st_realtime": P_ST_RT, "P_st_by_adoption": pst,
       "B": Bs.tolist(), "gfbr_poisson": gfbr_pois.tolist(), "realtime_poisson": rt_pois.tolist(),
       "B_matching": Bs_m.tolist(), "gfbr_max_matching": gfbr_mm.tolist(), "realtime_max_matching": rt_mm.tolist(),
       "engine_points": eng_pts, "bench_cached_pre_change": bench_pts,
       "eff_density_gfbr": {int(B): eff_density(B, 1.0) for B in Bs},
       "eff_density_realtime": {int(B): eff_density(B, P_ST_RT) for B in Bs},
       "density_multiplier_gfbr_vs_realtime": 1.0 / P_ST_RT,
       "label": "이론(공유가능성 그래프·포아송 근사, 쌍 판정 규칙은 엔진과 같음) / 엔진 곡선은 시뮬레이션"}
C.dump(out, "theory_shareability.json")

fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
ax = axes[0]
ax.plot(Bs, 100 * gfbr_pois, "-", color=C.BLUE, label="이론: GFBR(P_st=1) 포아송·이질성")
ax.errorbar(Bs_m, 100 * gfbr_mm[:, 0], yerr=100 * gfbr_mm[:, 1], fmt="s", color=C.BLUE, ms=4,
            label="이론: GFBR 최대 매칭(쌍만)")
ax.plot(Bs, 100 * rt_pois, "-", color=C.ORANGE, label=f"이론: 실시간(P_st={P_ST_RT:.3f}) 포아송")
ax.errorbar(Bs_m, 100 * rt_mm[:, 0], yerr=100 * rt_mm[:, 1], fmt="s", color=C.ORANGE, ms=4,
            label="이론: 실시간 최대 매칭")
ex = np.array([[v[0], v[1], v[2], v[3]] for v in eng_pts.values()])
ax.errorbar(ex[:, 0], 100 * ex[:, 1], yerr=[100 * (ex[:, 1] - ex[:, 2]), 100 * (ex[:, 3] - ex[:, 1])], fmt="o",
            color=C.TEXT, ms=5, label="엔진(GFBR, 시뮬레이션, 시드 30개 5~95%)")
ax.axhline(100 * ceiling, color=C.MUTED, ls=":", lw=1)
ax.text(Bs[-1], 100 * ceiling + 1, f"천장 {ceiling:.0%}(호환 상대 0인 일행 제외)", ha="right", fontsize=8, color=C.TEXT2)
ax.axhline(20.8, color=C.RED, ls=":", lw=1)
ax.text(30, 22, "나가오카 실시간 실증 20.8%", fontsize=8, color=C.RED)
ax.set_xscale("log")
ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["FuncFormatter"]).FuncFormatter(lambda v, _: f"{v:g}"))
ax.set_xlabel("행사 1회 구매자 수 B (명)")
ax.set_ylabel("동승 성사율(구매자 중, %)")
ax.set_title("A. 구매자 수 대비 동승 성사율")
ax.legend(fontsize=7, loc="lower right")
ax = axes[1]
from matplotlib.ticker import FuncFormatter  # noqa: E402
x = np.logspace(-1.3, 2.2, 200)
qbar = q.mean()
univ = [float(np.sum(w_size * (1 - np.exp(-L * q / qbar))) / w_size.sum()) for L in x]
ax.plot(x, 100 * np.array(univ), color=C.GRAY_MARK, lw=4, label="공통 곡선: 이질성 포아송 P(L)")
ax.plot([eff_density(B, 1.0) for B in Bs], 100 * gfbr_pois, "o", color=C.BLUE, ms=5, label="GFBR (B = 25~1,500)")
ax.plot([eff_density(B, P_ST_RT) for B in Bs], 100 * rt_pois, "o", color=C.ORANGE, ms=5, label="실시간 (같은 B)")
for B in (110, 330):
    ax.annotate("", xy=(eff_density(B, 1.0), 100 * poisson_curve([B], 1.0)[0]),
                xytext=(eff_density(B, P_ST_RT), 100 * poisson_curve([B], P_ST_RT)[0]),
                arrowprops=dict(arrowstyle="->", color=C.TEXT2, lw=1))
    ax.text(eff_density(B, P_ST_RT), 100 * poisson_curve([B], P_ST_RT)[0] - 7, f"B={B}", fontsize=8, color=C.TEXT2)
ax.set_xscale("log")
ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
ax.set_xlabel("유효 밀도 L = (일행 수 - 1) × q × P_st  (기대 호환 상대 수)")
ax.set_ylabel("성사율(%)")
ax.set_title(f"B. 같은 곡선, 다른 위치: GFBR 은 유효 밀도를 {1 / P_ST_RT:.0f}배로")
ax.legend(fontsize=8, loc="lower right")
fig.suptitle("과제 3. 공유가능성(shareability) 이론 vs 엔진 동승 성사율", fontsize=12)
C.save(fig, "fig04_shareability.png")
print({k: v for k, v in out.items() if k not in ("engine_points",)})
