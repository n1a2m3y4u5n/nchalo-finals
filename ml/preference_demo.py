"""취향 모델 시연: 심사위원 두 명이 같은 후보에서 서로 다르게 고르면 다음 추천이 갈라진다(#106).

    python -m ml.preference_demo

후보 코스는 지어낸 값이다(실제 거점 아님). 보여 주는 것은 학습 절차의 작동이지 추천 정확도가 아니다.
"""
from __future__ import annotations

from .preference import FEATURES, item_prob, new_user, rank, update_choice, update_review


def _it(i, kind, price, potential=50, alley_type=None):
    return {"id": f"p{i}", "poi_kind": kind, "list_price": price, "potential": potential, "alley_type": alley_type}


ROUND1 = [  # 같은 초기 후보 4개
    {"id": "조용한 카페·산책", "items": [_it(1, "cafe", 6000, 70), _it(2, "spot", 0, 60)]},
    {"id": "시장 식사·술집", "items": [_it(3, "restaurant", 15000, 55, "전통시장"), _it(4, "bar", 22000, 40)]},
    {"id": "디저트·야경", "items": [_it(5, "dessert", 7000, 65), _it(6, "spot", 0, 50)]},
    {"id": "노포·2차", "items": [_it(7, "restaurant", 12000, 60, "골목상권"), _it(8, "bar", 20000, 45)]},
]
ROUND2 = [  # 처음 보는 새 후보
    {"id": "골목 카페·호숫가", "items": [_it(11, "cafe", 6500, 75), _it(12, "spot", 0, 55)]},
    {"id": "포차 2차", "items": [_it(13, "bar", 21000, 50), _it(14, "restaurant", 14000, 50)]},
    {"id": "디저트 한 곳", "items": [_it(15, "dessert", 7500, 60)]},
    {"id": "시장 국밥", "items": [_it(16, "restaurant", 11000, 70, "전통시장")]},
    {"id": "술집 두 곳", "items": [_it(17, "bar", 23000, 35), _it(18, "bar", 19000, 55)]},
]


def run(seed: int = 7) -> dict:
    out = {}
    for who, picks, liked in (("A", ["조용한 카페·산책", "디저트·야경", "조용한 카페·산책"], True),
                              ("B", ["시장 식사·술집", "노포·2차", "시장 식사·술집"], True)):
        u = new_user([])  # 둘 다 등록 취향 없이 같은 상태에서 시작
        before = rank(u, ROUND2, explore=None)["ids"]
        items = {}
        ids = [c["id"] for c in ROUND1]
        for name in picks:
            u = update_choice(u, ROUND1, ids.index(name))
            for it in ROUND1[ids.index(name)]["items"]:   # 방문 뒤 후기: 고른 코스의 첫 거점만 '좋았어요'
                u, items = update_review(u, items, it, liked)
                break
        after = rank(u, ROUND2, items, explore="thompson", seed=seed)
        out[who] = {"before": before, "after": after["ids"], "explore": after["explore"],
                    "mu": {f: round(u["mu"][f], 3) for f in FEATURES},
                    "p_cafe": round(item_prob(u, ROUND2[0]["items"][0], items), 3),
                    "p_bar": round(item_prob(u, ROUND2[4]["items"][0], items), 3)}
    return out


if __name__ == "__main__":
    for who, r in run().items():
        print(f"심사위원 {who}")
        print("  갱신 전 순위:", " > ".join(r["before"]))
        print("  갱신 후 순위:", " > ".join(r["after"]), f"(3번째 자리 탐색: {r['explore'] and r['explore']['method']})")
        print("  카페를 좋아할 확률:", r["p_cafe"], "· 술집:", r["p_bar"])
        print("  개인 취향 평균:", {k: v for k, v in r["mu"].items() if abs(v) >= 0.05})
