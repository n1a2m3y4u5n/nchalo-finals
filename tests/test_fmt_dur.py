from engine.textutil import fmt_dur


def test_fmt_dur():
    assert fmt_dur(59) == "59분"
    assert fmt_dur(60) == "1시간"
    assert fmt_dur(64) == "1시간 4분"
    assert fmt_dur(125.4) == "2시간 5분"
    assert fmt_dur(120) == "2시간"
    assert fmt_dur(0) == "0분"
