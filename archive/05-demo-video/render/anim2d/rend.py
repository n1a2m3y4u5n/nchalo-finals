# usage: python rend.py <name> [fps=30] [frames-list e.g. 0.5,1,2 -> png stills]
import sys,os,asyncio,pathlib,subprocess
from playwright.async_api import async_playwright
HERE=os.path.dirname(os.path.abspath(__file__))
FF=subprocess.check_output([sys.executable,'-c','import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())']).decode().strip()
async def main():
    name=sys.argv[1]; fps=30
    stills=sys.argv[2].split(',') if len(sys.argv)>2 else None
    url=pathlib.Path(HERE,'demo.html').as_uri()+'?v='+name
    out=os.path.join(HERE,'previews'); os.makedirs(out,exist_ok=True)
    async with async_playwright() as p:
        b=await p.chromium.launch(); pg=await b.new_page(viewport={'width':1920,'height':1080})
        pg.on('console',lambda m:print('console:',m.text)); pg.on('pageerror',lambda e:print('ERR',e))
        await pg.goto(url); await pg.wait_for_function('window.ready===true')
        total=await pg.evaluate('window.total'); print(name,'duration',total)
        el=await pg.query_selector('#stage')
        if stills:
            for s in stills:
                await pg.evaluate(f'render({s})'); await el.screenshot(path=os.path.join(out,f'_{name}_{float(s):05.2f}.png'))
            await b.close(); return
        fd=os.path.join(out,'_fr_'+name); os.makedirs(fd,exist_ok=True)
        n=int(round(total*fps))+1
        for f in range(n):
            await pg.evaluate(f'render({f/fps})'); await el.screenshot(path=os.path.join(fd,f'f{f:05d}.png'))
        await b.close()
    mp4=os.path.join(out,name+'.mp4')
    subprocess.check_call([FF,'-y','-loglevel','error','-framerate',str(fps),'-i',os.path.join(fd,'f%05d.png'),'-c:v','libx264','-pix_fmt','yuv420p','-crf','18',mp4])
    import shutil; shutil.rmtree(fd); print('wrote',mp4)
asyncio.run(main())
