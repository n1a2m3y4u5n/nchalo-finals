"""패키지 동선 생성 (concept §4, §6-3 ④) + 귀가 그룹 우선 분산 배정.

plan_packages:
  1) 후보 생성: 앵커(행사장·121곳 장소·이미 뜬 상권) + 확산 골목(잠재력 순, role="dispersal") 안의 가게(취향·예산)
  2) 시간창 오리엔티어링 휴리스틱: 탐욕 삽입(이득/추가시간 비율) → 2-opt·교체 지역 탐색
     목적 = 취향 효용 − λ·혼잡 − μ·주거 소음 위험 + ν·골목 잠재력 − τ·이동시간
     제약 = 행사 종료 후 시작, 총 시간, 주거 인접 골목 23시 종료, 막차(동승 없을 때), 1인 예산, 골목 ≤2곳
  3) 이동 구간: 도보(직선×1.3, 4.5km/h), 1.2km 넘고 양끝 350m 안에 따릉이 대여소가 있으면 따릉이(12km/h+4분),
     그 밖의 먼 구간은 버스(18km/h+8분)
  4) k개 패키지는 테마(균형·한적·골목 깊이)와 골목 재사용 벌점으로 서로 다른 골목·순서를 쓴다
  5) assign_dispersion: 공동 구매자(생활이동 목적지 분포로 합성)와 함께 귀가 그룹 → 그룹별 마지막 골목·종료 시각
     → 구성원별 순서·출발 지연 배정(engine.dispersion) → 요청자 슬롯으로 시간표·가격·설명을 다시 만든다
"""
from __future__ import annotations

import math
import os
import random
import threading
from datetime import timedelta

from . import alley_score, anywhere, capacity, congestion, data, dispersion, enlocal, evidence, farhome, geo, grouping, homeplan, pricing, textutil
from . import party, plan_extras, tastefit, weather_pref  # 실내 선호·자차·실시간 지하철(#230)
from . import activities, bike_live, variety
from . import place_tier  # 핫플·숨은 핫플 등급과 섞기 규칙(#651)
from . import voucher  # 정거장마다 금액권(#698)
from .textutil import fmt_dur

MODES = ("event", "daily", "foreign")
DWELL = {"restaurant": 60, "bar": 70, "cafe": 35, "dessert": 35, "spot": 25}
BASE_PRICE = {"restaurant": 15000, "bar": 22000, "cafe": 6000, "dessert": 7000}
ITEM_NAME = {"restaurant": "1인 식사 세트", "bar": "1인 세트(안주+한 잔)", "cafe": "음료 1잔", "dessert": "디저트 세트"}
ITEM_NAME_EN = {"restaurant": "Dinner set (1 pax)", "bar": "Drink + snack set", "cafe": "One drink",
                "dessert": "Dessert set"}
SERVICE_FEE = {"event": 1500, "daily": 1500, "foreign": 1500}
KIND_UTIL = {"restaurant": 1.0, "bar": 0.9, "cafe": 0.55, "dessert": 0.6, "spot": 0.5,
             # 놀거리(#activities): 식사·술보다 조금 낮게 두고, 코스에 섞였을 때 MIX_BONUS 로 끌어올린다
             "karaoke": 0.85, "boardgame": 0.8, "escape": 0.75, "game": 0.6, "bowling": 0.65, "billiards": 0.55, "comic": 0.5,
             "photo": 0.55, "cinema": 0.6, "walk": 0.5, "exhibit": 0.65, "popup": 0.65,
             "climbing": 0.7, "vr": 0.6, "screen_baseball": 0.65, "crane": 0.5, "craft": 0.65, "pingpong": 0.55}
# 코스 섞기: 정거장이 둘 이상이면 놀거리 하나를 넣은 경로에 가산(테마별). 취향 설문에 하고 싶은 것을 고르면 모든 안에 준다.
# 아무것도 안 골랐으면 1안(균형)·3안(골목 깊이)에 크게, 2안(한적)에는 작게 줘서 세 안 가운데 대략 절반에 놀거리가 들어가게 한다
# (2026-12-18 측정: 행사 12건 + 일상 6건 × 3안 = 54안 중 44%).
MIX_BONUS = {"balanced": 1.4, "quiet": 0.5, "deep": 1.2}
MIX_BONUS_WANTED = 1.2
ACT_PER_ALLEY = 2
SPOT_ACT_MAX = 4
LIGHT_ACTS = ("walk", "photo")
ACT_SLACK_MIN = 30
PREF_KINDS = {"술": {"bar"}, "디저트": {"dessert"}, "카페": {"cafe"}, "맛집": {"restaurant"}, "노포": {"restaurant"},
              "야경": {"spot"}, "산책": {"spot"}, "조용": {"cafe", "dessert"}}
LOUD_KINDS = {"karaoke", "game", "bowling", "billiards"}
NOPO_WORDS = ("국밥", "순대", "노포", "칼국수", "곱창", "보쌈", "생선", "냉면", "설렁탕", "해장", "족발", "백반")
NIGHT_SPOT_WORDS = ("호수", "한강", "타워", "공원", "광장", "야경", "서로")
THEMES = [
    {"id": "balanced", "name": "균형", "lam": 1.0, "nu": 1.0, "quiet": 0.0},
    {"id": "quiet", "name": "한적", "lam": 1.7, "nu": 1.0, "quiet": 0.35},
    {"id": "deep", "name": "골목 깊이", "lam": 1.0, "nu": 1.7, "quiet": 0.0},
]
LAMBDA, MU, NU, TAU = 0.9, 0.6, 0.9, 0.5
DETOUR_W = 0.6   # 되짚는 거리 1km 마다 깎는 점수(가게 하나 효용 0.5~1 과 견줌)
SEARCH_KM = 3.5
# 자치구 범위(district_scope): "same_gu"(행사 패키지 기본) = 행사장(앵커)과 같은 자치구의 골목만 고른다.
# 같은 구에서 아직 안 쓴 후보 골목이 SCOPE_MIN_FREE_ALLEYS 곳보다 적으면(정원 소진) 이웃 구 골목을 뒤에 붙이되
# 효용을 SCOPE_OUT_FACTOR 배로 깎는다. "any" = 구 경계 무시(이전 동작). 근거: 구 예산 시범은 구 안 확산만 성과로 본다
# (research/impact/E1_economic_impact.md 1장 '엔진 경로와 자치구').
DISTRICT_SCOPES = ("same_gu", "any")
SCOPE_MIN_FREE_ALLEYS = 3
SCOPE_OUT_FACTOR = 0.5
WALK_MAX_KM = 1.6
BIKE_MIN_KM = 1.2
BIKE_STATION_KM = 0.6
KIND_LABEL = {"concert": "공연", "baseball": "경기", "festival": "축제"}
KIND_LABEL_EN = {"concert": "Concert", "baseball": "Game", "festival": "Festival"}

_lock = threading.Lock()
_cache: dict = {}
_PIG_TLS = threading.local()   # 역혼잡통행료 계산 중 재진입 방지(externality 가 simulate→plan_packages 를 부를 수 있다)
PIGOUVIAN_LINE = {"ko": "분산 보상 (역혼잡통행료)", "en": "Dispersal reward (reverse congestion charge)"}
PIGOUVIAN_FUNDER = {"ko": "행사 주최·서울시 (분산 보상)", "en": "Event organizer · Seoul City (dispersal reward)"}

# 동승 택시(같은 방향 손님끼리 묶기)를 쓸지(12-19 끔: 시연에서 뺌)
SHARE_RIDES = False
# 금액권(식당·술집·카페·디저트 정액권, #698)을 쓸지(12-19 끔: 정해진 1인 메뉴로 돌아감)
VOUCHERS = False
# 따릉이(공공자전거) 구간을 쓸지(12-19 끔: 가게 사이는 도보, 멀면 버스)
BIKES = False


# =========================================================================== 공통 도우미
def _cached(key, fn):
    with _lock:
        if key in _cache:
            return _cache[key]
    v = fn()
    with _lock:
        _cache[key] = v
    return v


def _pois_by_alley(area: str) -> dict:
    def build():
        idx: dict[str, list] = {}
        alleys = data.alleys(area)
        codes = {str(a["code"]) for a in alleys}
        try:                               # 이미 뜬 상권(앵커)은 분산 후보가 아니다
            hot = {str(a["code"]) for a in alley_score.scored_alleys(area) if a.get("role") == "anchor"}
        except Exception:  # noqa: BLE001 - 점수표가 없으면 모두 후보
            hot = set()
        calm = [a for a in alleys if str(a["code"]) not in hot]
        for p in data.pois(area):
            c = str(p.get("alley_code") or "")
            if activities.is_activity(p.get("kind")) and calm:
                # 놀거리는 식당 좌석을 쓰지 않으니 가장 가까운 분산 후보 골목(0.5km 안)에 붙인다. 뜬 상권 안의 노래방도 후보가 된다
                near = min(calm, key=lambda a: geo.dist_km(a, p))
                if geo.dist_km(near, p) <= 0.5:
                    idx.setdefault(str(near["code"]), []).append(p)
                    continue
            if c not in codes:
                near = min(alleys, key=lambda a: geo.dist_km(a, p)) if alleys else None
                if near is None or geo.dist_km(near, p) > 0.4:
                    continue
                c = str(near["code"])
            idx.setdefault(c, []).append(p)
        for v in idx.values():
            v.sort(key=lambda p: str(p.get("id")))
        return idx
    if data.is_temp(area):                # 임시 지역(기본 모드): 가게가 바뀔 수 있어 캐시하지 않는다(수십 곳이라 빠름)
        return build()
    return _cached(("pois", area, data.fingerprint("pois"), data.fingerprint("activities"), data.fingerprint("alleys")), build)


def _bike_near(area: str, p) -> tuple[dict | None, float]:
    key = ("bike", area, round(geo.latlng(p)[0], 4), round(geo.latlng(p)[1], 4))

    def build():
        if data.is_temp(area):          # 임시 지역: 서울 전역 대여소를 격자 색인으로 찾는다
            hit = data.bike_docks_near(p, 1.5, 1)
            return (hit[0][1], hit[0][0]) if hit else (None, float("inf"))
        best, bd = None, float("inf")
        for b in data.bikes(area):
            d = geo.dist_km(p, b)
            if d < bd:
                best, bd = b, d
        return best, bd
    return _cached(key, build)


def _bike_pick_live(area: str, p, when) -> tuple[dict | None, float, int | None, str | None]:
    """출발이 곧(60분 안)일 때 빌릴 대여소 고르기: 가까운 순으로 지금 자전거가 0대가 아닌 첫 곳.
    대수를 모르는 대여소(실시간 자료 없음)는 있는 것으로 본다. 반환 (대여소, 거리 km, 지금 대수|None, 기준 시각|None).
    BIKE_STATION_KM 안의 대여소가 모두 0대면 (None, inf, None, None) -> 따릉이를 쓰지 않는다."""
    for d, b in data.bikes_near(area, p, BIKE_STATION_KM, 8):
        n, as_of = bike_live.avail(b, when)
        if n is None or n > 0:
            return b, d, n, as_of
    return None, float("inf"), None, None


def leg_between(area: str, a, b, mode_hint: str | None = None) -> dict:
    """두 지점 사이 이동 구간: walk | bike | bus.

    mode_hint 가 "live:<출발 시각 ISO>" 이면 출발이 60분 안일 때 따릉이 실시간 대수를 본다: 빌릴 대여소가 0대면 다음으로 가까운
    대수 있는 대여소, 없으면 따릉이 없이(도보·버스) 이어 간다. 대수를 알면 구간에 bike_from_avail·as_of 를 붙인다."""
    la, lb = geo.latlng(a), geo.latlng(b)
    km = geo.walk_km(la, lb)
    walk_min = float(math.ceil(km / geo.WALK_KMH * 60.0))
    out = {"mode": "walk", "minutes": walk_min, "distance_km": round(km, 2),
           "line": [[la[0], la[1]], [lb[0], lb[1]]]}
    if km <= BIKE_MIN_KM:
        return out
    if not BIKES:                                  # 따릉이를 끈 동안: 걷기 한도(WALK_MAX_KM)를 넘으면 버스
        if km <= WALK_MAX_KM:
            return out
        m = float(math.ceil(km / 18.0 * 60.0 + 8.0))
        return {"mode": "bus", "minutes": m, "distance_km": round(km, 2), "line": out["line"]}
    sa, da = _bike_near(area, la)
    sb, db = _bike_near(area, lb)
    av = as_of = None
    if isinstance(mode_hint, str) and mode_hint.startswith("live:") and sa:
        sa, da, av, as_of = _bike_pick_live(area, la, mode_hint[5:])
    if sa and sb and da <= BIKE_STATION_KM and db <= BIKE_STATION_KM and sa is not sb:
        ride_km = geo.walk_km(sa, sb)
        m = ride_km / geo.BIKE_KMH * 60.0 + geo.BIKE_DOCK_MIN + (da + db) * geo.ROUTE_FACTOR / geo.WALK_KMH * 60.0
        if km > WALK_MAX_KM or m + 5 < walk_min:
            leg = {"mode": "bike", "minutes": float(math.ceil(m)), "distance_km": round(ride_km + (da + db) * 1.3, 2),
                   "line": [[la[0], la[1]], [sa["lat"], sa["lng"]], [sb["lat"], sb["lng"]], [lb[0], lb[1]]],
                   "bike_from": sa.get("name"), "bike_to": sb.get("name"),
                   "bike_from_id": sa.get("id"), "bike_to_id": sb.get("id")}
            if av is not None:
                leg["bike_from_avail"] = av
                leg["as_of"] = as_of
            return leg
    if km <= 2.6:
        return out
    m = float(math.ceil(km / 18.0 * 60.0 + 8.0))
    return {"mode": "bus", "minutes": m, "distance_km": round(km, 2), "line": out["line"]}


def _night_close(t0, close_by: str | None):
    if not close_by:
        return None
    h, m = (int(x) for x in close_by.split(":")[:2])
    night = t0 if t0.hour >= 12 else t0 - timedelta(days=1)
    c = night.replace(hour=h % 24, minute=m, second=0, microsecond=0)
    return c + timedelta(days=1) if h < 12 else c


def _price_of(poi: dict, budget: int | None = None) -> int:
    if activities.is_activity(poi.get("kind")):
        return activities.list_price(poi)
    if VOUCHERS and voucher.is_voucher_kind(poi.get("kind")):      # 식당·술집·카페·디저트: 금액권 기본 액면(#698, 참가격 기준)
        return voucher.default_face(poi.get("kind"), budget)
    base = BASE_PRICE.get(poi.get("kind"), 12000)
    f = 0.85 + 0.35 * (geo.stable_seed(poi.get("id")) % 1000) / 1000.0
    return int(round(base * f / 500.0)) * 500


def _short(name: str) -> str:
    import re
    s = re.sub(r"\(.*?\)", "", str(name or "")).strip()
    return s or str(name or "")


def _alley_label(a: dict) -> str:
    n = _short(a.get("name"))
    if a.get("type") == "골목상권" and not n.endswith(("골목", "길", "거리")):
        n += " 골목"
    return n


def _dir_ko(bearing: float) -> str:
    names = ["북", "북동", "동", "남동", "남", "남서", "서", "북서"]
    return names[int(((bearing % 360) + 22.5) // 45) % 8] + "쪽"


# =========================================================================== 요청 정리
def _origin(req: dict, area: str) -> dict | None:
    """공연장 좌표나 직접 고른 출발지. 핵심 지역으로 변환된 center도 좌표를 보존한다."""
    for point in (req.get("start_point"), req.get("center")):
        if not isinstance(point, dict):
            continue
        try:
            lat, lng = geo.latlng(point)
        except (KeyError, TypeError, ValueError):
            continue
        if anywhere.in_korea(lat, lng) and anywhere.core_area_of(lat, lng) == area:
            name = point.get("name")
            return {"lat": lat, "lng": lng, "name": name.strip() if isinstance(name, str) else ""}
    return None


def _norm_req(req: dict) -> dict:
    r = dict(req or {})
    area = r.get("area") or "jamsil"
    data.area(area)
    mode = r.get("mode") if r.get("mode") in MODES else "daily"
    ev = None
    if mode == "event":
        if r.get("event_id"):
            ev = data.event(r["event_id"])
        else:
            evs = sorted(data.events(area), key=lambda e: e.get("start", ""))
            ev = evs[0] if evs else None
            if ev is None:
                mode = "daily"
    if ev is not None:
        t0 = geo.parse_iso(ev["end"])
        if r.get("start"):
            s = geo.parse_iso(r["start"])
            if t0 < s <= t0 + timedelta(hours=2):
                t0 = s
    elif r.get("start"):
        t0 = geo.parse_iso(r["start"])
    else:
        now = geo.now_kst()
        t0 = now.replace(hour=21, minute=0, second=0, microsecond=0) if now.hour < 21 else \
            geo.floor_to(now + timedelta(minutes=10), 10)
    # /api/plan은 30분부터 받는다. 짧게 다시 계산한 요청을 한 시간으로 늘리지 않는다.
    dur = max(30, min(480, int(r.get("duration_min") or 180)))
    home = r.get("home") if isinstance(r.get("home"), dict) and r["home"].get("lat") is not None else None
    lang = "en" if r.get("lang") == "en" else "ko"
    prefs = [str(p) for p in (r.get("prefs") or []) if p]
    taste = tastefit.norm(r.get("taste"))                  # 취향 설문(#471)
    prefs = list(dict.fromkeys(prefs + tastefit.engine_prefs(taste)))
    scope = r.get("district_scope")
    if scope is not None and scope not in DISTRICT_SCOPES:
        raise ValueError(f"district_scope 는 {DISTRICT_SCOPES} 중 하나여야 합니다: {scope}")
    scope = scope or ("same_gu" if mode == "event" else "any")
    ages = party.normalize(r.get("party_ages"), r.get("party_size"))   # 연령 구성(#379). party_size 는 늘 합계
    t_end, child_cap = party.limit_for(t0, t0 + timedelta(minutes=dur), ages)
    return {"area": area, "party_ages": ages, "child_cap": child_cap, "mode": mode, "event": ev, "event_id": ev["id"] if ev else None, "t0": t0,
            "t_limit": t_end, "duration_min": int((t_end - t0).total_seconds() // 60) if child_cap else dur,
            "party_size": sum(ages.values()),
            "budget": int(r.get("budget_per_person") or 50000), "prefs": prefs, "taste": taste, "home": home,
            "home_name": (home or {}).get("name") or r.get("home_name"),
            "gender": grouping.norm_gender(r.get("gender")), "lang": lang,
            "start_point": _origin(r, area) if ev is None else None,
            "late_ok": bool(r.get("late_ok") or r.get("allow_late")),
            "district_scope": scope,
            "raw": r}


# =========================================================================== 노드
class _Ctx:
    def __init__(self, q: dict):
        self.q = q
        self.area = q["area"]
        self.mode = q["mode"]
        self.events = data.events(self.area)
        self._cong: dict = {}
        self._legs: dict = {}
        self.basic = data.is_temp(self.area)   # 3개 지역 밖 기본 모드: 골목 점수·혼잡 예측 없이 카카오 가게 묶음만
        self.alleys = {str(a["code"]): a for a in (data.alleys(self.area) if self.basic
                                                    else alley_score.scored_alleys(self.area))}
        self.guard = True                 # 막차 가드레일(동승 미확정이면 막차 30분 전 역 도착)
        self.relax_last_train = False
        self._lr: dict = {}
        self.scope_gu = None              # district_scope == "same_gu" 일 때 앵커(행사장)의 자치구
        self.ledger = None                # capacity.SeatLedger: 골목 좌석 판매 장부(없으면 빈 장부)
        self.need = q["party_size"]       # 골목에 '자리가 남았다'고 볼 최소 인원
        self.all_full = False             # 후보 골목 전부가 좌석 부족으로 제외됐는지
        self.night_excluded: dict = {}    # 밤 영업 근거가 없어 분산 후보에서 뺀 골목 {code: (이름, 이유)}

    def last_ride(self, node: dict):
        k = node.get("key") or (round(node["lat"], 5), round(node["lng"], 5))
        if k not in self._lr:
            self._lr[k] = homeplan.last_ride(self.area, node, self.q["home"], self.q["t0"])
        return self._lr[k]

    def cong(self, code: str, t) -> float:
        if self.basic:
            return 0.4                    # 기본 모드는 혼잡을 점수에 넣지 않는다(중립 값)
        k = (code, int(t.timestamp() // 600))
        v = self._cong.get(k)
        if v is None:
            try:
                v = congestion.forecast(code, geo.iso(t), self.events)["index"]
            except (KeyError, ValueError):
                v = 0.4
            self._cong[k] = v
        return v

    def leg(self, a: dict, b: dict) -> dict:
        """a→b 구간. 동선이 지금부터 60분 안에 시작하면(q["t0"]) 따릉이 실시간 대수를 본다."""
        live = _live_hint(self.q["t0"])
        k = (a["key"], b["key"], bool(live))
        v = self._legs.get(k)
        if v is None:
            v = leg_between(self.area, a, b, live) if live else leg_between(self.area, a, b)
            self._legs[k] = v
        return v


def _live_hint(t) -> str | None:
    """동선 시작 시각 t 가 지금부터 60분 안이고 실시간 자료가 켜져 있으면 leg_between 의 mode_hint, 아니면 None."""
    if t is None or not bike_live.enabled():
        return None
    try:
        t = geo.parse_iso(t)
        if (t - geo.now_kst()).total_seconds() / 60.0 > bike_live.SOON_MIN:
            return None
    except (TypeError, ValueError):
        return None
    return "live:" + geo.iso(t)


def _util(q, node, theme) -> float:
    """가게 1곳의 취향 효용. 0~1 로 정규화하지 않은 가산식이다(#104-7).

    기본 KIND_UTIL(0.5~1.0)에 취향 일치 +0.8, 조용 +0.3/-0.3, 노포 +0.5, 테마 한적 +0.35, 외국인 모드 보정,
    골목·시장 +0.2 를 더해 가게 하나가 최대 약 2.8 까지 갈 수 있다(혼잡 -λ·지수, 잠재력 ν·(0~1)과 같은 저울에 오른다).
    그래서 취향을 말한 요청에서는 취향 가점이 다른 항보다 크게 작용한다. 정규화하지 않고 두며, 가중치를 ±50% 흔들었을 때
    1위 패키지가 그대로인 비율은 4~6건 중 3~6건(λ·μ·ν·τ), 취향 가점 ±50%는 5/6, 정류장 집합 겹침(Jaccard) 0.70~0.94였다
    (잠실 ev 5,000명 이상 요청 5종 + 일상 1종, 2026-12 측정). 즉 순위는 가중치에 꽤 민감하니 '최적'이 아니라
    '이 가정에서의 추천'으로 말한다."""
    kind = node.get("poi_kind") or "spot"
    u = KIND_UTIL.get(kind, 0.5)
    prefs = q["prefs"]
    if any(kind in PREF_KINDS.get(p, ()) for p in prefs):
        u += 0.8
    if "조용" in prefs:   # 조용한 곳을 원하면 시끄러운 놀거리(노래방·오락실 등)는 첫 자리에 오지 않게 크게 뺀다(사용성 시험 N10)
        u += 0.3 if kind in ("cafe", "dessert") else (-0.3 if kind == "bar" else (-1.0 if kind in LOUD_KINDS else 0.0))
    if "노포" in prefs and kind == "restaurant" and any(w in str(node.get("name")) for w in NOPO_WORDS):
        u += 0.5
    if theme["quiet"] and kind in ("cafe", "dessert"):
        u += theme["quiet"]
    if q["mode"] == "foreign" and kind == "spot":
        u += 0.5
    if node.get("alley_type") in ("골목상권", "전통시장"):
        u += 0.2
    return u + weather_pref.util_adjust(q, node) + tastefit.util_adjust(q, node)


def _act_fields(q, poi: dict, n: dict) -> dict:
    """놀거리 정거장: 머무는 시간·영업 창(종류 기본값, 미성년 동행이면 22시)·가격 기준을 붙인다."""
    opens, last, close = activities.window(poi, q["t0"], minor=party.has_minor(q))
    n.update(dwell=activities.stay(poi), opens=opens, last_entry=last, close=close, act=True,
             price_pp=int(poi.get("price_pp") or activities.defaults(n["poi_kind"]).get("pp") or 0),
             price_unit=activities.unit_note(n["poi_kind"], q.get("lang") or "ko"), hours_source=poi.get("hours_source"),
             source_url=poi.get("source_url") or poi.get("place_url"), category_name=poi.get("category_name"))
    return n


def _spot_act_node(q, p: dict) -> dict:
    """골목 밖 무료 놀거리(산책·전시·팝업): 정가 0, 좌석·골목 없음."""
    n = {"key": str(p["id"]), "kind": "anchor", "role": "spot", "ref": str(p["id"]), "name": p.get("name"),
         "name_en": textutil.to_english(p.get("name")), "lat": float(p["lat"]), "lng": float(p["lng"]),
         "poi_kind": p.get("kind"), "biz": p.get("biz"), "list": 0, "alley_code": None, "potential": 0.0,
         "cong_code": None}
    return _act_fields(q, p, n)


def _poi_node(q, poi: dict, alley: dict | None, role: str = "poi") -> dict:
    n = _poi_node_base(q, poi, alley, role)
    _tier_node(q, n, poi, alley)
    return _act_fields(q, poi, n) if activities.is_activity(n["poi_kind"]) else n


def mix_enabled() -> bool:
    """환경변수 NCHALO_MIX_RULE (기본 "1"). "0" 이면 핫플·숨은 핫플 섞기 규칙을 끈다(전후 비교용)."""
    return os.environ.get("NCHALO_MIX_RULE", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _tier_node(q, n: dict, poi: dict, alley: dict | None) -> None:
    """가게 정거장에 활성 등급(핫플·숨은 핫플·보통)을 붙인다. 가게 자신의 상권·좌표 기준(놀거리가 이웃 골목에 붙어도)."""
    own = {"alley_code": poi.get("alley_code"), "lat": poi.get("lat"), "lng": poi.get("lng")}
    anchor = n.get("role") == "popular" or (alley or {}).get("role") == "anchor"
    try:
        t = place_tier.classify(q["area"], own, poi, anchor=anchor, today=q["t0"].date())
    except Exception:  # noqa: BLE001 - 등급 자료가 없으면 보통
        t = {"tier": place_tier.NORMAL, "score": None, "why": ""}
    n["tier"], n["busy"], n["tier_why"] = t["tier"], t.get("score"), t.get("why")


def _poi_node_base(q, poi: dict, alley: dict | None, role: str = "poi") -> dict:
    kind = poi.get("kind") or "restaurant"
    name = poi.get("name") or "가게"
    return {"key": str(poi["id"]), "kind": "alley" if role == "poi" else "anchor", "role": role,
            "ref": str(poi["id"]), "name": name, "name_en": textutil.to_english(name), "lat": float(poi["lat"]),
            "lng": float(poi["lng"]), "poi_kind": kind, "biz": poi.get("biz"), "dwell": DWELL.get(kind, 45),
            "list": _price_of(poi, q.get("budget")), "alley_code": str(alley["code"]) if alley else poi.get("alley_code"),
            "alley_name": alley.get("name") if alley else None, "alley_type": alley.get("type") if alley else None,
            "potential": float(alley.get("potential") or 50) if alley else 50.0,
            "res": alley.get("residential_ratio") if alley else None,
            "close_by": alley.get("close_by") if alley else None,
            "close": _night_close(q["t0"], alley.get("close_by")) if alley else None,
            "cong_code": str(alley["code"]) if alley else None}


def _place_node(q, p: dict, role: str, dwell: int = 25) -> dict:
    return {"key": f"place:{p['code']}", "kind": "anchor", "role": role, "ref": p["code"], "name": p.get("name"),
            "name_en": p.get("name_en") or textutil.to_english(p.get("name")), "lat": float(p["lat"]),
            "lng": float(p["lng"]), "poi_kind": "spot" if role == "spot" else None, "dwell": dwell, "list": 0,
            "alley_code": None, "potential": 0.0, "close": None, "cong_code": p["code"], "category": p.get("category")}


def anchor_district(area: str, point, event: dict | None = None) -> str | None:
    """앵커(행사장·출발점)의 자치구: 행사 자료의 gu(OA-15486) → 장소 자료 → 가장 가까운 상권의 자치구."""
    for src in (event or {}, point or {}):
        g = src.get("gu") or src.get("district")
        if g:
            return str(g)
    if not point or point.get("lat") is None:
        return None
    al = [a for a in data.alleys(area) if a.get("district")]
    return min(al, key=lambda a: geo.dist_km(point, a))["district"] if al else None


def _candidates(ctx: _Ctx, start: dict, theme: dict, used: dict, radius_km: float = SEARCH_KM,
                end_point=None) -> list[dict]:
    q = ctx.q
    pois_idx = _pois_by_alley(ctx.area)
    ref = end_point or start
    alleys = [a for a in ctx.alleys.values() if a.get("role") != "anchor"
              and geo.dist_km(ref, a) <= radius_km and pois_idx.get(str(a["code"]))]
    kept = []
    for a in alleys:                      # 밤에 문 연 가게 근거(21~24시 외식 매출)가 없는 골목은 보내지 않는다
        ok, why = capacity.night_status(a)
        if ok:
            kept.append(a)
        else:
            ctx.night_excluded[str(a["code"])] = (a.get("name"), why)
    alleys = kept
    ctx.all_full = False
    if ctx.ledger is not None:            # 좌석이 다 찬 골목(이용 시간대 어디에도 need 명 자리가 없음)은 뺀다
        n0 = len(alleys)
        # 일부 시간만 찬 골목은 남기고, 실제 방문 구간 전체의 잔여 좌석은 _evaluate에서 확인한다.
        alleys = [a for a in alleys if ctx.ledger.max_remaining_seats(a["code"], q["t0"], q["t_limit"]) >= ctx.need]
        ctx.all_full = n0 > 0 and not alleys
    gu = ctx.scope_gu if q.get("district_scope") == "same_gu" else None
    if gu:
        same = [a for a in alleys if a.get("district") == gu]
        if sum(1 for a in same if not used.get(str(a["code"]))) >= SCOPE_MIN_FREE_ALLEYS:
            alleys = same                  # 같은 구 후보가 충분하면 이웃 구는 아예 보지 않는다
    out_gu = (lambda a: 1 if gu and a.get("district") != gu else 0)
    w_dist = 4.0 if theme["id"] == "deep" else 9.0
    alleys.sort(key=lambda a: (out_gu(a), -(a["potential"] - w_dist * geo.dist_km(ref, a)
                                             - 25 * used.get(str(a["code"]), 0)), str(a["code"])))
    out = []
    want = set().union(*(PREF_KINDS.get(p, set()) for p in q["prefs"])) if q["prefs"] else set()
    want |= tastefit.want_kinds(q)
    for a in alleys[:8]:
        ps = tastefit.drop(q, party.drop_bars(q, [p for p in pois_idx[str(a["code"])] if p.get("id") not in used.get("_pois", set())]))
        by_kind: dict[str, list] = {}
        for p in ps:
            by_kind.setdefault(p.get("kind") or "restaurant", []).append(p)
        chosen = []
        kinds = sorted(by_kind, key=lambda k: (0 if k in want else 1, ["restaurant", "bar", "dessert", "cafe"].index(k)
                                               if k in ("restaurant", "bar", "dessert", "cafe") else 9,
                                               geo.stable_seed(k, theme["id"], a["code"])))
        for k in kinds:
            lst = by_kind[k]
            if "노포" in q["prefs"] and k == "restaurant":
                lst = sorted(lst, key=lambda p: (0 if any(w in str(p.get("name")) for w in NOPO_WORDS) else 1,
                                                 geo.stable_seed(p["id"], theme["id"])))
            else:
                lst = sorted(lst, key=lambda p: (0 if tastefit.matches_want(q, p) else 1, geo.stable_seed(p["id"], theme["id"])))
            chosen.extend(lst[:2 if k in want else 1])
        food = [p for p in chosen if not activities.is_activity(p.get("kind"))][:5]
        acts = [p for p in chosen if activities.is_activity(p.get("kind"))][:ACT_PER_ALLEY + (1 if want & activities.ALL else 0)]
        for p in food + acts:
            n = _poi_node(q, p, a)
            n["util"] = _util(q, n, theme)
            n["district"] = a.get("district")
            if out_gu(a):                  # 같은 구 정원 소진 → 이웃 구(효용 감점)
                n["util"] *= SCOPE_OUT_FACTOR
                n["out_of_scope"] = True
            out.append(n)
    out += _reach_acts(ctx, ref, theme, alleys, pois_idx, used, {c["ref"] for c in out})
    if mix_enabled():
        out += _tier_extras(ctx, ref, theme, used, out, radius_km, pois_idx)
    out += _spot_acts(ctx, start, ref, radius_km, theme)
    if q["mode"] in ("daily", "foreign") or "야경" in q["prefs"] or "산책" in q["prefs"]:
        for p in data.places(ctx.area):
            if p["code"] == start.get("ref") or geo.dist_km(start, p) > 2.5:
                continue
            if not any(w in str(p.get("name")) for w in NIGHT_SPOT_WORDS):
                continue
            if any(o.get("poi_kind") == "walk" and geo.dist_km(o, p) <= 0.6 for o in out):
                continue                  # 같은 공원이 산책 정거장으로 이미 있다
            n = _place_node(q, p, "spot")
            n["util"] = _util(q, n, theme)
            out.append(n)
    return out


MIX_EXTRA = 3          # 후보에 핫플(또는 숨은 핫플)이 이보다 적을 때 반경 안에서 더 붙일 가게 수(골목당 1곳)


def _tier_extras(ctx: _Ctx, ref, theme: dict, used: dict, have: list[dict], radius_km: float, pois_idx: dict) -> list[dict]:
    """섞기 규칙 후보: 후보에 숨은 핫플·핫플이 MIX_EXTRA 곳보다 적으면 반경 안 다른 골목에서 가까운 곳을 더한다
    (일상 모드는 뜬 상권 포함, 행사 밤은 분산 골목만).
    밤 영업 근거 없는 골목·좌석이 다 찬 골목·취향과 미성년 거르기는 다른 후보와 같다."""
    q = ctx.q
    need = [t for t in (place_tier.HIDDEN, place_tier.HOT) if sum(1 for c in have if c.get("tier") == t and not c.get("act")) < MIX_EXTRA]
    if not need:
        return []
    refs = {c["ref"] for c in have}
    want = set().union(*(PREF_KINDS.get(p, set()) for p in q["prefs"])) if q["prefs"] else set()
    want |= tastefit.want_kinds(q)
    gu = ctx.scope_gu if q.get("district_scope") == "same_gu" else None
    rows = []
    for a in ctx.alleys.values():
        code = str(a["code"])
        if not pois_idx.get(code) or geo.dist_km(ref, a) > radius_km:
            continue
        if a.get("role") == "anchor" and ctx.q["mode"] == "event":
            continue                       # 행사 밤에는 뜬 상권(앵커)으로 보내지 않는다(분산). 핫플은 분산 골목 안 붐비는 곳
        if gu and a.get("district") and a.get("district") != gu:
            continue
        if not capacity.night_status(a)[0]:
            continue
        if ctx.ledger is not None and ctx.ledger.max_remaining_seats(a["code"], q["t0"], q["t_limit"]) < ctx.need:
            continue
        ps = tastefit.drop(q, party.drop_bars(q, [p for p in pois_idx[code] if p.get("id") not in used.get("_pois", set())
                                                  and str(p.get("id")) not in refs
                                                  and not activities.is_activity(p.get("kind"))]))
        kinds = set()
        for p in sorted(ps, key=lambda p: (0 if (p.get("kind") in want or tastefit.matches_want(q, p)) else 1,
                                           DWELL.get(p.get("kind"), 45), geo.stable_seed(p["id"], theme["id"]))):
            if p.get("kind") in kinds:
                continue
            n = _poi_node(q, p, a)
            if n.get("tier") not in need:
                break                      # 같은 상권 가게는 등급이 같다
            kinds.add(p.get("kind"))
            rows.append((geo.dist_km(ref, a), code, len(kinds), n, a))
            if len(kinds) >= 3:            # 골목마다 다른 종류 셋(취향 종류 먼저, 그다음 짧게 머무는 종류: 막차 여유가 적을 때)
                break
    out = []
    for t in need:
        for _d, _c, _k, n, a in sorted((r for r in rows if r[3]["tier"] == t), key=lambda r: r[:3])[:2 * MIX_EXTRA]:
            n["util"] = _util(q, n, theme)
            n["district"] = a.get("district")
            n["mix_extra"] = True
            out.append(n)
    return out


def _paid_tiers(route: list[dict]) -> set:
    return {n.get("tier") for n in route if n.get("role") in ("poi", "popular") and n.get("list")}


def _enforce_mix(ctx: _Ctx, route: list[dict], cur_v: float, cands: list[dict], theme: dict, used: dict, depart0,
                 fixed: int, max_stops: int):
    """섞기 규칙: 후보가 있으면 숨은 핫플 1곳·핫플 1곳 이상을 넣는다. 넣거나(정거장 수 한도 안) 바꿔 끼우되,
    _evaluate 의 모든 가드(영업시간·미성년 22시·막차 여유·예산·종류 겹침·좌석)를 통과한 안만 받는다."""
    q = ctx.q
    want = set().union(*(PREF_KINDS.get(p, set()) for p in q["prefs"])) if q["prefs"] else set()
    want |= tastefit.want_kinds(q)
    keep_node = (lambda n: n.get("poi_kind") in want)   # 취향(설문·고른 종류)으로 고른 정거장은 바꾸지 않는다
    for need in (place_tier.HIDDEN, place_tier.HOT):
        have = _paid_tiers(route)
        if need in have:
            continue
        keep = have & {place_tier.HIDDEN, place_tier.HOT}
        best = None
        for c in cands:
            if c.get("tier") != need or c in route or c.get("role") != "poi":
                continue
            trials = []
            if len(route) - fixed < max_stops:
                trials += [route[:pos] + [c] + route[pos:] for pos in range(fixed, len(route) + 1)]
            trials += [route[:i] + [c] + route[i + 1:] for i in range(fixed, len(route))
                       if not keep_node(route[i]) or route[i].get("poi_kind") == c.get("poi_kind")]   # 같은 종류끼리는 바꿔도 취향 유지
            for tr in trials:
                if not keep <= _paid_tiers(tr) or not any(n.get("role") == "poi" for n in tr):
                    continue
                ev = _evaluate(ctx, tr, theme, used, depart0)
                if ev and (best is None or ev[0] > best[1]):
                    best = (tr, ev[0])
        if best:
            route, cur_v = best
    return route, cur_v


def _reach_acts(ctx: _Ctx, ref, theme: dict, alleys: list, pois_idx: dict, used: dict, have: set) -> list[dict]:
    """이 안에 놀거리(또는 고른 놀거리)를 꼭 보여 줘야 하는데(variety.begin) 상위 8골목에 없으면, 반경 안 다른 골목의 가장 가까운 곳 3곳을 더한다."""
    d = getattr(ctx, "div", None)
    if not d or not (d["need_act"] or d["need_want"]):
        return []
    q = ctx.q
    kinds = d["want"] if d["need_want"] else activities.PAID
    rows = []
    for a in alleys:
        for p in tastefit.drop(q, party.drop_bars(q, pois_idx.get(str(a["code"])) or [])):
            if p.get("kind") in kinds and str(p.get("id")) not in have and p.get("id") not in used.get("_pois", set()):
                rows.append((geo.dist_km(ref, p), str(p["id"]), p, a))
    out = []
    for _d, _i, p, a in sorted(rows, key=lambda r: r[:2])[:3]:
        n = _poi_node(q, p, a)
        n["util"] = _util(q, n, theme)
        n["district"] = a.get("district")
        out.append(n)
    return out


def _spot_acts(ctx: _Ctx, start: dict, ref, radius_km: float, theme: dict) -> list[dict]:
    """산책·전시·팝업(무료 정거장) 중 이 밤에 열려 있고 가까운 것 몇 곳. 피하는 보기·기간을 지킨다."""
    q = ctx.q
    near = min(radius_km, 2.0)
    rows = [p for p in tastefit.drop(q, data.activity_spots(ctx.area))
            if activities.open_on(p, q["t0"]) and geo.dist_km(ref, p) <= near and p.get("id") != start.get("ref")
            and not (start.get("role") == "spot" and geo.dist_km(start, p) <= 0.6)]   # 출발한 공원을 또 걷지 않게
    rows.sort(key=lambda p: (0 if tastefit.matches_want(q, p) else 1, geo.dist_km(ref, p), str(p["id"])))
    out = []
    for p in rows[:SPOT_ACT_MAX]:
        n = _spot_act_node(q, p)
        n["util"] = _util(q, n, theme)
        out.append(n)
    return out


def _act_slack(q) -> int:
    """놀거리를 넣을 때 막차 가드레일 앞에 남길 여유(분). 서울 밖 집(환승 사슬 막차)은 더 넉넉히."""
    h = q.get("home")
    far = bool(h and h.get("lat") is not None and farhome.region((float(h["lat"]), float(h["lng"]))) != "seoul")
    return ACT_SLACK_MIN + (30 if far else 0)


def _act_bonus(q, theme: dict, route: list[dict]) -> float:
    """놀거리를 섞은 코스 가산(정거장 둘 이상일 때만). 취향에서 고른 놀거리면 모든 안에서 크게."""
    stops = [n for n in route[1:] if n.get("role") in ("poi", "spot", "popular")]
    acts = [n for n in stops if n.get("act")]
    if len(stops) < 2 or not acts or tastefit.no_activity(q):
        return 0.0
    want = tastefit.play_kinds(q)
    if want and any(n.get("poi_kind") in want for n in acts):
        return MIX_BONUS_WANTED
    b = MIX_BONUS.get(theme["id"], 0.0)
    # 산책·셀프 사진(짧고 싸다)은 넣기 쉬워 코스마다 몰린다. 고르지 않았으면 가산을 줄여 돈 내는 놀거리와 고루 섞이게 한다
    return b * (0.5 if all(n.get("poi_kind") in LIGHT_ACTS for n in acts) else 1.0)


# =========================================================================== 일정·평가
def _schedule(ctx: _Ctx, route: list[dict], depart0):
    times = [(route[0].get("arrive", depart0), depart0)]
    legs = []
    t = depart0
    for a, b in zip(route, route[1:]):
        if b.get("leg"):
            lg = b["leg"]
        else:
            lg = ctx.leg(a, b)
        arr = t + timedelta(minutes=lg["minutes"])
        dep = arr + timedelta(minutes=b["dwell"])
        times.append((arr, dep))
        legs.append(lg)
        t = dep
    return times, legs


def _noise_risk(node, t) -> float:
    res = node.get("res")
    if res is None:
        return 0.0
    h = t.hour + t.minute / 60.0
    if h < 12:
        h += 24
    return float(res) * geo.clamp((h - 21.5) / 1.5)


def _last_train(ctx: _Ctx, p, after):
    st = data.subway(ctx.area, margin_km=0.5)
    if not st:
        return None
    s = min(st, key=lambda x: geo.dist_km(p, x))
    lt = s.get("last_train") or "00:00"
    try:
        t = geo.clock_on_night(after if after.hour >= 12 else after - timedelta(hours=12), lt)
    except (ValueError, TypeError):
        return None
    return {"station": s.get("name"), "lines": s.get("lines"), "time": t,
            "walk_min": geo.walk_minutes(p, s), "lat": s["lat"], "lng": s["lng"]}


def _detour_km(route: list[dict]) -> float:
    """출발 다음 정거장들을 더 짧게 도는 순서와의 거리 차(km). 정거장 4곳 이하만 센다(순열 24개 이하)."""
    pts = [(n["lat"], n["lng"]) for n in route if n.get("lat") is not None and n.get("lng") is not None]
    if len(pts) < 3 or len(pts) > 5:
        return 0.0
    from itertools import permutations

    def d(seq):
        return sum(geo.dist_km(seq[i], seq[i + 1]) for i in range(len(seq) - 1))
    cur = d(pts)
    best = min(d([pts[0], *perm]) for perm in permutations(pts[1:]))
    return max(0.0, cur - best)


def _evaluate(ctx: _Ctx, route: list[dict], theme: dict, used: dict, depart0):
    q = ctx.q
    times, legs = _schedule(ctx, route, depart0)
    if not plan_extras.route_ok(q, route, legs):
        return None
    end = times[-1][1]
    if end > q["t_limit"]:
        return None
    alleys = {n["alley_code"] for n in route if n.get("role") == "poi"}
    if len(alleys) > 2:
        return None
    kinds = [n.get("poi_kind") for n in route[1:] if n.get("role") in ("poi", "spot")]
    if len(kinds) != len(set(kinds)):
        return None
    spend = sum(n.get("list", 0) * 0.8 for n in route) + SERVICE_FEE[q["mode"]] + ctx.ride_est
    if spend > q["budget"] and any(n.get("role") == "poi" for n in route):
        return None
    v = 0.0
    lam = LAMBDA * theme["lam"] * tastefit.lam_factor(q)
    nu = NU * theme["nu"]
    acts = [n for n in route[1:] if n.get("act")]
    if len(acts) > (2 if len(tastefit.play_kinds(q)) >= 2 else 1):
        return None                       # 놀거리는 한 코스에 하나(두 가지 이상 고른 일행은 둘까지)
    v += _act_bonus(q, theme, route)
    v += variety.score(ctx, route)     # 앞 안과 다른 뼈대·첫 종류, 놀거리 고루(거르는 조건은 아래 그대로)
    for n, (arr, dep) in zip(route[1:], times[1:]):
        if n.get("close") is not None and dep > n["close"]:
            return None
        if n.get("last_entry") is not None and arr > n["last_entry"]:
            return None                   # 마지막 입장(방탈출 마지막 회차 등)을 넘겨 도착
        if n.get("opens") is not None and arr < n["opens"]:
            return None
        ci = ctx.cong(n["cong_code"], arr) if n.get("cong_code") else 0.4
        v += n.get("util", 0.5) + nu * n.get("potential", 0) / 100.0 - lam * ci - MU * _noise_risk(n, arr)
        if n.get("alley_code") and used.get(str(n["alley_code"]), 0):
            v -= 0.8 * used[str(n["alley_code"])]
        if ctx.ledger is not None and n.get("role") == "poi" and n.get("alley_code") \
                and ctx.ledger.remaining_seats(n["alley_code"], arr, dep) < ctx.need:
            return None                   # 그 시간대 골목 좌석이 모자람
    v -= TAU * tastefit.tau_factor(q) * sum(lg["minutes"] for lg in legs) / 60.0
    v -= DETOUR_W * _detour_km(route)   # 같은 가게를 더 짧게 도는 순서가 있으면 되짚는 거리만큼 깎는다(지그재그 방지, 12-19)
    if ctx.guard and not ctx.relax_last_train and len(route) > 1:
        # 막차 가드레일: 동승이 확정되기 전에는 마지막 가게를 leave_by(귀가 방향 막차 − 30분 − 도보) 전에 나선다
        lr = ctx.last_ride(route[-1])
        if lr and end > lr["leave_by"]:
            return None
        if acts and lr and end > lr["leave_by"] - timedelta(minutes=_act_slack(q)):
            return None                   # 놀거리는 막차 여유(분산 출발 늦춤 포함)가 넉넉할 때만 넣는다(환승 귀가 사슬 보호)
    return v, times, legs


def _orienteer(ctx: _Ctx, start: dict, depart0, cands: list[dict], theme: dict, used: dict,
               prefix: list[dict] | None = None, max_stops: int = 3):
    prefix = prefix or []
    route = [start] + prefix
    base = _evaluate(ctx, route, theme, used, depart0)
    cur_v = base[0] if base else -1e9
    fixed = len(route)

    def stops(r):
        return len(r) - fixed

    while stops(route) < max_stops:
        best = None
        for c in cands:
            if c in route:
                continue
            for pos in range(fixed, len(route) + 1):
                trial = route[:pos] + [c] + route[pos:]
                ev = _evaluate(ctx, trial, theme, used, depart0)
                if ev is None:
                    continue
                gain = ev[0] - cur_v
                if gain <= 0:
                    continue
                dt = (ev[1][-1][1] - depart0).total_seconds() / 60.0
                score = gain / max(15.0, dt / max(1, stops(trial)))
                if best is None or score > best[0]:
                    best = (score, trial, ev[0])
        if best is None:
            break
        route, cur_v = best[1], best[2]
    # 지역 탐색: 2-opt(구간 뒤집기) + 미사용 후보와 교체
    for _ in range(12):
        improved = False
        n = len(route)
        for i in range(fixed, n - 1):
            for j in range(i + 1, n):
                trial = route[:i] + route[i:j + 1][::-1] + route[j + 1:]
                ev = _evaluate(ctx, trial, theme, used, depart0)
                if ev and ev[0] > cur_v + 1e-6:
                    route, cur_v, improved = trial, ev[0], True
        for i in range(fixed, len(route)):
            for c in cands:
                if c in route:
                    continue
                trial = route[:i] + [c] + route[i + 1:]
                ev = _evaluate(ctx, trial, theme, used, depart0)
                if ev and ev[0] > cur_v + 1e-6:
                    route, cur_v, improved = trial, ev[0], True
        if not improved:
            break
    if max_stops > 0 and not any(n.get("role") == "poi" for n in route):
        # 선택한 명소 때문에 시간·정거장 수가 꽉 찼다면 고정 구간만 남긴 안도 비교한다.
        best = None
        for c in cands:
            if c.get("role") != "poi":
                continue
            trials = [route[:fixed] + [c]]
            if 0 < stops(route) < max_stops:
                trials.extend(route[:pos] + [c] + route[pos:] for pos in range(fixed, len(route) + 1))
            for trial in trials:
                ev = _evaluate(ctx, trial, theme, used, depart0)
                if ev and (best is None or ev[0] > best[1]):
                    best = (trial, ev[0])
        if best:
            route, cur_v = best
    if mix_enabled():
        route, cur_v = _enforce_mix(ctx, route, cur_v, cands, theme, used, depart0, fixed, max_stops)
    return route, cur_v


# =========================================================================== 앵커
def _daily_anchors(ctx: _Ctx) -> list[dict]:
    q = ctx.q
    point = q.get("start_point")
    if not point and q["duration_min"] < 60:
        # 지역만 고른 짧은 일정은 30~60분짜리 1차 대신 그 지역의 역을 만남 지점으로 삼는다.
        center = data.area_center(ctx.area)
        area_name = data.area(ctx.area)["name"].split("·")[0]
        station = min(data.subway(ctx.area) or [],
                      key=lambda s: (s["name"].removesuffix("역") != area_name, geo.dist_km(center, s)), default=None)
        if station:
            point = {**station, "name": station["name"].removesuffix("역") + "역"}
    if point:
        # 출발지는 만나는 지점이다. 임의의 첫 가게 체류 시간이나 가격을 부과하지 않는다.
        code = f"origin:{geo.stable_seed(point['lat'], point['lng']):08x}"
        node = _place_node(q, {**point, "code": code, "name": point["name"] or "출발지"}, "spot", dwell=0)
        node.update(cong_code=None, poi_kind=None)
        return [node]
    out = []
    for p in data.places(ctx.area):
        cat = str(p.get("category") or "")
        nightish = any(w in str(p.get("name")) for w in NIGHT_SPOT_WORDS)
        if cat == "인구밀집지역" and q["mode"] != "foreign":
            continue
        s = 0.3 + (0.8 if nightish and ("야경" in q["prefs"] or "산책" in q["prefs"] or q["mode"] == "foreign") else 0)
        s += 0.4 if nightish else 0.0
        if q["mode"] == "foreign" and cat == "관광특구":
            s += 0.9
        s -= 0.8 * ctx.cong(p["code"], q["t0"])
        n = _place_node(q, p, "spot", dwell=30)
        n["score"] = s
        out.append(n)
    # 이미 뜬 상권(앵커 후보)의 가게도 1차 핫플로 쓸 수 있다
    pois_idx = _pois_by_alley(ctx.area)
    want = set().union(*(PREF_KINDS.get(p, set()) for p in q["prefs"])) if q["prefs"] else {"bar", "restaurant"}
    for a in ctx.alleys.values():
        if a.get("role") != "anchor" or a.get("type") not in ("골목상권", "발달상권"):
            continue
        ps = tastefit.drop(q, party.drop_bars(q, [p for p in pois_idx.get(str(a["code"]), []) if p.get("kind") in (want or {"bar", "restaurant"})]))
        if not ps:
            continue
        p = sorted(ps, key=lambda p: geo.stable_seed(p["id"]))[0]
        n = _poi_node(q, p, a, role="popular")
        n["potential"] = 0.0
        n["dwell"] = DWELL.get(p.get("kind"), 45)
        s = 0.5 + (0.5 if ("술" in q["prefs"] or "맛집" in q["prefs"]) else 0.0) - 0.8 * ctx.cong(str(a["code"]), q["t0"])
        if q["mode"] == "foreign":
            s -= 0.4
        n["score"] = s + 0.1 * (a.get("night_share_pct") or 0)
        out.append(n)
    out = weather_pref.filter_anchors(q, out)
    out = [n for n in out if n["dwell"] + 20 <= q["duration_min"]]
    out.sort(key=lambda n: (-n["score"], n["key"]))
    return out


# =========================================================================== 패키지 조립
def _stop_dict(ctx: _Ctx, n: dict, order: int, arr, dep, lang: str) -> dict:
    code = n.get("cong_code")
    t_c = dep if n.get("role") == "venue" else arr
    if code:
        try:
            f = congestion.forecast(code, geo.iso(t_c), ctx.events)
            cg = {"level": f["level"], "index": f["index"]}
        except (KeyError, ValueError):
            cg = {"level": "보통", "index": 0.4}
    else:
        cg = None
    name = n["name"]
    if lang == "en":
        name = n.get("name_en") or textutil.to_english(name)
    return {"order": order, "kind": n["kind"], "role": n.get("role"), "ref": n["ref"], "name": name,
            "name_ko": n["name"], "lat": round(n["lat"], 6), "lng": round(n["lng"], 6),
            "arrive": geo.iso(arr), "depart": geo.iso(dep), "dwell_min": round(geo.minutes_between(arr, dep), 1),
            "congestion": cg, "item": None, "poi_kind": n.get("poi_kind"), "biz": n.get("biz"), "list_price": n.get("list", 0),
            "alley_code": n.get("alley_code"), "alley_name": n.get("alley_name"), "alley_type": n.get("alley_type"),
            "potential": n.get("potential"), "close_by": n.get("close_by"), "res": n.get("res"),
            "cong_code": code, "tier": n.get("tier"), "tier_why": n.get("tier_why"), "busy": n.get("busy"),
            **(_act_stop(n, arr, dep, lang) if n.get("act") else {})}


def _act_stop(n: dict, arr, dep, lang: str) -> dict:
    """놀거리 정거장의 화면용 말: activity_label('코인노래방 1시간'), price_pp·price_unit('1시간 기준'), 영업 근거."""
    return {"activity": True, "activity_label": activities.label(n, geo.minutes_between(arr, dep), lang),
            "kind_label": (activities.defaults(n["poi_kind"]).get("en" if lang == "en" else "ko")),
            "price_pp": n.get("price_pp") or 0, "price_unit": n.get("price_unit"), "hours_source": n.get("hours_source"),
            "opens": geo.iso(n["opens"]) if n.get("opens") else None,
            "last_entry": geo.iso(n["last_entry"]) if n.get("last_entry") else None,
            "closes": geo.iso(n["close"]) if n.get("close") else None, "source_url": n.get("source_url"),
            "category_name": n.get("category_name")}


def _materialize(ctx: _Ctx, route, times, legs, theme, idx: int) -> dict:
    q = ctx.q
    lang = q["lang"]
    stops = [_stop_dict(ctx, n, i + 1, arr, dep, lang) for i, (n, (arr, dep)) in enumerate(zip(route, times))]
    leg_rows = []
    for i, lg in enumerate(legs):
        row = {"from": i + 1, "to": i + 2}
        row.update(lg)
        leg_rows.append(row)
    pid = f"pkg-{q['area']}-{q['mode']}-{idx + 1}-" + format(geo.stable_seed(
        q["area"], q["mode"], q["event_id"], geo.iso(q["t0"]), *[n["key"] for n in route]), "06x")[:6]
    main = next((n for n in route if n.get("role") == "poi"), None)
    alley_main = ctx.alleys.get(str(main["alley_code"])) if main else None
    n_paid = sum(1 for n in route if n.get("role") in ("poi", "popular"))
    if q["mode"] == "event":
        ev = q["event"]
        title = f"{KIND_LABEL.get(ev.get('kind'), '행사')} 끝, {_alley_label(alley_main) if alley_main else '골목'} {n_paid + 1}차"
        title_en = f"After the {KIND_LABEL_EN.get(ev.get('kind'), 'show').lower()}: " + \
                   (textutil.to_english(_short(alley_main["name"])) if alley_main else "alley")
    else:
        a0 = route[0]
        title = f"{_short(a0['name'])} → {_alley_label(alley_main) if alley_main else '골목'} {n_paid + 1}차"
        title_en = f"{a0.get('name_en') or textutil.to_english(a0['name'])} + " + \
                   (textutil.to_english(_short(alley_main["name"])) if alley_main else "local alley")
    pkg = {
        "id": pid, "title": title_en if lang == "en" else title, "title_ko": title, "title_en": title_en,
        "mode": q["mode"], "area": q["area"], "theme": theme["name"], "stops": stops, "legs": leg_rows,
        "price": None, "ride_home": None, "dispersion": None, "explain": [], "data_sources": [],
        "meta": {"area": q["area"], "mode": q["mode"], "lang": lang, "event_id": q["event_id"],
                 "t0": geo.iso(q["t0"]), "t_limit": geo.iso(q["t_limit"]), "natural_end": geo.iso(times[-1][1]),
                 "party_size": q["party_size"], "party_ages": q["party_ages"], "budget": q["budget"], "prefs": q["prefs"],
                 "theme_id": theme["id"]},
        "simulated": True,
        "assumptions": [
                        # hooks_walknet 가 설치되면 도보 구간은 routed=True (OSM 실제 보행 경로)
                        "도보 구간은 OpenStreetMap 실제 보행 경로 기준(시속 4.5km), 그 밖의 이동은 직선거리×1.3 근사"
                        if any(lg.get("routed") for lg in leg_rows) else "이동 시간은 직선거리×1.3 근사"],
    }
    _tier_summary(pkg)
    names = variety.pick_name(ctx, route)   # 정거장 종류로 지은 패키지 이름(이번 추천 안에서 겹치지 않게)
    pkg.update(names, package_name=names["package_name_en"] if lang == "en" else names["package_name_ko"])
    return pkg


def _tier_summary(pkg: dict) -> dict:
    """패키지의 등급 섞임: 돈 내는 가게 정거장 기준 숨은 핫플·핫플 수와 섞였는지. 정거장마다 tier_mixed 도 붙인다
    (할인 계산과 콘솔 예산(externality)이 같은 값을 쓴다)."""
    paid = [s for s in pkg["stops"] if s.get("role") in ("poi", "popular") and s.get("list_price")]
    h = sum(1 for s in paid if s.get("tier") == place_tier.HIDDEN)
    o = sum(1 for s in paid if s.get("tier") == place_tier.HOT)
    for s in pkg["stops"]:
        s["tier_mixed"] = h > 0
    pkg["tier_mix"] = {"hidden": h, "hot": o, "paid": len(paid), "mixed": bool(h and o)}
    return pkg["tier_mix"]


def _eul(word: str) -> str:
    w = str(word or "").strip()
    if w and w[-1].isdigit():
        return "을" if w[-1] in "013678" else "를"     # 영·일·삼·육·칠·팔
    c = ord(w[-1]) if w else 0
    return "을" if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else "를"


def _tier_line(pkg: dict, lang: str) -> str | None:
    """가격 내역 한 줄: "숨은 핫플 ○○를 들러서 핫플 △△도 10% 싸게"."""
    stops = pkg["stops"]
    hid = next((s for s in stops if s.get("tier") == place_tier.HIDDEN and s.get("item")), None)
    hot = next((s for s in stops if s.get("tier") == place_tier.HOT and s.get("item") and s.get("tier_mixed")), None)
    if not hid or not hot:
        return None
    r = int(round(100 * float(hot["item"].get("discount_rate") or 0)))
    if r <= 0:
        return None
    if lang == "en":
        return f"Stop by the hidden gem {hid['name']} and get {r}% off the hot spot {hot['name']} too"
    return f"숨은 핫플 {hid['name']}{_eul(hid['name'])} 들러서 핫플 {hot['name']}도 {r}% 싸게"


def _items(pkg: dict) -> list[dict]:
    lang = pkg["meta"]["lang"]
    items = []
    mixed = _tier_summary(pkg)["hidden"] > 0
    for s in pkg["stops"]:
        lst = s.get("list_price") or 0
        if not lst:
            s["item"] = None
            continue
        ci = (s.get("congestion") or {}).get("index", 0.4)
        d, shop = place_tier.item_discount(s, ci, mixed)
        pk = int(round(lst * (1 - d) / 100.0)) * 100
        shop_won = min(lst - pk, int(round(lst * shop / 100.0)) * 100)
        pool_won = (lst - pk) - shop_won
        funded = " · ".join(x for x in (f"가게 {int(round(shop * 100))}%" if shop_won else "",
                                         f"제휴·정책 지원 {int(round((d - shop) * 100))}%" if pool_won else "") if x)
        vc = None
        if s.get("activity"):
            nm = activities.item_name(s, lang)
        elif VOUCHERS and voucher.is_voucher_kind(s.get("poi_kind")):
            # 금액권(#698): 액면 안에서 메뉴는 가게에서 자유롭게, 넘는 금액은 가게에서 따로. 할인은 액면에 붙는다.
            nm = voucher.label(lst, lang)
            vc = {"face": lst, "options": voucher.options(s.get("poi_kind")), "kind": s.get("poi_kind"),
                  "line": voucher.LINE_EN if lang == "en" else voucher.LINE_KO}
        else:
            nm = (ITEM_NAME_EN if lang == "en" else ITEM_NAME).get(s.get("poi_kind"), "1인 세트")
        it = {"name": nm, "list": lst, "package": pk, "funded_by": funded, "discount_rate": d,
              "shop_rate": shop, "tier": s.get("tier"), "split": {"shop": shop_won, "partner": pool_won}}
        if vc:
            it["voucher"] = vc
        s["item"] = it
        row = {"name": f"{s['name']} · {nm}", "list": lst, "package": pk, "funded_by": funded,
               "split": it["split"], "tier": s.get("tier"), "order": s.get("order")}
        if vc:
            row["voucher"] = vc
        items.append(row)
    if any(lg.get("mode") == "bike" for lg in pkg["legs"]):
        items.append({"name": "따릉이 1시간권", "list": 1000, "package": 0, "funded_by": "제휴·정책 지원"})
    items.append({"name": "서비스 이용료", "list": 0, "package": SERVICE_FEE.get(pkg["mode"], 1500), "funded_by": ""})
    return items


def pigouvian_enabled() -> bool:
    """환경변수 NCHALO_PIGOUVIAN (기본 "1"). "0"·"false"·"off"·"no" 면 역혼잡통행료 분산 보상을 끈다."""
    return os.environ.get("NCHALO_PIGOUVIAN", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _pigouvian_ready(area: str, event_id: str) -> bool:
    """외부비용 표가 이미 있을 때만 쓴다(요청 중에 시뮬레이션을 새로 돌리지 않는다)."""
    try:
        from . import externality
        hit = ((externality._cache_doc() or {}).get("events") or {}).get(event_id)
        if hit and hit.get("area") == area:
            return True
        return ("live", area, event_id) in getattr(externality, "_mem", {})
    except Exception:
        return False


def _with_pigouvian(pkg: dict) -> dict:
    """행사 패키지에 역혼잡통행료(피구세형) 분산 보상을 **별도 가격 항목**으로 더한다(SPEC-v2 O4, hooks_h add 모드).

    가게 할인(가게 항목의 package)은 그대로 두고, hooks_h.apply_pigouvian(pkg, mode="add") 가 계산한 할인액을
    "분산 보상 (역혼잡통행료)" 한 줄(list 0, package −할인)로 넣는다. 합계·절감률은 breakdown 에서 다시 계산한다.
    """
    meta = pkg.get("meta") or {}
    ev_id = meta.get("event_id")
    if pkg.get("mode") != "event" or not ev_id or not pigouvian_enabled() or getattr(_PIG_TLS, "busy", False):
        return pkg
    if not _pigouvian_ready(pkg["area"], ev_id):
        pkg["pigouvian"] = {"applied": False, "fallback": True, "reason": "외부비용 표가 아직 없음"}
        return pkg
    from . import hooks_h
    _PIG_TLS.busy = True
    try:
        quote = (hooks_h.apply_pigouvian(pkg, mode="add") or {}).get("pigouvian") or {}
    except Exception as ex:      # 표 조회 실패 → 기존 가격 유지
        pkg["pigouvian"] = {"applied": False, "fallback": True, "reason": f"{type(ex).__name__}: {ex}"}
        return pkg
    finally:
        _PIG_TLS.busy = False
    store_pkg = sum(int((s.get("item") or {}).get("package") or 0) for s in pkg["stops"])
    won = int(min(int(quote.get("discount_won") or 0), store_pkg))
    if quote.get("fallback") or won <= 0:
        pkg["pigouvian"] = {**quote, "applied": False}
        return pkg
    lang = "en" if meta.get("lang") == "en" else "ko"
    pr = pkg["price"]
    br = list(pr["breakdown"])
    ride_at = next((i for i, b in enumerate(br) if str(b.get("name", "")).startswith(("귀가", "Shared taxi",
                                                                                         "Taxi home", "Subway home"))),
                   len(br))
    br.insert(ride_at, {"name": PIGOUVIAN_LINE[lang], "list": 0, "package": -won, "funded_by": PIGOUVIAN_FUNDER[lang]})
    list_total = sum(int(b["list"]) for b in br)
    package_total = sum(int(b["package"]) for b in br)
    saving = list_total - package_total
    pkg["price"] = {**pr, "breakdown": br, "list_total": list_total, "package_total": package_total,
                    "saving": saving, "saving_rate": round(saving / list_total, 3) if list_total > 0 else 0.0}
    pkg["pigouvian"] = {"applied": True, "mode": "add", "discount_won": won, "line": PIGOUVIAN_LINE[lang],
                        "funded_by": PIGOUVIAN_FUNDER[lang],
                        **{k: quote.get(k) for k in ("relief_won", "reference_mec_won", "itinerary_mec_won",
                                                     "onward_station", "refund_rate", "cap_won", "parts")}}
    ex = list(pkg.get("explain") or [])
    if ex and str(ex[-1]).startswith(("단품 합계", "Separately")):
        ex.pop()
    rr = int(round(100 * float(quote.get("refund_rate") or 0.5)))
    ex.append(f"분산 보상 {won:,}원: 종료 직후 역·광장으로 몰리는 대신 이 동선을 타서 덜어 준 혼잡 비용"
              f"(한계 외부비용 추정 {int(quote.get('relief_won') or 0):,}원)의 {rr}%를 돌려드려요 (역혼잡통행료)"
              if lang != "en" else
              f"Dispersal reward {won:,} KRW: {rr}% of the crowding cost you spare others by skipping the post-show rush "
              f"(estimated marginal external cost {int(quote.get('relief_won') or 0):,} KRW)")
    ex.append(f"단품 합계 {list_total:,}원 → 패키지 {package_total:,}원 "
              f"({pkg['price']['saving_rate']*100:.0f}% 절감, 1인 기준)" if lang != "en" else
              f"Separately {list_total:,} KRW → package {package_total:,} KRW per person "
              f"({pkg['price']['saving_rate']*100:.0f}% off)")
    pkg["explain"] = ex
    if "OA-12921" not in (pkg.get("data_sources") or []):
        pkg["data_sources"] = list(pkg.get("data_sources") or []) + ["OA-12921"]
    return pkg


def _sources_for(files: list[str]) -> list[str]:
    defaults = {"places": ["OA-21285"], "alleys": ["OA-15572", "OA-15568", "OA-15577", "OA-15560"],
                "pois": ["OA-16094"], "transit": ["OA-12921", "OA-15492", "OA-21235"],
                "hourly_profiles": ["OA-12252", "OA-21285"], "od_demand": ["OA-22300"],
                "safety": ["OA-22205", "OA-21695", "OA-15069", "OA-20884", "OA-22586", "OA-22731"],
                "events": []}
    by_file = {}
    for s in data.sources():
        f = str(s.get("file") or "").replace(".json", "")
        ids = [d.get("id") for d in s.get("datasets") or [] if d.get("id")]
        if ids:
            by_file[f] = ids
    out = []
    for f in files:
        for i in by_file.get(f, defaults.get(f, [])):
            if i not in out:
                out.append(i)
    return out


SUBWAY_FARE = 1550     # 지하철 기본요금(교통카드) 가정치
LATE_MIN_WINDOW = 60   # 시작 후 막차 가드레일까지 60분이 안 되면 골목 동선을 넣을 수 없어 '막차 이후' 패키지로 안내


def _home_plan_lines(pkg: dict, hp: dict, ride: dict, lang: str) -> list[str]:
    """귀가 계획 설명: 막차 가드레일·동승 취소 대비·막차 이후 대안·반딧불이버스."""
    out = []
    if not hp:
        return out
    d = hp.get("detail") or {}
    lb = hp.get("leave_by")
    lbt = geo.hhmm(geo.parse_iso(lb)) if lb else None
    st = hp.get("station")
    sched = hp.get("schedule") or ""
    dir_ = f"({d.get('direction')} 방면)" if d.get("direction") else ""
    margin = f", 환승 여유 {fmt_dur(d.get('transfer_margin_min'))}" if d.get("transfer_margin_min") else ""
    if hp["mode"] == "subway":
        out.append(f"막차 가드레일: {sched} 막차는 {st}역 {hp['last_train']}{dir_}. {lbt}까지 "
                   f"마지막 가게를 나서도록 동선을 끝냈어요(역에 막차 30분 전 도착{margin}, 도보 {fmt_dur(hp['walk_min'])})"
                   if lang != "en" else
                   f"Last-train guard: last train from {textutil.romanize_word(st)} Stn. at {hp['last_train']} "
                   f"({sched}); leave the last stop by {lbt} (30 min buffer).")
    elif hp["mode"] == "taxi_share":
        fb = hp.get("fallback") or {}
        if fb.get("mode") == "subway":
            out.append(f"동승이 취소되면 {geo.hhmm(geo.parse_iso(fb['leave_by']))}까지 {fb['station']}역으로 가면 "
                       f"막차({fb['last_train']}{dir_})를 탈 수 있어요"
                       if lang != "en" else
                       f"If the shared taxi falls through, reach {textutil.romanize_word(fb['station'])} Stn. by "
                       f"{geo.hhmm(geo.parse_iso(fb['leave_by']))} for the last train ({fb['last_train']}).")
        else:
            out.append(f"동승이 취소되면 막차가 끊긴 시간이라 N버스(2,500원) 또는 단독 택시(약 {fb.get('taxi_solo_won') or 0:,}원)로 "
                       "가야 해요" if lang != "en" else "If the shared taxi falls through: night bus (2,500 KRW) or solo taxi.")
    else:
        why = pkg.get("meta", {}).get("late_reason") or "막차 이후 종료"
        fare = ride.get("fare_solo")
        out.append(f"막차 이후 귀가({why}): N버스(2,500원), 단독 택시"
                   + (f"(약 {fare:,}원)" if fare else "") + " 중에서 고르세요"
                   if lang != "en" else "After the last train: night bus (2,500 KRW) "
                                        "or solo taxi.")
    out.append(homeplan.bandi_note(pkg["meta"]["area"], lang))
    return out


def _finalize(pkg: dict, ctx: _Ctx | None = None) -> dict:
    """가격·설명·출처를 현재 시간표·귀가·분산 정보로 다시 계산."""
    meta = pkg["meta"]
    lang = meta["lang"]
    ride = pkg.get("ride_home") or {}
    items = _items(pkg)
    ride_for_price = None
    hp = pkg.get("home_plan") or ride.get("home_plan") or {}
    if hp.get("mode") == "subway":
        fare_each, fare_detail = party.transit_each(meta, SUBWAY_FARE)   # 청소년·어린이 요금(#379)
        if fare_detail:
            meta["transit_fare"] = fare_detail
        items.append({"name": party.transit_name("귀가 지하철 (막차 가드레일)" if lang != "en" else "Subway home (base fare)",
                                                 fare_detail, lang),
                      "list": fare_each, "package": fare_each, "funded_by": ""})
    elif ride.get("fare_solo"):
        ride_for_price = {"fare_solo": ride["fare_solo"], "fare_each": ride["fare_each"],
                          "group_size": ride.get("group_size"), "vehicle": ride.get("vehicle"),
                          "name": None if lang != "en" else ("Shared taxi home" if ride.get("matched") else "Taxi home")}
    pkg["price"] = pricing.price_package(items, ride_for_price)
    pkg["price"]["per_person"] = True
    pkg["price"]["tier_line"] = _tier_line(pkg, lang)
    alleys = {}
    try:
        if not data.is_temp(meta["area"]):
            alleys = {str(a["code"]): a for a in alley_score.scored_alleys(meta["area"])}
    except Exception:
        pass
    ex = []
    stops = pkg["stops"]
    disp = pkg.get("dispersion") or {}
    if meta["mode"] == "event" and meta.get("event_id"):
        ev = data.event(meta["event_id"])
        venue = ev.get("venue_code")
        end = geo.parse_iso(ev["end"])
        off = int(disp.get("start_offset_min") or 0)
        try:
            f0 = congestion.forecast(venue, geo.iso(end), data.events(meta["area"]))
            f1 = congestion.forecast(venue, geo.iso(end + timedelta(minutes=off)), data.events(meta["area"]))
            if lang == "en":
                ex.append(f"{ev.get('venue_name')} at {geo.hhmm(end)}: crowd index {f0['index']:.2f} → "
                          f"leaving {off} min later: {f1['index']:.2f} (forecast)")
            elif off > 0:
                ex.append(f"{ev.get('venue_name')} {geo.hhmm(end)} 종료 직후 혼잡 {f0['level']}({f0['index']:.2f}) → "
                          f"{off}분 뒤 출발하면 {f1['level']}({f1['index']:.2f}) (실시간 도시데이터 기반 예측)")
            else:
                ex.append(f"{ev.get('venue_name')} {geo.hhmm(end)} 종료, 퇴장 혼잡 {f0['level']}({f0['index']:.2f}): "
                          f"역 반대 방향 골목으로 먼저 빠집니다 (예측)")
        except (KeyError, ValueError):
            pass
        fact = evidence.exit_peak(venue)
        if fact and lang != "en":
            ex.append(fact)
        if meta["area"] == "jamsil" and lang != "en":
            ex.append(evidence.FACTS["linger"])
    seen = set()
    for s in stops:
        a = alleys.get(str(s.get("alley_code"))) if s.get("alley_code") else None
        if not a or a["code"] in seen or a.get("role") == "anchor":
            continue
        seen.add(a["code"])
        if lang == "en":
            ex.append(f"{textutil.to_english(_short(a['name']))}: night sales share {100*(a.get('night_sales_share') or 0):.0f}%"
                      f" (Seoul percentile {100*(a.get('night_share_pct') or 0):.0f}), potential {a['potential']:.0f}/100")
        else:
            r = [x for x in a.get("reasons", []) if "예측" in x or "백분위" in x][:2]
            ex.append(f"{_alley_label(a)}: " + " · ".join(r) + f" (잠재력 {a['potential']:.0f}, 추정매출 학습 모델)")
        if a.get("close_by") and lang != "en":
            ex.append(f"{_alley_label(a)}는 주거 비율 {100*(a.get('residential_ratio') or 0):.0f}%라 "
                      f"{a['close_by']} 전에 동선을 끝냅니다 (주민 상생)")
    for lg in pkg["legs"]:
        if lg.get("mode") == "bike":
            a, b = stops[lg["from"] - 1], stops[lg["to"] - 1]
            ex.append(f"{a['name']} → {b['name']} {lg['distance_km']:.1f}km는 따릉이 {fmt_dur(lg['minutes'])}"
                      if lang != "en" else f"{a['name']} → {b['name']}: {lg['distance_km']:.1f} km by Ttareungyi bike")
            break
    if meta["mode"] == "event" and lang != "en":
        venue = (data.event(meta["event_id"]) or {}).get("venue_code") if meta.get("event_id") else None
        if venue in ("POI109", "POI105") and any(lg.get("distance_km", 0) >= 1.0 for lg in pkg["legs"][:1]):
            ex.append(evidence.FACTS["no_alley_nearby"])
    if ride.get("fare_solo"):
        if ride.get("matched"):
            ex.append(f"귀가: {ride.get('direction', '')} {ride['group_size']}인 동승({ride['vehicle']}), 1인 "
                      f"{ride['fare_each']:,}원 (" + ("혼자" if meta.get('party_size', 1) <= 1 else "일행끼리만")
                      + f" 타면 1인 {ride['fare_solo']:,}원, {ride.get('saving_rate', 0)*100:.0f}% 절감. "
                      + "합승 미터요금에 기사 몫 20%를 얹어 거리 비례로 나눔, 심야할증 반영)"
                      if lang != "en" else
                      f"Ride home: {ride['group_size']} riders share a taxi, {ride['fare_each']:,} KRW each "
                      f"(solo {ride['fare_solo']:,} KRW)")
        else:
            ex.append(f"같은 방향 동승 상대가 아직 확정되지 않았어요(혼자 타면 1인 약 {ride['fare_solo']:,}원)"
                      if lang != "en" else f"No ride-share match yet (solo taxi about {ride['fare_solo']:,} KRW)")
    elif ride.get("taxi_solo_won"):
        ex.append(f"같은 방향 동승 상대가 아직 확정되지 않아 막차로 귀가해요(택시면 1인 약 {ride['taxi_solo_won']:,}원)"
                  if lang != "en" else f"No ride-share match yet, so you go home by the last train "
                                       f"(taxi would be about {ride['taxi_solo_won']:,} KRW)")
    if ride.get("needs_gender") and (ride.get("fare_solo") or ride.get("taxi_solo_won")):
        ex.append("성별을 알려 주시면 같은 성별 중형 동승을 찾아 귀가비를 더 줄일 수 있어요 "
                  "(지금은 일행끼리 또는 4팀 이상 대형 동승만 가능)" if lang != "en" else
                  "Tell us your gender to unlock same-gender shared taxis (until then: own party or 4+ party van).")
    ex.extend(_home_plan_lines(pkg, hp, ride, lang))
    if disp.get("why"):
        ex.append(disp["why"] if lang != "en" else disp.get("why_en", disp["why"]))
    if pkg["price"].get("tier_line"):
        ex.append(pkg["price"]["tier_line"])
    pr = pkg["price"]
    ex.append(f"단품 합계 {pr['list_total']:,}원 → 패키지 {pr['package_total']:,}원 "
              f"({pr['saving_rate']*100:.0f}% 절감, 1인 기준)" if lang != "en" else
              f"Separately {pr['list_total']:,} KRW → package {pr['package_total']:,} KRW per person "
              f"({pr['saving_rate']*100:.0f}% off)")
    pkg["explain"] = ex
    files = ["places", "alleys", "pois", "hourly_profiles"]
    if any(lg.get("mode") == "bike" for lg in pkg["legs"]) or ride.get("last_train"):
        files.append("transit")
    if ride.get("fare_solo") or ride.get("taxi_solo_won"):
        files.append("od_demand")
    pkg["data_sources"] = _sources_for(files)
    if meta["mode"] == "event":
        pkg["data_sources"].append("events: sample")
    return pkg


# =========================================================================== 공개 함수
def _prepare(q: dict, req: dict, ledger=None):
    """plan_packages 와 revise.revise_package 가 같이 쓰는 계획 준비: 맥락·막차 가드레일·출발 앵커. (ctx, used, anchors, late_reason)"""
    ctx = _Ctx(q)
    ctx.ledger = ledger if ledger is not None else capacity.SeatLedger(q["area"])
    if getattr(ctx.ledger, "need", None):
        ctx.need = ctx.ledger.need
    ctx.ride_est = 0
    if q["home"]:
        tf = pricing.trip_fare(data.area_center(q["area"]), (q["home"]["lat"], q["home"]["lng"]),
                               geo.iso(q["t_limit"]))
        ctx.ride_est = int(tf["fare"] / max(2.5, q["party_size"]))
    used: dict = {"_pois": set()}
    variety.init(ctx, req)
    anchors = _daily_anchors(ctx) if q["mode"] in ("daily", "foreign") else []
    # 늦은 귀가 모드: 이용자가 고른 경우(late_ok) 또는 시작 시점에 이미 막차 가드레일을 지킬 수 없는 경우
    if q["mode"] == "event" and q["event"]:
        ev0 = q["event"]
        p0 = data.place(ev0["venue_code"]) or {"lat": ev0.get("lat"), "lng": ev0.get("lng")}
    elif anchors:
        p0 = anchors[0]
    else:
        p0 = dict(zip(("lat", "lng"), data.area_center(q["area"])))
    lr0 = homeplan.last_ride(q["area"], p0, q["home"], q["t0"]) if p0.get("lat") is not None else None
    if q["district_scope"] == "same_gu":
        ctx.scope_gu = anchor_district(q["area"], p0, q["event"])
    late_reason = None
    if q["late_ok"]:
        late_reason = "이용자가 늦은 귀가(막차 이후)를 선택"
    elif lr0 and lr0["leave_by"] < q["t0"] + timedelta(minutes=LATE_MIN_WINDOW):
        late_reason = f"시작({geo.hhmm(q['t0'])}) 직후 막차 가드레일 시각({geo.hhmm(lr0['leave_by'])})이 지나 막차 귀가가 어려움"
    ctx.guard = late_reason is None
    if plan_extras.no_guard(q):         # 자차·택시 귀가는 막차 가드레일 없음(#232)
        ctx.guard, late_reason = False, None
    return ctx, used, anchors, late_reason


def _start_node(q: dict, anchors: list, i: int):
    """i 번째 안의 출발 노드(행사장 또는 일상 앵커)와 첫 가게로 떠나는 시각."""
    if q["mode"] == "event":
        ev = q["event"]
        vp = data.place(ev["venue_code"]) or {"code": ev["venue_code"], "name": ev.get("venue_name"),
                                              "lat": ev.get("lat"), "lng": ev.get("lng")}
        start = _place_node(q, vp, "venue", dwell=0)
        start["name"] = ev.get("venue_name") or start["name"]
        start["arrive"] = geo.parse_iso(ev["start"])
        return start, q["t0"]
    start = dict(anchors[i % len(anchors)]) if anchors else _place_node(
        q, {"code": "center", "name": data.area(q["area"])["name"],
            "lat": data.area_center(q["area"])[0], "lng": data.area_center(q["area"])[1]}, "spot")
    start["arrive"] = q["t0"]
    return start, q["t0"] + timedelta(minutes=start["dwell"])


def _build_package(ctx: _Ctx, q: dict, route, times, legs, theme: dict, i: int, relaxed: bool, late_reason) -> dict:
    """_materialize + 가드·자치구·좌석 메타. plan_packages 와 revise 가 같이 쓴다."""
    pkg = _materialize(ctx, route, times, legs, theme, i)
    pkg["meta"]["guard"] = bool(ctx.guard and not relaxed)
    pkg["meta"]["late_reason"] = late_reason or ("막차 전에 끝나는 골목 동선이 없음" if relaxed else None)
    pkg["meta"]["late_ok"] = q["late_ok"]
    pkg["meta"]["district_scope"] = q["district_scope"]
    pkg["meta"]["district"] = ctx.scope_gu
    pkg["meta"]["district_fallback"] = any(n.get("out_of_scope") for n in route)
    pkg["meta"]["alley_districts"] = sorted({ctx.alleys[str(n["alley_code"])].get("district") or "?"
                                             for n in route if n.get("role") == "poi"
                                             and str(n.get("alley_code")) in ctx.alleys})
    pkg["meta"]["seat_capacity"] = {str(n["alley_code"]): {
        "free_seats": int(capacity.free_seats(ctx.alleys.get(str(n["alley_code"])))),
        "remaining_seats": int(max(0.0, ctx.ledger.remaining_seats(n["alley_code"], t0_, t1_)))}
        for n, (t0_, t1_) in zip(route, times) if n.get("role") == "poi" and n.get("alley_code")}
    pkg["meta"]["excluded_alleys"] = [{"code": c, "name": nm, "reason": why}
                                      for c, (nm, why) in sorted(ctx.night_excluded.items())]
    pkg["sold_out_reason"] = None
    if not any(n.get("role") == "poi" for n in route) and ctx.all_full:
        pkg["sold_out_reason"] = ("행사장 근처 골목 좌석이 이 시간대에 모두 찼어요(같은 구·이웃 구 포함)"
                                  if q["lang"] == "ko" else
                                  "Alley seats near the venue are sold out for this time (incl. neighbouring districts)")
    return pkg


def _finish(packages: list[dict], q: dict, ledger=None) -> list[dict]:
    """만든 패키지들에 분산 배정·귀가·선택 기능을 붙이고 언어를 맞춘다."""
    n_buyers = _default_buyers(q)
    user = {"home": q["home"], "gender": q["gender"], "party_size": q["party_size"], "home_name": q["home_name"]}
    from . import exit_pkg   # 퇴장 파동을 패키지마다 배정(#688): 분산 지연을 파동 시각으로
    out = plan_extras.apply(exit_pkg.attach(assign_dispersion(packages, n_buyers, user=user, ledger=ledger)), q)
    return enlocal.localize_packages(out) if q["lang"] == "en" else out


def plan_packages(req: dict, k: int = 3, ledger=None) -> list[dict]:
    """req -> Package 목록 (SPEC §5 스키마). 결정적(같은 req → 같은 결과).

    ledger: capacity.SeatLedger(행사 밤 골목 좌석 판매 장부). 주면 남은 좌석이 need(기본 = 일행 인원)보다 적은 골목·시간을
    피하고(같은 구 다음 골목 → 이웃 구), 후보가 모두 차면 패키지에 sold_out_reason 을 붙인다. 없으면 빈 장부.

    area="auto" + center{lat,lng}(또는 place_query): 핵심 3개 지역 안이면 그 위치에서 출발하고, 밖이면 임시 지역에서
    기본 모드(_plan_basic, 카카오 가게). 기본 모드로 만들 수 없으면 anywhere.PlanUnavailable(이유 code·message)."""
    req = anywhere.resolve(req)
    q = farhome.swap_home(_norm_req(req))   # 수도권 밖 집 → 방면 터미널까지 계획(#318)
    if data.is_temp(q["area"]):
        return _plan_basic(q, req, k)
    ctx, used, anchors, late_reason = _prepare(q, req, ledger)
    k = max(1, min(5, int(k or 3)))
    packages = []
    for i in range(k):
        theme = THEMES[i % len(THEMES)]
        relaxed = False
        start, depart0 = _start_node(q, anchors, i)
        variety.begin(ctx, i, k)
        cands = _candidates(ctx, start, theme, used, radius_km=SEARCH_KM if q["mode"] == "event" else 2.5)
        sold_out = ctx.all_full and not any(c.get("role") == "poi" for c in cands)
        route, v = _orienteer(ctx, start, depart0, cands, theme, used)
        if not sold_out and not any(n.get("role") == "poi" for n in route):
            # 막차 가드레일 안에 골목이 안 들어가면 먼저 '짧게 한 곳'(체류 절반, 최소 20분)으로 다시 짠다
            short = [dict(c, dwell=min(c["dwell"], max(20, int(c["dwell"] * 0.5))), short_visit=True) for c in cands
                     if c.get("role") == "poi"]
            route, v = _orienteer(ctx, start, depart0, short, theme, used, max_stops=1)
        if not sold_out and not any(n.get("role") == "poi" for n in route) and ctx.guard:
            # 그래도 없으면 가드를 풀고 '막차 이후' 경고·대안표를 붙인다(after_last_train)
            ctx.relax_last_train = True
            route, v = _orienteer(ctx, start, depart0, cands, theme, used)
            ctx.relax_last_train = False
            relaxed = True
        ev_ = _evaluate(ctx, route, theme, used, depart0) or (v,) + _schedule(ctx, route, depart0)
        times, legs = ev_[1], ev_[2]
        if q["mode"] == "event":
            times[0] = (geo.parse_iso(q["event"]["start"]), depart0)
        pkg = _build_package(ctx, q, route, times, legs, theme, i, relaxed, late_reason)
        packages.append(pkg)
        variety.note(ctx, route)
        for n in route:
            if n.get("role") == "poi":
                used[str(n["alley_code"])] = used.get(str(n["alley_code"]), 0) + 1
                used["_pois"].add(n["ref"])
    return _finish(packages, q, ledger)


def _plan_basic(q: dict, req: dict, k: int) -> list[dict]:
    from . import basicplan            # basicplan 이 router 를 import 한다
    return plan_extras.apply(basicplan.plan(q, req, k), q)   # 자차·택시·실시간 지하철도 같은 방식(#230)


def _default_buyers(q) -> int:
    if q["mode"] == "event" and q["event"]:
        return int(max(60, min(150, (q["event"].get("expected_attendance") or 10000) * 0.01)))
    return 60


# =========================================================================== 분산 배정
def synth_buyers(area: str, n: int, seed: int, window: tuple, prefix: str = "b") -> list[dict]:
    """생활이동(od_demand) 목적지 분포로 공동 구매자를 합성. 45%는 2인 일행."""
    od = data.od_demand(area)
    if not od:
        from . import nlp
        od = [{"dest": k, "lat": v[0], "lng": v[1], "share": 1.0} for k, v in nlp.GU.items()]
    R = random.Random(seed)
    w = [float(x["share"]) for x in od]
    out = []
    i = 0
    while len(out) < n:
        d = R.choices(od, weights=w)[0]
        la, ln = geo.offset(float(d["lat"]), float(d["lng"]), R.gauss(0, 1.0), R.gauss(0, 1.0))
        g1 = R.choice("FM")
        win = [geo.iso(window[0]), geo.iso(window[1])]
        if R.random() < 0.45 and len(out) <= n - 2:
            g2 = g1 if R.random() < 0.6 else ("M" if g1 == "F" else "F")
            pid = f"{prefix}p{i}"
            for j, g in enumerate((g1, g2)):
                out.append({"id": f"{prefix}{i}-{j}", "gender": g, "home": {"lat": la, "lng": ln}, "end_window": win,
                            "area": area, "party_id": pid, "dest": d.get("dest")})
        else:
            out.append({"id": f"{prefix}{i}", "gender": g1, "home": {"lat": la, "lng": ln}, "end_window": win,
                        "area": area, "party_id": f"{prefix}s{i}", "dest": d.get("dest")})
        i += 1
    return out[:n] if len(out) > n and out[n - 1].get("party_id") != out[n].get("party_id") else out


def _pkg_nodes(pkg: dict):
    stops = [s for s in pkg["stops"] if s["kind"] != "home"]
    start = stops[0]
    nodes = {"__start__": {"lat": start["lat"], "lng": start["lng"], "dwell": 0, "min_dwell": 0, "max_dwell": 0,
                           "close": None}}
    t0 = geo.parse_iso(pkg["meta"]["t0"]) if pkg["mode"] == "event" else geo.parse_iso(start["arrive"]) + \
        timedelta(minutes=start.get("dwell_min") or 0)
    if pkg["mode"] == "event":
        t0 = geo.parse_iso(pkg["meta"]["t0"])
    keys, prefix = [], []
    by_key = {}
    for s in stops[1:]:
        k = f"s:{s['ref']}"
        dw = float(s.get("dwell_min") or 30)
        if s.get("base_dwell"):
            dw = float(s["base_dwell"])
        close = _night_close(t0, s.get("close_by")) if s.get("close_by") else None
        if s.get("activity"):            # 놀거리: 마감·마지막 입장(+머묾)을 넘겨 순서를 바꾸지 않게
            lims = [c for c in (close, geo.parse_iso(s["closes"]) if s.get("closes") else None,
                                geo.parse_iso(s["last_entry"]) + timedelta(minutes=dw) if s.get("last_entry") else None) if c]
            close = min(lims) if lims else None
        nodes[k] = {"lat": s["lat"], "lng": s["lng"], "dwell": dw, "min_dwell": max(10.0, 0.65 * dw),
                    "max_dwell": 2.2 * dw, "close": close}
        by_key[k] = s
        keys.append(k)
    return start, nodes, keys, prefix, by_key, t0


def _fit_last_train(mine: dict, D: dict, area: str, home, t0, letters: dict, t_limit) -> dict:
    """동승 미확정 요청자의 일정을 막차 가드레일(leave_by) 안으로 다시 맞춘다. 못 맞추면 그대로(막차 이후 표시)."""
    from itertools import permutations
    by_key, nodes, prefix = D["by_key"], D["nodes"], D["prefix"]
    last_dep = mine["times"][-1][2]
    lr_end = homeplan.last_ride(area, by_key[mine["seq"][-1]], home, t0)
    if lr_end is None or last_dep <= lr_end["leave_by"]:
        return mine
    free = [k for k in mine["seq"] if k not in prefix]
    best = None
    for perm in permutations(free):
        lr = homeplan.last_ride(area, by_key[perm[-1]], home, t0)
        if not lr:
            continue
        for off in sorted(set([mine["start_offset_min"], *dispersion.OFFSETS])):
            opt = dispersion.simulate_option(nodes, prefix, perm[:-1], perm[-1], t0, off, min(t_limit, lr["leave_by"]),
                                             D["travel"], "__start__")
            if opt["late"] > 0:
                continue
            cost = abs(off - mine["start_offset_min"]) / 10.0 + (0 if list(perm) == free else 1.0)
            if best is None or cost < best[0]:
                best = (cost, opt)
    if best is None:
        return mine
    opt = best[1]
    out = dict(mine)
    out.update({"seq": opt["seq"], "times": opt["times"], "start_offset_min": opt["offset"],
                "end_key": opt["seq"][-1], "end_time": geo.iso(opt["times"][-1][2]),
                "slot": "→".join(letters.get(k, "?") for k in opt["seq"] if k not in prefix),
                "refit_last_train": True})
    return out


def _dispatch(pkg: dict, buyers: list[dict], win: tuple, extra_groups=None, extra_parties=None,
              max_size: int = 4, pre_units=None) -> dict:
    """한 패키지 구매자 집합에 대해 ① 귀가 그룹 ② 그룹별 마지막 골목·종료 시각 ③ 구성원별 순서·출발 지연을 배정."""
    area = pkg["area"]
    start, nodes, keys, prefix, by_key, t0 = _pkg_nodes(pkg)
    if not keys:
        return None
    # 마지막 골목 후보 = 이 패키지의 확산 골목 가게
    cand = []
    for k in keys:
        s = by_key[k]
        if s.get("alley_code") and s.get("role") == "poi" and all(c["code"] != s["alley_code"] for c in cand):
            cand.append({"code": s["alley_code"], "name": s.get("alley_name"), "lat": s["lat"], "lng": s["lng"],
                         "potential": s.get("potential") or 50, "close_by": s.get("close_by"), "key": k})
    if not cand:
        s = by_key[keys[-1]]
        cand = [{"code": f"stop:{keys[-1]}", "name": s.get("name_ko"), "lat": s["lat"], "lng": s["lng"],
                 "potential": 50, "close_by": s.get("close_by"), "key": keys[-1]}]
    origin = (sum(c["lat"] for c in cand) / len(cand), sum(c["lng"] for c in cand) / len(cand))
    if pre_units is not None:
        # 이미 만든 귀가 그룹(행사 전체 구매자 기준)을 이 패키지의 시간창으로 받는다
        units = pre_units
        for grp in units:
            for u in grp:
                u.win = win
    else:
        units = grouping.cluster(buyers, max_size=max_size, origin=origin)
    slots = max(1, int(geo.minutes_between(win[0], win[1]) // grouping.STAGGER_MIN) + 1)
    per_slot = max(1, math.ceil(len(units) / (len(cand) * slots)))
    groups = grouping.assign_ends(units, cand, origin, stagger_min=grouping.STAGGER_MIN, per_slot=per_slot,
                                  group_prefix="G")
    key_of = {c["code"]: c["key"] for c in cand}
    for g in extra_groups or []:
        g = dict(g)
        g["end_alley"] = g.get("end_alley") or cand[-1]["code"]
        groups.append(g)
    parties: dict[str, list[str]] = {}
    for b in buyers:
        parties.setdefault(b["party_id"], []).append(b["id"])
    parties.update(extra_parties or {})

    alley_keys: dict[str, list[str]] = {}
    for k in keys:
        alley_keys.setdefault(str(by_key[k].get("alley_code")), []).append(k)

    def end_key_of(g):
        code = g.get("end_alley")
        if code in key_of:
            return alley_keys.get(str(code)) or [key_of[code]]
        return [cand[-1]["key"]]

    travel_cache: dict = {}

    def travel(a, b):
        kk = (a, b)
        if kk not in travel_cache:
            travel_cache[kk] = leg_between(area, nodes[a], nodes[b])["minutes"]
        return travel_cache[kk]

    n_all = sum(len(v) for v in parties.values())
    span = max(30.0, geo.minutes_between(t0, win[1]))
    # 가게별 15분 정원: 패키지 구매자의 절반(최소 4명)
    # 공공장소(spot)는 정원 제약 없음
    cap = {k: (max(4, int(math.ceil(n_all * 0.5))) if by_key[k].get("role") in ("poi", "popular")
               else 10 * max(1, n_all)) for k in keys + prefix}
    offsets = dispersion.OFFSETS
    res = dispersion.assign(nodes, keys, prefix, groups, parties, t0, travel, "__start__", cap, end_key_of,
                            offsets=offsets)
    naive = dispersion.naive_peak(nodes, keys, prefix, groups, parties, t0, travel, "__start__", end_key_of)
    peaks = {k: v for k, v in dispersion.peak_ratio(res["load"], cap).items()
             if by_key.get(k, {}).get("role") in ("poi", "popular")}
    naive = {k: v for k, v in naive.items() if k in peaks}
    return {"start": start, "nodes": nodes, "keys": keys, "prefix": prefix, "by_key": by_key, "t0": t0,
            "cand": cand, "groups": groups, "parties": parties, "res": res, "naive": naive, "peaks": peaks,
            "cap": cap, "per_slot": per_slot, "travel": travel}


_RIDE_MATCH: list = []   # ml.ride_match 를 처음 한 번만 찾는다(찾은 함수 또는 None). 테스트가 비워 다시 찾을 수 있다


def _ride_match_fn():
    """ml.ride_match(#134)를 늦게 불러온다. 없거나 import 가 실패하면 None → ride_home 에 확률 필드를 넣지 않는다."""
    if not _RIDE_MATCH:
        try:
            import ml  # type: ignore
            fn = getattr(ml, "ride_match", None)
            _RIDE_MATCH.append(fn if callable(fn) else None)
        except Exception:
            _RIDE_MATCH.append(None)
    return _RIDE_MATCH[0]


def ride_probability(area: str, home: dict, gender, party_size: int, n_buyers: int, width_min: float) -> dict:
    """동승 성사 확률 필드(p_match, p_low, p_basis). 모의 구매자 기준 확률이다(실측 아님). 계산할 수 없으면 빈 dict."""
    fn = _ride_match_fn()
    if fn is None:
        return {}
    try:
        r = fn({"area": area, "home": {"lat": home["lat"], "lng": home["lng"]}, "gender": gender or "U",
                "party_size": max(1, min(int(party_size or 1), 4)), "n_buyers": max(1, int(n_buyers)),
                "end_window": max(1.0, float(width_min))})
    except Exception:
        return {}
    if not isinstance(r, dict) or "p_match" not in r:
        return {}
    return {"p_match": r["p_match"], "p_low": r.get("p_low"), "p_basis": r.get("basis", "simulation")}


def _slot_ok(mine, dispatch, limit, ledger, people):
    """분산 배정은 혼잡을 줄이기 위한 선택 사항이다. 원래의 필수 제약을 넘길 수 없다."""
    if mine["times"][-1][2] > limit or mine["times"][-1][2] != geo.parse_iso(mine["end_time"]):
        return False
    for key, arr, dep in mine["times"]:
        stop = dispatch["by_key"][key]
        if stop.get("opens") and arr < geo.parse_iso(stop["opens"]):
            return False
        if stop.get("last_entry") and arr > geo.parse_iso(stop["last_entry"]):
            return False
        close = dispatch["nodes"][key]["close"]
        if close and dep > close:
            return False
        if ledger is not None and stop.get("role") == "poi" and stop.get("alley_code"):
            if ledger.remaining_seats(stop["alley_code"], arr, dep) < (ledger.need or people):
                return False
    return True


def assign_dispersion(packages: list[dict], n_buyers: int, user: dict | None = None, seed: int = 7, ledger=None) -> list[dict]:
    """귀가 그룹 우선 역산 배정. 각 패키지에 dispersion·ride_home 을 채우고 요청자 슬롯으로 시간표를 다시 만든다.

    user: {"home":{"lat","lng"}|None, "gender", "party_size"} (없으면 대표 구매자 1명 기준)
    패키지마다 "dispersion"."plan" 에 슬롯별 배정 요약(순서·출발 지연·인원)과 거점 피크(배정 전/후)를 넣는다.
    """
    if not packages:
        return []
    # 귀가 그룹 우선: 그룹은 같은 행사(같은 밤)의 전체 구매자 중에서 만든다. 패키지마다 같은 공동 구매자 풀을 쓰고,
    # 그룹이 정한 마지막 골목이 그 패키지의 골목이 된다(패키지별로 풀을 나누면 동승 상대가 3분의 1로 줄어든다).
    per_pkg = max(10, int(n_buyers or 36))
    pool_seed = geo.stable_seed(packages[0]["area"], packages[0]["meta"].get("event_id"), packages[0]["meta"]["t0"], seed)
    out = []
    for pkg in packages:
        pkg = dict(pkg)
        area = pkg["area"]
        start, nodes, keys, prefix, by_key, t0 = _pkg_nodes(pkg)
        if not keys:
            out.append(_with_pigouvian(_finalize(pkg)))
            continue
        t_nat = geo.parse_iso(pkg["meta"]["natural_end"])
        t_lim = geo.parse_iso(pkg["meta"]["t_limit"])
        # 분산을 위한 시간 폭은 시작 쪽에서 확보한다. 사용자가 정한 종료 시각을 늦추지 않는다.
        end = min(t_nat + timedelta(minutes=35), t_lim)
        win = (min(t_nat - timedelta(minutes=10), end - timedelta(minutes=15)), end)
        buyers = synth_buyers(area, per_pkg, pool_seed, win)
        ps = int((user or {}).get("party_size") or 1)
        me_ids = [f"me-{j + 1}" for j in range(max(1, min(ps, 6)))]
        home = (user or {}).get("home")
        guard = bool(pkg["meta"].get("guard", True))
        my_win = win
        if guard:
            # 막차 가드레일: 요청자는 동승 확정 전이라 어느 골목에서 끝나도 leave_by 를 넘지 않게
            lbs = [homeplan.last_ride(area, by_key[k], home, t0) for k in keys if by_key[k].get("role") == "poi"]
            lbs = [x["leave_by"] for x in lbs if x]
            if lbs:
                cap_t = min(lbs)
                my_win = (min(win[0], cap_t - timedelta(minutes=10)), min(win[1], cap_t))
        if home:
            g = (user or {}).get("gender") or "U"
            for j, mid in enumerate(me_ids):
                buyers.append({"id": mid, "gender": g, "home": {"lat": home["lat"], "lng": home["lng"]},
                               "end_window": [geo.iso(my_win[0]), geo.iso(my_win[1])], "area": area,
                               "party_id": "me"})
        extra_g, extra_p = [], {}
        if not home:
            extra_g = [{"group_id": "ME", "members": me_ids, "end_alley": None,
                        "end_time": geo.iso(min(t_nat, my_win[1])), "size": len(me_ids), "matched": False}]
            extra_p = {"me": me_ids}
        D = _dispatch(pkg, buyers, win, extra_groups=extra_g, extra_parties=extra_p,
                      max_size=6 if ps >= 4 else 4)
        res, groups, naive, peaks, cap, per_slot, parties = (D["res"], D["groups"], D["naive"], D["peaks"], D["cap"],
                                                             D["per_slot"], D["parties"])
        n_all = sum(len(v) for v in parties.values())
        mine = res["by_buyer"].get(me_ids[0]) or next(iter(res["by_buyer"].values()))
        my_group = next((g for g in groups if g["group_id"] == mine["group_id"]), None)
        confirmed_g = bool(my_group and my_group.get("matched")
                           and (my_group.get("min_party_saving") or 0) >= grouping.MIN_SAVING - 0.005)
        if not SHARE_RIDES:
            confirmed_g = False   # 동승을 끈 동안은 그룹 출발 회차에 묶지 않고 막차 가드레일로 맞춘다
        if guard and not confirmed_g:
            # 동승이 확정되지 않은 일행은 그룹 출발 회차에 묶이지 않는다 → 막차 가드레일 안에서 끝나게 다시 맞춘다
            mine = _fit_last_train(mine, D, area, home, t0, res["letters"], t_lim)
        if not _slot_ok(mine, D, t_lim, ledger, ps):
            # 회차를 놓치거나 변경된 순서가 불가능하면 검증된 원래 일정으로 복귀하고 동승을 해제한다.
            times = [(k, geo.parse_iso(by_key[k]["arrive"]), geo.parse_iso(by_key[k]["depart"])) for k in keys]
            mine = dict(mine, seq=keys, times=times, start_offset_min=0, end_key=keys[-1],
                        end_time=geo.iso(times[-1][2]), slot="→".join(res["letters"][k] for k in keys),
                        group_id="ME", late_min=0)
            for mid in me_ids:
                res["by_buyer"][mid] = mine
            confirmed_g, my_group = False, None
            if home:
                last = by_key[keys[-1]]
                members = [b for b in buyers if b["id"] in me_ids]
                unit = grouping._Unit(members, last, my_win)
                cand = {"code": last.get("alley_code"), "name": last.get("alley_name") or last["name"]}
                my_group = grouping._finish([unit], geo.latlng(last), times[-1][2], cand, *my_win)
                my_group["group_id"] = "ME"
        # ---- 요청자 슬롯으로 시간표 재구성
        new_stops = [dict(start)]
        if pkg["mode"] == "event":
            new_stops[0]["depart"] = geo.iso(t0 + timedelta(minutes=mine["start_offset_min"]))
        else:
            new_stops[0]["depart"] = geo.iso(t0 + timedelta(minutes=mine["start_offset_min"]))
            new_stops[0]["dwell_min"] = round(geo.minutes_between(geo.parse_iso(start["arrive"]),
                                                                  geo.parse_iso(new_stops[0]["depart"])), 1)
        for (k, arr, dep) in mine["times"]:
            s = dict(by_key[k])
            s.setdefault("base_dwell", s.get("dwell_min"))
            s["arrive"], s["depart"] = geo.iso(arr), geo.iso(dep)
            s["dwell_min"] = round(geo.minutes_between(arr, dep), 1)
            if s.get("cong_code"):
                try:
                    f = congestion.forecast(s["cong_code"], s["arrive"], data.events(area))
                    s["congestion"] = {"level": f["level"], "index": f["index"]}
                except (KeyError, ValueError):
                    pass
            new_stops.append(s)
        legs = []
        hint = _live_hint((pkg.get("meta") or {}).get("t0"))     # 동선이 곧 시작하면 따릉이 실시간 대수를 본다
        for i, (a, b) in enumerate(zip(new_stops, new_stops[1:])):
            legs.append({"from": i + 1, "to": i + 2, **(leg_between(area, a, b, hint) if hint else leg_between(area, a, b))})
        # ---- 귀가: 동승(확정) → 택시, 아니면 막차 가드레일 안의 지하철, 막차 이후면 대안표
        last = new_stops[-1]
        ride = None
        depart_t = geo.parse_iso(last["depart"])
        ev_ = data.event(pkg["meta"]["event_id"]) if pkg["mode"] == "event" and pkg["meta"].get("event_id") else None
        qwin = homeplan.forecast_queue_window(area, ev_) if ev_ else None
        lr = homeplan.last_ride(area, last, home, depart_t, depart=depart_t, avoid=qwin)
        needs_gender = False   # 동승을 뺐다(12-19): 성별을 묻지 않는다
        my_group = None if not SHARE_RIDES else my_group   # 동승 택시 묶기 끔: 귀가는 지하철·단독 택시·N버스만
        if home and my_group:
            dist = geo.taxi_km(last, (home["lat"], home["lng"]))
            mins = geo.taxi_minutes(dist) * max(1.0, my_group.get("detour_ratio") or 1.0)
            ride = {"group_id": my_group["group_id"], "group_size": my_group["size"], "vehicle": my_group["vehicle"],
                    "depart": my_group["end_time"], "fare_solo": my_group["fare_solo_each"].get(me_ids[0]),
                    "fare_each": my_group["fare_share_each"].get(me_ids[0]),
                    "end_alley": my_group.get("end_alley_name"), "end_alley_code": my_group.get("end_alley"),
                    "matched": bool(my_group.get("matched")), "detour_ratio": my_group.get("detour_ratio"),
                    "distance_km": round(dist, 1), "minutes": round(mins, 1),
                    "direction": _dir_ko(geo.bearing_deg(last, (home["lat"], home["lng"]))),
                    "gender_rule": "같은 성별 중형" if my_group["vehicle"] == "중형" else "혼성·대형(6인승)",
                    "fare_assumption": my_group["vehicle"] == "대형",
                    "fare_meter_total": my_group.get("fare_total"), "fare_charged_total": my_group.get("fare_charged"),
                    "driver_premium": my_group.get("driver_premium"), "needs_gender": needs_gender}
            fs, fe = ride["fare_solo"] or 0, ride["fare_each"] or 0
            ride["saving_rate"] = round(1 - fe / fs, 3) if fs else 0.0
            ride.update(ride_probability(area, home, (user or {}).get("gender"), ps, per_pkg,
                                         geo.minutes_between(win[0], win[1])))
        else:
            ride = {"group_size": 0, "vehicle": None, "depart": last["depart"], "fare_solo": None, "fare_each": None,
                    "needs_gender": needs_gender, "end_alley": last.get("alley_name") or last.get("name"),
                    "matched": False, "available": False,
                    "note": None,
                    "last_train": ({"station": lr["station"], "time": geo.hhmm(lr["last_train"]),
                                    "walk_min": lr["walk_min"], "lines": lr["lines"]} if lr else None)}
        confirmed = bool(ride.get("matched") and (ride.get("saving_rate") or 0) >= grouping.MIN_SAVING - 0.005)
        subway_ok = bool(lr and depart_t <= lr["leave_by"])
        lrj = homeplan.as_json(lr)
        if confirmed:
            mode = "taxi_share"
            fb = ({"mode": "subway", **lrj} if subway_ok else
                  {"mode": "night_bus_or_taxi", "note": "N버스(2,500원) 또는 단독 택시", "taxi_solo_won": ride["fare_solo"]})
        elif subway_ok:
            mode, fb = "subway", None
        else:
            mode = "taxi_solo" if home else "night_bus"
            fb = None
        if lr and (lr.get("avoided") or lr.get("queue_wait_min") or lr.get("queue")) and lrj:
            lrj["queue_avoid"] = {"venue_station": (qwin or {}).get("station"),
                                  "queue_until": geo.iso(qwin["end"]) if qwin else None,
                                  "avoided": lr.get("avoided"), "wait_min": lr.get("queue_wait_min"),
                                  "station_depart": geo.iso(lr["depart"]) if lr.get("depart") else None,
                                  "unavoidable": bool(lr.get("queue"))}
        home_plan = {"mode": mode, "station": lrj["station"] if lrj else None,
                     "last_train": lrj["last_train"] if lrj else None, "leave_by": lrj["leave_by"] if lrj else None,
                     "schedule": lrj["schedule"] if lrj else None, "direction": lrj["direction"] if lrj else None,
                     "schedule_day": lrj["schedule_day"] if lrj else None,
                     "walk_min": lrj["walk_min"] if lrj else None, "depart": ride["depart"] if confirmed else last["depart"],
                     "fallback": fb, "detail": lrj}
        after_last = mode in ("taxi_solo", "night_bus")
        if after_last:
            now_lr = homeplan.last_ride(area, start, home, t0)
            home_plan["alternatives"] = ([{"mode": "subway_now", "desc": f"바로 귀가: {now_lr['station']}역 막차 "
                                           f"{geo.hhmm(now_lr['last_train'])}", "leave_by": geo.iso(now_lr["leave_by"])}]
                                         if now_lr and now_lr["leave_by"] >= t0 else []) + [
                {"mode": "night_bus", "desc": "N버스(심야버스) 2,500원, 노선별 10~40분 간격 — 노선은 정류장에서 확인"},
                {"mode": "taxi_solo", "desc": "단독 택시", "fare_won": ride.get("fare_solo")},
                {"mode": "large_taxi", "desc": "아는 일행 4명 이상이면 대형택시"}]
        if mode == "subway" and ride.get("fare_solo"):
            ride["taxi_solo_won"] = ride["fare_solo"]
            ride["taxi_share_won"] = ride["fare_each"]
            ride["fare_solo"] = None
            ride["fare_each"] = None
        ride["home_plan"] = home_plan
        pkg["home_plan"] = home_plan
        pkg["after_last_train"] = after_last
        # 귀가 구간(집 정류장)
        if home:
            hname = (user or {}).get("home_name") or ("Home" if pkg["meta"]["lang"] == "en" else "집")
            if mode == "subway":
                st_pt = (lr["lat"], lr["lng"])
                ride_km = geo.dist_km(st_pt, (home["lat"], home["lng"])) * geo.ROUTE_FACTOR
                mins = lr["walk_min"] + ride_km / 30.0 * 60.0 + 10.0
                line = [[last["lat"], last["lng"]], [st_pt[0], st_pt[1]], [home["lat"], home["lng"]]]
                leg = {"mode": "subway", "minutes": round(mins, 1), "distance_km": round(ride_km, 1), "line": line,
                       "station": lr["station"], "walk_min": lr["walk_min"], "last_train": lrj["last_train"]}
                t_home = depart_t + timedelta(minutes=mins)
            else:
                dist = geo.taxi_km(last, (home["lat"], home["lng"]))
                mins = (ride.get("minutes") or geo.taxi_minutes(dist))
                leg = {"mode": "taxi_share" if mode == "taxi_share" else "taxi", "minutes": round(mins, 1),
                       "distance_km": round(dist, 1), "line": [[last["lat"], last["lng"]], [home["lat"], home["lng"]]]}
                t_home = geo.parse_iso(home_plan["depart"]) + timedelta(minutes=mins)
            new_stops.append({"order": len(new_stops) + 1, "kind": "home", "role": "home", "ref": "home", "name": hname,
                              "lat": home["lat"], "lng": home["lng"], "arrive": geo.iso(t_home),
                              "depart": geo.iso(t_home), "congestion": None, "item": None})
            legs.append({"from": len(new_stops) - 1, "to": len(new_stops), **leg})
        for i, s in enumerate(new_stops):
            s["order"] = i + 1
        pkg["stops"] = new_stops
        pkg["legs"] = legs
        pkg["ride_home"] = ride
        # ---- 분산 설명
        letters = res["letters"]
        busiest = max(peaks.items(), key=lambda kv: kv[1]["ratio"]) if peaks else None
        naive_max = max(naive.values()) if naive else 0
        after_max = max((v["peak"] for v in peaks.values()), default=0)
        slot_names = " → ".join(by_key[k].get("name_ko") or by_key[k]["name"] for k in mine["seq"] if k not in prefix)
        g_size = my_group["size"] if my_group else len(me_ids)
        end_name = (my_group or {}).get("end_alley_name") or by_key[mine["end_key"]].get("alley_name") or \
            by_key[mine["end_key"]].get("name_ko")
        head = (f"같은 귀가 그룹({mine['group_id']}, {g_size}명)은 {geo.hhmm(geo.parse_iso(mine['end_time']))} "
                f"{end_name}에서 만나 함께 출발합니다." if confirmed_g else
                f"귀가 동승이 아직 정해지지 않아 {geo.hhmm(geo.parse_iso(mine['end_time']))} {end_name}에서 마무리하고 "
                + ("막차로 귀가해요." if (pkg.get("home_plan") or {}).get("mode") == "subway" else "귀가 대안을 안내해요."))
        why = (head + f" 앞 거점은 {mine['slot']} 순서"
               + (f", {'행사 종료 ' if pkg['mode'] == 'event' else ''}{mine['start_offset_min']}분 늦게 출발"
                  if mine["start_offset_min"] else "") + "로 배정했어요. "
               + (f"구매자 {n_all}명의 가게별 15분 최대 인원 {naive_max}명 → {after_max}명"
                  if after_max < naive_max else f"구매자 {n_all}명의 가게별 15분 최대 인원 {after_max}명")
               + ((f" (정원 {busiest[1]['cap']}명 이내)" if after_max <= busiest[1]["cap"] else
                   f" (정원 {busiest[1]['cap']}명을 넘는 구간은 대기 안내 또는 다음 회차 추천)") if busiest else "") + ".")
        why_en = (f"Your ride-home group ({g_size}) meets at {textutil.to_english(_short(end_name or ''))} at "
                  f"{geo.hhmm(geo.parse_iso(mine['end_time']))}; you take order {mine['slot']}"
                  + (f" and leave {mine['start_offset_min']} min later" if mine["start_offset_min"] else "")
                  + (f", cutting the per-stop peak {naive_max} → {after_max}." if after_max < naive_max
                     else f" (per-stop peak {after_max})."))
        slot_table: dict = {}
        for bid, a in res["by_buyer"].items():
            kk = (a["slot"], a["start_offset_min"])
            slot_table[kk] = slot_table.get(kk, 0) + 1
        gs = grouping.summary([g for g in groups if g.get("group_id") != "ME" and "fare_solo_each" in g])
        pkg["dispersion"] = {
            "slot": mine["slot"], "start_offset_min": mine["start_offset_min"], "why": why, "why_en": why_en,
            "slot_names": slot_names, "group_id": mine["group_id"], "end_alley": end_name,
            "end_time": mine["end_time"], "letters": {letters[k]: by_key[k].get("name_ko") for k in letters},
            "plan": {"n_buyers": n_all, "n_groups": len(groups), "match_rate": gs["match_rate"],
                     "slots": [{"slot": s_, "start_offset_min": o, "buyers": n}
                               for (s_, o), n in sorted(slot_table.items())],
                     "peak_before": naive_max, "peak_after": after_max,
                     "capacity": {letters.get(k, k): cap[k] for k in keys},
                     "end_times": sorted({g["end_time"][11:16] for g in groups}),
                     "stagger_min": grouping.STAGGER_MIN, "per_slot": per_slot},
        }
        out.append(_with_pigouvian(_finalize(pkg)))   # O4 역혼잡통행료 분산 보상(별도 항목, NCHALO_PIGOUVIAN)
    return out


class _CtxLite:
    def __init__(self, area):
        self.area = area
