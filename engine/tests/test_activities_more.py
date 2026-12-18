"""놀거리 DB 확장(#662): 클라이밍·VR방·스크린야구·인형뽑기·공방·탁구장·루프탑 바와 얇은 동네 보강."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from engine import activities, nlp, router, tastefit

ROOT = Path(__file__).resolve().parents[2]
ROWS = json.loads((ROOT / "data" / "activities.json").read_text(encoding="utf-8"))["places"]
NEW = ("climbing", "vr", "screen_baseball", "crane", "craft", "pingpong")


def test_new_kinds_in_data_with_defaults():
    have = Counter(r["kind"] for r in ROWS)
    for k in NEW:
        assert have[k] >= 1, k
        d = activities.KINDS[k]
        assert d["ko"] and d["en"] and d["close"] and d["last"] and d["pp"] > 0 and d["stay"] > 0
    assert len(ROWS) >= 650
    roof = [r for r in ROWS if r.get("biz") == "루프탑"]
    assert len(roof) >= 5 and all(r["kind"] == "bar" and "rooftop" in r["tags"] for r in roof)


def test_every_kind_in_data_has_defaults_and_schema():
    ids = [r["id"] for r in ROWS]
    assert len(ids) == len(set(ids))
    for r in ROWS:
        assert r["kind"] in activities.KINDS or r["kind"] == "bar", r["kind"]
        assert not any(w in f"{r['name']} {r.get('category_name') or ''}" for w in ("폐업", "폐점", "휴업")), r["name"]
        if r["source"] == "kakao_local":
            assert r["id"].startswith("kakao:") and r.get("place_url") and r["lat"] and r["lng"]
            if r["kind"] in NEW:
                assert r["hours_source"] == "kind_default" and r["price_pp"] == activities.KINDS[r["kind"]]["pp"]


def test_play_kinds_cover_new_kinds():
    covered = {k for ks in activities.PLAY_KINDS.values() for k in ks}
    assert set(NEW) <= covered
    assert "crane" in activities.PLAY_KINDS["game"]
    assert set(activities.PLAY_KEYS) == set(tastefit.ALL_KEYS[tastefit.PLAY])


def test_thin_neighbourhoods_filled():
    near = Counter(r.get("near") for r in ROWS)
    for n in ("대학로", "잠실", "삼성·코엑스", "영등포", "방이·올림픽공원", "예술의전당·교대", "장충·충무로", "고척·구로", "한남·이태원"):
        assert near[n] >= 20, (n, near[n])


@pytest.mark.parametrize("kind,play", [("climbing", "climbing"), ("vr", "vr"), ("screen_baseball", "screen_baseball"),
                                        ("crane", "game"), ("craft", "craft"), ("pingpong", "pingpong")])
def test_engine_builds_package_with_new_kind(kind, play):
    found = False
    for area in ("jamsil", "mapo", "yeouido"):
        q = {"area": area, "mode": "daily", "start": "2026-12-18T18:00:00+09:00", "party_size": 2, "budget_per_person": 50000,
             "prefs": [], "home": {"lat": 37.55, "lng": 127.03}, "gender": "F", "taste": {"play": [play]}}
        for p in router.plan_packages(q, k=3):
            for s in p["stops"]:
                if s.get("poi_kind") == kind:
                    found = True
                    assert s["activity"] and s["activity_label"].startswith(activities.KINDS[kind]["ko"])
        if found:
            break
    assert found, kind


@pytest.mark.parametrize("text,key", [("성수에서 클라이밍 하고 싶어", "climbing"), ("홍대 VR 하고 싶어", "vr"), ("스크린야구 하고 싶어", "screen_baseball"),
                                      ("잠실 탁구 치고 싶어", "pingpong"), ("공방 원데이클래스 하고 싶어", "craft")])
def test_nlp_maps_new_play_words(text, key):
    assert nlp.parse_request(text, {"now": "2026-12-18T20:00:00+09:00"})["taste"]["play"] == [key]
