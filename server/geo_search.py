"""전국 장소·주소 검색 (#375): GET /api/geo/search?q= → [{name, addr, lat, lng}].

- 카카오 로컬 키워드 검색(15건을 받아 이름이 맞는 곳을 앞세워 8건)을 먼저 부르고, 결과가 없으면 주소 검색을 부른다. 전국이 대상이다.
- 키는 KAKAO_REST_API_KEY 환경변수에서만 읽고 로그·응답·예외 문구에 남기지 않는다.
- 검색어는 앞뒤 공백을 지우고 40자까지만 쓴다. 한 번의 HTTP 호출 제한 시간은 3초.
- 결과는 메모리에 10분(실패는 1분) 둔다. 키가 없거나 호출이 실패하면 빈 목록을 돌려준다(화면은 '찾지 못함'으로 보인다).
- 대한민국 범위(제주·울릉 포함) 밖 좌표는 뺀다. 테스트는 `_http_get` 을 바꿔 끼운다.
- near=(lat, lng, radius_m) 를 주면 그 반경 안에서 가까운 순으로 찾는다(카카오 x·y·radius·sort=distance, #717: 집 가는 길 픽업 매장).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request

log = logging.getLogger("nchalo.server")

KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
MAX_Q = 40
MIN_Q = 1
SIZE = 8                      # 돌려주는 건수
FETCH = 15                    # 카카오에서 받는 건수(이름 순위를 매긴 뒤 SIZE 건만)
TIMEOUT_S = 3.0
CACHE_TTL_S = 600
FAIL_TTL_S = 60
CACHE_MAX = 500
KOREA_BOX = (33.0, 38.7, 124.5, 131.0)   # 제주(마라도 33.1)·울릉·독도(131.9 는 제외: 동선 대상 아님)

_lock = threading.Lock()
_cache: dict[str, tuple[float, list[dict]]] = {}


def _api_key() -> str:
    return (os.environ.get("KAKAO_REST_API_KEY") or "").strip()


def available() -> bool:
    """전국 검색을 쓸 수 있나(키가 있나). 없으면 화면이 '결과 없음' 대신 '지금은 전국 검색을 쓸 수 없음'을 알린다(#N06)."""
    return bool(_api_key())


def _http_get(url: str, params: dict, key: str, timeout: float) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"Authorization": f"KakaoAK {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 https 주소
        return json.loads(resp.read().decode("utf-8"))


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def normalize(q: str | None) -> str:
    return " ".join(str(q or "").split())[:MAX_Q]


def _row(doc: dict, address: bool) -> dict | None:
    try:
        lat, lng = float(doc["y"]), float(doc["x"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (KOREA_BOX[0] <= lat <= KOREA_BOX[1] and KOREA_BOX[2] <= lng <= KOREA_BOX[3]):
        return None
    if address:
        road = doc.get("road_address") if isinstance(doc.get("road_address"), dict) else {}
        addr = str(road.get("address_name") or doc.get("address_name") or "").strip()
        name = str(road.get("building_name") or "").strip() or addr
    else:
        name = str(doc.get("place_name") or "").strip()
        addr = str(doc.get("road_address_name") or doc.get("address_name") or "").strip()
    if not name:
        return None
    return {"name": name[:60], "addr": addr[:80], "lat": round(lat, 6), "lng": round(lng, 6)}


def _call(url: str, q: str, key: str, address: bool, near: tuple[float, float, int] | None = None) -> list[dict]:
    params = {"query": q, "size": FETCH}
    if near:
        params.update({"y": near[0], "x": near[1], "radius": near[2], "sort": "distance"})
    doc = _http_get(url, params, key, TIMEOUT_S)
    out, seen = [], set()
    for d in (doc or {}).get("documents") or []:
        r = _row(d, address) if isinstance(d, dict) else None
        if r and (r["name"], r["addr"]) not in seen:
            seen.add((r["name"], r["addr"]))
            out.append(r)
    if near:
        return out[:SIZE]   # 반경 검색은 카카오가 준 가까운 순 그대로
    k = q.replace(" ", "")
    rank = lambda r: (0 if r["name"].replace(" ", "") in (k, k + "역") else 1 if r["name"].replace(" ", "").startswith(k) else 2)
    return sorted(out, key=rank)[:SIZE]   # 이름이 검색어와 같거나 검색어로 시작하는 곳 먼저("서면" → 서면역, 순천 서면 휴양림보다)


def search(q: str | None, key: str | None = None, near: tuple[float, float, int] | None = None) -> list[dict]:
    """검색어 → 장소 목록(최대 8). near=(lat, lng, 반경 m) 이면 그 안에서 가까운 순. 실패·키 없음·빈 검색어는 []."""
    q = normalize(q)
    if len(q) < MIN_Q:
        return []
    if near:
        lat, lng, rad = float(near[0]), float(near[1]), int(near[2])
        if not (KOREA_BOX[0] <= lat <= KOREA_BOX[1] and KOREA_BOX[2] <= lng <= KOREA_BOX[3]):
            return []
        near = (round(lat, 4), round(lng, 4), max(50, min(20000, rad)))
    ck = f"{q}|{near[0]},{near[1]},{near[2]}" if near else q
    now = time.monotonic()
    with _lock:
        hit = _cache.get(ck)
        if hit and hit[0] > now:
            return hit[1]
    key = key if key is not None else _api_key()
    if not key:
        return []
    failed = False
    try:
        if near:
            rows = _call(KEYWORD_URL, q, key, address=False, near=near)
            with _lock:
                if len(_cache) >= CACHE_MAX:
                    _cache.clear()
                _cache[ck] = (time.monotonic() + CACHE_TTL_S, rows)
            return rows
        rows = _call(KEYWORD_URL, q, key, address=False)
        k = q.replace(" ", "")
        if rows and not any(r["name"].replace(" ", "").startswith(k) for r in rows) and not k.endswith("역") and len(k) <= 6:
            # "서면"처럼 같은 이름의 면·동이 많은 지명: 역 이름으로 한 번 더 찾아 앞에 둔다(부산 서면역)
            st = [r for r in _call(KEYWORD_URL, q + "역", key, address=False) if r["name"].replace(" ", "").startswith(k)]
            seen = {(r["name"], r["addr"]) for r in st}
            rows = (st + [r for r in rows if (r["name"], r["addr"]) not in seen])[:SIZE]
        if not rows:
            rows = _call(ADDRESS_URL, q, key, address=True)
    except Exception as e:  # noqa: BLE001 - 바깥 API 실패는 빈 결과로
        log.warning("geo_search: 카카오 검색 실패 (%s)", type(e).__name__)
        rows, failed = [], True
    with _lock:
        if len(_cache) >= CACHE_MAX:
            _cache.clear()
        _cache[ck] = (time.monotonic() + (FAIL_TTL_S if failed else CACHE_TTL_S), rows)
    return rows
