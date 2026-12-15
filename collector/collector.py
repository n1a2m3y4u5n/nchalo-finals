#!/usr/bin/env python3
"""nchalo-collector: 서울시 실시간 도시데이터(OA-21285) 상시 수집기 + 읽기 전용 HTTP API.

표준 라이브러리만 쓴다(python:3.12-slim 그대로 실행, pip 설치 없음).

수집
- 121곳 전부 20분, 대상 지역(잠실·마포·여의도) 23곳은 10분 간격. 호출은 주기 안에서 고르게 퍼뜨린다.
- 오류·한도에 걸리면 간격 배수(factor)를 늘리고 쉬었다가, 1시간 동안 오류가 없으면 다시 줄인다.
- 저장(볼륨 /data):
    summary/YYYY-MM-DD.jsonl(.gz)  로컬 수집기(app/pipeline/collect_citydata.py)와 같은 줄 스키마 + "src"
    raw/YYYY-MM-DD.jsonl(.gz)      지금 버리는 원본 블록(인구 전체·12시간 예측, 상권 전체, 지하철·버스 승하차,
                                   주차장, 따릉이, 사고·통제, 재난문자, 행사, 날씨, 도로 평균)
    nchalo.sqlite                  조회용 색인(obs, fcst, feed_log)
  전날 파일은 날짜가 바뀌면 gzip 으로 묶는다.
- 인증키는 환경변수 SEOUL_API_KEY(Fly secret)에서만 읽고 로그·파일에 남기지 않는다.

HTTP (포트 8080, IPv6/IPv4 겸용)
  공개·내부 GET: /health  /history?code=&from=&to=&fields=  /forecast-score?code=&days=  /coverage  /export?kind=&date=
  내부망 전용:   GET·POST /internal/counters/{name}  (X-Internal-Token == NCHALO_INTERNAL_TOKEN, 메인 앱 ai_budget.py)

명령
  python collector.py serve                       수집 + API (기본)
  python collector.py import FILE [--src local]   로컬 수집기 JSONL(.gz) 가져오기(중복 무시)
  python collector.py b64put NAME CHUNK / b64commit NAME SHA256 [--src local]   (백필용, Machines exec)
  python collector.py once --codes POI009         한 번 호출해서 요약 출력(점검용)
  python collector.py score [--code] [--days]     예측 성적 JSON 출력

출처: 서울 열린데이터광장 서울시 실시간 도시데이터(OA-21285).
"""
from __future__ import annotations

import argparse
import base64
import bisect
import collections
import datetime as dt
import functools
import gzip
import hashlib
import hmac
import http.server
import io
import json
import math
import os
import re
import shutil
import socket
import sqlite3
import statistics
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
KST = dt.timezone(dt.timedelta(hours=9))
HERE = Path(__file__).resolve().parent
URL = "http://openapi.seoul.go.kr:8088/{key}/json/citydata/1/5/{code}"
ATTRIBUTION = "출처: 서울 열린데이터광장 (서울시 실시간 도시데이터, OA-21285)"
LEVELS = {"여유": 1, "보통": 2, "약간 붐빔": 3, "붐빔": 4}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


FAST_SEC = env_int("FAST_INTERVAL_SEC", 600)     # 대상 지역 23곳
SLOW_SEC = env_int("SLOW_INTERVAL_SEC", 1200)    # 나머지 98곳
MAX_FACTOR = float(os.environ.get("MAX_BACKOFF_FACTOR", "8"))
MIN_GAP_SEC = float(os.environ.get("MIN_CALL_GAP_SEC", "1.0"))
HTTP_TIMEOUT = env_int("FETCH_TIMEOUT_SEC", 20)
PORT = env_int("PORT", 8080)
HOST = os.environ.get("HOST", "::")
GAP_MIN = env_int("GAP_MIN", 30)                  # /coverage: 이 분 이상 아무 행도 없으면 공백

DATA_DIR = Path(os.environ.get("NCHALO_DATA_DIR", "/data"))
STARTED = time.time()


def set_data_dir(p: str | Path) -> None:
    global DATA_DIR
    DATA_DIR = Path(p)


def db_path() -> Path:
    return DATA_DIR / "nchalo.sqlite"


def now_kst() -> dt.datetime:
    return dt.datetime.now(KST)


def iso(t: dt.datetime) -> str:
    return t.astimezone(KST).isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"{iso(now_kst())} {msg}", flush=True)


# =========================================================================== 요약(로컬 수집기와 같은 스키마)
def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _first(v) -> dict:
    if isinstance(v, list):
        return (v[0] if v and isinstance(v[0], dict) else {}) or {}
    return v if isinstance(v, dict) else {}


def summarize(code: str, d: dict) -> dict:
    """app/pipeline/collect_citydata.py::summarize 와 같은 필드(바꾸면 둘 다 바꾼다)."""
    c = d.get("CITYDATA") or {}
    p = _first(c.get("LIVE_PPLTN_STTS"))
    sub = c.get("LIVE_SUB_PPLTN") or {}
    bus = c.get("LIVE_BUS_PPLTN") or {}
    cm = c.get("LIVE_CMRCL_STTS") or {}
    w = _first(c.get("WEATHER_STTS"))
    return {
        "code": code,
        "name": c.get("AREA_NM"),
        "ppltn_time": p.get("PPLTN_TIME"),
        "congest": p.get("AREA_CONGEST_LVL"),
        "ppltn_min": _f(p.get("AREA_PPLTN_MIN")),
        "ppltn_max": _f(p.get("AREA_PPLTN_MAX")),
        "resident_rate": _f(p.get("RESNT_PPLTN_RATE")),
        "age_20": _f(p.get("PPLTN_RATE_20")),
        "age_30": _f(p.get("PPLTN_RATE_30")),
        "fcst": [{"t": f.get("FCST_TIME"), "lvl": f.get("FCST_CONGEST_LVL"),
                  "min": _f(f.get("FCST_PPLTN_MIN")), "max": _f(f.get("FCST_PPLTN_MAX"))}
                 for f in (p.get("FCST_PPLTN") or []) if isinstance(f, dict)],
        "sub_10_on": [_f(sub.get("SUB_10WTHN_GTON_PPLTN_MIN")), _f(sub.get("SUB_10WTHN_GTON_PPLTN_MAX"))],
        "sub_10_off": [_f(sub.get("SUB_10WTHN_GTOFF_PPLTN_MIN")), _f(sub.get("SUB_10WTHN_GTOFF_PPLTN_MAX"))],
        "sub_30_on": [_f(sub.get("SUB_30WTHN_GTON_PPLTN_MIN")), _f(sub.get("SUB_30WTHN_GTON_PPLTN_MAX"))],
        "sub_time": sub.get("SUB_STN_TIME"),
        "bus_10_on": [_f(bus.get("BUS_10WTHN_GTON_PPLTN_MIN")), _f(bus.get("BUS_10WTHN_GTON_PPLTN_MAX"))],
        "cmrcl_lvl": cm.get("AREA_CMRCL_LVL"),
        "cmrcl_pay_cnt": _f(cm.get("AREA_SH_PAYMENT_CNT")),
        "cmrcl_amt": [_f(cm.get("AREA_SH_PAYMENT_AMT_MIN")), _f(cm.get("AREA_SH_PAYMENT_AMT_MAX"))],
        "cmrcl_time": cm.get("CMRCL_TIME"),
        "temp": _f(w.get("TEMP")),
        "pty": w.get("PRECPT_TYPE"),
        "pm10": _f(w.get("PM10")),
        "n_events": len(c.get("EVENT_STTS") or []),
        "accidents": len(c.get("ACDNT_CNTRL_STTS") or []),
    }


PRK_KEYS = ("PRK_CD", "PRK_NM", "PRK_TYPE", "CPCTY", "CUR_PRK_CNT", "CUR_PRK_TIME", "CUR_PRK_YN", "PAY_YN",
            "LAT", "LNG")
SBIKE_KEYS = ("SBIKE_SPOT_ID", "SBIKE_SPOT_NM", "SBIKE_PARKING_CNT", "SBIKE_RACK_CNT", "SBIKE_SHARED",
              "SBIKE_X", "SBIKE_Y")
RAW_BLOCKS = ("ppltn", "cmrcl", "sub", "bus", "prk", "sbike", "acdnt", "dst", "events", "weather", "road")


def extract_raw(code: str, d: dict) -> dict:
    """C 계획 0장의 '버리는 블록'. CHARGER_STTS·링크별 도로·정류장 목록(정적)은 뺀다."""
    c = d.get("CITYDATA") or {}
    road = c.get("ROAD_TRAFFIC_STTS") if isinstance(c.get("ROAD_TRAFFIC_STTS"), dict) else {}
    return {
        "ppltn": _first(c.get("LIVE_PPLTN_STTS")),           # 성별·연령·상주 비율, REPLACE_YN, FCST_PPLTN 12개
        "cmrcl": c.get("LIVE_CMRCL_STTS") or None,            # 업종별·연령·성별·개인/법인 비율
        "sub": c.get("LIVE_SUB_PPLTN") or None,               # 5·10·30분·누적 승하차
        "bus": c.get("LIVE_BUS_PPLTN") or None,
        "prk": [{k: r.get(k) for k in PRK_KEYS} for r in (c.get("PRK_STTS") or []) if isinstance(r, dict)],
        "sbike": [{k: r.get(k) for k in SBIKE_KEYS} for r in (c.get("SBIKE_STTS") or []) if isinstance(r, dict)],
        "acdnt": c.get("ACDNT_CNTRL_STTS") or [],
        "dst": c.get("LIVE_DST_MESSAGE") or [],
        "events": c.get("EVENT_STTS") or [],
        "weather": _first(c.get("WEATHER_STTS")),
        "road": road.get("AVG_ROAD_DATA") if isinstance(road, dict) else None,
    }


# =========================================================================== 저장소
SCHEMA = """
CREATE TABLE IF NOT EXISTS obs(
  code TEXT NOT NULL, fetched_at TEXT NOT NULL, src TEXT NOT NULL,
  ppltn_time TEXT, congest TEXT, pmin REAL, pmax REAL, row TEXT NOT NULL,
  PRIMARY KEY(code, fetched_at, src)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS obs_fetched ON obs(fetched_at);
CREATE INDEX IF NOT EXISTS obs_ppl ON obs(ppltn_time);
CREATE INDEX IF NOT EXISTS obs_code_ppl ON obs(code, ppltn_time);
CREATE TABLE IF NOT EXISTS fcst(
  code TEXT NOT NULL, issued TEXT NOT NULL, h INTEGER NOT NULL, target TEXT NOT NULL,
  lvl TEXT, pmin REAL, pmax REAL, PRIMARY KEY(code, issued, h)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS fcst_issued ON fcst(issued);
CREATE TABLE IF NOT EXISTS feed_log(ts TEXT NOT NULL, code TEXT, ok INTEGER, ms INTEGER, status TEXT, msg TEXT);
CREATE INDEX IF NOT EXISTS feed_ts ON feed_log(ts);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS counters(name TEXT NOT NULL, key TEXT NOT NULL, value REAL NOT NULL, updated TEXT,
  PRIMARY KEY(name, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS counter_log(ts TEXT NOT NULL, name TEXT NOT NULL, machine TEXT, add_json TEXT);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path()), timeout=30, check_same_thread=False)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA cache_size=-8000")  # 8MB
    return con


def init_db() -> None:
    con = connect()
    con.executescript(SCHEMA)
    con.commit()
    con.close()


def _dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def store_summary(con: sqlite3.Connection, row: dict, src: str) -> bool:
    """요약 한 줄을 obs·fcst 에 넣는다. 이미 있으면(같은 code·fetched_at·src) False."""
    code, fetched = row.get("code"), row.get("fetched_at")
    if not code or not fetched:
        return False
    fcst = row.get("fcst") or []
    slim = {k: v for k, v in row.items() if k not in ("fcst", "src")}
    cur = con.execute(
        "INSERT OR IGNORE INTO obs(code,fetched_at,src,ppltn_time,congest,pmin,pmax,row) VALUES(?,?,?,?,?,?,?,?)",
        (code, fetched, src, row.get("ppltn_time"), row.get("congest"), row.get("ppltn_min"),
         row.get("ppltn_max"), _dumps(slim)))
    issued = row.get("ppltn_time")
    if issued and isinstance(fcst, list):
        con.executemany(
            "INSERT OR IGNORE INTO fcst(code,issued,h,target,lvl,pmin,pmax) VALUES(?,?,?,?,?,?,?)",
            [(code, issued, i + 1, f.get("t"), f.get("lvl"), f.get("min"), f.get("max"))
             for i, f in enumerate(fcst[:12]) if isinstance(f, dict) and f.get("t")])
    return cur.rowcount > 0


def archive_path(kind: str, day: str, gz: bool = False) -> Path:
    return DATA_DIR / kind / (f"{day}.jsonl.gz" if gz else f"{day}.jsonl")


def append_line(kind: str, day: str, obj: dict) -> None:
    p = archive_path(kind, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(_dumps(obj) + "\n")


def compress_old(today: str) -> list[str]:
    """오늘이 아닌 *.jsonl 을 *.jsonl.gz 로 묶는다(이미 .gz 가 있으면 gzip 멤버를 덧붙인다)."""
    done = []
    for kind in ("summary", "raw"):
        d = DATA_DIR / kind
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.jsonl")):
            if p.stem >= today:
                continue
            gzp = p.with_suffix(".jsonl.gz")
            tmp = p.with_suffix(".jsonl.gz.tmp")
            with p.open("rb") as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            if gzp.exists():  # 다중 멤버 gzip: 기존 파일 뒤에 붙인다
                with gzp.open("ab") as out, tmp.open("rb") as add:
                    shutil.copyfileobj(add, out, 1 << 20)
                tmp.unlink()
            else:
                os.replace(tmp, gzp)
            p.unlink()
            done.append(str(gzp.relative_to(DATA_DIR)))
    return done


def iter_archive(kind: str, day: str):
    for p in (archive_path(kind, day, gz=True), archive_path(kind, day)):
        if not p.exists():
            continue
        opener = gzip.open if p.suffix == ".gz" else open
        try:
            with opener(p, "rt", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    yield line
        except (OSError, EOFError):  # 쓰는 중인 파일의 잘린 끝
            continue


# =========================================================================== 호출과 분류
class FetchResult:
    __slots__ = ("status", "data", "ms", "msg", "rc")

    def __init__(self, status: str, data=None, ms: int = 0, msg: str = "", rc: str | None = None):
        self.status, self.data, self.ms, self.msg, self.rc = status, data, ms, msg, rc


def classify(http_status: int | None, rc: str | None, msg: str | None) -> str:
    m = (msg or "").lower()
    if http_status == 429 or rc in ("ERROR-337", "ERROR-338") or "트래픽" in m or "초과" in m or "limit" in m:
        return "limit"
    if rc in ("INFO-100", "ERROR-334"):
        return "auth"
    if http_status and http_status >= 500 or rc == "ERROR-500":
        return "server"
    return "error"


def fetch(code: str, key: str, timeout: float = HTTP_TIMEOUT) -> FetchResult:
    url = URL.format(key=urllib.parse.quote(key, safe=""), code=code)
    req = urllib.request.Request(url, headers={"User-Agent": "nchalo-collector/1.0 (hackathon; +fly.io)",
                                               "Accept": "application/json"})
    t0 = time.monotonic()
    http_status = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            http_status = r.status
            body = r.read()
        ms = int((time.monotonic() - t0) * 1000)
        try:
            d = json.loads(body)
        except ValueError:
            txt = body[:300].decode("utf-8", errors="replace")
            rcm = re.search(r"(INFO|ERROR)-\d{3}", txt)
            rc = rcm.group(0) if rcm else None
            return FetchResult(classify(http_status, rc, txt), ms=ms, msg=txt[:160].replace(key, "***"), rc=rc)
        res = d.get("RESULT") if isinstance(d, dict) else None
        res = res if isinstance(res, dict) else {}
        rc = res.get("RESULT.CODE") or res.get("CODE")
        rmsg = str(res.get("RESULT.MESSAGE") or res.get("MESSAGE") or "")
        if isinstance(d, dict) and isinstance(d.get("CITYDATA"), dict) and (not rc or rc == "INFO-000"):
            return FetchResult("ok", d, ms, rc=rc)
        return FetchResult(classify(http_status, rc, rmsg), ms=ms, msg=rmsg[:160].replace(key, "***"), rc=rc)
    except urllib.error.HTTPError as e:
        ms = int((time.monotonic() - t0) * 1000)
        return FetchResult(classify(e.code, None, str(e.reason)), ms=ms, msg=f"HTTP {e.code}")
    except Exception as e:  # 시간 초과·연결 오류
        ms = int((time.monotonic() - t0) * 1000)
        return FetchResult("net", ms=ms, msg=f"{type(e).__name__}: {str(e)[:120]}".replace(key, "***"))


# =========================================================================== 수집 루프
def load_places() -> list[dict]:
    for p in (HERE / "places.json", DATA_DIR / "places.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise SystemExit("places.json 이 없습니다")


def next_midnight_kst(now: dt.datetime) -> dt.datetime:
    n = (now + dt.timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return n


class Collector:
    def __init__(self, key: str, places: list[dict]):
        self.key = key
        self.fast = [p["code"] for p in places if p.get("area")]
        self.slow = [p["code"] for p in places if not p.get("area")]
        self.tier = {c: "target" for c in self.fast} | {c: "other" for c in self.slow}
        self.factor = 1.0
        self.factor_changed = time.time()
        self.paused_until = 0.0
        self.pause_reason = ""
        self.limit_streak = 0
        self.recent = collections.deque(maxlen=50)
        self.counts = collections.Counter()
        self.counts_day = ""
        self.last_ok: str | None = None
        self.last_error: dict | None = None
        self.last_compress_check = 0.0
        self.events: collections.deque = collections.deque(maxlen=30)
        now = time.time()
        self.due: dict[str, float] = {}
        for i, c in enumerate(self.fast):
            self.due[c] = now + 5 + i * FAST_SEC / max(1, len(self.fast))
        for j, c in enumerate(self.slow):
            self.due[c] = now + 7 + j * SLOW_SEC / max(1, len(self.slow))
        self.stop = threading.Event()

    def interval(self, code: str) -> float:
        return (FAST_SEC if self.tier.get(code) == "target" else SLOW_SEC) * self.factor

    def note(self, msg: str) -> None:
        self.events.append(f"{iso(now_kst())} {msg}")
        log(msg)

    def state(self) -> dict:
        now = time.time()
        return {
            "factor": round(self.factor, 3),
            "interval_min": {"target": round(FAST_SEC * self.factor / 60, 1), "other": round(SLOW_SEC * self.factor / 60, 1)},
            "paused": self.paused_until > now,
            "paused_until": iso(dt.datetime.fromtimestamp(self.paused_until, KST)) if self.paused_until > now else None,
            "pause_reason": self.pause_reason if self.paused_until > now else None,
            "places": {"target": len(self.fast), "other": len(self.slow)},
            "calls_today": dict(self.counts),
            "last_ok": self.last_ok,
            "last_error": self.last_error,
            "recent_error_rate": round(sum(1 for s in self.recent if s != "ok") / len(self.recent), 3) if self.recent else None,
            "events": list(self.events)[-10:],
        }

    def _bump(self, factor: float, why: str) -> None:
        new = min(MAX_FACTOR, max(1.0, factor))
        if abs(new - self.factor) > 1e-9:
            self.note(f"backoff factor {self.factor:.2f} -> {new:.2f} ({why})")
            # 이미 잡힌 다음 호출 시각도 새 간격에 맞춘다
            ratio = new / self.factor
            now = time.time()
            for c, t in self.due.items():
                self.due[c] = now + max(0.0, t - now) * ratio
            self.factor = new
            self.factor_changed = time.time()

    def _pause(self, seconds: float, why: str) -> None:
        self.paused_until = max(self.paused_until, time.time() + seconds)
        self.pause_reason = why
        # 쉬는 동안 밀린 호출이 재개 직후 한꺼번에 나가지 않게 다시 고르게 퍼뜨린다
        base = self.paused_until
        for group, sec in ((self.fast, FAST_SEC), (self.slow, SLOW_SEC)):
            for i, c in enumerate(group):
                self.due[c] = max(self.due[c], base + i * sec * self.factor / max(1, len(group)))
        self.note(f"pause {seconds / 60:.0f} min ({why})")

    def handle(self, code: str, res: FetchResult) -> None:
        self.recent.append(res.status)
        now = time.time()
        if res.status == "ok":
            self.limit_streak = 0
            errs = sum(1 for s in self.recent if s != "ok")
            if self.factor > 1.0 and errs == 0 and now - self.factor_changed > 3600 and len(self.recent) >= 30:
                self._bump(self.factor / 1.5, "1시간 오류 없음")
            return
        self.last_error = {"ts": iso(now_kst()), "code": code, "status": res.status, "rc": res.rc, "msg": res.msg}
        if res.status == "limit":
            self.limit_streak += 1
            self._bump(self.factor * 2, f"호출 한도 {res.rc or ''} {res.msg[:40]}")
            if self.limit_streak >= 3:
                wait = (next_midnight_kst(now_kst()) - now_kst()).total_seconds()
                self._pause(wait, "한도 오류 3회 연속: 자정(KST) 이후 재개")
            else:
                self._pause(1800, "호출 한도")
            self.recent.clear()
        elif res.status == "auth":
            self._pause(1800, f"인증 오류 {res.rc}")
            self.recent.clear()
        else:
            last = list(self.recent)[-20:]
            if len(last) >= 10 and sum(1 for s in last if s != "ok") >= 10:
                self._bump(self.factor * 1.5, f"최근 20회 중 오류 {sum(1 for s in last if s != 'ok')}회")
                self._pause(300, "오류 연속")
                self.recent.clear()

    def run_once(self, con: sqlite3.Connection, code: str) -> FetchResult:
        t = now_kst()
        day = t.strftime("%Y-%m-%d")
        if day != self.counts_day:
            self.counts = collections.Counter()
            self.counts_day = day
        res = fetch(code, self.key)
        self.counts[res.status] += 1
        fetched = iso(t)
        try:
            if res.status == "ok":
                row = summarize(code, res.data)
                row["fetched_at"] = fetched
                row["src"] = "fly"
                append_line("summary", day, row)
                append_line("raw", day, {"code": code, "fetched_at": fetched, "ppltn_time": row.get("ppltn_time"),
                                         **extract_raw(code, res.data)})
                store_summary(con, row, "fly")
                self.last_ok = fetched
            con.execute("INSERT INTO feed_log(ts,code,ok,ms,status,msg) VALUES(?,?,?,?,?,?)",
                        (fetched, code, 1 if res.status == "ok" else 0, res.ms, res.status if res.status == "ok"
                         else f"{res.status}:{res.rc or ''}", res.msg or None))
            con.commit()
        except Exception as e:  # 저장 오류도 루프를 멈추지 않는다
            self.note(f"store error {code}: {type(e).__name__}: {e}")
            try:
                con.rollback()
            except Exception:
                pass
        return res

    def loop(self) -> None:
        con = connect()
        self.note(f"collector start target={len(self.fast)}@{FAST_SEC}s other={len(self.slow)}@{SLOW_SEC}s")
        while not self.stop.is_set():
            try:
                now = time.time()
                if now - self.last_compress_check > 600:
                    self.last_compress_check = now
                    done = compress_old(now_kst().strftime("%Y-%m-%d"))
                    if done:
                        self.note(f"compressed {done}")
                if self.paused_until > now:
                    self.stop.wait(min(30.0, self.paused_until - now))
                    continue
                code = min(self.due, key=self.due.get)
                wait = self.due[code] - now
                if wait > 0:
                    self.stop.wait(min(wait, 10.0))
                    continue
                res = self.run_once(con, code)
                self.due[code] = time.time() + self.interval(code)
                if res.status != "ok":
                    log(f"fetch {code} {res.status} {res.rc or ''} {res.msg[:80]}")
                self.handle(code, res)
                self.stop.wait(MIN_GAP_SEC)
            except Exception:
                log("loop error\n" + traceback.format_exc(limit=5))
                self.stop.wait(30)
        con.close()


# =========================================================================== 조회: 시간 파싱
def parse_when(s: str | None, end: bool = False) -> dt.datetime | None:
    if s is None or not str(s).strip():
        return None
    s = str(s).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        d = dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=KST)
        return d + dt.timedelta(days=1, seconds=-1) if end else d
    s = re.sub(r"(T\d{2}:\d{2}(?::\d{2})?) (\d{2}:?\d{2})$", r"\1+\2", s.replace("Z", "+00:00"))
    t = dt.datetime.fromisoformat(s.replace(" ", "T", 1) if "T" not in s else s)
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return t.astimezone(KST)


def ppl_str(t: dt.datetime) -> str:
    return t.astimezone(KST).strftime("%Y-%m-%d %H:%M")


@functools.lru_cache(maxsize=200_000)
def ppl_minutes(s: str | None) -> int | None:
    """'2026-11-24 13:15' → 분 단위 정수(KST 벽시계 기준)."""
    if not s:
        return None
    try:
        t = dt.datetime.strptime(s[:16].replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return int(t.replace(tzinfo=dt.timezone.utc).timestamp() // 60)


# =========================================================================== 예측 성적(서울시 1~12시간 예측 vs 나중 관측)
def _mid(a, b):
    if a is None and b is None:
        return None
    if a is None or b is None:
        return float(a if a is not None else b)
    return (float(a) + float(b)) / 2.0


def build_obs_index(rows) -> dict[str, tuple[list[int], list[tuple]]]:
    """rows: (code, ppltn_time, congest, pmin, pmax). 같은 ppltn_time 은 처음 값만."""
    tmp: dict[str, dict[int, tuple]] = collections.defaultdict(dict)
    for code, pt, lvl, pmin, pmax in rows:
        m = ppl_minutes(pt)
        if m is None or m in tmp[code]:
            continue
        tmp[code][m] = (LEVELS.get(lvl), _mid(pmin, pmax))
    out = {}
    for code, d in tmp.items():
        ks = sorted(d)
        out[code] = (ks, [d[k] for k in ks])
    return out


def _nearest(idx: tuple[list[int], list[tuple]] | None, m: int, tol: int):
    if not idx:
        return None
    ks, vs = idx
    i = bisect.bisect_left(ks, m)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(ks):
            dm = abs(ks[j] - m)
            if dm <= tol and (best is None or dm < best[0]):
                best = (dm, vs[j])
    return best[1] if best else None


class _Agg:
    __slots__ = ("n", "acc", "w1", "nl", "ae", "se", "ape", "nm", "nmape", "p_acc", "p_nl", "p_ae", "p_nm")

    def __init__(self):
        self.n = self.acc = self.w1 = self.nl = self.nm = self.nmape = 0
        self.ae = self.se = self.ape = 0.0
        self.p_acc = self.p_nl = self.p_nm = 0
        self.p_ae = 0.0

    def add(self, f_lvl, f_mid, o_lvl, o_mid, p_lvl, p_mid):
        self.n += 1
        if f_lvl and o_lvl:
            self.nl += 1
            self.acc += f_lvl == o_lvl
            self.w1 += abs(f_lvl - o_lvl) <= 1
            if p_lvl:
                self.p_nl += 1
                self.p_acc += p_lvl == o_lvl
        if f_mid is not None and o_mid is not None:
            self.nm += 1
            e = f_mid - o_mid
            self.ae += abs(e)
            self.se += e
            if o_mid > 0:
                self.nmape += 1
                self.ape += abs(e) / o_mid
            if p_mid is not None:
                self.p_nm += 1
                self.p_ae += abs(p_mid - o_mid)

    def out(self) -> dict:
        r = lambda v, k=4: None if v is None else round(v, k)  # noqa: E731
        mae = self.ae / self.nm if self.nm else None
        pmae = self.p_ae / self.p_nm if self.p_nm else None
        return {
            "n": self.n,
            "level_acc": r(self.acc / self.nl) if self.nl else None,
            "level_within1": r(self.w1 / self.nl) if self.nl else None,
            "mae": r(mae, 1),
            "mape_pct": r(100 * self.ape / self.nmape, 2) if self.nmape else None,
            "bias": r(self.se / self.nm, 1) if self.nm else None,
            "persistence_acc": r(self.p_acc / self.p_nl) if self.p_nl else None,
            "persistence_mae": r(pmae, 1),
            "skill_mae_vs_persistence": r(1 - mae / pmae, 4) if mae is not None and pmae else None,
        }


def score_forecasts(fcst_rows, obs_index, tol_min: int = 15, max_h: int = 12) -> dict:
    """fcst_rows: (code, issued, h, target, lvl, pmin, pmax). obs_index: build_obs_index 결과.

    - 관측값: target 시각에서 ±tol_min 분 안의 가장 가까운 PPLTN_TIME 관측(같은 장소)
    - 지속성 기준선: 발행 시각(issued = 그 관측의 PPLTN_TIME) 관측값을 그대로 미래 값으로 쓴 경우
    - MAE 는 인구 범위 중간값((min+max)/2)의 절대오차(명)
    """
    by_h = {h: _Agg() for h in range(1, max_h + 1)}
    total = _Agg()
    issues, places, pending, unmatched = set(), set(), 0, 0
    last_obs = {c: (ks[-1] if ks else None) for c, (ks, _) in obs_index.items()}
    for code, issued, h, target, lvl, pmin, pmax in fcst_rows:
        if not h or h < 1 or h > max_h:
            continue
        tm, im = ppl_minutes(target), ppl_minutes(issued)
        if tm is None or im is None:
            continue
        idx = obs_index.get(code)
        lo = last_obs.get(code)
        if lo is None or tm > lo + tol_min:
            pending += 1  # 아직 관측 시각이 오지 않았다
            continue
        o = _nearest(idx, tm, tol_min)
        if o is None:
            unmatched += 1
            continue
        p = _nearest(idx, im, 0) or (None, None)
        f = (LEVELS.get(lvl), _mid(pmin, pmax))
        by_h[h].add(f[0], f[1], o[0], o[1], p[0], p[1])
        total.add(f[0], f[1], o[0], o[1], p[0], p[1])
        issues.add((code, issued))
        places.add(code)
    return {
        "n_places": len(places),
        "n_issues": len(issues),
        "n_pairs": total.n,
        "pending_pairs": pending,
        "unmatched_pairs": unmatched,
        "overall": total.out(),
        "by_horizon": [{"h": h, **a.out()} for h, a in by_h.items()],
    }


SCORE_NOTES = [
    "h = 서울시 FCST_PPLTN 목록의 순번(1~12, 약 1시간 간격). 발행 시각 = 그 응답의 PPLTN_TIME",
    "관측값 = 목표 시각 ±tolerance_min 분 안에서 가장 가까운 같은 장소의 PPLTN_TIME 관측",
    "mae = 인구 범위 중간값((min+max)/2)의 절대오차(명), bias = 예측 − 관측 평균",
    "persistence = 발행 시점 관측값을 그대로 미래 값으로 쓴 기준선. skill = 1 − mae/persistence_mae",
]


# =========================================================================== 조회 함수(SQLite)
def q_forecast_score(con, code: str | None, days: float, tol: int = 15) -> dict:
    where, args = "", []
    if code:
        where, args = " AND code=?", [code]
    end_s = con.execute("SELECT MAX(ppltn_time) FROM obs WHERE 1=1" + where, args).fetchone()[0]
    if not end_s:
        return {"code": code, "days": days, "n_pairs": 0, "window": None, "by_horizon": [], "overall": None,
                "notes": ["아직 관측이 없습니다"], "attribution": ATTRIBUTION}
    end = dt.datetime.strptime(end_s[:16], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    start = end - dt.timedelta(days=days)
    obs = con.execute("SELECT code, ppltn_time, congest, pmin, pmax FROM obs WHERE ppltn_time>=? AND ppltn_time<=?"
                      + where, [ppl_str(start - dt.timedelta(hours=1)), end_s] + args)
    idx = build_obs_index(obs)
    fc = con.execute("SELECT code, issued, h, target, lvl, pmin, pmax FROM fcst WHERE issued>=? AND issued<=?"
                     + where, [ppl_str(start), end_s] + args)
    res = score_forecasts(fc, idx, tol)
    return {"code": code, "days": days, "window": {"from": ppl_str(start), "to": end_s, "basis": "PPLTN_TIME(KST)"},
            "tolerance_min": tol, **res, "notes": SCORE_NOTES, "attribution": ATTRIBUTION}


def q_history(con, code: str, t_from: dt.datetime, t_to: dt.datetime, fields: list[str] | None,
              limit: int = 5000, dedupe: bool = False) -> dict:
    f_s, t_s = iso(t_from), iso(t_to)
    cur = con.execute("SELECT fetched_at, src, ppltn_time, row FROM obs WHERE code=? AND fetched_at>=? AND fetched_at<=?"
                      " ORDER BY fetched_at, src LIMIT ?", (code, f_s, t_s, limit + 1))
    rows = cur.fetchall()
    truncated = len(rows) > limit
    rows = rows[:limit]
    want = set(fields or [])
    want_fcst = "fcst" in want or "all" in want
    raw_keys = [k[4:] for k in want if k.startswith("raw.") and k[4:] in RAW_BLOCKS]
    if "raw" in want or "raw.*" in want:
        raw_keys = list(RAW_BLOCKS)
    fc_map: dict[str, list] = collections.defaultdict(list)
    if want_fcst and rows:
        for issued, h, target, lvl, pmin, pmax in con.execute(
                "SELECT issued, h, target, lvl, pmin, pmax FROM fcst WHERE code=? AND issued>=? AND issued<=? ORDER BY issued, h",
                (code, min(r[2] or "9" for r in rows), max(r[2] or "" for r in rows))):
            fc_map[issued].append({"h": h, "t": target, "lvl": lvl, "min": pmin, "max": pmax})
    raw_map: dict[str, dict] = {}
    if raw_keys:
        if (t_to - t_from) > dt.timedelta(hours=48, seconds=1):
            raise ValueError("raw.* 필드는 48시간 이하 범위만 조회할 수 있습니다")
        needle = f'"code":"{code}"'
        day = t_from.date()
        while day <= t_to.date():
            for line in iter_archive("raw", day.isoformat()):
                if needle not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if f_s <= (r.get("fetched_at") or "") <= t_s:
                    raw_map[r["fetched_at"]] = {k: r.get(k) for k in raw_keys}
            day += dt.timedelta(days=1)
    out, seen = [], set()
    base_fields = [f for f in want if f not in ("fcst", "all", "raw", "raw.*") and not f.startswith("raw.")]
    for fetched, src, pt, rj in rows:
        if dedupe:
            if pt in seen:
                continue
            seen.add(pt)
        r = json.loads(rj)
        r["src"] = src
        if want_fcst:
            r["fcst"] = fc_map.get(pt, [])
        if base_fields and "all" not in want:
            keep = {"code", "fetched_at", "ppltn_time", "src", *base_fields, *(["fcst"] if want_fcst else [])}
            r = {k: v for k, v in r.items() if k in keep}
        if raw_keys:
            r["raw"] = raw_map.get(fetched)
        out.append(r)
    return {"code": code, "from": f_s, "to": t_s, "count": len(out), "truncated": truncated,
            "fields": sorted(want) or "default(fcst 제외 전체)", "rows": out, "attribution": ATTRIBUTION}


def _gaps(stamps: list[str], gap_min: int) -> list[dict]:
    out = []
    prev = None
    for s in stamps:
        m = ppl_minutes(s)
        if m is None:
            continue
        if prev is not None and m - prev[0] >= gap_min:
            out.append({"from": prev[1], "to": s, "minutes": m - prev[0]})
        prev = (m, s)
    return out


def _cadence(con, since: str, tiers: dict[str, str]) -> dict:
    per: dict[str, list[int]] = collections.defaultdict(list)
    for code, ts in con.execute("SELECT code, ts FROM feed_log WHERE ok=1 AND ts>=? ORDER BY code, ts", (since,)):
        m = ppl_minutes(ts[:16])
        if m is not None:
            per[code].append(m)
    diffs: dict[str, list[int]] = collections.defaultdict(list)
    for code, ms in per.items():
        diffs[tiers.get(code, "other")] += [b - a for a, b in zip(ms, ms[1:])]
    return {t: {"median_min": statistics.median(v), "p90_min": sorted(v)[int(0.9 * (len(v) - 1))], "n": len(v)}
            for t, v in diffs.items() if v}


def q_coverage(con, tiers: dict[str, str] | None = None, gap_min: int = GAP_MIN) -> dict:
    by_src = [{"src": s, "rows": n, "first": a, "last": b, "places": p}
              for s, n, a, b, p in con.execute(
                  "SELECT src, COUNT(*), MIN(fetched_at), MAX(fetched_at), COUNT(DISTINCT code) FROM obs GROUP BY src")]
    total = sum(r["rows"] for r in by_src)
    first = min((r["first"] for r in by_src), default=None)
    last = max((r["last"] for r in by_src), default=None)
    per_day: dict[str, dict] = collections.defaultdict(dict)
    for d, s, n in con.execute("SELECT substr(fetched_at,1,10), src, COUNT(*) FROM obs GROUP BY 1, 2 ORDER BY 1"):
        per_day[d][s] = n
    snaps = con.execute("SELECT COUNT(*) FROM (SELECT DISTINCT code, ppltn_time FROM obs)").fetchone()[0]
    n_fc = con.execute("SELECT COUNT(*) FROM fcst").fetchone()[0]
    stamps = [r[0] for r in con.execute("SELECT DISTINCT substr(fetched_at,1,16) FROM obs ORDER BY 1")]
    gaps = _gaps(stamps, gap_min)
    pc = [n for (n,) in con.execute("SELECT COUNT(*) FROM obs GROUP BY code")]
    feed = collections.defaultdict(lambda: collections.Counter())
    for d, st, n in con.execute("SELECT substr(ts,1,10), status, COUNT(*) FROM feed_log GROUP BY 1, 2"):
        feed[d][st] += n
    since = iso(now_kst() - dt.timedelta(hours=24))
    storage = {}
    for kind in ("summary", "raw"):
        d = DATA_DIR / kind
        files = sorted(d.glob("*.jsonl*")) if d.is_dir() else []
        storage[kind] = {"files": len(files), "mb": round(sum(f.stat().st_size for f in files) / 1e6, 2),
                         "last_full_day_mb": round(max([f.stat().st_size for f in files if f.name.endswith(".gz")] or [0])
                                                   / 1e6, 2)}
    for name in ("nchalo.sqlite", "nchalo.sqlite-wal"):
        p = DATA_DIR / name
        storage[name] = round(p.stat().st_size / 1e6, 2) if p.exists() else 0
    try:
        du = shutil.disk_usage(DATA_DIR)
        storage["volume"] = {"total_gb": round(du.total / 1e9, 2), "free_gb": round(du.free / 1e9, 2)}
    except OSError:
        pass
    label = None
    if first and last:
        label = (f"{first[:16].replace('T', ' ')} ~ {last[:16].replace('T', ' ')} (KST), "
                 f"서울시 실시간 도시데이터 121곳, 대상 지역 10분·그 밖 20분 간격")
    return {
        "period": {"from": first, "to": last,
                   "days": round((ppl_minutes(last[:16]) - ppl_minutes(first[:16])) / 1440, 2) if first and last else 0},
        "label": label,
        "rows": total,
        "distinct_snapshots": snaps,
        "forecast_rows": n_fc,
        "by_source": by_src,
        "per_day": [{"date": d, **v, "total": sum(v.values())} for d, v in sorted(per_day.items())],
        "per_place_rows": {"places": len(pc), "min": min(pc) if pc else 0,
                           "median": statistics.median(pc) if pc else 0, "max": max(pc) if pc else 0},
        "gaps": {"threshold_min": gap_min, "count": len(gaps), "total_min": sum(g["minutes"] for g in gaps),
                 "list": gaps[-50:]},
        "fetch_log": [{"date": d, **dict(c)} for d, c in sorted(feed.items())],
        "cadence_24h": _cadence(con, since, tiers or {}),
        "storage": storage,
        "attribution": ATTRIBUTION,
    }


# =========================================================================== 공유 카운터(내부망 전용)
# 메인 앱 server/ai_budget.py 의 AI 원화 일일 예산 같은 값을 머신·재시작과 무관하게 하나로 모은다.
#   GET  /internal/counters/{name}                              → {"name", "values": {key: number}}
#   POST /internal/counters/{name}  {"add": {key: number}, "machine"?: str}  → 더한 뒤 같은 형식(원자적)
# 헤더 X-Internal-Token == 환경변수 NCHALO_INTERNAL_TOKEN(Fly secret). Fly 프록시(공개 주소)로 온 요청은 404.
COUNTER_NAME_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
COUNTER_LOCK = threading.Lock()
MAX_COUNTER_KEYS = 32


def _num_out(v: float):
    return int(v) if float(v).is_integer() and abs(v) < 2 ** 53 else v


def counter_get(con: sqlite3.Connection, name: str) -> dict:
    rows = con.execute("SELECT key, value FROM counters WHERE name=? ORDER BY key", (name,)).fetchall()
    return {"name": name, "values": {k: _num_out(v) for k, v in rows}}


def validate_add(add) -> dict[str, float]:
    if not isinstance(add, dict) or not add:
        raise ValueError("add 는 비어 있지 않은 객체여야 합니다")
    if len(add) > MAX_COUNTER_KEYS:
        raise ValueError(f"키는 {MAX_COUNTER_KEYS}개 이하")
    out = {}
    for k, v in add.items():
        if not isinstance(k, str) or not COUNTER_NAME_RE.match(k):
            raise ValueError(f"키 형식 오류: {str(k)[:70]}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1e12:
            raise ValueError(f"값은 유한한 숫자여야 합니다: {k}")
        out[k] = float(v)
    return out


def counter_add(con: sqlite3.Connection, name: str, add: dict[str, float], machine: str | None = None) -> dict:
    ts = iso(now_kst())
    with COUNTER_LOCK:  # 같은 프로세스 스레드끼리 + BEGIN IMMEDIATE 로 다른 프로세스(import 등)와도 직렬화
        con.execute("BEGIN IMMEDIATE")
        try:
            con.executemany(
                "INSERT INTO counters(name,key,value,updated) VALUES(?,?,?,?) "
                "ON CONFLICT(name,key) DO UPDATE SET value=value+excluded.value, updated=excluded.updated",
                [(name, k, v, ts) for k, v in add.items()])
            con.execute("INSERT INTO counter_log(ts,name,machine,add_json) VALUES(?,?,?,?)",
                        (ts, name, (machine or "")[:64] or None, _dumps(add)))
            out = counter_get(con, name)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return out


def is_private(handler) -> bool:
    """Fly 프록시를 거친 요청(Fly-Client-IP 헤더)은 공개 요청이다. 내부망(fdaa::/16)·루프백만 허용."""
    if handler.headers.get("Fly-Client-IP"):
        return False
    a = handler.client_address[0]
    return a.startswith(("fdaa:", "127.", "::1", "::ffff:127."))


# =========================================================================== 가져오기(백필)
def iter_jsonl_bytes(data: bytes):
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    for line in data.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            yield line


def import_lines(lines, src: str) -> dict:
    con = connect()
    con.executescript(SCHEMA)
    n = added = bad = 0
    for line in lines:
        n += 1
        try:
            row = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if not isinstance(row, dict):
            bad += 1
            continue
        try:
            added += store_summary(con, row, src)
        except sqlite3.Error:
            bad += 1
        if n % 2000 == 0:
            con.commit()
    con.commit()
    con.close()
    return {"lines": n, "added": added, "skipped_existing": n - added - bad, "bad": bad, "src": src}


# =========================================================================== HTTP
class TTL:
    def __init__(self):
        self.d: dict = {}
        self.lock = threading.Lock()

    def get(self, k):
        v = self.d.get(k)
        return v[1] if v and v[0] > time.monotonic() else None

    def put(self, k, v, ttl):
        with self.lock:
            if len(self.d) > 300:
                self.d.clear()
            self.d[k] = (time.monotonic() + ttl, v)


class Bucket:
    def __init__(self, per_min: float = 120, burst: float = 60):
        self.rate, self.cap = per_min / 60.0, burst
        self.s: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def take(self, ip: str, cost: float = 1.0) -> bool:
        with self.lock:
            now = time.monotonic()
            tok, t = self.s.get(ip, [self.cap, now])
            tok = min(self.cap, tok + (now - t) * self.rate)
            if len(self.s) > 5000:
                self.s.clear()
            if tok < cost:
                self.s[ip] = [tok, now]
                return False
            self.s[ip] = [tok - cost, now]
            return True


CACHE = TTL()
BUCKET = Bucket()
COLLECTOR: Collector | None = None
TIERS: dict[str, str] = {}
CODE_RE = re.compile(r"^POI\d{3}$")


class ApiErr(Exception):
    def __init__(self, status: int, msg: str, detail=None):
        super().__init__(msg)
        self.status, self.msg, self.detail = status, msg, detail


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "nchalo-collector/" + VERSION
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # /health 는 남기지 않는다
        if not self.path.startswith("/health"):
            sys.stdout.write(f"{iso(now_kst())} http {self.client_ip()} {fmt % args}\n")
            sys.stdout.flush()

    def client_ip(self) -> str:
        return self.headers.get("Fly-Client-IP") or self.client_address[0]

    def send_json(self, status: int, obj, cache_sec: int = 0) -> None:
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        gz = len(body) > 2048 and "gzip" in (self.headers.get("Accept-Encoding") or "")
        if gz:
            body = gzip.compress(body, 6)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", f"public, max-age={cache_sec}" if cache_sec else "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/internal/"):
            return self.internal("POST", path)
        self.close_connection = True
        return self.send_json(405, {"error": "GET 전용 API 입니다", "detail": None})

    def internal(self, method: str, path: str):
        """/internal/counters/{name}: 내부망 + X-Internal-Token 전용. 공개 주소로 오면 존재를 숨긴다(404)."""
        if not is_private(self):
            self.close_connection = True
            return self.send_json(404, {"error": "없는 경로입니다", "detail": None})
        want = os.environ.get("NCHALO_INTERNAL_TOKEN", "").strip()
        if not want:
            self.close_connection = True
            return self.send_json(503, {"error": "NCHALO_INTERNAL_TOKEN 미설정", "detail": None})
        got = (self.headers.get("X-Internal-Token") or "").strip()
        if not hmac.compare_digest(got.encode(), want.encode()):
            self.close_connection = True
            return self.send_json(401, {"error": "토큰이 올바르지 않습니다", "detail": None})
        m = re.fullmatch(r"/internal/counters/([^/]+)", path)
        name = urllib.parse.unquote(m.group(1)) if m else ""
        if not m or not COUNTER_NAME_RE.match(name):
            self.close_connection = True
            return self.send_json(404 if not m else 422, {"error": "카운터 이름 형식 오류", "detail": {"name": name[:80]}})
        try:
            con = connect()
            try:
                if method == "GET":
                    return self.send_json(200, counter_get(con, name))
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 4096:
                    self.close_connection = True
                    return self.send_json(413 if n > 4096 else 400, {"error": "본문은 1~4096 바이트", "detail": None})
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    raise ValueError("본문은 JSON 객체여야 합니다")
                add = validate_add(body.get("add"))
                machine = body.get("machine") if isinstance(body.get("machine"), str) else None
                return self.send_json(200, counter_add(con, name, add, machine))
            finally:
                con.close()
        except (ValueError, TypeError) as e:
            return self.send_json(422, {"error": "요청 값이 올바르지 않습니다", "detail": str(e)[:200]})
        except Exception as e:
            log("internal error\n" + traceback.format_exc(limit=5))
            return self.send_json(500, {"error": "서버 오류", "detail": type(e).__name__})

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        if u.path.startswith("/internal/"):
            return self.internal("GET", u.path)
        path = u.path.rstrip("/") or "/"
        cost = {"/forecast-score": 5, "/export": 10, "/history": 2, "/coverage": 2}.get(path, 1)
        if path != "/health" and not is_private(self) and not BUCKET.take(self.client_ip(), cost):
            return self.send_json(429, {"error": "요청이 너무 많습니다", "detail": None})
        try:
            if path == "/":
                return self.send_json(200, {"service": "nchalo-collector", "version": VERSION,
                                            "endpoints": ["/health", "/history?code=&from=&to=&fields=&dedupe=&limit=",
                                                          "/forecast-score?code=&days=&tol=", "/coverage",
                                                          "/export?kind=summary|raw&date=YYYY-MM-DD"],
                                            "attribution": ATTRIBUTION})
            if path == "/health":
                return self.send_json(200, self.health())
            if path == "/history":
                return self.send_json(200, self.history(q), 30)
            if path == "/forecast-score":
                return self.send_json(200, self.forecast_score(q), 300)
            if path == "/coverage":
                return self.send_json(200, self.coverage(), 60)
            if path == "/export":
                return self.export(q)
            raise ApiErr(404, "없는 경로입니다", {"path": path})
        except ApiErr as e:
            return self.send_json(e.status, {"error": e.msg, "detail": e.detail})
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": "요청 값이 올바르지 않습니다", "detail": str(e)[:200]})
        except Exception as e:
            log("http error\n" + traceback.format_exc(limit=5))
            return self.send_json(500, {"error": "서버 오류", "detail": type(e).__name__})

    # ------------------------------------------------------------------ 엔드포인트
    def health(self) -> dict:
        con = connect()
        try:
            last = con.execute("SELECT MAX(fetched_at) FROM obs WHERE src='fly'").fetchone()[0]
            today = now_kst().strftime("%Y-%m-%d")
            rows_today = con.execute("SELECT COUNT(*) FROM obs WHERE src='fly' AND fetched_at>=?", (today,)).fetchone()[0]
        finally:
            con.close()
        stale = None
        if last:
            stale = (now_kst() - dt.datetime.fromisoformat(last)).total_seconds() > 1800
        du = shutil.disk_usage(DATA_DIR)
        return {"ok": bool(COLLECTOR) and stale is False, "version": VERSION, "now": iso(now_kst()),
                "uptime_s": int(time.time() - STARTED), "collecting": COLLECTOR is not None,
                "last_row": last, "stale": stale, "rows_today": rows_today,
                "collector": COLLECTOR.state() if COLLECTOR else {"reason": "SEOUL_API_KEY 없음: API 만 동작"},
                "disk": {"free_gb": round(du.free / 1e9, 2), "total_gb": round(du.total / 1e9, 2)}}

    def history(self, q: dict) -> dict:
        code = (q.get("code") or "").strip().upper()
        if not CODE_RE.match(code):
            raise ApiErr(422, "code 는 POI000 형식이어야 합니다", {"field": "code"})
        t_to = parse_when(q.get("to"), end=True) or now_kst()
        t_from = parse_when(q.get("from")) or (t_to - dt.timedelta(hours=24))
        if t_from > t_to:
            raise ApiErr(422, "from 이 to 보다 늦습니다", {"from": iso(t_from), "to": iso(t_to)})
        if t_to - t_from > dt.timedelta(days=62):
            raise ApiErr(422, "조회 범위는 62일 이하입니다", None)
        fields = [f.strip() for f in (q.get("fields") or "").split(",") if f.strip()]
        limit = max(1, min(20000, int(q.get("limit") or 5000)))
        dedupe = (q.get("dedupe") or "0").lower() in ("1", "true", "yes")
        key = ("h", code, iso(t_from), iso(t_to), tuple(fields), limit, dedupe)
        hit = CACHE.get(key)
        if hit is None:
            con = connect()
            try:
                hit = q_history(con, code, t_from, t_to, fields, limit, dedupe)
            finally:
                con.close()
            CACHE.put(key, hit, 30)
        return hit

    def forecast_score(self, q: dict) -> dict:
        code = (q.get("code") or "").strip().upper() or None
        if code in ("ALL", "*"):
            code = None
        if code and not CODE_RE.match(code):
            raise ApiErr(422, "code 는 POI000 형식이어야 합니다", {"field": "code"})
        days = float(q.get("days") or 7)
        if not (0.04 <= days <= 62):
            raise ApiErr(422, "days 는 0.04~62 사이여야 합니다", {"field": "days"})
        tol = max(0, min(60, int(q.get("tol") or 15)))
        key = ("fs", code, days, tol)
        hit = CACHE.get(key)
        if hit is None:
            con = connect()
            try:
                hit = q_forecast_score(con, code, days, tol)
            finally:
                con.close()
            CACHE.put(key, hit, 300)
        return hit

    def coverage(self) -> dict:
        hit = CACHE.get(("cov",))
        if hit is None:
            con = connect()
            try:
                hit = q_coverage(con, TIERS)
            finally:
                con.close()
            hit["collector"] = COLLECTOR.state() if COLLECTOR else None
            CACHE.put(("cov",), hit, 60)
        return hit

    def export(self, q: dict):
        kind = q.get("kind") or "summary"
        if kind not in ("summary", "raw"):
            raise ApiErr(422, "kind 는 summary 또는 raw", None)
        date = q.get("date")
        if not date:
            d = DATA_DIR / kind
            files = sorted(d.glob("*.jsonl*")) if d.is_dir() else []
            return self.send_json(200, {"kind": kind, "files": [{"name": f.name, "bytes": f.stat().st_size}
                                                                for f in files]})
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise ApiErr(422, "date 는 YYYY-MM-DD", None)
        p = archive_path(kind, date, gz=True)
        ctype = "application/gzip"
        if not p.exists():
            p, ctype = archive_path(kind, date), "application/x-ndjson; charset=utf-8"
        if not p.exists():
            raise ApiErr(404, "해당 날짜 파일이 없습니다", {"date": date})
        size = p.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{kind}-{p.name}"')
        self.end_headers()
        if self.command != "HEAD":
            with p.open("rb") as fh:
                remaining = size  # 쓰는 중인 오늘 파일은 Content-Length 만큼만 보낸다
                while remaining > 0:
                    chunk = fh.read(min(1 << 16, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)


class DualStackServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, host: str, port: int):
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        super().__init__((host, port), Handler)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            try:
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except (OSError, AttributeError):
                pass
        super().server_bind()


PRECOMPUTE_DAYS = (1.0, 3.0, 7.0, 14.0, 30.0)
PRECOMPUTE_EVERY = env_int("PRECOMPUTE_EVERY_SEC", 1800)


def precompute_loop(stop: threading.Event) -> None:
    """121곳 전체 예측 성적(1·3·7·14·30일)을 30분마다 미리 계산한다(공유 CPU 에서 30일치는 10초 이상 걸려
    메인 앱의 5초 프록시 타임아웃을 넘기 때문). 장소 하나 조회는 요청 때 계산해도 빠르다."""
    stop.wait(120)
    while not stop.is_set():
        t0 = time.monotonic()
        try:
            con = connect()
            try:
                for d in PRECOMPUTE_DAYS:
                    CACHE.put(("fs", None, d, 15), q_forecast_score(con, None, d, 15), PRECOMPUTE_EVERY + 600)
            finally:
                con.close()
            log(f"precomputed forecast-score in {time.monotonic() - t0:.1f}s")
        except Exception:
            log("precompute error\n" + traceback.format_exc(limit=3))
        stop.wait(PRECOMPUTE_EVERY)


# =========================================================================== 진입점
def cmd_serve(a) -> None:
    global COLLECTOR, TIERS
    init_db()
    places = load_places()
    TIERS = {p["code"]: ("target" if p.get("area") else "other") for p in places}
    key = os.environ.get("SEOUL_API_KEY", "").strip()
    srv = DualStackServer(a.host, a.port)
    log(f"nchalo-collector {VERSION} http on [{a.host}]:{a.port} data={DATA_DIR} key={'set' if key else 'MISSING'}")
    stop = threading.Event()
    if key and not a.no_collect:
        COLLECTOR = Collector(key, places)
        stop = COLLECTOR.stop
        threading.Thread(target=COLLECTOR.loop, name="collector", daemon=True).start()
    threading.Thread(target=precompute_loop, args=(stop,), name="precompute", daemon=True).start()
    try:
        srv.serve_forever(poll_interval=1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if COLLECTOR:
            COLLECTOR.stop.set()


def cmd_import(a) -> None:
    init_db()
    data = Path(a.file).read_bytes()
    print(json.dumps(import_lines(iter_jsonl_bytes(data), a.src), ensure_ascii=False))


def _safe_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", name):
        raise SystemExit("bad name")
    return name


def cmd_b64put(a) -> None:
    d = DATA_DIR / "imports"
    d.mkdir(parents=True, exist_ok=True)
    p = d / (_safe_name(a.name) + ".part")
    if a.reset and p.exists():
        p.unlink()
    with p.open("ab") as fh:
        fh.write(base64.b64decode(a.chunk))
    print(json.dumps({"part": p.name, "bytes": p.stat().st_size}))


def cmd_b64commit(a) -> None:
    d = DATA_DIR / "imports"
    p = d / (_safe_name(a.name) + ".part")
    data = p.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != a.sha256:
        print(json.dumps({"ok": False, "error": "sha256 mismatch", "got": got, "bytes": len(data)}))
        raise SystemExit(2)
    final = d / _safe_name(a.name)
    os.replace(p, final)
    init_db()
    res = import_lines(iter_jsonl_bytes(data), a.src)
    print(json.dumps({"ok": True, "file": final.name, "bytes": len(data), **res}, ensure_ascii=False))


def cmd_once(a) -> None:
    key = os.environ.get("SEOUL_API_KEY", "").strip() or "sample"
    for code in a.codes.split(","):
        r = fetch(code.strip(), key)
        out = {"code": code, "status": r.status, "rc": r.rc, "ms": r.ms, "msg": r.msg}
        if r.status == "ok":
            s = summarize(code, r.data)
            raw = extract_raw(code, r.data)
            out["summary"] = {k: s[k] for k in ("name", "ppltn_time", "congest", "ppltn_min", "ppltn_max")}
            out["n_fcst"] = len(s["fcst"])
            out["raw_sizes"] = {k: len(_dumps(v)) for k, v in raw.items()}
        print(json.dumps(out, ensure_ascii=False))


def cmd_score(a) -> None:
    init_db()
    con = connect()
    print(json.dumps(q_forecast_score(con, a.code, a.days), ensure_ascii=False, indent=1))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="nchalo-collector")
    ap.add_argument("--data-dir", default=None)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--host", default=HOST)
    s.add_argument("--port", type=int, default=PORT)
    s.add_argument("--no-collect", action="store_true")
    s = sub.add_parser("import")
    s.add_argument("file")
    s.add_argument("--src", default="local")
    s = sub.add_parser("b64put")
    s.add_argument("name")
    s.add_argument("chunk")
    s.add_argument("--reset", action="store_true")
    s = sub.add_parser("b64commit")
    s.add_argument("name")
    s.add_argument("sha256")
    s.add_argument("--src", default="local")
    s = sub.add_parser("once")
    s.add_argument("--codes", default="POI009")
    s = sub.add_parser("score")
    s.add_argument("--code", default=None)
    s.add_argument("--days", type=float, default=7)
    a = ap.parse_args(argv)
    if a.data_dir:
        set_data_dir(a.data_dir)
    if a.cmd in (None, "serve"):
        if a.cmd is None:
            a.host, a.port, a.no_collect = HOST, PORT, False
        cmd_serve(a)
    else:
        {"import": cmd_import, "b64put": cmd_b64put, "b64commit": cmd_b64commit, "once": cmd_once,
         "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
