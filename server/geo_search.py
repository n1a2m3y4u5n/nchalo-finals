"""전국 장소·주소 검색 (#375): GET /api/geo/search?q= → [{name, addr, lat, lng}].

- 카카오 로컬 키워드 검색(최대 8건)을 먼저 부르고, 결과가 없으면 주소 검색을 부른다. 전국이 대상이다.
- 키는 KAKAO_REST_API_KEY 환경변수에서만 읽고 로그·응답·예외 문구에 남기지 않는다.
- 검색어는 앞뒤 공백을 지우고 40자까지만 쓴다. 한 번의 HTTP 호출 제한 시간은 3초.
- 결과는 메모리에 10분(실패는 1분) 둔다. 키가 없거나 호출이 실패하면 빈 목록을 돌려준다(화면은 '찾지 못함'으로 보인다).
- 대한민국 범위(제주·울릉 포함) 밖 좌표는 뺀다. 테스트는 `_http_get` 을 바꿔 끼운다.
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
SIZE = 8
TIMEOUT_S = 3.0
CACHE_TTL_S = 600
FAIL_TTL_S = 60
CACHE_MAX = 500
KOREA_BOX = (33.0, 38.7, 124.5, 131.0)   # 제주(마라도 33.1)·울릉·독도(131.9 는 제외: 동선 대상 아님)

_lock = threading.Lock()
_cache: dict[str, tuple[float, list[dict]]] = {}


def _api_key() -> str:
    return (os.environ.get("KAKAO_REST_API_KEY") or "").strip()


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


def _call(url: str, q: str, key: str, address: bool) -> list[dict]:
    doc = _http_get(url, {"query": q, "size": SIZE}, key, TIMEOUT_S)
    out, seen = [], set()
    for d in (doc or {}).get("documents") or []:
        r = _row(d, address) if isinstance(d, dict) else None
        if r and (r["name"], r["addr"]) not in seen:
            seen.add((r["name"], r["addr"]))
            out.append(r)
    return out


def search(q: str | None, key: str | None = None) -> list[dict]:
    """검색어 → 장소 목록(최대 8). 실패·키 없음·빈 검색어는 []."""
    q = normalize(q)
    if len(q) < MIN_Q:
        return []
    now = time.monotonic()
    with _lock:
        hit = _cache.get(q)
        if hit and hit[0] > now:
            return hit[1]
    key = key if key is not None else _api_key()
    if not key:
        return []
    failed = False
    try:
        rows = _call(KEYWORD_URL, q, key, address=False)
        if not rows:
            rows = _call(ADDRESS_URL, q, key, address=True)
    except Exception as e:  # noqa: BLE001 - 바깥 API 실패는 빈 결과로
        log.warning("geo_search: 카카오 검색 실패 (%s)", type(e).__name__)
        rows, failed = [], True
    with _lock:
        if len(_cache) >= CACHE_MAX:
            _cache.clear()
        _cache[q] = (time.monotonic() + (FAIL_TTL_S if failed else CACHE_TTL_S), rows)
    return rows
