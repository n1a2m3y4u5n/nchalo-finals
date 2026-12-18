"""전국 어디서나 동선(기본 모드, #226 · 전국 확대 #375).

3개 핵심 지역(잠실·마포·여의도, bbox + 1km) 안이면 기존 흐름을 그대로 쓴다. 밖이면 임시 지역을 등록한다.
- 임시 지역 id: g_<위도×1000 5자리>_<경도×1000 6자리>(약 100m 격자), 중심 ±0.03°, data 모듈 메모리에 최대 32개.
- 후보 가게: 카카오 로컬 카테고리 검색(FD6 음식점 3쪽, CE7 카페 2쪽, 반경 1,500m)을 동시에 부르고 전체 3초 제한.
  결과는 0.005° 격자로 6시간 메모리 캐시(실패는 5분). 키(KAKAO_REST_API_KEY)는 환경변수에서만 읽고 남기지 않는다.
- 가게를 250m 격자로 묶어 '묶음 골목'(pseudo alley)을 만든다 → router._orienteer/_evaluate 가 그대로 돈다.
- 장소 이름은 카카오 실제 상호를 쓴다. 분산 배정·좌석 장부·골목 점수·러닝·행사는 쓰지 않는다(router._plan_basic).
테스트는 `_http_get` 을 바꿔 끼운다.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait

from . import data, geo

log = logging.getLogger("nchalo.engine")

CAT_URL = "https://dapi.kakao.com/v2/local/search/category.json"
KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
CORE_MARGIN_KM = 1.0
TEMP_HALF_DEG = 0.03
RADIUS_M = 1500
PAGES = {"FD6": 3, "CE7": 2}
TOTAL_TIMEOUT_S = 3.0
GRID_DEG = 0.005
CACHE_TTL_S = 6 * 3600
FAIL_TTL_S = 300
CELL_LAT = 0.00225            # 250m
CELL_LNG = 0.00283            # 250m (위도 37.5°)
SEOUL_BOX = (37.41, 37.72, 126.76, 127.19)
KOREA_BOX = (33.0, 38.7, 124.5, 131.0)   # 대한민국(제주·울릉 포함, #375)

_lock = threading.Lock()
_cache: dict = {}             # (grid) -> (expires, [poi])
_geo_cache: dict = {}         # query -> (expires, result|None)


class PlanUnavailable(ValueError):
    """기본 모드로 동선을 만들 수 없음. code: no_candidates | places_unavailable | outside_korea | bad_center."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _api_key() -> str:
    return (os.environ.get("KAKAO_REST_API_KEY") or "").strip()


def _http_get(url: str, params: dict, key: str, timeout: float) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"Authorization": f"KakaoAK {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 https 주소
        return json.loads(resp.read().decode("utf-8"))


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _geo_cache.clear()


# ---------------------------------------------------------------- 지역 판정
def core_area_of(lat: float, lng: float) -> str | None:
    """핵심 지역(bbox + 1km) 안이면 그 id. 여럿이면 중심이 가장 가까운 곳."""
    m_lat = CORE_MARGIN_KM / 111.0
    m_lng = CORE_MARGIN_KM / (111.0 * math.cos(math.radians(lat)))
    hits = []
    for a in data.areas():
        b = a.get("bbox")
        if b and b[0] - m_lat <= lat <= b[1] + m_lat and b[2] - m_lng <= lng <= b[3] + m_lng:
            hits.append((geo.dist_km((lat, lng), data.area_center(a["id"])), a["id"]))
    return min(hits)[1] if hits else None


def temp_id(lat: float, lng: float) -> str:
    return f"g_{int(round(lat * 1000)):05d}_{int(round(lng * 1000)):06d}"


def in_seoul(lat: float, lng: float) -> bool:
    return SEOUL_BOX[0] <= lat <= SEOUL_BOX[1] and SEOUL_BOX[2] <= lng <= SEOUL_BOX[3]


def in_korea(lat: float, lng: float) -> bool:
    """대한민국 대략 범위(제주·울릉 포함). 기본 모드 동선은 이 안이면 어디서나 만든다(#375)."""
    return KOREA_BOX[0] <= lat <= KOREA_BOX[1] and KOREA_BOX[2] <= lng <= KOREA_BOX[3]


# ---------------------------------------------------------------- 카카오 → 엔진 가게
_BAR = ("술집", "호프", "요리주점", "포장마차", "와인바", "칵테일바", "이자카야", "맥주", "바(BAR)", "오뎅바", "막걸리")
_DESSERT = ("디저트", "제과", "베이커리", "아이스크림", "떡", "도넛", "케이크", "간식", "빙수", "와플")


def kind_of(category_name: str, group: str = "") -> str:
    c = str(category_name or "")
    if any(w in c for w in _BAR):
        return "bar"
    if any(w in c for w in _DESSERT):
        return "dessert"
    if group == "CE7" or "카페" in c:
        return "cafe"
    return "restaurant"


def _dong(address: str) -> str | None:
    for tok in str(address or "").split():
        if re.fullmatch(r"[가-힣]+\d*[동가]", tok):
            return tok
    return None


def _poi(doc: dict, group: str) -> dict | None:
    try:
        lat, lng = float(doc["y"]), float(doc["x"])
    except (KeyError, TypeError, ValueError):
        return None
    if not doc.get("id") or not doc.get("place_name"):
        return None
    cat = str(doc.get("category_name") or "")
    url = str(doc.get("place_url") or "")
    return {"id": f"kakao:{doc['id']}", "name": str(doc["place_name"]), "lat": round(lat, 6), "lng": round(lng, 6),
            "kind": kind_of(cat, group), "biz": cat.split(">")[-1].strip() or None, "category_name": cat,
            "phone": doc.get("phone") or None, "address": doc.get("road_address_name") or doc.get("address_name") or None,
            "dong": _dong(doc.get("address_name") or ""),
            "place_url": url if url.startswith(("https://", "http://")) else None, "source": "kakao"}


def fetch_pois(lat: float, lng: float, key: str | None = None, total_timeout: float | None = None) -> list[dict]:
    """0.005° 격자 중심 반경 1.5km 음식점·카페. 캐시 6시간. 키가 없으면 PlanUnavailable(places_unavailable)."""
    g = (round(lat / GRID_DEG), round(lng / GRID_DEG))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(g)
        if hit and hit[0] > now:
            return hit[1]
    key = key if key is not None else _api_key()
    if not key:
        raise PlanUnavailable("places_unavailable", "이 동네 가게 정보를 불러올 수 없어요(가게 검색 키가 설정되지 않음).")
    glat, glng = g[0] * GRID_DEG, g[1] * GRID_DEG
    jobs = [(grp, page) for grp, n in PAGES.items() for page in range(1, n + 1)]
    deadline = time.monotonic() + (TOTAL_TIMEOUT_S if total_timeout is None else total_timeout)
    results: dict = {}
    failed = 0
    pool = ThreadPoolExecutor(max_workers=len(jobs))
    try:
        futs = {pool.submit(_http_get, CAT_URL, {"category_group_code": grp, "x": f"{glng:.6f}", "y": f"{glat:.6f}",
                                                 "radius": RADIUS_M, "page": page, "size": 15, "sort": "accuracy"},
                            key, max(0.3, deadline - time.monotonic())): (grp, page) for grp, page in jobs}
        done, _ = wait(futs, timeout=max(0.0, deadline - time.monotonic()))
        for f, job in futs.items():
            if f in done and not f.exception():
                results[job] = f.result() or {}
            else:
                failed += 1
                if f in done:
                    log.warning("anywhere: 카카오 조회 실패 (%s)", type(f.exception()).__name__)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    out, seen = [], set()
    for (grp, page) in sorted(results):
        for doc in results[(grp, page)].get("documents") or []:
            p = _poi(doc, grp) if isinstance(doc, dict) else None
            if p and p["id"] not in seen:
                seen.add(p["id"])
                out.append(p)
    if failed == len(jobs):
        with _lock:
            _cache[g] = (time.monotonic() + FAIL_TTL_S, [])
        raise PlanUnavailable("places_unavailable", "이 동네 가게 정보를 지금 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.")
    out.sort(key=lambda p: p["id"])
    with _lock:
        _cache[g] = (time.monotonic() + (CACHE_TTL_S if not failed else FAIL_TTL_S), out)
    return out


def geocode(query: str, key: str | None = None) -> dict | None:
    """장소 이름 → {"lat","lng","name"} (카카오 키워드 검색 1위). 못 찾으면 None."""
    q = str(query or "").strip()[:60]
    if not q:
        return None
    now = time.monotonic()
    with _lock:
        hit = _geo_cache.get(q)
        if hit and hit[0] > now:
            return hit[1]
    key = key if key is not None else _api_key()
    if not key:
        raise PlanUnavailable("places_unavailable", "장소 검색을 쓸 수 없어요(검색 키가 설정되지 않음). 지도에서 위치를 골라 주세요.")
    try:
        doc = _http_get(KEYWORD_URL, {"query": q, "size": 1}, key, 2.0)
    except Exception as e:  # noqa: BLE001
        log.warning("anywhere: 장소 검색 실패 (%s)", type(e).__name__)
        raise PlanUnavailable("places_unavailable", "장소 검색에 실패했어요. 잠시 뒤 다시 시도해 주세요.") from None
    docs = [d for d in (doc.get("documents") or []) if isinstance(d, dict)]
    out = None
    if docs:
        try:
            out = {"lat": float(docs[0]["y"]), "lng": float(docs[0]["x"]), "name": str(docs[0].get("place_name") or q)}
        except (KeyError, TypeError, ValueError):
            out = None
    with _lock:
        _geo_cache[q] = (time.monotonic() + CACHE_TTL_S, out)
    return out


# ---------------------------------------------------------------- 묶음 골목
def _dir_ko(dlat: float, dlng: float) -> str:
    if abs(dlat) < 0.0015 and abs(dlng) < 0.0019:
        return "가운데"
    b = math.degrees(math.atan2(dlng * math.cos(math.radians(37.5)), dlat)) % 360
    return ["북쪽", "북동쪽", "동쪽", "남동쪽", "남쪽", "남서쪽", "서쪽", "북서쪽"][int((b + 22.5) // 45) % 8]


def group_cells(area_id: str, center: tuple[float, float], pois: list[dict]) -> tuple[list[dict], list[dict]]:
    """가게를 250m 격자로 묶는다 → (묶음 골목, alley_code 가 붙은 가게)."""
    cells: dict = {}
    out_pois = []
    for p in pois:
        c = (math.floor(p["lat"] / CELL_LAT), math.floor(p["lng"] / CELL_LNG))
        code = f"{area_id}-c{c[0]}_{c[1]}"
        cells.setdefault(code, []).append(p)
        out_pois.append({**p, "alley_code": code})
    alleys = []
    for code, ps in sorted(cells.items()):
        lat = sum(p["lat"] for p in ps) / len(ps)
        lng = sum(p["lng"] for p in ps) / len(ps)
        dong = Counter(p.get("dong") for p in ps if p.get("dong")).most_common(1)
        name = f"{dong[0][0] if dong else '이 동네'} {_dir_ko(lat - center[0], lng - center[1])}"
        alleys.append({"code": code, "name": name, "lat": round(lat, 6), "lng": round(lng, 6), "area": area_id,
                       "type": "기본", "role": "dispersal", "potential": 50.0, "district": None,
                       "residential_ratio": None, "close_by": None, "n_shops": len(ps)})
    return alleys, out_pois


def ensure_temp_area(lat: float, lng: float, name: str | None = None, key: str | None = None) -> str:
    """임시 지역을 등록(이미 있고 가게 캐시가 살아 있으면 다시 쓴다)하고 id 를 돌려준다."""
    aid = temp_id(lat, lng)
    pois = fetch_pois(lat, lng, key=key)
    t = data.temp_area(aid)
    if t is not None and t.get("pois_src") is pois:
        return aid
    clat, clng = int(aid.split("_")[1]) / 1000.0, int(aid.split("_")[2]) / 1000.0
    alleys, rows = group_cells(aid, (clat, clng), pois)
    if not name:
        dong = Counter(p.get("dong") for p in pois if p.get("dong")).most_common(1)
        name = f"{dong[0][0]} 근처" if dong else "이 근처"
    h = TEMP_HALF_DEG
    row = {"id": aid, "name": name, "center": [clat, clng], "bbox": [clat - h, clat + h, clng - h, clng + h],
           "temp": True}
    data.register_temp_area(row, alleys, rows)
    try:                                       # 이 지역에서 걸을 길(OSM 보행망)을 백그라운드로 한 번 받아 둔다(#404)
        from . import localwalk
        localwalk.request_build(aid)
    except Exception:  # noqa: BLE001 - 보행망 예약 실패가 동선 계획을 막지 않는다
        pass
    t = data.temp_area(aid)
    if t is not None:
        t["pois_src"] = pois
    return aid


def resolve(req: dict) -> dict:
    """area="auto"(또는 area 없이 center/place_query) 요청을 실제 지역 id 로 바꾼 사본. 그 밖은 그대로.
    결과에 "center"({lat,lng,name}), "analysis_scope"("core"|"basic") 를 붙인다."""
    r = dict(req or {})
    if r.get("area") not in (None, "", "auto"):
        return r
    if r.get("area") is None and not r.get("center") and not r.get("place_query"):
        return r
    c = r.get("center") if isinstance(r.get("center"), dict) else None
    name = (c or {}).get("name")
    if (c is None or c.get("lat") is None) and r.get("place_query"):
        c = geocode(r["place_query"])
        if c is None:
            raise PlanUnavailable("bad_center", f"'{str(r['place_query'])[:30]}' 위치를 찾지 못했어요. 지도에서 골라 주세요.")
        name = name or c.get("name")
    if c is None or c.get("lat") is None or c.get("lng") is None:
        raise PlanUnavailable("bad_center", "area=auto 는 center{lat,lng} 또는 place_query 가 필요해요.")
    lat, lng = float(c["lat"]), float(c["lng"])
    core = core_area_of(lat, lng)
    if core:
        r.update(area=core, center={"lat": lat, "lng": lng, "name": name}, analysis_scope="core")
        return r
    if not in_korea(lat, lng):
        raise PlanUnavailable("outside_korea", "국내 위치만 동선을 만들 수 있어요.")
    aid = ensure_temp_area(lat, lng, name=name)
    r.update(area=aid, center={"lat": lat, "lng": lng, "name": name or data.area(aid)["name"]},
             analysis_scope="basic", mode="daily", event_id=None,
             source_event_id=r.get("source_event_id") or r.get("event_id"))   # 공연 동선이면 어느 공연에서 왔는지 남긴다(#309)
    return r
