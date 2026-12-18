"""놀거리·문화 정거장(#activities): 실제 장소 자료, 코스 섞기, 영업 시각·막차·미성년·취향 규칙, 가격·할인."""
from __future__ import annotations

import json
from pathlib import Path

from engine import activities, data, geo, router

ROOT = Path(__file__).resolve().parents[2]
EVENTS = {e["id"]: e for e in json.loads((ROOT / "data" / "events.json").read_text(encoding="utf-8"))}


def _req(eid, **kw):
    e = EVENTS[eid]
    return {"area": e["area"], "mode": "event", "event_id": eid, "start": e["end"], "party_size": 2,
            "budget_per_person": 50000, "prefs": [], "home": {"lat": 37.55, "lng": 127.03}, "gender": "F", **kw}


def _acts(pkg):
    return [s for s in pkg["stops"] if s.get("activity")]


def test_data_is_real_and_sourced():
    doc = json.loads((ROOT / "data" / "activities.json").read_text(encoding="utf-8"))
    rows = doc["places"]
    assert len(rows) >= 150
    for r in rows:
        assert r["name"] and "가상" not in r["name"]
        assert r["source"] in ("kakao_local", "seoul_open_data:culturalEventInfo")
        if r["kind"] in activities.KINDS:
            assert "price_pp" in r and "stay_min" in r and r.get("hours_source") in ("kind_default", "official", "open_24h")
        if r["kind"] in ("exhibit", "popup"):
            assert r["source_url"].startswith("http") and r["start_date"] <= "2026-12-31" and r["end_date"] >= "2026-12-18"
    kinds = {r["kind"] for r in rows}
    assert {"karaoke", "boardgame", "escape", "game", "bowling", "photo", "cinema", "walk"} <= kinds
    assert any(p.get("kind") == "karaoke" for p in data.pois("jamsil"))


def test_courses_mix_activities_but_not_every_alternative():
    hit = tot = 0
    for eid in ("ev-001", "ev-002", "ev-005", "ev-103", "ev-201", "ev-203"):
        pk = router.plan_packages(_req(eid), k=3)
        flags = [bool(_acts(p)) for p in pk]
        tot += len(flags)
        hit += sum(flags)
    assert 0.25 <= hit / tot <= 0.75, (hit, tot)


def test_activity_respects_hours_and_last_train():
    for eid in ("ev-001", "ev-005", "ev-201", "ev-203", "ev-103"):
        for p in router.plan_packages(_req(eid), k=3):
            for s in _acts(p):
                arr, dep = geo.parse_iso(s["arrive"]), geo.parse_iso(s["depart"])
                if s.get("last_entry"):
                    assert arr <= geo.parse_iso(s["last_entry"]), s["name"]
                if s.get("closes"):
                    assert dep <= geo.parse_iso(s["closes"]), s["name"]
                assert s["activity_label"] and s["kind_label"]
                it = s.get("item")
                if s["list_price"]:
                    assert it and it["package"] <= it["list"] and it["discount_rate"] <= activities.DISCOUNT_CAP


def test_minor_party_closes_karaoke_at_22():
    poi = {"kind": "karaoke"}
    t0 = geo.parse_iso("2026-12-18T21:00:00+09:00")
    _o, last, close = activities.window(poi, t0, minor=True)
    assert close.hour == 22 and last.hour == 22
    _o, last, close = activities.window(poi, t0)
    assert close.hour == 2 and close.date() > t0.date()


def test_taste_play_and_avoid():
    want = router.plan_packages(_req("ev-001", taste={"play": ["karaoke"]}), k=3)
    assert any(s["poi_kind"] == "karaoke" for p in want for s in _acts(p))
    none = router.plan_packages(_req("ev-001", taste={"avoid": ["activity"]}), k=3)
    assert not any(_acts(p) for p in none)
    nok = router.plan_packages(_req("ev-001", taste={"avoid": ["karaoke"]}), k=3)
    assert not any(s["poi_kind"] == "karaoke" for p in nok for s in _acts(p))


def test_dated_spots_only_inside_their_period():
    spot = {"kind": "exhibit", "start_date": "2026-12-11", "end_date": "2026-12-31"}
    assert activities.open_on(spot, geo.parse_iso("2026-12-18T21:00:00+09:00"))
    assert activities.open_on(spot, geo.parse_iso("2027-01-01T00:30:00+09:00"))   # 12-31 밤의 자정 넘김
    assert not activities.open_on(spot, geo.parse_iso("2027-01-01T21:00:00+09:00"))
    assert not activities.open_on(spot, geo.parse_iso("2026-12-10T21:00:00+09:00"))


def test_labels():
    assert activities.label({"poi_kind": "karaoke", "name": "i코인노래연습장"}, 60) == "코인노래방 1시간"
    assert activities.label({"poi_kind": "boardgame"}, 90) == "보드게임카페 1시간 30분"
    assert activities.unit_note("karaoke") == "1시간 기준"
