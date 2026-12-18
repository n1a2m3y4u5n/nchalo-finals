"""실제 가게 정보(real_place) 보강. 패키지 상세 응답에만 붙고, 예약·티켓·QR·가게 콘솔에는 가지 않는다.

예약과 거점 이름은 실제 상호를 쓴다(#225). 이 모듈은 이름 처리 뒤에, 인허가 데이터(data/pois.json,
OA-16094)에 있는 실제 상호를 "참고용 실제 가게"로만 알려 준다. 제휴한 가게가 아니다(affiliated: false).

- KAKAO_REST_API_KEY 환경변수가 있으면 카카오 로컬 키워드 검색으로 전화·주소·장소 링크를 덧붙인다.
  키는 환경변수에서만 읽고 로그·응답·예외 메시지에 남기지 않는다.
- 키가 없거나 호출이 실패하거나 믿을 만한 일치가 없으면 인허가 자료만(상호·업종·개업 연도) 쓴다(source: "license").
- 결과는 메모리 캐시에만 6시간 둔다. DB·파일에 저장하지 않는다.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

log = logging.getLogger("nchalo.server")

KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
RADIUS_M = 150
MIN_SIMILARITY = 0.6          # 이름 유사도 하한
TOTAL_TIMEOUT_S = 2.0         # 한 번의 패키지 응답에서 카카오 조회에 쓰는 전체 시간
CACHE_TTL_S = 6 * 3600
FAIL_TTL_S = 300              # 실패·시간 초과는 짧게만 기억(연타 방지)
POIS_PATH = Path(__file__).resolve().parent.parent / "data" / "pois.json"
ACTIVITIES_PATH = POIS_PATH.parent / "activities.json"

_KIND_KO = {"restaurant": "식당", "bar": "주점", "pub": "주점", "cafe": "카페", "dessert": "디저트 가게",
            "bakery": "빵집", "karaoke": "노래방", "game": "오락실", "culture": "문화 공간"}

_lock = threading.Lock()
_cache: dict[str, tuple[float, dict]] = {}
_pois: dict[str, dict] | None = None


def _api_key() -> str:
    return (os.environ.get("KAKAO_REST_API_KEY") or "").strip()


def _poi_index() -> dict[str, dict]:
    global _pois
    if _pois is None:
        try:
            with POIS_PATH.open(encoding="utf-8") as f:
                rows = json.load(f)
            _pois = {str(r["id"]): r for r in rows if isinstance(r, dict) and r.get("id")}
        except Exception:  # noqa: BLE001 - 자료가 없으면 보강만 건너뛴다
            _pois = {}
        try:                                 # 놀거리(#activities): 카카오 로컬에서 받은 실제 장소라 그대로 real_place 가 된다
            with ACTIVITIES_PATH.open(encoding="utf-8") as f:
                doc = json.load(f)
            for r in (doc.get("places") if isinstance(doc, dict) else doc) or []:
                if isinstance(r, dict) and r.get("id"):
                    _pois.setdefault(str(r["id"]), r)
        except Exception:  # noqa: BLE001
            pass
    return _pois


def _direct_place(poi: dict) -> dict | None:
    """카카오 로컬·서울 열린데이터에서 받은 장소(놀거리)는 다시 찾지 않고 받은 값을 쓴다."""
    if poi.get("source") not in ("kakao_local", "seoul_open_data:culturalEventInfo"):
        return None
    url = str(poi.get("place_url") or poi.get("source_url") or "")
    return {"name": poi.get("name"), "category": poi.get("biz") or None, "phone": poi.get("phone") or None,
            "address": poi.get("address") or None, "place_url": url if url.startswith(("https://", "http://")) else None,
            "opened_year": None, "source": "kakao" if poi.get("source") == "kakao_local" else "seoul_open_data",
            "affiliated": False}


def clear_cache() -> None:
    with _lock:
        _cache.clear()


# ---------------------------------------------------------------- 일치 판정
_STRIP = re.compile(r"[\s\(\)\[\]\-_./·,&']+")
_BRANCH = re.compile(r"(본점|직영점|[가-힣0-9]{1,6}점)$")


def _norm(s: str) -> str:
    return _STRIP.sub("", str(s or "")).lower()


def similarity(a: str, b: str) -> float:
    """상호 유사도 0~1. 공백·괄호를 없애고 비교하며, 한쪽이 다른 쪽을 품으면(2자 이상) 높게 친다."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    xs, ys = _BRANCH.sub("", x), _BRANCH.sub("", y)
    if len(xs) >= 2 and len(ys) >= 2 and xs == ys:
        return 0.95
    short, long_ = (x, y) if len(x) <= len(y) else (y, x)
    if len(short) >= 2 and short in long_:
        return max(0.7, len(short) / len(long_))
    return SequenceMatcher(None, x, y).ratio()


def best_match(docs: list[dict], name: str) -> dict | None:
    """카카오 결과 중 이름이 비슷하고(>= 0.6) 150m 안에 있는 것. 점수 = 유사도 - 거리 보정. 믿을 게 없으면 None."""
    best, best_score = None, 0.0
    for d in docs or []:
        if not isinstance(d, dict):
            continue
        try:
            dist = float(d.get("distance") or 0)
        except (TypeError, ValueError):
            dist = 0.0
        if dist > RADIUS_M:
            continue
        sim = similarity(name, d.get("place_name") or "")
        if sim < MIN_SIMILARITY:
            continue
        score = sim - dist / (RADIUS_M * 10)
        if score > best_score:
            best, best_score = d, score
    return best


# ---------------------------------------------------------------- 카카오 호출(테스트에서 바꿔 끼운다)
def _kakao_search(name: str, lat: float, lng: float, key: str, timeout: float) -> list[dict]:
    qs = urllib.parse.urlencode({"query": name, "x": lng, "y": lat, "radius": RADIUS_M, "sort": "distance", "size": 5})
    req = urllib.request.Request(f"{KAKAO_URL}?{qs}", headers={"Authorization": f"KakaoAK {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 https 주소
        data = json.loads(resp.read().decode("utf-8"))
    return [d for d in (data.get("documents") or []) if isinstance(d, dict)]


# ---------------------------------------------------------------- 조립
def _opened_year(poi: dict) -> int | None:
    m = re.match(r"^(\d{4})", str(poi.get("since") or ""))
    return int(m.group(1)) if m else None


def _license_place(poi: dict) -> dict:
    biz = str(poi.get("biz") or "").strip()
    return {"name": poi.get("name"), "category": biz or _KIND_KO.get(str(poi.get("kind") or "")) or None,
            "phone": None, "address": None, "place_url": None,
            "opened_year": _opened_year(poi), "source": "license", "affiliated": False}


def _kakao_place(doc: dict, poi: dict) -> dict:
    cat = str(doc.get("category_name") or "").split(">")
    cat = cat[-1].strip() if cat and cat[-1].strip() else (str(poi.get("biz") or "").strip() or None)
    url = str(doc.get("place_url") or "")
    return {"name": doc.get("place_name") or poi.get("name"), "category": cat,
            "phone": (doc.get("phone") or None),
            "address": (doc.get("road_address_name") or doc.get("address_name") or None),
            "place_url": url if url.startswith("https://") or url.startswith("http://") else None,
            "opened_year": _opened_year(poi), "source": "kakao", "affiliated": False}


def _lookup_one(ref: str, poi: dict, key: str, timeout: float) -> tuple[dict, float]:
    """(결과, 캐시 시간). 실패하면 인허가 자료로 대체하고 짧게만 캐시한다."""
    try:
        docs = _kakao_search(str(poi.get("name") or ""), float(poi["lat"]), float(poi["lng"]), key, timeout)
    except Exception as e:  # noqa: BLE001 - 키·주소가 새지 않게 예외 종류만 남긴다
        log.warning("places: 카카오 조회 실패 (%s)", type(e).__name__)
        return _license_place(poi), FAIL_TTL_S
    m = best_match(docs, str(poi.get("name") or ""))
    return (_kakao_place(m, poi) if m else _license_place(poi)), CACHE_TTL_S


def lookup_many(refs: list[str], total_timeout: float | None = None) -> dict[str, dict]:
    """ref → real_place. 인허가 자료에 없는 ref 는 빠진다. 카카오 조회는 동시에 돌리고 전체 시간 제한을 둔다."""
    idx = _poi_index()
    uniq = list(dict.fromkeys(r for r in refs if r in idx))
    out: dict[str, dict] = {r: d for r in uniq if (d := _direct_place(idx[r]))}
    uniq = [r for r in uniq if r not in out]
    key = _api_key()
    if not key:
        return {**out, **{r: _license_place(idx[r]) for r in uniq}}
    deadline = time.monotonic() + (TOTAL_TIMEOUT_S if total_timeout is None else total_timeout)
    now = time.monotonic()
    todo = []
    with _lock:
        for r in uniq:
            hit = _cache.get(r)
            if hit and hit[0] > now:
                out[r] = hit[1]
            else:
                todo.append(r)
    if todo:
        pool = ThreadPoolExecutor(max_workers=min(8, len(todo)))
        try:
            futs = {pool.submit(_lookup_one, r, idx[r], key, max(0.2, deadline - time.monotonic())): r for r in todo}
            done, _pending = wait(futs, timeout=max(0.0, deadline - time.monotonic()))
            for f, r in futs.items():
                if f in done and not f.exception():
                    val, ttl = f.result()
                    out[r] = val
                    with _lock:
                        _cache[r] = (time.monotonic() + ttl, val)
                else:
                    out[r] = _license_place(idx[r])
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return out


def attach_real_places(packages: Any) -> Any:
    """패키지 목록의 골목 정류장마다 real_place 를 붙인 사본. 원본(보관되는 plan)은 건드리지 않는다.
    인허가 자료에서 못 찾은 정류장은 필드 없이 그대로 둔다."""
    if not isinstance(packages, list):
        return packages
    refs = [str(s.get("ref")) for p in packages if isinstance(p, dict) for s in (p.get("stops") or [])
            if isinstance(s, dict) and s.get("kind") == "alley" and s.get("ref")]
    if not refs:
        return packages
    try:
        found = lookup_many(refs)
    except Exception as e:  # noqa: BLE001 - 보강은 부가 기능이라 실패해도 응답은 그대로
        log.warning("places: 보강 건너뜀 (%s)", type(e).__name__)
        return packages
    out = []
    for p in packages:
        if not isinstance(p, dict) or not p.get("stops"):
            out.append(p)
            continue
        stops = []
        for s in p["stops"]:
            rp = found.get(str(s.get("ref"))) if isinstance(s, dict) and s.get("kind") == "alley" else None
            # review_url: 카카오 장소 링크(있을 때만). 화면의 "카카오맵 리뷰 보기" 버튼용이고 리뷰 본문은 다루지 않는다
            stops.append({**s, "real_place": rp, **({"review_url": rp["place_url"]} if rp.get("place_url") else {})}
                         if rp else s)
        out.append({**p, "stops": stops})
    return out
