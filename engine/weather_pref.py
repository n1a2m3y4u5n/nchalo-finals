"""날씨 → 실내 선호 (#231, 계약 #230).

should_suggest_indoor(forecast): /api/external/weather 응답(server/external.py ExternalService.weather)을 읽어
  실내 위주 동선을 먼저 물어볼지 정한다. 규칙: 비·눈 확률 60% 이상 또는 강수형태(PTY) 있음, 체감 -5℃ 이하, 33℃ 이상.
indoor_hint(forecast): {"suggest_indoor": bool, "suggest_reason": "21시부터 비 70%" | None}.

요청에 indoor=true 가 오면 router 가 아래 훅을 부른다.
  util_adjust(q, node): 바깥 장소 효용을 크게 깎는다.
  route_ok(q, route, legs): 바깥 장소가 끼었거나 가게 사이 도보 구간 하나가 WALK_CAP_M 를 넘으면(따릉이 포함) 버린다.
  filter_anchors(q, anchors): 일상 모드 출발 앵커에서 바깥 장소를 뺀다(실내 앵커가 없으면 머물지 않는 만남 장소로만).
  ride_short_hops(pkg): 출발점에서 첫 가게까지처럼 상한을 넘는 도보·따릉이 구간을 짧은 택시로 바꾼다.
"""
from __future__ import annotations

from datetime import datetime

POP_MIN = 60              # 강수확률 %
FEELS_COLD_C = -5.0
HOT_C = 33.0
WALK_CAP_M = 600          # 실내 선호일 때 도보 구간 하나의 상한
OUTDOOR_PENALTY = 5.0

INDOOR_KINDS = {"restaurant", "bar", "cafe", "dessert", "karaoke", "game", "culture"}
# 바깥 장소 이름 단서(공원·한강·호수·광장·산책·러닝 코스·야시장·포장마차)
OUTDOOR_WORDS = ("공원", "한강", "호수", "광장", "숲", "둘레길", "산책", "러닝", "트랙", "천변", "야시장", "포장마차",
                 "노점", "서로")
PTY_KO = {1: "비", 2: "비·눈", 3: "눈", 4: "소나기", 5: "빗방울", 6: "빗방울·눈날림", 7: "눈날림"}


# --------------------------------------------------------------------------- 날씨 → 제안
def _rows(forecast: dict | None) -> list[dict]:
    if not isinstance(forecast, dict):
        return []
    rows = [forecast["now"]] if isinstance(forecast.get("now"), dict) else []
    rows += [r for r in (forecast.get("hours") or []) if isinstance(r, dict)]
    return rows


def _hour(r: dict, now: bool) -> str:
    if now:
        return "지금"
    try:
        return f"{datetime.fromisoformat(str(r.get('t'))).hour}시부터"
    except ValueError:
        return "곧"


def _why(r: dict, is_now: bool) -> str | None:
    pty = int(r.get("pty") or 0)
    pop = r.get("pop")
    feels = r.get("feels") if r.get("feels") is not None else r.get("tmp")
    if pty or (pop is not None and pop >= POP_MIN):
        kind = PTY_KO.get(pty, "비")
        return f"{_hour(r, is_now)} {kind}" + (f" {int(pop)}%" if pop is not None else "")
    if feels is not None and feels <= FEELS_COLD_C:
        return f"{_hour(r, is_now)} 체감 {feels:.0f}℃"
    hot = max(x for x in (r.get("tmp"), r.get("feels")) if x is not None) if (
        r.get("tmp") is not None or r.get("feels") is not None) else None
    if hot is not None and hot >= HOT_C:
        return f"{_hour(r, is_now)} {hot:.0f}℃"
    return None


def indoor_hint(forecast: dict | None) -> dict:
    """가장 이른 시간대의 이유 하나. 자료가 없으면 제안하지 않는다."""
    for i, r in enumerate(_rows(forecast)):
        why = _why(r, i == 0 and isinstance((forecast or {}).get("now"), dict))
        if why:
            return {"suggest_indoor": True, "suggest_reason": why}
    return {"suggest_indoor": False, "suggest_reason": None}


def should_suggest_indoor(forecast: dict | None) -> bool:
    return indoor_hint(forecast)["suggest_indoor"]


# --------------------------------------------------------------------------- 동선 훅
def enabled(q: dict) -> bool:
    return bool((q.get("raw") or {}).get("indoor"))


def is_outdoor(node: dict) -> bool:
    kind = node.get("poi_kind")
    text = f"{node.get('name') or ''} {node.get('biz') or ''} {node.get('category') or ''}"
    if any(w in text for w in OUTDOOR_WORDS):
        return True
    if node.get("role") in ("spot",) or kind == "spot":
        return True                       # 앵커 장소(관광특구·공원 등)는 바깥으로 본다
    return bool(kind) and kind not in INDOOR_KINDS


def util_adjust(q: dict, node: dict) -> float:
    return -OUTDOOR_PENALTY if enabled(q) and is_outdoor(node) else 0.0


def route_ok(q: dict, route: list[dict], legs: list[dict]) -> bool:
    if not enabled(q):
        return True
    if any(is_outdoor(n) for n in route[1:]):
        return False
    # 첫 구간(행사장·출발점 → 첫 가게)은 길면 apply 단계에서 짧은 택시로 바꾸므로 가게 사이 구간만 본다
    return not any(over_cap(lg) for lg in legs[1:])


def over_cap(lg: dict) -> bool:
    if lg.get("mode") == "bike":
        return True
    return lg.get("mode") == "walk" and float(lg.get("distance_km") or 0) > WALK_CAP_M / 1000.0 + 1e-9


def filter_anchors(q: dict, anchors: list[dict]) -> list[dict]:
    """실내 앵커만 남긴다. 하나도 없으면 바깥 앵커를 머물지 않는 만남 장소(dwell 0)로만 쓴다."""
    if not enabled(q):
        return anchors
    inside = [a for a in anchors if not is_outdoor(a)]
    return inside or [dict(a, dwell=0, meet_only=True) for a in anchors]


def ride_short_hops(pkg: dict, depart_iso: str | None = None) -> None:
    """상한을 넘는 도보·따릉이 구간 → 택시(시간은 도보보다 짧으므로 도착 시각은 그대로 두고 여유로 남긴다)."""
    from . import geo, pricing
    stops = pkg.get("stops") or []
    for lg in pkg.get("legs") or []:
        if not over_cap(lg):
            continue
        a, b = stops[lg["from"] - 1], stops[lg["to"] - 1]
        km = geo.taxi_km(a, b)
        mins = geo.taxi_minutes(km)
        walked = lg.get("mode")
        lg.update({"mode": "taxi", "minutes": round(mins, 1), "distance_km": round(km, 2), "approx": True,
                   "replaced": walked, "fare_taxi_won": pricing.taxi_fare(km, mins, a.get("depart") or depart_iso),
                   "line": [[a["lat"], a["lng"]], [b["lat"], b["lng"]]]})
        for k in ("bike_from", "bike_to", "bike_from_id", "bike_to_id", "bike_from_avail", "as_of", "routed"):
            lg.pop(k, None)
