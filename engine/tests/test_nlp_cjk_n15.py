"""사용성 시험 N15: 영어·중국어·일본어 요청에서 인원·예산·시간·지명과 답 언어를 읽는다."""
import pytest

from engine import nlp


def parse(text):
    return nlp.parse_request(text, {"use_llm": False})


@pytest.mark.parametrize("text, party, budget, lang", [
    ("我们两个人，每人预算5万韩元，想在弘大玩3个小时", 2, 50000, "zh"),
    ("两个人 一共10万韩元", 2, 50000, "zh"),
    ("3人で一人5万ウォン", 3, 50000, "ja"),
    ("二人で予算は合計8万ウォン", 2, 40000, "ja"),
    ("Two of us, 50,000 won each, around Hongdae for 3 hours", 2, 50000, "en"),
    ("We are 4 people with a budget of 100,000 won total", 4, 25000, "en"),
])
def test_party_budget_lang(text, party, budget, lang):
    r = parse(text)
    m = (r.get("parsed") or {}).get("matched") or {}
    assert (r["party_size"], r["budget_per_person"], r["lang"]) == (party, budget, lang)
    assert m.get("party_size") == party and m.get("budget_per_person") == budget


def test_zh_place_and_hours():
    r = parse("我们两个人，每人预算5万韩元，想在弘大玩3个小时")
    assert r["area"] == "mapo" and r["duration_min"] == 180

