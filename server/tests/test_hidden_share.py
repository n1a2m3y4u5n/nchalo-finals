"""콘솔 개요 숨은 핫플 비중(#651): 읽기 전용·추정 표시."""
from fastapi.testclient import TestClient

from server.main import create_app


def test_hidden_share_estimate():
    c = TestClient(create_app())
    r = c.get("/api/console/hidden-share?area=jamsil")
    assert r.status_code == 200
    d = r.json()
    assert d["estimate"] is True and "추정" in d["basis"]
    assert 0 <= d["guest_share"] <= 1 and 0 <= d["spend_share"] <= 1
    assert d["scenario"]["samples"] > 0
    assert c.get("/api/console/hidden-share?area=nowhere").status_code == 404
