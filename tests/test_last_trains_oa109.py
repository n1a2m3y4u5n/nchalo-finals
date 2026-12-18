"""OA-109 막차 합치기(pipeline/merge_last_trains_seoul.py)와 엔진 노선별 막차(farhome.line_view, 토요일 값). 네트워크 없음."""
import importlib.util
from pathlib import Path

from engine import farhome, geo, homeplan

_root = Path(__file__).resolve().parents[1] / "pipeline"


def _load(name):
    s = importlib.util.spec_from_file_location(name, _root / f"{name}.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


M = _load("merge_last_trains_seoul")
F = _load("fetch_last_trains_seoul")

RAW = [
    {"station_cd": "1004", "name": "노량진", "line": "01호선", "last": {
        "weekday": {"1": [{"to": "청량리", "time": "24:10"}], "2": [{"to": "구로", "time": "24:30"}, {"to": "천안", "time": "23:02"}]},
        "saturday": {"2": [{"to": "구로", "time": "24:01"}]},
        "holiday": {"2": [{"to": "구로", "time": "23:55"}]}}},
    {"station_cd": "1709", "name": "군포", "line": "01호선", "last": {
        "weekday": {"1": [{"to": "구로", "time": "24:03"}], "2": [{"to": "천안", "time": "23:08"}]}}},
    {"station_cd": "9999", "name": "없음", "line": "01호선", "last": {}},
]
MASTER = [("1004", "노량진", "경부선", 37.514, 126.942), ("1709", "군포", "경부선", 37.3534, 126.9485),
          ("9999", "없음", "경부선", 37.0, 127.0)]


def _doc():
    return {"source": ["OA-21232", "OA-15492"], "subway": [
        {"name": "노량진", "lines": ["1", "9"], "lat": 37.514, "lng": 126.942, "last_train": None,
         "last_train_weekend": None, "last_trains": None, "station_ids": ["1004", "4117"]},
        {"name": "가락시장", "lines": ["3", "8"], "lat": 37.49, "lng": 127.11, "last_train": "00:54",
         "last_train_weekend": "23:59", "last_trains": [{"to": "잠실", "time": "00:54"}], "station_ids": ["340"]}]}


def test_latest_per_dest_skips_arrivals():
    rows = [{"SUBWAYENAME": "구로", "LEFTTIME": "24:07:30"}, {"SUBWAYENAME": "구로", "LEFTTIME": "23:54:00"},
            {"SUBWAYENAME": "인천", "LEFTTIME": "00:00:00"}, {"SUBWAYENAME": "천안", "LEFTTIME": "23:02:00"}]
    assert F.latest_per_dest(rows) == [{"to": "천안", "time": "23:02"}, {"to": "구로", "time": "24:07"}]


def test_merge_fills_missing_keeps_existing_and_adds_capital():
    doc = M.merge(_doc(), RAW, MASTER)
    nr, gr = doc["subway"]
    assert nr["last_source"] == "OA-109"
    assert nr["last_train"] == "00:30"                         # 24:30 → 00:30, 가장 늦은 방향
    assert [x["to"] for x in nr["last_trains"]] == ["천안", "청량리", "구로"]
    assert nr["last_trains_saturday"] == [{"to": "구로", "time": "00:01", "line": "1"}]
    assert nr["last_trains_weekend"][0]["time"] == "23:55"
    assert nr["last_by_line"]["1"]["source"] == "OA-109"
    assert gr["last_train"] == "00:54" and gr["last_source"] == "OA-15492" and "last_by_line" not in gr
    assert [c["name"] for c in doc["capital"]] == ["군포"]        # 서울 밖 + 자료 있는 역만
    assert doc["capital"][0]["lines"] == ["1"] and doc["capital"][0]["last_train"] == "00:03"
    assert "OA-109" in doc["source"]
    again = M.merge(doc, RAW, MASTER)                            # 다시 돌려도 같다
    assert again["subway"][0]["last_trains"] == nr["last_trains"]
    assert M.coverage(doc)["1"] == (1, 1) and M.coverage(doc)["9"] == (0, 1) and M.coverage(doc)["8"] == (1, 1)


def test_line_key():
    assert farhome.line_key("1호선") == "1"
    assert farhome.line_key("수인.분당선") == "수인분당"
    assert farhome.line_key("신분당선") == "신분당"
    assert farhome.line_key("경의중앙선") == "경의중앙"
    assert farhome.line_key("인천1호선") is None


def test_line_view_and_saturday():
    st = M.merge(_doc(), RAW, MASTER)["capital"][0]
    st["last_by_line"]["1"]["saturday"] = [{"to": "천안", "time": "22:50"}]
    st["last_by_line"]["1"]["holiday"] = [{"to": "천안", "time": "22:40"}]
    assert farhome.line_view(st, "경의중앙선") is None
    v = farhome.line_view(st, "1호선")
    wed = geo.parse_iso("2026-12-16T22:00:00+09:00")
    sat = geo.parse_iso("2026-12-19T22:00:00+09:00")
    sun = geo.parse_iso("2026-12-20T22:00:00+09:00")
    assert sorted(geo.hhmm(t) for _, t in homeplan.station_departures(v, wed)[0]) == ["00:03", "23:08"]
    assert [geo.hhmm(t) for _, t in homeplan.station_departures(v, sat)[0]] == ["22:50"]
    assert [geo.hhmm(t) for _, t in homeplan.station_departures(v, sun)[0]] == ["22:40"]


def test_chain_binding_uses_line_view(monkeypatch):
    st = M.merge(_doc(), RAW, MASTER)["capital"][0]           # 군포 1호선: 천안 방향 평일 23:08
    cheonan = {"name": "천안", "lat": 36.8101, "lng": 127.1464}
    monkeypatch.setattr(farhome, "find_station", lambda name: st if "군포" in str(name) else cheonan if "천안" in str(name) else None)
    sec = {"mode": "subway", "minutes": 30, "lines": ["수도권 1호선"], "start": "군포", "end": "천안",
           "path": [[36.8101, 127.1464]]}
    b = farhome.chain_binding([sec], geo.parse_iso("2026-12-16T21:00:00+09:00"))
    assert b["estimated"] is False and b["direction"] == "천안" and b["last_train"] == "23:08"
