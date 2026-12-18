"""업종 인기 사전과 세션 재정렬(#353)."""
from ml import kind_prior
import pytest

from ml import preference
from ml.preference import pop_weight, new_user, prefer, rank, session_sims


@pytest.fixture
def weights_on(monkeypatch):
    """기본은 꺼 둠(12-18 결정). 켰을 때의 동작은 여기서 켜고 시험한다."""
    monkeypatch.setattr(preference, "POP_WEIGHT", 0.3)
    monkeypatch.setattr(preference, "SESSION_WEIGHT", 0.08)


def test_weights_default_off():
    assert preference.POP_WEIGHT == 0.0 and preference.SESSION_WEIGHT == 0.0 and pop_weight(new_user()) == 0.0


def _rows():
    t = kind_prior._table()
    bars = sorted(t["alleys"], key=lambda r: r[3 + kind_prior.KINDS.index("bar")])
    return bars[0], bars[-1]   # 술집 점유가 가장 낮은 골목, 가장 높은 골목


def test_lift_lookup_by_code_coords_and_unknown():
    low, high = _rows()
    assert kind_prior.lift({"poi_kind": "bar", "alley_code": high[0]}) == high[3 + kind_prior.KINDS.index("bar")] > 0.5
    assert kind_prior.lift({"poi_kind": "bar", "lat": low[1], "lng": low[2]}) < 0
    assert kind_prior.lift({"poi_kind": "bar", "lat": 35.1, "lng": 129.0}) is None      # 부산: 500m 안 골목 없음
    assert kind_prior.lift({"poi_kind": "spot", "alley_code": high[0]}) is None         # 매출 업종 밖
    assert kind_prior.lift({"poi_kind": "bar"}) is None                                  # 위치 모름


def test_table_is_centered_on_the_typical_alley():
    import statistics
    t = kind_prior._table()
    for k in range(len(kind_prior.KINDS)):
        assert abs(statistics.median(r[3 + k] for r in t["alleys"])) < 0.05
        assert all(-kind_prior.LIFT_CAP <= r[3 + k] <= kind_prior.LIFT_CAP for r in t["alleys"])


def _course(cid, row, kind="bar"):
    return {"id": cid, "items": [{"id": cid + "1", "poi_kind": kind, "list_price": 20000, "alley_code": row[0]},
                                 {"id": cid + "2", "poi_kind": "restaurant", "list_price": 20000, "alley_code": row[0]}]}


def test_popularity_prior_orders_new_users_and_fades_with_history(weights_on):
    low, high = _rows()
    courses = [_course("L", low), _course("H", high)]
    r = rank(new_user(), courses, explore=None, diversity=0.0)
    assert r["ids"][0] == "H" and r["popularity"]["items_with_prior"] >= 2
    seasoned = {**new_user(), "n_choices": 30, "n_reviews": 30}
    assert pop_weight(seasoned) < pop_weight(new_user()) / 10
    gap_new = r["scores"][1] - r["scores"][0]
    r2 = rank(seasoned, courses, explore=None, diversity=0.0)
    assert 0 < r2["scores"][1] - r2["scores"][0] < gap_new


def test_no_location_means_old_behaviour():
    c = [{"id": "A", "items": [{"id": "a", "poi_kind": "bar", "list_price": 20000}]},
         {"id": "B", "items": [{"id": "b", "poi_kind": "cafe", "list_price": 20000}]}]
    r = rank(new_user(), c, explore=None)
    assert r["popularity"]["items_with_prior"] == 0 and r["session"] is None


def _plain(cid, kinds):
    return {"id": cid, "items": [{"id": f"{cid}{i}", "poi_kind": k, "list_price": 20000} for i, k in enumerate(kinds)]}


def test_session_views_pull_similar_courses_up(weights_on):
    bar, cafe = _plain("BAR", ["bar", "bar"]), _plain("CAFE", ["cafe", "dessert"])
    base = rank(new_user(), [bar, cafe], explore=None, diversity=0.0)
    seen_cafe = [_plain("seen", ["cafe", "dessert"])]
    after = rank(new_user(), [bar, cafe], explore=None, diversity=0.0, recent=seen_cafe)
    assert after["ids"][0] == "CAFE" and after["session"]["n_recent"] == 1
    assert after["session"]["sim"][1] > 0 > after["session"]["sim"][0]
    assert base["session"] is None


def test_session_recency_and_bad_input():
    a, b = _plain("A", ["bar"]), _plain("B", ["cafe"])
    old_bar_new_cafe = [{**_plain("x", ["cafe"]), "age_min": 0}, {**_plain("y", ["bar"]), "age_min": 120}]
    s = session_sims([a, b], old_bar_new_cafe)
    assert s[1] > 0 > s[0]                                   # 최근 것이 더 무겁다
    assert session_sims([a, b], ["junk", {"items": []}]) is None
    assert session_sims([a, b], None) is None
    out = prefer({"op": "rank", "courses": [a, b], "recent": [_plain("z", ["cafe"])], "explore": None})
    assert "error" not in out and out["session"]["n_recent"] == 1
