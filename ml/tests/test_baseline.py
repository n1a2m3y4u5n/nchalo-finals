import json
import pathlib
from datetime import datetime

import pytest

from ml import predict
from ml.baseline import _FIXTURES, load_capacity, load_events, load_stations
from ml.evaluate import evaluate

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "contracts" / "predict.schema.json").read_text(encoding="utf-8"))["$defs"]
STATIONS = load_stations(str(_FIXTURES / "transit.sample.json"))
EVENTS = load_events(str(_FIXTURES / "events.sample.json"))
CAPACITY = load_capacity(str(_FIXTURES / "station_capacity.sample.json"))
REQ = {"station_id": "종합운동장", "event_id": "sample-concert-20261218",
       "start": "2026-12-18T21:00:00+09:00", "horizon_min": 120, "step_min": 5}


def run(capacity=CAPACITY, **over):
    return predict({**REQ, **over}, stations=STATIONS, events=EVENTS, capacity=capacity)


def test_response_follows_contract():
    resp = run()
    for key in SCHEMA["response"]["required"]:
        assert key in resp
    assert len(resp["points"]) == 120 // 5
    assert resp["points"][0]["t"] == REQ["start"]
    prev = None
    for pt in resp["points"]:
        for key in SCHEMA["response"]["properties"]["points"]["items"]["required"]:
            assert key in pt
        assert 0 <= pt["p10"] <= pt["queue_people"] <= pt["p90"]
        t = datetime.fromisoformat(pt["t"])
        assert prev is None or (t - prev).total_seconds() == 300
        prev = t


def test_event_makes_a_queue_after_it_ends():
    with_event = run()["points"]
    without = run(event_id=None)["points"]
    assert all(pt["queue_people"] == 0 for pt in without)
    before_end = [pt for pt in with_event if pt["t"] < "2026-12-18T21:30"]
    assert all(pt["queue_people"] == 0 for pt in before_end)
    peak = max(with_event, key=lambda pt: pt["queue_people"])
    assert peak["queue_people"] > 500
    assert peak["t"] > "2026-12-18T21:30"
    assert with_event[-1]["queue_people"] < peak["queue_people"]  # 줄이 빠진다


def test_inline_event_needs_no_event_id():
    """시연 행사처럼 data/events.json에 없는 행사는 요청에 종료 시각과 관객 수를 실어 보낸다(#46)."""
    event = {"end": "2026-12-18T21:30:00+09:00", "expected_attendance": 15000}
    assert run(event_id="demo-1218", event=event) == run()
    assert run(event_id=None, event=event) == run()
    assert run(event={"end": "어제"})["error"]["code"] == "bad_request"


def test_no_trains_after_the_last_one():
    """막차 뒤에는 처리용량이 0이라 줄이 줄지 않는다."""
    pts = run(start="2026-12-19T00:50:00+09:00", horizon_min=60, event={"end": "2026-12-19T00:30:00+09:00", "expected_attendance": 30000})["points"]
    after = [pt["queue_people"] for pt in pts if pt["t"] >= "2026-12-19T01:05"]
    assert after and min(after) > 0 and after == sorted(after)


def test_station_without_capacity_profile_still_answers():
    resp = run(capacity={})
    assert "error" not in resp and max(pt["queue_people"] for pt in resp["points"]) > 0


def test_step_and_station_code():
    resp = run(station_id="0218", step_min=15, horizon_min=60)
    assert resp["station_id"] == "0218"
    assert len(resp["points"]) == 4


@pytest.mark.parametrize("over, code", [
    ({"station_id": "없는역"}, "unknown_station"),
    ({"event_id": "nope"}, "unknown_event"),
    ({"start": "2026-12-18T21:00:00"}, "bad_request"),
    ({"horizon_min": 500}, "bad_request"),
    ({"step_min": 7}, "bad_request"),
    ({"horizon_min": 50, "step_min": 15}, "bad_request"),
])
def test_errors_are_returned_not_raised(over, code):
    resp = run(**over)
    assert set(resp) == {"error"}
    assert resp["error"]["code"] == code
    assert resp["error"]["code"] in SCHEMA["error"]["properties"]["error"]["properties"]["code"]["enum"]
    assert resp["error"]["message"]


def test_garbage_request_is_an_error_too():
    assert predict(None)["error"]["code"] == "bad_request"
    assert predict({})["error"]["code"] == "bad_request"


def test_evaluate():
    resp = run()
    observed = {pt["t"]: pt["queue_people"] + 10 for pt in resp["points"][:6]}
    result = evaluate(resp, observed)
    assert result["n"] == 6
    assert result["mae"] == 10
    assert evaluate(resp, {}) == {"n": 0, "mae": None, "coverage": None}


def test_exit_curve_matches_engine_fit_and_conserves_people():
    """개찰 분포는 engine/simulate.py 적합값과 같고(15분 최대 비중), 관객 수를 보존한다(#101)."""
    from ml.baseline import EXIT_CURVES, exit_cdf
    for kind, peak in (("sports", 0.36), ("concert", 0.388)):
        c = EXIT_CURVES[kind]
        assert exit_cdf(-60, c) == 0 and abs(exit_cdf(600, c) - 1) < 1e-6
        assert all(exit_cdf(t, c) <= exit_cdf(t + 1, c) for t in range(-70, 300))
        assert abs(max(exit_cdf(t + 15, c) - exit_cdf(t, c) for t in range(-60, 240)) - peak) < 0.01


def test_arrivals_sum_to_attendance():
    from ml.baseline import EXIT_CURVES, Params, _wave
    from datetime import timedelta
    end = datetime.fromisoformat("2026-12-18T21:30:00+09:00")
    for c in EXIT_CURVES.values():
        total = sum(_wave(end + timedelta(minutes=m), end, 15000, Params(), c) for m in range(-60, 900))
        assert abs(total - 15000) < 1


def test_concert_kind_picks_concert_curve():
    from ml.baseline import curve_kind
    assert curve_kind({"kind": "concert"}) == "concert"
    assert curve_kind({"category": "축제-문화/예술"}) == "concert"
    assert curve_kind({"kind": "sports"}) == "sports" and curve_kind(None) == "sports"
    ev = {"end": "2026-12-18T21:30:00+09:00", "expected_attendance": 15000}
    assert run(event_id=None, event={**ev, "kind": "concert"}) != run(event_id=None, event=ev)


def test_observed_totals_use_station_boardings_not_attendance():
    from ml.baseline import Params, load_linger, observed_totals
    L = load_linger()
    assert abs(sum(v["share"] for v in L.values() if v["venue"] == "POI127") - 1) < 1e-3
    ev = {"end": "2026-12-18T21:30:00+09:00", "expected_attendance": 23000, "kind": "sports"}
    lo, mid, hi = observed_totals("종합운동장", ev, L, Params())
    assert 0 < lo < mid < hi <= 23000 and mid < 23000 / 2
    assert observed_totals("강남", ev, L, Params()) is None          # 행사장 역이 아니면 가정 경로
    off = predict({"station_id": "종합운동장", "event": ev, "start": ev["end"], "horizon_min": 60})
    on = predict({"station_id": "종합운동장", "event": ev, "start": ev["end"], "horizon_min": 60},
                 params=Params(observed_totals=True))
    assert max(p["queue_people"] for p in on["points"]) < max(p["queue_people"] for p in off["points"])
