"""홈 "이 날 인기 동선"을 미리 계산해 두는 캐시(디스크 + 메모리).

홈 화면은 공연(또는 공연 없이 그 날 21시)마다 /api/plan 을 세 번(기본·디저트·야경) 부른다. 엔진 계산은 귀가 경로
(카카오 길찾기·ODsay)까지 묻느라 처음 한 번에 5~11초가 걸린다. 그래서

- /api/plan 은 엔진에 넘기기 직전의 요청(req)을 열쇠로 엔진 결과(packages)를 저장하고, 같은 요청이 오면 바로 돌려준다.
  오래된 결과라도 하루 안이면 먼저 내주고, 새로 계산은 뒤에서 데우기 일꾼에게 맡긴다(stale-while-revalidate).
- 데우기 일꾼(스레드 하나)은 서버를 켠 뒤와 공연 목록이 바뀔 때 홈 드롭다운에 나오는 공연·날짜 전부를
  한 번에 하나씩, 사이에 쉬면서 계산해 둔다. 걷기 구간 선이 아직 직선(근사)이면 보행 경로를 받아 패키지에 넣어 둔다
  (화면이 /api/route 를 따로 부르지 않아도 된다).
- plan_id·세션 기록·취향 순서·가게 이름 다듬기는 요청마다 따로 한다. 캐시는 엔진 결과만 담는다.

외부 API 부담: 같은 요청은 신선한 동안(가까운 날 60분, 먼 날 12시간) 다시 계산하지 않고, 결과는 디스크에 남아
서버를 다시 켜도 다시 묻지 않는다.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import logging
import math
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("nchalo.server")

KST = dt.timezone(dt.timedelta(hours=9))
NEAR_TTL_S = 60 * 60            # 24시간 안에 시작하는 동선: 실시간 혼잡이 섞이므로 1시간
FAR_TTL_S = 12 * 60 * 60        # 그 뒤 날짜: 12시간
STALE_MAX_S = 24 * 60 * 60      # 이보다 오래된 결과는 내주지 않는다
MAX_MEM = 160                   # 한 건 300KB 안팎: 메모리 50MB 안
HORIZON_DAYS = 14               # 홈 날짜 고르기와 같은 범위(오늘 + 13일)
GAP_S = 2.0                     # 데우기 계산 사이 쉬는 시간(desk 부담)
IDLE_S = 300.0                  # 할 일이 없을 때 다시 살펴보는 간격
HOME_DEFAULT = {"lat": 37.56, "lng": 126.825}   # 마곡: 집을 안 정한 홈 화면의 귀가 예시(web/js/state.js HOMES)
VARIANTS = [{"prefs": [], "budget_per_person": 50000}, {"prefs": ["디저트"], "budget_per_person": 30000},
            {"prefs": ["야경"], "budget_per_person": 80000}]   # web/js/routes-map.js VARIANTS 와 같아야 한다
HOME_K = 5
ON_FOOT = {"walk": "night_safe", "bike": "walk", "run": "run"}  # web/js/routes-map.js ON_FOOT
MAX_RECENT_HOMES = 3


def enabled_by_default() -> bool:
    """시험(pytest) 중에는 끈다: 시험끼리 결과를 나눠 쓰면 안 된다. 켜려면 create_app(home_cache=True)."""
    return "pytest" not in sys.modules and os.environ.get("NCHALO_HOME_CACHE", "1") not in ("0", "false", "off")


def key_of(req: dict, k: int) -> str:
    raw = json.dumps({"req": req, "k": k}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _start_of(req: dict) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(req.get("start")))
        return t if t.tzinfo else t.replace(tzinfo=KST)
    except (TypeError, ValueError):
        return None


def ttl_for(req: dict, now: dt.datetime) -> float:
    s = _start_of(req)
    return NEAR_TTL_S if s is None or s - now < dt.timedelta(hours=24) else FAR_TTL_S


# --------------------------------------------------------------------------- 걷기 구간 선
def _km(p, q) -> float:
    return math.hypot(p[0] - q[0], (p[1] - q[1]) * math.cos(math.radians(p[0]))) * 111.2


def _line_km(line) -> float:
    return sum(_km(line[i - 1], line[i]) for i in range(1, len(line)))


def _rough(leg: dict) -> bool:
    if leg.get("parts"):
        return False   # 나눠 그린 구간(자전거+걷기)은 엔진이 이미 길을 넣었다
    line = leg.get("line")
    n = len(line) if isinstance(line, list) else 0
    return leg.get("line_approx") is True or (leg.get("line_approx") is None and n <= 4)


def fill_lines(packages: Any, route_fn: Callable[[dict], dict], area: str) -> int:
    """직선(근사)으로 남은 걷기·자전거 구간에 보행 경로 선을 넣는다(화면 refineLegs 와 같은 규칙). -> 바꾼 구간 수."""
    n = 0
    for p in packages if isinstance(packages, list) else []:
        if not isinstance(p, dict):
            continue
        by = {s.get("order"): s for s in p.get("stops") or [] if isinstance(s, dict)}
        for leg in p.get("legs") or []:
            a, b = by.get(leg.get("from")), by.get(leg.get("to"))
            mode = ON_FOOT.get(leg.get("mode"))
            if not mode or not a or not b or a.get("kind") == "home" or b.get("kind") == "home" or not _rough(leg):
                continue
            if not all(isinstance(x.get(c), (int, float)) for x in (a, b) for c in ("lat", "lng")):
                continue
            pa, pb = (a["lat"], a["lng"]), (b["lat"], b["lng"])
            d = _km(pa, pb)
            for m in dict.fromkeys((mode, "walk")):
                try:
                    r = route_fn({"area": p.get("area") or area, "a": {"lat": pa[0], "lng": pa[1]},
                                  "b": {"lat": pb[0], "lng": pb[1]}, "mode": m})
                except Exception:  # noqa: BLE001 - 선은 덤이다. 못 받으면 화면이 따로 묻는다
                    r = None
                line = (r or {}).get("line")
                if not (isinstance(line, list) and len(line) > 1) or r.get("fallback") or r.get("approximate"):
                    break  # 길을 못 받음: 화면 몫으로 남긴다
                if _line_km(line) <= max(2.5 * d, d + 0.4):
                    leg["line"], leg["line_approx"] = line, False
                    n += 1
                    break
    return n


# --------------------------------------------------------------------------- 캐시
class HomeRouteCache:
    def __init__(self, folder: Path | None, now: Callable[[], dt.datetime]):
        self.dir = Path(folder) if folder else None
        self.now = now
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()
        self.hits = self.misses = self.stale_hits = 0
        if self.dir:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.dir = None

    def _file(self, key: str) -> Path | None:
        return self.dir / f"{key}.json" if self.dir else None

    def _read(self, key: str) -> dict | None:
        with self._lock:
            e = self._mem.get(key)
        if e is not None:
            return e
        f = self._file(key)
        if f is None or not f.is_file():
            return None
        try:
            e = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(e, dict) or "packages" not in e:
            return None
        e["raw"] = json.dumps(e.pop("packages"), ensure_ascii=False, default=str)   # 메모리에는 문자열로: 꺼낼 때 json.loads 가 deepcopy 보다 몇 배 빠르다
        self._remember(key, e)
        return e

    def _remember(self, key: str, e: dict) -> None:
        with self._lock:
            self._mem[key] = e
            if len(self._mem) > MAX_MEM:
                for k in sorted(self._mem, key=lambda x: self._mem[x].get("saved", 0))[: len(self._mem) - MAX_MEM]:
                    self._mem.pop(k, None)

    def get(self, key: str) -> tuple[Any, bool] | None:
        """-> (packages 사본, 신선한가) 또는 None. 하루 넘게 지난 것은 None."""
        e = self._read(key)
        if e is None:
            self.misses += 1
            return None
        age = time.time() - float(e.get("saved") or 0)
        if age > STALE_MAX_S:
            self.misses += 1
            return None
        fresh = age <= float(e.get("ttl") or NEAR_TTL_S)
        if fresh:
            self.hits += 1
        else:
            self.stale_hits += 1
        return json.loads(e["raw"]), fresh

    def fresh(self, key: str) -> bool:
        e = self._read(key)
        return e is not None and time.time() - float(e.get("saved") or 0) <= float(e.get("ttl") or NEAR_TTL_S)

    def entry(self, key: str) -> dict | None:
        return self._read(key)

    def put(self, key: str, req: dict, packages: Any, *, lines: bool = False, saved: float | None = None) -> None:
        if not isinstance(packages, list) or not packages:
            return   # 빈 결과·오류는 남기지 않는다(다음 요청이 다시 계산)
        raw = json.dumps(packages, ensure_ascii=False, separators=(",", ":"), default=str)
        e = {"saved": saved or time.time(), "ttl": ttl_for(req, self.now()), "lines": lines,
             "start": req.get("start"), "event_id": req.get("event_id")}
        self._remember(key, {**e, "raw": raw})
        f = self._file(key)
        if f is None:
            return
        try:
            tmp = f.with_suffix(".tmp")
            head = json.dumps(e, ensure_ascii=False, separators=(",", ":"), default=str)
            tmp.write_text(head[:-1] + ',"packages":' + raw + "}", encoding="utf-8")
            os.replace(tmp, f)
        except OSError as ex:
            log.info("홈 동선 캐시 저장 실패: %s", ex)

    def prune(self) -> int:
        """하루 넘게 지난 파일을 지운다."""
        if not self.dir:
            return 0
        n = 0
        cut = time.time() - STALE_MAX_S
        for f in self.dir.glob("*.json"):
            try:
                if f.stat().st_mtime < cut:
                    f.unlink()
                    n += 1
            except OSError:
                pass
        return n

    def stats(self) -> dict:
        return {"hits": self.hits, "stale_hits": self.stale_hits, "misses": self.misses, "memory": len(self._mem)}


# --------------------------------------------------------------------------- 데우기
class HomeRouteWarmer:
    """홈 드롭다운에 나오는 공연·날짜의 동선을 하나씩 미리 계산한다. 스레드 하나, 계산 사이 GAP_S 쉼."""

    def __init__(self, cache: HomeRouteCache, *, list_events: Callable[[], list[dict]],
                 prepare: Callable[[dict], dict], compute: Callable[[dict, int], Any],
                 route_fn: Callable[[dict], dict] | None, now: Callable[[], dt.datetime],
                 gap_s: float = GAP_S, idle_s: float = IDLE_S):
        self.cache = cache
        self.list_events = list_events
        self.prepare = prepare
        self.compute = compute
        self.route_fn = route_fn
        self.now = now
        self.gap_s = gap_s
        self.idle_s = idle_s
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._urgent: list[dict] = []
        self._ulock = threading.Lock()
        self._homes: dict[tuple, float] = {}
        self._thread: threading.Thread | None = None
        self.done = 0
        self.last_round: dict = {}

    # ---- 바깥에서 부르는 것
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="nchalo-home-warm", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def nudge(self) -> None:
        self._wake.set()

    def refresh_later(self, req: dict) -> None:
        """오래된 결과를 내준 요청: 다음 차례에 새로 계산한다."""
        with self._ulock:
            if len(self._urgent) < 50 and req not in self._urgent:
                self._urgent.append(copy.deepcopy(req))
        self._wake.set()

    def saw_home(self, home: Any) -> None:
        """최근 들어온 집 좌표(소수 셋째 자리). 기본(마곡) 말고 최근 셋까지 가까운 이틀을 같이 데운다."""
        if not isinstance(home, dict) or not isinstance(home.get("lat"), (int, float)) or not isinstance(home.get("lng"), (int, float)):
            return
        k = (round(home["lat"], 3), round(home["lng"], 3))
        if k == (round(HOME_DEFAULT["lat"], 3), round(HOME_DEFAULT["lng"], 3)):
            return
        self._homes[k] = time.time()
        if len(self._homes) > 20:
            for old in sorted(self._homes, key=self._homes.get)[:-20]:
                self._homes.pop(old, None)

    # ---- 할 일 목록
    def bodies(self) -> list[dict]:
        """화면(routes-map.js loadSampleRoutes)이 보내는 것과 같은 /api/plan 본문들. 가까운 날짜부터."""
        now = self.now().astimezone(KST)
        today = now.date()
        last = today + dt.timedelta(days=HORIZON_DAYS - 1)
        cut = time.time() - 24 * 3600
        homes = [HOME_DEFAULT] + [{"lat": a, "lng": b} for (a, b), t in
                                  sorted(self._homes.items(), key=lambda x: -x[1]) if t > cut][:MAX_RECENT_HOMES]
        common = {"duration_min": 180, "party_size": 2, "gender": None, "lang": "ko"}
        out: list[tuple] = []
        try:
            events = self.list_events() or []
        except Exception as e:  # noqa: BLE001
            log.info("홈 동선 데우기: 공연 목록 실패 %s", e)
            events = []
        for ev in events:
            if not isinstance(ev, dict) or not ev.get("id") or not ev.get("end"):
                continue
            end = _start_of({"start": ev["end"]})
            if end is None or end < now or end.astimezone(KST).date() > last:
                continue
            if ev.get("area") in ("jamsil", "mapo", "yeouido"):
                where = {"area": ev["area"]}
            elif isinstance(ev.get("lat"), (int, float)) and isinstance(ev.get("lng"), (int, float)):
                name = ev.get("venue_name") or ev.get("place")
                where = {"area": "auto", "center": {"lat": ev["lat"], "lng": ev["lng"], **({"name": name} if name else {})}}
            else:
                where = {"area": ev.get("area") or "jamsil"}
            day = (end.astimezone(KST).date() - today).days
            for hi, h in enumerate(homes):
                if hi and day > 1:
                    continue
                base = {**where, "mode": "event", "event_id": ev["id"], "start": ev["end"], "home": h, **common}
                out.extend(((day, hi, end.isoformat()), {**base, **v}) for v in VARIANTS)
        for d in range(1, HORIZON_DAYS):   # 공연 없이(잠실) 그 날 21:00 — 오늘은 '지금' 기준이라 열쇠가 10분마다 바뀌어 뺀다
            day = today + dt.timedelta(days=d)
            for hi, h in enumerate(homes):
                if hi and d > 1:
                    continue
                base = {"area": "jamsil", "mode": "daily", "event_id": None, "start": f"{day.isoformat()}T21:00:00+09:00",
                        "home": h, **common}
                out.extend(((d, hi, "~"), {**base, **v}) for v in VARIANTS)
        out.sort(key=lambda x: x[0])
        return [b for _, b in out]

    # ---- 한 건
    def warm_one(self, body: dict) -> str:
        """-> 'fresh' | 'computed' | 'lines' | 'skip'"""
        try:
            req = self.prepare(body)
        except Exception as e:  # noqa: BLE001 - 지난 공연·없는 공연 등
            log.debug("홈 동선 데우기 준비 실패 %s: %s", body.get("event_id"), e)
            return "skip"
        key = key_of(req, HOME_K)
        e = self.cache.entry(key)
        if e is not None and self.cache.fresh(key):
            if e.get("lines") or self.route_fn is None:
                return "fresh"
            pk = json.loads(e["raw"])
            fill_lines(pk, self.route_fn, req.get("area") or "jamsil")
            self.cache.put(key, req, pk, lines=True, saved=e["saved"])   # 선만 채웠으니 신선도는 그대로
            return "lines"
        packages = self.compute(dict(req), HOME_K)
        if self.route_fn is not None:
            fill_lines(packages, self.route_fn, req.get("area") or "jamsil")
        self.cache.put(key, req, packages, lines=self.route_fn is not None)
        return "computed"

    def _urgent_one(self) -> bool:
        with self._ulock:
            req = self._urgent.pop(0) if self._urgent else None
        if req is None:
            return False
        try:
            key = key_of(req, HOME_K)
            if not self.cache.fresh(key):
                packages = self.compute(dict(req), HOME_K)
                if self.route_fn is not None:
                    fill_lines(packages, self.route_fn, req.get("area") or "jamsil")
                self.cache.put(key, req, packages, lines=self.route_fn is not None)
                self.done += 1
        except Exception as e:  # noqa: BLE001
            log.info("홈 동선 다시 계산 실패: %s", e)
        return True

    def run_round(self) -> dict:
        """할 일 목록을 한 번 훑는다. 계산한 것 사이에만 쉰다."""
        t0 = time.monotonic()
        counts = {"fresh": 0, "computed": 0, "lines": 0, "skip": 0, "error": 0}
        for body in self.bodies():
            if self._stop.is_set():
                break
            while self._urgent_one():
                self._stop.wait(self.gap_s)
            try:
                r = self.warm_one(body)
            except Exception as e:  # noqa: BLE001 - 한 건 실패로 멈추지 않는다
                log.info("홈 동선 데우기 실패 %s: %s", body.get("event_id") or body.get("start"), e)
                r = "error"
            counts[r] += 1
            if r in ("computed", "lines", "error"):
                self.done += 1
                self._stop.wait(self.gap_s)
        self.cache.prune()
        counts["seconds"] = round(time.monotonic() - t0, 1)
        self.last_round = counts
        if counts["computed"] or counts["lines"]:
            log.info("홈 동선 데우기: %s", counts)
        return counts

    def _run(self) -> None:
        self._stop.wait(5.0)   # 서버 워밍업(골목 점수·보행망)이 먼저
        while not self._stop.is_set():
            try:
                self.run_round()
            except Exception:  # noqa: BLE001
                log.exception("홈 동선 데우기 오류")
            while self._urgent_one():
                self._stop.wait(self.gap_s)
            self._wake.wait(self.idle_s)
            self._wake.clear()
