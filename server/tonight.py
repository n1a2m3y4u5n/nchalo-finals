"""AI 컨시어지의 첫 턴 오프닝(#275): 아는 것을 짚고, "오늘 밤" 요약 카드를 주고, 시작 제안(빠른 답)을 낸다.

- 오프닝 = 사용자 말이 처음 한 번이고 아직 물어볼 조건이 남은 턴. 이미 조건이 다 모이면(한 문장에 다 말한 경우) 바로 계획으로 간다.
- 아는 것 = 앱이 보낸 값(행사 event_id·mode, 귀가지 home·home_name, 귀가 도착 희망 arrive_by)과 첫 문장에서 읽은 값.
- 카드/제안/문구는 서버가 모두 도구·자료로 만든다(Claude 경로와 규칙 경로가 같은 함수를 쓴다). Claude 는 컨텍스트 블록으로 받아 말로 풀 뿐이다.
- 카드 `tonight`: {"type","event":{name,end}|None,"weather":{kind,label,t,temp_c,feels_c}|None,
  "last_train":{station,line,direction,time}|None,"crowd":{level,label}|None}. 아는 게 하나도 없으면 카드를 만들지 않는다.
- 막차: engine.homeplan.last_ride(행사장 → 귀가지). 혼잡: engine.congestion.forecast(행사장 코드, 행사 종료 시각).
  엔진 함수가 없거나 실패하면 그 칸만 None.
- 제안은 2~3개: `ask.suggestions`(항상) + `ask.options`(그 질문에 따로 빠른 답이 없을 때). 제안을 누르면 그 문장이 사용자 말로 가고,
  조건 슬롯 읽기(slots.py)가 그대로 읽는다.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
from typing import Any

from .jsonutil import to_jsonable
from .schemas import now_kst
from .slots import QUESTIONS, SlotState, _what, _when, alcohol_free

log = logging.getLogger("nchalo.server")

KST = dt.timezone(dt.timedelta(hours=9))
MAX_SUGGESTIONS = 3
LEVEL_CODE = {"여유": "low", "보통": "normal", "약간 붐빔": "busy", "붐빔": "crowded"}
CROWD_LABEL = {"ko": {"low": "여유", "normal": "보통", "busy": "약간 붐빔", "crowded": "붐빔"},
               "en": {"low": "quiet", "normal": "moderate", "busy": "fairly busy", "crowded": "packed"}}
WX_LABEL = {"ko": {"rain": "비 예보", "snow": "눈 예보", "cold": "강추위", "heat": "폭염"},
            "en": {"rain": "Rain", "snow": "Snow", "cold": "Severe cold", "heat": "Heat"}}

# 규칙 경로의 오프닝 문장(ko 기준, 그 밖의 언어는 en). 문장마다 조사 문제가 없게 짧은 꼴로 쓴다.
TEXT = {
    "ko": {"hello": "안녕하세요, 오늘 밤 계획을 같이 짜 볼게요.",
           "looked": "탑승권 보고 오늘 밤을 미리 살펴봤어요.",
           "event": "{hm}에 끝나는 '{name}' 기준으로 볼게요.",
           "arrive": "{hm}까지 도착해야 하는 점도 반영할게요.",
           "home": "귀가는 {home} 방향으로 알고 있어요.",
           "last_train": "집 방향 막차는 {station}역 {time}발({direction}행)이에요.",
           "last_train_nodir": "집 방향 막차는 {station}역 {time}발이에요.",
           "crowd": "{venue} 주변은 종료 무렵 '{label}' 예상이에요.",
           "venue": "공연장", "home_default": "집"},
    "en": {"hello": "Hi, let's plan tonight together.",
           "looked": "I checked your ticket and looked at tonight ahead.",
           "event": "I'll plan around '{name}', which ends at {hm}.",
           "arrive": "I'll also keep in mind that you need to be there by {hm}.",
           "home": "I have you heading home toward {home}.",
           "last_train": "The last train toward home leaves {station} at {time} (to {direction}).",
           "last_train_nodir": "The last train toward home leaves {station} at {time}.",
           "crowd": "Around {venue} it should be '{label}' when the show lets out.",
           "venue": "the venue", "home_default": "home"},
}
SUGGEST = {
    "ko": {"indoor": {"rain": "비 안 맞는 실내 코스", "snow": "눈 피하는 실내 코스", "cold": "따뜻한 실내 코스",
                      "heat": "시원한 실내 코스"},
           "crowd": "붐비는 곳 피해서 한잔", "last": "막차 여유 있게 짧게", "quiet": "둘이서 조용한 술집",
           "easy": "가볍게 맛집 코스", "crowd_dry": "붐비는 곳 피해서 가볍게", "quiet_dry": "둘이서 조용한 카페"},
    "en": {"indoor": {"rain": "An indoor route out of the rain", "snow": "An indoor route out of the snow",
                      "cold": "A warm indoor route", "heat": "A cool indoor route"},
           "crowd": "Avoid the crowds", "last": "Short, with time to spare for the last train",
           "quiet": "A quiet bar for two", "easy": "An easy food route",
           "crowd_dry": "Avoid the crowds, keep it light", "quiet_dry": "A quiet cafe for two"},
}


def _t(table: dict, lang: str) -> dict:
    return table.get(lang) or table["en"]


# ---------------------------------------------------------------- 오프닝 판정
def user_turns(body: Any) -> int:
    return sum(1 for m in body.messages if m.role == "user" and m.content.strip())


def is_opening(body: Any, state: SlotState | None) -> bool:
    return state is not None and bool(state.missing) and user_turns(body) == 1


# ---------------------------------------------------------------- 아는 것
def _iso(t: dt.datetime) -> str:
    return t.astimezone(KST).replace(microsecond=0).isoformat()


def _parse(v: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=KST)


def hhmm(v: Any) -> str | None:
    """ISO 8601 또는 'HH:MM' → 'HH:MM'. 읽을 수 없으면 None."""
    s = str(v or "").strip()
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", s)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    t = _parse(s)
    return t.astimezone(KST).strftime("%H:%M") if t else None


def find_event(deps: Any, event_id: str | None, mode: str | None, external: Any = None) -> dict | None:
    st = deps.st
    events = [e for e in (st.store.get("events") or []) if isinstance(e, dict)]
    store = getattr(deps, "booking_store", None)
    demos: list[dict] = []
    if store is not None:
        try:
            from .booking import demo_events
            demos = demo_events(store, events)
        except Exception as e:  # noqa: BLE001 — 시연 행사는 있으면 쓰는 것
            log.info("tonight: 시연 행사 조회 실패 (%s)", type(e).__name__)
    if event_id:
        hit = next((e for e in demos + events if e.get("id") == event_id), None)
        if hit is None and external is not None:   # 서울시 문화행사·KOPIS 회차(서울 어디서나, #309)
            hit = (getattr(external, "kopis_events", None) or {}).get(event_id)
        return hit
    if mode == "event" and demos:
        return demos[0]  # 가장 늦게 끝나는 시연 행사(#62)
    return None


def home_of(body: Any, state: SlotState) -> tuple[dict | None, str | None]:
    """(귀가지 좌표 {lat,lng} | None, 이름 | None). 앱이 보낸 값이 먼저, 없으면 대화에서 읽은 값."""
    pt = body.home.model_dump() if getattr(body, "home", None) is not None else state.req.get("home")
    name = getattr(body, "home_name", None) or state.req.get("home_name")
    if isinstance(pt, dict) and isinstance(pt.get("lat"), (int, float)) and isinstance(pt.get("lng"), (int, float)):
        return {"lat": float(pt["lat"]), "lng": float(pt["lng"])}, name
    return None, name


def _event_of(deps: Any, body: Any, state: SlotState, external: Any = None) -> dict | None:
    return find_event(deps, body.event_id or state.req.get("event_id"), state.req.get("mode") or body.mode, external)


def _last_train(deps: Any, area: str | None, venue: dict | None, home: dict | None, t_ref: dt.datetime) -> dict | None:
    if not home or not area:
        return None
    if area == "auto":   # 핵심 3개 지역 밖 공연장(#309): 공연장 둘레 임시 지역을 쓴다(동선 계획이 같은 지역을 다시 쓴다). 못 만들면 막차 칸만 뺀다
        if not venue:
            return None
        try:
            area = deps.st.engine.call("anywhere", "ensure_temp_area", venue["lat"], venue["lng"])
        except Exception as e:  # noqa: BLE001
            log.info("tonight: 임시 지역 건너뜀 (%s)", type(e).__name__)
            return None
    point = venue if venue else (deps.area_center(area) if hasattr(deps, "area_center") else None)
    if not point:
        return None
    try:
        lr = deps.st.engine.call("homeplan", "last_ride", area, point, home, t_ref)
    except Exception as e:  # noqa: BLE001 — 막차는 요약의 한 칸일 뿐
        log.info("tonight: 막차 계산 건너뜀 (%s)", type(e).__name__)
        return None
    if not isinstance(lr, dict) or not lr.get("last_train"):
        return None
    lt = lr["last_train"]
    time_s = lt.astimezone(KST).strftime("%H:%M") if isinstance(lt, dt.datetime) else hhmm(lt)
    lines = lr.get("lines")
    line = ",".join(str(x) for x in lines) if isinstance(lines, (list, tuple)) else (str(lines) if lines else None)
    return {"station": lr.get("station"), "line": line, "direction": lr.get("direction"), "time": time_s}


def _crowd(deps: Any, event: dict | None, when: dt.datetime) -> dict | None:
    code = (event or {}).get("venue_code")
    if not code:
        return None
    try:
        f = deps.st.engine.call("congestion", "forecast", code, _iso(when), deps.st.store.get("events", []) or [])
    except Exception as e:  # noqa: BLE001
        log.info("tonight: 혼잡 예측 건너뜀 (%s)", type(e).__name__)
        return None
    level = LEVEL_CODE.get(str((f or {}).get("level") or "")) if isinstance(f, dict) else None
    return {"level": level, "label": f["level"]} if level else None


def _weather(alert: dict | None, lang: str) -> dict | None:
    if not alert or not alert.get("kind"):
        return None
    return {"kind": alert["kind"], "label": _t(WX_LABEL, lang).get(alert["kind"]), "t": alert.get("t"),
            "temp_c": alert.get("tmp"), "feels_c": alert.get("feels")}


def tonight_card(deps: Any, body: Any, state: SlotState, external: Any = None) -> dict | None:
    """오프닝 턴의 "오늘 밤" 카드. 아는 것이 하나도 없으면 None."""
    lang = body.lang
    ev = _event_of(deps, body, state, external)
    area = (ev or {}).get("area") or state.req.get("area") or body.area
    end = _parse((ev or {}).get("end"))
    event = {"name": ev.get("title"), "end": _iso(end)} if ev and end else None
    venue = {"lat": ev["lat"], "lng": ev["lng"]} if ev and isinstance(ev.get("lat"), (int, float)) \
        and isinstance(ev.get("lng"), (int, float)) else None
    c = getattr(body, "center", None)
    if venue is None and c is not None:   # 앱이 공연장 좌표를 직접 보낸 경우(서울 어디서나, #309)
        venue = {"lat": c.lat, "lng": c.lng}
    when = end or now_kst()
    home, _name = home_of(body, state)
    card = {"type": "tonight", "event": event, "weather": _weather(state.weather, lang),
            "last_train": _last_train(deps, area, venue, home, when),
            "crowd": _crowd(deps, ev, when) if event else None}
    return card if any(card[k] for k in ("event", "weather", "last_train", "crowd")) else None


# ---------------------------------------------------------------- 시작 제안(빠른 답)
def starter_suggestions(card: dict | None, state: SlotState, body: Any) -> list[str]:
    """2~3개. 우선순위: 날씨(실내) → 막차(귀가지를 알 때) → 붐빔 → 조용한 술집 → 가벼운 맛집."""
    s = _t(SUGGEST, body.lang)
    c = card or {}
    home, home_name = home_of(body, state)
    out: list[str] = []
    dry = alcohol_free(state.req)   # 금주·아이 동반이면 술집을 권하지 않는다(#649)
    wx = c.get("weather")
    if wx and wx.get("kind") in s["indoor"]:
        out.append(s["indoor"][wx["kind"]])
    if c.get("last_train") or home or home_name:
        out.append(s["last"])
    if (c.get("crowd") or {}).get("level") in ("busy", "crowded"):
        out.append(s["crowd_dry"] if dry else s["crowd"])
    out += [s["quiet_dry"] if dry else s["quiet"], s["easy"]]
    return list(dict.fromkeys(out))[:MAX_SUGGESTIONS]


# ---------------------------------------------------------------- 규칙 경로 문장
def venue_name(deps: Any, body: Any, state: SlotState, external: Any = None) -> str | None:
    return (_event_of(deps, body, state, external) or {}).get("venue_name")


def opener_text(card: dict | None, state: SlotState, body: Any, question: str, note: str = "",
                venue: str | None = None) -> str:
    """규칙 기반(키 없음·호출 실패) 첫 답: 인사 → 아는 것 → 오늘 밤 요약 → 질문 하나. 같은 입력이면 항상 같은 글."""
    t = _t(TEXT, body.lang)
    if card:  # 카드가 오늘 밤 요약을 보여 주니 글은 한 줄 + 질문만(#294)
        return " ".join(p for p in (t.get("looked") or t["hello"], note, question) if p)
    c = {}
    parts = [t["hello"]]
    ev = c.get("event")
    if ev:
        parts.append(t["event"].format(name=ev["name"], hm=hhmm(ev["end"])))
    if hhmm(getattr(body, "arrive_by", None)):
        parts.append(t["arrive"].format(hm=hhmm(body.arrive_by)))
    _pt, home_name = home_of(body, state)
    if home_name:
        parts.append(t["home"].format(home=home_name))
    wx = c.get("weather")
    if wx and state.next_slot != "indoor":  # 실내 질문이 날씨를 이미 말한다
        q = QUESTIONS.get(body.lang, QUESTIONS["en"])
        parts.append(f"{_when(state.weather, body.lang)} {_what(state.weather, q)}.")
    lt = c.get("last_train")
    if lt and lt.get("station") and lt.get("time"):
        parts.append((t["last_train"] if lt.get("direction") else t["last_train_nodir"]).format(
            station=lt["station"], time=lt["time"], direction=lt.get("direction")))
    cr = c.get("crowd")
    if cr:
        label = _t(CROWD_LABEL, body.lang).get(cr["level"], cr["label"])
        parts.append(t["crowd"].format(venue=venue or t["venue"], label=label))
    if note:
        parts.append(note)
    parts.append(question)
    return " ".join(p for p in parts if p)


# ---------------------------------------------------------------- Claude 경로: 컨텍스트 블록·프롬프트
def opening_context(card: dict | None, suggestions: list[str], body: Any, state: SlotState) -> str:
    """컨텍스트 블록 끝에 붙는 줄들. Claude 는 이 값만으로 오프닝을 말한다."""
    known: dict[str, Any] = {}
    if card and card.get("event"):
        known["event"] = card["event"]
    pt, name = home_of(body, state)
    if name or pt:
        known["home"] = name or "known (coordinates only)"
    if hhmm(getattr(body, "arrive_by", None)):
        known["arrive_by"] = hhmm(body.arrive_by)
    dump = lambda v: json.dumps(to_jsonable(v), ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    return (f"opening_turn: true\nknown_context: {dump(known)}\n"
            f"tonight_card: {dump(card) if card else 'none'}\n"
            f"starter_suggestions: {dump(suggestions)}\n")


OPENING_BLOCK = """

=== Opening turn (applies only when the context block says opening_turn: true) ===
This is the user's first message and details are still missing. Be proactive, not passive: in two to four short sentences (a) acknowledge what the app already knows (known_context: the show and when it ends, where they head home, arrive_by), then (b) give a compact "tonight" summary from tonight_card only (event end, weather alert, last train toward home, crowd near the venue; skip every entry that is null and never add numbers that are not in the card), then (c) ask exactly one question about next_slot as usual.
The app shows tonight_card as a card and starter_suggestions as quick-reply buttons right under your reply, so do not list the suggestions or repeat the card in full; you may mention one suggestion in passing. Do not call tools just to restate the card. If tonight_card is none, just greet briefly and ask the next question.
카드에 있는 내용은 문장으로 반복하지 말 것 (do not restate anything that is in tonight_card in your sentences).
=== End of opening turn ==="""
