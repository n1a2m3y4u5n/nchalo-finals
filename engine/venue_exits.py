"""공연장 실제 출구(data/venue_exits.json)와 구역·일행 → 출구 배정.

data/venue_exits.json 은 OpenStreetMap(entrance=*, barrier=gate, 건물 윤곽)과 공연장 공식 안내에서 모은
출구 위치·이름이다. 이름을 모르는 출구는 지어내지 않고 '북쪽 출입구'처럼 방향으로만 부른다(approx=True 는
위치를 건물 윤곽의 그 방향 끝으로 잡았다는 뜻). 자료가 없는 공연장은 None 을 돌려주고, 호출 쪽(exitwave)이
예전처럼 행사장 둘레의 가상 출구를 쓴다.

배정 규칙(assign): 목적지(역 또는 일행의 첫 가게)에 가장 가까운 출구부터 고르되, 한 출구에 공정 몫
(전체 인원 × 출구 가중치 비율)의 BALANCE_SLACK 배를 넘게 몰리면 다음으로 가까운 출구로 넘긴다.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from . import geo

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "venue_exits.json"
MATCH_M = 300            # 이름이 안 맞을 때 행사 좌표가 공연장 중심에서 이만큼(m) 안이면 그 공연장
NAME_MATCH_KM = 0.8      # 공연장 이름이 구체적으로 맞으면 이 거리(km) 안까지 같은 공연장으로 본다
BALANCE_SLACK = 1.5      # 한 출구에 공정 몫의 1.5배까지 — 가정


@lru_cache(maxsize=4)
def _load(path: str) -> tuple:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(v for v in doc.get("venues", []) if v.get("exits"))


def venues(path: str | Path | None = None) -> list[dict]:
    return list(_load(str(path or DATA_FILE)))


def _norm(s: str | None) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def name_matches(n: str, v: dict) -> bool:
    """행사의 공연장 이름(정규화 n)이 이 공연장을 '구체적으로' 가리키는가.

    행사 이름이 공연장 이름·별칭을 담고 있어야 한다("KSPO DOME(올림픽공원)" 은 KSPO DOME). 반대로 행사 이름이 공연장 이름의
    일부일 뿐이면("올림픽공원" ⊂ "KSPO DOME (올림픽공원 체조경기장)", "잠실종합운동장" ⊂ "잠실종합운동장 주경기장") 단지 이름이라
    그 안의 어느 건물인지 알 수 없다. 이런 이름으로 맞추면 같은 단지의 다른 공연장·몇백 m 떨어진 행사가 엉뚱한 공연장의
    출구를 받는다(#376)."""
    if not n:
        return False
    return any(_norm(a) and _norm(a) in n for a in [v["name"], *v.get("aliases", [])])


def find_venue(lat: float | None, lng: float | None, name: str | None = None,
               path: str | Path | None = None) -> dict | None:
    """행사 좌표·공연장 이름으로 출구 자료가 있는 공연장을 찾는다. 없으면 None.

    후보: (1) 이름이 구체적으로 맞고 NAME_MATCH_KM 안인 공연장, (2) 좌표가 공연장 중심에서 match_m 안인 공연장.
    이름이 맞는 후보를 먼저, 그 안에서 가까운 순이다."""
    if lat is None or lng is None:
        return None
    here = (float(lat), float(lng))
    n = _norm(name)
    best, best_d = None, None
    for v in venues(path):
        d = geo.dist_km(here, (v["lat"], v["lng"]))
        if name_matches(n, v) and d <= NAME_MATCH_KM:
            d -= 10.0          # 이름이 맞는 공연장을 거리보다 앞에 둔다
        elif d * 1000 > v.get("match_m", MATCH_M):
            continue
        if best_d is None or d < best_d:
            best, best_d = v, d
    return best


def public_exit(e: dict) -> dict:
    """API·예약에 싣는 출구 한 칸."""
    return {"id": e["id"], "name": e["name"], "short": e.get("short") or e["name"],
            "lat": round(float(e["lat"]), 6), "lng": round(float(e["lng"]), 6),
            "approx": bool(e.get("approx")), "source": e.get("source")}


def venue_doc(v: dict | None) -> dict | None:
    if not v:
        return None
    return {"venue_id": v["id"], "venue_name": v["name"], "source": v.get("source"),
            "exits": [public_exit(e) for e in v["exits"]]}


def exits_near(lat, lng, name=None, path=None) -> dict | None:
    return venue_doc(find_venue(lat, lng, name, path))


def assign(exits: list[dict], groups: list[dict], slack: float = BALANCE_SLACK) -> list[dict]:
    """groups: [{size, dest:(lat,lng)}] → 그룹마다 출구 하나(입력 순서대로).

    큰 그룹부터 목적지에 가장 가까운 출구를 고르되, 그 출구 누적 인원이 공정 몫 × slack 을 넘으면
    다음으로 가까운 출구로 넘긴다. 모두 넘치면 (누적/공정 몫)이 가장 작은 출구."""
    if not exits:
        raise ValueError("출구가 없습니다")
    total = sum(max(1, int(g.get("size") or 1)) for g in groups) or 1
    wsum = sum(float(e.get("weight") or 1.0) for e in exits)
    fair = [total * float(e.get("weight") or 1.0) / wsum for e in exits]
    load = [0.0] * len(exits)
    out: list[dict | None] = [None] * len(groups)
    order = sorted(range(len(groups)), key=lambda i: -max(1, int(groups[i].get("size") or 1)))
    for i in order:
        g = groups[i]
        size = max(1, int(g.get("size") or 1))
        dest = g.get("dest")
        if dest is None:
            ranked = sorted(range(len(exits)), key=lambda k: load[k] / fair[k])
        else:
            ranked = sorted(range(len(exits)), key=lambda k: geo.dist_km((exits[k]["lat"], exits[k]["lng"]), dest))
        # 빈 출구는 늘 받을 수 있다(일행이 적어 공정 몫이 한 일행보다 작을 때도 가장 가까운 출구로)
        pick = next((k for k in ranked if load[k] == 0 or load[k] + size <= fair[k] * slack + 1e-9), None)
        if pick is None:
            pick = min(range(len(exits)), key=lambda k: (load[k] + size) / fair[k])
        load[pick] += size
        out[i] = exits[pick]
    return out  # type: ignore[return-value]


def bearing_name(center, pt) -> str:
    """중심에서 본 방향 이름(8방위). 이름 모르는 출구용."""
    b = geo.bearing_deg(center, pt) % 360.0
    names = ["북쪽", "북동쪽", "동쪽", "남동쪽", "남쪽", "남서쪽", "서쪽", "북서쪽"]
    return names[int(math.floor((b + 22.5) / 45.0)) % 8]
