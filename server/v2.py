"""SPEC-v2 §3 라우트: G(체류 전환 지수·행사 감지), H(프론티어·역혼잡통행료·퇴장 파동·GFBR 벤치마크),
I(OSM 보행 네트워크) 엔진 함수를 서버에 연결한다. main.create_app 이 `register_v2_routes(app, deps)` 로 부른다.

- 엔진 모듈이 없으면 503(EngineUnavailable), 엔진의 KeyError → 404, ValueError → 400.
- 무거운 계산은 TTL 캐시(엔진 쪽도 파일 캐시를 먼저 읽는다). /api/bench 는 요청 중에 벤치마크를 돌리지 않는다.
- 보행 네트워크(hooks_walknet)는 서버 시작 시 install() 후 warm() (NCHALO_WALKNET_DISABLE=1 이면 건너뜀).
- /api/models 에 붙일 2단계 모델 목록(extra_models)도 여기서 만든다(B 의 registry.models 는 그대로 둔다).
"""
from __future__ import annotations

import logging
import os
import re
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .errors import ApiError, EngineUnavailable
from .jsonutil import ok
from .schemas import AreaId, IsoTime, LatLng

log = logging.getLogger("nchalo.server")

LINGER_TTL = 300
FRONTIER_TTL = 300
EXTERNALITY_TTL = 600
EXITWAVE_TTL = 600
BENCH_FILE = "scores/gfbr_benchmark.json"
BENCH_MAX_LIVE_SEEDS = 5        # 캐시에 없는 조건은 요청 중에 돌리므로 시드 수를 줄인다(시드당 약 0.25초)
BENCH_MAX_LIVE_USERS = 1000
OSM_ATTRIBUTION = "보행 경로: © OpenStreetMap contributors (ODbL)"


# =========================================================================== 엔진 호출(오류 매핑)
def _msg(e: BaseException) -> str:
    return str(e.args[0]) if getattr(e, "args", None) else str(e)


def call_v2(st, module: str, name: str, *args: Any, **kwargs: Any) -> Any:
    """engine.<module>.<name> 호출. KeyError → 404, ValueError → 400, 그 밖의 오류 → 500."""
    fn = st.engine.func(module, name)          # 없으면 EngineUnavailable(503)
    ref = f"engine.{module}.{name}"
    try:
        return fn(*args, **kwargs)
    except ApiError:
        raise
    except NotImplementedError as e:
        raise EngineUnavailable(module, name, f"NotImplementedError: {e}") from None
    except KeyError as e:
        raise ApiError(404, f"찾을 수 없습니다: {_msg(e)}", {"engine": ref, "reason": _msg(e)}) from None
    except ValueError as e:
        raise ApiError(400, f"요청을 처리할 수 없습니다: {_msg(e)}", {"engine": ref, "reason": _msg(e)}) from None
    except Exception as e:
        log.exception("%s 실행 오류", ref)
        raise ApiError(500, "분석 엔진 처리 중 오류가 발생했습니다.",
                       {"engine": ref, "reason": f"{type(e).__name__}: {e}"}) from None


def cached(st, key: tuple, ttl: float, build):
    hit = st.cache.get(key)
    if hit is not None:
        return hit
    value = build()
    st.cache.put(key, value, ttl=ttl)
    return value


# =========================================================================== 보행 네트워크 시작
def walknet_disabled() -> bool:
    return os.environ.get("NCHALO_WALKNET_DISABLE", "").strip().lower() not in ("", "0", "false", "no")


def install_walknet(st) -> dict:
    """서버 시작 시 router.leg_between·running.run_course 를 OSM 실제 경로 래퍼로 바꾼다(빠름, 그래프 적재 전)."""
    if walknet_disabled():
        log.info("보행 네트워크 비활성(NCHALO_WALKNET_DISABLE)")
        return {"installed": False, "reason": "NCHALO_WALKNET_DISABLE"}
    try:
        status = call_v2(st, "hooks_walknet", "install")
    except ApiError as e:
        log.warning("보행 네트워크 연결 실패: %s %s", e.error, e.extra)
        return {"installed": False, "reason": e.error}
    log.info("보행 네트워크 연결: %s", status)
    return {"installed": True, **(status if isinstance(status, dict) else {})}


def warm_walknet(st) -> dict:
    """세 지역 그래프 미리 적재(지역당 약 1초, 백그라운드 스레드에서 부른다)."""
    if walknet_disabled():
        return {}
    try:
        status = call_v2(st, "hooks_walknet", "warm")
    except ApiError as e:
        log.warning("보행 네트워크 워밍업 실패: %s %s", e.error, e.extra)
        return {}
    log.info("보행 네트워크 그래프 적재: %s", status)
    return status if isinstance(status, dict) else {}


# =========================================================================== 요청 모델
LatLngLike = LatLng | tuple[float, float]


TEMP_AREA_RE = re.compile(r"^g_\d{5}_\d{6}$")


class RouteRequest(BaseModel):
    """POST /api/route. a|from, b|to 는 {"lat","lng"} 또는 [lat, lng]."""

    model_config = ConfigDict(populate_by_name=True)
    area: AreaId = "jamsil"
    a: LatLngLike | None = None
    b: LatLngLike | None = None
    from_: LatLngLike | None = Field(None, alias="from")
    to: LatLngLike | None = None
    mode: Literal["walk", "run", "night_safe", "car", "taxi"] = "walk"

    @model_validator(mode="after")
    def _ends(self):
        if (self.a is None and self.from_ is None) or (self.b is None and self.to is None):
            raise ValueError("출발(a 또는 from)과 도착(b 또는 to) 좌표가 모두 필요합니다")
        return self

    def engine_body(self) -> dict:
        def pt(p):
            if isinstance(p, LatLng):
                return {"lat": p.lat, "lng": p.lng}
            lat, lng = p
            if not (33.0 <= lat <= 39.0 and 124.0 <= lng <= 132.0):
                raise ApiError(422, "좌표가 서울 범위를 벗어났습니다.", {"point": [lat, lng]})
            return {"lat": float(lat), "lng": float(lng)}
        a = self.a if self.a is not None else self.from_
        b = self.b if self.b is not None else self.to
        return {"area": self.area, "a": pt(a), "b": pt(b), "mode": self.mode}


VenueCode = Annotated[str, Field(min_length=3, max_length=64)]
ShortId = Annotated[str, Field(max_length=100)]


class ExitWavesRequest(BaseModel):
    venue_code: VenueCode = "POI109"
    attendance: int | None = Field(None, ge=100, le=120_000)
    end_time: IsoTime | None = None
    sections: int = Field(6, ge=4, le=8)
    event_id: ShortId | None = None
    max_hold_min: int = Field(60, ge=10, le=120)
    with_concurrent: bool = False   # True 면 같은 밤 같은 역을 쓰는 다른 행사의 귀가 인파를 더해 계산한다(#95)


class BenchRequest(BaseModel):
    area: AreaId | None = None
    event_id: ShortId | None = None
    n_users: int | None = Field(None, ge=50, le=2000)
    seeds: list[Annotated[int, Field(ge=0, le=100_000)]] | None = Field(None, min_length=1, max_length=20)


# =========================================================================== 모델 목록(2단계)
def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def extra_models(st, app: FastAPI | None = None) -> list[dict]:
    """SPEC-v2 모델 목록. status: implemented|heuristic|planned, available: 모듈·결과 파일 준비 여부."""
    has = st.engine.has
    store = st.store
    card = _safe(lambda: st.engine.func("linger", "model_card")(), {}) if has("linger", "model_card") else {}
    lfallback = bool((card or {}).get("fallback", True))
    val = ((card or {}).get("forecaster") or {}).get("validation") or {}

    def mets(h: str, key: str) -> dict | None:
        m = (val.get(h) or {}).get(key)
        if not isinstance(m, dict):
            return None
        return {k: m.get(k) for k in ("auc", "average_precision", "precision", "recall", "f1", "brier", "base_rate")}

    best = lambda h: next((k for k in (val.get(h) or {}) if k.startswith("logit")), None)  # noqa: E731
    fa, fs = best("annual"), best("short")
    forecaster_metrics = None
    if val:
        forecaster_metrics = {
            "train": 2024, "valid": 2025,
            "annual_logit": mets("annual", fa) if fa else None,
            "short_logit": mets("short", fs) if fs else None,
            "naive_weekday_season_freq": mets("annual", "baseline_weekday_season_freq_2024"),
            "naive_last_year_rate": mets("annual", "baseline_last_year_rate"),
        }
        a, s, n = ((forecaster_metrics.get(k) or {}).get("auc") for k in
                   ("annual_logit", "short_logit", "naive_weekday_season_freq"))
        if a is not None and n is not None:
            forecaster_metrics["honest_note"] = (
                f"2025 검증 AUC: 연간 로지스틱 {a:.3f} vs 단순 기준선(2024 요일×시즌 빈도) {n:.3f}"
                + (f", 단기(직전 7·14·28일 포함) {s:.3f}" if s is not None else "")
                + (". 연간 로지스틱은 단순 기준선을 넘지 못해, 연간(7일 밖) 예측은 단순 기준선(작년 같은 요일×시즌 빈도)으로 "
                   "내보낸다." if a < n else ".")
                + (" 단기 모형만 기준선을 근소하게 넘는다." if s is not None and s > n and a < n else ""))

    fm = store.read_optional("models/frontier_metrics.json") or {}
    fcv = fm.get("cv") or {}
    bench = store.read_optional(BENCH_FILE)
    bsum = (bench or {}).get("summary") or {}

    def bmean(strategy: str, metric: str):
        return ((bsum.get(strategy) or {}).get(metric) or {}).get("mean")

    graphs = {}
    if has("hooks_walknet", "installed"):
        graphs = (_safe(lambda: st.engine.func("hooks_walknet", "installed")(), {}) or {})
    ai = getattr(getattr(app, "state", None), "ai", None) if app is not None else None
    ai_enabled = bool(_safe(lambda: ai.enabled(), False)) if ai is not None else False
    ai_models = (_safe(lambda: ai.status(), {}) or {}).get("models", {}) if ai is not None else {}

    gm = {k: bmean(k, "ride_match_rate") for k in ("gfbr", "independent_posthoc", "realtime_pooling")}
    gfbr_headline = (f"동승 조 편성률(모의) GFBR {gm['gfbr']:.3f} vs 사후 매칭 {gm['independent_posthoc']:.3f} vs "
                     f"실시간 동승 {gm['realtime_pooling']:.3f} (시뮬레이션 평균, 실측 아님; 일행 단위 재계산은 party_study)"
                     if all(v is not None for v in gm.values()) else None)
    pig_on = os.environ.get("NCHALO_PIGOUVIAN", "1").strip().lower() not in ("0", "false", "off", "no", "")
    pig_router = ("행사 패키지 가격에 '분산 보상 (역혼잡통행료)' 별도 항목으로 연결(가게 할인 유지)" if pig_on
                  else "꺼짐(NCHALO_PIGOUVIAN=0)")

    def entry(id_, name, module, purpose, type_, status, inputs, available, **extra):
        return {"id": id_, "name": name, "module": module, "purpose": purpose, "type": type_, "status": status,
                "inputs": inputs, "available": bool(available), "phase": "v2", **extra}

    return [
        entry("linger-eli-v1", "체류 전환 지수(ELI) v2 (9호선 2·3단계 포함)", "engine.linger",
              "행사 밤 행사장 역 21~23시 초과 승차 중 인근 역 23~01시 초과 승차로 이어진 비율(2차 체류)",
              "자체 지표: 비율의 합(ratio of sums) + 요일×월 median polish 기준선 + 부트스트랩 95% 구간", "implemented",
              ["OA-12921", "OA-12252", "OA-22441"], has("linger", "eli_table") and not lfallback, fallback=lfallback,
              headline=((card or {}).get("eli") or {}).get("headline")),
        entry("linger-detect-v1", "무(無)일정 행사 감지", "engine.linger",
              "행사 달력 없이 역 21~23시 승차 급증만으로 행사 밤을 찾는다. 당일 판정용이며 전날 영업 요청 같은 사전 운영에는 쓰지 않는다",
              "강건 z(요일 MAD) + 2성분 혼합 EM 사후확률(p_event ≥ 0.5)", "implemented",
              ["OA-12921", "OA-12252", "OA-22441"], has("linger", "detected_events") and not lfallback, fallback=lfallback,
              calendar_free=True, use_note=(card or {}).get("detector", {}).get("use_note"),
              metrics=(card or {}).get("detector", {}).get("use_note_numbers")),
        entry("linger-forecast-v1", "행사 밤 예측", "engine.linger",
              "행사장·날짜별 행사 확률(요일·공휴일·시즌·작년 감지 패턴), 2024 학습 → 2025 검증",
              "연간(7일 밖)은 2025 검증에서 로지스틱이 졌으면 단순 기준선(작년 같은 요일×시즌 빈도), 단기(7일 앞)는 로지스틱. 기준선과 비교 보고", "implemented",
              ["OA-12921", "OA-12252", "OA-22441"], has("linger", "event_probability") and not lfallback, fallback=lfallback,
              metrics=forecaster_metrics),
        entry("frontier-qgbm-v1", "야간 상권 효율 프론티어", "engine.frontier",
              "같은 구조의 상위 10% 상권 수준(q90) 대비 실제 야간 매출 비중의 격차(gap)·효율",
              "분위수 GBM(q=0.1·0.5·0.9, HistGradientBoosting) + 교차 등각 보정, 5겹 CV", "implemented",
              fm.get("inputs") or ["OA-15572", "OA-15568", "OA-15577", "OA-15560", "OA-15584", "OA-15569"],
              has("frontier", "api_payload") and bool(fm),
              metrics={"n_samples": fm.get("n_samples"), "pinball_q50": (fcv.get("q50") or {}).get("pinball"),
                       "pinball_q90": (fcv.get("q90") or {}).get("pinball"),
                       "skill_q90_vs_constant": (fcv.get("q90") or {}).get("skill"),
                       "coverage_q90_raw": fcv.get("coverage_q90_raw"),
                       "coverage_q90_calibrated": fcv.get("coverage_q90_calibrated"),
                       "interval80_coverage_calibrated": fcv.get("interval80_coverage_calibrated")} if fm else None,
              headline=(f"q90 커버리지(보정 후) {fcv['coverage_q90_calibrated']:.3f} (목표 0.90, 5겹 교차검증)"
                        if fcv.get("coverage_q90_calibrated") is not None else None),
              router="연결 안 함(콘솔 전용): 격차 상위가 매출이 거의 없는 소형 상권이라 추천 점수에 쓰지 않는다"),
        entry("pigouvian-mec-v1", "역(逆)혼잡통행료 할인", "engine.externality",
              "거점·15분 슬롯별 한계 외부비용(MEC)을 계산해, 붐비는 곳에서 빠져 주는 사람에게 일부를 할인으로 돌려준다",
              "유체 대기행렬·존재형 혼잡 비용 + 시뮬레이터 흐름, 할인 = min(0.5 × 덜어 준 MEC, 5,000원)", "implemented",
              ["OA-12921", "OA-21285", "OA-15572", "events: sample"], has("externality", "api_payload"),
              assumptions="시간가치 12,000원/시간, 줄 대기 가중 2.0", simulated=True,
              headline="3만 명 밤(ev-005) 같은 역 15분 피크 −23.4%: 피구형 할인 1,729만 원 vs 기존 휴리스틱 6,791만 원 "
                       "(골목 좌석 정원·밤 영업 근거 적용). 1.1만 명 밤(ev-002)은 실측 처리용량에서 역 줄이 거의 없어 피구 할인 ≈ 0 "
                       "(시뮬레이션, data/scores/externality.json budget)",
              router=pig_router),
        entry("exitwave-lp-v1", "퇴장 파동 스케줄러", "engine.exitwave",
              "공연장 구역별 퇴장 시각을 역 승강장 처리용량 이하로 맞추고, 늦게 나가는 구역에 골목 쿠폰 배정",
              "1분 유체 대기행렬 + 선형계획(scipy linprog, HiGHS) 연속 완화 비교값 + 이산 좌표 하강", "implemented",
              ["OA-12921", "OA-21285", "transit.json(last_trains)", "events: sample"],
              has("exitwave", "plan_exit_waves"), simulated=True,
              headline="'관객 전원이 8분 안에 한 역'이라는 스트레스 시험 입력 대비 역 최대 대기 −95%(관리형 구역 퇴장, 전원 준수 가정), −47%(쿠폰 자발형, 고베 설문 참고 시나리오) — 시뮬레이션 "
                       "(ev-002 종합운동장, 2호선 19,200명/시 ≥ 실측 최대 승차, 서지 96%가 2호선)"),
        entry("walknet-astar-v1", "실제 보행 네트워크 경로", "engine.walknet / engine.hooks_walknet",
              "OSM 보행 도로 위 최단·밝은 길(night_safe)·러닝 경로. 패키지 도보 구간과 러닝 코스를 실제 경로로 바꾼다",
              "A*(비용 = 길이 × (1 + 어두움 벌점 + 차도 벌점)) + 루프 코스 탐색", "implemented",
              ["OSM", "OA-22205", "OA-21695", "OA-16094"], has("hooks_walknet", "route"),
              installed=bool(graphs.get("leg_between")), graphs=graphs.get("graphs"),
              attribution="© OpenStreetMap contributors (ODbL)"),
        entry("gfbr-bench-v1", "귀가 그룹 우선 역산(GFBR) 벤치마크", "engine.bench",
              "독립 경로+사후 매칭 / 실시간 동승 / GFBR 세 전략을 같은 시뮬레이터로 비교(모의, 실측 아님; 일행 단위·출석률 60% 재계산은 party_study)",
              "시뮬레이션 벤치마크(평균 ± 표준편차)", "implemented",
              ["OA-12921", "OA-21285", "OA-15572", "events: sample"], has("bench", "run_benchmark") and bench is not None,
              metrics={"params": bench.get("params"),
                       "ride_match_rate": {s: bmean(s, "ride_match_rate") for s in
                                           ("independent_posthoc", "realtime_pooling", "gfbr")},
                       "station_peak_15min": {s: bmean(s, "station_peak_15min") for s in
                                              ("independent_posthoc", "realtime_pooling", "gfbr")}}
              if bench else None, simulated=True, headline=gfbr_headline),
        entry("claude-concierge-v1", "Claude AI 컨시어지", "server.ai",
              "대화로 요청을 받아 도구 호출(parse_request·plan_packages·forecast·run_course 등)로 패키지를 만들고 설명(ko/en/ja/zh)",
              "LLM 도구 호출(Anthropic Claude)", "implemented", ["engine 도구(위 모델들)", "OA-21285"],
              True, fallback=not ai_enabled, llm=ai_models.get("main"),
              note=None if ai_enabled else "ANTHROPIC_API_KEY 없음: 규칙 기반 파서·라우터로 대체"),
        entry("claude-vision-verify-v1", "Claude 비전 플로깅 인증", "server.ai",
              "봉투 사진이 쓰레기 봉투인지·채움 정도·의심 요소를 판별해 규칙 결과(plogging-verify-v0)와 결합",
              "멀티모달 LLM(Anthropic Claude) + 규칙 휴리스틱", "implemented", ["사용자 사진", "OA-21695"],
              True, fallback=not ai_enabled, llm=ai_models.get("vision"),
              note=None if ai_enabled else "ANTHROPIC_API_KEY 없음: 규칙 휴리스틱(heuristic-v0)만 사용"),
        entry("night-momentum-v1", "야간 모멘텀 지수", "server.external",
              "21~24시 매출 비중의 전년 동분기 대비 변화(%p)와 같은 유형 안 백분위로 '다음에 뜰 골목'을 찾는다",
              "규칙 기반 지수(백분위 순위)", "heuristic", ["OA-15572"], True),
    ]


# =========================================================================== 라우트
def register_v2_routes(app: FastAPI, deps) -> None:
    st = deps.st
    limiter = getattr(app.state, "limiter", None)
    if limiter is not None:
        for path, cost in (("/api/exit-waves", 2.0), ("/api/route", 1.0), ("/api/bench", 5.0)):
            limiter.config.costs.setdefault(path, cost)

    # ---------------------------------------------------------------- O1·O2 체류 전환 지수
    @app.get("/api/linger")
    def linger_overview():
        return ok(cached(st, ("v2", "linger"), LINGER_TTL, lambda: {
            "table": call_v2(st, "linger", "eli_table"),
            "model": call_v2(st, "linger", "model_card"),
            "venues": call_v2(st, "linger", "venues"),
        }))

    @app.get("/api/linger/{venue}")
    def linger_venue(venue: str, year: int | None = Query(None, ge=2000, le=2100)):
        v = venue.strip()
        if not v or len(v) > 64:
            raise ApiError(422, "행사장 이름 또는 코드가 올바르지 않습니다.", {"field": "venue"})
        return ok(cached(st, ("v2", "linger", v, year), LINGER_TTL,
                         lambda: call_v2(st, "linger", "venue_report", v, year)))

    # ---------------------------------------------------------------- O3 프론티어
    @app.get("/api/frontier")
    def frontier(area: str | None = Query(None, max_length=32)):
        """{area, alleys:[frontier_scores 행 + role], model:{cv 지표}, data_sources, fallback}. area 를 빼면 서울 전체."""
        deps.ensure_area(area)
        return ok(cached(st, ("v2", "frontier", area), FRONTIER_TTL,
                         lambda: with_alley_roles(call_v2(st, "frontier", "api_payload", area), deps)))

    # ---------------------------------------------------------------- O4 역혼잡통행료
    @app.get("/api/externality")
    def externality(area: str = Query("jamsil", max_length=32), event_id: str | None = Query(None, max_length=100)):
        """{area, event_id, event_title, reference, table:[슬롯×거점 MEC·할인], budget, assumptions, ...}."""
        deps.ensure_area(area)
        return ok(cached(st, ("v2", "externality", area, event_id), EXTERNALITY_TTL,
                         lambda: call_v2(st, "externality", "api_payload", area, event_id)))

    # ---------------------------------------------------------------- 공연장 실제 출구(#348)
    @app.get("/api/venue-exits")
    def venue_exits(lat: float = Query(..., ge=33.0, le=39.0), lng: float = Query(..., ge=124.0, le=132.0),
                    name: str | None = Query(None, max_length=100)):
        """{venue_id, venue_name, source, exits:[{id, name, short, lat, lng, approx, source}]} 또는 null(자료 없는 공연장)."""
        return ok(call_v2(st, "venue_exits", "exits_near", lat, lng, name))

    # ---------------------------------------------------------------- O6 퇴장 파동
    @app.post("/api/exit-waves")
    def exit_waves(body: ExitWavesRequest, request: Request):
        """event_id 가 시연·가상 동반 행사거나 with_concurrent 이면 행사 목록(DB 포함)에서 찾아 같은 밤 행사를 함께 돌려준다."""
        from . import multi_event
        store = getattr(request.app.state, "booking_store", None)
        ev = multi_event.find(st, store, body.event_id) if body.event_id and store is not None else None
        db_event = bool(ev and (ev.get("is_demo") or ev.get("companion")))
        conc = multi_event.concurrent_for(st, store, ev) if ev else []
        use = multi_event.engine_concurrent(conc) if (ev and body.with_concurrent) else []
        key = ("v2", "exitwave", body.venue_code, body.attendance, body.end_time, body.sections,
               body.event_id, body.max_hold_min, tuple((c["id"], c["end_time"], c["attendance"]) for c in use),
               (ev or {}).get("end") if db_event else None)
        kwargs: dict[str, Any] = {}
        venue, att, end = body.venue_code, body.attendance, body.end_time
        if db_event:  # 시연 행사는 기준 행사(ev-001)로, 가상 동반 행사는 좌표로 계산한다
            kw = multi_event.plan_inputs(ev)
            venue = body.venue_code if "venue_code" in body.model_fields_set else kw["venue_code"]
            att = att or kw["attendance"]
            end = end or kw["end_time"]
            kwargs["event_id"] = kw["event_id"]
            if kw.get("center"):
                kwargs["center"] = kw["center"]
        elif body.event_id:
            kwargs["event_id"] = body.event_id
        if body.max_hold_min != 60:
            kwargs["max_hold_min"] = body.max_hold_min
        if use:
            kwargs["concurrent"] = use
        out = cached(st, key, EXITWAVE_TTL, lambda: call_v2(
            st, "exitwave", "plan_exit_waves", venue, att, end, body.sections, **kwargs))
        if ev is not None and isinstance(out, dict):
            out = {**out, "concurrent_events": multi_event.public_concurrent(conc), "concurrent_applied": bool(use)}
        return ok(out)

    # ---------------------------------------------------------------- O5 GFBR 벤치마크
    @app.post("/api/bench")
    def bench(body: BenchRequest | None = None):
        """기본 조건(저장된 data/scores/gfbr_benchmark.json 의 params)이면 캐시 결과(시드 20개).
        다른 조건은 요청 중에 새로 돌리므로 시드를 BENCH_MAX_LIVE_SEEDS 개 이하로 줄인다(시드당 약 0.25초)."""
        b = body or BenchRequest()
        doc = st.store.read_optional(BENCH_FILE)
        cp = (doc.get("params") if isinstance(doc, dict) else None) or {}
        req = {"area": b.area or cp.get("area") or "jamsil",
               "event_id": b.event_id or cp.get("event_id") or "ev-002",
               "n_users": b.n_users or cp.get("n_users") or 500,
               "seeds": list(b.seeds) if b.seeds else (cp.get("seeds") or list(range(1, 21)))}
        deps.ensure_area(req["area"])
        if cp and req == cp:
            return ok(with_bench_notes(cached(st, ("v2", "bench", "cached"), 60, lambda: call_v2(
                st, "bench", "run_benchmark", req["area"], req["event_id"], req["n_users"], req["seeds"]))))
        live = dict(req, seeds=req["seeds"][:BENCH_MAX_LIVE_SEEDS], n_users=min(req["n_users"], BENCH_MAX_LIVE_USERS))
        key = ("v2", "bench", live["area"], live["event_id"], live["n_users"], tuple(live["seeds"]))
        out = cached(st, key, EXTERNALITY_TTL, lambda: call_v2(
            st, "bench", "run_benchmark", live["area"], live["event_id"], live["n_users"], live["seeds"]))
        capped = live != req
        extra = {"live": True, "capped": capped, "requested": req if capped else None}
        if capped:
            extra["note"] = (f"요청 중 계산이라 시드 {BENCH_MAX_LIVE_SEEDS}개·이용자 {BENCH_MAX_LIVE_USERS}명 이하로 "
                             "줄였습니다. 시드 20개 결과는 기본 조건(캐시)으로 요청하면 볼 수 있습니다.")
        return ok(with_bench_notes({**out, **extra}))

    # ---------------------------------------------------------------- O7 보행 경로
    @app.post("/api/route")
    async def route(body: RouteRequest):
        if not (body.area == "auto" or TEMP_AREA_RE.match(body.area)):  # 임시 지역(g_…)·auto 는 외부 도보 라우터로 길을 찾는다(#377)
            deps.ensure_area(body.area)
        req = body.engine_body()
        return ok(await run_in_threadpool(call_v2, st, "hooks_walknet", "route", req))


# =========================================================================== 응답 보강(콘솔 W2 요청)
BENCH_PEAK_NOTE = ("역 15분 피크가 세 전략에서 같은 것은 설계상이다: 같은 이용자·패키지·출발 분산(공통 난수)에서 "
                   "'귀가 동승 배정 방식'만 바꾸므로 군중 피크는 거의 같고, GFBR 의 이득은 동승 조 편성률(모의)과 1인 절감에서 "
                   "나온다. 기존(baseline) 대비 피크 감소는 세 전략 공통인 패키지 분산 효과다.")
BENCH_PEAK_NOTE_EN = ("Station 15-min peaks are identical across the three strategies by design: same users, packages "
                      "and departure spreading (common random numbers); only the ride-home assignment differs, so "
                      "GFBR's gain is in ride matching and per-person saving, not crowd peaks.")


def with_bench_notes(doc: Any) -> Any:
    """/api/bench 응답 notes 에 '역 피크가 같은 이유'를 더한다(원본 캐시는 건드리지 않는다)."""
    if not isinstance(doc, dict):
        return doc
    notes = [n for n in (doc.get("notes") or []) if isinstance(n, str)]
    if BENCH_PEAK_NOTE not in notes:
        notes.append(BENCH_PEAK_NOTE)
    return {**doc, "notes": notes, "notes_en": [BENCH_PEAK_NOTE_EN]}


def with_alley_roles(payload: Any, deps) -> Any:
    """frontier 행마다 골목 점수(alley_scores)의 role(anchor|dispersal)을 붙인다. 대상 3개 지역 밖은 null."""
    rows = payload.get("alleys") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return payload
    try:
        scored = deps.scored_alleys() or []
    except ApiError as e:
        log.info("frontier role 결합 생략: %s", e.error)
        scored = []
    roles = {str(a.get("code")): a.get("role") for a in scored if isinstance(a, dict)}
    joined = [{**r, "role": roles.get(str(r.get("code")))} if isinstance(r, dict) else r for r in rows]
    if isinstance(payload, dict):
        return {**payload, "alleys": joined,
                "role_source": "alley_scores.role (anchor = 이미 뜬 거점, dispersal = 분산 대상 골목; 대상 지역 밖은 null)"}
    return joined


def add_people_scale(res: Any) -> Any:
    """/api/simulate: 에이전트 단위 지표 옆에 사람 단위 환산(*_people = 에이전트 수 × scale_people_per_agent)."""
    if not isinstance(res, dict):
        return res
    scale = (res.get("params") or {}).get("scale_people_per_agent")
    if not isinstance(scale, (int, float)) or scale <= 0:
        return res

    def ppl(x) -> int:
        return int(round(float(x) * scale))

    out = dict(res)
    for side in ("baseline", "nchalo"):
        m = res.get(side)
        if not isinstance(m, dict):
            continue
        m2 = dict(m)
        for f in ("anchor_peak", "station_peak_15min", "n_adopters"):
            if isinstance(m.get(f), (int, float)):
                m2[f"{f}_people"] = ppl(m[f])
        visits = m.get("alley_visits")
        if isinstance(visits, dict):
            m2["alley_visits_total"] = int(sum(v for v in visits.values() if isinstance(v, (int, float))))
            m2["alley_visits_total_people"] = ppl(m2["alley_visits_total"])
            m2["alley_visits_people"] = {c: ppl(v) for c, v in visits.items() if isinstance(v, (int, float))}
        if isinstance(m.get("timeline"), list):
            m2["timeline"] = [{**p, **{f"{k}_people": ppl(p[k]) for k in ("anchor", "alleys", "station")
                                       if isinstance(p.get(k), (int, float))}} if isinstance(p, dict) else p
                              for p in m["timeline"]]
        out[side] = m2
    d = res.get("delta")
    if isinstance(d, dict):
        d2 = dict(d)
        for f in ("anchor_peak", "station_peak_15min", "alley_visits_total"):
            if isinstance(d.get(f), (int, float)):
                d2[f"{f}_people"] = d[f"people_{f}"] if isinstance(d.get(f"people_{f}"), int) else ppl(d[f])
        out["delta"] = d2
    out["people_scale"] = {"per_agent": scale,
                           "note": f"에이전트 1명 = 관객 약 {scale:g}명(예상 관객 ÷ n_users). *_people 은 환산 추정치이고 "
                                   "에이전트 단위 원래 지표는 그대로 둔다."}
    return out


def _headline_text(d: dict) -> str:
    if "eli" in d and ("venue" in d or "venue_code" in d):      # linger model_card.eli.headline 행
        ci = d.get("ci") or [None, None]
        txt = f"{d.get('venue') or d.get('venue_code')} ELI {float(d['eli']):.3f}"
        if ci[0] is not None and ci[1] is not None:
            txt += f" (95% 구간 {float(ci[0]):.3f}~{float(ci[1]):.3f}"
            txt += f", 행사 밤 {d['n_nights']}" if d.get("n_nights") is not None else ""
            txt += ")"
        return txt
    return ", ".join(f"{k}={v}" for k, v in d.items() if not isinstance(v, (dict, list)))


def headline_list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, dict):
        return [_headline_text(v)]
    if isinstance(v, (list, tuple)):
        out: list[str] = []
        for x in v:
            out.extend(headline_list(x))
        return out
    return [str(v)]


def normalize_models(rows: list) -> list:
    """/api/models: 모든 행의 headline 을 문자열 목록으로 맞춘다(구조화 원본은 headline_data 로 보존)."""
    out = []
    for r in rows:
        if not isinstance(r, dict):
            out.append(r)
            continue
        h = r.get("headline")
        r2 = {**r, "headline": headline_list(h)}
        if h is not None and not isinstance(h, str):
            r2["headline_data"] = h
        out.append(r2)
    return out


def merge_sources_v2(st, src: list, lines: list[str]) -> tuple[list, list[str]]:
    """/api/sources: sources_v2.json(보행 네트워크 등)을 붙이고 OSM ODbL 문구를 더한다(응답 모양은 그대로)."""
    v2 = st.store.get("sources_v2", None)
    if isinstance(v2, list) and v2:
        src = list(src) + [r for r in v2 if isinstance(r, dict)]
        text = str(v2)
        if "OpenStreetMap" in text or "ODbL" in text:
            if OSM_ATTRIBUTION not in lines:
                lines = list(lines) + [OSM_ATTRIBUTION]
    return src, lines
