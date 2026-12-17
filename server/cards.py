"""컨시어지 응답 `cards`: 도구 결과를 화면이 바로 그릴 수 있는 작은 JSON 으로 줄인다.

- 카드는 선택 필드다(`cards` 가 없거나 비어 있어도 옛 화면은 reply·packages 로 그대로 동작한다).
- 카드마다 `type` 이 있고, 원본 덤프를 싣지 않는다(좌표·이름·시각 몇 개만). 웹 검색은 제목과 주소만 싣는다.
- 종류: plan · last_train · weather · places · sources · replan · modes(여행 중 도움, #276) · tonight(첫 턴 오늘 밤 요약, #275, server/tonight.py). 모양은 server/schemas.py 의 *Card TypedDict 참고.
"""
from __future__ import annotations

import re
from typing import Any

MAX_PLAN_CARDS = 3
MAX_PLACES = 5
MAX_SOURCES = 5
MAX_LAST_TRAIN = 3
TITLE_MAX = 120


def _btype(b: Any) -> str | None:
    return b.get("type") if isinstance(b, dict) else getattr(b, "type", None)


def _battr(b: Any, name: str, default: Any = None) -> Any:
    return b.get(name, default) if isinstance(b, dict) else getattr(b, name, default)


def _hhmm(v: Any) -> str | None:
    s = str(v or "")
    m = re.search(r"T(\d{2}:\d{2})", s)
    return m.group(1) if m else (s or None)


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _short(v: Any, n: int = TITLE_MAX) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] if s else None


# ------------------------------------------------------------------ plan
def review_url_of(row: Any) -> str | None:
    """가게 정보(real_place 또는 그것을 품은 정류장)의 카카오맵 장소 링크. http(s) 만, 없으면 None.
    화면이 "카카오맵 리뷰 보기" 버튼에 쓴다. 리뷰 본문은 가져오지도 저장하지도 않는다."""
    if not isinstance(row, dict):
        return None
    rp = row.get("real_place") if isinstance(row.get("real_place"), dict) else row
    url = str(row.get("review_url") or rp.get("review_url") or rp.get("place_url") or "").strip()
    return url if url.lower().startswith(("http://", "https://")) and len(url) <= 500 else None


def _stop_card(s: dict) -> dict:
    out = {"name": _short(s.get("name")), "kind": s.get("kind"), "lat": _num(s.get("lat")),
           "lng": _num(s.get("lng")), "time": _hhmm(s.get("arrive"))}
    url = review_url_of(s)
    if url:  # 있을 때만(옛 화면·시험이 보던 모양은 그대로)
        out["review_url"] = url
    return out


def plan_cards(packages: Any, request: Any, lang: str = "ko") -> list[dict]:
    """패키지 목록 → plan 카드(패키지마다 하나). 응답에 실리는 최종 packages(가상 이름 적용 뒤)로 만든다."""
    if not isinstance(packages, list):
        return []
    req = request if isinstance(request, dict) else {}
    h = req.get("home") if isinstance(req.get("home"), dict) else None
    home = None
    if h and _num(h.get("lat")) is not None and _num(h.get("lng")) is not None:
        home = {"name": _short(req.get("home_name") or h.get("name")), "lat": _num(h["lat"]), "lng": _num(h["lng"])}
    out = []
    for i, p in enumerate(packages[:MAX_PLAN_CARDS]):
        if not isinstance(p, dict):
            continue
        stops = [_stop_card(s) for s in p.get("stops") or [] if isinstance(s, dict)]
        price = p.get("price") if isinstance(p.get("price"), dict) else {}
        title = (p.get("title") if lang == "ko" else (p.get("title_en") or p.get("title")))
        out.append({"type": "plan", "package_id": p.get("id"), "index": i, "title": _short(title), "stops": stops,
                    "home": home,
                    "price": {k: price.get(k) for k in ("package_total", "list_total", "saving")}})
    return out


# ------------------------------------------------------------------ last_train
def last_train_cards(result: Any) -> list[dict]:
    """subway_arrivals 결과 → last_train 카드. 시간표(방면별 막차)가 있으면 방면마다, 없으면 실시간 막차 열차."""
    if not isinstance(result, dict):
        return []
    station = result.get("station")
    tt = result.get("timetable") if isinstance(result.get("timetable"), dict) else {}
    lines = tt.get("lines") if isinstance(tt.get("lines"), list) else []
    line = ",".join(str(x) for x in lines) or None
    out: list[dict] = []
    for d in (tt.get("last_trains") or [])[:MAX_LAST_TRAIN]:
        if isinstance(d, dict) and d.get("time"):
            out.append({"type": "last_train", "station": station, "line": line, "direction": d.get("to"),
                        "time": str(d["time"]), "live": False})
    if not out and tt.get("last_train"):
        out.append({"type": "last_train", "station": station, "line": line, "direction": None,
                    "time": str(tt["last_train"]), "live": False})
    if not out:
        for t in result.get("trains") or []:
            if isinstance(t, dict) and t.get("is_last_train"):
                out.append({"type": "last_train", "station": station, "line": t.get("line"),
                            "direction": t.get("direction") or t.get("destination"), "time": None,
                            "seconds": t.get("seconds"), "live": True})
                if len(out) >= MAX_LAST_TRAIN:
                    break
    return out


# ------------------------------------------------------------------ weather
def weather_card(w: Any) -> dict | None:
    """get_weather 결과 → weather 카드. 예보를 못 받았으면(flags 가 모두 null 이고 현재값도 없음) 카드를 만들지 않는다."""
    if not isinstance(w, dict):
        return None
    flags = w.get("flags") if isinstance(w.get("flags"), dict) else {}
    now = w.get("now") if isinstance(w.get("now"), dict) else {}
    if all(v is None for v in flags.values()) and not now:
        return None
    hours = [h for h in w.get("hours") or [] if isinstance(h, dict)]
    first = hours[0] if hours else {}
    temp, feels = _num(now.get("tmp")), _num(now.get("feels"))
    return {"type": "weather", "area": w.get("area"),
            "temp_c": temp if temp is not None else _num(first.get("tmp")),
            "feels_c": feels if feels is not None else _num(first.get("feels")),
            "flags": {k: flags.get(k) for k in ("rain", "snow", "cold", "severe_cold", "wind")},
            "reasons": [_short(r, 80) for r in (w.get("reasons") or [])[:3]],
            "indoor_recommended": w.get("indoor_recommended")}


# ------------------------------------------------------------------ places
def places_card(rows: Any, area: str | None = None) -> dict | None:
    """list_alleys 의 골목 행 → places 카드. 좌표가 있는 행만, 최대 5곳."""
    items = []
    for a in rows or []:
        if not isinstance(a, dict) or _num(a.get("lat")) is None or _num(a.get("lng")) is None:
            continue
        item = {"name": _short(a.get("name")), "category": a.get("type"), "lat": _num(a["lat"]),
                "lng": _num(a["lng"]), "code": a.get("code")}
        if review_url_of(a):
            item["review_url"] = review_url_of(a)
        items.append(item)
        if len(items) >= MAX_PLACES:
            break
    return {"type": "places", "area": area, "items": items} if items else None


# ------------------------------------------------------------------ sources (web_search)
def _http(url: Any) -> str | None:
    s = str(url or "").strip()
    return s if s.lower().startswith(("http://", "https://")) and len(s) <= 500 else None


def collect_sources(content: list, found: list[dict], cited: list[dict]) -> None:
    """한 응답의 content 블록에서 웹 검색 출처를 모은다. 제목과 주소만 남기고 본문·encrypted_content 는 버린다.
    found = 검색 결과(web_search_tool_result), cited = 답변 문장에 실제로 인용된 것(text.citations)."""
    for b in content:
        t = _btype(b)
        if t == "web_search_tool_result":
            res = _battr(b, "content")
            if isinstance(res, list):  # 오류면 content 가 객체(web_search_tool_result_error)
                for r in res:
                    url = _http(_battr(r, "url"))
                    if url:
                        found.append({"title": _short(_battr(r, "title")) or url, "url": url})
        elif t == "text":
            for c in _battr(b, "citations") or []:
                url = _http(_battr(c, "url"))
                if url:
                    cited.append({"title": _short(_battr(c, "title")) or url, "url": url})


def sources_card(found: list[dict], cited: list[dict]) -> dict | None:
    """인용된 출처가 있으면 그것만, 없으면 검색 결과 앞쪽. 주소 중복은 한 번만."""
    seen, items = set(), []
    for s in (cited or found):
        if s["url"] in seen:
            continue
        seen.add(s["url"])
        items.append({"title": s["title"], "url": s["url"]})
        if len(items) >= MAX_SOURCES:
            break
    return {"type": "sources", "items": items} if items else None


def web_search_calls(content: list) -> list[dict]:
    """content 의 server_tool_use(web_search) → [{id, query, ok}]. ok 는 짝이 되는 결과가 오류가 아닌지."""
    errs: dict[str, bool] = {}
    for b in content:
        if _btype(b) == "web_search_tool_result":
            errs[str(_battr(b, "tool_use_id"))] = not isinstance(_battr(b, "content"), list)
    out = []
    for b in content:
        if _btype(b) == "server_tool_use" and _battr(b, "name") == "web_search":
            inp = _battr(b, "input")
            q = inp.get("query") if isinstance(inp, dict) else None
            out.append({"id": _battr(b, "id"), "query": _short(q, 120), "ok": not errs.get(str(_battr(b, "id")), False)})
    return out


# ------------------------------------------------------------------ replan (여행 중 남은 일정 제안, 적용되지 않는 참고용)
MAX_REPLAN_OPTIONS = 2
OPTION_KEYS = ("last_train", "station", "leave_by", "buffer_ok", "home_mode", "home_fare_won")


def replan_card(result: Any) -> dict | None:
    """engine.replan.replan 결과 → replan 카드. 안이 없으면 카드를 만들지 않는다(안내는 답변 문장으로)."""
    if not isinstance(result, dict):
        return None
    options = []
    for o in (result.get("options") or [])[:MAX_REPLAN_OPTIONS]:
        if not isinstance(o, dict):
            continue
        stops = [{"name": _short(s.get("name")), "kind": s.get("kind"), "lat": _num(s.get("lat")),
                  "lng": _num(s.get("lng")), "time": _hhmm(s.get("time"))}
                 for s in o.get("stops") or [] if isinstance(s, dict)]
        changes = [{"from": _short(c.get("from")), "to": _short(c.get("to"))}
                   for c in o.get("changes") or [] if isinstance(c, dict)]
        margin = o.get("last_train_margin_min")
        options.append({"label": _short(o.get("label")), "changes": changes, "stops": stops,
                        "arrive_home": o.get("arrive_home"),
                        "last_train_margin_min": int(margin) if isinstance(margin, (int, float)) else None,
                        "approx": bool(o.get("approx", True)),
                        **{k: o.get(k) for k in OPTION_KEYS if o.get(k) is not None}})
    if not options:
        return None
    cur = result.get("current") if isinstance(result.get("current"), dict) else {}
    return {"type": "replan", "advisory": True, "options": options,
            "current": {k: cur.get(k) for k in ("arrive_home", "last_train_margin_min", "last_train", "station")},
            "notes": [_short(n, 160) for n in (result.get("notes") or [])[:3]]}


# ------------------------------------------------------------------ modes (지금 위치에서 이동 수단별 시간)
MODE_KEYS = ("fare_won", "arrive", "last_train_margin_min", "last_train", "last_train_ok", "note")


def modes_card(result: Any) -> dict | None:
    if not isinstance(result, dict):
        return None
    items = []
    for it in result.get("items") or []:
        if not isinstance(it, dict) or not isinstance(it.get("minutes"), (int, float)):
            continue
        items.append({"mode": it.get("mode"), "minutes": int(it["minutes"]), "approx": bool(it.get("approx", True)),
                      **{k: it.get(k) for k in MODE_KEYS if it.get(k) is not None}})
    return {"type": "modes", "to": _short(result.get("to")), "items": items} if items else None
