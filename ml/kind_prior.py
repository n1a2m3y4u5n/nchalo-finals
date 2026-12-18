"""공개 상권 매출로 만든 업종 인기 사전(#353): 기록이 없는 일행에게 '이 골목에서 많이 팔리는 업종'을 약하게 먼저 보여 준다.

DoorDash 요리 필터(2020, Thompson sampling)가 신규 고객·신규 지역에 지역 단계별 인기도를 사전분포로 쓴 방식을
우리 자료로 옮겼다. 원천은 서울시 상권분석 추정매출(OA-15572)을 골목별로 모은 data/alley_features_all.json 의
category_sales(업종별 분기 매출, 2026 2분기)다.

    점유 p[a,k] = 골목 a 의 업종 k 매출 / 네 업종 매출 합 (k = restaurant·bar·cafe·dessert)
    구 점유는 서울 점유로, 골목 점유는 구 점유로 당긴다(점포 수가 무게, K_GU·K_ALLEY 는 가짜 점포 수).
    lift[a,k] = ln(축소한 골목 점유 / 보통 골목 점유), ±LIFT_CAP 로 자름. 보통 골목 = 축소 점유의 골목 중앙값.
    (점포 수 가중 서울 점유를 기준으로 하면 큰 상권 쪽으로 쏠려 대부분 골목에서 디저트가 -1 아래로 일괄 깎였다.)

한계: 매출은 하루 전체다(업종별 21~24시 매출은 원천에 없다). 매출은 인기의 대리값이지 이 일행의 취향이 아니다.
조회: 골목 코드가 표에 있으면 그 골목, 아니면 좌표에서 NEAR_M 안의 가장 가까운 골목, 둘 다 없으면 None.
표는 `python -m ml.kind_prior` 로 ml/models/kind_prior.json 에 만든다. 조회는 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from functools import lru_cache
from pathlib import Path

MODEL_ID = "kind-prior-0.1"
TABLE = Path(__file__).parent / "models" / "kind_prior.json"
SOURCE = Path(__file__).parent.parent / "data" / "alley_features_all.json"
KINDS = ("restaurant", "bar", "cafe", "dessert")
CATEGORY_KIND = {"한식음식점": "restaurant", "중식음식점": "restaurant", "일식음식점": "restaurant",
                 "양식음식점": "restaurant", "분식전문점": "restaurant", "치킨전문점": "restaurant",
                 "패스트푸드점": "restaurant", "호프-간이주점": "bar", "커피-음료": "cafe", "제과점": "dessert"}
K_GU, K_ALLEY = 500.0, 50.0
LIFT_CAP = 1.0
NEAR_M = 500.0


def _shares(sales: dict) -> list[float] | None:
    s = [0.0] * len(KINDS)
    for cat, won in (sales or {}).items():
        if cat in CATEGORY_KIND and isinstance(won, (int, float)) and won > 0:
            s[KINDS.index(CATEGORY_KIND[cat])] += float(won)
    tot = sum(s)
    return [v / tot for v in s] if tot > 0 else None


def build(alleys: list[dict]) -> dict:
    rows = [(a, sh) for a in alleys if (sh := _shares(a.get("category_sales"))) and a.get("lat") and a.get("lng")]
    w = lambda a: float(a.get("stores") or 0)  # noqa: E731
    seoul = [sum(w(a) * sh[k] for a, sh in rows) / sum(w(a) for a, _ in rows) for k in range(len(KINDS))]
    gu: dict[str, list] = {}
    for a, sh in rows:
        g = gu.setdefault(a.get("district") or "?", [0.0, [0.0] * len(KINDS)])
        g[0] += w(a)
        for k in range(len(KINDS)):
            g[1][k] += w(a) * sh[k]
    gu_p = {d: [(n_w[1][k] + K_GU * seoul[k]) / (n_w[0] + K_GU) for k in range(len(KINDS))] for d, n_w in gu.items()}

    shrunk = []
    for a, sh in rows:
        g = gu_p[a.get("district") or "?"]
        shrunk.append((a, [(w(a) * sh[k] + K_ALLEY * g[k]) / (w(a) + K_ALLEY) for k in range(len(KINDS))]))
    ref = [statistics.median(p[k] for _, p in shrunk) for k in range(len(KINDS))]

    def lift(p):
        return [round(max(-LIFT_CAP, min(LIFT_CAP, math.log(max(p[k], 1e-6) / ref[k]))), 3) for k in range(len(KINDS))]

    out = [[str(a["code"]), round(a["lat"], 5), round(a["lng"], 5), *lift(p)] for a, p in shrunk]
    return {"model_id": MODEL_ID, "kinds": list(KINDS), "source": "OA-15572 (data/alley_features_all.json category_sales)",
            "quarter": rows[0][0].get("quarter") if rows else None, "k_gu": K_GU, "k_alley": K_ALLEY,
            "seoul_share": [round(v, 4) for v in seoul], "ref_share": [round(v, 4) for v in ref], "gu_lift": {d: lift(p) for d, p in sorted(gu_p.items())},
            "alleys": out}


@lru_cache(maxsize=1)
def _table() -> dict:
    t = json.loads(TABLE.read_text(encoding="utf-8"))
    t["_by_code"] = {r[0]: r for r in t["alleys"]}
    return t


def _dist_m(lat1, lng1, lat2, lng2) -> float:
    x = math.radians(lng2 - lng1) * math.cos(math.radians((lat1 + lat2) / 2))
    return 6371000.0 * math.hypot(x, math.radians(lat2 - lat1))


def lift(item: dict) -> float | None:
    """거점 하나의 업종 인기 lift(로그 비, 0 = 서울 평균). 업종이 네 가지 밖이거나 위치를 모르면 None."""
    kind = item.get("poi_kind")
    if kind not in KINDS:
        return None
    try:
        t = _table()
    except (OSError, ValueError):
        return None
    k = KINDS.index(kind)
    row = t["_by_code"].get(str(item.get("alley_code") or ""))
    if row is None:
        lat, lng = item.get("lat"), item.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            return None
        d, row = min(((_dist_m(lat, lng, r[1], r[2]), r) for r in t["alleys"]), key=lambda x: x[0])
        if d > NEAR_M:
            return None
    return row[3 + k]


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else SOURCE
    table = build(json.loads(src.read_text(encoding="utf-8")))
    TABLE.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(table['alleys'])} alleys, seoul share {table['seoul_share']} → {TABLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
