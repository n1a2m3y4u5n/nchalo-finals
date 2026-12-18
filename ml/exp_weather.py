"""시험(넣지 않음): 저녁 날씨가 행사 귀가 총량 예측(exit_total)을 낫게 하나 (#360). 실행: python -m ml.exp_weather

날씨: Open-Meteo 과거 기상 API(ERA5 재분석, 키 없음). 잠실(POI109·127)·상암(106·105) 좌표의 시간별 강수·체감온도.
특징: 18~23시 강수 1mm 이상, log1p(강수), 21시 체감 −5도 미만, 30도 초과. exit_total 잔차에 릿지(λ=5)로 붙인다.
같은 규칙: 2023 → 2024, 2023+2024 → 2025. 두 번 모두 나아져야 채택.
결과(2026-12-18): 넣지 않음. README '시험했지만 넣지 않은 공개 데이터' 참고.
"""
from __future__ import annotations

import json
import math
import urllib.request

import numpy as np

from .train_exit_total import ROOT, fit, load, pred

URL = ("https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lng}&start_date=2023-01-01"
       "&end_date=2025-12-31&hourly=precipitation,apparent_temperature&timezone=Asia%2FSeoul")
PLACES = {"jamsil": (37.5153, 127.0734), "sangam": (37.5683, 126.8972)}
VARIANTS = {"rain": [0, 1], "cold": [2], "hot": [3], "all": [0, 1, 2, 3]}


def nightly(lat: float, lng: float) -> dict:
    with urllib.request.urlopen(URL.format(lat=lat, lng=lng), timeout=60) as r:
        h = json.loads(r.read())["hourly"]
    out: dict = {}
    for t, p, a in zip(h["time"], h["precipitation"], h["apparent_temperature"]):
        o = out.setdefault(t[:10], {"rain": 0.0, "app": None})
        if 18 <= int(t[11:13]) <= 22:
            o["rain"] += p or 0.0
        if t[11:13] == "21":
            o["app"] = a
    return out


def feats(r) -> list[float]:
    return [float(r["rain"] >= 1.0), math.log1p(r["rain"]), float(r["app"] < -5), float(r["app"] > 30)]


def main() -> None:
    wx = {k: nightly(*v) for k, v in PLACES.items()}
    rows = load(json.loads((ROOT / "data" / "linger.json").read_text(encoding="utf-8")))
    for r in rows:
        r.update(wx["sangam" if r["v"] in ("POI106", "POI105") else "jamsil"][r["d"].isoformat()])
    yr = lambda *ys: [r for r in rows if r["d"].year in ys]  # noqa: E731
    for name, idx in VARIANTS.items():
        line = [name]
        for tr, te, tag in ((yr(2023), yr(2024), "→2024"), (yr(2023, 2024), yr(2025), "→2025")):
            for st, (k, lam) in {"전날": (1, None), "당일": (100, 10)}.items():
                m = fit(tr, k, lam)
                X = np.array([[feats(r)[i] for i in idx] for r in tr])
                c = np.linalg.solve(X.T @ X + 5 * np.eye(len(idx)), X.T @ np.array([r["y"] - pred(m, r) for r in tr]))
                err = lambda add: round(float(np.mean([abs(math.exp(r["y"]) - math.exp(pred(m, r) + (  # noqa: E731
                    float(np.dot(c, [feats(r)[i] for i in idx])) if add else 0))) for r in te])))
                line.append(f"{st}{tag} {err(False)}→{err(True)}")
        print(" | ".join(line))


if __name__ == "__main__":
    main()
