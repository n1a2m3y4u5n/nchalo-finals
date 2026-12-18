"""공연장 실제 출구 자료와 구역·일행 → 출구 배정(#348). 네트워크 없이 돈다."""
from __future__ import annotations

import json

from engine import exitwave, geo, venue_exits

DOC = json.loads(venue_exits.DATA_FILE.read_text(encoding="utf-8"))


def test_data_file_shape_and_honest_names():
    assert len(DOC["venues"]) >= 10
    for v in DOC["venues"]:
        assert v["source"] and v["exits"], v["id"]
        ids = [e["id"] for e in v["exits"]]
        assert len(ids) == len(set(ids))
        for e in v["exits"]:
            assert e["name"] and e["short"] and e["source"]
            assert geo.dist_km((v["lat"], v["lng"]), (e["lat"], e["lng"])) < 0.5, (v["id"], e)
            # 윤곽에서 위치를 잡은 이름 모르는 출구는 방향 이름만 쓴다(번호를 지어내지 않는다)
            if e["approx"] and e["source"].startswith("OSM"):
                assert e["name"].endswith("쪽 출입구"), e


def test_find_venue_by_name_and_distance():
    assert venue_exits.find_venue(37.5199, 127.1272, "KSPO DOME(올림픽공원)")["id"] == "kspo_dome"
    assert venue_exits.find_venue(37.5683, 126.8972, "서울월드컵경기장")["id"] == "worldcup"
    assert venue_exits.find_venue(37.517, 127.07, "잠실학생체육관")["id"] == "jamsil_student"  # 이름이 거리보다 먼저
    assert venue_exits.find_venue(37.5683, 126.8972, None)["id"] == "worldcup"
    # 석촌호수·롯데월드타워 일대 같은 야외 행사는 자료가 없다 → None(엔진이 가상 출구를 쓴다)
    assert venue_exits.find_venue(37.5126, 127.1025, "롯데월드타워 일대") is None
    assert venue_exits.find_venue(None, None) is None


def test_assign_prefers_nearest_exit_with_balance():
    exits = [{"id": "a", "lat": 37.0, "lng": 127.0}, {"id": "b", "lat": 37.0, "lng": 127.01},
             {"id": "c", "lat": 37.01, "lng": 127.0}]
    dest_a = (36.99, 126.99)
    assert venue_exits.assign(exits, [{"size": 10, "dest": dest_a}])[0]["id"] == "a"
    # 모두 a 쪽으로 가고 싶어도 공정 몫(1/3)의 1.5배를 넘으면 다음 출구로 넘긴다
    many = venue_exits.assign(exits, [{"size": 10, "dest": dest_a} for _ in range(6)])
    load = {e["id"]: sum(1 for x in many if x["id"] == e["id"]) for e in exits}
    assert load["a"] == 3 and sum(load.values()) == 6
    # 목적지가 다르면 그쪽 출구
    two = venue_exits.assign(exits, [{"size": 1, "dest": (37.0, 127.02)}, {"size": 1, "dest": (37.02, 127.0)}])
    assert [e["id"] for e in two] == ["b", "c"]


def test_exit_plan_uses_real_exits():
    plan = exitwave.plan_exit_waves("POI127", event_id="ev-001")
    vx = plan["venue_exits"]
    assert vx and vx["venue_id"] == "kspo_dome"
    ids = {e["id"] for e in vx["exits"]}
    for s in plan["sections"]:
        assert s["exit"]["id"] in ids
        assert s["gate"] == [s["exit"]["lat"], s["exit"]["lng"]]
    # 역 쪽 출구가 먼저 쓰인다
    st = (plan["station"]["lat"], plan["station"]["lng"])
    nearest = min(vx["exits"], key=lambda e: geo.dist_km((e["lat"], e["lng"]), st))
    assert any(s["exit"]["id"] == nearest["id"] for s in plan["sections"])


def test_venue_without_data_keeps_synthetic_gates():
    plan = exitwave.plan_exit_waves("POI120", event_id="ev-006")
    assert plan["venue_exits"] is None
    assert all("exit" not in s and len(s["gate"]) == 2 for s in plan["sections"])
