import sys, os, asyncio, pathlib, io
import numpy as np
from PIL import Image
from playwright.async_api import async_playwright
HERE=os.path.dirname(os.path.abspath(__file__))
URL=pathlib.Path(HERE,os.environ.get('COMP','comp2.html')).as_uri()+'?capture'
FPS=30
async def worker(frames,out,fmt):
    async with async_playwright() as p:
        b=await p.chromium.launch()
        pg=await b.new_page(viewport={'width':1920,'height':1080},device_scale_factor=int(os.environ.get('DSF','1')))
        await pg.goto(URL); await pg.evaluate('window.ready')
        SUB=int(os.environ.get('SUB','1'))
        for f in frames:
            acc=None
            for k in range(SUB):
                t=max(0.0,f/FPS+(((k+0.5)/SUB-0.5)*0.5/FPS if SUB>1 else 0))
                await pg.evaluate(f'(window.renderAsync||(async t=>render(t)))({t})')
                await pg.evaluate('new Promise(r=>requestAnimationFrame(()=>r()))')
                el=await pg.query_selector('#stage')
                DSF=int(os.environ.get('DSF','1'))
                if SUB==1 and DSF==1:
                    await el.screenshot(path=os.path.join(out,f'f{f:05d}.{fmt}'),type='jpeg' if fmt=='jpg' else 'png',**({'quality':95} if fmt=='jpg' else {}))
                else:
                    buf=await el.screenshot(type='png')
                    im=Image.open(io.BytesIO(buf)).convert('RGB')
                    if im.size!=(1920,1080): im=im.resize((1920,1080),Image.LANCZOS)
                    a=np.asarray(im,dtype=np.float32)
                    acc=a if acc is None else acc+a
            if acc is not None:
                Image.fromarray(np.clip(acc/SUB+0.5,0,255).astype(np.uint8)).save(os.path.join(out,f'f{f:05d}.{fmt}'),quality=95)
        await b.close()
async def main():
    out=sys.argv[1]; os.makedirs(out,exist_ok=True)
    if sys.argv[2]=='list': frames=[int(x) for x in sys.argv[3].split(',')]; W=1
    else: a,b=int(sys.argv[2]),int(sys.argv[3]); frames=list(range(a,b)); W=int(sys.argv[4]) if len(sys.argv)>4 else 4
    fmt='png' if sys.argv[2]=='list' else 'jpg'
    chunks=[frames[i::W] for i in range(W)]
    await asyncio.gather(*[worker(c,out,fmt) for c in chunks if c])
asyncio.run(main())
