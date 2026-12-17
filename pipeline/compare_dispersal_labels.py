"""실측 귀가 라벨(build_dispersal_labels.py) T50·T90 vs 엔진 개찰 분포 T50·T90, 행사 종류별 (#253).

엔진 값: engine/simulate.py 의 EXIT_FIT(스포츠·모름), EXIT_FIT_CONCERT(공연·축제) 혼합분포
  F(t) = p_early + (1 − p_early)·Gamma(t − d0; k, θ) 의 50%·90% 분위(행사 종료 기준 분).
실측 값: 감소 시작(종료 시각 근사) 뒤 지역 인구 초과분이 50%·10% 이하가 되기까지(분, 10분 해상도), quality=ok 인 밤만.
정의가 다르다(역 개찰 vs 지역 인구). 표본이 작아(밤 8~10회) 방향을 보는 점검용이다.

실행: python -P pipeline/compare_dispersal_labels.py [pipeline/work/dispersal_labels.json]
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE.parent))

KIND_FIT = {"sports": "fitted-2023-25", "concert": "fitted-concert"}


def _gamma_cdf(x: float, k: float, theta: float) -> float:
    if x <= 0:
        return 0.0
    try:
        from scipy.special import gammainc
        return float(gammainc(k, x / theta))
    except ImportError:          # 급수 전개(정칙화 하불완전 감마)
        z = x / theta
        term = s = 1.0 / k
        n = 1
        while term > 1e-12 * s and n < 1000:
            term *= z / (k + n)
            s += term
            n += 1
        return s * math.exp(-z + k * math.log(z) - math.lgamma(k))


def engine_quantile(fit: dict, q: float) -> float:
    """개찰 시각 분포의 q 분위(종료 기준 분). 종료 전 퇴장(p_early)은 음수 쪽에 있다."""
    p = fit["p_early"]
    if q <= p:
        return -fit["early_min"] * (1 - q / p)
    target = (q - p) / (1 - p)
    lo, hi = 0.0, 600.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if _gamma_cdf(mid, fit["k"], fit["theta_min"]) < target:
            lo = mid
        else:
            hi = mid
    return fit["d0_min"] + (lo + hi) / 2


def compare(doc: dict) -> list[dict]:
    from engine import simulate
    rows = []
    by_kind: dict = {}
    for code, p in doc["places"].items():
        for n in p["nights"]:
            if n.get("quality") == "ok" and n.get("T90_min") is not None:
                by_kind.setdefault(p.get("kind") or "concert", []).append(n)
    for kind, cal in KIND_FIT.items():
        fit = simulate.FITS[cal]
        ns = by_kind.get(kind, [])
        t50 = [n["T50_min"] for n in ns if n.get("T50_min") is not None]
        t90 = [n["T90_min"] for n in ns]
        rows.append({"kind": kind, "calibration": cal, "n_nights": len(ns),
                     "engine_T50_min": round(engine_quantile(fit, 0.5), 1),
                     "engine_T90_min": round(engine_quantile(fit, 0.9), 1),
                     "measured_T50_median": statistics.median(t50) if t50 else None,
                     "measured_T90_median": statistics.median(t90) if t90 else None,
                     "measured_T90_range": [min(t90), max(t90)] if t90 else None})
    return rows


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    path = Path(argv[0]) if argv else PIPE / "work" / "dispersal_labels.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    print(f"실측 라벨 {path} (행사 밤 {doc.get('n_event_nights')}회, 해상도 10분, 종료 = 감소 시작 근사)")
    for r in compare(doc):
        m90 = "없음" if r["measured_T90_median"] is None else (
            f"{r['measured_T90_median']:g}분 (범위 {r['measured_T90_range'][0]:g}~{r['measured_T90_range'][1]:g}, n={r['n_nights']})")
        m50 = "없음" if r["measured_T50_median"] is None else f"{r['measured_T50_median']:g}분"
        print(f"{r['kind']:8s} 실측 T90 {m90} vs 엔진 gamma T90 {r['engine_T90_min']:g}분 | "
              f"실측 T50 {m50} vs 엔진 T50 {r['engine_T50_min']:g}분")
    print("주의: 실측은 지역 인구 초과분 소멸, 엔진은 역 개찰 분포라 정의가 다르다. 표본이 작다.")


if __name__ == "__main__":
    main()
