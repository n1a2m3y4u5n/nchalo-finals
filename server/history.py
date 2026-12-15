"""자체 수집 이력 API (C 백로그 5): /api/history, /api/forecast-score, /api/collection.

- 운영(Fly): 별도 앱 nchalo-collector 의 내부망 주소 http://nchalo-collector.internal:8080 을 프록시한다
  (5초 타임아웃, 60초 캐시). 수집기 코드: 저장소 루트 collector/collector.py.
- 로컬: 수집기 주소가 없거나 닿지 않으면 collect/citydata/YYYY-MM-DD.jsonl(.gz) (app/pipeline/collect_citydata.py
  출력)을 직접 읽어 같은 모양으로 답한다(`source: "local-files"`, 수집기 실패 대체면 `fallback: true`).
- 예측 성적 계산은 collector.py 의 score_forecasts 와 같은 규칙이다(바꾸면 둘 다 바꾼다).

환경변수
  COLLECTOR_URL        수집기 주소. 비우면 Fly 위(FLY_APP_NAME 있음)에서는 내부 주소, 로컬에서는 파일만. off 면 파일만
  NCHALO_COLLECT_DIR   로컬 파일 위치(기본: 저장소 루트/collect/citydata)
  COLLECTOR_TIMEOUT_SEC / COLLECTOR_CACHE_TTL_SEC   5 / 60
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import functools
import gzip
import json
import logging
import os
import re
import statistics
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Query, Request
from starlette.concurrency import run_in_threadpool

from .errors import ApiError
from .jsonutil import ok

log = logging.getLogger("nchalo.server")

KST = dt.timezone(dt.timedelta(hours=9))
APP_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INTERNAL_URL = "http://nchalo-collector.internal:8080"
DEFAULT_LOCAL_DIR = APP_DIR.parent / "collect" / "citydata"
ATTRIBUTION = "출처: 서울 열린데이터광장 (서울시 실시간 도시데이터, OA-21285)"
CODE_RE = re.compile(r"^POI\d{3}$")
LEVELS = {"여유": 1, "보통": 2, "약간 붐빔": 3, "붐빔": 4}
GAP_MIN = 30
CADENCE_TEXT = "대상 지역 23곳 10분·그 밖 98곳 20분 간격(로컬 PC 수집분은 10·30분)"


class CollectorError(Exception):
    pass


# =========================================================================== 시간
def parse_when(s: str | None, end: bool = False) -> dt.datetime | None:
    """'2026-11-24' · '2026-11-24T13:00' · '...+09:00' · '...Z' → KST. 날짜만이면 end=True 일 때 그날 끝."""
    if s is None or not str(s).strip():
        return None
    s = str(s).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        d = dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=KST)
        return d + dt.timedelta(days=1, seconds=-1) if end else d
    s = re.sub(r"(T\d{2}:\d{2}(?::\d{2})?) (\d{2}:?\d{2})$", r"\1+\2", s.replace("Z", "+00:00"))
    t = dt.datetime.fromisoformat(s if "T" in s else s.replace(" ", "T", 1))
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return t.astimezone(KST)


def iso(t: dt.datetime) -> str:
    return t.astimezone(KST).isoformat(timespec="seconds")


def ppl_str(t: dt.datetime) -> str:
    return t.astimezone(KST).strftime("%Y-%m-%d %H:%M")


@functools.lru_cache(maxsize=200_000)
def ppl_minutes(s: str | None) -> int | None:
    if not s:
        return None
    try:
        t = dt.datetime.strptime(s[:16].replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return int(t.replace(tzinfo=dt.timezone.utc).timestamp() // 60)


# =========================================================================== 예측 성적(collector.py 와 같은 규칙)
def _mid(a, b):
    if a is None and b is None:
        return None
    if a is None or b is None:
        return float(a if a is not None else b)
    return (float(a) + float(b)) / 2.0


def build_obs_index(rows) -> dict[str, tuple[list[int], list[tuple]]]:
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


def _nearest(idx, m: int, tol: int):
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
        def r(v, k=4):
            return None if v is None else round(v, k)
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
            pending += 1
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
    return {"n_places": len(places), "n_issues": len(issues), "n_pairs": total.n, "pending_pairs": pending,
            "unmatched_pairs": unmatched, "overall": total.out(),
            "by_horizon": [{"h": h, **a.out()} for h, a in by_h.items()]}


SCORE_NOTES = [
    "h = 서울시 FCST_PPLTN 목록의 순번(1~12, 약 1시간 간격). 발행 시각 = 그 응답의 PPLTN_TIME",
    "관측값 = 목표 시각 ±tolerance_min 분 안에서 가장 가까운 같은 장소의 PPLTN_TIME 관측",
    "mae = 인구 범위 중간값((min+max)/2)의 절대오차(명), bias = 예측 − 관측 평균",
    "persistence = 발행 시점 관측값을 그대로 미래 값으로 쓴 기준선. skill = 1 − mae/persistence_mae",
]


# =========================================================================== 로컬 파일
class LocalStore:
    """collect/citydata/YYYY-MM-DD.jsonl(.gz) 읽기. 파일별로 (크기, 수정 시각)이 같으면 다시 읽지 않는다."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._cache: dict[str, tuple[tuple[int, float], list[dict]]] = {}
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self.root.is_dir() and any(self.files())

    def files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.iterdir()
                      if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.jsonl(\.gz)?", p.name))

    def rows(self, p: Path) -> list[dict]:
        st = p.stat()
        sig = (st.st_size, st.st_mtime)
        hit = self._cache.get(str(p))
        if hit and hit[0] == sig:
            return hit[1]
        out = []
        opener = gzip.open if p.suffix == ".gz" else open
        try:
            with opener(p, "rt", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except ValueError:  # 쓰는 중인 마지막 줄
                        continue
                    if isinstance(r, dict) and r.get("code") and r.get("fetched_at"):
                        out.append(r)
        except (OSError, EOFError):
            pass
        with self._lock:
            self._cache[str(p)] = (sig, out)
        return out

    def rows_between(self, d0: dt.date | None = None, d1: dt.date | None = None) -> list[dict]:
        out = []
        for p in self.files():
            day = dt.date.fromisoformat(p.name[:10])
            if (d0 and day < d0) or (d1 and day > d1):
                continue
            out.extend(self.rows(p))
        return out

    # ------------------------------------------------------------------ 엔드포인트와 같은 모양
    def history(self, code: str, t_from: dt.datetime, t_to: dt.datetime, fields: list[str], dedupe: bool,
                limit: int) -> dict:
        f_s, t_s = iso(t_from), iso(t_to)
        rows = [r for r in self.rows_between(t_from.date() - dt.timedelta(days=1), t_to.date() + dt.timedelta(days=1))
                if r.get("code") == code and f_s <= r.get("fetched_at", "") <= t_s]
        rows.sort(key=lambda r: r["fetched_at"])
        truncated = len(rows) > limit
        want = set(fields)
        want_fcst = "fcst" in want or "all" in want
        base = [f for f in want if f not in ("fcst", "all") and not f.startswith("raw")]
        out, seen = [], set()
        for r in rows[:limit]:
            if dedupe:
                if r.get("ppltn_time") in seen:
                    continue
                seen.add(r.get("ppltn_time"))
            r = dict(r)
            r["src"] = r.get("src") or "local"
            fc = r.pop("fcst", None) or []
            if want_fcst:
                r["fcst"] = [{"h": i + 1, **f} for i, f in enumerate(fc[:12]) if isinstance(f, dict)]
            if base and "all" not in want:
                keep = {"code", "fetched_at", "ppltn_time", "src", *base, *(["fcst"] if want_fcst else [])}
                r = {k: v for k, v in r.items() if k in keep}
            out.append(r)
        return {"code": code, "from": f_s, "to": t_s, "count": len(out), "truncated": truncated,
                "fields": sorted(want) or "default(fcst 제외 전체)", "rows": out, "attribution": ATTRIBUTION}

    def forecast_score(self, code: str | None, days: float, tol: int) -> dict:
        rows = [r for r in self.rows_between() if not code or r.get("code") == code]
        pts = [r.get("ppltn_time") for r in rows if r.get("ppltn_time")]
        if not pts:
            return {"code": code, "days": days, "n_pairs": 0, "window": None, "by_horizon": [], "overall": None,
                    "notes": ["아직 관측이 없습니다"], "attribution": ATTRIBUTION}
        end_s = max(pts)
        end = dt.datetime.strptime(end_s[:16], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
        start = end - dt.timedelta(days=days)
        lo, s0 = ppl_str(start - dt.timedelta(hours=1)), ppl_str(start)
        obs = [(r["code"], r.get("ppltn_time"), r.get("congest"), r.get("ppltn_min"), r.get("ppltn_max"))
               for r in rows if r.get("ppltn_time") and lo <= r["ppltn_time"] <= end_s]
        idx = build_obs_index(obs)
        fc, seen = [], set()
        for r in rows:
            issued = r.get("ppltn_time")
            if not issued or not (s0 <= issued <= end_s) or (r["code"], issued) in seen:
                continue
            seen.add((r["code"], issued))
            for i, f in enumerate((r.get("fcst") or [])[:12]):
                if isinstance(f, dict) and f.get("t"):
                    fc.append((r["code"], issued, i + 1, f["t"], f.get("lvl"), f.get("min"), f.get("max")))
        res = score_forecasts(fc, idx, tol)
        return {"code": code, "days": days, "window": {"from": s0, "to": end_s, "basis": "PPLTN_TIME(KST)"},
                "tolerance_min": tol, **res, "notes": SCORE_NOTES, "attribution": ATTRIBUTION}

    def coverage(self, gap_min: int = GAP_MIN) -> dict:
        rows = self.rows_between()
        fetched = sorted(r["fetched_at"] for r in rows)
        first, last = (fetched[0], fetched[-1]) if fetched else (None, None)
        per_day = collections.Counter(f[:10] for f in fetched)
        snaps = {(r["code"], r.get("ppltn_time")) for r in rows}
        n_fc = sum(len(r.get("fcst") or []) for r in {(r["code"], r.get("ppltn_time")): r for r in rows}.values())
        stamps = sorted({f[:16] for f in fetched})
        gaps, prev = [], None
        for s in stamps:
            m = ppl_minutes(s)
            if prev is not None and m - prev[0] >= gap_min:
                gaps.append({"from": prev[1], "to": s, "minutes": m - prev[0]})
            prev = (m, s)
        pc = list(collections.Counter(r["code"] for r in rows).values())
        files = self.files()
        days = round((ppl_minutes(last[:16]) - ppl_minutes(first[:16])) / 1440, 2) if first else 0
        return {
            "period": {"from": first, "to": last, "days": days},
            "label": label(first, last),
            "rows": len(rows),
            "distinct_snapshots": len(snaps),
            "forecast_rows": n_fc,
            "by_source": [{"src": "local", "rows": len(rows), "first": first, "last": last,
                           "places": len({r["code"] for r in rows})}] if rows else [],
            "per_day": [{"date": d, "local": n, "total": n} for d, n in sorted(per_day.items())],
            "per_place_rows": {"places": len(pc), "min": min(pc) if pc else 0,
                               "median": statistics.median(pc) if pc else 0, "max": max(pc) if pc else 0},
            "gaps": {"threshold_min": gap_min, "count": len(gaps), "total_min": sum(g["minutes"] for g in gaps),
                     "list": gaps[-50:]},
            "storage": {"files": len(files), "mb": round(sum(p.stat().st_size for p in files) / 1e6, 2)},
            "attribution": ATTRIBUTION,
        }


def label(first: str | None, last: str | None) -> str | None:
    if not first or not last:
        return None
    return (f"{first[:16].replace('T', ' ')} ~ {last[:16].replace('T', ' ')} (KST), "
            f"서울시 실시간 도시데이터 121곳, 대상 지역 10분·그 밖 20분 간격")


# =========================================================================== 서비스
class HistoryService:
    def __init__(self, base_url: str | None, local_dir: Path | None, timeout: float = 5.0, ttl: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/") if base_url else None
        self.local = LocalStore(local_dir) if local_dir else None
        self.timeout = timeout
        self.ttl = ttl
        self.transport = transport  # 테스트용 httpx.MockTransport
        self._cache: dict[Any, tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self.calls = 0

    @classmethod
    def from_env(cls) -> "HistoryService":
        raw = os.environ.get("COLLECTOR_URL")
        if raw is None or not raw.strip():
            base = DEFAULT_INTERNAL_URL if os.environ.get("FLY_APP_NAME") else None
        elif raw.strip().lower() in ("off", "0", "none", "false"):
            base = None
        else:
            base = raw.strip()
        local = Path(os.environ.get("NCHALO_COLLECT_DIR") or DEFAULT_LOCAL_DIR)

        def num(name, default):
            try:
                return float(os.environ.get(name, default))
            except ValueError:
                return default
        return cls(base, local, timeout=num("COLLECTOR_TIMEOUT_SEC", 5.0), ttl=num("COLLECTOR_CACHE_TTL_SEC", 60.0))

    def describe(self) -> dict:
        return {"collector": self.base_url, "local_dir": str(self.local.root) if self.local else None}

    def _get_cache(self, key):
        hit = self._cache.get(key)
        return hit[1] if hit and hit[0] > time.monotonic() else None

    def _put_cache(self, key, value, ttl):
        with self._lock:
            if len(self._cache) > 256:
                now = time.monotonic()
                for k in [k for k, (exp, _) in self._cache.items() if exp <= now] or list(self._cache)[:64]:
                    self._cache.pop(k, None)
            self._cache[key] = (time.monotonic() + ttl, value)

    async def _remote(self, path: str, params: dict) -> dict:
        self.calls += 1
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport,
                                     headers={"User-Agent": "nchalo-seoul-night/history"}) as client:
            r = await client.get(self.base_url + path, params={k: v for k, v in params.items() if v is not None})
        if 400 <= r.status_code < 500:
            try:
                body = r.json()
            except ValueError:
                body = {}
            raise ApiError(r.status_code if r.status_code in (400, 404, 422, 429) else 400,
                           f"수집기 요청 오류: {body.get('error') or r.status_code}", body.get("detail"))
        if r.status_code != 200:
            raise CollectorError(f"HTTP {r.status_code}")
        try:
            body = r.json()
        except ValueError:
            raise CollectorError("JSON 이 아닌 응답") from None
        if not isinstance(body, dict):
            raise CollectorError("JSON 객체가 아닌 응답")
        return body

    async def fetch(self, kind: str, path: str, params: dict, local_fn) -> dict:
        key = (kind, tuple(sorted((k, v) for k, v in params.items() if v is not None)))
        hit = self._get_cache(key)
        if hit is not None:
            return {**hit, "cache": "hit"}
        reason = None
        if self.base_url:
            try:
                out = {**await self._remote(path, params), "source": "collector", "fallback": False}
                self._put_cache(key, out, self.ttl)
                return {**out, "cache": "miss"}
            except (httpx.HTTPError, CollectorError) as e:
                reason = f"{type(e).__name__}: {e}"[:200]
                log.warning("수집기(%s%s) 호출 실패, 로컬 파일로 대체 시도: %s", self.base_url, path, reason)
        if self.local is None or not self.local.available():
            if reason:
                raise ApiError(503, "수집기에 연결할 수 없습니다.", {"collector": self.base_url, "reason": reason})
            raise ApiError(503, "수집 데이터가 없습니다.", {"local_dir": str(self.local.root) if self.local else None,
                                                     "hint": "COLLECTOR_URL 또는 NCHALO_COLLECT_DIR 를 확인하세요"})
        out = await run_in_threadpool(local_fn, self.local)
        out = {**out, "source": "local-files", "fallback": reason is not None}
        if reason:
            out["fallback_reason"] = reason
        self._put_cache(key, out, self.ttl if reason is None else min(self.ttl, 15))
        return {**out, "cache": "miss"}


def _code(code: str | None, required: bool) -> str | None:
    c = (code or "").strip().upper()
    if not c or c in ("ALL", "*"):
        if required:
            raise ApiError(422, "장소 코드(code)가 필요합니다 (예: POI009).", {"field": "code"})
        return None
    if not CODE_RE.match(c):
        raise ApiError(422, "장소 코드 형식이 올바르지 않습니다 (예: POI009).", {"field": "code"})
    return c


def _when(s: str | None, field: str, end: bool = False) -> dt.datetime | None:
    try:
        return parse_when(s, end=end)
    except ValueError:
        raise ApiError(422, "시각 형식이 올바르지 않습니다 (예: 2026-11-24 또는 2026-11-24T21:00).",
                       {"field": field}) from None


# =========================================================================== 라우트
def register_history_routes(app: FastAPI, service: HistoryService | None = None) -> None:
    """main.create_app 이 부른다. 테스트는 app.state.history 를 바꿔 끼운다."""
    app.state.history = service or HistoryService.from_env()

    def svc(request: Request) -> HistoryService:
        return request.app.state.history

    @app.get("/api/history")
    async def api_history(request: Request, code: str = Query(..., max_length=10),
                          from_: str | None = Query(None, alias="from", max_length=40),
                          to: str | None = Query(None, max_length=40),
                          fields: str | None = Query(None, max_length=300),
                          dedupe: bool = False, limit: int = Query(5000, ge=1, le=20000)):
        """장소 하나의 수집 이력. from/to 는 KST(날짜만이면 그날 0시~24시), 기본은 최근 24시간."""
        c = _code(code, True)
        t_to = _when(to, "to", end=True) or dt.datetime.now(KST)
        t_from = _when(from_, "from") or (t_to - dt.timedelta(hours=24))
        if t_from > t_to:
            raise ApiError(422, "from 이 to 보다 늦습니다.", {"from": iso(t_from), "to": iso(t_to)})
        if t_to - t_from > dt.timedelta(days=62):
            raise ApiError(422, "조회 범위는 62일 이하입니다.", {"field": "from"})
        flist = [f.strip() for f in (fields or "").split(",") if f.strip()]
        params = {"code": c, "from": iso(t_from), "to": iso(t_to), "fields": ",".join(flist) or None,
                  "dedupe": "1" if dedupe else None, "limit": str(limit)}
        return ok(await svc(request).fetch(
            "history", "/history", params, lambda st: st.history(c, t_from, t_to, flist, dedupe, limit)))

    @app.get("/api/forecast-score")
    async def api_forecast_score(request: Request, code: str | None = Query(None, max_length=10),
                                 days: float = Query(7.0, ge=0.04, le=62), tol: int = Query(15, ge=0, le=60)):
        """서울시 1~12시간 혼잡 예측(FCST_PPLTN) vs 나중 관측: 리드타임별 단계 정확도·인구 중간값 MAE. code 를 빼면 전체."""
        c = _code(code, False)
        params = {"code": c, "days": f"{days:g}", "tol": str(tol)}
        return ok(await svc(request).fetch("score", "/forecast-score", params,
                                           lambda st: st.forecast_score(c, days, tol)))

    @app.get("/api/collection")
    async def api_collection(request: Request):
        """기획안 '수집 기간' 표기용: 수집 기간·행 수·장소 수·공백·간격."""
        out = await svc(request).fetch("collection", "/coverage", {}, lambda st: st.coverage())
        period = out.get("period") or {}
        places = max([s.get("places") or 0 for s in out.get("by_source") or []] or [0])
        out["summary"] = {
            "from": period.get("from"), "to": period.get("to"), "days": period.get("days"),
            "rows": out.get("rows"), "places": places, "cadence": CADENCE_TEXT,
            "label": out.get("label") or label(period.get("from"), period.get("to")),
            "dataset": "서울시 실시간 도시데이터 (OA-21285)", "attribution": ATTRIBUTION,
        }
        return ok(out)
