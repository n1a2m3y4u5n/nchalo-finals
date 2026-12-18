"""N차로 FastAPI 서버 (SPEC §5).

`app/` 에서 실행한다:  python -m uvicorn server.main:app --port 8765
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import mimetypes
import os
import re
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:  # 다른 작업 디렉터리에서 실행해도 `import engine` 이 되게
    sys.path.insert(0, str(APP_DIR))

from fastapi import FastAPI, Query, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.responses import HTMLResponse  # noqa: E402

from . import __version__  # noqa: E402
from .clock import app_now  # noqa: E402  (앱 공용 시계)
from .datastore import DataStore  # noqa: E402
from .engine_bridge import EngineBridge  # noqa: E402
from .errors import ApiError, EngineUnavailable, install_handlers  # noqa: E402
from .guards import GuardMiddleware, HeadersMiddleware, RateLimitConfig, TokenBucketLimiter  # noqa: E402
from .security import CORS_LOCAL_RE, CORS_ORIGINS as SEC_CORS_ORIGINS, SecurityState  # noqa: E402  (#667)
from .ai import register_ai_routes  # noqa: E402  (O8, SPEC-v2)
from . import anyvenue  # noqa: E402  (#309 서울 어디서나 공연 동선)
from . import taste as taste_mod  # noqa: E402  (취향 설문 #471)
from . import geo_search  # noqa: E402  (#375 전국 장소 검색)
from .external import ServerDeps, register_external_routes  # noqa: E402  (O9, SPEC-v2)
from .dissolve import register_dissolve_routes  # noqa: E402  (콘솔 해산 시뮬레이션 #283)
from .history import register_history_routes  # noqa: E402  (수집 이력·예측 성적, collector/)
from .booking import DEMO_EVENT_BASE, demo_events, register_booking_routes, remember_plan, session_id, shift_demo_times, virtualize_names  # noqa: E402  (본선 예약 흐름)
from . import home_routes  # noqa: E402  (홈 인기 동선 미리 계산)
from . import multi_event  # noqa: E402  (행사 여러 개: 오늘 밤 목록·같은 밤 합산 #95)
from .places import attach_real_places  # noqa: E402  (실제 가게 참고 정보, 상세 응답 전용)
from .live_hooks import install as install_live_hooks  # noqa: E402  (#230)
from .demo_event import active_demos, plan_with_demo, prefer_demo_event  # noqa: E402  (시연 행사 규칙 #62·#83·#604)
from .preference import register_preference_routes  # noqa: E402  (취향 모델 연결, #127)
from .jsonutil import KoreanJSONResponse, ok  # noqa: E402
from .realtime import CODE_RE, RealtimeService  # noqa: E402
from .v2 import (TEMP_AREA_RE, add_people_scale, extra_models, install_walknet, merge_sources_v2,  # noqa: E402  (SPEC-v2 §3)
                 normalize_models, register_v2_routes, warm_walknet)
from .schemas import (KST, GroupsRequest, ParseRequest, PlanRequest,  # noqa: E402
                      SimulateRequest, normalize_iso)

# ES 모듈은 JavaScript MIME 이 아니면 브라우저가 거부한다. Windows 레지스트리 값에 기대지 않고 고정한다.
for _type, _ext in (("text/javascript", ".js"), ("text/javascript", ".mjs"), ("text/css", ".css"),
                    ("text/html", ".html"), ("application/json", ".json"), ("image/svg+xml", ".svg"),
                    ("image/webp", ".webp"), ("application/manifest+json", ".webmanifest"),
                    ("font/woff2", ".woff2")):
    mimetypes.add_type(_type, _ext)

log = logging.getLogger("nchalo.server")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False

VERSION = os.environ.get("APP_VERSION", __version__)
DEFAULT_AREAS = ("jamsil", "mapo", "yeouido")

MANDATORY_ATTRIBUTION = "출처: 서울 열린데이터광장"
KT_ATTRIBUTION = "출처: 서울특별시·KT, 서울시 통신데이터"
MAP_ATTRIBUTION = "지도: © OpenStreetMap contributors"
_KT_RE = re.compile(r"(?<![A-Za-z])KT(?![A-Za-z])")

CONGESTION_MESSAGES = {
    "여유": "사람이 몰려 있을 가능성이 낮고 붐빔은 거의 느껴지지 않을 것으로 예측돼요.",
    "보통": "사람이 몰려 있을 수 있지만 크게 붐비지는 않을 것으로 예측돼요.",
    "약간 붐빔": "사람들이 몰려 있을 수 있어요. 인구 밀도가 높게 느껴질 수 있어요(예측).",
    "붐빔": "사람들이 몰려 있을 가능성이 크고 붐빔이 느껴질 수 있어요(예측).",
}


# =========================================================================== 상태
class TTLCache:
    def __init__(self, max_items: int = 256):
        self.max_items = max_items
        self._d: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        hit = self._d.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        return None

    def put(self, key: Any, value: Any, ttl: float) -> None:
        with self._lock:
            if len(self._d) >= self.max_items:
                now = time.monotonic()
                for k in [k for k, (exp, _) in self._d.items() if exp <= now] or list(self._d)[: self.max_items // 4]:
                    self._d.pop(k, None)
            self._d[key] = (time.monotonic() + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class AppState:
    def __init__(self, engine: EngineBridge, store: DataStore, realtime: RealtimeService):
        self.engine = engine
        self.store = store
        self.realtime = realtime
        self.cache = TTLCache()
        self.alleys: list[dict] | None = None
        self.alleys_source: str | None = None
        self.alleys_lock = threading.Lock()
        self.walknet: dict | None = None         # install_walknet 결과(SPEC-v2 O7)
        self.walknet_graphs: dict | None = None  # warm_walknet 결과 {area: bool}


def _state(request: Request) -> AppState:
    return request.app.state.nchalo


# =========================================================================== 도우미
def area_ids(st: AppState) -> list[str]:
    areas = st.store.get("areas", None)
    if isinstance(areas, list) and areas:
        ids = [a.get("id") for a in areas if isinstance(a, dict) and a.get("id")]
        if ids:
            return ids
    return list(DEFAULT_AREAS)


def ensure_area(st: AppState, area: str | None) -> None:
    if area is None:
        return
    ids = area_ids(st)
    if area not in ids:
        raise ApiError(422, f"지원하지 않는 지역입니다: {area}", {"field": "area", "allowed": ids})


def area_center(st: AppState, area: str) -> dict | None:
    areas = st.store.get("areas", None) or []
    for a in areas:
        if isinstance(a, dict) and a.get("id") == area:
            c = a.get("center")
            if isinstance(c, (list, tuple)) and len(c) == 2:
                return {"lat": float(c[0]), "lng": float(c[1])}
            bbox = a.get("bbox")
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                return {"lat": (bbox[0] + bbox[1]) / 2, "lng": (bbox[2] + bbox[3]) / 2}
    return None


def filter_area(rows: Any, area: str | None) -> list:
    if not isinstance(rows, list):
        return []
    if area is None:
        return rows
    return [r for r in rows if isinstance(r, dict) and r.get("area") == area]


def _when_fields(start: str) -> dict:
    """요청 start 의 날짜 정보(#633): 화면이 날짜·시간표 이름·실시간 사용 여부를 한 곳에서 읽는다. 외부 호출 없음."""
    from engine import plan_when  # 계획 날짜 규칙(#633)
    try:
        w = plan_when.describe(start, app_now())
    except (TypeError, ValueError):
        return {}
    return {"date": w["date"], "day_kind": w["day_kind"], "schedule_day": w["schedule_day"], "is_future": w["is_future"],
            "live_ok": w["live_ok"]}


def parse_when(when: str | None) -> str:
    if when is None:
        return app_now().isoformat()
    try:
        return normalize_iso(when)
    except ValueError as e:
        raise ApiError(422, "시각 형식이 올바르지 않습니다.", {"field": "when", "reason": str(e)}) from None


def round_up_10min(t: dt.datetime) -> dt.datetime:
    t = t.replace(second=0, microsecond=0)
    add = (10 - t.minute % 10) % 10
    return t + dt.timedelta(minutes=add)


def place_index(st: AppState) -> dict[str, dict]:
    places = st.store.get("places", None)
    if not isinstance(places, list):
        return {}
    return {p["code"]: p for p in places if isinstance(p, dict) and p.get("code")}


def normalize_alley_scores(pre: Any, alleys: list[dict] | None) -> list[dict] | None:
    """data/scores/alley_scores.json 을 list[alley] 로 맞춘다(list, {"alleys": [...]}, {code: {...}} 지원)."""
    if isinstance(pre, list):
        return pre
    if isinstance(pre, dict):
        if isinstance(pre.get("alleys"), list):
            return pre["alleys"]
        if alleys and all(isinstance(v, dict) for v in pre.values()):
            return [{**a, **pre.get(str(a.get("code")), {})} for a in alleys]
    return None


def scored_alleys(st: AppState) -> tuple[list[dict], str]:
    if st.alleys is not None:
        return st.alleys, st.alleys_source or "?"
    with st.alleys_lock:
        if st.alleys is not None:
            return st.alleys, st.alleys_source or "?"
        pre = st.store.read_optional("scores/alley_scores.json")
        alleys = None
        if pre is not None:
            alleys = normalize_alley_scores(pre, st.store.get("alleys", None))
            source = "data/scores/alley_scores.json"
        if alleys is None and st.engine.has("alley_score", "scored_alleys"):
            # 엔진의 지역별 캐시 함수(score_alleys 를 지역 단위로 부름)가 있으면 router 와 같은 점수를 쓴다
            alleys = []
            for a in area_ids(st):
                for row in st.engine.call("alley_score", "scored_alleys", a) or []:
                    if isinstance(row, dict):
                        row = dict(row)
                        if not row.get("area"):
                            row["area"] = a
                    alleys.append(row)
            source = "engine.alley_score.score_alleys"
        if alleys is None:
            raw = st.store.get("alleys")
            places = st.store.get("places", [])
            alleys = st.engine.call("alley_score", "score_alleys", raw, places)
            source = "engine.alley_score.score_alleys"
        if not isinstance(alleys, list):
            raise ApiError(500, "골목 점수 형식이 올바르지 않습니다.", {"type": type(alleys).__name__})
        st.alleys, st.alleys_source = alleys, source
        log.info("골목 점수 %d건 준비 (%s)", len(alleys), source)
        return alleys, source


def warm_up(st: AppState) -> None:
    t0 = time.monotonic()
    try:
        scored_alleys(st)
    except ApiError as e:
        log.warning("시작 시 골목 점수 계산 실패: %s %s", e.error, e.extra)
    except Exception:
        log.exception("시작 시 골목 점수 계산 오류")
    for name in ("areas", "places", "events", "sources"):
        st.store.get(name, None)
    st.walknet_graphs = warm_walknet(st)  # O7 보행 네트워크 그래프 적재(설치는 lifespan 에서)
    log.info("워밍업 %.1f초, 엔진 상태: %s", time.monotonic() - t0, st.engine.status())


def has_kt(sources: Any) -> bool:
    try:
        return bool(_KT_RE.search(json.dumps(sources, ensure_ascii=False)))
    except (TypeError, ValueError):
        return False


def simulated_realtime(st: AppState, code: str) -> dict:
    """SEOUL_API_KEY 가 없거나 호출이 실패하면 engine.congestion 예측으로 같은 모양의 요약을 만든다."""
    now = app_now().isoformat()
    events = st.store.get("events", []) or []
    f = st.engine.call("congestion", "forecast", code, now, events)
    if not isinstance(f, dict):
        f = {}
    timeline: list[dict] = []
    if st.engine.has("congestion", "timeline"):
        try:
            tl = [r for r in (st.engine.call("congestion", "timeline", code, now, 12, events) or [])
                  if isinstance(r, dict)]
            if len(tl) > 13:  # 15분 간격 등 → 1시간 간격 12개(+1h~+12h)로 줄인다
                step = max(1, round((len(tl) - 1) / 12))
                tl = tl[step::step]
            elif len(tl) == 13:
                tl = tl[1:]
            for row in tl[:12]:
                if not isinstance(row, dict):
                    continue
                t = row.get("t") or row.get("time") or row.get("when") or row.get("at")
                timeline.append({"time": t, "level": row.get("level"), "index": row.get("index"),
                                 "people_est": row.get("people_est")})
        except ApiError as e:
            log.info("congestion.timeline 실패(%s): %s", code, e.extra)
    place = place_index(st).get(code, {})
    level = f.get("level")
    venue_events = [
        {"name": e.get("title"), "period": f"{e.get('start')}~{e.get('end')}", "place": e.get("venue_name"),
         "lat": place.get("lat"), "lng": place.get("lng"), "url": None, "thumbnail": None,
         "expected_attendance": e.get("expected_attendance"), "source": e.get("source", "sample")}
        for e in events if isinstance(e, dict) and e.get("venue_code") == code
    ]
    return {
        "code": code,
        "name": place.get("name"),
        "simulated": True,
        "source": "engine.congestion.forecast",
        "congestion": {"level": level, "message": f.get("message") or CONGESTION_MESSAGES.get(level, "예측값입니다."),
                       "time": now, "index": f.get("index"), "drivers": f.get("drivers", [])},
        "population": {"min": None, "max": None, "estimate": f.get("people_est")},
        "forecast": timeline,
        "transit": None,
        "road": None,
        "weather": None,
        "events": venue_events,
        "commerce": None,
        "attribution": "시뮬레이션 값(실측 아님) · N차로 혼잡 예측 모델",
    }


def console_scale_ref(st: AppState, codes: list[str], when: str, events: list) -> float | None:
    """콘솔 실시간 현황용 상대 지수(#550)의 기준 인원 = 같은 지역 거점들의 '그날 밤' 최대 예상 인원.
    엔진에 함수가 없거나 계산이 안 되면 None (그러면 기본 지수를 그대로 쓴다)."""
    try:
        ref = st.engine.call("congestion", "night_reference", codes, when, events)
    except EngineUnavailable:
        return None
    except Exception as e:
        log.info("congestion.night_reference 실패: %r", e)
        return None
    return float(ref) if isinstance(ref, (int, float)) and ref > 0 else None


def console_realtime(st: AppState, code: str, out: dict) -> dict:
    """simulated_realtime 결과(캐시 공유)를 건드리지 않고, 지수·단계를 상대 지수로 바꾼 사본."""
    now = app_now().isoformat()
    events = st.store.get("events", []) or []
    area = place_index(st).get(code, {}).get("area")
    codes = [c for c, p in place_index(st).items() if p.get("area") == area] or [code]
    ref = console_scale_ref(st, codes, now, events)
    cg = out.get("congestion")
    if not ref or not isinstance(cg, dict):
        return out
    pop = out.get("population") or {}
    est = pop.get("estimate")
    new = console_rescale(st, {"index": cg.get("index"), "people_est": est, "level": cg.get("level"),
                               "message": cg.get("message")}, ref)
    cg2 = {**cg, "index": new["index"], "level": new["level"], "message": new.get("message", cg.get("message")),
           "index_own": new.get("index_own"), "scale": new.get("scale"), "reference_people": new.get("reference_people")}
    fc2 = [console_rescale(st, r, ref) if isinstance(r, dict) else r for r in out.get("forecast") or []]
    return {**out, "congestion": cg2, "forecast": fc2}


def console_rescale(st: AppState, row: dict, ref: float) -> dict:
    try:
        return st.engine.call("congestion", "rescale", row, ref)
    except Exception as e:  # EngineUnavailable 포함: 기본 지수로
        log.info("congestion.rescale 실패: %r", e)
        return row


# =========================================================================== 앱
def web_build_id(web_dir: Path) -> str:
    """web/ 의 css·js·index.html 내용으로 짧은 빌드 id 를 만든다(#401). 내용이 같으면 재시작해도 같다."""
    import hashlib
    h = hashlib.sha1()
    for sub in ("css", "js"):
        base = web_dir / sub
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(web_dir).as_posix().encode())
                h.update(p.read_bytes())
    idx = web_dir / "index.html"
    if idx.is_file():
        h.update(idx.read_bytes())
    return h.hexdigest()[:10]


def create_app(engine: EngineBridge | None = None, data_dir: Path | None = None,
               fixtures_dir: Path | None = None, web_dir: Path | None = None,
               rate_limit: RateLimitConfig | None = None, realtime: RealtimeService | None = None,
               warm: bool = True, home_cache: bool | None = None) -> FastAPI:
    engine = engine or EngineBridge()
    data_dir = Path(data_dir) if data_dir else APP_DIR / "data"
    fixtures_dir = Path(fixtures_dir) if fixtures_dir else APP_DIR / "engine" / "fixtures"
    web_dir = Path(web_dir) if web_dir else APP_DIR / "web"
    st = AppState(engine, DataStore(engine, data_dir, fixtures_dir), realtime or RealtimeService())
    limiter = TokenBucketLimiter(rate_limit or RateLimitConfig.from_env())
    # 홈 "이 날 인기 동선" 미리 계산(home_routes). 시험 중에는 기본으로 끈다
    use_home_cache = home_routes.enabled_by_default() if home_cache is None else home_cache
    home_cache = home_routes.HomeRouteCache(data_dir / "home_routes_cache", app_now) if use_home_cache else None
    home_warmer: home_routes.HomeRouteWarmer | None = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("N차로 서버 %s 시작 (data=%s, web=%s, SEOUL_API_KEY=%s)", VERSION, data_dir,
                 web_dir if web_dir.is_dir() else "없음", "있음" if RealtimeService.env_key() else "없음")
        if warm:
            # O7: 요청을 받기 전에 router 의 도보 구간을 OSM 실제 경로 래퍼로 바꾼다(빠름)
            st.walknet = install_walknet(st)
            threading.Thread(target=warm_up, args=(st,), name="nchalo-warmup", daemon=True).start()
            if home_warmer is not None:
                home_warmer.start()
        yield
        if home_warmer is not None:
            home_warmer.stop()

    app = FastAPI(title="N차로 API", version=VERSION, lifespan=lifespan,
                  default_response_class=KoreanJSONResponse,
                  description="AI 야간 동선 패키지 N차로 시제품 API (SPEC §5)")
    app.state.nchalo = st
    app.state.limiter = limiter
    install_handlers(app)

    # 미들웨어: 나중에 추가한 것이 바깥쪽이다. CORS → GZip → 헤더 → 요청 제한/본문 제한 → 라우터
    security = SecurityState.from_env()  # 무거운 계산 동시 실행 상한·비상 잠금(#667)
    app.state.security = security
    app.add_middleware(GuardMiddleware, limiter=limiter, security=security)
    app.add_middleware(HeadersMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    extra_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=SEC_CORS_ORIGINS + extra_origins,  # nchalo.com + 로컬 개발만(#667)
        allow_origin_regex=CORS_LOCAL_RE,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        max_age=600,
    )

    # ---------------------------------------------------------------- GET
    @app.get("/api/health")
    async def health(request: Request, detail: bool = False):
        body: dict[str, Any] = {"ok": True, "version": VERSION,
                                "realtime": "live-key" if RealtimeService.env_key() else "sample-key(POI009)",
                                "alleys_ready": st.alleys is not None}
        if detail:
            body["engine"] = await run_in_threadpool(st.engine.status)
            body["walknet"] = {**(getattr(st, "walknet", None) or {"installed": False, "reason": "시작 전"}),
                               "warmed": getattr(st, "walknet_graphs", None)}
            body["guard"] = {"heavy": request.app.state.security.gate.describe(),
                             "lockdown": request.app.state.security.lockdown.active()}
        return ok(body)

    @app.get("/api/areas")
    def areas():
        return ok(st.store.get("areas"))

    @app.get("/api/config/map")
    def map_config():  # 카카오 지도 JS 키(도메인 제한 키라 브라우저에 줘도 된다). 없으면 null → 화면은 Leaflet 지도로 둔다
        return ok({"kakao_js_key": (os.environ.get("KAKAO_JS_KEY") or "").strip() or None},
                  headers={"Cache-Control": "no-store"})

    @app.get("/api/geo/search")
    def geo_search_api(q: str = Query("", max_length=200), lat: float | None = Query(None, ge=-90, le=90),
                       lng: float | None = Query(None, ge=-180, le=180), radius: int = Query(1000, ge=50, le=20000)):
        # 전국 장소·주소 검색(#375), 실패는 빈 목록. lat·lng 를 주면 반경(m) 안에서 가까운 순(#717)
        near = (lat, lng, radius) if lat is not None and lng is not None else None
        out = {"q": geo_search.normalize(q), "items": geo_search.search(q, near=near)}
        if not geo_search.available():
            out["unavailable"] = True   # 빈 결과와 '검색을 못 함'을 화면이 나눠 말하게(사용성 시험 N06)
        return ok(out)

    @app.get("/api/places")
    def places(area: str | None = Query(None, max_length=32), when: str | None = Query(None, max_length=40),
               scale: str | None = Query(None, pattern="^area_night$")):
        """scale=area_night 이면 콘솔 실시간 현황용 상대 지수: index = 예상 인원 ÷ 같은 지역 '그날 밤' 최대 예상 인원(#550).
        scale 이 없으면 기존 index(장소별 하루 최고=1)를 그대로 준다 — 소비자 화면은 이쪽."""
        ensure_area(st, area)
        t = parse_when(when)
        key = ("places", area, when, scale)
        hit = st.cache.get(key)
        if hit is not None:
            return ok(hit[0], headers=hit[1])
        rows = filter_area(st.store.get("places"), area)
        events = st.store.get("events", []) or []
        headers: dict[str, str] = {}
        try:
            fc = st.engine.func("congestion", "forecast")
        except EngineUnavailable:
            fc = None
            headers["X-Engine-Degraded"] = "congestion.forecast"
        out, failed = [], 0
        for p in rows:
            q = dict(p)
            q["congestion"] = None
            if fc is not None:
                try:
                    q["congestion"] = fc(p.get("code"), t, events)
                except Exception as e:  # 대상 지역 밖 장소 등은 예측이 없을 수 있다
                    failed += 1
                    if failed == 1:
                        log.info("congestion.forecast(%s) 실패: %r", p.get("code"), e)
            out.append(q)
        if failed:
            log.info("places: 혼잡 예측 실패 %d/%d건", failed, len(rows))
        if scale and fc is not None:
            ref = console_scale_ref(st, [q["code"] for q in out if q.get("congestion")], t, events)
            if ref:
                for q in out:
                    if q.get("congestion"):
                        q["congestion"] = console_rescale(st, q["congestion"], ref)
        st.cache.put(key, (out, headers), ttl=60 if when is None else 300)
        return ok(out, headers=headers)

    @app.get("/api/alleys")
    def alleys(area: str | None = Query(None, max_length=32)):
        ensure_area(st, area)
        rows, source = scored_alleys(st)
        return ok(filter_area(rows, area), headers={"X-Score-Source": source.replace("/", "-")})

    @app.get("/api/events")
    def events(area: str | None = Query(None, max_length=32), when: str | None = Query(None, pattern="^tonight$")):
        """행사 목록. when=tonight 이면 '내 공연' 고르기용: 오늘 밤(새벽 4시 기준) 끝나는 행사, 없으면 가장 가까운
        다음 밤의 행사(tonight_basis=nearest_upcoming). 시연 행사 먼저, 그다음 종료 시각·id 순(#95).
        area 가 없거나 all 이면 지역 구분 없이 전체(서울 전체 공연은 /api/external/events, #309)."""
        area = None if area == "all" else area
        ensure_area(st, area)
        if when == "tonight":
            return ok(multi_event.tonight(st, booking_store, area, app_now()))
        rows = filter_area(st.store.get("events"), area)
        demos = active_demos(booking_store, st.store.get("events") or [])  # 시연 행사가 있으면 맨 위에(#40), 지난 것은 빼고(#604)
        demos = [e for e in demos if not area or e.get("area") == area]
        return ok([{**e, "virtual": multi_event.is_virtual(e)} for e in demos + (rows if isinstance(rows, list) else [])])

    @app.get("/api/trash-hotspots")
    def trash_hotspots(area: str | None = Query(None, max_length=32)):
        ensure_area(st, area)
        targets = [area] if area else area_ids(st)
        key = ("trash", area)
        hit = st.cache.get(key)
        if hit is not None:
            return ok(hit)
        out: list[dict] = []
        for a in targets:
            rows = st.engine.call("trash", "trash_hotspots", a) or []
            for r in rows:
                if isinstance(r, dict):
                    r = dict(r)
                    r.setdefault("area", a)
                out.append(r)
        st.cache.put(key, out, ttl=300)
        return ok(out)

    @app.get("/api/realtime/{code}")
    async def realtime_city(code: str, scale: str | None = Query(None, pattern="^area_night$"),
                            source: str | None = Query(None, pattern="^model$")):
        code = code.strip().upper()
        if not CODE_RE.match(code):
            raise ApiError(422, "장소 코드 형식이 올바르지 않습니다 (예: POI009).", {"field": "code"})
        idx = await run_in_threadpool(place_index, st)
        if idx and code not in idx:
            raise ApiError(404, f"실시간 도시데이터 121곳에 없는 장소 코드입니다: {code}", {"code": code})

        async def simulate(c: str) -> dict:
            return await run_in_threadpool(simulated_realtime, st, c)

        # source=model: 실시간 키가 있어도 혼잡 예측 모델 값만(콘솔이 거점 목록과 같은 기준으로 시간대별 막대를 그릴 때)
        out = await simulate(code) if source == "model" else await st.realtime.get(code, simulate)
        if scale and out.get("simulated") is not False:  # 실측이 아닌 예측값만 콘솔용 상대 지수로(#550)
            out = await run_in_threadpool(console_realtime, st, code, out)
        return ok(out)

    @app.get("/api/models")
    def models():
        base = st.engine.call("registry", "models")
        rows = list(base) if isinstance(base, list) else []
        seen = {r.get("id") for r in rows if isinstance(r, dict)}
        rows += [m for m in extra_models(st, app) if m["id"] not in seen]  # SPEC-v2 모델(B 의 목록은 그대로)
        return ok(normalize_models(rows))  # headline 은 항상 문자열 목록

    @app.get("/api/sources")
    def sources():
        src = st.store.get("sources", None)
        lines = [MANDATORY_ATTRIBUTION]
        kt = has_kt(src)
        if kt:
            lines.append(KT_ATTRIBUTION)
        lines.append(MAP_ATTRIBUTION)
        src, lines = merge_sources_v2(st, src if isinstance(src, list) else [], lines)  # + sources_v2.json(OSM)
        return ok({
            "sources": src,
            "attributions": lines,
            "uses_kt_data": kt,
            "map_tiles": {"provider": "OpenStreetMap",
                          "attribution": "© OpenStreetMap contributors",
                          "links": ["https://www.openstreetmap.org/copyright"]},
            "realtime": {"service": "서울시 실시간 도시데이터 (OA-21285)", "attribution": MANDATORY_ATTRIBUTION,
                         "mode": "live-key" if RealtimeService.env_key() else "sample-key(POI009)+simulated"},
            "notes": [],
        })

    # ---------------------------------------------------------------- POST
    @app.post("/api/parse")
    def parse(body: ParseRequest):
        out = st.engine.call("nlp", "parse_request", body.text, body.defaults)
        return ok(prefer_demo_event(st, booking_store, out, body.text))

    def prepare_plan_req(raw: dict, survey: dict | None) -> dict:
        """/api/plan 본문(dict) -> 엔진에 넘길 req. 홈 동선 데우기(home_routes)도 같은 함수를 쓴다."""
        req = anyvenue.prepare_plan(st, getattr(app.state, "external", None), raw)  # 서울 공연: 끝 시각·공연장 좌표(#309)
        req = taste_mod.apply_to_request(req, survey)  # 설문의 고른 보기·주관식 키워드를 엔진에(#471)
        area_in = raw.get("area")
        temp_area = bool(area_in) and TEMP_AREA_RE.match(area_in) is not None
        if area_in == "auto" or temp_area:  # 서울 어디서나(#226): 3개 지역 안이면 그 지역, 밖이면 임시 지역 기본 모드
            if temp_area:  # 앞 응답의 request 가 돌려준 임시 지역(g_…)을 그대로 다시 보낸 것(인원·성별·취향 다시 계산): center 로 같은 지역을 다시 만든다
                c = req.get("center") if isinstance(req.get("center"), dict) else None
                if not c or c.get("lat") is None or c.get("lng") is None:
                    _, la, ln = area_in.split("_")
                    c = {"lat": int(la) / 1000.0, "lng": int(ln) / 1000.0}
                req = {**req, "area": "auto", "center": c}
            req = st.engine.call("anywhere", "resolve", req)
        else:
            ensure_area(st, area_in)
        if (req.get("event_id") or "").startswith("demo-") and not req.get("start"):  # 시연 행사: 시연 시각을 쓴다
            row = booking_store.one("SELECT end_time FROM events WHERE id=?", (req["event_id"],))
            if row is None:
                raise ApiError(404, "시연 행사를 찾을 수 없습니다.", {"code": "not_found"})
            req["start"] = row["end_time"]
        from engine import plan_when  # 계획 날짜 규칙(#633)
        if req.get("date") and not req.get("start"):  # 코스 날짜(start 가 있으면 start 가 이긴다): 범위 밖은 거절
            why = plan_when.check_range(req["date"], app_now())
            if why:
                raise ApiError(422, why, {"field": "date"})
        if not req.get("start"):
            start = None
            if req.get("mode") == "event" and req.get("event_id"):
                for e in st.store.get("events", []) or []:
                    if isinstance(e, dict) and e.get("id") == req["event_id"] and e.get("end"):
                        start = e["end"]
                        break
            if not start and req.get("date") and req["date"] != app_now().date().isoformat():
                start = plan_when.default_start(req["date"])   # 미래 날짜 공연 없이: 그 날 21:00
            req["start"] = start or round_up_10min(app_now()).isoformat()
        req.update(_when_fields(req["start"]))
        return req

    def compute_packages(req: dict, k: int) -> Any:
        # 시연 행사는 기준 행사로 계산하고 시각을 시연 종료 시각으로 옮긴다(#40). #83: 컨시어지도 같은 함수를 쓴다
        return plan_with_demo(st, booking_store, req, k)[0]

    @app.post("/api/plan")
    def plan(body: PlanRequest, request: Request, k: int = Query(3, ge=1, le=5)):
        raw = body.model_dump()
        req = prepare_plan_req(raw, preference.get_survey(session_id(booking_store, request)))
        # 홈 동선 캐시(home_routes): 같은 req 의 엔진 결과가 있으면 바로, 오래됐으면 먼저 내주고 뒤에서 다시 계산
        hkey = home_routes.key_of(req, k) if home_cache is not None else None
        hit = home_cache.get(hkey) if hkey else None
        if hit is not None:
            packages = hit[0]
            if not hit[1] and home_warmer is not None:
                home_warmer.refresh_later(req)
        else:
            packages = compute_packages(req, k)
            if hkey:
                home_cache.put(hkey, req, packages)
        if home_warmer is not None:
            home_warmer.saw_home(raw.get("home"))
        if req.get("analysis_scope") != "basic":  # 기본 모드는 카카오 실제 상호를 그대로 쓴다(#226)
            packages = virtualize_names(packages, body.lang)  # 정거장 이름 다듬기: 실제 상호 그대로, 표식 없음(#51 → #225)
        # 취향 모델(ml.prefer)이 있으면 엔진이 만든 후보 안에서 순서만 바꾼다. 없으면 preference=null, 순서 그대로(#127)
        ranked = preference.rank_packages(session_id(booking_store, request), req, packages, k)
        packages = ranked.packages
        plan_id = remember_plan(booking_store, request, req, packages if isinstance(packages, list) else [])
        preference.record_exposure(ranked, plan_id)
        packages = attach_real_places(packages)  # 참고용 실제 가게(저장·예약에는 가지 않는다)
        for p in packages if isinstance(packages, list) else []:
            if isinstance(p, dict):
                p.setdefault("analysis_scope", "core")
        return ok({"plan_id": plan_id, "request": req, "packages": packages, "preference": ranked.info})

    @app.post("/api/simulate")
    def simulate(body: SimulateRequest):
        ensure_area(st, body.area)
        key = ("sim", body.area, body.event_id, body.n_users, body.seed, body.adoption, body.compliance,
               body.calibration, body.district_scope)
        hit = st.cache.get(key)
        if hit is None:
            extra = {k: v for k, v in (("adoption", body.adoption), ("compliance", body.compliance),
                                       ("calibration", body.calibration), ("district_scope", body.district_scope))
                     if v is not None}  # 없으면 엔진 기본값
            hit = add_people_scale(st.engine.call("simulate", "simulate", body.area, body.event_id,
                                                  n_users=body.n_users, seed=body.seed, **extra))
            st.cache.put(key, hit, ttl=600)
        return ok(hit)

    @app.post("/api/groups")
    def groups(body: GroupsRequest):
        for b in body.buyers:
            ensure_area(st, b.area)
        buyers = [b.model_dump() for b in body.buyers]
        result = st.engine.call("grouping", "form_groups", buyers, max_size=body.max_size)
        if isinstance(result, dict) and "groups" in result:
            return ok(result)
        return ok({"groups": result})

    # ---------------------------------------------------------------- O8·O9 (SPEC-v2, server/ai.py · external.py)
    deps = ServerDeps(st=st, area_ids=lambda: area_ids(st), area_center=lambda a: area_center(st, a),
                      ensure_area=lambda a: ensure_area(st, a), scored_alleys=lambda: scored_alleys(st)[0],
                      round_up_10min=round_up_10min)
    register_external_routes(app, deps)
    install_live_hooks(app, st)  # 엔진 자차·택시 길찾기·주차장, 실시간 지하철 (#230)
    register_ai_routes(app, deps)
    register_v2_routes(app, deps)  # SPEC-v2 §3: linger·frontier·externality·exit-waves·bench·route
    from .hidden_hot import register_hidden_hot_routes
    register_hidden_hot_routes(app)  # 콘솔 개요: 숨은 핫플로 가는 손님·지출 비중(추정, #651)
    register_dissolve_routes(app, st)  # /api/dissolve-sim: 콘솔 해산 시뮬레이션 숫자(#283)
    register_history_routes(app)  # /api/history·forecast-score·collection → nchalo-collector.internal
    booking_store = register_booking_routes(app, deps)  # 본선: 예약·QR·체크인·주최사·시연 (contracts/api.md)
    deps.booking_store = booking_store  # 컨시어지가 /api/parse 와 같은 시연 행사 규칙을 쓴다(#83)
    from .change_req import register_change_routes
    register_change_routes(app, booking_store)  # 예약 뒤 시간 변경 요청: 손님 → 가게 사장님 수락·거절 (#670)
    preference = register_preference_routes(app, deps, booking_store)  # 취향 모델 연결·가상 일행 시연 (#127)
    deps.preference = preference  # 컨시어지 동선도 같은 취향 순서·노출 기록
    from .console_ai import register_console_ai_routes
    register_console_ai_routes(app, deps, booking_store)  # 운영자 콘솔 AI 상담: POST /api/console/ask (확인 29)
    from .revise import register_revise_routes
    register_revise_routes(app, deps, booking_store)  # 코스 한 곳씩 고치기: POST /api/plan/revise (#641)

    if home_cache is not None:
        def home_events() -> list[dict]:
            local = st.store.get("events", []) or []
            ext = getattr(app.state, "external", None)
            rows = (ext.events(None, local, places=st.store.get("places", None) or []) or {}).get("events") if ext else None
            return active_demos(booking_store, local) + (rows if isinstance(rows, list) else local)

        home_warmer = home_routes.HomeRouteWarmer(
            home_cache, list_events=home_events, prepare=lambda raw: prepare_plan_req(PlanRequest(**raw).model_dump(), None),
            compute=compute_packages, route_fn=lambda r: st.engine.call("hooks_walknet", "route", r), now=app_now)
        app.state.home_warmer = home_warmer
    app.state.home_cache = home_cache

    # ---------------------------------------------------------------- 그 밖
    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   include_in_schema=False)
    async def api_not_found(rest: str):
        raise ApiError(404, "없는 API 경로입니다.", {"path": f"/api/{rest}"})

    if web_dir.is_dir():
        # 배포 뒤 옛 화면이 남지 않게(#401): index.html 의 css/·js/ 를 빌드별 경로 /b/<id>/ 로 바꿔 내린다.
        # ES 모듈의 상대 import 도 같은 접두를 따라가므로, 앞단(Cloudflare 등)이 js·css 를 몇 시간 캐시해도
        # 새 배포는 새 주소라 바로 새 파일을 받는다. 옛 <id> 로 와도 지금 파일을 준다.
        static_web = StaticFiles(directory=str(web_dir), html=True)
        build_id = web_build_id(web_dir)
        app.state.web_build = build_id

        @app.api_route("/b/{build}/{rest:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def web_built(build: str, rest: str, request: Request):
            return await static_web.get_response(rest, request.scope)

        index_file = web_dir / "index.html"

        @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
        async def web_index():
            html = index_file.read_text(encoding="utf-8")
            html = re.sub(r'(\s(?:href|src)=")((?:css|js)/)', rf'\1/b/{build_id}/\2', html)
            return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

        app.mount("/", static_web, name="web")
    else:
        @app.get("/", include_in_schema=False)
        async def no_web():
            return HTMLResponse("<!doctype html><meta charset=utf-8><title>N차로</title>"
                                "<p>프런트엔드(web/)가 아직 없습니다. API 문서: <a href=/docs>/docs</a></p>",
                                headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
