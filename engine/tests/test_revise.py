"""코스 한 곳 고치기(engine/revise.py · revise_rules.py, #641). 실제 엔진 데이터로 돌리고 AI 는 쓰지 않는다."""
from __future__ import annotations

import pytest

from engine import revise, revise_rules, router

REQ = {"area": "jamsil", "mode": "event", "party_size": 2, "budget_per_person": 50000,
       "home": {"lat": 37.56, "lng": 126.825, "name": "마곡"},
       "taste": {"avoid": ["activity"]}}   # 놀거리 자료가 늘어도 이 시험의 코스가 달라지지 않게


@pytest.fixture(scope="module")
def plan():
    return router.plan_packages(dict(REQ), 3)[0]


def shops(p):
    return [s for s in p["stops"][1:] if s["kind"] != "home"]


def refs(p):
    return [s["ref"] for s in shops(p)]


# ---------------------------------------------------------------- ops 정리
def test_normalize_drops_unknown_and_bad_values():
    ops = revise.normalize_ops([
        {"op": "replace_stop", "order": "2", "kind": "cafe", "prefer": "weird"},
        {"op": "replace_stop", "order": 3, "kind": "not-a-kind"},
        {"op": "teleport"}, {"op": "remove_stop"}, {"op": "end_by", "time": "25:99"},
        {"op": "end_by", "time": "23:30"}, {"op": "home_mode", "mode": "bike"}, {"op": "home_mode", "mode": "subway"},
        {"op": "budget"}, "garbage"])
    assert ops[0] == {"op": "replace_stop", "order": 2, "kind": "cafe"}
    assert ops[1] == {"op": "replace_stop", "order": 3}
    assert {"op": "end_by", "time": "23:30"} in ops
    assert {"op": "home_mode", "mode": "transit"} in ops
    assert {"op": "budget", "delta": 0} in ops
    assert len(ops) == 5


def test_no_ops_is_a_plain_failure(plan):
    r = revise.revise_package(REQ, plan, [{"op": "teleport"}])
    assert r["ok"] is False and r["code"] == "no_ops"


# ---------------------------------------------------------------- 잠금
def test_replace_changes_only_that_stop(plan):
    r = revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 2, "kind": "cafe"}])
    assert r["ok"] and r["package"]
    before, after = refs(plan), refs(r["package"])
    assert len(before) == len(after)
    assert sorted(before[1:]) == sorted(r_ for r_ in after if r_ in before)   # 말하지 않은 가게는 그대로
    assert set(after) - set(before) and len(set(before) - set(after)) == 1
    ch = r["changes"]
    assert len(ch) == 1 and ch[0]["action"] == "replaced" and ch[0]["order"] == 2
    assert ch[0]["from"]["ref"] == before[0] and ch[0]["to"]["ref"] in after
    assert next(s for s in shops(r["package"]) if s["ref"] == ch[0]["to"]["ref"])["poi_kind"] == "cafe"
    assert r["package"]["meta"]["revised"] is True


def test_remove_keeps_the_rest(plan):
    r = revise.revise_package(REQ, plan, [{"op": "remove_stop", "order": 3}])
    assert r["ok"]
    gone = shops(plan)[1]["ref"]
    assert sorted(refs(r["package"])) == sorted(x for x in refs(plan) if x != gone)   # 순서는 분산 배정이 다시 정할 수 있다
    assert r["changes"][0]["action"] == "removed"


def test_home_mode_keeps_every_stop_and_changes_price(plan):
    r = revise.revise_package(REQ, plan, [{"op": "home_mode", "mode": "taxi"}])
    assert r["ok"] and refs(r["package"]) == refs(plan)
    d = revise.summarize(plan, r["package"])
    assert d["price_each"] > 0       # 택시 요금이 더해진다


def test_keep_alone_changes_nothing(plan):
    r = revise.revise_package(REQ, plan, [{"op": "keep", "order": 2}])
    assert r["ok"] and r["unchanged"] and r["package"] is None


def test_start_and_missing_order_are_refused(plan):
    assert revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 1, "kind": "cafe"}])["code"] == "start"
    assert revise.revise_package(REQ, plan, [{"op": "remove_stop", "order": 9}])["code"] == "no_order"


def test_conflicting_ops_are_refused(plan):
    r = revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 2, "kind": "cafe"}, {"op": "keep", "order": 2}])
    assert r["ok"] is False and r["code"] == "conflict"


# ---------------------------------------------------------------- 지어내지 않기
def test_unknown_place_is_not_invented(plan):
    r = revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 2, "place": "존재하지않는가게이름XYZ"}])
    assert r["ok"] is False and r["code"] == "no_place" and "찾지 못했어요" in r["reason"]


def test_every_new_stop_is_a_real_candidate(plan):
    r = revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 2, "kind": "cafe"}])
    new_ref = shops(r["package"])[0]["ref"]
    known = {str(p.get("id")) for plist in router._pois_by_alley("jamsil").values() for p in plist}
    assert new_ref in known


# ---------------------------------------------------------------- 가드
def test_activity_cap_one_per_course():
    req = {k: v for k, v in REQ.items() if k != "taste"}
    plan = next(p for p in router.plan_packages(dict(req), 3) if any(s.get("activity") for s in shops(p)))   # 놀거리가 이미 든 코스
    r = revise.revise_package(req, plan, [{"op": "add_stop", "kind": "karaoke"}])
    assert r["ok"] is False and r["code"] == "one_activity"


def test_minors_never_get_a_bar(plan):
    req = {**REQ, "party_size": 2, "party_ages": {"adult": 1, "teen": 1, "child": 0}}
    base = router.plan_packages(dict(req), 3)[0]
    r = revise.revise_package(req, base, [{"op": "replace_stop", "order": 2, "kind": "bar"}])
    if r["ok"] and r["package"]:
        assert all(s.get("poi_kind") != "bar" for s in shops(r["package"]))
    else:
        assert r["ok"] is False


def test_end_by_too_early_fails_with_a_sentence(plan):
    r = revise.revise_package(REQ, plan, [{"op": "end_by", "time": "22:00"}])
    assert r["ok"] is False and r["reason"].endswith("요.")


def test_end_by_is_respected_after_finishing(plan):
    # 마감 시각을 고정값(00:30)으로 두면 고르는 행사·막차 자료에 따라 결과가 바뀐다(12-18 저녁 CI 실패).
    # 원래 도착보다 1시간 이상 앞당긴 마감 몇 개로 묻고: 하나는 반드시 되고, 된 것은 모두 마감을 지키고, 안 된 것은 이유가 있어야 한다.
    from datetime import timedelta
    arr0, _ = revise.home_arrival(plan)
    oks = 0
    for m in (60, 80, 100):
        due = arr0 - timedelta(minutes=m)
        r = revise.revise_package(REQ, plan, [{"op": "end_by", "time": due.strftime("%H:%M")}])
        if r["ok"] and r["package"]:
            arr, _ = revise.home_arrival(r["package"])
            assert arr <= due + timedelta(minutes=1), (m, arr, due)
            oks += 1
        else:
            assert r["reason"]
    assert oks >= 1


def test_budget_max_respected_or_refused(plan):
    cap = plan["price"]["package_total"] - 2000
    r = revise.revise_package(REQ, plan, [{"op": "budget", "max": cap}])
    if r["ok"] and r["package"]:
        assert r["package"]["price"]["package_total"] <= cap
    else:
        assert r["ok"] is False and r["reason"]


def test_cheaper_lowers_price(plan):
    r = revise.revise_package(REQ, plan, [{"op": "budget", "delta": 0}])
    assert r["ok"] and r["package"]
    assert r["package"]["price"]["package_total"] < plan["price"]["package_total"]


def test_less_walking_reduces_walk(plan):
    r = revise.revise_package(REQ, plan, [{"op": "less_walking"}])
    if r["ok"] and r["package"]:
        assert revise.walk_minutes(r["package"]) < revise.walk_minutes(plan)
        assert len(shops(r["package"])) == len(shops(plan))   # 걷기만 줄이려고 가게를 없애지 않는다
    else:
        assert r["reason"]


def test_temp_area_is_declined(plan):
    p = dict(plan, area="g_37500_127000")
    r = revise.revise_package({**REQ, "area": "g_37500_127000"}, p, [{"op": "remove_stop", "order": 2}])
    assert r["ok"] is False and r["code"] == "unsupported_area"


# ---------------------------------------------------------------- 이름
def test_taken_names_are_avoided(plan):
    r = revise.revise_package(REQ, plan, [{"op": "replace_stop", "order": 2, "kind": "cafe"}], taken_names=[plan["package_name_ko"]])
    assert r["ok"]
    alts = r["package"]["package_name_alts"]
    if len(alts) > 1:
        assert r["package"]["package_name_ko"] != plan["package_name_ko"]


# ---------------------------------------------------------------- 규칙 해석(AI 가 못 쓸 때)
STOPS = [{"order": 1, "name": "공연장"}, {"order": 2, "name": "양양집", "poi_kind": "bar"},
         {"order": 3, "name": "모노맨션 방이점", "poi_kind": "photo"}, {"order": 4, "name": "맛있는집 소풍", "poi_kind": "restaurant"}]


@pytest.mark.parametrize("text,expect", [
    ("2차는 술집 말고 카페로", [{"op": "replace_stop", "order": 2, "kind": "cafe", "avoid_kind": "bar"}]),
    ("노래방 하나 넣어 줘", [{"op": "add_stop", "kind": "karaoke"}]),
    ("좀 더 싸게", [{"op": "budget", "delta": 0}]),
    ("11시 전에 집에 가고 싶어", [{"op": "end_by", "time": "23:00"}]),
    ("12시 전에 집에 가고 싶어", [{"op": "end_by", "time": "00:00"}]),
    ("걷는 거 줄여 줘", [{"op": "less_walking"}]),
    ("첫 가게는 그대로 두고", [{"op": "keep", "order": 2}]),
    ("택시로 갈래", [{"op": "home_mode", "mode": "taxi"}]),
    ("3차 빼 줘", [{"op": "remove_stop", "order": 3}]),
    ("1인 3만원 이하로", [{"op": "budget", "max": 30000}]),
    ("양양집 대신 카페", [{"op": "replace_stop", "order": 2, "kind": "cafe"}]),
])
def test_rule_parser_examples(text, expect):
    assert revise_rules.parse(text, STOPS, last_order=2)["ops"] == expect


def test_rule_parser_combines_keep_and_cheaper():
    ops = revise_rules.parse("첫 가게는 그대로 두고 좀 더 싸게", STOPS)["ops"]
    assert {"op": "keep", "order": 2} in ops and {"op": "budget", "delta": 0} in ops


def test_rule_parser_follow_up_uses_last_changed_stop():
    ops = revise_rules.parse("아니 그거 말고 더 조용한 데", STOPS, last_order=3)["ops"]
    assert ops == [{"op": "replace_stop", "order": 3, "prefer": "quiet", "exclude_last": True}]


def test_rule_parser_asks_when_unclear():
    out = revise_rules.parse("안녕", STOPS)
    assert out["ops"] == [] and out["ask"]
    out = revise_rules.parse("카페로 바꿔 줘", [*STOPS, {"order": 5, "name": "한 곳 더", "poi_kind": "dessert"}])
    assert out["ops"] == [] and "몇 차" in out["ask"]
