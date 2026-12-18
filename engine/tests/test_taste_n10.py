"""사용성 시험 N10: '한식·식당'은 식사 취향, '조용한' 요청에서는 시끄러운 놀거리를 앞에 두지 않는다."""
from engine import nlp, router


def test_korean_food_is_a_meal_pref():
    r = nlp.parse_request("주점 없는 가족 한식 식당 추천해줘", {"use_llm": False})
    assert r["prefs"] == ["맛집"] and r.get("no_alcohol") is True


def test_quiet_pushes_karaoke_down():
    q = {"prefs": ["조용", "카페"], "mode": "daily"}
    theme = router.THEMES[0]
    k = router._util(q, {"poi_kind": "karaoke"}, theme)
    c = router._util(q, {"poi_kind": "cafe"}, theme)
    assert c - k > 1.0
