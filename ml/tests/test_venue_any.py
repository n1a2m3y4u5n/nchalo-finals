"""ml.venue_any 런타임과 ml.train_venue_any 판정 (#306)."""
from datetime import date

import pytest

from ml.venue_any import venue_profile

KSPO = (37.5199, 127.1272)


def test_kspo_uses_olympic_park_station():
    r = venue_profile(*KSPO, "2026-07-15")
    assert "error" not in r
    names = [s["name"] for s in r["stations"]]
    assert "올림픽공원" in names
    assert 0.0 <= r["p_event"] <= 1.0
    assert r["p_event"] == max(s["p_event"] for s in r["stations"])
    assert r["stations"] == sorted(r["stations"], key=lambda s: s["distance_m"])


def test_summer_weekday_higher_than_winter_at_jamsil_stadium():
    lat, lng = 37.5115, 127.0735  # 잠실종합운동장
    summer = venue_profile(lat, lng, "2026-07-15")["p_event"]
    winter = venue_profile(lat, lng, "2026-01-13")["p_event"]
    assert summer > winter


def test_accepts_date_object_and_reports_if_event():
    r = venue_profile(37.5683, 126.8975, date(2026, 5, 9))  # 서울월드컵경기장
    assert r["day"] == "2026-05-09"
    assert r["if_event"] is None or r["if_event"]["excess_21_23_p90"] >= r["if_event"]["excess_21_23_median"]


@pytest.mark.parametrize("args", [("x", 127.0, "2026-07-15"), (37.5, 127.0, "07/15"), (10.0, 127.0, "2026-07-15"),
                                  (37.5, 127.0, "2026-07-15", 0)])
def test_bad_request(args):
    assert venue_profile(*args)["error"]["code"] == "bad_request"


def test_far_from_any_station():
    assert venue_profile(35.1796, 129.0756, "2026-07-15")["error"]["code"] == "no_station"  # 부산


def test_fallback_when_no_station_in_radius():
    r = venue_profile(*KSPO, "2026-07-15", radius_m=50)
    assert r["fallback"] is True and 1 <= len(r["stations"]) <= 2


np = pytest.importorskip("numpy")


def _series(event_days=(), season_level=None):
    from ml.recompute_10_6 import DAYS
    rng = np.random.default_rng(0)
    x = 1000 * np.exp(rng.normal(0, 0.05, len(DAYS)))
    for i, d in enumerate(DAYS):
        if season_level and 4 <= d.month <= 10 and d.weekday() < 5:
            x[i] *= season_level
    for i in event_days:
        x[i] *= 4
    return x


def test_detect_finds_spikes_on_plain_station():
    from ml.train_venue_any import detect
    ev, base, heavy = detect(_series(event_days=(40, 100, 200)))
    assert not heavy
    assert set(np.flatnonzero(ev)) >= {40, 100, 200}
    assert ev.sum() <= 10


def test_detect_season_heavy_station_keeps_off_season_baseline():
    """종합운동장형: 시즌 평일 대부분이 행사 → 월 보정이 행사를 먹지 않아야 한다."""
    from ml.train_venue_any import detect
    ev, base, heavy = detect(_series(season_level=8))
    assert heavy
    assert ev.sum() > 120


def test_if_event_vs_usual_ratio_is_consistent():
    r = venue_profile(37.5115, 127.0735, "2026-07-15")
    ie = r["if_event"]
    assert ie["usual_21_23"] > 0
    assert ie["vs_usual_median"] == round((ie["usual_21_23"] + ie["excess_21_23_median"]) / ie["usual_21_23"], 2)
    assert 1.0 <= ie["vs_usual_median"] <= ie["vs_usual_p90"]
