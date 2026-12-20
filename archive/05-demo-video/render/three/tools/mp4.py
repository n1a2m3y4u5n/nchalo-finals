# Usage: python mp4.py SHOT OUT.mp4 [dsf] [sub]  -> renders shot via demo.html at 30fps 1080p
import sys, asyncio, pathlib, io, subprocess, time
import numpy as np
from PIL import Image
from playwright.async_api import async_playwright
import imageio_ffmpeg
HERE = pathlib.Path(__file__).resolve().parent.parent
async def main():
    shot, out = sys.argv[1], sys.argv[2]
    dsf = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    SUB = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    url = (HERE / 'demo.html').as_uri() + f'?capture&shot={shot}&dsf={dsf}'
    ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', '30', '-i', '-',
                           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '16', '-preset', 'medium', out], stdin=subprocess.PIPE)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=dsf)
        await pg.goto(url); await pg.evaluate('window.ready')
        dur = await pg.evaluate(f'scene3d.shots["{shot}"].duration')
        el = await pg.query_selector('#stage')
        n = int(round(dur * 30)); t0 = time.time()
        for f in range(n):
            acc = None
            for k in range(SUB):
                t = max(0.0, f / 30 + (((k + 0.5) / SUB - 0.5) * 0.5 / 30 if SUB > 1 else 0))
                await pg.evaluate(f'render({t})')
                im = Image.open(io.BytesIO(await el.screenshot(type='png'))).convert('RGB')
                if im.size != (1920, 1080): im = im.resize((1920, 1080), Image.LANCZOS)
                a = np.asarray(im, dtype=np.float32); acc = a if acc is None else acc + a
            ff.stdin.write(np.clip(acc / SUB + 0.5, 0, 255).astype(np.uint8).tobytes())
        print(shot, n, 'frames', round((time.time() - t0) / n * 1000), 'ms/frame (sub=%d)' % SUB)
        await b.close()
    ff.stdin.close(); ff.wait()
asyncio.run(main())
