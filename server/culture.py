"""오늘 밤 공연: 서울시 문화행사 정보(OA-15486, culturalEventInfo) 실시간 조회 (#262).

KOPIS 키는 사업자등록이 있어야 받아 못 받는다 → 이미 있는 SEOUL_API_KEY 로 공연 행사를 받아 `/api/external/events` 에 합친다
(KOPIS 코드는 `KOPIS_LIVE=1` 일 때만 쓰며 지우지 않았다). 호출 `.../{KEY}/json/culturalEventInfo/{start}/{end}/{CODENAME}/{TITLE}/{DATE}`:
빈 선택 인자는 `%20`, DATE 는 DATE 문구의 시작일·종료일과 같은 행만 돌려줘서(기간 한가운데는 0건) 쓰지 않고, 공연 장르(CODENAME)별로
1000행(시작일 내림차순)씩 받아 오늘 진행 중인 행을 직접 거른다. LAT 이 위도, LOT 이 경도. places.py·mobility.py 와 같은 규칙: 키는 환경변수에서만
읽고 로그·응답·예외에 남기지 않으며(URL 도, 예외는 종류만), 타임아웃·6시간 메모리 캐시·실패 60초 기억, 테스트는 `_http_get` 을 바꿔 끼운다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .external import AREA_META, ExternalError, _num, _reason_ko, _venue_code, nearest_place
from .schemas import KST

log = logging.getLogger("nchalo.server")

SEOUL_URL = "http://openapi.seoul.go.kr:8088/{key}/json/culturalEventInfo/{start}/{end}/{code}/%20/%20"
GENRES = ("콘서트", "클래식", "국악", "뮤지컬/오페라", "연극", "무용", "독주/독창회")
PAGE, MAX_PAGES, TIMEOUT_S = 1000, 2, 6.0
CACHE_TTL_S, PARTIAL_TTL_S, FAIL_TTL_S = 6 * 3600, 300, 60
EVENING_FROM, RECENT_END_H = (17, 0), 3     # 17시 이후 시작만 '오늘 밤 공연', 끝난 지 3시간 지난 공연은 뺀다(multi_event 와 같음)
# 장르별 공연 시간 가정(분): PRO_TIME 에는 끝나는 시각이 없어 시작 + 이 값으로 추정한다. 그 외 장르 120분.
RUNTIME_MIN = {"콘서트": 120, "뮤지컬/오페라": 160, "연극": 110, "클래식": 110, "국악": 100, "무용": 90}
FILL_RATE, DEFAULT_ATTENDANCE = 0.75, 150   # server/external.py KOPIS_FILL_BASE 와 같은 가정, pipeline DEFAULT_SEATS["concert"]
# 큰 공연장 좌석 수. 출처: pipeline/build_events.py BIG_VENUES·FALLBACK_SEATS(공공데이터 15119078, 2021-12 기준)·HALL_SEATS_ASSUMED
# (롯데콘서트홀·샤롯데는 운영처 공개 좌석, 이 저장소에서 검증 안 됨). 서버 이미지에 pipeline/ 이 없어 여기 둔다.
VENUE_SEATS: list[tuple[tuple[str, ...], int]] = [
    (("올림픽주경기장", "잠실주경기장", "잠실종합운동장"), 69599), (("월드컵경기장",), 66704), (("잠실야구장",), 24278), (("고척스카이돔", "고척돔"), 16744),
    (("KSPO돔", "KSPODOME", "케이스포돔", "체조경기장"), 14595), (("잠실실내체육관",), 11044), (("핸드볼경기장",), 6858), (("학생체육관",), 5400),
    (("롯데콘서트홀",), 2036), (("잠실보조경기장",), 1809), (("샤롯데",), 1241), (("우리금융아트홀",), 1184)]

# 서울시 25개 자치구. 3개 핵심 지역 밖 공연도 area="auto" 로 목록에 올린다(#309).
SEOUL_GU = ("종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구", "도봉구", "노원구", "은평구", "서대문구",
            "마포구", "양천구", "강서구", "구로구", "금천구", "영등포구", "동작구", "관악구", "서초구", "강남구", "송파구", "강동구")
AUTO = "auto"
ALL_AREAS = (None, "", "all")

_lock = threading.Lock()
_cache: dict[Any, tuple[float, Any]] = {}
_clock = time.monotonic         # 테스트에서 바꿔 끼운다

_WD = {c: i for i, c in enumerate("월화수목금토일")}
_SETS = {"평일": set(range(5)), "주중": set(range(5)), "주말": {5, 6}, "매일": set(range(7))}
_TOK = re.compile(
    r"(?P<range>(?<![가-힣\d])(?P<ra>[월화수목금토일])(?:요일)?\s*[~\-–∼]\s*(?P<rb>[월화수목금토일])(?:요일)?(?![가-힣]))"
    r"|(?P<set>평일|주중|주말|매일)|(?P<date>(?:(?P<mo>\d{1,2})\s*월\s*)?(?P<dd>\d{1,2})\s*일)"
    r"|(?P<hm>(?<!\d)(?P<h>\d{1,2})\s*:\s*(?P<m>\d{2})(?!\d))"
    r"|(?P<day>[월화수목금토일]요일|(?<![가-힣\d])[월화수목금토일](?![가-힣]))")
_EXCL = re.compile(r"휴관|휴무|휴일|제외|쉽니다|미운영|공연\s*없|없음|취소")
_ISO_DATE = re.compile(r"(?<!\d)\d{4}\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})\.?(?!\d)")


def parse_pro_time(text: Any) -> list[dict] | None:
    """PRO_TIME 문구 → 규칙 목록 [{"wd": 요일 집합|None, "dates": {(월|None, 일)}, "times": [(h, m)]}]. 못 읽으면 None(추측하지 않음).
    요일·날짜 토큰은 시각을 보기 전까지 같은 규칙에 합치고, 시각 뒤에 새 요일·날짜가 나오면 새 규칙을 연다('/'·',' 는 구분자일 뿐).
    HH:MM 만 시각으로 읽는다('7시' 처럼 오전·오후가 불분명한 표기는 추측하지 않음). 휴관·휴무 같은 예외 문구가 있으면 읽지 않고,
    시각 범위의 뒤쪽 값('20:00~22:00' 의 22:00)은 시작이 아니라 버린다."""
    t = str(text or "").replace("·", ",").replace("，", ",").replace("：", ":").replace("～", "~")
    if _EXCL.search(t):
        return None
    t = re.sub(r"\d{4}\s*년", " ", _ISO_DATE.sub(lambda m: f"{int(m.group(1))}월 {int(m.group(2))}일", t.split("※")[0]))
    groups: list[dict] = []
    cur: dict | None = None
    prev_end = -1
    for m in _TOK.finditer(t):
        if cur is None or (cur["times"] and not m.group("hm")):
            cur = {"wd": None, "dates": set(), "times": []}
            groups.append(cur)
        if m.group("hm"):
            h, mi = int(m.group("h")), int(m.group("m"))
            if 0 <= h < 24 and mi < 60 and not (prev_end >= 0 and t[prev_end:m.start()].strip() in ("~", "-", "–", "∼")):
                cur["times"].append((h, mi))
            prev_end = m.end()
        elif m.group("date"):
            cur["dates"].add((int(m.group("mo")) if m.group("mo") else None, int(m.group("dd"))))
        else:
            if m.group("range"):
                a, b = _WD[m.group("ra")], _WD[m.group("rb")]
                days = set(range(a, b + 1)) if a <= b else set(range(a, 7)) | set(range(b + 1))
            else:
                days = _SETS[m.group("set")] if m.group("set") else {_WD[m.group("day")[0]]}
            cur["wd"] = (cur["wd"] or set()) | days
    return groups if any(g["times"] for g in groups) else None


def show_starts(text: Any, day: dt.date, after: tuple[int, int] = (0, 0)) -> list[str] | None:
    """그날 (after 이후) 시작 시각 'HH:MM' 목록. None = 문구를 해석하지 못함(추측하지 않고 버림), [] = 해석했지만 그날 회차 없음."""
    groups = parse_pro_time(text)
    if groups is None:
        return None
    ok = [g for g in groups if (any(d == day.day and mo in (None, day.month) for mo, d in g["dates"]) if g["dates"]
                                else g["wd"] is None or day.weekday() in g["wd"])]
    return [f"{h:02d}:{m:02d}" for h, m in sorted({t for g in ok for t in g["times"] if t >= after})]


def estimate_end(start: dt.datetime, genre: str) -> dt.datetime:
    """끝나는 시각 추정 = 시작 + 장르별 공연 시간(그 외 120분)."""
    return start + dt.timedelta(minutes=RUNTIME_MIN.get(genre, 120))


def _squash(s: Any) -> str:
    return re.sub(r"[\s()\[\]·,\-_./]+", "", str(s or "")).upper()


def _http_get(url: str, timeout: float = TIMEOUT_S) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "nchalo-seoul-night/0.1 (+hackathon prototype)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 고정된 서울 열린데이터광장 주소
        return json.loads(resp.read().decode("utf-8"))


def _ymd(s: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def _genre_rows(key: str, code: str, day: dt.date) -> list[dict]:
    out: list[dict] = []
    for page in range(MAX_PAGES):
        url = SEOUL_URL.format(key=urllib.parse.quote(key, safe=""), start=page * PAGE + 1, end=(page + 1) * PAGE,
                               code=urllib.parse.quote(code, safe=""))
        try:
            j = _http_get(url, TIMEOUT_S)
        except Exception as e:  # noqa: BLE001 - 예외 문자열에 URL(키)이 있을 수 있어 종류만 쓴다
            http = getattr(e, "code", None)
            raise ExternalError(f"http_{http}" if isinstance(http, int) else "timeout" if isinstance(e, TimeoutError) or "timed out" in str(e)
                                else "bad_format" if isinstance(e, ValueError) else "network", f"culture {code}: {type(e).__name__}") from None
        body = j.get("culturalEventInfo") if isinstance(j, dict) else None
        rcode = str((((body if isinstance(body, dict) else j) or {}).get("RESULT") or {}).get("CODE") or "") if isinstance(j, dict) else ""
        if rcode == "INFO-200":                   # 해당 데이터 없음
            break
        if not isinstance(body, dict) or rcode != "INFO-000":
            raise ExternalError("api_error", f"culture {code}: {rcode or 'RESULT 없음'}")
        rows = [r for r in body.get("row") or [] if isinstance(r, dict)]
        out += [r for r in rows if (a := _ymd(r.get("STRTDATE"))) and (b := _ymd(r.get("END_DATE"))) and a <= day <= b]
        if len(rows) < PAGE or (page + 1) * PAGE >= (_num(body.get("list_total_count")) or 0):
            break
    return out


def fetch_running(key: str, day: dt.date) -> dict:
    """day 에 진행 중인 공연 행(서울 전체) → {"rows", "failed": {장르: 이유}}. 6시간 캐시, 실패는 60초만 기억, 전부 실패하면 ExternalError."""
    ck = ("culture", day.isoformat())
    with _lock:
        hit = _cache.get(ck)
    if hit and hit[0] > _clock():
        if isinstance(hit[1], ExternalError):
            raise hit[1]
        return hit[1]

    def one(code: str):
        try:
            return _genre_rows(key, code, day), None
        except ExternalError as e:
            return [], e

    with ThreadPoolExecutor(max_workers=len(GENRES)) as pool:
        results = list(pool.map(one, GENRES))
    failed = {g: e.reason for g, (_, e) in zip(GENRES, results) if e is not None}
    all_failed = len(failed) == len(GENRES)
    value = next(e for _, e in results if e) if all_failed else {"rows": [r for rs, _ in results for r in rs], "failed": failed}
    with _lock:
        _cache[ck] = (_clock() + (FAIL_TTL_S if all_failed else PARTIAL_TTL_S if failed else CACHE_TTL_S), value)
    if all_failed:
        log.warning("culture: 서울시 문화행사 조회 실패 (%s)", value.reason)
        raise value
    return value


def row_events(r: dict, day: dt.date, area: str, places: list[dict]) -> list[dict]:
    """공연 한 행의 그날 저녁(17시 이후) 회차들 → events.json 형식(+선택 필드 end_estimated·runtime_min·genre·live). 못 읽으면 []."""
    genre, place, title = str(r.get("CODENAME") or ""), str(r.get("PLACE") or "").strip(), str(r.get("TITLE") or "").strip()
    starts = show_starts(r.get("PRO_TIME"), day, EVENING_FROM) if title else None
    if not starts:
        return []
    la, lo = _num(r.get("LAT")), _num(r.get("LOT"))
    ll = (la, lo) if la is not None and lo is not None and 33 <= la <= 39 and 124 <= lo <= 132 else None
    code = _venue_code(area, place)
    if code is None and ll:
        code, _ = nearest_place(ll, [p for p in places if isinstance(p, dict) and (area == AUTO or p.get("area") == area)])
    seats = next((n for names, n in VENUE_SEATS if any(_squash(a) in _squash(place) for a in names)), None)
    sid = "scl-" + hashlib.md5(f"{title}|{place}|{r.get('STRTDATE')}".encode()).hexdigest()[:8]
    out = []
    for hhmm in starts:
        start = dt.datetime(day.year, day.month, day.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=KST)
        out.append({
            "id": f"{sid}-{start:%Y%m%d%H%M}", "series_id": sid, "title": title, "kind": "performance" if genre in ("연극", "무용", "뮤지컬/오페라") else "concert",
            "category": genre, "venue_code": code, "venue_name": place, "hall": place, "lat": ll[0] if ll else None,
            "lng": ll[1] if ll else None, "area": area, "start": start.isoformat(), "end": estimate_end(start, genre).isoformat(),
            "times_known": True, "end_assumed": True, "end_estimated": True, "runtime_min": RUNTIME_MIN.get(genre, 120), "genre": genre,
            "time_text": str(r.get("PRO_TIME") or ""), "seat_scale": seats,
            "expected_attendance": int(seats * FILL_RATE) if seats else DEFAULT_ATTENDANCE,
            "attendance_basis": {"seats": seats, "method": "seats_x_fill" if seats else "assumed_default",
                                 "fill_rate_assumed": FILL_RATE if seats else None, "note": "정원 × 가정 점유율, 정원을 모르면 기본값(가정치)"},
            "is_free": str(r.get("IS_FREE") or "") == "무료", "fee": (r.get("USE_FEE") or "").strip() or None, "gu": r.get("GUNAME"),
            "url": r.get("HMPG_ADDR") or None, "poster": r.get("MAIN_IMG") or None, "source": "seoul-culture", "live": True})
    return out


def _same_show(a: dict, b: dict) -> bool:
    """같은 시각(분)이고 장소 이름이 겹치면(3자 이상) 같은 공연."""
    if str(a.get("start") or "")[:16] != str(b.get("start") or "")[:16]:
        return False
    na, nb = ([_squash(e.get(k)) for k in ("venue_name", "hall") if e.get(k)] for e in (a, b))
    return any(min(len(x), len(y)) >= 3 and (x in y or y in x) for x in na for y in nb)


def merge_rank(static: list[dict], live: list[dict]) -> tuple[list[dict], int]:
    """큐레이션한 기존 행사(static)는 모두 두고 live 중 같은 장소·시각인 것만 뺀다. 순서: 날짜, 정원 큰 순, 시각."""
    kept: list[dict] = []
    for e in live:
        if not any(_same_show(e, o) for o in static + kept):
            kept.append(e)
    rows = sorted(static + kept, key=lambda e: (str(e.get("start") or "")[:10] or "9999", -float(e.get("seat_scale") or e.get("expected_attendance") or 0),
                                                str(e.get("start") or ""), str(e.get("id"))))
    return rows, len(live) - len(kept)


def area_of_gu(gu: Any) -> str | None:
    """자치구 이름 → 핵심 지역 id(잠실·마포·여의도), 서울 다른 구는 "auto", 서울 밖·모르면 None."""
    g = str(gu or "").strip()
    for aid, meta in AREA_META.items():
        if any(g == n for n, _ in meta.get("gu", [])):
            return aid
    return AUTO if g in SEOUL_GU else None


def events(svc: Any, area: str | None, sample_events: list[dict], now: dt.datetime, places: list[dict] | None = None) -> dict:
    """area 가 핵심 지역 id 면 그 구의 공연만(예전과 같음). area 가 없거나 "all" 이면 서울 25개 구 전체: 핵심 3개 구는 그 지역 id,
    나머지 구는 area="auto"(좌표가 있는 공연만. 동선은 /api/plan area=auto + center 로 만든다)."""
    every = area in ALL_AREAS
    sample = [e for e in sample_events if isinstance(e, dict) and (every or e.get("area") == area)]
    base = {"area": "all" if every else area, "events": sample, "sample_count": len(sample), "kopis": [], "kopis_events": [], "culture_events": [],
            "culture_count": 0, "fallback": False, "sources": ["events.json(sample)"], "attribution": None}
    key, day = svc.key("SEOUL_API_KEY"), now.astimezone(KST).date()
    try:
        if not key:
            raise ExternalError("no_key")
        got = fetch_running(key, day)
        svc._note("culture", None)
    except ExternalError as e:
        if e.reason != "no_key":
            svc._note("culture", e)
        return {**base, "fallback": True, "fallback_reason": e.reason, "fallback_message": _reason_ko(e.reason)}
    cutoff = now - dt.timedelta(hours=RECENT_END_H)
    live: list[dict] = []
    for r in got["rows"]:
        a = area_of_gu(r.get("GUNAME")) if every else (area if any(str(r.get("GUNAME") or "").strip() == n for n, _ in AREA_META.get(area, {}).get("gu", [])) else None)
        if a is None:
            continue
        ap = [p for p in places or [] if isinstance(p, dict) and (a == AUTO or p.get("area") == a)]
        for e in row_events(r, day, a, ap):
            if a == AUTO and e.get("lat") is None:
                continue                                  # 좌표 없는 핵심 지역 밖 공연은 동선을 만들 수 없다
            if dt.datetime.fromisoformat(e["end"]) >= cutoff:
                live.append(e)
    merged, dropped = merge_rank(sample, live)
    svc.kopis_events.update({e["id"]: e for e in live})     # id 로 다시 찾는 곳(컨시어지)을 위해 KOPIS 회차 사전에 함께 둔다
    return {**base, "events": merged, "culture_events": live, "culture_count": len(live),
            "sources": ["events.json(sample)", "서울시 문화행사 정보(OA-15486)"], "attribution": "출처: 서울 열린데이터광장 (서울시 문화행사 정보)",
            "culture": {"date": day.isoformat(), "duplicates_dropped": dropped, "failed_genres": got["failed"] or None, "running_rows": len(got["rows"]),
                        "evening_parsed_rows": sum(bool(show_starts(r.get("PRO_TIME"), day, EVENING_FROM)) for r in got["rows"])}}
