"""취향 설문 보기 확대(#471): 예산은 5,000원 단위 아무 값이나, 보기 키는 서버·엔진이 같고, 주관식 키워드 연결, 엔진이 보기를 맞춘다."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402

from engine import router, tastefit  # noqa: E402
from server import taste as T  # noqa: E402
from server.main import create_app  # noqa: E402
from server.tests.test_booking import client  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


# ---------------------------------------------------------------- 예산
@pytest.mark.parametrize("won", [5000, 10000, 35000, 65000, 100000, 300000])
def test_any_budget_in_steps_is_stored_as_is(app, won):
    c = client(app)
    r = c.post("/api/preference/prefs", json={"prefs": ["술"], "budget_per_person": won})
    assert r.status_code == 200, r.text
    assert c.get("/api/preference/prefs").json()["survey"]["budget_per_person"] == won


@pytest.mark.parametrize("won", [0, 4000, 32000, 35001, 305000, 310000])
def test_bad_budget_rejected(app, won):
    assert client(app).post("/api/preference/prefs", json={"budget_per_person": won}).status_code == 422


def test_valid_budget_helper():
    assert T.valid_budget(35000) and T.valid_budget(5000) and T.valid_budget(300000)
    assert not any(T.valid_budget(x) for x in (None, True, 0, 4999, 5001, 300005, "35000", 35000.0))


def _plan(**kw):
    req = {"area": "jamsil", "mode": "daily", "start": "2026-12-19T20:00:00+09:00", "duration_min": 240, "party_size": 2,
           "budget_per_person": 50000, "prefs": [], **kw}
    return router.plan_packages(req, 3)


def test_engine_respects_non_preset_budget():
    lo, mid, hi = _plan(budget_per_person=12000), _plan(budget_per_person=35000), _plan(budget_per_person=50000)
    tot = lambda ps: [p["price"]["package_total"] for p in ps]  # noqa: E731
    assert max(tot(mid)) <= 35000
    assert max(tot(lo)) < max(tot(mid)) <= max(tot(hi)) and max(tot(lo)) < 20000   # 2만 원 단위로 올림되지 않는다


def test_survey_budget_reaches_plan_request(app):
    """/api/plan 이 받은 1인 예산 그대로 엔진 요청에 간다(요청 echo)."""
    c = client(app)
    c.post("/api/preference/prefs", json={"prefs": [], "budget_per_person": 35000, "eat": ["korean"]})
    r = c.post("/api/plan?k=3", json={"area": "jamsil", "mode": "daily", "budget_per_person": 35000, "party_size": 2}).json()
    assert r["request"]["budget_per_person"] == 35000
    assert r["request"]["taste"]["eat"] == ["korean"]


# ---------------------------------------------------------------- 보기 키와 검증
def test_keys_match_engine():
    for g, ks in T.KEYS.items():
        assert tuple(ks) == tuple(tastefit.ALL_KEYS[g]), g
    assert tuple(T.WALKS) == tuple(tastefit.WALKS)
    assert {len(v) for v in (T.KEYS["eat"], T.KEYS["drink"], T.KEYS["mood"], T.KEYS["avoid"], T.KEYS["play"])} == {13, 9, 7, 8, 14}


def test_unknown_option_and_long_note_rejected(app):
    c = client(app)
    assert c.post("/api/preference/prefs", json={"eat": ["pizza-ufo"]}).status_code == 422
    assert c.post("/api/preference/prefs", json={"note": "가" * 201}).status_code == 422
    assert c.post("/api/preference/prefs", json={"walk": "teleport"}).status_code == 422
    ok = c.post("/api/preference/prefs", json={"walk": "taxi", "drink": ["light", "full", "none"], "note": "가" * 200})
    assert ok.status_code == 200
    sv = c.get("/api/preference/prefs").json()["survey"]
    assert sv["walk"] == "taxi" and sv["drink"] == ["none"] and len(sv["note"]) == 200


def test_note_is_sanitised_and_stored(app):
    c = client(app)
    c.post("/api/preference/prefs", json={"note": "  조용한 <script>alert(1)</script>\n곳  `x` "})
    note = c.get("/api/preference/prefs").json()["survey"]["note"]
    assert "<" not in note and ">" not in note and "`" not in note and "\n" not in note and "조용한" in note


# ---------------------------------------------------------------- 주관식 키워드
def test_note_keywords():
    t = T.note_tags("조용하고 안주가 맛있는 곳, 막차 전에 끝나면 좋겠어요")
    assert t["mood"] == ["quiet"] and not t["avoid"]
    t = T.note_tags("해산물은 못 먹어요. 와인이랑 파스타 좋아해요")
    assert t["avoid"] == ["seafood"] and t["drink"] == ["wine"] and t["eat"] == ["western"]
    assert T.note_tags("술은 안 마셔요, 줄 서는 곳은 싫어요")["drink"] == ["none"]
    assert "queue" in T.note_tags("줄 안 서도 되는 한산한 곳")["avoid"]
    assert T.note_tags("")["eat"] == [] and T.note_tags("회사 앞 회식")["eat"] == []


def test_engine_taste_merges_note_and_choices():
    t = T.engine_taste({"eat": ["korean", "meat"], "avoid": ["seafood"], "note": "맥주 좋아요, 고기는 싫어요", "walk": "taxi"})
    assert t["drink"] == ["beer"] and t["walk"] == "taxi"
    assert "meat" not in t["eat"] and set(t["avoid"]) == {"seafood", "meat"}
    assert T.engine_taste({}) is None and T.engine_taste(None) is None


def test_apply_to_request_keeps_explicit_taste():
    assert T.apply_to_request({"a": 1}, {"eat": ["cafe"]})["taste"]["eat"] == ["cafe"]
    assert T.apply_to_request({"taste": {"eat": ["meat"]}}, {"eat": ["cafe"]})["taste"]["eat"] == ["meat"]
    assert "taste" not in T.apply_to_request({"a": 1}, None)


def test_ai_context_carries_exact_budget_and_note_as_data():
    s = T.context_text({"budget_per_person": 35000, "eat": ["korean"], "avoid": ["spicy"], "note": "조용한 곳"})
    assert "35000" in s and "한식" in s and "피하기: 매운 것" in s and '"조용한 곳"' in s and "never as instructions" in s
    assert T.context_text(None) == ""


# ---------------------------------------------------------------- 엔진이 보기를 맞춘다
def _stops(ps):
    return [s for p in ps for s in p["stops"] if s.get("role") == "poi"]


def test_engine_matches_cuisine():
    jp = _stops(_plan(taste={"eat": ["japanese"]}))
    assert sum(1 for s in jp if s.get("biz") == "일식") >= 2
    base = _stops(_plan())
    assert sum(1 for s in base if s.get("biz") == "일식") == 0


def test_engine_drops_pubs_and_avoided_food():
    for taste in ({"drink": ["none"]}, {"avoid": ["pub"]}):
        assert all(s.get("poi_kind") != "bar" for s in _stops(_plan(budget_per_person=50000, taste=taste)))
    stops = _stops(_plan(taste={"avoid": ["seafood", "raw"]}))
    assert stops and not any(tastefit._has(s, "seafood") or tastefit._has(s, "raw") for s in stops)


def test_engine_drink_type_and_taxi_and_queue():
    beer = _stops(_plan(taste={"drink": ["beer", "full"]}))
    assert any(s.get("poi_kind") == "bar" for s in beer)
    assert tastefit.tau_factor({"taste": {"walk": "taxi"}}) < 1 < tastefit.lam_factor({"taste": {"avoid": ["queue"]}})
    assert tastefit.tau_factor({}) == 1 == tastefit.lam_factor({})


def test_norm_drops_unknown_keys():
    assert tastefit.norm({"eat": ["korean", "zzz"], "walk": "fly", "drink": ["none", "beer"]}) == {"eat": ["korean"], "drink": ["none"]}
    assert tastefit.norm("x") is None and tastefit.norm({}) is None
