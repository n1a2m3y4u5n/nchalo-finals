# QA export: 6-frame strips around every seam + a frame every 0.5 s.  python qa6.py FRAMEDIR OUTDIR seam1,seam2,...
import sys, os
from PIL import Image, ImageDraw
fd, od = sys.argv[1], sys.argv[2]; seams=[float(x) for x in sys.argv[3].split(',')] if len(sys.argv)>3 else []
os.makedirs(od, exist_ok=True)
def fr(t):
    f=max(0,min(len(os.listdir(fd))-1,int(round(t*30)))); p=os.path.join(fd,'f%05d.jpg'%f)
    return Image.open(p).convert('RGB') if os.path.exists(p) else None
def sheet(ts,cols,w,h,name):
    rows=(len(ts)+cols-1)//cols; sh=Image.new('RGB',(w*cols,h*rows),'white'); d=ImageDraw.Draw(sh)
    for i,t in enumerate(ts):
        im=fr(t)
        if im is None: continue
        sh.paste(im.resize((w,h)),((i%cols)*w,(i//cols)*h)); d.text(((i%cols)*w+6,(i//cols)*h+4),'%.2f'%t,fill=(255,0,0))
    sh.save(os.path.join(od,name),quality=90)
for k,s in enumerate(seams):
    sheet([s-0.1,s+0.1,s+0.2,s+0.3,s+0.45,s+0.7],6,480,270,'seam_%02d_%.2f.jpg'%(k,s))
ts=[i*0.5 for i in range(160)]
for k in range(4): sheet(ts[k*40:(k+1)*40],8,320,180,'every05_%d.jpg'%k)
print('ok',od)
