"""events.json: real upcoming events (Seoul open data) + labelled sample events for the big venues.

Run: SEOUL_API_KEY=... python -P app/pipeline/build_events.py [--days 45] [--today YYYY-MM-DD] [--refresh]
     python -P app/pipeline/build_events.py --fetch-only      (download raw rows only)
Without SEOUL_API_KEY the newest cached raw file is used (then the dataset's sheet CSV download).

Sources (untrusted downloads, cached in app/pipeline/raw/<ID>/; the API key is read from the environment only and is
never logged or written: the raw files hold rows only):
  OA-15486 서울시 문화행사 정보          Open API culturalEventInfo   공연·축제 (OA-23041 aiViewCulture = same 19,789 rows)
  OA-15497 서울시 체육시설 공연행사 정보  Open API stadiumScheduleInfo  잠실종합운동장·주경기장·야구장·실내체육관 일정
  OA-15487 서울시 문화공간 정보          Open API culturalSpaceInfo   hall coordinates (SEAT_CNT is almost always empty)
  OA-16021 서울시 공연장 인허가 정보      Open API LOCALDATA_030601    영업상태 + EPSG:5174 coordinates (operating check)
  data.go.kr 15119078 문화체육관광부_전국공공체육시설 현황 (2021-12 기준 xlsx, raw/DGK-15119078/)  관람석 좌석수 of the
                                     big venues (잠실 주경기장·야구장·실내체육관·학생체육관, KSPO DOME, 서울월드컵경기장 …)

Output = SPEC §3 events schema + extra fields. One row per event *night* (a run is capped at MAX_NIGHTS rows):
  id                "sc-<hash>-<yyyymmdd>" (문화행사), "st-<seq>-<yyyymmdd>" (체육시설), sample ids unchanged ("ev-001" …)
  source            "seoul-culture" | "seoul-stadium" | "sample"  ("kopis" rows are added at runtime by server/external.py)
  times_known       start time parsed from the row's own time text (PRO_TIME / USE_TIME); else a default and False
  expected_attendance + attendance_basis {"method": "seats_x_fill"|"assumed_default"|"assumed_sample", "seats",
                    "seat_source", "fill_rate_assumed", "note"}
  occurrences       all nights of the run inside the window; series_id groups the rows of one run
Coverage report: app/pipeline/work/events_coverage.json (per source: rows, window, areas, kept, dropped by reason).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AREAS, DATA, KST, PIPE, RAW, area_of, haversine_m, read_json, transformer, write_json  # noqa: E402

API_BASE = "http://openapi.seoul.go.kr:8088"
PAGE = 1000
SERVICES = {  # dataset id -> Open API service name
    "OA-15486": "culturalEventInfo",
    "OA-23041": "aiViewCulture",        # 신판, 같은 원천(서울문화포털). 2026-11-24 기준 OA-15486과 같은 19,789행 → 기본은 안 받음
    "OA-15497": "stadiumScheduleInfo",
    "OA-15487": "culturalSpaceInfo",
    "OA-16021": "LOCALDATA_030601",
}
DEFAULT_FETCH = ["OA-15486", "OA-15497", "OA-15487", "OA-16021"]
WORK = PIPE / "work"
T = "+09:00"

WINDOW_DAYS = 45
MAX_NIGHTS = 7               # rows per run (the next 7 nights); occurrences keeps every night in the window
LONG_FESTIVAL_DAYS = 31      # 축제 longer than this (season-long, city-wide) has no single exit wave → dropped
FILL = {"concert": 0.75, "festival": 0.75, "baseball": 0.6}   # 0.75 = KOPIS_FILL_BASE (server/external.py); 0.6 assumed
RUNTIME_MIN = {"concert": 120, "festival": 180, "baseball": 180}
DEFAULT_START = {"concert": (19, 30), "festival": (18, 0), "baseball": (18, 30)}
DEFAULT_SEATS = {"concert": 150, "festival": 500, "baseball": 1000}   # assumed when the hall's capacity is unknown

PERFORMANCE = {"콘서트", "클래식", "국악", "독주/독창회", "뮤지컬/오페라", "연극", "무용"}
PRO_SPORT = re.compile(r"프로야구|프로농구|프로배구|프로축구|KBO|KBL|WKBL|V-?리그|K리그|올스타|국가대표|A매치|챔피언스|포스트시즌|한국시리즈")
LICENCE_URL = "https://www.data.go.kr/data/15119078/fileData.do"

# ---------------------------------------------------------------- big venues
# Coordinates: hall points (approximate, for display/routing). seats/capacity come from 15119078 (parsed at build time,
# FALLBACK_SEATS only if the xlsx is missing). Venue codes are 121-place codes.
BIG_VENUES = [
    {"key": "jamsil-main", "hall": "잠실종합운동장 주경기장(올림픽주경기장)", "sheet": "육상경기장", "facility": "잠실종합운동장",
     "venue_code": "POI109", "lat": 37.5157, "lng": 127.0727, "aliases": ["올림픽주경기장", "잠실주경기장", "잠실종합운동장"]},
    {"key": "jamsil-aux", "hall": "잠실보조경기장", "sheet": "육상경기장", "facility": "잠실보조경기장",
     "venue_code": "POI109", "lat": 37.5178, "lng": 127.0741, "aliases": ["잠실보조경기장"]},
    {"key": "jamsil-baseball", "hall": "잠실야구장", "sheet": "야구장", "facility": "잠실 야구장",
     "venue_code": "POI109", "lat": 37.5122, "lng": 127.0719, "aliases": ["잠실야구장", "잠실 야구장"]},
    {"key": "jamsil-arena", "hall": "잠실실내체육관", "sheet": "구기체육관", "facility": "잠실실내체육관",
     "venue_code": "POI109", "lat": 37.5161, "lng": 127.0757, "aliases": ["잠실실내체육관"]},
    {"key": "jamsil-student", "hall": "잠실학생체육관", "sheet": "구기체육관", "facility": "서울시교육청학생체육관",
     "venue_code": "POI109", "lat": 37.5170, "lng": 127.0700, "aliases": ["학생체육관"]},
    {"key": "kspo-dome", "hall": "KSPO DOME(올림픽공원)", "sheet": "구기체육관", "facility": "올림픽공원 제1체육관",
     "venue_code": "POI127", "lat": 37.5199, "lng": 127.1272, "aliases": ["KSPO DOME", "KSPO돔", "케이스포돔", "체조경기장"],
     "match_note": "15119078의 '올림픽공원 제1체육관'(1986, 핸드볼·체조)을 옛 체조경기장 = KSPO DOME으로 매칭(가정)"},
    {"key": "olympic-handball", "hall": "핸드볼경기장(올림픽공원)", "sheet": "구기체육관", "facility": "올림픽공원 제2체육관",
     "venue_code": "POI127", "lat": 37.5208, "lng": 127.1198, "aliases": ["핸드볼경기장"],
     "match_note": "'올림픽공원 제2체육관'(핸드볼·펜싱)으로 매칭(불확실: 2011 재건축 전 수치일 수 있음)"},
    {"key": "woori-art-hall", "hall": "우리금융아트홀(올림픽역도경기장)", "sheet": "투기체육관", "facility": "올림픽역도경기장",
     "venue_code": "POI127", "lat": 37.5210, "lng": 127.1162, "aliases": ["우리금융아트홀", "역도경기장"]},
    {"key": "worldcup", "hall": "서울월드컵경기장", "sheet": "축구장", "facility": "서울월드컵경기장",
     "venue_code": "POI106", "lat": 37.5683, "lng": 126.8972, "aliases": ["서울월드컵경기장", "상암월드컵경기장"]},
    {"key": "gocheok", "hall": "고척스카이돔", "sheet": "야구장", "facility": "고척스카이돔 야구장",
     "venue_code": None, "lat": 37.4982, "lng": 126.8672, "aliases": ["고척스카이돔", "고척돔"],
     "match_note": "구로구, 세 대상 지역 bbox 밖 → 행사는 events.json에 넣지 않는다(용량만 기록)"},
]
STADIUM_FACILITY = {"올림픽주경기장": "jamsil-main", "잠실종합운동장": "jamsil-main", "잠실종합운동장 광장": "jamsil-main",
                    "잠실보조경기장": "jamsil-aux", "잠실야구장": "jamsil-baseball", "잠실실내체육관": "jamsil-arena"}
FALLBACK_SEATS = {"jamsil-main": (69599, 100000), "jamsil-aux": (1809, 4000), "jamsil-baseball": (24278, 25000),
                  "jamsil-arena": (11044, 20000), "jamsil-student": (5400, None), "kspo-dome": (14595, None),
                  "olympic-handball": (6858, None), "woori-art-hall": (1184, None), "worldcup": (66704, None),
                  "gocheok": (16744, 16744)}
# Halls without a documented seat count in our data. Values are the operators' commonly published seat counts,
# NOT verified in this pipeline (WebSearch unavailable) → attendance_basis.seat_source = "assumed".
HALL_SEATS_ASSUMED = [(["롯데콘서트홀"], 2036), (["샤롯데"], 1241)]

# Sample events: all 14 rows of data/events_sample.json (the pre-2026-11-24 synthetic file, titles "[샘플]") are kept
# with their ids, times and attendance, because the demo, tests and score caches use them (ev-002, ev-006 …).
# A sample is dropped only when a real event at the same venue_code on the same date replaces it.
SAMPLE_FILE = "events_sample.json"


# ============================================================ raw download (API key from env only)
def _api_rows(service: str, key: str) -> list[dict]:
    import httpx
    rows: list[dict] = []
    start, total = 1, None
    with httpx.Client(timeout=httpx.Timeout(60.0, read=180.0)) as c:
        while total is None or start <= total:
            end = start + PAGE - 1
            r = c.get(f"{API_BASE}/{key}/json/{service}/{start}/{end}/")
            j = r.json()
            body = j.get(service)
            if not isinstance(body, dict):      # {"RESULT": {...}} = error (the message never contains the key)
                res = j.get("RESULT") or {}
                raise RuntimeError(f"{service}: {res.get('CODE')} {res.get('MESSAGE')}")
            total = int(body.get("list_total_count") or 0)
            rows += body.get("row") or []
            start = end + 1
    return rows


def _sheet_rows(inf_id: str) -> list[dict]:
    """No key: the dataset's own sheet CSV download (download.py mechanism). Column names are Korean there."""
    import download as D
    from common import read_csv_path
    with D.client() as c:
        p = D.download_sheet(c, inf_id)
    return read_csv_path(p, dtype=str).fillna("").to_dict("records")


def fetch(inf_id: str, refresh: bool = False, today: dt.date | None = None) -> tuple[list[dict], dict]:
    """Rows of one dataset + provenance. Cache: raw/<ID>/<service>_<YYYYMMDD>.json (rows only)."""
    service = SERVICES[inf_id]
    d = RAW / inf_id
    d.mkdir(parents=True, exist_ok=True)
    stamp = (today or dt.date.today()).strftime("%Y%m%d")
    path = d / f"{service}_{stamp}.json"
    key = os.environ.get("SEOUL_API_KEY", "").strip()
    if path.is_file() and not refresh:
        return json.loads(path.read_text(encoding="utf-8")), {"method": "api_cache", "file": path.name}
    if key and key != "sample":
        try:
            rows = _api_rows(service, key)
            path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            print(f"  {inf_id} {service}: {len(rows)} rows via Open API -> raw/{inf_id}/{path.name}")
            return rows, {"method": "open_api", "file": path.name}
        except Exception as e:  # network / quota → cache
            print(f"  !! {inf_id} Open API failed: {type(e).__name__}: {str(e)[:120]}")
    cached = sorted(d.glob(f"{service}_*.json"))
    if cached:
        p = cached[-1]
        print(f"  {inf_id}: using cached raw/{inf_id}/{p.name}")
        return json.loads(p.read_text(encoding="utf-8")), {"method": "api_cache", "file": p.name}
    rows = _sheet_rows(inf_id)
    print(f"  {inf_id}: {len(rows)} rows via sheet CSV (Korean column names; only the API field names are parsed)")
    return rows, {"method": "sheet_csv", "file": "sheet.csv"}


# ============================================================ capacities (15119078)
def facility_seats() -> tuple[dict, dict]:
    """{venue key: {"seats", "capacity", "facility", "sheet"}} from the 공공체육시설 현황 xlsx (+ provenance)."""
    import pandas as pd
    files = sorted((RAW / "DGK-15119078").glob("*.xlsx"))
    out, meta = {}, {"dataset": "15119078", "file": files[-1].name if files else None, "basis_date": "2021-12-31"}
    if not files:
        meta["fallback"] = True
        for v in BIG_VENUES:
            s, cap = FALLBACK_SEATS[v["key"]]
            out[v["key"]] = {"seats": s, "capacity": cap, "facility": v["facility"], "sheet": v["sheet"], "fallback": True}
        return out, meta
    sheets: dict = {}
    for v in BIG_VENUES:
        if v["sheet"] not in sheets:
            df = pd.read_excel(files[-1], sheet_name=v["sheet"], header=None).astype(str)
            h1 = [x.strip() for x in df.iloc[1].tolist()]
            h2 = [x.replace(" ", "").strip() for x in df.iloc[2].tolist()]
            sheets[v["sheet"]] = (df, h1.index("시설명"), h2.index("좌석수"),
                                  next((i for i, x in enumerate(h2) if x == "수용인원"), None))
        df, i_name, i_seat, i_cap = sheets[v["sheet"]]
        names = df.iloc[:, i_name].str.replace(r"\s+", " ", regex=True).str.strip()
        hit = df[names == v["facility"]]
        if hit.empty:
            s, cap = FALLBACK_SEATS[v["key"]]
            out[v["key"]] = {"seats": s, "capacity": cap, "facility": v["facility"], "sheet": v["sheet"], "fallback": True}
            continue
        row = hit.iloc[0]
        num = lambda x: int(float(str(x).replace(",", ""))) if re.fullmatch(r"[\d,]+(\.0+)?", str(x).strip()) else None  # noqa
        out[v["key"]] = {"seats": num(row.iloc[i_seat]), "capacity": num(row.iloc[i_cap]) if i_cap is not None else None,
                         "facility": v["facility"], "sheet": v["sheet"]}
    return out, meta


def _norm(s: str) -> str:
    return re.sub(r"[\s()\[\]·,]", "", str(s or "")).upper()


def big_venue_for(text: str) -> dict | None:
    t = _norm(text)
    for v in BIG_VENUES:
        if any(_norm(a) in t for a in v["aliases"]):
            return v
    return None


# ============================================================ time text parser (PRO_TIME / USE_TIME)
WD = {c: i for i, c in enumerate("월화수목금토일")}
RE_YEAR = re.compile(r"\d{4}\s*년|\d{4}\s*[.\-]\s*(?=\d{1,2}\s*[.\-])")
RE_MD = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?")
RE_DOM_RANGE = re.compile(r"(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?\s*[~\-–]\s*(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?")
RE_DOM = re.compile(r"(?<![\d])(\d{1,2})\s*일(?!\s*[간동정반])(?:\s*\([월화수목금토일]\))?")
RE_WD_RANGE = re.compile(r"([월화수목금토일])(?:요일)?\s*[~\-–]\s*([월화수목금토일])(?:요일)?(?![가-힣])")
RE_WD = re.compile(r"([월화수목금토일])요일|\(([월화수목금토일])\)|(?:^|(?<=[\s,·/매주]))([월화수목금토일])"
                   r"(?=\s*[·,]\s*[월화수목금토일]|\s+\d|\s*$|\s*(?:정기)?휴|\s*및|\s*[~\-–])")
RE_DATE_SPLIT = re.compile(r"(?<=[\d)분시MmT])\s+(?=(?:\d{4}\s*년\s*)?(?:\d{1,2}\s*월\s*)?\d{1,2}\s*일\s*\()")
RE_TIME = re.compile(r"(?P<ap>오전|오후|AM|PM|am|pm)?\s*(?P<h>\d{1,2})\s*(?::\s*(?P<m>\d{2})|시(?:\s*(?P<m2>\d{1,2})\s*분|\s*(?P<half>반))?)"
                     r"(?:\s*(?P<ap2>AM|PM|am|pm))?|(?P<h3>\d{1,2})\s*(?P<ap3>AM|PM|am|pm)")
RE_EXCL = re.compile(r"휴무|휴관|휴일|제외|쉽니다|미운영|없음")


def _tok_time(m: re.Match) -> tuple[int, int, bool]:
    """(hour, minute, used_colon_or_ampm)."""
    if m.group("h3"):
        h, mi, ap = int(m.group("h3")), 0, m.group("ap3").upper()
    else:
        h = int(m.group("h"))
        mi = int(m.group("m") or m.group("m2") or (30 if m.group("half") else 0))
        ap = (m.group("ap") or m.group("ap2") or "").upper()
    explicit = bool(ap) or bool(m.group("m"))
    if ap in ("오후", "PM") and h < 12:
        h += 12
    elif ap in ("오전", "AM") and h == 12:
        h = 0
    elif not explicit and 1 <= h <= 8:      # '7시' without 오전/오후 → evening (assumption for shows and games)
        h += 12
    return h, mi, explicit


def _times(text: str) -> list[tuple[tuple[int, int], tuple[int, int] | None]]:
    toks = [m for m in RE_TIME.finditer(text) if (m.group("h3") or m.group("m") is not None or "시" in m.group(0))]
    out, i = [], 0
    while i < len(toks):
        a = _tok_time(toks[i])
        if a[0] > 30 or a[1] > 59:
            i += 1
            continue
        if i + 1 < len(toks) and re.fullmatch(r"\s*[~\-–]\s*", text[toks[i].end():toks[i + 1].start()]):
            b = _tok_time(toks[i + 1])
            if b[0] <= 30 and b[1] <= 59:
                hb = b[0] + 12 if (not b[2] and b[0] < a[0] and b[0] + 12 >= a[0] and b[0] <= 12) else b[0]
                out.append(((a[0], a[1]), (hb, b[1])))
                i += 2
                continue
        out.append(((a[0], a[1]), None))
        i += 1
    return out


def _days(text: str) -> tuple[dict, str]:
    """Day restriction of one segment: {"md": set, "dom": set, "wd": set} and the text with day tokens removed."""
    s = RE_YEAR.sub(" ", text)
    md, dom, wd = set(), set(), set()
    for m in RE_MD.finditer(s):
        md.add((int(m.group(1)), int(m.group(2))))
    s = RE_MD.sub(" ", s)
    for m in RE_DOM_RANGE.finditer(s):
        a, b = int(m.group(1)), int(m.group(2))
        dom.update(range(a, b + 1) if a <= b else [a, b])
    s = RE_DOM_RANGE.sub(" ", s)
    for m in RE_DOM.finditer(s):
        dom.add(int(m.group(1)))
    s = RE_DOM.sub(" ", s)
    for m in RE_WD_RANGE.finditer(s):
        a, b = WD[m.group(1)], WD[m.group(2)]
        wd.update(range(a, b + 1) if a <= b else list(range(a, 7)) + list(range(0, b + 1)))
    s2 = RE_WD_RANGE.sub(" ", s)
    for m in RE_WD.finditer(s2):
        c = m.group(1) or m.group(2) or m.group(3)
        wd.add(WD[c])
    if re.search(r"주말", s2):
        wd.update({5, 6})
    if re.search(r"평일|주중", s2):
        wd.update(range(5))
    return {"md": md, "dom": dom, "wd": wd}, s


def parse_schedule(text: str) -> list[dict]:
    """Segments [{"md","dom","wd","times":[((h,m),(h,m)|None)], "exclude": bool}] of a free-text time field.

    Strong separators (/ | ; newline) split independent schedules. Inside one, comma parts that carry no day token
    inherit the previous part's days ("27일(금) 15:00, 19:30").
    """
    segs = []
    text = RE_DATE_SPLIT.sub(" / ", str(text or ""))       # "1월 31일(토) 6PM 2월 1일(일) 5PM" → two schedules
    for strong in re.split(r"[/|;\n*※]+", text):
        last = {"md": set(), "dom": set(), "wd": set()}
        excl = bool(RE_EXCL.search(strong))                # "일, 월 및 한글날 휴무": every part is a closed day
        for part in re.split(r",(?!\d{3})", strong):
            if not part.strip():
                continue
            days, rest = _days(part)
            if not (days["md"] or days["dom"] or days["wd"]):
                days = {k: set(v) for k, v in last.items()}
            else:
                last = days
            segs.append({**days, "times": [] if excl else _times(rest), "exclude": excl})
    return segs


def _applies(seg: dict, d: dt.date) -> bool:
    if seg["md"] or seg["dom"]:
        return (d.month, d.day) in seg["md"] or d.day in seg["dom"]
    if seg["wd"]:
        return d.weekday() in seg["wd"]
    return True


def nights(segs: list[dict], run_from: dt.date, run_to: dt.date, w0: dt.date, w1: dt.date) -> list[dt.date]:
    lo, hi = max(run_from, w0), min(run_to, w1)
    days = [lo + dt.timedelta(days=i) for i in range((hi - lo).days + 1)] if lo <= hi else []
    inc = [s for s in segs if not s["exclude"] and (s["times"] or s["md"] or s["dom"] or s["wd"])]
    exc = [s for s in segs if s["exclude"] and (s["md"] or s["dom"] or s["wd"])]
    out = []
    for d in days:
        if any(_applies(s, d) for s in exc):
            continue
        if inc and not any(_applies(s, d) for s in inc):
            continue
        out.append(d)
    return out


def night_times(segs: list[dict], d: dt.date, kind: str) -> tuple[dt.datetime, dt.datetime, bool, bool]:
    """(start, end, times_known, end_assumed) for one night: the latest show that applies to that date."""
    cand = [t for s in segs if not s["exclude"] and _applies(s, d) for t in s["times"]]
    if cand:
        (h, m), e = max(cand, key=lambda t: t[0])
        start = dt.datetime(d.year, d.month, d.day, tzinfo=KST) + dt.timedelta(hours=h, minutes=m)
        if e:
            end = dt.datetime(d.year, d.month, d.day, tzinfo=KST) + dt.timedelta(hours=e[0], minutes=e[1])
            if end <= start:
                end += dt.timedelta(days=1)
            return start, end, True, False
        return start, start + dt.timedelta(minutes=RUNTIME_MIN[kind]), True, True
    h, m = DEFAULT_START[kind]
    start = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=KST)
    return start, start + dt.timedelta(minutes=RUNTIME_MIN[kind]), False, True


# ============================================================ geography
def place_matcher():
    from shapely.geometry import Point, Polygon
    places = [p for p in read_json("places.json") if p.get("area")]
    polys = [(p, Polygon([(x, y) for y, x in p["polygon"]])) for p in places if len(p.get("polygon") or []) >= 3]

    def match(lat: float, lng: float, area: str) -> tuple[dict, dict]:
        pt = Point(lng, lat)
        inside = [p for p, g in polys if p["area"] == area and g.contains(pt)]
        if inside:
            best = min(inside, key=lambda p: haversine_m(lat, lng, p["lat"], p["lng"]))
            return best, {"method": "polygon", "distance_m": round(haversine_m(lat, lng, best["lat"], best["lng"]))}
        cand = [p for p in places if p["area"] == area]
        best = min(cand, key=lambda p: haversine_m(lat, lng, p["lat"], p["lng"]))
        return best, {"method": "nearest_place_center", "distance_m": round(haversine_m(lat, lng, best["lat"], best["lng"]))}
    return match, {p["code"]: p for p in places}


def licence_index(rows: list[dict]) -> list[dict]:
    tr = transformer(5174)
    out = []
    for r in rows:
        if str(r.get("TRDSTATENM", "")).strip() != "영업/정상":
            continue
        try:
            x, y = float(str(r.get("X")).strip()), float(str(r.get("Y")).strip())
        except ValueError:
            continue
        lng, lat = tr.transform(x, y)
        if area_of(lat, lng):
            out.append({"name": str(r.get("BPLCNM", "")).strip(), "lat": lat, "lng": lng})
    return out


def nearest_licence(lic: list[dict], lat: float, lng: float, hall: str, max_m: float = 200) -> dict | None:
    best, bd = None, max_m
    hn = _norm(hall)
    for x in lic:
        d = haversine_m(lat, lng, x["lat"], x["lng"])
        name_hit = _norm(x["name"])[:4] in hn or hn[:4] in _norm(x["name"])
        if d < bd or (name_hit and d < max_m and (best is None or not best.get("name_match"))):
            best, bd = {"name": x["name"], "distance_m": round(d), "name_match": bool(name_hit),
                        "status": "영업/정상"}, d
    return best


def space_index(rows: list[dict]) -> dict:
    """culturalSpaceInfo: normalised facility name → (lat, lng, seats or None). X_COORD = 위도, Y_COORD = 경도."""
    out = {}
    for r in rows:
        try:
            lat, lng = float(r.get("X_COORD")), float(r.get("Y_COORD"))
        except (TypeError, ValueError):
            continue
        if lat > 90:
            lat, lng = lng, lat
        m = re.search(r"\d[\d,]*", str(r.get("SEAT_CNT") or ""))
        out[_norm(r.get("FAC_NAME"))] = (lat, lng, int(m.group(0).replace(",", "")) if m else None)
    return out


# ============================================================ attendance
def attendance(kind: str, hall: str, big: dict | None, seats_doc: dict, space_seats: int | None,
               sample_value: int | None = None) -> tuple[int, dict]:
    fill = FILL[kind]
    if big is not None:
        s = seats_doc.get(big["key"], {})
        seats = s.get("seats")
        basis = {"seats": seats, "capacity_listed": s.get("capacity"),
                 "seat_source": f"data.go.kr 15119078 전국공공체육시설 현황(2021-12 기준) '{s.get('facility')}' 관람석 좌석수"
                                + (" (파일 없음: 내장값)" if s.get("fallback") else ""),
                 "venue_key": big["key"]}
        if big.get("match_note"):
            basis["match_note"] = big["match_note"]
    else:
        seats = next((n for keys, n in HALL_SEATS_ASSUMED if any(k in hall for k in keys)), None)
        if seats is not None:
            basis = {"seats": seats, "seat_source": "assumed: 운영기관 공개 좌석 수(이 파이프라인에서 원문 미확인)"}
        elif space_seats:
            seats = space_seats
            basis = {"seats": seats, "seat_source": "OA-15487 문화공간 정보 SEAT_CNT"}
        else:
            basis = {"seats": None, "seat_source": None}
    if sample_value is not None:
        basis.update({"method": "assumed_sample", "fill_rate_assumed": None,
                      "note": "샘플 행사의 가정치(공연장 규모 기반). seats는 비교용 문서 수치"
                              + (f" (가정치 = 좌석의 {sample_value / seats:.0%})" if seats else "")})
        return sample_value, basis
    if seats:
        basis.update({"method": "seats_x_fill", "fill_rate_assumed": fill,
                      "note": f"예상 관객 = 좌석 수 × 가정 점유율 {fill:.0%} (가정치)"})
        return int(round(seats * fill)), basis
    n = DEFAULT_SEATS[kind]
    basis.update({"method": "assumed_default", "fill_rate_assumed": None,
                  "note": f"좌석 수 자료 없음 → {kind} 기본값 {n}명(가정치, 소규모 공연장·행사 기준)"})
    return n, basis


# ============================================================ builders
def _date8(s: str) -> dt.date | None:
    s = re.sub(r"\D", "", str(s or ""))[:8]
    try:
        return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def _hash(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:8]


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def culture_events(rows, w0, w1, match, lic, spaces, seats_doc, cov) -> list[dict]:
    out = []
    c = cov.setdefault("OA-15486", {"rows": len(rows), "in_window": 0, "in_areas": 0, "kept_events": 0,
                                    "kept_rows": 0, "dropped": {}, "by_area_category": {}})

    def drop(reason):
        c["dropped"][reason] = c["dropped"].get(reason, 0) + 1

    for r in rows:
        a, b = _date8(r.get("STRTDATE")), _date8(r.get("END_DATE"))
        if not a or not b or b < w0 or a > w1:
            continue
        c["in_window"] += 1
        try:
            lat, lng = float(r.get("LAT")), float(r.get("LOT"))
            if lat > 90:
                lat, lng = lng, lat
        except (TypeError, ValueError):
            hit = spaces.get(_norm(r.get("PLACE")))
            lat, lng = (hit[0], hit[1]) if hit else (None, None)
        area = area_of(lat, lng)
        if not area:
            drop("outside_areas")
            continue
        c["in_areas"] += 1
        cat = str(r.get("CODENAME") or "").strip()
        key = f"{area}:{cat}"
        c["by_area_category"][key] = c["by_area_category"].get(key, 0) + 1
        if cat.startswith("축제"):
            kind = "festival"
            if (b - a).days + 1 > LONG_FESTIVAL_DAYS:
                drop("festival_longer_than_31_days")
                continue
        elif cat in PERFORMANCE:
            kind = "concert"
        else:
            drop(f"category:{cat or '없음'}")
            continue
        text = str(r.get("PRO_TIME") or "")
        segs = parse_schedule(text)
        occ = nights(segs, a, b, w0, w1)
        if not occ:
            drop("no_night_in_window")
            continue
        hall = str(r.get("PLACE") or "").strip()
        place, vmatch = match(lat, lng, area)
        big = big_venue_for(hall)
        sp = spaces.get(_norm(hall))
        att, basis = attendance(kind, hall, big, seats_doc, sp[2] if sp else None)
        sid = "sc-" + _hash(r.get("TITLE"), hall, r.get("STRTDATE"))
        c["kept_events"] += 1
        for d in occ[:MAX_NIGHTS]:
            st, en, known, end_assumed = night_times(segs, d, kind)
            out.append({
                "id": f"{sid}-{d:%Y%m%d}", "series_id": sid, "title": str(r.get("TITLE") or "").strip(),
                "kind": kind, "category": cat, "theme": r.get("THEMECODE") or None,
                "venue_code": place["code"], "venue_name": place["name"], "hall": hall,
                "lat": round(lat, 6), "lng": round(lng, 6), "area": area,
                "start": _iso(st), "end": _iso(en), "times_known": known, "end_assumed": end_assumed,
                "time_text": text[:120] or None,
                "occurrences": [x.isoformat() for x in occ], "run": {"from": a.isoformat(), "to": b.isoformat()},
                "expected_attendance": att, "attendance_basis": basis,
                "is_free": str(r.get("IS_FREE") or "") == "무료", "fee": (str(r.get("USE_FEE") or "")[:80] or None),
                "org": r.get("ORG_NAME") or None, "gu": r.get("GUNAME") or None,
                "url": r.get("HMPG_ADDR") or r.get("ORG_LINK") or None,
                "venue_match": vmatch, "venue_licence": nearest_licence(lic, lat, lng, hall),
                "source": "seoul-culture", "source_dataset": "OA-15486",
                "note": "서울시 문화행사 정보(OA-15486) 실제 행사. 시각은 행사시간(PRO_TIME) 문구로 계산"
                        + ("" if known else "(문구에 시각이 없어 기본 시각 가정)") + ", 예상 관객은 가정치",
            })
            c["kept_rows"] += 1
    return out


def stadium_events(rows, w0, w1, seats_doc, cov) -> list[dict]:
    out = []
    c = cov.setdefault("OA-15497", {"rows": len(rows), "in_window": 0, "in_areas": 0, "kept_events": 0,
                                    "kept_rows": 0, "dropped": {}, "latest_event_date": None, "latest_reg_date": None})
    c["latest_event_date"] = max((str(r.get("EDATE")) for r in rows), default=None)
    c["latest_reg_date"] = max((str(r.get("REG_DATE", ""))[:10] for r in rows), default=None)

    def drop(reason):
        c["dropped"][reason] = c["dropped"].get(reason, 0) + 1

    for r in rows:
        a, b = _date8(r.get("SDATE")), _date8(r.get("EDATE"))
        if not a or not b or b < w0 or a > w1:
            continue
        c["in_window"] += 1
        fac = str(r.get("CODE_TITLE_B") or "").strip()
        big = next((v for v in BIG_VENUES if v["key"] == STADIUM_FACILITY.get(fac)), None)
        if big is None or big["venue_code"] is None:
            drop(f"outside_areas:{fac}")
            continue
        c["in_areas"] += 1
        cat, title = str(r.get("CODE_TITLE_A") or ""), str(r.get("TITLE") or "").strip()
        if cat == "공연":
            kind = "concert"
        elif cat == "스포츠경기" and PRO_SPORT.search(title):
            kind = "baseball"          # SPEC kind enum: 경기 = baseball (농구·축구 포함, category 에 원래 분야)
        elif cat in ("이벤트", "기타") and re.search(r"공연|콘서트|페스티벌|축제|팬미팅", title):
            kind = "festival"
        else:
            drop(f"amateur_or_training:{cat}")
            continue
        text = str(r.get("USE_TIME") or "")
        segs = parse_schedule(text)
        occ = nights(segs, a, b, w0, w1)
        if not occ:
            drop("no_night_in_window")
            continue
        att, basis = attendance(kind, big["hall"], big, seats_doc, None)
        sid = f"st-{r.get('SCH_SEQ')}"
        c["kept_events"] += 1
        for d in occ[:MAX_NIGHTS]:
            st, en, known, end_assumed = night_times(segs, d, kind)
            out.append({
                "id": f"{sid}-{d:%Y%m%d}", "series_id": sid, "title": title, "kind": kind, "category": cat,
                "venue_code": big["venue_code"], "venue_name": None, "hall": big["hall"],
                "lat": big["lat"], "lng": big["lng"], "area": area_of(big["lat"], big["lng"]),
                "start": _iso(st), "end": _iso(en), "times_known": known, "end_assumed": end_assumed,
                "time_text": text[:120] or None, "occurrences": [x.isoformat() for x in occ],
                "run": {"from": a.isoformat(), "to": b.isoformat()},
                "expected_attendance": att, "attendance_basis": basis, "url": r.get("LINK_URL") or None,
                "venue_match": {"method": "facility", "facility": fac},
                "source": "seoul-stadium", "source_dataset": "OA-15497",
                "note": "서울시 체육시설 공연행사 정보(OA-15497) 실제 일정. 예상 관객 = 관람석 × 가정 점유율(가정치)",
            })
            c["kept_rows"] += 1
    return out


def sample_events(places: dict, seats_doc: dict, real: list[dict]) -> tuple[list[dict], list[dict]]:
    """(kept samples, dropped [{id, replaced_by}]) from data/events_sample.json."""
    src = DATA / SAMPLE_FILE
    if not src.is_file():
        raise FileNotFoundError(f"{src} 없음: 샘플 행사 원본(이전 events.json 백업)이 필요합니다")
    rows = json.loads(src.read_text(encoding="utf-8"))
    real_key = {(e["venue_code"], e["start"][:10]): e["id"] for e in real}
    out, dropped = [], []
    for e in rows:
        rep = real_key.get((e["venue_code"], e["start"][:10]))
        if rep:
            dropped.append({"id": e["id"], "replaced_by": rep})
            continue
        e = dict(e)
        big = big_venue_for(e.get("hall") or "")
        n, basis = attendance(e["kind"], e.get("hall") or "", big, seats_doc, None,
                              sample_value=int(e["expected_attendance"]))
        if big is None:
            basis["note"] = "샘플 행사의 가정치(야외·거리 행사 또는 좌석 자료 없는 장소)"
        e.update({"venue_name": places[e["venue_code"]]["name"] if e["venue_code"] in places else e.get("venue_name"),
                  "times_known": False, "expected_attendance": n, "attendance_basis": basis, "source": "sample",
                  "note": "가상 행사(샘플). 실제 일정 아님. 서울시 공개 일정(OA-15486·OA-15497)에 이런 대형 저녁 행사가 아직 "
                          "없어 시연용으로 남김. 관객 수는 공연장 규모 기반 가정치."})
        out.append(e)
    return out, dropped


# ============================================================ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=WINDOW_DAYS)
    ap.add_argument("--today", default=None, help="window start (default: today, KST)")
    ap.add_argument("--refresh", action="store_true", help="re-download even if today's raw file exists")
    ap.add_argument("--fetch-only", action="store_true")
    ap.add_argument("--no-samples", action="store_true", help="real events only")
    args = ap.parse_args()
    w0 = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(KST).date()
    w1 = w0 + dt.timedelta(days=args.days)
    raw, prov = {}, {}
    for inf in DEFAULT_FETCH:
        raw[inf], prov[inf] = fetch(inf, refresh=args.refresh, today=w0)
    if args.fetch_only:
        return
    seats_doc, seats_meta = facility_seats()
    match, places = place_matcher()
    lic = licence_index(raw["OA-16021"])
    spaces = space_index(raw["OA-15487"])
    cov: dict = {}
    real = culture_events(raw["OA-15486"], w0, w1, match, lic, spaces, seats_doc, cov)
    real += stadium_events(raw["OA-15497"], w0, w1, seats_doc, cov)
    for e in real:
        if not e.get("venue_name"):
            e["venue_name"] = places[e["venue_code"]]["name"]
    samples, dropped = ([], []) if args.no_samples else sample_events(places, seats_doc, real)
    events = sorted(samples + real, key=lambda e: (e["start"], e["id"]))
    ids = [e["id"] for e in events]
    assert len(ids) == len(set(ids)), "duplicate event ids"
    write_json("events.json", events, indent=1)

    per = {}
    for e in events:
        k = (e["area"], e["source"])
        per[k] = per.get(k, 0) + 1
    cov_out = {
        "built_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "window": [w0.isoformat(), w1.isoformat()], "provenance": prov,
        "rows_per_area_source": {f"{a}:{s}": n for (a, s), n in sorted(per.items())},
        "series_per_area_source": {f"{a}:{s}": len({e.get("series_id") or e["id"] for e in events
                                                     if e["area"] == a and e["source"] == s})
                                   for (a, s) in sorted(per)},
        "times_known_real": sum(1 for e in real if e["times_known"]), "real_rows": len(real),
        "attendance_methods": {m: sum(1 for e in events if e["attendance_basis"]["method"] == m)
                               for m in ("seats_x_fill", "assumed_default", "assumed_sample")},
        "sources": cov, "samples_kept": [e["id"] for e in samples], "samples_dropped": dropped,
        "capacities": {v["key"]: {"hall": v["hall"], "venue_code": v["venue_code"], **seats_doc.get(v["key"], {}),
                                  **({"match_note": v["match_note"]} if v.get("match_note") else {})}
                       for v in BIG_VENUES},
        "capacity_source": {**seats_meta, "url": LICENCE_URL,
                            "license": "공공누리 제1유형(출처표시), 상업 이용 가능 (data.go.kr 카탈로그)"},
        "assumptions": [f"점유율 {FILL} (0.75 = server/external.py KOPIS_FILL_BASE와 같음, 경기 0.6은 가정)",
                        f"좌석 수 자료가 없으면 기본값 {DEFAULT_SEATS}",
                        f"시각 문구가 없으면 시작 {DEFAULT_START}, 종료 = 시작 + {RUNTIME_MIN}분",
                        f"한 공연의 회차는 창 안 최대 {MAX_NIGHTS}밤까지만 행으로 만든다(occurrences 에 전체 날짜)",
                        f"{LONG_FESTIVAL_DAYS}일보다 긴 축제(시즌·도시 전역형)는 퇴장 인파가 한 밤에 몰리지 않아 뺀다",
                        "전시/미술·교육/체험·영화·기타 분류는 공연 종료 퇴장 인파가 없어 뺀다(coverage 의 dropped 참고)",
                        "'7시'처럼 오전/오후 없는 1~8시는 저녁으로 본다"],
    }
    WORK.mkdir(exist_ok=True)
    (WORK / "events_coverage.json").write_text(json.dumps(cov_out, ensure_ascii=False, indent=1, default=list),
                                               encoding="utf-8")
    print("window", w0, "→", w1)
    print("rows per area/source:", cov_out["rows_per_area_source"])
    print("series per area/source:", cov_out["series_per_area_source"])
    for k, v in cov.items():
        print(f"  {k}: rows {v['rows']}, in window {v['in_window']}, in areas {v['in_areas']}, kept events "
              f"{v['kept_events']} → rows {v['kept_rows']}; dropped {v['dropped']}")
    print("capacities:", {k: v.get("seats") for k, v in seats_doc.items()})


if __name__ == "__main__":
    main()
