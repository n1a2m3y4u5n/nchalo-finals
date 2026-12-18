"""서울 버스 노선 좌표(15000193): 문서 모양 응답으로 해석·자르기·미승인 대체·캐시를 본다(네트워크 없음)."""
import json
from pathlib import Path

import pytest

from server import bus_route_path as brp

FX = json.loads((Path(__file__).parent / "fixtures" / "seoul_bus_route_path_143.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("BUS_ROUTE_CACHE_PATH", "off")
    brp.reset()
    yield
    brp.reset()


def test_norm_no():
    assert brp.norm_no("143번") == "143"
    assert brp.norm_no("N31(심야)") == "N31"
    assert brp.norm_no("9401-1") == "9401-1"
    assert brp.norm_no("9302하남") == "9302"
    assert brp.norm_no("간선 340") == "340"
    assert brp.norm_no("340번") == "340"


def test_pick_route_exact_number_only():
    rows = brp.check(FX["getBusRouteList"])
    assert brp.pick_route(rows, "143번") == "100100022"
    assert brp.pick_route(rows, "43") is None                    # 1143·143 에 섞이지 않는다


def test_parse_and_slice():
    full = brp.parse_path(brp.check(FX["getRoutePath"]))
    assert len(full) == 106
    board, alight = full[10], full[90]
    seg = brp.slice_path(full, board, alight)
    assert seg[0] == board and seg[-1] == alight and len(seg) >= 80
    assert brp.slice_path(full, [37.40, 127.20], alight) is None   # 탄 곳이 노선에서 멀면 다른 노선


def test_lookup_fetches_once_and_caches():
    calls = []

    def get_json(url, params):
        calls.append(url)
        return FX["getBusRouteList"] if url == brp.LIST_URL else FX["getRoutePath"]
    line = brp.make_lookup(get_json, limit=10)
    full = brp.parse_path(brp.check(FX["getRoutePath"]))
    out = line("143번", [full[5], full[60], full[100]])
    assert out and len(out) > 90
    assert calls == [brp.LIST_URL, brp.PATH_URL]
    assert line("143", [full[20], full[50]])
    assert len(calls) == 2                                      # 노선 ID·좌표는 캐시


def test_not_approved_falls_back_quietly():
    calls = []

    def get_json(url, params):
        calls.append(url)
        return FX["not_approved"]
    line = brp.make_lookup(get_json, limit=10)
    assert line("143", [[37.58, 127.0], [37.6, 127.01]]) is None
    assert brp.status()["blocked"] and brp.status()["reason"] == "not_approved"
    assert line("143", [[37.58, 127.0], [37.6, 127.01]]) is None
    assert len(calls) == 1                                      # 막힌 동안 다시 묻지 않는다


def test_gyeonggi_number_is_none():
    line = brp.make_lookup(lambda url, params: FX["getBusRouteList"], limit=10)
    assert line("8100", [[37.5, 127.0], [37.4, 127.1]]) is None


GG_LIST = {"response": {"msgHeader": {"resultCode": 0}, "msgBody": {"busRouteList":   # 하나면 dict 로 온다
    {"routeId": 234001476, "routeName": "M2323", "routeTypeName": "직행좌석형시내버스"}}}}
GG_LINE = {"response": {"msgHeader": {"resultCode": 0}, "msgBody": {"busRouteLineList":
    [{"lineSeq": i + 1, "x": 127.10 + i * 0.001, "y": 37.50 + i * 0.0005} for i in range(60)]}}}


def test_gyeonggi_v2_when_not_in_seoul_list():
    seoul, gg = [], []

    def get_json(url, params):
        seoul.append(url)
        return {"msgHeader": {"headerCd": "4"}, "msgBody": {"itemList": None}}

    def get_gg(url, params):
        gg.append((url, params))
        return GG_LIST if url == brp.GG_LIST_URL else GG_LINE
    line = brp.make_lookup(get_json, limit=10, get_gg=get_gg)
    out = line("M2323", [[37.5025, 127.105], [37.52, 127.14]])
    assert out and len(out) > 30
    assert gg[0] == (brp.GG_LIST_URL, {"keyword": "M2323"}) and gg[1] == (brp.GG_LINE_URL, {"routeId": "234001476"})
    assert line("M2323", [[37.5025, 127.105], [37.52, 127.14]])
    assert len(seoul) == 1 and len(gg) == 2                   # 캐시
