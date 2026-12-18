"""퇴장 파동을 패키지에 배정(#688)."""
from __future__ import annotations

from engine import exit_pkg, geo, router


def _plan(ev):
    return router.plan_packages({"mode": "event", "event_id": ev, "area": "jamsil"}, k=3)


def test_waves_assigned_and_spread():
    ps = _plan("ev-002")
    ews = [p.get("exit_wave") for p in ps]
    assert all(ews), ews
    assert len({e["wave"] for e in ews}) > 1            # 세 패키지가 모두 1파로 나가지 않는다
    for p, e in zip(ps, ews):
        assert e["offset_min"] <= exit_pkg.MAX_WAVE_OFFSET
        assert e["station"] and e["capacity"] >= exit_pkg.MIN_WAVE_CAP
        assert p["stops"][0]["depart"] == e["leave_at"]  # 첫 구간은 파동 시각에 출발
        assert p["dispersion"]["start_offset_min"] == e["offset_min"]   # 분산 지연 = 파동 지연(겹쳐 더하지 않음)
        last = [s for s in p["stops"] if s.get("kind") != "home"][-1]
        assert geo.minutes_between(geo.parse_iso(last["arrive"]), geo.parse_iso(last["depart"])) >= exit_pkg.MIN_LAST_DWELL
        if e["wave"] == 1:
            assert not e["reward_won"]
        assert any(str(x).startswith("퇴장 순서:") for x in p["explain"])


def test_waves_capacity_assumption():
    sch = exit_pkg.schedule_for({"id": "ev-002", "venue_code": "POI109", "attendance": 11000,
                                 "end": "2026-12-18T21:00:00+09:00"})
    ws = sch["waves"]
    assert [w["wave"] for w in ws] == list(range(1, len(ws) + 1))
    assert sorted(w["offset_min"] for w in ws) == [w["offset_min"] for w in ws]
    for w in ws:
        assert w["capacity"] == max(exit_pkg.MIN_WAVE_CAP, round(w["size"] * exit_pkg.NCHALO_SHARE))


def test_no_venue_unchanged(monkeypatch):
    pkg = {"mode": "event", "meta": {"event_id": "x"}, "stops": [], "explain": []}
    monkeypatch.setattr(exit_pkg.data, "event", lambda _id: {"id": "x", "end": "2026-12-18T21:00:00+09:00"})
    assert exit_pkg.attach([pkg]) == [pkg]
    free = {"mode": "free", "meta": {}, "stops": []}
    assert exit_pkg.attach([free]) == [free]


def test_disabled_keeps_old(monkeypatch):
    monkeypatch.setenv("NCHALO_EXIT_WAVE_PKG", "0")
    ps = _plan("ev-002")
    assert not any(p.get("exit_wave") for p in ps)
