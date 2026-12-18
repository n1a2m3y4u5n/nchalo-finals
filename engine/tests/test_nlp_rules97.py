"""#97 규칙 파서 보강 회귀시험: 인원·금액·지역·취향의 흔한 표현과 오탐."""
import pytest

from engine import nlp

NOW = {"now": "2026-12-01T12:00:00+09:00"}


def m(text):
    return nlp.parse_request(text, NOW)["parsed"]["matched"]


@pytest.mark.parametrize("text,party", [
    ("12.13 종합운동장 콘서트 5인 1인당 4만", 5),       # 'N인' 뒤 '1인당'
    ("청담에서 2차로 여의도 와인바, 둘, 1인 10만원", 2),  # 쉼표 사이 '둘'
    ("여의도 더현대 갓다가 영등포 타스에서 술 ㄱ 셋", 3),  # 끝의 '셋'
    ("낼 홍대 혼술 ㄱㄴ? 만오천원 이내", 1),               # 혼술
    ("Girls night out in Hongdae, 4 of us, drinks", 4),
    ("Quiet walk by the Han river in Mangwon, just me", 1),
    ("망원에서 친구랑 노포 갔다가 한강 산책", 2),          # 나 + 친구
    ("잠실 석촌호수 걷고 디저트, 여자친구랑", 2),
])
def test_party(text, party):
    assert m(text).get("party_size") == party


@pytest.mark.parametrize("text", [
    "1인 3만원 홍대 바",            # '1인 3만원'은 1인당 예산이지 인원 1이 아니다
    "친구들이랑 홍대",              # 친구'들'은 수를 모른다
    "잠실 석촌호수 둘레길 디저트",  # '둘레길'의 '둘'
])
def test_party_not_guessed(text):
    assert m(text).get("party_size") is None


@pytest.mark.parametrize("text,won", [("홍대 만오천원 이내", 15000), ("1인 삼만오천원", 35000), ("1인당 5만", 50000)])
def test_korean_amount(text, won):
    assert m(text).get("budget_per_person") == won


def test_area_venue_nicknames():
    for t in ("종운 콘서트 끝나고 셋이 한잔", "체조경기장 공연 끝나고 넷이", "올림픽홀 공연 보고 둘이"):
        assert nlp.parse_request(t, NOW)["area"] == "jamsil", t


def test_gyeonggido_is_not_a_game():
    assert nlp.parse_request("경기도 광명 사는데 여의도에서 둘이 저녁 먹고 산책", NOW)["mode"] != "event"


def test_coffee_hanjan_is_not_drinks():
    assert "술" not in (nlp.parse_request("석촌호수 카페에서 커피 한잔, 혼자", NOW).get("prefs") or [])
    assert "술" in nlp.parse_request("잠실 끝나고 셋이 한잔", NOW)["prefs"]


def test_evening_time_alone_is_not_food_pref():
    assert "맛집" not in (nlp.parse_request("오늘 저녁 잠실에서 둘이 3시간", NOW).get("prefs") or [])
    assert "맛집" in nlp.parse_request("여의도에서 둘이 저녁 먹고 산책", NOW)["prefs"]
