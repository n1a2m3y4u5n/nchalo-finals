"""전국 장소 검색 /api/geo/search (#375). 카카오 호출은 모의로 바꾼다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import geo_search  # noqa: E402
from server.main import create_app  # noqa: E402

SECRET = "test-secret-key-abc123"
SEOMYEON = {"place_name": "서면역 부산1호선", "road_address_name": "부산 부산진구 중앙대로 지하 730",
            "address_name": "부산 부산진구 부전동 573-1", "x": "129.059", "y": "35.1578"}


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", SECRET)
    geo_search.clear_cache()
    yield
    geo_search.clear_cache()


def stub(monkeypatch, keyword=(), address=(), boom=False):
    calls = []

    def fake(url, params, key, timeout):
        calls.append((url, dict(params)))
        assert key == SECRET and timeout <= 3.0
        if boom:
            raise TimeoutError("slow")
        return {"documents": list(keyword if "keyword" in url else address)}
    monkeypatch.setattr(geo_search, "_http_get", fake)
    return calls


def test_keyword_rows_compact_and_cached(app, monkeypatch):
    calls = stub(monkeypatch, keyword=[SEOMYEON, {"place_name": "범위 밖", "x": "140", "y": "50"}])
    c = TestClient(app)
    r = c.get("/api/geo/search", params={"q": "  서면  "})
    assert r.status_code == 200
    body = r.json()
    assert body["q"] == "서면"
    assert body["items"] == [{"name": "서면역 부산1호선", "addr": "부산 부산진구 중앙대로 지하 730",
                              "lat": 35.1578, "lng": 129.059}]
    c.get("/api/geo/search", params={"q": "서면"})
    assert len(calls) == 1                       # 캐시
    assert SECRET not in r.text


def test_address_fallback(app, monkeypatch):
    addr = {"address_name": "대전 서구 둔산동 1420", "x": "127.3845", "y": "36.3504",
            "road_address": {"address_name": "대전 서구 둔산로 100", "building_name": "대전광역시청"}}
    calls = stub(monkeypatch, keyword=[], address=[addr])
    items = TestClient(app).get("/api/geo/search", params={"q": "둔산로 100"}).json()["items"]
    assert [u for u, _ in calls] == [geo_search.KEYWORD_URL, geo_search.ADDRESS_URL]
    assert items[0]["name"] == "대전광역시청" and items[0]["addr"] == "대전 서구 둔산로 100"


def test_failure_and_no_key_are_empty(app, monkeypatch):
    stub(monkeypatch, boom=True)
    assert TestClient(app).get("/api/geo/search", params={"q": "해운대"}).json()["items"] == []
    geo_search.clear_cache()
    monkeypatch.delenv("KAKAO_REST_API_KEY")
    calls = stub(monkeypatch, keyword=[SEOMYEON])
    assert TestClient(app).get("/api/geo/search", params={"q": "서면"}).json()["items"] == []
    assert calls == []


def test_query_limits(app, monkeypatch):
    calls = stub(monkeypatch, keyword=[SEOMYEON])
    c = TestClient(app)
    assert c.get("/api/geo/search", params={"q": " "}).json()["items"] == []
    assert c.get("/api/geo/search", params={"q": "가" * 300}).status_code == 422
    c.get("/api/geo/search", params={"q": "나" * 100})
    assert len(calls[-1][1]["query"]) == geo_search.MAX_Q


def test_name_match_first(app, monkeypatch):
    far = {"place_name": "순천자연휴양림", "address_name": "전남 순천시 서면 운평리", "x": "127.47", "y": "35.04"}
    stub(monkeypatch, keyword=[far, SEOMYEON])
    items = TestClient(app).get("/api/geo/search", params={"q": "서면"}).json()["items"]
    assert items[0]["name"].startswith("서면")


def test_station_retry_when_no_name_match(app, monkeypatch):
    far = {"place_name": "순천자연휴양림", "address_name": "전남 순천시 서면 운평리", "x": "127.47", "y": "35.04"}
    calls = []

    def fake(url, params, key, timeout):
        calls.append(params["query"])
        return {"documents": [SEOMYEON] if params["query"] == "서면역" else [far]}
    monkeypatch.setattr(geo_search, "_http_get", fake)
    items = TestClient(app).get("/api/geo/search", params={"q": "서면"}).json()["items"]
    assert calls == ["서면", "서면역"]
    assert items[0]["name"].startswith("서면역") and items[1]["name"] == "순천자연휴양림"


def test_near_radius_search(app, monkeypatch):
    """lat·lng 를 주면 카카오에 x·y·radius·sort=distance 로 묻고, 가까운 순 그대로 돌려준다(#717)."""
    far = {"place_name": "배스킨라빈스 먼점", "road_address_name": "서울 송파구", "x": "127.12", "y": "37.52"}
    near = {"place_name": "배스킨라빈스 방이시장점", "road_address_name": "서울 송파구 오금로17길 17", "x": "127.1146", "y": "37.5125"}
    calls = stub(monkeypatch, keyword=[near, far])
    c = TestClient(app)
    r = c.get("/api/geo/search", params={"q": "배스킨라빈스", "lat": 37.51171, "lng": 127.11341, "radius": 900})
    assert r.status_code == 200
    assert [x["name"] for x in r.json()["items"]] == ["배스킨라빈스 방이시장점", "배스킨라빈스 먼점"]
    p = calls[0][1]
    assert (p["y"], p["x"], p["radius"], p["sort"]) == (37.5117, 127.1134, 900, "distance")
    c.get("/api/geo/search", params={"q": "배스킨라빈스"})  # 좌표 없는 검색은 캐시를 나눠 쓴다
    assert len(calls) >= 2
    assert c.get("/api/geo/search", params={"q": "x", "lat": 37.5, "lng": 127.1, "radius": 10}).status_code == 422
