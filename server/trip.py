"""컨시어지 '여행 중 도움' (#276): 예약이 확정된 밤에 일정 설명 · 남은 일정 제안 · 이동 수단 비교.

- POST /api/concierge 가 booking_id(이 세션의 예약만)와 position{lat,lng}(선택)을 받으면 load_trip 이 Trip 을 만든다.
  소유 검사는 booking.owned_booking(결제·취소와 같은 세션 검사)을 그대로 쓴다.
- 도구 세 개(ai.py 의 TRIP_TOOLS 가 이 모듈 함수를 부른다): get_my_itinerary · replan_remaining · compare_modes.
  replan_remaining·compare_modes 는 engine.replan(길찾기 훅: ODsay·카카오, 없으면 거리 근사 approx)을 부르고 결과를 카드로 낸다.
- 안은 제안일 뿐이다. 예약·결제·체크인 데이터는 바꾸지 않는다(예약 거점은 정원·QR 체크인에 묶여 있어 적용은 후속 작업).
- 규칙 기반 대체(rule_reply): 모델이 없을 때 '막혀·늦·걸어' 같은 말은 modes 카드 + 짧은 한국어 답.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Request

from .booking import booking_doc, owned_booking, parse_t, public_base
from .cards import modes_card, replan_card
from .errors import ApiError
from .clock import app_now
from engine.textutil import fmt_dur

log = logging.getLogger("nchalo.server")

# 시스템 프롬프트에 따로 붙이는 블록(booking_id 가 있을 때만). 기본 프롬프트(CONCIERGE_SYSTEM)는 건드리지 않는다.
TRIP_SYSTEM = """In-trip help (only when the context block has <trip>). The user already booked and paid; they are out tonight. This mode overrides the planning rules above: do not collect plan details, do not call plan_packages, and never ask the planning questions.
- Be proactive: when the user mentions delay, traffic, being late, tiredness, rain or a closed shop, call the tools right away instead of asking what they want. If the position is missing or the position_source is not client, say once that the answer uses the last known place and ask them to share their location.
- Tools: get_my_itinerary (remaining stops, progress, last-train plan), compare_modes (minutes per way of getting to the next stop or home: walk, bike, subway, taxi), replan_remaining (up to two alternative remaining itineraries that still catch the last train: walk_only, replace_stop_kind, add_stop_kind, mode). Prefer compare_modes for "traffic jam / running late", replan_remaining for "change a stop / one more place", get_my_itinerary for "why / when / what's next".
- Explain with numbers from the tools: minutes, clock times, won. For "why leave at HH:MM" give the arithmetic from get_my_itinerary (last train, the 30-minute arrival buffer, transfer margin, walk to the station).
- Durations: when you write a duration in Korean, anything of 60 minutes or more is "n시간 n분" (64 minutes is "1시간 4분", 120 minutes is "2시간"); under 60 stays "n분". Clock times stay as HH:MM.
- Always state the last-train impact in every answer that touches timing or stops: the last train time, the margin in minutes (last_train_margin_min), and whether the plan still fits. If an option misses the last train, say so and give the taxi alternative with its minutes and fare.
- Our own data first: use the tool results; web_search only for facts the tools do not cover.
- Options are suggestions only. You cannot change the booking; say the user can follow an option themselves, and that replaced or added shops are not part of the booked package (no package discount or check-in there). Never claim anything was changed.
- Mark approximate values (approx true) as approximate. Keep it to two or three short sentences on a phone screen and refer to the card for details."""

MAX_LIST_STOPS = 12
KIND_BY_WORD = (("디저트", "dessert"), ("안주", "bar"), ("한 잔", "bar"), ("술", "bar"), ("음료", "cafe"), ("커피", "cafe"),
                ("식사", "restaurant"))
KIND_KO = {"restaurant": "식당", "bar": "술집", "cafe": "카페", "dessert": "디저트 가게"}


class TripInputError(Exception):
    """도구 입력·맥락 오류(위치 없음 등). ai.py 가 ToolInputError 로 바꿔 모델에게 알린다."""


def _now() -> datetime:           # 앱 공용 시계(시연 시각이 있으면 그것, 없으면 실제 KST)
    return app_now()


@dataclass
class Trip:
    booking_id: str
    doc: dict
    now: datetime
    position: dict | None         # {lat, lng}
    position_source: str          # client | last_checkin | origin | none
    home: dict | None             # {lat, lng, name} — 예약한 plan 요청의 집
    area: str


def _kind_of(stop: dict) -> str:
    if stop.get("poi_kind") in KIND_KO:      # 금액권 예약(#698)은 종류를 따로 남긴다
        return stop["poi_kind"]
    item = str(stop.get("item") or "")
    for word, kind in KIND_BY_WORD:
        if word in item:
            return kind
    return "restaurant"


def _ll(p: Any) -> dict | None:
    if isinstance(p, dict) and isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)):
        return {"lat": float(p["lat"]), "lng": float(p["lng"])}
    return None


def _hm(v: Any) -> str | None:
    try:
        t = parse_t(v) if v else None
    except (TypeError, ValueError):
        return str(v)
    return t.astimezone(_now().tzinfo).strftime("%H:%M") if t else None


def load_trip(deps: Any, request: Request, body: Any) -> Trip:
    """booking_id 가 이 세션의 예약인지 확인하고(아니면 401/404) 여행 맥락을 만든다."""
    store = getattr(deps, "booking_store", None)
    if store is None:
        raise ApiError(503, "예약 기능을 쓸 수 없습니다.", {"reason": "no_booking_store"})
    b = owned_booking(store, request, body.booking_id)
    doc = booking_doc(store, b, public_base(request))
    pkg = doc.get("package") or {}
    plan = store.one("SELECT request_json FROM plans WHERE id=?", (b["plan_id"],))
    home = None
    if plan:
        try:
            h = (json.loads(plan["request_json"]) or {}).get("home")
        except ValueError:
            h = None
        if _ll(h):
            home = {**_ll(h), "name": h.get("name") or (pkg.get("home") or {}).get("name")}
    done = {c["stop_index"] for c in doc.get("checkins") or []}
    stops = [s for s in pkg.get("stops") or [] if isinstance(s, dict)]
    pos, src = None, "none"
    if body.position is not None:
        pos, src = {"lat": body.position.lat, "lng": body.position.lng}, "client"
    else:
        last = next((s for s in reversed(stops) if s.get("index") in done and _ll(s)), None)
        if last:
            pos, src = _ll(last), "last_checkin"
        elif _ll(pkg.get("origin")):
            pos, src = _ll(pkg["origin"]), "origin"
    return Trip(booking_id=b["id"], doc=doc, now=_now(), position=pos, position_source=src, home=home,
                area=pkg.get("area") or body.area or "jamsil")


# ------------------------------------------------------------------ 일정
def remaining_stops(trip: Trip) -> list[dict]:
    """체크인하지 않은 거점(순서대로). 엔진에 넘기는 모양: name, kind, lat, lng, ref(shop_id), index, eta."""
    done = {c["stop_index"] for c in trip.doc.get("checkins") or []}
    out = []
    for s in (trip.doc.get("package") or {}).get("stops") or []:
        if not isinstance(s, dict) or s.get("index") in done or not _ll(s):
            continue
        out.append({"name": s.get("name"), "kind": _kind_of(s), "lat": float(s["lat"]), "lng": float(s["lng"]),
                    "ref": s.get("shop_id"), "index": s.get("index"), "eta": s.get("eta")})
    return out


def _home_plan_view(trip: Trip) -> dict | None:
    pkg = trip.doc.get("package") or {}
    hp = pkg.get("home_plan")
    if not isinstance(hp, dict) or not (hp.get("station") or hp.get("last_train")):
        return None
    d = hp.get("detail") if isinstance(hp.get("detail"), dict) else {}
    leave = parse_t(hp.get("leave_by")) if hp.get("leave_by") else None
    buf, trans, walk = d.get("buffer_min"), d.get("transfer_margin_min") or 0, hp.get("walk_min") or d.get("walk_min")
    out = {"mode": hp.get("mode"), "station": hp.get("station"), "lines": d.get("lines"),
           "direction": hp.get("direction"), "last_train": hp.get("last_train"), "leave_by": _hm(hp.get("leave_by")),
           "walk_min": walk, "buffer_min": buf, "transfer_margin_min": trans}
    if leave:
        out["minutes_until_leave_by"] = int((leave - trip.now).total_seconds() // 60)
    if hp.get("last_train") and leave is not None and buf is not None and walk is not None:
        out["why_leave_by"] = (f"막차 {hp['last_train']} − 역 도착 여유 {fmt_dur(buf)} − 환승 여유 {fmt_dur(trans)} − 역까지 도보 {fmt_dur(walk)} = "
                               f"{_hm(hp.get('leave_by'))}")
    return out


def itinerary(trip: Trip) -> dict:
    pkg = trip.doc.get("package") or {}
    done = {c["stop_index"]: c for c in trip.doc.get("checkins") or []}
    stops, nxt = [], None
    for s in (pkg.get("stops") or [])[:MAX_LIST_STOPS]:
        if not isinstance(s, dict):
            continue
        idx = s.get("index")
        status = "done" if idx in done else ("next" if nxt is None else "upcoming")
        if status == "next":
            nxt = idx
        row = {"index": idx, "name": s.get("name"), "time": _hm(s.get("eta")), "status": status, "item": s.get("item"),
               "kind": _kind_of(s)}
        if status == "done":
            row["checked_in_at"] = _hm(done[idx].get("at"))
        stops.append(row)
    dep = trip.doc.get("departure") or {}
    rh = pkg.get("ride_home") if isinstance(pkg.get("ride_home"), dict) else None
    out = {"booking_id": trip.booking_id, "status": trip.doc.get("status"), "party_size": trip.doc.get("party_size"),
           "title": pkg.get("title"), "now": _hm(trip.now.isoformat()),
           "progress": {"done": len(done), "total": len(stops), "next_index": nxt},
           "stops": stops,
           "venue_leave_at": _hm(pkg.get("leave_at")),
           "departure": {"depart_at": _hm(dep.get("depart_at")), "gate": dep.get("gate"), "exit": dep.get("exit"),
                         "message": dep.get("message")}
           if dep else None,
           "home": pkg.get("home"), "home_plan": _home_plan_view(trip),
           "late_for_last_train": bool(pkg.get("late_for_last_train")),
           "position": {**trip.position, "source": trip.position_source} if trip.position else None}
    if rh:
        out["ride_home"] = {k: rh.get(k) for k in ("group_size", "depart", "fare_each", "vehicle")}
    return out


def context_text(trip: Trip) -> str:
    """컨텍스트 블록에 붙는 짧은 요약(모델이 첫 라운드에 바로 쓴다)."""
    it = itinerary(trip)
    nxt = next((s for s in it["stops"] if s["status"] == "next"), None)
    hp = it["home_plan"] or {}
    lines = [f"<trip>", f"booking: {trip.booking_id} status={it['status']} party={it['party_size']} area={trip.area}",
             f"progress: done {it['progress']['done']}/{it['progress']['total']}; next: "
             + (f"{nxt['name']} ({nxt['time']})" if nxt else "none (head home)"),
             f"position: " + (f"{trip.position['lat']:.5f},{trip.position['lng']:.5f} source={trip.position_source}"
                              if trip.position else "unknown")]
    if hp:
        lines.append(f"last_train: {hp.get('last_train')} at {hp.get('station')}; leave_by {hp.get('leave_by')}; "
                     f"minutes_until_leave_by {hp.get('minutes_until_leave_by')}")
    return "\n".join(lines + ["</trip>"])


# ------------------------------------------------------------------ 도구
def _home_point(trip: Trip) -> tuple[dict | None, bool]:
    """(집 좌표, 근사 여부). 집 좌표를 모르면 귀가 역(예약의 home_plan)을 대신 쓴다."""
    if trip.home:
        return trip.home, False
    d = ((trip.doc.get("package") or {}).get("home_plan") or {}).get("detail") or {}
    if _ll(d):
        return {**_ll(d), "name": f"{(trip.doc['package']['home_plan'].get('station') or '')}역"}, True
    return None, True


def _need_position(trip: Trip) -> dict:
    if trip.position is None:
        raise TripInputError("현재 위치를 모릅니다. 사용자에게 위치를 알려 달라고 하세요.")
    return trip.position


def _engine(deps: Any, name: str, req: dict) -> dict:
    try:
        return deps.st.engine.call("replan", name, req)
    except ApiError as e:
        raise TripInputError(e.error) from None


def run_replan(trip: Trip, deps: Any, inp: dict) -> tuple[dict, dict | None]:
    pos = _need_position(trip)
    rem = remaining_stops(trip)
    opts = {k: inp.get(k) for k in ("walk_only", "replace_stop_kind", "replace_index", "add_stop_kind", "mode",
                                    "home_mode") if inp.get(k) is not None}
    if not rem and not (opts.get("add_stop_kind")):
        raise TripInputError("남은 거점이 없습니다(모두 체크인했어요). 한 곳 더 가려면 add_stop_kind 를 쓰세요.")
    home, _ = _home_point(trip)
    req = {"area": trip.area, "now": trip.now.isoformat(), "position": pos, "remaining": rem, "home": home,
           "options": opts}
    res = _engine(deps, "replan", req)
    res["position_source"] = trip.position_source
    return res, replan_card(res)


def run_compare(trip: Trip, deps: Any, inp: dict) -> tuple[dict, dict | None]:
    pos = _need_position(trip)
    rem = remaining_stops(trip)
    home, home_approx = _home_point(trip)
    to_home = inp.get("to") == "home" or not rem
    if to_home:
        if home is None:
            raise TripInputError("집·귀가 역 좌표를 몰라 비교할 수 없습니다.")
        dest = {"name": home.get("name") or "집", "kind": "home", "lat": home["lat"], "lng": home["lng"]}
        after: list = []
    else:
        dest = {**{k: rem[0][k] for k in ("name", "kind", "lat", "lng")}}
        after = rem[1:]
    req = {"area": trip.area, "now": trip.now.isoformat(), "position": pos, "to": dest, "after": after, "home": home,
           "home_mode": inp.get("home_mode") or "subway"}
    res = _engine(deps, "compare_modes", req)
    res["position_source"] = trip.position_source
    if to_home and home_approx:
        res["note"] = "집 좌표를 몰라 귀가 역 기준으로 계산했어요"
    return res, modes_card(res)


# ------------------------------------------------------------------ 규칙 기반 대체
SLOW_WORDS = ("막혀", "막힘", "막히", "정체", "밀려", "밀리", "늦", "지각", "지연", "못 갈", "못갈", "안 와", "안와")
WALK_WORDS = ("걸어", "도보", "걷")
WHY_WORDS = ("왜", "언제", "몇 시", "몇시", "나가야", "출발", "막차", "뭐 해", "다음")
MODE_KO = {"walk": "도보", "bike": "따릉이", "subway": "지하철", "bus": "버스", "taxi": "택시"}


def _fare(it: dict) -> str:
    return f" {it['fare_won']:,}원" if it.get("fare_won") else ""


def modes_sentence(res: dict) -> str:
    items = res.get("items") or []
    if not items:
        return "이동 수단별 시간을 계산하지 못했어요."
    parts = [f"{MODE_KO.get(i['mode'], i['mode'])} {fmt_dur(i['minutes'])}{_fare(i)}"
             f"{' (근사)' if i.get('approx') else ''}" for i in items]
    best = items[0]
    s = f"{res.get('to')}까지 지금 위치에서 " + ", ".join(parts) + f". 가장 빠른 건 {MODE_KO.get(best['mode'], best['mode'])}예요."
    if best.get("last_train_margin_min") is not None:
        if best.get("last_train_ok", best["last_train_margin_min"] >= 10):
            s += f" 그렇게 가도 막차({best.get('last_train')})까지 {fmt_dur(best['last_train_margin_min'])} 여유가 있어요."
        else:
            s += f" 다만 그렇게 가도 막차({best.get('last_train')})를 놓칠 수 있어요(여유 {fmt_dur(best['last_train_margin_min'])})."
    miss = [MODE_KO.get(i["mode"], i["mode"]) for i in items[1:] if i.get("last_train_ok") is False]
    if miss:
        s += f" {', '.join(miss)}(으)로 가면 막차를 놓칠 수 있어요."
    return s


KIND_WORDS = (("디저트", "dessert"), ("카페", "cafe"), ("커피", "cafe"), ("술", "bar"), ("바", "bar"), ("식당", "restaurant"),
              ("밥", "restaurant"), ("노래방", "karaoke"), ("코노", "karaoke"), ("보드게임", "boardgame"), ("방탈출", "escape"),
              ("오락실", "game"), ("볼링", "bowling"), ("당구", "billiards"), ("사진관", "photo"), ("영화", "cinema"),
              ("클라이밍", "climbing"), ("VR", "vr"), ("스크린야구", "screen_baseball"), ("인형뽑기", "crane"), ("공방", "craft"), ("탁구", "pingpong"))
REPLAN_WORDS = ("다시 짜", "다시짜", "줄여", "줄인 안")
SWAP_WORDS = ("말고", "대신", "바꿔", "바꾸")
ADD_WORDS = ("한 곳 더", "한곳 더", "더 가", "추가")


def _kinds_in(t: str) -> list[tuple[int, str]]:
    found = sorted((t.find(w), k) for w, k in KIND_WORDS if w in t)
    out: list[tuple[int, str]] = []
    for pos, k in found:
        if all(k != o for _, o in out):
            out.append((pos, k))
    return out


def replan_options_from_text(trip: Trip, t: str) -> dict | None:
    """'디저트 말고 술집'(교체) · '술집 한 곳 더'(추가) → replan_remaining 입력. 알아듣지 못하면 None."""
    kinds = [k for _, k in _kinds_in(t)]
    if not kinds:
        return None
    if any(w in t for w in SWAP_WORDS) and len(kinds) >= 2:
        old, new = kinds[0], kinds[1]
        idx = next((i for i, s in enumerate(remaining_stops(trip)) if s["kind"] == old), 0)
        return {"replace_stop_kind": new, "replace_index": idx}
    if any(w in t for w in ADD_WORDS):
        return {"add_stop_kind": kinds[0]}
    return None


def replan_sentence(res: dict) -> str:
    opts = res.get("options") or []
    if not opts:
        return (res.get("notes") or ["막차를 탈 수 있는 대안을 찾지 못했어요."])[0]
    o = opts[0]
    s = f"{o['label']} 안이에요. 새 일정은 " + " → ".join(f"{x['name']} {x['time']}" for x in o["stops"])
    if o.get("last_train_margin_min") is not None:
        s += f", 막차({o.get('last_train')})까지 {fmt_dur(o['last_train_margin_min'])} 여유가 남아요"
    return s + ". 제안일 뿐 예약은 바뀌지 않았어요."


def rule_reply(trip: Trip, deps: Any, text: str) -> dict:
    """모델이 없을 때의 짧은 한국어 답. {reply, cards, tool_calls}."""
    t = str(text or "")
    cards: list[dict] = []
    calls: list[dict] = []
    it = itinerary(trip)
    hp = it["home_plan"] or {}
    nxt = next((s for s in it["stops"] if s["status"] == "next"), None)

    def call(name: str, fn):
        try:
            res, card = fn()
            calls.append({"name": name, "input_summary": "", "ok": True, "ms": 0})
            if card:
                cards.append(card)
            return res
        except TripInputError as e:
            calls.append({"name": name, "input_summary": "", "ok": False, "ms": 0})
            return {"error": str(e)}

    want = replan_options_from_text(trip, t) if trip.position is not None else None
    if want is None and trip.position is not None and any(w in t for w in REPLAN_WORDS):
        want = {}  # "남은 일정을 다시 짜 줘"(막힘·막차 여유 알림, 확인 15): 엔진이 막차에 맞게 머무는 시간을 줄인 안을 낸다
    if want is not None:
        res = call("replan_remaining", lambda: run_replan(trip, deps, want))
        reply = res.get("error") or replan_sentence(res)
    elif any(w in t for w in SLOW_WORDS) or any(w in t for w in WALK_WORDS):
        if trip.position is None:
            reply = "지금 위치를 알려 주시면 이동 수단별 시간과 막차 여유를 바로 계산해 드릴게요."
        else:
            to = "home" if (any(w in t for w in ("집", "귀가")) or nxt is None) else "next_stop"
            res = call("compare_modes", lambda: run_compare(trip, deps, {"to": to}))
            reply = res.get("error") or modes_sentence(res)
            if trip.position_source != "client":
                reply += " (현재 위치를 못 받아 마지막으로 아는 곳 기준이에요.)"
    elif any(w in t for w in WHY_WORDS) and hp:
        reply = (f"막차는 {hp.get('station')}역 {hp.get('last_train')}이에요. " + (f"{hp['why_leave_by']}이라서 " if hp.get("why_leave_by") else "")
                 + f"{hp.get('leave_by')}에는 가게를 나서야 해요.")
        if hp.get("minutes_until_leave_by") is not None:
            reply += f" 지금부터 {fmt_dur(hp['minutes_until_leave_by'])} 남았어요."
    else:
        reply = (f"지금까지 {it['progress']['done']}곳을 다녀왔고 " + (f"다음은 {nxt['name']}({nxt['time']})이에요."
                                                               if nxt else "남은 거점은 없어요. 귀가만 남았어요."))
        if hp:
            reply += f" 막차는 {hp.get('last_train')}(나서는 시각 {hp.get('leave_by')})이에요."
    return {"reply": reply, "cards": cards, "tool_calls": calls}
