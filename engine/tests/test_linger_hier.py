"""#274: 연간 행사 예측은 ml.event_forecast 계층 빈도 모델을 쓴다(단기 7일 안은 그대로)."""
from unittest import mock

from engine import linger


def test_annual_uses_hier_model_and_keeps_logit_reference():
    r = linger.event_probability("POI127", "2027-03-20")
    assert r["model"] == "event-forecast-0.1" and r["horizon"] == "annual"
    assert r["served_model"]["name"] == "hier_freq"
    assert isinstance(r["probability_logit_reference"], float)


def test_annual_falls_back_when_model_missing():
    with mock.patch.object(linger, "_hier_forecast", return_value=None):
        r = linger.event_probability("POI127", "2027-03-20")
    assert r["model"] != "event-forecast-0.1"
