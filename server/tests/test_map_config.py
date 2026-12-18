"""카카오 지도 JS 키 배달 /api/config/map. 키가 없으면 null 이라 화면은 Leaflet 지도로 둔다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_key_from_env(client, monkeypatch):
    monkeypatch.setenv("KAKAO_JS_KEY", " js-test-key ")
    r = client.get("/api/config/map")
    assert r.status_code == 200
    assert r.json() == {"kakao_js_key": "js-test-key"}
    assert r.headers.get("cache-control") == "no-store"


@pytest.mark.parametrize("val", [None, "", "   "])
def test_missing_key_is_null(client, monkeypatch, val):
    if val is None:
        monkeypatch.delenv("KAKAO_JS_KEY", raising=False)
    else:
        monkeypatch.setenv("KAKAO_JS_KEY", val)
    assert client.get("/api/config/map").json() == {"kakao_js_key": None}
