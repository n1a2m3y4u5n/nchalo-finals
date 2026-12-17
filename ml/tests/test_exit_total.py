import json
import math
from datetime import date

import ml.exit_total as et


def test_conformal_q_rank_and_too_few():
    s = [0.1 * i for i in range(1, 10)]  # n=9
    assert et.conformal_q(s, 0.2) == s[7]  # ceil(10*0.8)=8번째
    assert et.conformal_q(s, 0.1) == s[8]  # ceil(10*0.9)=9번째
    assert et.conformal_q(s[:5], 0.1) is None  # ceil(6*0.9)=6 > 5: 유한 상한 없음


def test_shrinkage_pulls_sparse_cell_to_parent():
    rows = [("V", date(2024, 7, 2), False, math.log(1000))] * 20 + [("V", date(2024, 7, 6), False, math.log(9000))]
    m = et.fit_means(rows, k=5)
    weekend = et.mean_log(m, "V", date(2026, 7, 4), False)
    assert math.log(1000) < weekend < math.log(9000)  # 주말 1밤은 장소 평균 쪽으로 당겨진다
    assert et.cells("V", date(2026, 7, 1), True)[1] == "V|1"  # 공휴일은 주말 칸


def test_exit_total_contract(tmp_path, monkeypatch):
    means = {"global": math.log(1000), "cells": {}, "k": 1}
    model = {"venues": ["V"], "stages": {
        "day_before": {"means": means, "q": {"80": 1.0, "90": None}},
        "same_day": {"means": means, "slopes": {"V": [0.0, 1.0]}, "q": {"80": 0.5, "90": 0.8}}}}
    p = tmp_path / "m.json"
    p.write_text(json.dumps(model))
    monkeypatch.setattr(et, "MODEL_PATH", p)
    et._model.cache_clear()
    try:
        a = et.exit_total("V", "2026-12-19")
        assert a["stage"] == "day_before" and a["total"] == 1000
        assert a["lo80"] == round(1000 / math.e) and a["hi90"] is None
        b = et.exit_total("V", "2026-12-19", arrival_mult=2.0)
        assert b["stage"] == "same_day" and b["total"] == 2000
        assert et.exit_total("X", "2026-12-19")["error"]["code"] == "unknown_venue"
        assert et.exit_total("V", "2026-12-19", arrival_mult=0)["error"]["code"] == "bad_request"
        assert et.exit_total("V", "x")["error"]["code"] == "bad_request"
    finally:
        et._model.cache_clear()


def test_shipped_model_loads():
    r = et.exit_total("POI109", "2026-07-15", arrival_mult=3.0)
    assert r["lo80"] <= r["total"] <= r["hi80"]
