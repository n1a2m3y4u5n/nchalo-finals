# determinism check: render same t in different orders, compare pixels
import sys,os,asyncio,pathlib,io
import numpy as np
from PIL import Image
from playwright.async_api import async_playwright
HERE=os.path.dirname(os.path.abspath(__file__))
async def main():
    name=sys.argv[1]
    async with async_playwright() as p:
        b=await p.chromium.launch(); pg=await b.new_page(viewport={'width':1920,'height':1080})
        await pg.goto(pathlib.Path(HERE,'demo.html').as_uri()+'?v='+name); await pg.wait_for_function('window.ready===true')
        el=await pg.query_selector('#stage'); tot=await pg.evaluate('window.total')
        ts=[tot*x for x in (0.5,0.1,0.9,0.3,0.7,0.5,0.0,1.0,0.1)]
        R={}
        for t in ts:
            await pg.evaluate(f'render({t})'); R.setdefault(round(t,3),[]).append(np.asarray(Image.open(io.BytesIO(await el.screenshot())).convert('RGB')).astype(int))
        worst=0
        for k,v in R.items():
            for o in v[1:]:
                worst=max(worst,int((np.abs(v[0]-o).sum(2)>40).sum()))
        print(name,'seek-order check: pixels differing noticeably (>40/765) =',worst,'(0 = identical; few-px AA jitter is Chromium raster noise)')
        await b.close()
asyncio.run(main())
