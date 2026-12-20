# v6 one-shot build: timeline (bars) -> comp6.html + events + audio.   python mk6.py [--noaudio]
import json, os, sys, subprocess
HERE=os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
B=60/108*4
SEGN=['intro','def','problem','s1','s2a','s2b','s3','s4a','s4b','home','end']
SEGB0={'intro':2,'def':1,'problem':2,'s1':7,'s2a':5,'s2b':5,'s3':6,'s4a':5,'s4b':5,'home':3,'end':4}
NAR=os.path.join('..',os.environ.get('NAR','narration6'))
TL=dict(SEGB0)
tlp=os.path.join(NAR,'timeline6.json')
if os.path.exists('tl6.json'): TL.update(json.load(open('tl6.json',encoding='utf8')))
elif os.path.exists(tlp):
    KM={'logo':'intro','definition':'def','problem':'problem','step1':'s1','step2a':'s2a','step2b':'s2b','step3':'s3','step4a':'s4a','step4b':'s4b','home':'home','end':'end'}
    for sg in json.load(open(tlp,encoding='utf8'))['segments']:
        if sg['seg'] in KM: TL[KM[sg['seg']]]=sg['bars']
SHIFT=0.0
if os.environ.get('INTRO1'): SHIFT=(TL['intro']-1)*B; TL['intro']=1
S={};acc=0
for k in SEGN: S[k]=(acc*B,(acc+TL[k])*B,acc); acc+=TL[k]
TOTAL=acc*B
W={k:(SEGB0[k]*B)/(S[k][1]-S[k][0]) for k in SEGN}   # warp: nominal lt per real second
g=lambda k,lt: S[k][0]+lt/W[k]
# subtitles
subs=None
np_=os.path.join(NAR,'narration6.json')
if os.path.exists(np_) and os.path.exists('nar6.py'):
    subs=json.loads(subprocess.run([sys.executable,'nar6.py',np_],capture_output=True,text=True,encoding='utf8',env={**os.environ,'PYTHONIOENCODING':'utf8'}).stdout)
if subs is None:
    subs=json.loads(subprocess.run([sys.executable,'cap6.py',os.path.join('..','captions6.json')],capture_output=True,text=True,encoding='utf8',env={**os.environ,'PYTHONIOENCODING':'utf8'}).stdout)
subs=[[x-SHIFT,y-SHIFT,z] for x,y,z in subs]
pre='window.TL6='+json.dumps(TL)+';\nwindow.CAPSUB='+json.dumps(subs,ensure_ascii=False)+';\n'
src=''.join(open(f,encoding='utf8').read()+'\n' for f in ['v6three.js','v6c.js','v6vis.js','v6ill.js','v6steps.js','shots6main.js'])
open('shots6all.js','w',encoding='utf8').write(pre+src)
print(subprocess.run([sys.executable,'build6.py','shots6all.js','comp6.html','%.3f'%TOTAL],capture_output=True,text=True).stdout.strip(),'TOTAL %.3f s, %d bars'%(TOTAL,acc))
h=open('comp6.html',encoding='utf8').read()
R0="window.ready=Promise.all([...document.images].map(i=>i.decode().catch(()=>console.log('fail',i.src)))).then(()=>document.fonts.ready);"
assert R0 in h
h=h.replace(R0,R0+"window.ready=window.ready.then(()=>window.S3DP||null);")
h=h.replace('<script>','<script src="three/vendor/three.iife.min.js"></script><script src="three/scene3d.js"></script><script src="anim2d/vendor/anime.umd.min.js"></script><script src="anim2d/lib.js"></script><script src="anim2d/hidden.js"></script><script src="anim2d/ticket.js"></script><script src="anim2d/taste.js"></script><script src="anim2d/transport.js"></script><script src="anim2d/kickboard.js"></script><script>',1)
open('comp6.html','w',encoding='utf8').write(h)
if '--noaudio' in sys.argv: sys.exit()
ev={'tap':[g('s1',x) for x in [2.15,3.65,5.15,6.77,7.4,9.4,13.0]]+[g('s2a',x) for x in [3.82,8.1,10.27]]+[g('s2b',x) for x in [8.08,10.5]]+[g('s3',x) for x in [2.5,6.62]],
 'typing':[[g('s1',7.6),g('s1',8.9)]],
 'whoosh':[S[k][0] for k in SEGN[1:]],
 'pop':[1.3,1.42,2.45,S['def'][0]+0.4,S['def'][0]+1.0]+[g('s1',2.1+i*0.1) for i in range(3)]+[g('s2a',x) for x in [0.6,0.72,4.9,5.05,5.2]]+[g('s2b',2.4+i*0.08) for i in range(4)]+[g('s3',2.4+i) for i in range(4)]+[g('s4a',6.6),g('s4b',4.2),g('s3',11.1),g('s1',13.6)],
 'roll':[[g('s2a',7.6),g('s2a',8.8)],[g('s3',6.4),g('s3',7.4)],[g('s4a',6.3),g('s4a',7.3)],[g('s4b',4.5),g('s4b',5.5)]],
 'tick':[S['s4a'][0]+w/1.55 for w in [0.3,2.6,4.9]],'print':[g('s3',7.1)],'chime':[2.222,g('s2b',2.3+0.6+3*1.2),S['end'][0]+1.4],
 'zip':[g('s2b',2.9+i*1.2) for i in range(3)]}
json.dump(ev,open('ev6.json','w'))
env={**os.environ,'ADUR':'%.4f'%TOTAL,'CHB':','.join(str(S[k][2]) for k in ['problem','s1','s2a','s2b','s3','s4a','s4b','home','end']),'LIGHT':str(S['end'][2])}
vo=os.path.join(NAR,'narration6_full.wav')
if os.path.exists(vo):
    if SHIFT>0:
        import wave
        w=wave.open(vo,'rb');p=w.getparams();w.readframes(int(round(SHIFT*p.framerate)));rest=w.readframes(p.nframes);w.close()
        o=wave.open('vo_shift.wav','wb');o.setparams(p);o.writeframes(rest);o.close();vo='vo_shift.wav'
    env['VO']=os.path.abspath(vo)
r=subprocess.run([sys.executable,'audio6.py','ev6.json',os.path.join('..','v6-audio.wav')],capture_output=True,text=True,env=env)
print(r.stdout.strip()[-200:], r.stderr.strip()[-400:], 'VO' if 'VO' in env else 'no VO')
