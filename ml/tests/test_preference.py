import copy

from ml.preference import (FEATURES, features, item_prob, new_user, prefer, rank, update_choice,
                           update_review)
from ml.preference_demo import ROUND1, ROUND2, run


def it(i, kind, price=10000, potential=50, alley_type=None):
    return {"id": f"x{i}", "poi_kind": kind, "list_price": price, "potential": potential, "alley_type": alley_type}


def test_features_from_package_fields_only():
    z = features(it(1, "cafe", 6000, 80, "전통시장"))
    assert set(z) == set(FEATURES) and z["cafe"] == 1 and z["bar"] == 0
    assert z["price"] == 0.2 and z["hidden"] == 0.8 and z["market"] == 1 and "quiet" not in z
    assert features({"poi_kind": None, "name": "종합운동장역"}) is None   # 역·귀가 행은 특징 없음


def test_registered_prefs_set_the_prior():
    u = new_user(["조용", "카페", "모르는말"])
    assert u["mu"]["cafe"] == 1.5 and u["mu"]["dessert"] == 0.5 and u["mu"]["bar"] == -0.5
    assert item_prob(u, it(1, "cafe")) > item_prob(u, it(2, "bar"))


def test_choice_moves_toward_chosen_course_and_does_not_mutate():
    u0 = new_user([])
    snap = copy.deepcopy(u0)
    u1 = update_choice(u0, ROUND1, 0)            # 조용한 카페·산책
    assert u0 == snap
    assert u1["mu"]["cafe"] > 0 > u1["mu"]["bar"] and u1["n_choices"] == 1
    assert all(u1["q"][f] >= u0["q"][f] for f in FEATURES)   # 불확실성은 줄기만 한다
    none = update_choice(u0, ROUND1, None)       # 고르지 않음 → 모든 코스 쪽 계수가 내려간다
    assert none["mu"]["cafe"] < 0 and none["mu"]["restaurant"] < 0


def test_review_shrinks_items_with_few_reviews():
    u = new_user([])
    one, many = {}, {}
    item = it(9, "restaurant")
    _, one = update_review(u, one, item, True)
    for _ in range(5):
        _, many = update_review(u, many, item, True)
    assert 0 < one["x9"]["m"] < many["x9"]["m"]          # 후기 1건은 평균(0) 가까이
    assert many["x9"]["n"] == 5 and many["x9"]["q"] > one["x9"]["q"]


def test_rank_explores_only_the_last_slot():
    u = update_choice(new_user([]), ROUND1, 0)
    plain = rank(u, ROUND2, explore=None)
    th = rank(u, ROUND2, explore="thompson", seed=3)
    assert th["order"][:2] == plain["order"][:2]
    assert th["explore"]["slot"] == 2 and th["explore"]["propensity"] is None
    assert rank(u, ROUND2, explore="thompson", seed=3) == th           # 같은 seed 는 같은 결과
    un = rank(u, ROUND2, explore="uniform", seed=1)
    assert un["explore"]["propensity"] == 1 / 3                       # 남은 적격 3개 중 균등
    assert un["order"][2] not in un["order"][:2]


def test_two_judges_diverge_after_three_choices():
    r = run()
    assert r["A"]["before"] == r["B"]["before"]                       # 같은 상태에서 시작
    assert r["A"]["after"][0] != r["B"]["after"][0]
    assert r["A"]["p_cafe"] > r["B"]["p_cafe"] and r["B"]["p_bar"] > r["A"]["p_bar"]


def test_prefer_entry_point_never_raises():
    u = prefer({"op": "new_user", "prefs": ["술"]})["user"]
    assert u["mu"]["bar"] == 1
    assert prefer({"op": "rank", "user": u, "courses": ROUND2, "seed": 1})["order"]
    assert "user" in prefer({"op": "choice", "user": u, "courses": ROUND2, "chosen": 1})
    r = prefer({"op": "review", "user": u, "item": ROUND2[0]["items"][0], "liked": False})
    assert r["user"]["n_reviews"] == 1 and "items_state" in r
    assert prefer({"op": "nope"})["error"]["code"] == "bad_request"
    assert prefer({"op": "choice", "courses": ROUND2, "chosen": 9})["error"]["code"] == "bad_request"
    assert prefer({"op": "rank", "courses": []})["error"]["code"] == "bad_request"
    assert prefer(None)["error"]["code"] == "bad_request"


def test_review_fixes_from_pr107():
    u = new_user([])
    a = {"ref": "r1", "name": "같은이름", "poi_kind": "cafe", "list_price": 6000}
    b = {"ref": "r2", "name": "같은이름", "poi_kind": "cafe", "list_price": 6000}
    _, st = update_review(u, {}, a, True)
    assert set(st) == {"r1"} and item_prob(u, b, st) < item_prob(u, a, st)      # ref 로 구분
    u1, _ = update_review(u, {}, a, True)
    assert u1["mu"]["cafe"] < 0.6                                             # 이중 반영 없음(예전 0.81)
    assert prefer({"op": "review", "item": a, "liked": "false"})["error"]["code"] == "bad_request"
    for k in (0, -1, "3"):
        assert prefer({"op": "rank", "courses": ROUND2, "k": k})["error"]["code"] == "bad_request"
    shared = {"ref": "s", "poi_kind": "bar", "list_price": 20000}
    cs = [{"id": i, "items": [shared]} for i in range(5)]
    st = {"s": {"m": 0.0, "q": 0.01, "n": 0}}                                 # 불확실성 큼
    r = rank(new_user([]), cs, st, explore="thompson", seed=4)
    assert r["explore"]["course"] == r["order"][2] == 2                       # 같은 표본 → 동점이면 첫 후보
