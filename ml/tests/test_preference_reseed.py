"""설문 다시 하기(op=reseed, #368): 사전평균만 바꾸고 선택·후기로 배운 만큼은 남긴다."""
from ml.preference import new_user, prefer, reseed, update_choice


def _course(cid, kind):
    return {"id": cid, "items": [{"id": f"{cid}-1", "poi_kind": kind, "list_price": 20000}]}


def test_reseed_without_state_is_new_user():
    assert reseed(None, ["술"]) == new_user(["술"])
    assert prefer({"op": "reseed", "prefs": ["카페"]})["user"]["mu"]["cafe"] == 1.0


def test_reseed_keeps_learned_part():
    u = update_choice(new_user(["술"]), [_course("a", "cafe"), _course("b", "bar")], 0)
    learned = {f: u["mu"][f] - new_user(["술"])["mu"][f] for f in u["mu"]}
    v = reseed(u, ["디저트"])
    base = new_user(["디저트"])["mu"]
    for f in v["mu"]:
        assert abs(v["mu"][f] - (base[f] + learned[f])) < 1e-9
    assert v["prefs"] == ["디저트"] and v["n_choices"] == 1 and v["q"] == u["q"]
    assert u["prefs"] == ["술"]  # 입력 상태는 바꾸지 않는다


def test_reseed_ignores_unknown_words():
    assert reseed(new_user([]), ["없는말"])["mu"] == new_user([])["mu"]
