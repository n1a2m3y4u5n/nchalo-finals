"""lang=en 응답에 한글이 남지 않는지(#93). 한국어 출력은 그대로인지도 함께 본다."""
from __future__ import annotations

import re
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import create_app  # noqa: E402

HANGUL = re.compile(r"[가-힣]")
SKIP_KEYS = {"name_ko", "title_ko", "real_place"}  # 원문 보존용 필드, 실제 가게(고유명사·인허가 업종)는 한글 그대로


def hangul_paths(o, path=""):
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in SKIP_KEYS:
                out += hangul_paths(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += hangul_paths(v, f"{path}[{i}]")
    elif isinstance(o, str) and HANGUL.search(o):
        out.append(f"{path}={o[:40]}")
    return out


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("NCHALO_DB_PATH", str(tmp_path_factory.mktemp("db") / "t.db"))
    try:
        yield create_app()
    finally:
        mp.undo()


def _plan(c, lang):
    r = c.post("/api/plan", json={"area": "jamsil", "mode": "event", "event_id": "ev-001", "lang": lang,
                                  "home": {"lat": 37.56, "lng": 126.826, "name": "마곡역"}})
    assert r.status_code == 200, r.text
    d = r.json().get("data") or r.json()
    return d


def test_plan_en_has_no_hangul(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    en = _plan(c, "en")
    assert hangul_paths(en["packages"]) == []
    pk = en["packages"][0]
    assert pk["title"] == pk["title_en"] and HANGUL.search(pk["title_ko"])
    shops = [s["name"] for s in pk["stops"] if s.get("kind") == "alley"]
    assert shops and all(n and "virtual" not in n.lower() for n in shops)
    assert pk["stops"][-1]["name"] == "Magok Station"
    assert pk["ride_home"].get("direction") is None or pk["ride_home"]["direction"] in ("West", "East", "North", "South", "Northwest", "Northeast", "Southwest", "Southeast")
    assert not any(s.get("virtual") for s in pk["stops"] if s.get("kind") == "alley")


def test_plan_ko_unchanged(app):
    c = TestClient(app)
    ko = _plan(c, "ko")
    pk = ko["packages"][0]
    shops = [s["name"] for s in pk["stops"] if s.get("kind") == "alley"]
    assert shops and all(n and "가상" not in n for n in shops)
    assert HANGUL.search(pk["title"]) and (pk["ride_home"].get("direction") is None or pk["ride_home"]["direction"].endswith("쪽"))
    assert not any("가정치" in a for a in pk["assumptions"])


def test_booking_en_title_and_home(app):
    c = TestClient(app)
    c.post("/api/session", json={})
    en = _plan(c, "en")
    got = None
    for pk in en["packages"]:
        r = c.post("/api/bookings", json={"plan_id": en["plan_id"], "package_id": pk["id"], "party_size": 1, "nickname": "a"})
        if r.status_code == 201:
            got = (r.json().get("data") or r.json())
            break
    assert got, "예약 가능한 패키지가 없다"
    assert hangul_paths(got["package"]) == []
    assert got["package"]["home"]["name"] == "Magok Station"
    assert "virtual" not in got["package"]["stops"][0]["name"].lower()


def test_shop_name_en_unit():
    from server.booking import shop_name
    s = {"alley_name": "한성백제역 3번", "poi_kind": "restaurant", "ref": "x1"}
    en, ko = shop_name(s, "en"), shop_name(s)
    assert not HANGUL.search(en) and "virtual" not in en and "Exit 3" in en
    assert ko.endswith("호") and "가상" not in ko
    assert en.split("#")[1].split()[0] == ko.split()[-1][:2]


def test_preference_labels_en():
    from server.preference import DEMO_PARTIES, FEATURE_EN, FEATURE_KO, HONESTY_EN, party_label
    assert set(FEATURE_EN) == set(FEATURE_KO)
    assert not HANGUL.search(HONESTY_EN)
    for p in DEMO_PARTIES:
        assert not HANGUL.search(party_label(p, "en")) and HANGUL.search(party_label(p, "ko"))
    assert not any(HANGUL.search(v) for v in FEATURE_EN.values())
