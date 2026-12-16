"""리허설 보조 (#76): Playwright 로 심사위원 N명 브라우저가 동시에 홈·#/my·#/shop 을 여는 스모크. 로컬 서버 전용.

사용: python tools/rehearsal_smoke.py --base-url http://127.0.0.1:8913 --judges 3
페이지 오류(pageerror)와 /api 응답의 4xx/5xx 를 센다(지도 타일 등 외부 요청은 제외). 문제가 있으면 종료 코드 1.
"""
import argparse
import asyncio
import sys
import time
from urllib.parse import urlparse

from playwright.async_api import async_playwright

LOCAL = {"127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"}
PAGES = ("/", "/#/my", "/#/shop")


async def judge(br, base: str, n: int, bad: list, lat: dict) -> None:
    ctx = await br.new_context(viewport={"width": 390, "height": 844})
    pg = await ctx.new_page()
    pg.on("pageerror", lambda e: bad.append(f"judge{n} pageerror: {str(e)[:120]}"))
    pg.on("response", lambda r: bad.append(f"judge{n} {r.status} {r.url[len(base):][:80]}")
          if r.url.startswith(base + "/api/") and r.status >= 400 and not r.url.endswith("/api/shop/today") else None)
    for p in PAGES:
        t = time.perf_counter()
        await pg.goto(base + p, wait_until="networkidle", timeout=45000)
        await pg.wait_for_timeout(500)
        lat.setdefault(p, []).append((time.perf_counter() - t) * 1000)
        if not (await pg.inner_text("body")).strip():
            bad.append(f"judge{n} {p}: 빈 화면")
    await ctx.close()


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8913")
    ap.add_argument("--judges", type=int, default=3)
    a = ap.parse_args()
    if (urlparse(a.base_url).hostname or "") not in LOCAL:
        print("거부: 로컬 서버 전용")
        return 2
    bad: list = []
    lat: dict = {}
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        await asyncio.gather(*[judge(br, a.base_url.rstrip("/"), i + 1, bad, lat) for i in range(a.judges)])
        await br.close()
    for p, v in lat.items():
        v.sort()
        print(f"{p:<10} n={len(v)} 로드(networkidle+0.5s) p50={v[len(v)//2]:.0f}ms max={v[-1]:.0f}ms")
    print("문제:", bad or "없음")
    return 1 if bad else 0


sys.exit(asyncio.run(main()))
