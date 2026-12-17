"""pipeline/build_dispersal_labels.py 행사 밤·T50·T90 규칙, compare 의 엔진 분위(합성 표본, 네트워크 없음)."""
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

_root = Path(__file__).resolve().parents[1] / "pipeline"


def _load(name):
    s = importlib.util.spec_from_file_location(name, _root / f"{name}.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


B = _load("build_dispersal_labels")
C = _load("compare_dispersal_labels")


def _rows(event_day="2026-12-04"):
    """10분 간격 20일: 평소 저녁 3,000명, 행사 밤은 18:00~21:00 19,000명, 21:00 뒤 10분마다 초과분 30% 감소."""
    rows = []
    t0 = datetime(2026, 11, 24, 12, 0)
    for i in range(20 * 24 * 6):
        t = t0 + timedelta(minutes=10 * i)
        pop = 3000.0
        day = (t - timedelta(hours=12)).date().isoformat() if t.hour < 12 else t.date().isoformat()
        if day == event_day:
            if 18 <= t.hour < 21 and t.date().isoformat() == event_day:
                pop = 19000.0
            elif t >= datetime.fromisoformat(event_day) + timedelta(hours=21):
                k = int((t - (datetime.fromisoformat(event_day) + timedelta(hours=20, minutes=50))).total_seconds() // 600)
                pop = 3000.0 + 16000.0 * (0.7 ** k)
        rows.append({"ppltn_time": t.strftime("%Y-%m-%d %H:%M"), "ppltn_min": pop - 250, "ppltn_max": pop + 250,
                     "sub_10_on": [100.0 + (pop - 3000) / 20, 110.0 + (pop - 3000) / 20], "n_events": 1})
    return rows


def test_detects_event_night_and_times():
    res = B.detect("POI127", B.series(_rows()))
    assert [n["date"] for n in res["nights"]] == ["2026-12-04"]
    n = res["nights"][0]
    assert n["decline_start"] == "20:50"           # 19,000 이 이어지는 마지막 관측
    assert n["T50_min"] == 20                     # 0.7² = 0.49 ≤ 0.5
    assert n["T90_min"] == 70                     # 0.7⁷ = 0.082 ≤ 0.1
    assert n["quality"] == "ok" and n["resolution_min"] == 10
    assert n["subway_on_peak_10min"] > 800


def test_no_event_no_nights():
    res = B.detect("POI109", B.series(_rows(event_day="2027-01-01")))
    assert res["nights"] == []


def test_flicker_marked_noisy():
    rows = _rows()
    for r in rows:                                # 19:30 한 관측만 9,000 으로 뒤집혔다 돌아옴(도시데이터 값 깜빡임)
        if r["ppltn_time"] == "2026-12-04 19:30":
            r["ppltn_min"], r["ppltn_max"] = 8750, 9250
    n = B.detect("POI127", B.series(rows))["nights"][0]
    assert n["quality"] == "noisy"


def test_engine_quantiles_match_fits():
    from engine import simulate
    t90_s = C.engine_quantile(simulate.EXIT_FIT, 0.9)
    t90_c = C.engine_quantile(simulate.EXIT_FIT_CONCERT, 0.9)
    assert 50 < t90_s < 60 and 65 < t90_c < 76          # 스포츠 ≈55분, 공연 ≈71분
    assert C.engine_quantile(simulate.EXIT_FIT, 0.05) < 0   # 종료 전 퇴장 9%


def test_compare_rows():
    doc = {"n_event_nights": 1, "places": {"POI127": {"kind": "concert", "nights": B.detect("POI127", B.series(_rows()))["nights"]}}}
    rows = {r["kind"]: r for r in C.compare(doc)}
    assert rows["concert"]["n_nights"] == 1 and rows["concert"]["measured_T90_median"] == 70
    assert rows["sports"]["n_nights"] == 0 and rows["sports"]["measured_T90_median"] is None
