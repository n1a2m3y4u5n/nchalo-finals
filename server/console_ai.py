"""운영자 콘솔 AI 상담 (확인 29): POST /api/console/ask

- 주최사 콘솔 세션(nc_org 쿠키: 코드 로그인 또는 데모 콘솔)만. 데모도 묻고 답을 볼 수 있다(읽기 전용, 이 경로는 아무것도 바꾸지 않는다).
- 세션·IP마다 분당 10회(CONSOLE_AI_RATE_PER_MIN). 넘으면 429.
- 답은 이미 있는 서버 라우트(퇴장 파동·역혼잡·막차 시간표·거점 예측·실시간 도시데이터·행사)를 같은 프로세스 안에서 불러 만든다.
  새 데이터 출처는 없다. Claude(app.state.ai, 컨시어지와 같은 키·예산·모델)는 도구를 고르고 문장을 쓸 뿐이고,
  표·출처·화면 링크는 서버가 도구 결과로 만든다.
- 숫자 검사: Claude 문장 속 숫자가 도구 결과(또는 질문)에 없으면 그 답을 버리고 규칙 답으로 바꾼다(지어낸 숫자 금지).
- 키가 없거나 호출이 실패·시간 초과면 규칙 답(질문 분류 → 같은 도구 → 정해진 문장).
- 응답: {answer_ko, table?: {cols, rows}, bar?, links: [{label, hash}], sources: [{name, as_of}], declined, steps, mode}
- ?stream=1 이면 SSE: 도구를 읽을 때마다 {"type":"step"} 을 먼저 보내고 마지막에 {"type":"answer","data":...}.
- AI 는 조언만 한다. 보내기·배정 같은 동작은 하지 않고, 그렇게 말하지도 않는다.
- 키는 환경변수(ANTHROPIC_API_KEY)에서만 읽고(AiService), 로그에 남기지 않는다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .ai import AiCallError, _answer_text, _battr, _btype
from .ai_live import emit_to, stream_response
from .errors import ApiError
from .guards import RateLimitConfig, TokenBucketLimiter, request_client
from .jsonutil import ok, to_jsonable

log = logging.getLogger("nchalo.server")

ASK_PATH = "/api/console/ask"
MAX_ROUNDS = 4
CALL_TIMEOUT = 15.0
DEADLINE = 25.0
MAX_TOKENS = 2000

SCREENS = {"tonight": "오늘 밤 할 일", "ops": "오늘 운영", "exit": "퇴장 파동", "discount": "역혼잡 할인",
           "dissolve": "해산 시뮬레이션", "frontier": "골목 잠재력", "live": "실시간 현황", "models": "모델·출처"}


def link(view: str, label: str | None = None) -> dict:
    return {"label": label or f"{SCREENS[view]} 화면으로 보기", "hash": f"#/dashboard/{view}"}


class AskBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=300)
    event_id: str | None = Field(None, max_length=100)


# =========================================================================== 같은 프로세스 안 라우트 호출
def _endpoint(app: FastAPI, path: str, method: str = "GET") -> Callable[..., Any]:
    for r in app.router.routes:
        if isinstance(r, APIRoute) and r.path == path and method in r.methods:
            return r.endpoint
    raise KeyError(path)


def _body(resp: Any) -> Any:
    raw = getattr(resp, "body", None)
    return json.loads(raw) if raw is not None else resp


def hhmm(v: Any) -> str | None:
    m = re.search(r"T(\d{2}:\d{2})", str(v or "")) or re.fullmatch(r"(\d{1,2}:\d{2})", str(v or ""))
    return m.group(1) if m else None


def josa(word: str, pair: str = "이가") -> str:
    """받침이 있으면 pair[0], 없으면 pair[1] (이/가, 은/는)."""
    c = (word or " ")[-1]
    has = "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 != 0
    return word + (pair[0] if has else pair[1])


COUNT_RE = re.compile(r"(?<![\d,.:A-Za-z])(\d{4,})(?=\s?(?:만\s?원|원|명|개|건|곳|대|석))")


def commas(text: str) -> str:
    """세는 단위 앞 네 자리 이상 숫자에 천 단위 쉼표: '2334명' → '2,334명'. 시각(20:30)·연도·코드는 그대로."""
    return COUNT_RE.sub(lambda m: f"{int(m.group(1)):,}", text or "")


def won_man(v: float) -> str:
    return f"약 {round(v / 10000):,}만원"


@dataclass
class Ctx:
    app: FastAPI
    request: Request
    loop: asyncio.AbstractEventLoop | None
    st: Any = None
    event_id: str | None = None
    emit: Callable[[dict], None] | None = None
    sources: dict = field(default_factory=dict)     # name -> as_of
    tables: dict = field(default_factory=dict)      # tool -> table
    bars: dict = field(default_factory=dict)
    results: list = field(default_factory=list)     # 숫자 검사용 원자료
    calls: list = field(default_factory=list)
    _cache: dict = field(default_factory=dict)

    def now_hm(self) -> str:
        from .clock import app_now
        return app_now().strftime("%H:%M")

    def step(self, label: str, detail: str) -> None:
        emit_to(self.emit, {"type": "step", "label": label, "detail": detail})

    def source(self, name: str, as_of: str | None = None) -> None:
        self.sources.setdefault(name, as_of or self.now_hm())

    def get(self, path: str, method: str = "GET", **kw) -> Any:
        return _body(_endpoint(self.app, path, method)(**kw))

    def async_get(self, path: str, **kw) -> Any:
        fn = _endpoint(self.app, path)
        if self.loop is None:
            raise ApiError(503, "실시간 자료를 이 경로에서 읽을 수 없어요.")
        fut = asyncio.run_coroutine_threadsafe(fn(**kw), self.loop)
        return _body(fut.result(timeout=8))

    # ------------------------------------------------------------ 공통 자료(한 질문 안에서 한 번만)
    def event(self) -> dict:
        if "event" not in self._cache:
            d = self.get("/api/organizer/events", request=self.request)
            evs = d.get("events") or []
            eid = self.event_id or d.get("default_event_id")
            ev = next((e for e in evs if e.get("id") == eid), evs[0] if evs else None)
            if not ev:
                raise ApiError(404, "오늘이나 다음 밤에 잡힌 행사가 없어요.")
            self._cache["event"] = {"event_id": ev["id"], "title": ev.get("name"), "venue": ev.get("venue"),
                                    "end": hhmm(ev.get("end")), "night": ev.get("night"), "attendance": ev.get("attendance"),
                                    "station": ev.get("station"), "basis": ev.get("tonight_basis"),
                                    "others": [{"title": x.get("name"), "end": hhmm(x.get("end")), "attendance": x.get("attendance")}
                                               for x in evs if x.get("id") != ev["id"]][:5]}
            self.source("행사 자료")
        return self._cache["event"]

    def exit_raw(self) -> dict:
        if "exit" not in self._cache:
            from .v2 import ExitWavesRequest
            ev = self.event()
            body = ExitWavesRequest(event_id=ev["event_id"], sections=6, with_concurrent=True)
            self._cache["exit"] = self.get("/api/exit-waves", "POST", body=body, request=self.request)
            self.source("퇴장 계산")
        return self._cache["exit"]


def _sec_no(sid: str) -> str:
    m = re.search(r"(\d+)", str(sid))
    return f"{m.group(1)}구역" if m else str(sid)


# =========================================================================== 도구
def t_event_info(ctx: Ctx, inp: dict) -> dict:
    ev = ctx.event()
    rows = [[ev["title"], ev["venue"], ev["end"], f"{ev['attendance']:,}명" if ev.get("attendance") else "—"]]
    rows += [[o["title"], "", o["end"], f"{o['attendance']:,}명" if o.get("attendance") else "—"] for o in ev["others"]]
    ctx.tables["event_info"] = {"cols": ["행사", "장소", "끝", "관객"], "rows": rows}
    ctx.step("행사 자료를 읽었어요", f"관객 {ev['attendance']:,}명, 공연 끝 {ev['end']}" if ev.get("attendance") else f"공연 끝 {ev['end']}")
    return ev


def _exits(secs: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for s in secs:
        nm = (s.get("exit") or {}).get("name") or s.get("id")
        g = by.setdefault(nm, {"exit": nm, "people": 0, "first": None, "last": None, "sections": [], "approx": False})
        g["people"] += int(s.get("size") or 0)
        t = hhmm(s.get("release_time"))
        g["first"] = min(filter(None, [g["first"], t])) if t else g["first"]
        g["last"] = max(filter(None, [g["last"], t])) if t else g["last"]
        g["sections"].append(_sec_no(s.get("id")))
        g["approx"] = g["approx"] or bool((s.get("exit") or {}).get("approx"))
    return sorted(by.values(), key=lambda g: (g["first"] or "", -g["people"]))


def t_exit_plan(ctx: Ctx, inp: dict) -> dict:
    ev = ctx.event()
    x = ctx.exit_raw()
    secs = sorted(x.get("sections") or [], key=lambda s: (s.get("release_time") or "", s.get("id")))
    st = x.get("station") or {}
    a, w, e = x.get("all_at_once") or {}, x.get("waves") or {}, x.get("waves_expected_compliance") or {}
    exits = _exits(secs)
    ctx.tables["exit_plan"] = {"cols": ["출구", "몰리는 시각", "인원"],
                               "rows": [[g["exit"], g["first"] if g["first"] == g["last"] else f"{g['first']}~{g['last']}",
                                         f"{g['people']:,}명"] for g in exits]}
    ctx.step("퇴장 계산을 봤어요", f"구역 {len(secs)}개")
    return {"event": ev["title"], "venue": ev["venue"], "attendance": x.get("attendance"), "end": hhmm(x.get("end_time")),
            "sections": [{"section": _sec_no(s.get("id")), "exit": (s.get("exit") or {}).get("name"),
                          "release": hhmm(s.get("release_time")), "people": s.get("size"),
                          "walk_min_to_station": s.get("walk_min")} for s in secs],
            "exits": [{k: g[k] for k in ("exit", "first", "last", "people", "sections")} for g in exits],
            "exit_location_approx": any(g["approx"] for g in exits),
            "station": {"name": st.get("name"), "lines": st.get("lines"), "boarding_per_min": round(st.get("capacity_per_min") or 0)},
            "station_queue_max": {"all_at_once": a.get("queue_max"), "in_waves_full_compliance": w.get("queue_max"),
                                  "coupons_only_expected": e.get("queue_max")},
            "clear_min": {"all_at_once": a.get("clear_min"), "in_waves": w.get("clear_min")},
            "max_hold_min": (x.get("params") or {}).get("max_hold_min"),
            "simulated": True, "note": "모의 계산(관객 전원이 한 역으로 간다는 스트레스 시나리오). 출구 위치는 건물 윤곽으로 잡은 근삿값."}


def _uptake_fn(ctx: Ctx):
    try:
        return ctx.st.engine.func("exitwave", "accept_prob")
    except Exception:  # noqa: BLE001 — 엔진에 없으면 다른 금액 표만 뺀다
        return None


def t_coupon_effect(ctx: Ctx, inp: dict) -> dict:
    x = ctx.exit_raw()
    secs = [s for s in (x.get("sections") or []) if s.get("coupon")]
    if not secs:
        ctx.step("쿠폰 계산을 봤어요", "쿠폰 구역 없음")
        return {"coupon_sections": 0, "note": "이 행사 계산에는 쿠폰을 주는 구역이 없어요."}
    people = sum(int(s.get("size") or 0) for s in secs)
    val = int(secs[0]["coupon"]["value_won"])
    up = float(secs[0]["coupon"]["expected_uptake"])
    people_r = int(round(people, -2))
    takers = int(round(people * up, -1))
    direct = people_r - takers
    budget = x.get("coupon_budget_expected_won")
    fn = _uptake_fn(ctx)
    alts = []
    if fn is not None:
        for v in (2000, 3000, 4000, 5000):
            p = fn(v)
            alts.append({"coupon_won": v, "uptake_pct": int(round(p * 100)), "to_alleys": int(round(people * p, -1))})
    asked = inp.get("amount_won")
    asked_row = None
    if fn is not None and isinstance(asked, (int, float)) and 0 < asked <= 50000:
        p = fn(asked)
        asked_row = {"coupon_won": int(asked), "uptake_pct": int(round(p * 100)), "to_alleys": int(round(people * p, -1))}
    ctx.tables["coupon_effect"] = {"cols": ["쿠폰 금액", "받아들이는 비율", "골목으로 가는 사람"],
                                   "rows": [[f"{r['coupon_won']:,}원", f"{r['uptake_pct']}%", f"약 {r['to_alleys']:,}명"] for r in alts]}
    ctx.bars["coupon_effect"] = {"left_label": "골목으로", "left": takers, "right_label": "바로 역으로", "right": direct}
    ctx.step("쿠폰 계산을 봤어요", f"{len(secs)}개 구역, {val:,}원")
    ctx.source("쿠폰 수용률(고베 설문 참고 가정)")
    return {"unit": "원(금액). 할인율(%)로는 계산하지 않아요.", "coupon_won": val, "coupon_sections": len(secs),
            "sections": [_sec_no(s.get("id")) for s in secs], "alleys": [s["coupon"].get("alley_name") for s in secs],
            "people_in_coupon_sections": people_r, "uptake_pct": int(round(up * 100)), "to_alleys": takers,
            "straight_to_station": direct, "expected_spend_won": budget, "expected_spend_text": won_man(budget) if budget else None,
            "other_amounts": alts, "asked_amount": asked_row,
            "note": "수용률 = 고베 설문 '500엔 이하 보상에 65% 납득'을 참고한 가정(모의)."}


def t_late_release(ctx: Ctx, inp: dict) -> dict:
    """구역 하나를 delay_min 분 늦게 내보낼 때 막차와 겹치는지(시간표 기준)."""
    import datetime as dt
    x = ctx.exit_raw()
    want = int(inp.get("section") or 0)
    delay = max(0, min(int(inp.get("delay_min") or (x.get("params") or {}).get("max_hold_min") or 60), 180))
    sec = next((s for s in x.get("sections") or [] if re.search(rf"\D{want}$", "S" + str(s.get("id"))[1:]) or str(s.get("id")) == f"S{want}"), None)
    st = x.get("station") or {}
    lasts = sorted([t for t in st.get("last_trains") or [] if t.get("time")], key=lambda t: t["time"])
    ctx.step("막차 시간표를 봤어요", f"{st.get('name') or ''}역 {'·'.join(st.get('lines') or [])}호선")
    ctx.source("막차 시간표")
    if not sec:
        return {"error": f"{want}구역이 계산에 없어요. 구역은 1~{len(x.get('sections') or [])}구역이에요."}
    rel = dt.datetime.fromisoformat(sec["release_time"])
    late = rel + dt.timedelta(minutes=delay)
    arrive = late + dt.timedelta(minutes=math.ceil(float(sec.get("walk_min") or 0) + 8))  # 한 구역 퇴장 8분 + 도보
    first = lasts[0] if lasts else None
    gap = None
    if first:
        hh, mm = map(int, first["time"].split(":"))
        lt = rel.replace(hour=hh, minute=mm, second=0)
        if lt < rel - dt.timedelta(hours=6):
            lt += dt.timedelta(days=1)
        gap = int((lt - arrive).total_seconds() // 60)
    return {"section": _sec_no(sec["id"]), "people": sec.get("size"), "release": hhmm(sec["release_time"]),
            "delay_min": delay, "late_release": late.strftime("%H:%M"), "at_station_by": arrive.strftime("%H:%M"),
            "earliest_last_train": first, "minutes_to_spare": gap, "misses_last_train": (gap is not None and gap < 0),
            "last_trains": lasts, "note": "시간표 기준. 역 앞 줄이 생기면 몇 분 더 걸릴 수 있어요."}


def t_last_trains(ctx: Ctx, inp: dict) -> dict:
    name = (inp.get("station") or "").strip().removesuffix("역") or (ctx.event().get("station") or "종합운동장")
    d = ctx.get("/api/external/subway", station=name)
    tt = d.get("timetable") or {}
    lasts = sorted([t for t in tt.get("last_trains") or [] if t.get("time")], key=lambda t: t["time"])
    ctx.tables["last_trains"] = {"cols": ["방향", "막차"], "rows": [[f"{t.get('to')} 방면", t["time"]] for t in lasts]}
    ctx.step("막차 시간표를 봤어요", f"{name}역")
    ctx.source("막차 시간표")
    return {"station": name, "lines": tt.get("lines"), "last_trains": lasts,
            "realtime_arrivals_available": not d.get("fallback"),
            "note": "막차는 저장된 시간표 값. 실시간 도착정보는 키가 없어 받지 못해요." if d.get("fallback") else None}


def _places(ctx: Ctx) -> list[dict]:
    if "places" not in ctx._cache:
        area = os.environ.get("NCHALO_ORG_AREA") or "jamsil"
        ctx._cache["places"] = ctx.get("/api/places", area=area, when=None, scale="area_night") or []
    return ctx._cache["places"]


def t_busiest_places(ctx: Ctx, inp: dict) -> dict:
    n = max(1, min(int(inp.get("n") or 5), 10))
    rows = [p for p in _places(ctx) if (p.get("congestion") or {}).get("people_est") is not None]
    rows.sort(key=lambda p: -p["congestion"]["people_est"])
    top = rows[:n]
    as_of = hhmm((top[0]["congestion"] or {}).get("t")) if top else None
    ctx.tables["busiest_places"] = {"cols": ["거점", "예상 인원", "붐빔"],
                                    "rows": [[p["name"], f"{int(round(p['congestion']['people_est'], -2)):,}명",
                                              p["congestion"].get("level") or "—"] for p in top]}
    ctx.step("거점 예측을 봤어요", f"{len(rows)}곳")
    ctx.source("거점 혼잡 예측(모델)", as_of)
    return {"places": [{"name": p["name"], "code": p["code"], "people_est": int(round(p["congestion"]["people_est"], -2)),
                        "level": p["congestion"].get("level")} for p in top],
            "as_of": as_of, "simulated": True, "note": "모델 예측 인원(100명 단위 반올림). 실측 아님."}


def t_realtime_place(ctx: Ctx, inp: dict) -> dict:
    q = re.sub(r"\s+", "", str(inp.get("place") or ""))
    pl = _places(ctx)
    hit = next((p for p in pl if p.get("code") == q.upper()), None) or next(
        (p for p in pl if q and (q in re.sub(r"\s+", "", p["name"]) or re.sub(r"\s+", "", p["name"]) in q)), None)
    if not hit:
        return {"error": "그 이름의 거점을 찾지 못했어요.", "known": [p["name"] for p in pl][:12]}
    d = ctx.async_get("/api/realtime/{code}", code=hit["code"], scale="area_night")
    c = d.get("congestion") or {}
    pop = d.get("population") or {}
    t = hhmm(c.get("time") or c.get("t"))
    ctx.step("실시간 도시데이터를 봤어요", hit["name"])
    ctx.source("서울 실시간 도시데이터" if d.get("simulated") is False else "거점 혼잡 예측(모델)", t)
    return {"place": hit["name"], "level": c.get("level"), "people_min": pop.get("min"), "people_max": pop.get("max"),
            "people_est": c.get("people_est") or pop.get("estimate"), "as_of": t, "measured": d.get("simulated") is False,
            "note": None if d.get("simulated") is False else "실측 키가 없어 모델 예측값이에요."}


def t_data_status(ctx: Ctx, inp: dict) -> dict:
    ext = getattr(ctx.app.state, "external", None)
    keys = {}
    try:
        keys = (ext.status() or {}).get("keys") or {}
    except Exception:  # noqa: BLE001
        pass
    ctx.step("외부 자료 상태를 봤어요", "")
    ctx.source("외부 API 키 상태")
    return {"live_platform_counts": False, "weather": bool(keys.get("DATA_GO_KR_KEY")),
            "subway_realtime_arrivals": bool(keys.get("SEOUL_SUBWAY_API_KEY")), "citydata_realtime": bool(keys.get("SEOUL_API_KEY")),
            "instead": [{"what": "예측한 역 앞 대기 줄·퇴장 계산", "screen": "exit"},
                        {"what": "30분 단위 승하차·서울 열린데이터광장", "screen": "live"}],
            "note": "승강장 실제 인원은 이 서버에 자료 자체가 없어요. 날씨는 이 상담의 도구가 아니에요."}


@dataclass
class Tool:
    name: str
    desc: str
    props: dict
    fn: Callable[[Ctx, dict], dict]
    screen: str | None

    def definition(self) -> dict:
        return {"name": self.name, "description": self.desc,
                "input_schema": {"type": "object", "properties": self.props, "additionalProperties": False}}


TOOLS = [
    Tool("event_info", "오늘(없으면 가장 가까운 다음 밤) 행사: 이름·장소·끝나는 시각·예상 관객·같은 밤 다른 행사.", {}, t_event_info, "tonight"),
    Tool("exit_plan", "퇴장 파동 계산: 구역별 퇴장 시각·출구·인원, 출구별 몰리는 시각과 인원, 역 처리량, 한꺼번에/나눠서/쿠폰만 역 앞 최대 줄, 줄 빠지는 시간.",
         {}, t_exit_plan, "exit"),
    Tool("coupon_effect", "늦게 나가는 구역에 주는 골목 쿠폰 효과(원 단위): 받아들이는 비율, 골목으로 가는 사람, 예상 지출, 다른 금액일 때. "
         "할인율(%)이 아니라 금액으로만 계산한다.", {"amount_won": {"type": "integer", "description": "물어본 쿠폰 금액(원). 없으면 빼기"}},
         t_coupon_effect, "discount"),
    Tool("late_release_check", "구역 하나를 몇 분 늦게 내보내면 막차와 겹치는지(시간표 기준).",
         {"section": {"type": "integer", "description": "구역 번호(1부터)"}, "delay_min": {"type": "integer", "description": "늦추는 분. 없으면 최대 대기(60분)"}},
         t_late_release, "exit"),
    Tool("last_trains", "역 막차 시간표(방향별). 실시간 도착은 키가 없으면 없다.", {"station": {"type": "string", "description": "역 이름. 없으면 행사장 역"}},
         t_last_trains, "dissolve"),
    Tool("busiest_places", "지금 사람이 많은 거점(모델 예측 인원 순).", {"n": {"type": "integer", "description": "몇 곳(기본 5)"}},
         t_busiest_places, "live"),
    Tool("realtime_place", "거점 한 곳의 지금 붐빔·인원(실시간 도시데이터, 없으면 예측).", {"place": {"type": "string", "description": "거점 이름 또는 POI 코드"}},
         t_realtime_place, "live"),
    Tool("data_status", "자료가 없는 질문(승강장 실제 인원, 날씨, 실시간 도착 등)에 답하기 전에 무엇이 없고 대신 무엇을 볼 수 있는지 확인.",
         {}, t_data_status, None),
]
BY_NAME = {t.name: t for t in TOOLS}

SYSTEM = """너는 N차로 정책 콘솔의 운영 상담이다. 행사 주최사 운영자가 오늘 밤 퇴장·인력·쿠폰·막차·혼잡을 묻는다.
규칙:
1. 숫자는 도구 결과에 있는 값만 쓴다. 계산하거나 추정한 새 숫자를 만들지 않는다. 도구에 없으면 그 숫자는 말하지 않는다.
2. 자료가 없으면(승강장 실제 인원, 날씨, 실시간 도착 등) data_status 를 보고 '자료가 없어서 답할 수 없다'고 말한 뒤 대신 볼 화면을 알려 준다. 추정치를 실제처럼 말하지 않는다.
3. 질문 전제가 엔진과 다르면 먼저 바로잡는다. 예: 쿠폰·할인을 %로 물으면 '할인은 비율이 아니라 금액으로 계산해요'로 시작하고 원 단위로 답한다.
4. 너는 조언만 한다. 보냈다·배정했다·알렸다처럼 실제로 무언가를 한 것처럼 말하지 않는다.
5. 한국어 존댓말(~해요). 첫 문장에 결론. 2~3문장, 200자 이내. 영어·이모지 금지.
6. 도구를 다 본 뒤 마지막 답은 아래 JSON 한 개만 text 로 낸다(코드 블록 없이):
{"answer_ko": "...", "table_from": "<표로 보일 도구 이름 또는 null>", "screens": ["exit"|"discount"|"live"|"dissolve"|"tonight"|"ops"|"frontier"], "declined": false}
declined 는 자료가 없어 답하지 못했을 때 true."""


# =========================================================================== 숫자 검사
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums_in(v: Any, out: set) -> None:
    if isinstance(v, bool) or v is None:
        return
    if isinstance(v, (int, float)):
        f = float(v)
        for x in (f, f * 100, f / 10000, f / 1000, f / 100):
            out.add(round(x)); out.add(round(x, 1))
            out.add(round(x, -1)); out.add(round(x, -2))
        return
    if isinstance(v, str):
        for m in NUM_RE.findall(v):
            _nums_in(float(m.replace(",", "")), out)
        return
    if isinstance(v, dict):
        for x in v.values():
            _nums_in(x, out)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _nums_in(x, out)


def unverified_numbers(text: str, evidence: list, question: str) -> list[str]:
    ok_set: set = set()
    _nums_in(evidence, ok_set)
    _nums_in(question, ok_set)
    bad = []
    for m in NUM_RE.findall(text or ""):
        f = float(m.replace(",", ""))
        if f <= 12 and f == int(f):  # 구역 번호·개수 같은 작은 정수
            continue
        if f not in ok_set and round(f) not in ok_set and round(f, 1) not in ok_set:
            bad.append(m)
    return bad


# =========================================================================== 규칙 답(키 없음·실패·숫자 검사 실패)
NO_DATA_RE = re.compile(r"승강장|플랫폼|날씨|비\s*와|비가|눈\s*와|기온|우산|실제로\s*몇|cctv|CCTV|실시간\s*도착")
COUPON_RE = re.compile(r"쿠폰|할인|%|퍼센트|프로")
LATE_RE = re.compile(r"(\d)\s*구역.*(늦|막차)|막차\s*놓")
EXIT_RE = re.compile(r"출구|인력|배치|안내\s*요원|어디에\s*(사람|인력)|퇴장")
BUSY_RE = re.compile(r"붐비|많은\s*(곳|거점)|혼잡|사람\s*많")
LAST_RE = re.compile(r"막차|지하철|열차")
EVENT_RE = re.compile(r"행사|공연|경기")


def route_rule(q: str) -> str:
    if NO_DATA_RE.search(q):
        return "no_data"
    if LATE_RE.search(q):
        return "late"
    if COUPON_RE.search(q):
        return "coupon"
    if EXIT_RE.search(q):
        return "exit"
    if BUSY_RE.search(q):
        return "busy"
    if LAST_RE.search(q):
        return "last"
    if EVENT_RE.search(q):
        return "event"
    return "unknown"


def rule_answer(ctx: Ctx, q: str, kind: str | None = None) -> dict:
    kind = kind or route_rule(q)
    try:
        return _rule_answer(ctx, q, kind)
    except (KeyError, TypeError, IndexError, ValueError):
        failed = next((r.get("error") for r in ctx.results if isinstance(r, dict) and r.get("error")), None)
        return {"answer_ko": f"자료를 읽지 못해 답하지 않을게요{f'({failed})' if failed else ''}. 화면에서 직접 확인해 주세요.",
                "declined": True, "screens": ["tonight"]}


def _short(name: str) -> str:
    """거점 이름에서 묻는 말에 나올 만한 앞부분: '잠실새내역' → '잠실새내', '잠실롯데타워·석촌호수' → '잠실롯데타워'."""
    n = re.sub(r"\s+", "", str(name or "").split("·")[0])
    return n[:-1] if n.endswith("역") and len(n) > 2 else n


def _rule_answer(ctx: Ctx, q: str, kind: str) -> dict:
    if kind == "no_data":
        d = run(ctx, "data_status", {})
        what = "날씨" if re.search(r"날씨|비|눈|기온|우산", q) else ("실시간 도착" if "도착" in q else "실시간 승강장 인원")
        return {"answer_ko": f"{what} 자료가 없어서 이 질문에는 답할 수 없어요.",
                "detail_ko": "지금 서버에는 이 자료를 받는 키가 없어요. 추정한 숫자를 실제처럼 말하지 않아요." if what != "날씨"
                else "이 상담은 날씨 자료를 읽지 않아요. 추정한 숫자를 실제처럼 말하지 않아요.",
                "instead": [{"what": i["what"], **link(i["screen"], SCREENS[i["screen"]])} for i in d["instead"]],
                "declined": True, "screens": []}
    if kind == "coupon":
        m = re.search(r"([\d,]+)\s*원", q)
        amt = int(m.group(1).replace(",", "")) if m else None
        d = run(ctx, "coupon_effect", {"amount_won": amt} if amt else {})
        if not d.get("coupon_sections"):
            return {"answer_ko": d["note"], "screens": ["discount"]}
        lead = "할인은 비율이 아니라 금액으로 계산해요. " if re.search(r"%|퍼센트|프로", q) else ""
        a = d.get("asked_amount")
        if a and a["coupon_won"] != d["coupon_won"]:
            body = (f"늦게 나가는 {d['coupon_sections']}개 구역 {d['people_in_coupon_sections']:,}명에게 {a['coupon_won']:,}원 쿠폰을 주면 "
                    f"약 {a['to_alleys']:,}명이 골목에 들렀다 가요(수용률 {a['uptake_pct']}%).")
            bar = {"left_label": "골목으로", "left": a["to_alleys"], "right_label": "바로 역으로",
                   "right": d["people_in_coupon_sections"] - a["to_alleys"]}
        else:
            body = (f"늦게 나가는 {d['coupon_sections']}개 구역 {d['people_in_coupon_sections']:,}명에게 {d['coupon_won']:,}원 쿠폰을 주면 "
                    f"약 {d['to_alleys']:,}명이 골목에 들렀다 가요.")
            bar = ctx.bars.get("coupon_effect")
        alt = next((r for r in d["other_amounts"] if r["coupon_won"] == 3000), None)
        extra = f"3,000원이면 수용률이 {d['uptake_pct']}%에서 {alt['uptake_pct']}%로 올라요." if alt and d["coupon_won"] == 2000 else None
        return {"answer_ko": lead + body, "bar": bar, "detail_ko": extra, "screens": ["discount"],
                "source_note": f"예상 지출 {d['expected_spend_text']}" if d.get("expected_spend_text") else None}
    if kind == "late":
        m = re.search(r"(\d)\s*구역", q)
        dm = re.search(r"(\d+)\s*분", q)
        run(ctx, "event_info", {})
        d = run(ctx, "late_release_check", {"section": int(m.group(1)) if m else 0, **({"delay_min": int(dm.group(1))} if dm else {})})
        if d.get("error"):
            return {"answer_ko": d["error"], "screens": ["exit"]}
        lt = d.get("earliest_last_train") or {}
        if d["misses_last_train"]:
            ans = (f"{d['section']} {d['people']:,}명을 {d['delay_min']}분 늦추면 {d['late_release']}에 나가 첫 막차({lt.get('to')} 방면 {lt.get('time')})를 "
                   f"놓칠 수 있어요.")
        else:
            ans = (f"시간표로는 막차를 놓치는 사람이 없어요. {d['section']}은 {d['release']}에 나가고, 최대 {d['delay_min']}분 늦춰도 "
                   f"{d['at_station_by']}쯤 역에 닿아요. 첫 막차는 {lt.get('to')} 방면 {lt.get('time')}이에요.")
        ctx.tables["late_release_check"] = {"cols": ["방향", "막차"], "rows": [[f"{t.get('to')} 방면", t["time"]] for t in d["last_trains"]]}
        return {"answer_ko": ans, "table_from": "late_release_check", "detail_ko": d["note"], "screens": ["exit"]}
    if kind == "exit":
        run(ctx, "event_info", {})
        d = run(ctx, "exit_plan", {})
        ex = d["exits"]
        if not ex:
            return {"answer_ko": "퇴장 계산을 받지 못했어요.", "screens": ["exit"]}
        g = ex[0]
        rest = [f"{josa(h['exit'].replace(' 출입구', ''), '은는')} {h['first']}부터" for h in ex[1:3]]
        ans = (f"{g['exit']}예요. {g['first']}에 {'·'.join(s.replace('구역', '') for s in g['sections'])}구역 {g['people']:,}명이 "
               f"한꺼번에 이 출구로 나가요." + (f" {', '.join(rest)} 몰려요." if rest else ""))
        return {"answer_ko": ans, "table_from": "exit_plan",
                "detail_ko": "출구 위치는 건물 윤곽으로 잡은 근삿값이에요." if d.get("exit_location_approx") else None, "screens": ["exit"]}
    if kind == "busy":
        d = run(ctx, "busiest_places", {"n": 5})
        if not d["places"]:
            return {"answer_ko": "거점 예측을 받지 못했어요.", "screens": ["live"]}
        p = d["places"][0]
        return {"answer_ko": f"{josa(p['name'])} 가장 붐벼요. 예상 약 {p['people_est']:,}명이에요(모델 예측).",
                "table_from": "busiest_places", "screens": ["live"]}
    if kind == "last":
        d = run(ctx, "last_trains", {})
        if not d["last_trains"]:
            return {"answer_ko": "막차 시간표를 찾지 못했어요.", "screens": ["dissolve"]}
        f = d["last_trains"][0]
        return {"answer_ko": f"{d['station']}역 첫 막차는 {f['to']} 방면 {f['time']}이에요.", "table_from": "last_trains",
                "detail_ko": d.get("note"), "screens": ["dissolve"]}
    if kind == "event":
        d = run(ctx, "event_info", {})
        return {"answer_ko": f"{josa(d['title'])} {d['venue']}에서 {d['end']}에 끝나요."
                             + (f" 예상 관객은 {d['attendance']:,}명이에요." if d.get("attendance") else ""),
                "table_from": "event_info", "screens": ["tonight"]}
    place = next((p for p in _places(ctx) if _short(p["name"]) and _short(p["name"]) in re.sub(r"\s+", "", q)), None)
    if place:
        d = run(ctx, "realtime_place", {"place": place["code"]})
        if not d.get("error"):
            if d.get("people_min") and d.get("people_max"):
                ppl = f"약 {d['people_min']:,}~{d['people_max']:,}명"
            elif d.get("people_est"):
                ppl = f"약 {int(round(d['people_est'], -2)):,}명"
            else:
                ppl = None
            return {"answer_ko": f"{josa(d['place'], '은는')} 지금 붐빔 단계가 '{d.get('level') or '—'}'예요." + (f" {ppl}이 있는 것으로 {'집계돼요' if d.get('measured') else '예측돼요'}." if ppl else ""),
                    "detail_ko": d.get("note"), "screens": ["live"]}
    return {"answer_ko": "이 질문은 지금 있는 자료로 답하기 어려워요. 퇴장 시각·출구 인력·쿠폰 효과·막차·붐비는 거점을 물어봐 주세요.",
            "declined": True, "screens": ["tonight"]}


# =========================================================================== 실행
def run(ctx: Ctx, name: str, inp: dict) -> dict:
    tool = BY_NAME[name]
    t0 = time.monotonic()
    try:
        out = tool.fn(ctx, inp or {})
        okk = "error" not in out
    except ApiError as e:
        out, okk = {"error": e.error if hasattr(e, "error") else str(e)}, False
    except Exception as e:  # noqa: BLE001
        log.warning("console ai tool %s 실패: %s", name, type(e).__name__)
        out, okk = {"error": "자료를 읽지 못했어요."}, False
    ctx.calls.append({"name": name, "ok": okk, "ms": int((time.monotonic() - t0) * 1000)})
    ctx.results.append(out)
    return out


def _parse_final(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("answer_ko"), str) else None


ACT_RE = re.compile(r"(보냈|배정했|알렸|발송했|전송했|적용했)")


def ai_answer(ctx: Ctx, ai: Any, q: str) -> dict | None:
    """Claude 경로. 실패·숫자 검사 실패면 None(규칙 답으로)."""
    if ai is None or not ai.enabled():
        return None
    if ai.spend_gate():
        return None
    messages: list[dict] = [{"role": "user", "content": q}]
    end = time.monotonic() + DEADLINE
    for rnd in range(MAX_ROUNDS + 1):
        remaining = end - time.monotonic()
        if remaining < 2:
            return None
        kw: dict[str, Any] = {"max_tokens": MAX_TOKENS, "system": [{"type": "text", "text": SYSTEM}],
                              "tools": [t.definition() for t in TOOLS], "messages": messages,
                              "output_config": {"effort": "low"}}
        if rnd == MAX_ROUNDS:
            kw["tool_choice"] = {"type": "none"}
        try:
            resp = ai.create("console_ask", model=ai.model, timeout=min(CALL_TIMEOUT, remaining), **kw)
        except AiCallError as e:
            log.info("console ai 대체: %s", e.reason)
            return None
        content = list(getattr(resp, "content", None) or [])
        stop = getattr(resp, "stop_reason", None)
        if stop == "refusal":
            return None
        messages.append({"role": "assistant", "content": content})
        uses = [b for b in content if _btype(b) == "tool_use"]
        if stop == "tool_use" and uses:
            results = []
            for b in uses:
                name = _battr(b, "name", "")
                if name not in BY_NAME:
                    out = {"error": "없는 도구"}
                else:
                    out = run(ctx, name, _battr(b, "input", {}) or {})
                results.append({"type": "tool_result", "tool_use_id": _battr(b, "id", ""),
                                "content": json.dumps(to_jsonable(out), ensure_ascii=False)[:6000]})
            messages.append({"role": "user", "content": results})
            continue
        final = _parse_final(_answer_text(content))
        if not final:
            return None
        text = final["answer_ko"].strip()
        if not text or ACT_RE.search(text):
            return None
        bad = unverified_numbers(text, ctx.results, q)
        if bad:
            log.info("console ai 숫자 검사 실패(%d개) → 규칙 답", len(bad))
            return None
        tf = final.get("table_from")
        return {"answer_ko": text, "table_from": tf if tf in ctx.tables else None,
                "screens": [s for s in (final.get("screens") or []) if s in SCREENS][:2],
                "declined": bool(final.get("declined"))}
    return None


def answer(ctx: Ctx, ai: Any, body: AskBody, demo: bool) -> dict:
    q = body.question.strip()
    out = ai_answer(ctx, ai, q)
    mode = "ai"
    if out is None:
        mode = "rule"
        ctx.sources.clear(); ctx.tables.clear(); ctx.bars.clear(); ctx.results.clear()
        out = rule_answer(ctx, q)
    tf = out.get("table_from")
    screens = out.get("screens") or []
    if not screens:  # 쓴 도구의 화면
        screens = [BY_NAME[c["name"]].screen for c in ctx.calls if BY_NAME[c["name"]].screen][-1:]
    links = [link(s) for s in dict.fromkeys(screens) if s in SCREENS]
    res = {"answer_ko": commas(out["answer_ko"]), "links": links,
           "sources": [{"name": n, "as_of": a} for n, a in ctx.sources.items()],
           "declined": bool(out.get("declined")), "mode": mode, "demo": demo,
           "tools": [c["name"] for c in ctx.calls]}
    if tf and tf in ctx.tables:
        res["table"] = ctx.tables[tf]
    bar = out.get("bar") or (ctx.bars.get("coupon_effect") if "coupon_effect" in res["tools"] and mode == "ai" else None)
    if bar:
        res["bar"] = bar
    for k in ("detail_ko", "instead", "source_note"):
        if out.get(k):
            res[k] = out[k]
    return res


# =========================================================================== 라우트
def register_console_ai_routes(app: FastAPI, deps: Any, store: Any) -> None:
    from .booking import ORG_COOKIE, ORG_DEMO, auth_row
    per_min = max(float(os.environ.get("CONSOLE_AI_RATE_PER_MIN") or 10), 1.0)
    limiter = TokenBucketLimiter(RateLimitConfig(capacity=per_min, refill_per_sec=per_min / 60.0, costs={},
                                                 ip_capacity=per_min * 3, ip_refill_per_sec=per_min * 3 / 60.0))
    app.state.console_ai_limiter = limiter
    glim = getattr(app.state, "limiter", None)
    if glim is not None:
        glim.config.costs.setdefault(ASK_PATH, 1.0)

    def gate(request: Request) -> bool:
        r = auth_row(store, request, "org", ORG_COOKIE)
        if not r:
            raise ApiError(403, "주최사 콘솔 로그인이 필요해요.")
        tok = request.cookies.get(ORG_COOKIE) or ""
        sess = "cxai:" + hashlib.sha256(tok.encode()).hexdigest()[:16]
        _, ip = request_client(request.scope)
        allowed, retry, which = limiter.take_client(sess, ip, 1.0)
        if not allowed:
            secs = max(1, int(retry + 0.999))
            raise ApiError(429, "AI 상담 요청이 너무 많아요. 잠시 뒤 다시 물어봐 주세요.",
                           {"retry_after_sec": secs, "scope": "console-ai"}, headers={"Retry-After": str(secs)})
        return r["role"] == ORG_DEMO

    @app.post(ASK_PATH)
    async def console_ask(body: AskBody, request: Request, stream: int = 0):
        demo = gate(request)
        loop = asyncio.get_running_loop()
        ai = getattr(app.state, "ai", None)

        def work(emit=None) -> dict:
            ctx = Ctx(app=app, request=request, loop=loop, st=deps.st, event_id=body.event_id, emit=emit)
            return answer(ctx, ai, body, demo)

        if stream:
            return stream_response(lambda emit: work(emit))
        return ok(await run_in_threadpool(work))
