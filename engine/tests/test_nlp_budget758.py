"""#758 사용성 시험 N05: 일행이 주어인 금액은 총액, '1인·인당'은 1인 금액."""
import pytest

from engine import nlp

NOW = {"now": "2026-12-18T22:50:00+09:00", "use_llm": False}


def per(text):
    r = nlp.parse_request(text, dict(NOW))
    return (r.get("request") or r)["budget_per_person"]


@pytest.mark.parametrize("text, want", [
    ("올림픽공원 공연 뒤 남매 둘이 갈 곳, 총 6만원 이하로 추천해줘", 30000),
    ("한식 위주로 둘이 6만원 안에 먹을 식당", 30000),
    ("둘이서 6만원", 30000),
    ("세 명이서 9만원으로 놀 곳", 30000),
    ("둘이 1인 6만 원 이하로 추천해줘", 60000),
    ("세 명이 1인 35,000원 이내로 놀 곳 추천해줘", 35000),
    ("둘이 1인 3만5천원 안으로 추천해줘", 35000),
    ("혼자 3만원", 30000),
])
def test_budget_unit(text, want):
    assert per(text) == want
