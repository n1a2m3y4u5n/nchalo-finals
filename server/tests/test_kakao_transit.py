"""#483 카카오맵 대중교통(ODsay 다음 길찾기). 실제 응답은 키 활성화 전이라 카카오 개발자 문서의 필드 이름으로 만든 응답으로 시험한다."""
from server import kakao_transit as kt

JAMSIL = (37.5150, 127.0719)
MAGOK = (37.5600, 126.8250)

OK = {"status": "OK", "routes": [{"properties": {"type": "BUS_AND_SUBWAY", "totalDistance": 27500, "totalTime": 4500,
                                                  "transfers": 1, "fare": {"value": 1950}},
      "steps": [
          {"properties": {"type": "WALKING", "distance": 400, "time": 360}},
          {"properties": {"type": "SUBWAY", "distance": 20000, "time": 2700, "stops": [{"name": "잠실"}, {"name": "선릉"}, {"name": "당산"}],
                          "vehicles": [{"type": "", "name": "2호선"}]},
           "path": {"points": [[127.1002, 37.5133], [127.049, 37.5045], [126.9025, 37.534]]}},
          {"properties": {"type": "BUS", "distance": 6500, "time": 1200, "stops": [{"name": "당산역"}, {"name": "마곡엠밸리"}],
                          "vehicles": [{"type": "지선", "name": "6642"}]},
           "path": {"points": [[126.9025, 37.534], [126.826, 37.561]]}},
          {"properties": {"type": "WALKING", "distance": 200, "time": 240}}]}]}


def setup_function(_):
    kt.reset()


def test_parse():
    p = kt.parse(OK)["paths"][0]
    assert p["source"] == "kakao" and p["total_min"] == 75.0 and p["fare_won"] == 1950
    assert [s["mode"] for s in p["sections"]] == ["walk", "subway", "bus", "walk"]
    sub, bus = p["sections"][1], p["sections"][2]
    assert sub["lines"] == ["2호선"] and sub["start"] == "잠실" and sub["end"] == "당산" and sub["stations"] == 2
    assert sub["path"][0] == [37.5133, 127.1002]           # [위도, 경도]로 뒤집음
    assert bus["lines"] == ["6642"] and bus["bus_type"] == 12 and bus["minutes"] == 20.0
    assert p["first"] == "잠실" and p["last"] == "마곡엠밸리"


def test_not_ok_is_none():
    assert kt.parse({"status": "NO_RESULTS"}) is None
    assert kt.parse({"status": "OK", "routes": [{"properties": {"totalTime": 60}, "steps": []}]}) is None


def test_params_lng_lat_and_cache():
    seen = []

    def get(params):
        seen.append(params)
        return OK
    s = kt.make_search(get, limit=10)
    assert s(JAMSIL, MAGOK) and s(JAMSIL, MAGOK)
    assert len(seen) == 1 and seen[0]["start_x"].startswith("127.07") and seen[0]["start_y"].startswith("37.51")


def test_denied_pauses():
    n = []

    def get(_):
        n.append(1)
        raise kt.Denied("403")
    s = kt.make_search(get, limit=10)
    assert s(JAMSIL, MAGOK) is None and s((37.5, 127.0), MAGOK) is None
    assert len(n) == 1 and kt.status()["reason"] == "denied"


def test_limit_and_failures():
    n = []

    def boom(_):
        n.append(1)
        raise TimeoutError
    s = kt.make_search(boom, limit=2)
    for i in range(5):
        s((37.5 + i / 100, 127.0), MAGOK)
    assert len(n) == 2


def test_quota_out_pauses_until_midnight():
    n = []

    def get(_):
        n.append(1)
        raise kt.QuotaOut("-10")
    s = kt.make_search(get, limit=10)
    assert s(JAMSIL, MAGOK) is None and s((37.5, 127.0), MAGOK) is None
    assert len(n) == 1 and kt.status()["reason"] == "quota"


def test_zero_walk_dropped_and_express_marked():
    j = {"status": "OK", "routes": [{"properties": {"totalTime": 2000, "fare": {"value": 1650}}, "steps": [
        {"properties": {"type": "SUBWAY", "time": 350, "distance": 3000, "stops": [{"name": "한성백제"}, {"name": "석촌"}],
                        "vehicles": [{"type": "일반", "name": "9호선"}]}, "path": {"points": [[127.1, 37.51], [127.1, 37.5]]}},
        {"properties": {"type": "WALKING", "time": 0, "distance": 0}},
        {"properties": {"type": "SUBWAY", "time": 1640, "distance": 15000, "stops": [{"name": "석촌"}, {"name": "여의도"}],
                        "vehicles": [{"type": "급행", "name": "9호선"}]}, "path": {"points": [[127.1, 37.5], [126.92, 37.52]]}}]}]}
    secs = kt.parse(j)["paths"][0]["sections"]
    assert [s["mode"] for s in secs] == ["subway", "subway"]
    assert secs[0]["lines"] == ["9호선"] and secs[1]["lines"] == ["9호선(급행)"]


# ---- 실제 카카오 응답(2026-12-18, 좌표만 줄임)으로 본 #495 ----
import json as _json
from pathlib import Path as _Path

REAL = _json.loads((_Path(__file__).parent / "fixtures" / "kakao_transit_real.json").read_text(encoding="utf-8"))
BLUESQUARE, JEONGJA = (37.5408, 127.0020), (37.3670, 127.1080)
HYEHWA, JEONGNEUNG = (37.5822, 127.0019), (37.6060, 127.0130)


def test_real_subway_routes_first_even_when_bus_comes_first():
    """블루스퀘어→정자: 응답 앞 8개가 광역버스라 예전에는 지하철 경로가 하나도 남지 않았다."""
    paths = kt.parse(REAL["p4_bluesquare_jeongja"], BLUESQUARE, JEONGJA)["paths"]
    first = [s for s in paths[0]["sections"] if s["mode"] != "walk"]
    assert [(s["lines"][0], s["start"], s["end"], s["stations"]) for s in first] == [
        ("6호선", "한강진", "약수", 2), ("3호선", "약수", "신사", 4), ("신분당선", "신사", "정자", 8)]
    assert all(s["mode"] == "subway" for p in paths for s in p["sections"] if s["mode"] != "walk")
    assert [s["direction"] for s in first] == ["신내", "오금", "광교"]


def test_real_route_gets_first_and_last_walk():
    """카카오 steps 에는 출발지→혜화역, 정릉역→집 도보가 없다(totalTime 에만 있음)."""
    p = kt.parse(REAL["p2_hyehwa_jeongneung"], HYEHWA, JEONGNEUNG)["paths"][0]
    assert p["sections"][-1]["mode"] == "walk" and p["sections"][-1]["minutes"] > 3     # 정릉역 → 집 약 400m
    assert sum(s["minutes"] for s in p["sections"]) <= p["total_min"] + 0.5
    rides = [s for s in p["sections"] if s["mode"] == "subway"]
    assert [(s["lines"][0], s["direction"]) for s in rides] == [("4호선", "진접"), ("우이신설", "북한산우이")]


def test_parse_without_points_keeps_old_shape():
    assert [s["mode"] for s in kt.parse(OK)["paths"][0]["sections"]] == ["walk", "subway", "bus", "walk"]


def _curve():
    """긴 직선 → 급한 모서리 → 긴 직선, 점 3000개. 모서리 꼭짓점이 번호 간격에 걸리지 않게 잡았다(선로의 급한 굽이)."""
    pts = [[37.5 + i * 1e-4, 127.0] for i in range(1511)]
    ey, ex = pts[-1]
    pts += [[ey - i * 0.6e-4, ex + i * 1e-4] for i in range(1, 1490)]
    return pts


def test_thin_keeps_shape_not_index():
    """번호 간격 솎기는 굽이를 건너뛰었다(신촌에서 148m 벗어남). 모양 기준으로 줄이면 어느 점도 15m 넘게 벗어나지 않는다."""
    pts = _curve()
    out = kt._thin(pts)
    assert len(out) <= kt.MAX_POINTS and out[0] == pts[0] and out[-1] == pts[-1]
    worst = max(min(kt._perp_m(p, a, b) for a, b in zip(out, out[1:])) for p in pts)
    assert worst < 5
    step = (len(pts) - 1) / (kt.MAX_POINTS - 1)
    old = [pts[round(i * step)] for i in range(kt.MAX_POINTS)]
    old_worst = max(min(kt._perp_m(p, a, b) for a, b in zip(old, old[1:])) for p in pts)
    assert old_worst > worst


def test_thin_short_path_untouched():
    pts = [[37.5, 127.0], [37.51, 127.01], [37.52, 127.03]]
    assert kt._thin(pts) == pts
