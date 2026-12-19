"""E1-04. 실측 행사 밤 140일(종합운동장역 2호선, 2025)에 맞춘 역 대기행렬 모형과 '빠져 주는 비율 s'별 대기 감소.

왜 엔진 샘플 행사 대신 이것을 쓰나
  engine.exitwave 의 샘플(관객 11,000명 전원이 8분 안에 퇴장)은 콘서트형 '동시 퇴장' 상한이다. 야구는 퇴장이 퍼지고,
  엔진 처리용량(2호선 시간당 11,520명 + 9호선)은 실측 최대 시간당 승차 14,818명(2025-05-07 21시대)보다 낮다.
  그래서 엔진의 유체 대기행렬 식(Q_t = max(0, Q_{t-1} + A_t − μ_t), exitwave.queue_sim 과 같음)을 그대로 쓰되,
  도착은 실측 밤별 승차에서, 처리용량 하한은 실측 최대 시간당 승차에서 잡는다.

밤 n 의 도착(명/분), 창 20:00~24:00(240분)
  행사 초과 승차 E_n = excess_evening(18~01시, 평소 대비 초과), 최다 1시간 비중 h_n = excess_peak_share (실측, research/evidence/out)
  피크 1시간 몫 P_n = E_n·h_n 중 φ 는 D 분짜리 퇴장 파동(피크 시각 +10분부터), (1−φ) 는 그 1시간에 고르게.
  나머지 (1−h_n)·E_n 은 피크 시각 앞뒤 3시간에 고르게. 평소 승차(normal_21·normal_22 평균)는 배경으로 더한다.
  처리용량 μ = C 명/분 (23시 이후 배차 ×1.4 → μ/1.4, 엔진 LATE_HEADWAY 와 같은 규칙).
  C 범위 247~320: 2025년 최대 시간당 승차 14,818명(하한), 2023-06-30 최대 18,966명(E2), 최종 엔진(23ee441) 2호선 19,200명/시(상한).
  중앙 가정(φ 0.6, D 25분)은 E2 재보정의 '피크 15분에 행사 승차의 36%(35.6~38.5%)'와 맞춘 값이다.
  N차로: 행사 승차 인원 중 비율 s 가 이 역 피크에서 빠진다(골목 → 다른 역 또는 동승 택시).
격자: φ, D, C, s. 결과는 140일 합(연간)과 밤별 분포.
검증: 같은 도착·용량에서 이 벡터 구현과 engine.exitwave.queue_sim 의 대기 인원·분이 일치하는지 확인한다.
실행: python -P scripts/04_queue_nights.py → out/queue_grid.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROJ = ROOT.parents[2]
sys.path.insert(0, str(PROJ / "app"))
EVID = PROJ / "research" / "evidence" / "out"
OUT = ROOT / "out"

T = 240
PHI = [0.5, 0.6, 0.7, 0.8, 0.9]
DUR = [10, 15, 20, 25, 30]
CAP = [247.0, 271.0, 296.0, 320.0]          # 명/분. 247 = 2025 실측 최대 14,818/시, 316 = 2023-06-30 실측 18,966/시(E2), 320 = 최종 엔진 2호선 19,200/시
S = [0.0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20, 0.25, 0.30]
DENSE = [1000, 2000, 4000]


def nights() -> pd.DataFrame:
    d = pd.read_csv(EVID / "subway_event_days_2025.csv")
    j = d[d["station"] == "종합운동장(2)·비시즌기준"].copy()
    j["bg_per_min"] = (j["normal_21"] + j["normal_22"]) / 2.0 / 60.0
    return j.reset_index(drop=True)


def arrivals(j: pd.DataFrame, phi: float, dur: int, s: float) -> np.ndarray:
    """(n_nights, T) 도착 행렬."""
    n = len(j)
    A = np.zeros((n, T))
    E = j["excess_evening"].to_numpy(float) * (1.0 - s)
    h = j["excess_peak_share"].to_numpy(float)
    ph = j["excess_peak_hour"].to_numpy(int)
    bg = j["bg_per_min"].to_numpy(float)
    A += bg[:, None]
    for i in range(n):
        p0 = int(np.clip((ph[i] - 20) * 60, 0, T - 60))       # 피크 1시간 시작 분
        P = E[i] * h[i]
        R = E[i] - P
        lo, hi = max(0, p0 - 60), min(T, p0 + 120)
        A[i, lo:hi] += R / (hi - lo)
        A[i, p0:p0 + 60] += (1 - phi) * P / 60.0
        st = p0 + 10
        A[i, st:st + dur] += phi * P / dur
    return A


def capacity(C: float) -> np.ndarray:
    mu = np.full(T, C)
    mu[180:] = C / 1.4          # 23시 이후
    return mu


def lindley(A: np.ndarray, mu: np.ndarray) -> np.ndarray:
    Q = np.zeros_like(A)
    q = np.zeros(A.shape[0])
    for t in range(A.shape[1]):
        q = np.maximum(0.0, q + A[:, t] - mu[t])
        Q[:, t] = q
    return Q


def validate() -> dict:
    from engine import exitwave
    rng = np.random.default_rng(0)
    A = rng.gamma(2.0, 120.0, size=T)
    A[60:75] += 600
    mu = capacity(247.0)
    mine = lindley(A[None, :], mu)[0]
    eng = exitwave.queue_sim(list(A), list(mu))
    return {"person_min_mine": float(mine.sum()), "person_min_engine": float(eng["person_min"]),
            "queue_max_mine": float(mine.max()), "queue_max_engine": float(eng["queue_max"]),
            "match": bool(abs(mine.sum() - eng["person_min"]) < 1e-6 * max(1.0, eng["person_min"]))}


def main():
    j = nights()
    res = {"nights": int(len(j)), "source": "research/evidence/out/subway_event_days_2025.csv (OA-12921, 종합운동장(2) 비시즌 기준 검출 140일)",
           "excess_evening_sum": float(j["excess_evening"].sum()), "max_hourly_board": float(max(j["board_21"].max(), j["board_22"].max())),
           "grid": {"phi": PHI, "dur": DUR, "cap": CAP, "s": S, "dense": DENSE}, "validation": validate()}
    shape = (len(PHI), len(DUR), len(CAP), len(S))
    PM = np.zeros(shape)
    ARR = np.zeros(shape)
    DN = {q: np.zeros(shape) for q in DENSE}
    NQ = np.zeros(shape)        # 대기가 100명 넘게 생긴 밤 수
    QMAX_MED = np.zeros(shape)
    per_night_central = None
    for a, phi in enumerate(PHI):
        for b, dur in enumerate(DUR):
            for k, s in enumerate(S):
                Ar = arrivals(j, phi, dur, s)
                for c, C in enumerate(CAP):
                    Q = lindley(Ar, capacity(C))
                    PM[a, b, c, k] = Q.sum()
                    ARR[a, b, c, k] = Ar.sum()
                    for q in DENSE:
                        DN[q][a, b, c, k] = (Q * (Q > q)).sum()
                    qm = Q.max(axis=1)
                    NQ[a, b, c, k] = int((qm > 100).sum())
                    QMAX_MED[a, b, c, k] = float(np.median(qm))
                    if (phi, dur, C, s) == (0.6, 25, 271.0, 0.0):
                        per_night_central = {"queue_max": qm.round(0).tolist(), "person_min": Q.sum(axis=1).round(0).tolist(),
                                             "date": j["date"].tolist(), "excess_evening": j["excess_evening"].tolist()}
    res["person_min"] = PM.tolist()
    res["arrivals"] = ARR.tolist()
    res["dense_person_min"] = {str(q): DN[q].tolist() for q in DENSE}
    res["nights_with_queue_gt100"] = NQ.tolist()
    res["median_night_queue_max"] = QMAX_MED.tolist()
    res["per_night_central"] = per_night_central
    # 중앙 가정 요약
    a, b, c = PHI.index(0.6), DUR.index(25), CAP.index(271.0)
    res["central"] = {"phi": 0.6, "dur": 25, "cap": 271.0, "peak15_share_implied": 0.6 * 0.77 * 15 / 25 + 0.4 * 0.77 / 4 + 0.23 * 15 / 180,
                      "person_min_by_s": dict(zip(map(str, S), PM[a, b, c].round(0).tolist())),
                      "nights_with_queue_gt100": NQ[a, b, c, 0], "avg_wait_min_all_riders": PM[a, b, c, 0] / ARR[a, b, c, 0]}
    (OUT / "queue_grid.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("nights", "excess_evening_sum", "max_hourly_board", "validation", "central")},
                     ensure_ascii=False, indent=1))
    pm0 = PM[..., 0]
    print("baseline annual person-min range over grid:", pm0.min(), np.median(pm0), pm0.max())


if __name__ == "__main__":
    main()
