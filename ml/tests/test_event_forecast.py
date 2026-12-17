import json
from datetime import date

import ml.event_forecast as ef


def test_hier_table_shrinks_sparse_cells_toward_season():
    rows = [("V", date(2024, 7, d), 1) for d in range(1, 31)]  # 7월 전부 행사
    rows += [("V", date(2024, 1, d), 0) for d in range(1, 31)]  # 1월 전부 무행사
    t = ef.hier_table(rows, a1=10, a2=10)
    jul = ef.lookup(t, "V", date(2026, 7, 8))
    jan = ef.lookup(t, "V", date(2026, 1, 7))
    aug = ef.lookup(t, "V", date(2026, 8, 5))  # 자료 없는 달은 시즌 값으로
    assert jul > 0.8 and jan < 0.2
    assert 0.5 < aug < jul
    assert ef.lookup(t, "W", date(2026, 7, 8)) is None


def test_decay_weights_recent_year_more():
    rows = [("V", date(2023, 5, d), 1) for d in range(1, 29)] + [("V", date(2024, 5, d), 0) for d in range(1, 29)]
    even = ef.lookup(ef.hier_table(rows, 1, 1, 1.0), "V", date(2026, 5, 6))
    recent = ef.lookup(ef.hier_table(rows, 1, 1, 0.5), "V", date(2026, 5, 6))
    assert recent < even


def test_event_prob_contract(tmp_path, monkeypatch):
    m = {"use": False, "table": {"V": [[0.9] * 12] * 7}, "baseline_id": "base", "baseline_table": {"V": [[0.2] * 12] * 7}}
    p = tmp_path / "m.json"
    p.write_text(json.dumps(m))
    monkeypatch.setattr(ef, "MODEL_PATH", p)
    ef._model.cache_clear()
    try:
        assert ef.event_prob("V", "2026-12-16") == {"p": 0.2, "model": "base", "fallback": True}
        assert ef.event_prob("X", "2026-12-16")["error"]["code"] == "unknown_venue"
        assert ef.event_prob("V", "12/16")["error"]["code"] == "bad_request"
    finally:
        ef._model.cache_clear()


def test_shipped_model_loads():
    r = ef.event_prob("POI109", "2026-07-15")
    assert 0 <= r["p"] <= 1
