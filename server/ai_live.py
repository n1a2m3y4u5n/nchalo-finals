"""AI 채팅 실시간 진행(#378): 컨시어지가 도구를 부르고 생각하는 과정을 화면에 한 줄씩 보낸다.

POST /api/concierge/stream 은 /api/concierge 와 같은 요청을 받아 text/event-stream 으로 다음 사건을 보낸다.
  {"type": "tool_start", "id", "name", "label"}            도구(또는 모델 차례)를 시작함
  {"type": "tool_done", "id", "name", "label", "summary", "ok"}  끝남. summary 는 짧은 결과("후보 3개"), 없으면 ""
  {"type": "thinking", "text"}                              모델 생각 요약의 짧은 한국어 발췌(있을 때만)
  {"type": "answer", "data": {...}}                         /api/concierge 응답 본문과 똑같다
  {"type": "error", "status", "error", "detail"}            429 등. 화면은 /api/concierge 실패와 같이 다룬다
이 모듈은 ai.py 를 import 하지 않는다(순환 방지). 라우트는 ai.register_ai_routes 가 붙인다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Callable

from fastapi.responses import StreamingResponse

from .errors import ApiError
from .jsonutil import to_jsonable

log = logging.getLogger("nchalo.ai")

CONCIERGE_STREAM_PATH = "/api/concierge/stream"
STREAM_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}

# 도구 이름 → (하는 중, 끝남). web/js/ai-trace.js 의 13개 이름과 같은 도구들
STEP_LABELS: dict[str, tuple[str, str]] = {
    "parse_request": ("요청을 읽는 중", "요청을 읽었어요"),
    "plan_packages": ("동선을 짜는 중", "동선을 짰어요"),
    "forecast_congestion": ("혼잡도를 예측하는 중", "혼잡도를 예측했어요"),
    "run_course": ("러닝 코스를 만드는 중", "러닝 코스를 만들었어요"),
    "list_alleys": ("근처 골목과 가게를 찾는 중", "근처 골목과 가게를 찾았어요"),
    "list_events": ("공연 일정을 찾는 중", "공연 일정을 찾았어요"),
    "simulate_dispersion": ("분산 효과를 계산하는 중", "분산 효과를 계산했어요"),
    "get_weather": ("오늘 밤 날씨를 확인하는 중", "날씨를 확인했어요"),
    "subway_arrivals": ("막차 시간을 확인하는 중", "막차 시간을 확인했어요"),
    "web_search": ("웹에서 찾아보는 중", "웹에서 찾아봤어요"),
    "get_my_itinerary": ("내 일정을 확인하는 중", "내 일정을 확인했어요"),
    "replan_remaining": ("남은 일정을 다시 짜는 중", "남은 일정을 다시 짰어요"),
    "compare_modes": ("이동 수단을 비교하는 중", "이동 수단을 비교했어요"),
    # 모델 차례(도구가 아님): 첫 차례는 질문 읽기, 그다음은 받은 결과 살피기
    "model": ("질문을 읽고 생각하는 중", "생각을 정리했어요"),
    "model_more": ("받은 결과를 살펴보는 중", "결과를 살펴봤어요"),
}


def step_label(name: str, done: bool = False) -> str:
    pair = STEP_LABELS.get(str(name)) or STEP_LABELS.get(str(name).lower())
    if not pair:
        return "계산을 마쳤어요" if done else "계산하는 중"
    return pair[1] if done else pair[0]


def emit_to(emit: Callable[[dict], None] | None, ev: dict) -> None:
    """emit 이 없으면 아무것도 하지 않는다. 화면 전송 실패가 답 계산을 막지 않게 예외를 삼킨다."""
    if emit is None:
        return
    try:
        emit(ev)
    except Exception:  # noqa: BLE001
        log.debug("live emit 실패", exc_info=True)


def _count(v: Any) -> int | None:
    return len(v) if isinstance(v, list) else None


def tool_summary(name: str, result: Any) -> str:
    """도구 결과 → 화면에 붙일 짧은 한국어 꼬리("후보 3개"). 모르는 모양이면 ""."""
    try:
        if name == "plan_packages":
            pk = result.get("packages") if isinstance(result, dict) else result
            n = _count(pk)
            return f"후보 {n}개" if n else ""
        if name == "list_alleys":
            n = _count(result.get("alleys") if isinstance(result, dict) else result)
            return f"{n}곳" if n else ""
        if name == "list_events":
            n = _count(result.get("events") if isinstance(result, dict) else result)
            return f"{n}건" if n else ""
        if name == "get_weather" and isinstance(result, dict):
            t, s = result.get("temp_c") or result.get("temp"), result.get("sky") or result.get("summary")
            bits = [str(s)] if isinstance(s, str) and len(s) < 16 else []
            if isinstance(t, (int, float)):
                bits.append(f"{round(t)}도")
            return " ".join(bits)
        if name == "subway_arrivals" and isinstance(result, dict):
            for k in ("last_train", "last_train_time", "last"):
                v = result.get(k)
                if isinstance(v, str) and re.match(r"^\d{1,2}:\d{2}", v):
                    return f"막차 {v[:5]}"
                if isinstance(v, dict):
                    hhmm = v.get("time") or v.get("depart") or v.get("hhmm")
                    if isinstance(hhmm, str) and re.match(r"^\d{1,2}:\d{2}", hhmm):
                        return f"막차 {hhmm[:5]}"
        if isinstance(result, list):
            return f"{len(result)}건" if result else ""
    except Exception:  # noqa: BLE001
        return ""
    return ""


_HANGUL = re.compile(r"[가-힣]")
_SENT = re.compile(r"(?<=[.!?。])\s+|\n+")


def thinking_excerpt(texts: list[str], limit: int = 120) -> str:
    """생각 요약 → 화면용 한두 문장. 한국어가 아니면(영어 요약) 보이지 않는다. JSON·코드 같은 줄은 뺀다."""
    raw = " ".join(t.strip() for t in texts if isinstance(t, str) and t.strip())
    if not raw or not _HANGUL.search(raw):
        return ""
    out = []
    for s in _SENT.split(raw):
        s = re.sub(r"[*_`#>]+", "", s).strip()
        if not s or s[0] in "{[" or not _HANGUL.search(s) or len(_HANGUL.findall(s)) < len(s) * 0.25:
            continue
        out.append(s)
        if len(" ".join(out)) >= limit * 0.6 or len(out) >= 2:
            break
    text = " ".join(out)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def sse(ev: dict) -> str:
    return "data: " + json.dumps(to_jsonable(ev), ensure_ascii=False, separators=(",", ":")) + "\n\n"


def stream_response(work: Callable[[Callable[[dict], None]], dict]) -> StreamingResponse:
    """work(emit) 를 스레드에서 돌리고, 그동안 emit 된 사건과 마지막 answer(또는 error)를 SSE 로 보낸다."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()

    def emit(ev: dict | None) -> None:
        loop.call_soon_threadsafe(q.put_nowait, ev)

    def run() -> None:
        try:
            emit({"type": "answer", "data": work(emit)})
        except ApiError as e:
            emit({"type": "error", "status": e.status_code, "error": e.error, "detail": e.extra,
                  "retry_after": (e.headers or {}).get("Retry-After")})
        except Exception:  # noqa: BLE001
            log.exception("concierge stream 실패")
            emit({"type": "error", "status": 500, "error": "답을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.", "detail": None})
        finally:
            emit(None)

    task = loop.run_in_executor(None, run)

    async def gen():
        yield ": ok\n\n"  # 머리를 바로 내보낸다(프록시가 첫 바이트를 기다리지 않게)
        while True:
            try:
                ev = await asyncio.wait_for(q.get(), timeout=10)
            except asyncio.TimeoutError:
                yield ": ping\n\n"   # 긴 모델 차례 동안 연결 유지
                continue
            if ev is None:
                break
            yield sse(ev)
        await task

    return StreamingResponse(gen(), media_type="text/event-stream", headers=STREAM_HEADERS)
