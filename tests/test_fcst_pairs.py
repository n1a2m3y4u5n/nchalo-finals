"""pipeline/build_fcst_pairs.py 짝 규칙 테스트(작은 합성 표본)."""
import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[1] / "pipeline" / "build_fcst_pairs.py"
_s = importlib.util.spec_from_file_location("build_fcst_pairs", _p)
B = importlib.util.module_from_spec(_s)
_s.loader.exec_module(B)


def rec(pt, pmin, pmax, fc, lvl="보통"):
    return {"code": "POI001", "ppltn_time": pt, "congest": lvl, "ppltn_min": pmin, "ppltn_max": pmax,
            "fcst": [{"t": t, "lvl": "보통", "min": a, "max": b} for t, a, b in fc],
            "temp": 3.0, "pty": "없음", "n_events": 1}


def test_pairing_rule():
    recs = [
        rec("2026-12-01 10:00", 1000, 2000, [("2026-12-01 11:00", 3000, 4000), ("2026-12-01 12:00", 500, 700),
                                              ("2026-12-01 20:00", 1, 2)]),
        rec("2026-12-01 10:00", 9, 9, [("2026-12-01 11:00", 9, 9)]),  # 같은 발행 중복은 무시
        rec("2026-12-01 11:10", 5000, 6000, []),   # h1 목표 11:00 에서 10분 -> 매칭
        rec("2026-12-01 12:20", 100, 200, []),     # h2 목표 12:00 에서 20분 -> 허용 밖
    ]
    rows = B.build_pairs(B.normalize(r) for r in recs)
    assert len(rows) == 1  # h2(허용 밖), h3(관측 없음)은 버려짐
    r = rows[0]
    assert (r["h"], r["seoul_mid"], r["obs_mid"], r["obs_at_issue_mid"]) == (1, 3500.0, 5500.0, 1500.0)
    assert (r["hour"], r["precip"], r["n_events"]) == (11, 0, 1)


def test_raw_format_and_max_h():
    raw = {"code": "POI002", "ppltn": {"PPLTN_TIME": "2026-12-06 23:30", "AREA_PPLTN_MIN": "3000",
           "AREA_PPLTN_MAX": "3500", "AREA_CONGEST_LVL": "여유",
           "FCST_PPLTN": [{"FCST_TIME": "2026-12-07 00:00", "FCST_CONGEST_LVL": "여유",
                           "FCST_PPLTN_MIN": "3000", "FCST_PPLTN_MAX": "3500"}]},
           "weather": {"TEMP": "13.0", "PRECPT_TYPE": "비"}, "events": []}
    n = B.normalize(raw)
    assert n["pmin"] == 3000.0 and n["temp"] == 13.0 and n["n_events"] == 0
    nxt = dict(n, pt="2026-12-07 00:00", fcst=[])
    rows = B.build_pairs([n, nxt])
    assert len(rows) == 1 and rows[0]["precip"] == 1 and rows[0]["obs_mid"] == 3250.0
