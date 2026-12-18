"""사용성 시험 N15: 앱이 한국어여도 손님이 쓴 언어로 답한다."""
def test_reply_language_follows_typed_text():
    from server.ai import typed_lang
    assert typed_lang("Two of us, 50,000 won each") == "en"
    assert typed_lang("我们两个人") == "zh"
    assert typed_lang("二人で予算は合計8万ウォン") == "ja"
    assert typed_lang("둘이 5만원") is None and typed_lang("ok") is None
