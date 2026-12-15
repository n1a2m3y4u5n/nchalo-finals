import json
import pathlib
from datetime import datetime

import pytest

from ml import PredictError, predict
from ml.baseline import _FIXTURES, load_events, load_stations
from ml.evaluate import evaluate

ROOT = pathlib.Path(__file__).resolve().parents[2]
STATIONS = load_stations(str(_FIXTURES / "transit.sample.json"))
EVENTS = load_events(str(_FIXTURES / "events.sample.json"))
REQ = {"station_id": "218", "event_id": "sample-concert-20261218",
       "start": "2026-12-18T21:00:00+09:00", "horizon_min": 120, "step_min": 5}


def run(**over):
    return predict({**REQ, **over}, stations=STATIONS, events=EVENTS)


def test_response_follows_contract():
    schema = json.loads((ROOT / "contracts" / "predict.schema.json").read_text(encoding="utf-8"))
    resp_schema = schema["$defs"]["response"]
    resp = run()
    for key in resp_schema["required"]:
        assert key in resp
    assert len(resp["points"]) == 120 // 5
    assert resp["points"][0]["t"] == REQ["start"]
    prev = None
    for pt in resp["points"]:
        for key in resp_schema["properties"]["points"]["items"]["required"]:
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


def test_step_and_leading_zero_station_id():
    resp = run(station_id="0218", step_min=15, horizon_min=60)
    assert resp["station_id"] == "0218"
    assert len(resp["points"]) == 4


@pytest.mark.parametrize("over, code", [
    ({"station_id": "9999"}, "unknown_station"),
    ({"event_id": "nope"}, "unknown_event"),
    ({"start": "2026-12-18T21:00:00"}, "bad_request"),
    ({"horizon_min": 500}, "bad_request"),
    ({"step_min": 7}, "bad_request"),
])
def test_errors(over, code):
    with pytest.raises(PredictError) as e:
        run(**over)
    assert e.value.code == code


def test_evaluate():
    resp = run()
    observed = {pt["t"]: pt["queue_people"] + 10 for pt in resp["points"][:6]}
    result = evaluate(resp, observed)
    assert result["n"] == 6
    assert result["mae"] == 10
    assert evaluate(resp, {}) == {"n": 0, "mae": None, "coverage": None}
