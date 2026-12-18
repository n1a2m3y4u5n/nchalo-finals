"""#649: 가상 사용자 시험에서 나온 문장 해석 오류의 회귀시험(인원·예산, 지명, 부정, 아이 동반, 시각)."""
import pytest

from engine import nlp, router

NOW = {"now": "2026-12-01T12:00:00+09:00"}


def parse(text):
    return nlp.parse_request(text, NOW)


def test_one_person_budget_is_not_party():
    r = parse("둘이 갈건데 1인 예산은 5만5천 원")
    assert r["party_size"] == 2 and r["budget_per_person"] == 55000


def test_longest_place_wins():
    r = parse("건대입구로 가요")
    assert r["home_name"] == "건대입구" and r["home"]["name"] == "건대입구"
    assert parse("집은 건대입구야")["home_name"] == "건대입구"
    assert parse("구로로 가요")["home_name"] == "구로"


@pytest.mark.parametrize("text,prefs", [("술집은 빼고 조용한 곳", ["조용"]), ("술 없는 간식", []), ("술 안 마시고 카페 갈래", ["카페"])])
def test_negation_excludes_alcohol(text, prefs):
    r = parse(text)
    assert r["no_alcohol"] is True and r["prefs"] == prefs


def test_positive_drink_is_still_a_preference():
    r = parse("맥주 한잔 하고 싶어요")
    assert "술" in r["prefs"] and not r.get("no_alcohol")


def test_children_split_party():
    r = parse("아이 둘 포함 네 명")
    assert r["party_size"] == 4 and r["party_ages"] == {"adult": 2, "teen": 0, "child": 2}
    assert parse("아이스크림 카페 둘이서")["party_size"] == 2
    assert "party_ages" not in parse("아이돌 콘서트 끝나고 둘이서")


def test_start_time_and_home_by_are_separate():
    r = parse("KSPO DOME에서 22:30에 나와요")
    assert r["start"] == "2026-12-01T22:30:00+09:00" and "home_by" not in r
    r = parse("9시 반 전에 발산 가는 코스")
    assert r["home_by"] == "2026-12-01T21:30:00+09:00" and r["home_name"] == "발산"
    assert r["start"] != r["home_by"] and r["start"] < r["home_by"]
    r = parse("홍대에서 7시에 만나서 11시 전에 집에 갈래")
    assert r["start"].startswith("2026-12-01T19:00") and r["home_by"].startswith("2026-12-01T23:00")
    assert r["duration_min"] == 210


def test_range_sets_duration():
    assert parse("내일 오후 6시부터 11시까지 잠실에서 둘이")["duration_min"] == 300


def _bars(pkgs):
    return [s for p in pkgs for s in p["stops"] if s.get("poi_kind") == "bar"]


def test_no_alcohol_keeps_bars_out_of_packages():
    base = {"area": "jamsil", "mode": "daily", "start": "2026-12-01T21:00:00+09:00", "party_size": 2, "prefs": ["술"]}
    plain = router.plan_packages(base, 3)
    dry = router.plan_packages({**base, "no_alcohol": True}, 3)
    pk = lambda r: r["packages"] if isinstance(r, dict) else r
    assert not _bars(pk(dry))
    assert _bars(pk(plain)), "술 취향이면 술집이 들어가야 이 시험이 뜻이 있다"
