import asyncio, pathlib, sys
from playwright.async_api import async_playwright
async def m():
    async with async_playwright() as p:
        b=await p.chromium.launch(); pg=await b.new_page()
        errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
        await pg.goto(pathlib.Path(sys.argv[2] if len(sys.argv)>2 else 'comp4.html').resolve().as_uri()+'?capture'); await pg.wait_for_timeout(2000)
        for t in [float(x) for x in (sys.argv[1] if len(sys.argv)>1 else '5,12,27,32,37,44,50,62,67,73,79').split(',')]:
            try: await pg.evaluate(f'window.renderAsync({t})')
            except Exception as e: errs.append(f'{t}: {str(e)[:150]}')
        print(errs[:6]); await b.close()
asyncio.run(m())
