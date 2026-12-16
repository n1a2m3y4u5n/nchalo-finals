"""동시 접속 리허설 (#76): 심사위원 N명이 한꺼번에 시연 흐름을 밟는다. httpx + asyncio, 새 의존성 없음.

심사위원 1명 = 브라우저 1개(자기 쿠키 보관). 모두 같은 IP 에서 나가므로 본선장 공용 Wi-Fi 와 같은 조건이다.
흐름: 세션 -> 문장 해석(parse) -> 패키지(plan) -> 예약(Idempotency-Key, 더블클릭 = 같은 키 동시 2번)
      -> 가상 결제(더블클릭 = 동시 2번) -> [전원 완료 후] 주최사 퇴장 배정 -> 내 예약에서 출발 시각 확인
      -> 거점 체크인(QR 문자열, 같은 QR 한 번 더 = 중복 스캔).
내내 각 심사위원이 `#/my` 처럼 GET /api/bookings/me 를 --my-interval 초마다 다시 부른다(프런트 my.js 는 15초).

로컬 서버 전용이다: 로컬이 아닌 호스트는 거부한다(운영 Fly 앱에 부하를 주지 않는다).

사용:
    NCHALO_ORG_CODE=rehearsal-org python -m uvicorn server.main:app --port 8913 &
    python tools/rehearsal.py --base-url http://127.0.0.1:8913 --org-code rehearsal-org --judges 10 --pick same
    (NCHALO_DB_PATH 를 임시 파일로 두면 시연 DB 를 건드리지 않는다.)
종료 코드: 중복 예약·중복 체크인·중복 티켓이 하나라도 있거나 5xx/예외가 있으면 1.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sqlite3
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from urllib.parse import urlparse

import httpx

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"}
TEXT = "잠실 콘서트 끝나고 둘이서 3시간, 1인 5만원"


class Rec:
    def __init__(self) -> None:
        self.lat: dict[str, list[float]] = defaultdict(list)
        self.status: dict[str, Counter] = defaultdict(Counter)
        self.codes: dict[str, Counter] = defaultdict(Counter)   # 응답 detail.code (sold_out, already_checked_in ...)
        self.exc: Counter = Counter()
        self.problems: list[str] = []

    async def call(self, c: httpx.AsyncClient, name: str, method: str, url: str, **kw) -> httpx.Response | None:
        t = time.perf_counter()
        try:
            r = await c.request(method, url, **kw)
        except Exception as e:  # 연결·시간 초과
            self.exc[f"{name}:{type(e).__name__}"] += 1
            self.lat[name].append((time.perf_counter() - t) * 1000)
            return None
        self.lat[name].append((time.perf_counter() - t) * 1000)
        self.status[name][r.status_code] += 1
        if r.status_code >= 400:
            try:
                d = r.json().get("detail")
                self.codes[name][d.get("code") if isinstance(d, dict) else str(d)[:30]] += 1
            except Exception:
                self.codes[name]["?"] += 1
        return r


def pct(v: list[float], p: float) -> float:
    s = sorted(v)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))] if s else 0.0


class Judge:
    def __init__(self, n: int, a: argparse.Namespace, rec: Rec, gate: dict) -> None:
        self.n, self.a, self.rec, self.gate = n, a, rec, gate
        self.c = httpx.AsyncClient(base_url=a.base_url, timeout=30.0)
        self.booking: dict | None = None
        self.sold_out = False
        self.depart_seen_s: float | None = None
        self.checkins_ok = 0
        self.stop_flag = False
        self.my_reloads = 0

    async def think(self) -> None:
        await asyncio.sleep(self.a.think * random.uniform(0.5, 1.5))

    async def reloader(self) -> None:
        while not self.stop_flag:
            await asyncio.sleep(self.a.my_interval)
            if self.stop_flag:
                break
            await self.rec.call(self.c, "my.reload", "GET", "/api/bookings/me")
            self.my_reloads += 1

    async def run(self) -> None:
        rc, c = self.rec, self.c
        bg = asyncio.create_task(self.reloader())
        try:
            await asyncio.sleep(random.uniform(0, self.a.ramp))
            await rc.call(c, "page", "GET", "/")
            await rc.call(c, "session", "POST", "/api/session", json={"nickname": f"심사{self.n}"})
            await self.think()
            r = await rc.call(c, "parse", "POST", "/api/parse", json={"text": TEXT})
            if r is None or r.status_code != 200:
                return
            await self.think()
            r = await rc.call(c, "plan", "POST", "/api/plan", json=r.json())
            if r is None or r.status_code != 200:
                return
            plan = r.json()
            pk = plan["packages"]
            idx = {"same": 0, "spread": self.n % len(pk), "random": random.randrange(len(pk))}[self.a.pick]
            await self.think()
            await self.book(plan["plan_id"], pk[idx]["id"])
            if self.booking and self.booking.get("status") == "pending_payment":
                await self.think()
                await self.pay()
        finally:
            self.gate["booked"] -= 1
            if self.gate["booked"] == 0:
                self.gate["ev"].set()
        await self.gate["ev"].wait()
        try:
            if self.booking and self.booking.get("status") == "confirmed":
                await self.watch_departure()
                await self.think()
                await self.checkin()
        finally:
            await asyncio.sleep(self.a.tail)
            self.stop_flag = True
            bg.cancel()
            await asyncio.gather(bg, return_exceptions=True)

    async def book(self, plan_id: str, package_id: str) -> None:
        body = {"plan_id": plan_id, "package_id": package_id, "party_size": self.a.party, "nickname": f"심사{self.n}"}
        h = {"Idempotency-Key": str(uuid.uuid4())}
        # 더블클릭: 같은 키로 동시에 두 번
        rs = await asyncio.gather(*[self.rec.call(self.c, "book", "POST", "/api/bookings", json=body, headers=h)
                                    for _ in range(2)])
        good = [r for r in rs if r is not None and r.status_code in (200, 201)]
        if not good:
            if any(r is not None and r.status_code == 409 and "sold_out" in r.text for r in rs):
                self.sold_out = True
            return
        ids = {r.json()["booking_id"] for r in good}
        if len(ids) != 1:
            self.rec.problems.append(f"judge{self.n}: 같은 Idempotency-Key 로 예약 {len(ids)}건 생성")
        self.booking = good[0].json()

    async def pay(self) -> None:
        bid = self.booking["booking_id"]
        rs = await asyncio.gather(*[self.rec.call(self.c, "pay", "POST", f"/api/bookings/{bid}/pay", json={"method": "virtual"})
                                    for _ in range(2)])
        good = [r.json() for r in rs if r is not None and r.status_code == 200]
        if good:
            self.booking = good[-1]
            if len({(g["paid_at"], (g.get("qr") or {}).get("ticket_id")) for g in good}) != 1:
                self.rec.problems.append(f"judge{self.n}: 결제 더블클릭에 결제 시각·티켓이 서로 다름")

    async def watch_departure(self) -> None:
        t0 = time.perf_counter()
        for _ in range(int(self.a.depart_wait / 1.0)):
            r = await self.rec.call(self.c, "my.poll", "GET", "/api/bookings/me")
            if r is not None and r.status_code == 200:
                mine = [b for b in r.json()["bookings"] if b["booking_id"] == self.booking["booking_id"]]
                if mine and mine[0].get("departure"):
                    self.booking = mine[0]
                    self.depart_seen_s = time.perf_counter() - t0
                    return
            await asyncio.sleep(1.0)
        self.rec.problems.append(f"judge{self.n}: 출발 배정이 {self.a.depart_wait}초 안에 내 예약에 안 보임")

    async def checkin(self) -> None:
        qr = self.booking["qr"]["url"]
        shops = {s["index"]: s["shop_id"] for s in self.booking["package"]["stops"] if s.get("shop_id")}
        for index, sid in sorted(shops.items()):
            sc = self.gate["shops"].get(sid)
            if sc is None:
                self.rec.problems.append(f"judge{self.n}: 거점 {sid} 로그인 정보 없음")
                continue
            r = await self.rec.call(sc, "checkin", "POST", "/api/checkins", json={"qr": qr})
            if r is not None and r.status_code == 200:
                self.checkins_ok += 1
            # 같은 QR 중복 스캔: 한 번만 인정돼야 한다
            d = await self.rec.call(sc, "checkin.dup", "POST", "/api/checkins", json={"qr": qr})
            if d is not None and d.status_code == 200:
                self.rec.problems.append(f"judge{self.n}: 같은 QR 두 번째 스캔이 200(중복 체크인)")
            await asyncio.sleep(random.uniform(0.2, 1.0))


async def main_async(a: argparse.Namespace) -> int:
    host = urlparse(a.base_url).hostname or ""
    if host not in LOCAL_HOSTS:
        print(f"거부: {host} 는 로컬이 아닙니다. 이 리허설은 로컬 서버 전용입니다(운영 서버에 부하를 주지 않는다).")
        return 2
    rec = Rec()
    org = httpx.AsyncClient(base_url=a.base_url, timeout=30.0)
    r = await rec.call(org, "org.login", "POST", "/api/organizer/login", json={"code": a.org_code})
    if r is None or r.status_code != 200:
        print("주최사 로그인 실패: --org-code 가 서버의 NCHALO_ORG_CODE 와 같은지 확인")
        return 2
    r = await rec.call(org, "org.reset", "POST", "/api/organizer/demo/reset", json={"end_in_min": a.end_in_min})
    reset = r.json()
    print(f"시연 초기화: {reset['event_id']} 거점 {len(reset['shops'])}곳")

    gate: dict = {"booked": a.judges, "ev": asyncio.Event(), "shops": {}}
    judges = [Judge(i + 1, a, rec, gate) for i in range(a.judges)]
    t_start = time.perf_counter()
    tasks = [asyncio.create_task(j.run()) for j in judges]

    async def organizer() -> None:
        await gate["ev"].wait()
        await asyncio.sleep(a.think)
        live = await rec.call(org, "org.live", "GET", "/api/organizer/live")
        # 예약으로 새로 생긴 거점도 있으니 지금 거점 목록(PIN 포함)으로 거점 기기를 로그인한다
        for s in live.json()["shops"]:
            sc = httpx.AsyncClient(base_url=a.base_url, timeout=30.0)
            lr = await rec.call(sc, "shop.login", "POST", "/api/shop/login", json={"shop_id": s["shop_id"], "pin": s["pin"]})
            if lr is not None and lr.status_code == 200:
                gate["shops"][s["shop_id"]] = sc
        await rec.call(org, "org.departures", "POST", "/api/organizer/departures", json={"sections": 6})

    org_task = asyncio.create_task(organizer())
    await asyncio.gather(*tasks, org_task, return_exceptions=True)
    elapsed = time.perf_counter() - t_start

    # ---- 최종 검증: 서버가 본 예약·체크인 수
    live = await rec.call(org, "org.live", "GET", "/api/organizer/live")
    lv = live.json() if live is not None and live.status_code == 200 else {}
    dup_bookings = dup_tickets = dup_checkins = 0
    codes = []
    for j in judges:
        mr = await j.c.get("/api/bookings/me")
        bs = mr.json()["bookings"] if mr.status_code == 200 else []
        if len(bs) > 1:
            dup_bookings += len(bs) - 1
            rec.problems.append(f"judge{j.n}: 예약 {len(bs)}건(1건이어야 함)")
        for b in bs:
            codes.append(b["code"])
            idx = [c["stop_index"] for c in b["checkins"]]
            if len(idx) != len(set(idx)):
                dup_checkins += 1
        await j.c.aclose()
    if len(codes) != len(set(codes)):
        dup_tickets += 1
        rec.problems.append("예약 번호가 겹침")

    caps = {}
    if a.db:
        try:
            db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
            caps = {n: c for n, c in db.execute("SELECT name, capacity FROM shops WHERE event_id=?", (reset["event_id"],))}
            db.close()
        except Exception as e:
            caps = {"_error": repr(e)}

    summary = {
        "judges": a.judges, "pick": a.pick, "party_size": a.party, "elapsed_s": round(elapsed, 1),
        "booked": sum(1 for j in judges if j.booking), "paid": sum(1 for j in judges if j.booking and j.booking.get("status") in ("confirmed", "in_progress", "completed")),
        "sold_out_judges": sum(1 for j in judges if j.sold_out),
        "departure_seen": sum(1 for j in judges if j.depart_seen_s is not None),
        "departure_latency_s_max": round(max([j.depart_seen_s for j in judges if j.depart_seen_s is not None] or [0]), 1),
        "checkins_ok": sum(j.checkins_ok for j in judges), "my_reloads": sum(j.my_reloads for j in judges),
        "duplicate_bookings": dup_bookings, "duplicate_checkins": dup_checkins, "duplicate_codes": dup_tickets,
        "server_bookings": lv.get("bookings"), "shop_capacity": caps,
        "rate_limit_429": {k: v[429] for k, v in rec.status.items() if v.get(429)},
        "errors_5xx": {k: sum(n for s, n in v.items() if s >= 500) for k, v in rec.status.items() if any(s >= 500 for s in v)},
        "exceptions": dict(rec.exc), "problems": rec.problems,
    }
    print("\n엔드포인트별 지연(ms)")
    print(f"{'step':<14}{'n':>5}{'p50':>9}{'p95':>9}{'max':>9}  상태코드  오류코드")
    for k in ("page", "session", "parse", "plan", "book", "pay", "my.poll", "my.reload", "org.live", "org.departures",
              "shop.login", "checkin", "checkin.dup"):
        v = rec.lat.get(k)
        if not v:
            continue
        print(f"{k:<14}{len(v):>5}{statistics.median(v):>9.0f}{pct(v, 95):>9.0f}{max(v):>9.0f}  "
              f"{dict(rec.status[k])}  {dict(rec.codes[k]) or ''}")
    print("\n요약")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if a.json:
        lat = {k: {"n": len(v), "p50": round(statistics.median(v)), "p95": round(pct(v, 95)), "max": round(max(v)),
                   "status": dict(rec.status[k]), "codes": dict(rec.codes[k])} for k, v in rec.lat.items() if v}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "latency_ms": lat}, f, ensure_ascii=False, indent=2)
    await org.aclose()
    bad = dup_bookings or dup_checkins or dup_tickets or rec.problems or rec.exc or summary["errors_5xx"]
    return 1 if bad else 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--base-url", default="http://127.0.0.1:8913")
    p.add_argument("--org-code", required=True, help="서버의 NCHALO_ORG_CODE")
    p.add_argument("--judges", type=int, default=10)
    p.add_argument("--party", type=int, default=2)
    p.add_argument("--pick", choices=("same", "spread", "random"), default="same",
                   help="same=전원 1안, spread=1·2·3안 돌려가며, random")
    p.add_argument("--think", type=float, default=2.0, help="단계 사이 평균 대기(초)")
    p.add_argument("--ramp", type=float, default=3.0, help="접속 시작을 0~N초에 퍼뜨림")
    p.add_argument("--my-interval", type=float, default=15.0, help="#/my 새로고침 주기(초)")
    p.add_argument("--depart-wait", type=float, default=25.0)
    p.add_argument("--tail", type=float, default=1.0)
    p.add_argument("--end-in-min", type=int, default=20)
    p.add_argument("--db", help="서버 DB 경로(읽기 전용으로 거점 정원을 보고)")
    p.add_argument("--json", help="결과 JSON 저장 경로")
    sys.exit(asyncio.run(main_async(p.parse_args())))


if __name__ == "__main__":
    main()
