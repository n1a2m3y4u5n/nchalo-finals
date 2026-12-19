# Usage: python shots.py OUTDIR [dsf]   -> stills of each shot at sample times + timing + determinism check
import sys, os, asyncio, pathlib, time, io
import numpy as np
from PIL import Image
from playwright.async_api import async_playwright
HERE = pathlib.Path(__file__).resolve().parent.parent
URL = (HERE / 'demo.html').as_uri() + '?capture'
SAMPLES = {'surge': [0.0, 1.5, 3.0, 4.5, 6.4], 'waves': [0.0, 2.0, 4.0, 6.0, 8.0, 9.9], 'home': [0.0, 1.5, 3.0, 4.4]}

async def main():
    out = sys.argv[1]; dsf = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    os.makedirs(out, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=dsf)
        msgs = []
        pg.on('console', lambda m: msgs.append(m.text))
        pg.on('pageerror', lambda e: msgs.append('ERR ' + str(e)))
        t0 = time.time()
        await pg.goto(URL + f'&dsf={dsf}'); await pg.evaluate('window.ready')
        print('mount s', round(time.time() - t0, 2), msgs[:5])
        print(await pg.evaluate('(()=>{const g=scene3d.renderer.getContext();const d=g.getExtension("WEBGL_debug_renderer_info");return d?g.getParameter(d.UNMASKED_RENDERER_WEBGL):"?"})()'))
        el = await pg.query_selector('#stage')
        for shot, ts in SAMPLES.items():
            for t in ts:
                await pg.evaluate(f'renderShot("{shot}",{t})')
                buf = await el.screenshot(type='png')
                Image.open(io.BytesIO(buf)).convert('RGB').resize((1920, 1080)).save(f'{out}/{shot}_{t:.1f}.jpg', quality=88)
        # timing (render only, in-page)
        ms = await pg.evaluate('(()=>{let a=performance.now();for(let i=0;i<20;i++)renderShot("waves",4+i/30);return (performance.now()-a)/20})()')
        print('render ms/frame (in-page)', round(ms, 1))
        # full frame incl screenshot
        a = time.time()
        for i in range(10):
            await pg.evaluate(f'renderShot("waves",{5+i/30})'); await el.screenshot(type='png')
        print('render+screenshot ms/frame', round((time.time() - a) * 100, 1))
        # determinism
        async def grab(shot, t):
            await pg.evaluate(f'renderShot("{shot}",{t})'); return np.asarray(Image.open(io.BytesIO(await el.screenshot(type='png'))))
        A = await grab('waves', 5.3); await grab('surge', 2.0); await grab('home', 3.0); await grab('waves', 9.0)
        B = await grab('waves', 5.3)
        print('determinism max diff', int(np.abs(A.astype(int) - B.astype(int)).max()))
        print('console', msgs[:10])
        await b.close()
asyncio.run(main())
