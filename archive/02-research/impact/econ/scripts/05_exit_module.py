"""E1-05. 주최 계약형 '구역별 퇴장 + 골목 쿠폰'(자발형) 한 회의 대기 감소·수용 비용(WTA)·쿠폰 이전액.

구역 일정·쿠폰 금액은 엔진 실호출 결과(out/engine_runs.json 의 exitwave.plan_exit_waves, 종합운동장 POI109)를 그대로 쓰고,
역 처리용량만 04 와 같은 범위(247~320명/분)로 바꿔 다시 계산한다(엔진 일정은 엔진 용량에 맞춰 최적화된 것이라
여기서는 재최적화하지 않는다 → 보수적).
수용률 u(r) = 1 − 0.96·exp(−r/θ'), θ' = θ·m, θ = 4,600/ln(0.96/0.35) (고베 '500엔에 65%' 보정, 엔진과 같음).
  m = 1(고베 그대로), 1.4, 1.8(한국 관객이 덜 따른다는 가정).
WTA 분포는 u(r) 자체에서 나온다: P(WTA ≤ r) = u(r) → 쿠폰 r 을 받는 사람의 기대 수용 비용
  E[WTA·1{WTA≤r}] = 0.96·[θ' − (θ' + r)·e^{−r/θ'}] (보상 없이 남는 4%는 비용 0).
쿠폰은 주최·가게·스폰서 → 관객 이전(transfer)이고, 실질 비용은 WTA 다.
도보 8분·한 구역 퇴장 8분(엔진 EGRESS_MIN)·배경 승차 4.6명/분(실측 평소 21시 274명/시).
실행: python -P scripts/05_exit_module.py → out/exit_grid.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
T = 240
WALK, EGRESS, BG = 8.0, 8, 274.0 / 60.0
CAP = [247.0, 271.0, 296.0, 320.0]
TM = [1.0, 1.4, 1.8]
THETA = 500 * 9.2 / math.log((1 - 0.04) / (1 - 0.65))
DENSE = 2000


def lindley(A, mu):
    q, Q = 0.0, np.zeros(len(A))
    for t in range(len(A)):
        q = max(0.0, q + A[t] - mu[t])
        Q[t] = q
    return Q


def arrivals(secs, uptakes):
    A = np.full(T, BG)
    for s, u in zip(secs, uptakes):
        for tau, f in ((s["offset"], u), (0.0, 1.0 - u)):
            if f <= 0:
                continue
            st = tau + WALK
            rate = s["size"] * f / EGRESS
            for k in range(EGRESS):
                x = st + k
                lo = int(math.floor(x))
                w = x - lo
                if 0 <= lo < T:
                    A[lo] += rate * (1 - w)
                if 0 <= lo + 1 < T:
                    A[lo + 1] += rate * w
    return A


def main():
    eng = json.loads((OUT / "engine_runs.json").read_text(encoding="utf-8"))
    rows = []
    for ex in eng["exit_waves_POI109"]:
        att = ex["attendance"]
        if att < 9000:
            continue
        secs = ex["sections"]
        for tm in TM:
            th = THETA * tm
            ups = [(1 - 0.96 * math.exp(-s["coupon"] / th)) if s["coupon"] > 0 else 0.0 for s in secs]
            wta = sum(s["size"] * 0.96 * (th - (th + s["coupon"]) * math.exp(-s["coupon"] / th)) for s in secs if s["coupon"] > 0)
            coupon = sum(s["size"] * u * s["coupon"] for s, u in zip(secs, ups))
            acc = sum(s["size"] * u for s, u in zip(secs, ups))
            A0 = arrivals(secs, [0.0] * len(secs))
            A1 = arrivals(secs, ups)
            for C in CAP:
                mu = np.full(T, C)
                mu[120:] = C / 1.4
                Q0, Q1 = lindley(A0, mu), lindley(A1, mu)
                rows.append({"attendance": att, "theta_mult": tm, "cap": C, "pm_all": float(Q0.sum()), "pm_vol": float(Q1.sum()),
                             "qmax_all": float(Q0.max()), "qmax_vol": float(Q1.max()),
                             "dense_all": float((Q0 * (Q0 > DENSE)).sum()), "dense_vol": float((Q1 * (Q1 > DENSE)).sum()),
                             "wta_won": wta, "coupon_won": coupon, "acceptors": acc,
                             "engine_pm_all": ex["all_at_once"]["queue_person_min"], "engine_pm_vol": ex["voluntary"]["queue_person_min"],
                             "engine_coupon": ex["coupon_budget_expected_won"]})
    (OUT / "exit_grid.json").write_text(json.dumps({"theta": THETA, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    for r in rows:
        if r["theta_mult"] == 1.0 and r["cap"] == 271.0:
            print({k: (round(v) if isinstance(v, float) else v) for k, v in r.items()})


if __name__ == "__main__":
    main()
