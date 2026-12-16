import csv
import json
import random
from datetime import datetime, timedelta

from ml.correct import correct
from ml.train_correct import main

KST = "+09:00"


def make_pairs(path, days=14, seed=0):
    """지어낸 짝: 장소 A 저녁은 서울시 예측이 실제보다 20% 낮고, B는 편향 없음."""
    R = random.Random(seed)
    t0 = datetime.fromisoformat(f"2026-11-24T00:00:00{KST}")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["place_code", "issued", "target", "h", "fcst_min", "fcst_max", "fcst_lvl",
                    "obs_min", "obs_max", "obs_issued_min", "obs_issued_max", "temp", "precip", "n_events"])
        for hour in range(days * 24):
            issued = t0 + timedelta(hours=hour)
            for place in ("A", "B"):
                for h in (1, 3, 6):
                    t = issued + timedelta(hours=h)
                    true = 20000 + 15000 * (17 <= t.hour <= 22)
                    fc = true * (0.8 if place == "A" and 17 <= t.hour <= 22 else 1.0) * R.uniform(0.95, 1.05)
                    obs = true * R.uniform(0.95, 1.05)
                    w.writerow([place, issued.isoformat(), t.isoformat(), h, round(fc * 0.9), round(fc * 1.1), "보통",
                                round(obs * 0.95), round(obs * 1.05), round(true * 0.95), round(true * 1.05), "", "", ""])


def test_training_beats_biased_seoul_forecast_and_is_deterministic(tmp_path):
    make_pairs(tmp_path / "p.csv")
    args = [str(tmp_path / "p.csv"), "--out-dir", str(tmp_path), "--focus", "A"]
    m = main(args)
    a = m["val"]["all"]
    assert m["use"] is True and a["mae_corrected"] < a["mae_seoul"]
    assert m["val"]["focus_evening_18_23"]["change_vs_seoul_pct"] < -10
    assert 0.6 <= a["coverage_p10_p90"] <= 0.95
    assert m["n_train"] + m["n_val"] <= m["n_pairs"]
    first = (tmp_path / "fcst_correct.json").read_text(encoding="utf-8")
    main(args)
    assert (tmp_path / "fcst_correct.json").read_text(encoding="utf-8") == first


def test_correct_raises_evening_forecast_and_keeps_unknown_place(tmp_path):
    make_pairs(tmp_path / "p.csv")
    main([str(tmp_path / "p.csv"), "--out-dir", str(tmp_path)])
    model = json.loads((tmp_path / "fcst_correct.json").read_text(encoding="utf-8"))
    req = {"place_code": "A", "issued": f"2026-12-10T17:00:00{KST}",
           "fcst": [{"t": f"2026-12-10T19:00:00{KST}", "min": 25000, "max": 31000, "lvl": "붐빔"}]}
    pt = correct(req, model=model)["points"][0]
    assert pt["corrected"] > pt["seoul_mid"] * 1.1 and pt["p10"] < pt["corrected"] < pt["p90"]
    other = correct({**req, "place_code": "POI999"}, model=model)
    assert other["fallback"] is True and other["points"][0]["corrected"] == 28000


def test_no_model_or_unused_model_returns_seoul_values():
    req = {"place_code": "A", "issued": f"2026-12-10T17:00:00{KST}",
           "fcst": [{"t": f"2026-12-10T19:00:00{KST}", "min": 100, "max": 200, "lvl": "여유"}]}
    for m in ({"use": False, "place": {"A": 0.5}, "cell": {}, "resid_q": {}}, {}):
        r = correct(req, model=m)
        assert r["fallback"] is True and r["points"][0]["corrected"] == 150 and r["points"][0]["p10"] is None


def test_bad_requests_return_errors():
    assert correct({"place_code": "A"})["error"]["code"] == "bad_request"
    assert correct(None)["error"]["code"] == "bad_request"
    naive = {"place_code": "A", "issued": "2026-12-10T17:00:00", "fcst": []}
    assert correct(naive)["error"]["code"] == "bad_request"
