"""E1-03. ECOS 원본(raw/ecos)에서 유발계수를 읽어 out/io_multipliers.json 으로 정리.

실행: python -P scripts/03_io_multipliers.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw" / "ecos"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
NAMES = {"271Y122": "생산유발계수", "271Y124": "부가가치유발계수", "271Y125": "취업유발계수(명/10억원)",
         "271Y126": "고용유발계수(명/10억원)"}
SECT = {"58": "음식점 및 숙박서비스", "53": "육상운송서비스"}


def read(t, a, b):
    f = RAW / f"ss_{t}_{a}_{b}.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    rows = d.get("StatisticSearch", {}).get("row", [])
    return {r["TIME"]: float(r["DATA_VALUE"]) for r in rows}


def main():
    res = {"source": "한국은행 ECOS Open API, 2020년 기준 산업연관표(투입산출표, 생산자가격, 중분류) 2020~2024 연장표, "
                     "표 271Y122/124/125/126, 항목 = 부문 × 열합(9590). 2026-11-24 수신(sample 키).",
           "check": {}, "values": {}}
    tot = read("271Y122", "9090", "9590")
    infl = read("271Y122", "58", "9801")
    for y in tot:
        col = read("271Y122", "58", "9590")[y]
        res["check"][y] = {"col_sum_58": col, "grand_total": tot[y], "implied_influence_83": col / (tot[y] / 83),
                           "ecos_influence": infl.get(y)}
    for t, nm in NAMES.items():
        for code, sname in SECT.items():
            res["values"].setdefault(sname, {})[nm] = read(t, code, "9590")
    (OUT / "io_multipliers.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
