"""#575: 3개 지역 밖 지명은 그 자리 중심(area=auto + center), '놀거리'는 놀거리 전부."""
from engine import nlp

NOW = {"now": "2026-12-18T20:00:00+09:00"}


def test_out_of_area_place_becomes_auto_center():
    r = nlp.parse_request("광화문에서 둘이 저녁 먹고 놀거리, 3시간", NOW)
    assert r["area"] == "auto" and r["center"]["name"] == "광화문"
    assert abs(r["center"]["lat"] - 37.5759) < 0.01
    assert r["parsed"]["matched"]["place"] == "광화문" and r["parsed"]["area_source"] == "text"
    assert r["prefs"] == ["맛집"] and r["party_size"] == 2


def test_generic_play_word_means_all_but_walk():
    r = nlp.parse_request("잠실에서 놀거리 찾아줘", NOW)
    assert r["area"] == "jamsil" and "center" not in r
    play = r["taste"]["play"]
    assert "walk" not in play and {"karaoke", "exhibit", "escape"} <= set(play)


def test_specific_play_wins_over_generic():
    r = nlp.parse_request("광화문 쪽 노래방 가고 싶어", NOW)
    assert r["taste"]["play"] == ["karaoke"] and r["area"] == "auto"


def test_core_area_and_home_place_unchanged():
    r = nlp.parse_request("홍대에서 놀다가 마곡 집으로", NOW)
    assert r["area"] == "mapo" and "center" not in r and r["home_name"] == "마곡"
    r = nlp.parse_request("둘이 3시간, 집은 성수", NOW)
    assert r["area"] != "auto" and r["home_name"] == "성수"


def test_event_keeps_event_area():
    r = nlp.parse_request("오늘 잠실 콘서트 끝나고 둘이서 3시간", NOW)
    assert r["mode"] == "event" and r["area"] == "jamsil" and "center" not in r
