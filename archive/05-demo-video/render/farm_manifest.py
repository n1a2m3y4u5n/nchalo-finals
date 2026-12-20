# FARM-ONLY helper: print "relpath<TAB>size<TAB>mtime" for the render package (paths relative to deck/).
# Package = everything under video/render (cf, gen, three, anim2d, *.html, *.js, ...) + deck/assets,
# minus render-output dirs (any dir holding fNNNNN.jpg/png frames, or named out*/frames*/_*/tmp*),
# audio/video files and anything > 64 MB. No .env / key files are ever included.
import os,sys,re
deck=os.path.abspath(sys.argv[1]) if len(sys.argv)>1 else os.path.abspath(os.path.join(os.path.dirname(__file__),'..','..'))
SKIPD=re.compile(r'^(out|frames|_|tmp|\.|__pycache__)',re.I)
SKIPF=re.compile(r'(\.(mp4|mov|wav|mp3|m4a|zip|tar|log)$|^\.env|secret|\.key$)',re.I)
FRAME=re.compile(r'^f\d{5}\.(jpg|png)$')
out=[]
def walk(top):
    for dp,dn,fn in os.walk(top):
        dn[:]=[d for d in dn if not SKIPD.match(d)]
        if any(FRAME.match(f) for f in fn[:50]) or any(FRAME.match(f) for f in fn): dn[:]=[]; continue
        for f in fn:
            if SKIPF.search(f): continue
            p=os.path.join(dp,f); st=os.stat(p)
            if st.st_size>64<<20: continue
            out.append('%s\t%d\t%d'%(os.path.relpath(p,deck).replace(os.sep,'/'),st.st_size,int(st.st_mtime)))
walk(os.path.join(deck,'video','render')); walk(os.path.join(deck,'assets'))
sys.stdout.write('\n'.join(sorted(out))+'\n')
