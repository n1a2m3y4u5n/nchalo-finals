"""#649: 상담 흐름 — 시간 질문 빠른 답, 금주·아이 동반 때 술집 권하지 않기, 같은 질문 되풀이 끊기, 막차는 패키지 home_plan 하나."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from server.ai import compact_package, ask_of
from server.slots import SLOT_OPTIONS, alcohol_free, options_for, slot_state
from server.tonight import starter_suggestions


def msgs(*texts):
    out = []
    for i, t in enumerate(texts):
        out.append(SimpleNamespace(role="user", content=t))
        out.append(SimpleNamespace(role="assistant", content="질문"))
    return out[:-1]


@pytest.fixture(scope="module")
def deps():
    from fastapi.testclient import TestClient
    from server.main import create_app
    app = create_app()
    TestClient(app)
    return SimpleNamespace(st=app.state.nchalo, booking_store=None)


def test_time_options_are_times_not_moods():
    for lang in ("ko", "en"):
        opts = SLOT_OPTIONS[lang]["time"][1]
        assert not any(w in " ".join(opts) for w in ("술집", "bar", "카페"))
    assert "11시 전에 집에 가요" in SLOT_OPTIONS["ko"]["time"][1]


def test_alcohol_free_state(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 술집은 빼고 조용한 곳"))
    assert st.req["no_alcohol"] is True and "술" not in (st.req.get("prefs") or [])
    assert alcohol_free(st.req)
    st = slot_state(deps, msgs("아이 둘 포함 네 명이서 공연 없이"))
    assert st.req["party_ages"] == {"adult": 2, "teen": 0, "child": 2} and alcohol_free(st.req)


def test_no_bar_suggestions_when_alcohol_free(deps):
    body = SimpleNamespace(lang="ko", home=None, home_name=None, messages=msgs("술 없는 간식 먹을래요"))
    st = slot_state(deps, body.messages)
    texts = starter_suggestions(None, st, body)
    assert texts and not any("술집" in t or "한잔" in t for t in texts)
    st2 = slot_state(deps, msgs("공연 없이 둘이서 놀고 싶어요"))
    st2.req.pop("no_alcohol", None)
    assert any("술집" in t for t in starter_suggestions(None, st2, body))


def test_prefs_pills_without_bars_when_alcohol_free(deps):
    st = slot_state(deps, msgs("공연 없이 아이 둘 포함 네 명 1인 3만원 지금부터 3시간", "마곡 대중교통"))
    assert st.next_slot == "prefs"
    _, opts = options_for(st, "ko")
    assert not any("술" in o for o in opts)


def test_repeated_question_is_dropped_after_two_misses(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원", "둘이서 조용한 술집", "음 글쎄", "그냥요"))
    assert "time" in st.waived and st.next_slot != "time"


def test_now_start_answer_fills_start(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원", "지금부터 3시간"))
    assert "time" in st.filled and st.req.get("start") and st.req["duration_min"] == 180


def test_home_by_answer_fills_time(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원", "11시 전에 집에 가요"))
    assert "time" in st.filled and st.req.get("home_by", "").endswith("+09:00")


def test_home_place_question_has_no_mood_options(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원 8시부터 3시간 대중교통"))
    assert st.next_slot == "home" and st.home_mode_said
    out = ask_of(st, "ko", ["둘이서 조용한 술집"])
    assert out["options"] == []


def test_compact_package_carries_home_plan():
    pkg = {"id": "x", "ride_home": {"home_plan": {"mode": "subway", "station": "석촌", "last_train": "23:47",
                                                   "leave_by": "2026-12-18T23:20:00+09:00", "direction": "잠실"}}}
    hp = compact_package(pkg)["home_plan"]
    assert (hp["station"], hp["last_train"], hp["leave_by"]) == ("석촌", "23:47", "23:20")
