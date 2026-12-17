import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ml.ride_match import MODEL_PATH
from ml.ride_match import ride_match as ride_match_fn

MA_GOK = {"lat": 37.5663, "lng": 126.8349}  # 잠실 기준 서쪽
REQ = {"area": "jamsil", "home": MA_GOK, "gender": "F", "party_size": 2, "n_buyers": 36, "end_window": 45}


def req(**kw):
    r = dict(REQ)
    r.update(kw)
    return r


def code(res):
    return res["error"]["code"]


def test_response_shape_and_basis():
    r = ride_match(REQ)
    assert set(r) == {"p_match", "p_low", "basis", "assumptions", "model"}
    assert r["basis"] == "simulation" and r["model"] == "ride-match-0.1"
    assert 0.0 <= r["p_low"] <= r["p_match"] <= 1.0
    a = r["assumptions"]
    assert a["simulated_buyers"] is True and a["area"] == "jamsil" and a["party_size"] == 2
    assert "9.8~20.8%" in a["note"] and "실측" in a["note"]


ride_match = ride_match_fn


@pytest.mark.parametrize("bad", [
    None, [], "x", {}, req(area=None), req(area=""), req(area=3), req(home=None), req(home={"lat": 1}),
    req(home={"lat": "a", "lng": 1}), req(home={"lat": float("nan"), "lng": 127}), req(home={"lat": 120, "lng": 127}),
    req(party_size=0), req(party_size=5), req(party_size=2.5), req(party_size=True), req(party_size="2"),
    req(n_buyers=0), req(n_buyers=-3), req(n_buyers=36.5), req(n_buyers="36"), req(n_buyers=True),
    req(gender=1), req(attendance=0), req(attendance=1.5), req(attendance="x"),
    req(end_window="soon"), req(end_window=[1, 2, 3]), req(end_window=["x", "y"]), req(end_window=0), req(end_window=-5),
    req(end_window=True)])
def test_bad_request(bad):
    r = ride_match(bad)
    assert code(r) == "bad_request" and r["error"]["message"]


def test_unknown_area_and_internal_error():
    assert code(ride_match(req(area="busan"))) == "unknown_area"
    assert code(ride_match_fn(REQ, model={})) == "internal"  # 모델 내용이 깨져도 예외 없이 error


def test_never_raises_on_weird_input():
    for r in (object(), 3, {"area": {"a": 1}}, {"area": "jamsil", "home": {"lat": [], "lng": {}}},
              req(end_window=[None, None]), req(gender=[])):
        out = ride_match(r)
        assert "error" in out and out["error"]["code"] in ("bad_request", "unknown_area", "internal")


def test_deterministic_and_pure():
    a, b = ride_match(REQ), ride_match(dict(REQ))
    assert a == b
    assert REQ["home"] == MA_GOK  # 입력을 바꾸지 않는다


def test_end_window_forms_agree():
    a = ride_match(req(end_window=45))
    b = ride_match(req(end_window=["2026-12-18T21:20:00+09:00", "2026-12-18T22:05:00+09:00"]))
    c = ride_match(req(end_window=None))  # 없으면 기본 45분
    assert a["p_match"] == b["p_match"] == c["p_match"]


@pytest.mark.parametrize("area,home", [("jamsil", MA_GOK), ("mapo", {"lat": 37.5705, "lng": 126.9768}),
                                       ("yeouido", {"lat": 37.4795, "lng": 126.9516})])
@pytest.mark.parametrize("gender,party", [("F", 1), ("M", 1), ("F", 2), ("M", 3)])
def test_more_buyers_not_lower(area, home, gender, party):
    ps = [ride_match(req(area=area, home=home, gender=gender, party_size=party, n_buyers=n))["p_match"]
          for n in (10, 20, 36, 60, 100, 150, 200)]
    assert all(b >= a - 1e-9 for a, b in zip(ps, ps[1:])), ps
    assert ps[-1] > ps[0]


def test_lower_attendance_not_higher_and_unknown_gender_is_lowest():
    full, part = ride_match(req(n_buyers=100)), ride_match(req(n_buyers=100, attendance=0.6))
    assert part["p_match"] <= full["p_match"]
    assert part["assumptions"]["n_effective"] == 60.0
    u = ride_match(req(gender="U", n_buyers=100))
    assert u["p_match"] <= full["p_match"] and any("성별 미상" in n for n in u["assumptions"]["notes"])
    assert ride_match(req(gender="", n_buyers=100))["p_match"] == u["p_match"]  # 모르면 U


def test_out_of_grid_is_clamped_and_noted():
    big = ride_match(req(n_buyers=5000, end_window=300))
    top = ride_match(req(n_buyers=200, end_window=70))
    assert big["p_match"] == top["p_match"]
    assert set(big["assumptions"]["clamped"]) >= {"n_buyers", "end_window_min"}
    small = ride_match(req(n_buyers=3))
    assert small["p_match"] <= ride_match(req(n_buyers=10))["p_match"]
    far = ride_match(req(home={"lat": 35.1796, "lng": 129.0756}))  # 부산: 잘라서 계산하고 알린다
    assert "home_dist_km" in far["assumptions"]["clamped"] and 0.0 <= far["p_match"] <= 1.0


def test_fast():
    t = time.perf_counter()
    for _ in range(500):
        ride_match(REQ)
    assert (time.perf_counter() - t) / 500 < 0.002  # 호출당 2ms 미만


def test_runtime_does_not_import_engine_or_sklearn():
    code_ = ("import sys; from ml import ride_match as f; f({'area':'jamsil','home':{'lat':37.5,'lng':127.0}}); "
             "bad=[k for k in sys.modules if k=='engine' or k.startswith('engine.') or k.split('.')[0] in ('sklearn','numpy','scipy')]; "
             "print(bad)")
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, "-c", code_], cwd=root, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr


def test_exported_from_ml_package():
    import ml
    assert ml.ride_match is ride_match_fn


def test_shipped_metrics_beat_both_baselines():
    mdir = MODEL_PATH.parent
    m = json.loads((mdir / "ride_match_metrics.json").read_text(encoding="utf-8"))
    assert json.loads(MODEL_PATH.read_text(encoding="utf-8"))["model"] == "ride-match-0.1"
    for name in ("test_seeds", "test_districts", "test_both", "test_all"):
        s = m["sets"][name]
        assert s["model"]["brier"] < s["poisson"]["brier"] < s["constant_0.65"]["brier"], name
        assert s["model"]["calibration"]["ece"] < 0.03, name
    assert m["p_low_coverage"]["by_cell_kind"]["district"]["observed_at_or_above_p_low"] >= 0.8


@pytest.mark.skipif(os.environ.get("NCHALO_SLOW") != "1",
                    reason="학습 스모크는 5분 넘게 걸린다(#201). NCHALO_SLOW=1 일 때만 돌린다")
def test_training_smoke_is_deterministic(tmp_path):
    from ml.train_ride_match import main
    args = ["--labels", str(tmp_path / "l.csv.gz"), "--seeds", "10", "--n", "20,60", "--widths", "45",
            "--workers", "2", "--regen"]
    m1 = main(args + ["--out-dir", str(tmp_path / "a")])
    m2 = main(args + ["--out-dir", str(tmp_path / "b")])
    assert (tmp_path / "a" / "ride_match.json").read_text(encoding="utf-8") == \
        (tmp_path / "b" / "ride_match.json").read_text(encoding="utf-8")
    assert m1["rows"] == m2["rows"] and m1["sets"]["test_all"]["n"] > 0
    s = m1["sets"]["test_all"]
    assert s["model"]["brier"] < s["constant_0.65"]["brier"]
    model = json.loads((tmp_path / "a" / "ride_match.json").read_text(encoding="utf-8"))
    assert 0 <= ride_match_fn(REQ, model=model)["p_match"] <= 1
