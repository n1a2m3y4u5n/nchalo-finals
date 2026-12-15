"""N차로 부하 테스트 (docs/next/C_data_tech.md E12, 백로그 12). httpx + asyncio, 새 의존성 없음.

사용 (app/ 에서):
    python -m uvicorn server.main:app --port 8804                    # 다른 터미널(또는 백그라운드)
    python loadtest/run.py --base-url http://127.0.0.1:8804 --users 100 --iterations 2

가상 사용자 1명 = 브라우저 1개(자기 쿠키 보관). 모두 같은 IP 에서 나가므로 본선장 공용 Wi-Fi 와 같은 조건이다.
흐름(한 번 = iteration):
    page      GET  /                                  index.html (익명 클라이언트 쿠키 nchalo_cid 발급)
    parse     POST /api/parse                         자연어 요청
    plan      POST /api/plan                          parse 결과 그대로(프런트와 같음)
    detail    GET  /api/sources + POST /api/route × 구간(최대 3)   패키지 상세 화면의 지도 경로
    simulate  POST /api/simulate                      분산 시뮬레이션(같은 조건은 서버가 10분 캐시)
    realtime  GET  /api/realtime/{code}               행사장 실시간 혼잡(키 없으면 예측값)
단계 사이에 think 시간(지터 포함)을 둔다. 결과: 단계별 p50/p95/p99, 상태 코드, 429 수, 오류율.

운영 주소(로컬이 아닌 호스트)는 --allow-remote 없이는 거부한다. 운영 서버에 부하 테스트를 하지 않는다.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

TEXTS = [
    "잠실 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가",
    "잠실 야구 끝나고 넷이 맥주 한잔, 1인 4만원, 분당 귀가",
    "홍대에서 퇴근 후 셋이 2시간 조용한 곳, 1인 3만원",
    "여의도 한강 야경 보고 둘이 산책, 1인 4만원",
    "Night out in Mapo for two after work, 40,000 won each",
]
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"}
STEPS = ("page", "parse", "plan", "detail.sources", "detail.route", "simulate", "realtime")


@dataclass
class Stats:
    lat: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    status: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    exc: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    flows_ok: int = 0
    flows: int = 0

    def add(self, step: str, ms: float, status: int | None, err: str | None = None) -> None:
        self.lat[step].append(ms)
        if status is not None:
            self.status[step][status] += 1
        if err:
            self.exc[step][err] += 1


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    k = max(0, min(len(s) - 1, int(round(p / 100 * (len(s) - 1)))))
    return s[k]


def is_error(step: str, status: int) -> bool:
    """429 는 따로 센다. /api/route 400·404(보행 네트워크에서 먼 점)는 프런트가 직선으로 대체하는 정상 경로."""
    if status == 429 or 200 <= status < 400:
        return False
    if step == "detail.route" and status in (400, 404):
        return False
    return True


class User:
    def __init__(self, idx: int, base: str, stats: Stats, args, events: dict[str, list[dict]]):
        self.idx = idx
        self.stats = stats
        self.args = args
        self.events = events
        self.rng = random.Random(args.seed * 1000 + idx)
        headers = {"Accept": "application/json", "User-Agent": "nchalo-loadtest/1"}
        if args.identity == "header":
            headers["X-Client-Id"] = f"loadtest-{args.seed:04d}-{idx:06d}"
        self.client = httpx.AsyncClient(base_url=base, timeout=args.timeout, headers=headers,
                                        limits=httpx.Limits(max_connections=4), follow_redirects=False)
        self.no_cookies = args.identity == "none"  # 쿠키를 저장하지 않는 클라이언트(스크립트형 남용 흉내)

    async def call(self, step: str, method: str, path: str, **kw) -> httpx.Response | None:
        t0 = time.perf_counter()
        try:
            r = await self.client.request(method, path, **kw)
        except httpx.TimeoutException:
            self.stats.add(step, (time.perf_counter() - t0) * 1000, None, "timeout")
            return None
        except httpx.HTTPError as e:
            self.stats.add(step, (time.perf_counter() - t0) * 1000, None, type(e).__name__)
            return None
        self.stats.add(step, (time.perf_counter() - t0) * 1000, r.status_code)
        if self.no_cookies:
            self.client.cookies.clear()
        return r

    async def think(self) -> None:
        if self.args.think > 0:
            await asyncio.sleep(self.args.think * self.rng.uniform(0.5, 1.5))

    async def flow(self) -> bool:
        ok = True
        r = await self.call("page", "GET", "/")
        ok &= r is not None and r.status_code < 400
        text = self.rng.choice(TEXTS)
        r = await self.call("parse", "POST", "/api/parse", json={"text": text})
        req = r.json() if r is not None and r.status_code == 200 else {"area": "jamsil", "mode": "daily"}
        ok &= r is not None and r.status_code == 200
        req = {k: v for k, v in req.items() if k not in ("parsed", "use_llm")} if isinstance(req, dict) else {}
        area = req.get("area") or "jamsil"
        await self.think()
        r = await self.call("plan", "POST", "/api/plan", json=req)
        ok &= r is not None and r.status_code == 200
        packages = (r.json() or {}).get("packages") if r is not None and r.status_code == 200 else None
        await self.think()
        # detail: 첫 패키지의 구간 경로 + 출처 이름
        r = await self.call("detail.sources", "GET", "/api/sources")
        ok &= r is not None and r.status_code == 200
        stops = []
        if isinstance(packages, list) and packages and isinstance(packages[0], dict):
            stops = [s for s in packages[0].get("stops") or []
                     if isinstance(s, dict) and isinstance(s.get("lat"), (int, float)) and isinstance(s.get("lng"), (int, float))]
        for a, b in list(zip(stops, stops[1:]))[:3]:
            r = await self.call("detail.route", "POST", "/api/route",
                                json={"area": area, "a": {"lat": a["lat"], "lng": a["lng"]},
                                      "b": {"lat": b["lat"], "lng": b["lng"]}, "mode": "walk"})
            ok &= r is not None and not is_error("detail.route", r.status_code) and r.status_code != 429
        await self.think()
        evs = self.events.get(area) or self.events.get("jamsil") or []
        ev = next((e for e in evs if e.get("id") == req.get("event_id")), evs[0] if evs else {})
        r = await self.call("simulate", "POST", "/api/simulate",
                            json={"area": area, "event_id": ev.get("id"), "n_users": 500})
        ok &= r is not None and r.status_code == 200
        await self.think()
        code = ev.get("venue_code") or "POI109"
        r = await self.call("realtime", "GET", f"/api/realtime/{code}")
        ok &= r is not None and r.status_code == 200
        return bool(ok)

    async def run(self, start_delay: float) -> None:
        await asyncio.sleep(start_delay)
        try:
            for _ in range(self.args.iterations):
                good = await self.flow()
                self.stats.flows += 1
                self.stats.flows_ok += int(good)
                await self.think()
        finally:
            await self.client.aclose()


async def wait_ready(base: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    last: Any = None
    async with httpx.AsyncClient(base_url=base, timeout=5) as c:
        while time.monotonic() < deadline:
            try:
                r = await c.get("/api/health")
                last = r.json()
                if r.status_code == 200 and last.get("ok") and last.get("alleys_ready"):
                    return last
            except (httpx.HTTPError, ValueError) as e:
                last = type(e).__name__
            await asyncio.sleep(1.0)
    raise SystemExit(f"서버가 준비되지 않았습니다({timeout:.0f}초): {last}")


async def load_events(base: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    async with httpx.AsyncClient(base_url=base, timeout=10) as c:
        for area in ("jamsil", "mapo", "yeouido"):
            try:
                r = await c.get("/api/events", params={"area": area})
                out[area] = [e for e in r.json() if isinstance(e, dict)] if r.status_code == 200 else []
            except (httpx.HTTPError, ValueError):
                out[area] = []
    return out


def report(stats: Stats, wall: float, args) -> dict:
    rows = []
    all_lat: list[float] = []
    tot = Counter()
    for step in STEPS:
        lat = stats.lat.get(step, [])
        if not lat:
            continue
        st = stats.status.get(step, Counter())
        n = len(lat)
        n429 = st.get(429, 0)
        errs = sum(c for s, c in st.items() if is_error(step, s)) + sum(stats.exc.get(step, Counter()).values())
        rows.append({"step": step, "n": n, "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "p99_ms": pct(lat, 99),
                     "max_ms": max(lat), "mean_ms": statistics.fmean(lat), "n_429": n429, "errors": errs,
                     "error_rate": errs / n, "status": dict(sorted(st.items())),
                     "exceptions": dict(stats.exc.get(step, Counter()))})
        all_lat += lat
        tot.update({"n": n, "n429": n429, "errors": errs})
    gets = [x for s in ("page", "detail.sources", "realtime") for x in stats.lat.get(s, [])]
    summary = {
        "users": args.users, "iterations": args.iterations, "think_sec": args.think, "ramp_sec": args.ramp,
        "identity": args.identity, "wall_sec": round(wall, 2), "requests": tot["n"],
        "rps": round(tot["n"] / wall, 1) if wall else None,
        "p50_ms": pct(all_lat, 50), "p95_ms": pct(all_lat, 95), "get_p95_ms": pct(gets, 95),
        "plan_p95_ms": pct(stats.lat.get("plan", []), 95),
        "n_429": tot["n429"], "rate_429": tot["n429"] / tot["n"] if tot["n"] else 0,
        "errors": tot["errors"], "error_rate": tot["errors"] / tot["n"] if tot["n"] else 0,
        "flows": stats.flows, "flows_ok": stats.flows_ok,
    }
    print(f"\n{'step':<15}{'n':>6}{'p50ms':>9}{'p95ms':>9}{'p99ms':>9}{'max':>9}{'429':>6}{'err':>6}  status")
    for r in rows:
        print(f"{r['step']:<15}{r['n']:>6}{r['p50_ms']:>9.0f}{r['p95_ms']:>9.0f}{r['p99_ms']:>9.0f}{r['max_ms']:>9.0f}"
              f"{r['n_429']:>6}{r['errors']:>6}  {r['status']}{' ' + str(r['exceptions']) if r['exceptions'] else ''}")
    print(f"\nALL: {summary['requests']} req in {summary['wall_sec']}s ({summary['rps']} req/s), "
          f"p50 {summary['p50_ms']:.0f}ms, p95 {summary['p95_ms']:.0f}ms | GET p95 {summary['get_p95_ms']:.0f}ms, "
          f"plan p95 {summary['plan_p95_ms']:.0f}ms | 429 {summary['n_429']} ({summary['rate_429']:.1%}), "
          f"errors {summary['errors']} ({summary['error_rate']:.1%}) | flows ok {stats.flows_ok}/{stats.flows}")
    # 백로그 12 완료 기준: GET p95 ≤ 500ms, /api/plan p95 ≤ 2.5s, 오류율 < 1%
    checks = {"get_p95_le_500ms": summary["get_p95_ms"] <= 500, "plan_p95_le_2500ms": summary["plan_p95_ms"] <= 2500,
              "error_rate_lt_1pct": summary["error_rate"] < 0.01, "no_429": summary["n_429"] == 0}
    print("targets: " + ", ".join(f"{k}={'PASS' if v else 'FAIL'}" for k, v in checks.items()))
    return {"summary": summary, "steps": rows, "targets": checks}


async def main_async(args) -> int:
    base = args.base_url.rstrip("/")
    host = (urlparse(base).hostname or "").lower()
    if host not in LOCAL_HOSTS and not args.allow_remote:
        print(f"거부: {host} 는 로컬 주소가 아닙니다. 운영 서버에 부하 테스트를 하지 않습니다(--allow-remote 로만 허용).",
              file=sys.stderr)
        return 2
    health = await wait_ready(base, args.ready_timeout)
    events = await load_events(base)
    print(f"server ok: {health} | events: {', '.join(f'{k}={len(v)}' for k, v in events.items())}")
    print(f"users={args.users} iterations={args.iterations} think={args.think}s ramp={args.ramp}s "
          f"identity={args.identity}")
    stats = Stats()
    users = [User(i, base, stats, args, events) for i in range(args.users)]
    t0 = time.perf_counter()
    await asyncio.gather(*(u.run(args.ramp * i / max(1, args.users)) for i, u in enumerate(users)))
    wall = time.perf_counter() - t0
    out = report(stats, wall, args)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"json: {args.json}")
    return 0 if out["summary"]["error_rate"] < 0.01 else 1


def parse_args(argv: list[str] | None = None):
    p = argparse.ArgumentParser(description="N차로 부하 테스트(로컬 서버 전용)")
    p.add_argument("--base-url", default="http://127.0.0.1:8804")
    p.add_argument("--users", type=int, default=100, help="동시 가상 사용자 수")
    p.add_argument("--iterations", type=int, default=2, help="사용자당 흐름 반복 수")
    p.add_argument("--think", type=float, default=1.0, help="단계 사이 대기(초, ±50%% 지터)")
    p.add_argument("--ramp", type=float, default=5.0, help="모든 사용자가 시작하기까지 걸리는 시간(초)")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--identity", choices=("cookie", "header", "none"), default="cookie",
                   help="cookie: 브라우저처럼 쿠키 보관, header: X-Client-Id, none: 쿠키 버림(남용 흉내)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--ready-timeout", type=float, default=90.0)
    p.add_argument("--json", help="결과 JSON 저장 경로")
    p.add_argument("--allow-remote", action="store_true", help="로컬이 아닌 주소 허용(운영 서버 금지)")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main_async(parse_args())))
