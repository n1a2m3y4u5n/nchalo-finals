"""E1-00. 한국은행 ECOS Open API(공개 sample 키)로 2020년 기준 산업연관표 연장표(2020~2024) 유발계수를 받는다.

표: 271Y122 생산유발계수(생산자가격, 중분류), 271Y124 부가가치유발계수, 271Y125 취업유발계수, 271Y126 고용유발계수.
항목: 중분류 58 '음식점 및 숙박서비스', 53 '육상운송서비스'. (항목1=부문, 항목2=9590 '열합')
'부문 j × 열합' 값이 j 부문 최종수요 1단위가 유발하는 전 산업 합계(열 합)임은 영향력계수로 확인했다:
  58 열합 2.2600 ÷ (전체 합 155.60 ÷ 83개 부문) = 1.2056 = ECOS 영향력계수(58, 9801) 와 일치.
저장: raw/ecos/ss_<표>_<항목1>_<항목2>.json (다운로드 원본, 신뢰하지 않는 데이터로 취급).
실행: python -P scripts/00_fetch_ecos.py   (이미 있으면 건너뜀)
2026-11-24 14:0x 에 받은 파일을 쓴다.
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "raw" / "ecos"
RAW.mkdir(parents=True, exist_ok=True)
TABLES = ["271Y122", "271Y124", "271Y125", "271Y126"]
PAIRS = [("58", "9590"), ("53", "9590"), ("9090", "9590"), ("58", "9801")]
URL = "https://ecos.bok.or.kr/api/StatisticSearch/sample/json/kr/1/10/{t}/A/2020/2024/{a}/{b}"


def main():
    for t in TABLES:
        for a, b in PAIRS:
            f = RAW / f"ss_{t}_{a}_{b}.json"
            if f.exists():
                continue
            with urllib.request.urlopen(URL.format(t=t, a=a, b=b), timeout=20) as r:
                f.write_bytes(r.read())
            print("saved", f.name)


if __name__ == "__main__":
    main()
