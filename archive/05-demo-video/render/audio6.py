# v6 audio: self-composed BGM (108 BPM, 36 bars = 80.0 s) + synthesized SFX, ducking, -16 LUFS master.
# Nothing downloaded; everything is numpy synthesis.  usage: python audio6.py events.json out.wav
import numpy as np, json, sys, wave
from scipy.signal import lfilter
from scipy.ndimage import minimum_filter1d
SR=48000; BPM=108; BEAT=60/BPM; BAR=4*BEAT; D=float(__import__('os').environ.get('ADUR','80'));NBAR=int(round(D/(4*60/108)));CHB=[int(x) for x in __import__('os').environ.get('CHB','5,10,15,20,25').split(',')];LIGHT=int(__import__('os').environ.get('LIGHT','30'));ENDB=NBAR-2; N=int(SR*D)
rng=np.random.default_rng(11)
L=np.zeros(N); R=np.zeros(N)
def put(buf,t,sig,g=1.0):
    i=int(round(t*SR));
    if i>=N or i+len(sig)<=0: return
    j0=max(0,-i); s=sig[j0:]; i=max(i,0); n=min(len(s),N-i); buf[i:i+n]+=g*s[:n]
def st(t,sig,g=1.0,pan=0.0):
    put(L,t,sig,g*(1-max(0,pan))); put(R,t,sig,g*(1+min(0,pan)))
tt=lambda d: np.arange(int(d*SR))/SR
def onepole(x,c):
    return lfilter([c],[1,-(1-c)],x)
def hp(x,c=0.2): return x-onepole(x,c)
mtof=lambda m: 440*2**((m-69)/12)
# ---------------- instruments ----------------
def kick(g=1.0):
    t=tt(0.45); f=45+80*np.exp(-t*28); ph=2*np.pi*np.cumsum(f)/SR
    return g*np.sin(ph)*np.exp(-t*7.5)*0.95+g*0.25*np.exp(-t*90)*rng.standard_normal(len(t))*0.2
def hat(op=False,g=1.0):
    t=tt(0.35 if op else 0.07); n=hp(rng.standard_normal(len(t)),0.6)
    return g*n*np.exp(-t*(9 if op else 60))*0.18
def crash(g=1.0):
    t=tt(2.2); return g*hp(rng.standard_normal(len(t)),0.45)*np.exp(-t*2.2)*0.16
def pluck(m,g=1.0,d=0.42):
    t=tt(d); f=mtof(m); env=np.exp(-t*9)*(1-np.exp(-t*600))
    x=np.sin(2*np.pi*f*t)+0.42*np.sin(4*np.pi*f*t)*np.exp(-t*14)+0.18*np.sin(6*np.pi*f*t)*np.exp(-t*22)
    return g*x*env*0.16
def pad(ms,dur,g=1.0,bright=0.08):
    t=tt(dur); x=np.zeros(len(t))
    for m in ms:
        for det in (-0.09,0.0,0.11):
            f=mtof(m+det); ph=(f*t+rng.random())%1.0; x+=2*ph-1
    x=onepole(x,bright); a=np.minimum(1,t/0.35)*np.minimum(1,(dur-t)/0.4).clip(0,1)
    return g*x*a*0.022
def sub(m,dur,g=1.0):
    t=tt(dur); return g*np.sin(2*np.pi*mtof(m)*t)*np.minimum(1,t/0.02)*np.minimum(1,(dur-t)/0.05).clip(0,1)*0.13
def riser(dur,g=1.0):
    t=tt(dur); n=rng.standard_normal(len(t)); c=0.01+0.35*(t/dur)**2
    y=np.zeros(len(t)); a=0.0
    for i in range(0,len(t),64):
        seg=n[i:i+64]; cc=c[i]; yy=lfilter([cc],[1,-(1-cc)],seg,zi=[a*(1-cc)])[0]; y[i:i+64]=yy; a=yy[-1]
    return g*hp(y,0.05)*(t/dur)**1.6*0.5
# chords: Cmaj7 - Am7 - Fmaj7 - G6sus (1 bar each)
CH=[[60,64,67,71],[57,60,64,67],[53,57,60,64],[55,59,62,64]]; ROOT=[36,33,29,31]
ARP=[0,2,1,3,2,1,3,2]
SECTION=lambda b: 'intro' if b<1 else ('end' if b>=ENDB else ('light' if b>=LIGHT else 'groove'))
pump=np.ones(N)
for b in range(NBAR):
    t0=b*BAR; sec=SECTION(b); ch=CH[b%4]; ro=ROOT[b%4]
    pd=pad(ch,BAR+0.3,g=(0.6 if sec=='intro' else 1.0),bright=(0.03 if sec=='intro' else 0.07))
    st(t0,pd,1.0,0.3); st(t0,pd[::-1][::-1]*0.9,1.0,-0.3)
    if sec in('groove','end'):
        st(t0,sub(ro,BAR-0.02),1.0)
    last_card_bar = b+1 in CHB
    for k in range(4):
        tb=t0+k*BEAT
        if sec=='groove' and not (last_card_bar and k==3):
            st(tb,kick()); i=int(tb*SR); w=int(0.22*SR); pump[i:i+w]=np.minimum(pump[i:i+w],0.55+0.45*np.linspace(0,1,min(w,N-i))**0.6)
        if sec=='end' and b==ENDB: st(tb,kick(0.7))
        if sec!='intro': st(tb+BEAT/2,hat(True,0.8 if sec=='groove' else 0.5),1.0,0.2)
        for h in range(4):
            if sec=='groove' or (sec=='intro' and t0+k*BEAT>=1.1):
                v=(0.35 if h%2 else 0.55)*(1 if sec=='groove' else 0.4+0.6*(tb-1.1)/1.1)
                st(tb+h*BEAT/4,hat(False,v),1.0,-0.25)
    if sec!='intro':
        for k in range(8):
            if sec=='light' and k%2: continue
            m=ch[ARP[k]]+12; st(t0+k*BEAT/2,pluck(m,0.85 if sec=='groove' else 0.6),1.0,0.35 if k%2 else -0.35)
    if last_card_bar: st(t0+3*BEAT,riser(BEAT,0.6))
    if b in [1]+CHB+[ENDB]: st(t0,crash(1.0 if b==1 else 0.7))
st(0.25,riser(1.97,1.0))
# final chord tail + fade
fin=pad([60,64,67,71,74],4.2,0.9,0.05); st(D-4.4,fin,1.0,0.2)
# sidechain pump on pads/hats bus approximation: apply to whole mix except kick is fine for a modern feel
L*=pump; R*=pump
fade=np.ones(N); nf=int(1.2*SR); fade[-nf:]=np.linspace(1,0,nf)**1.5; L*=fade; R*=fade
BGM=np.stack([L,R])
# ---------------- SFX ----------------
S=np.zeros(N)
def sput(t,sig,g=1.0):
    i=int(round(t*SR)); n=min(len(sig),N-i)
    if 0<=i<N: S[i:i+n]+=g*sig[:n]
def s_tap():
    t=tt(0.08); return (np.sin(2*np.pi*1500*t)*0.6+np.sin(2*np.pi*2900*t)*0.25)*np.exp(-t*70)*0.5
def s_key():
    t=tt(0.03); return hp(rng.standard_normal(len(t)),0.5)*np.exp(-t*220)*0.35+np.sin(2*np.pi*2400*t)*np.exp(-t*300)*0.12
def s_whoosh(d=0.42):
    n=int(d*SR); x=rng.standard_normal(n); y=np.zeros(n); a=0
    for i in range(n):
        c=0.02+0.25*np.sin(np.pi*i/n); a+=c*(x[i]-a); y[i]=a
    return y*np.sin(np.pi*np.arange(n)/n)**2*0.7
WH=s_whoosh()
def s_pop():
    t=tt(0.12); return np.sin(2*np.pi*(500+900*t/0.12)*t)*np.exp(-t*40)*0.4
def s_tick():
    t=tt(0.025); return np.sin(2*np.pi*3200*t)*np.exp(-t*260)*0.25
def s_print(d=0.9):
    out=np.zeros(int(d*SR)); k=0
    while k*0.028<d-0.03:
        sig=s_key()*0.7; i=int(k*0.028*SR); out[i:i+len(sig)]+=sig[:len(out)-i]; k+=1
    t=tt(d); out+=hp(rng.standard_normal(len(t)),0.3)*0.05*np.sin(np.pi*t/d)
    return out
def s_chime():
    t=tt(1.2); x=np.zeros(len(t))
    for f,dl in ((1318.5,0),(1661.2,0.09),(1975.5,0.18)):
        i=int(dl*SR); tt2=t[:len(t)-i]; x[i:]+=np.sin(2*np.pi*f*tt2)*np.exp(-tt2*4.5)*(1-np.exp(-tt2*400))
    return x*0.22
def s_zip(d=0.7):
    t=tt(d); f=180+900*(t/d)**1.5; ph=2*np.pi*np.cumsum(f)/SR; x=(2*((ph/(2*np.pi))%1)-1)
    return onepole(x,0.12)*np.sin(np.pi*t/d)**0.7*0.28
ev=json.load(open(sys.argv[1],encoding='utf8')) if len(sys.argv)>1 and sys.argv[1]!='-' else {}
duck=[]
for t in ev.get('tap',[]): sput(t,s_tap()); duck.append((t,0.25))
for a,b in ev.get('typing',[]):
    k=0
    while a+k*0.085<b: sput(a+k*0.085+0.02*np.sin(k*7.3),s_key()); k+=1
for t in ev.get('whoosh',[]): sput(t-0.21,WH)
for t in ev.get('pop',[]): sput(t,s_pop()); duck.append((t,0.2))
for a,b in ev.get('roll',[]):
    for k in range(12):
        u=k/11; sput(a+(b-a)*(1-(1-u)**2),s_tick())
for t in ev.get('tick',[]): sput(t,s_pop()*0.8); sput(t+0.09,s_tick()); duck.append((t,0.2))
for t in ev.get('print',[]): sput(t,s_print()); duck.append((t,0.9))
for t in ev.get('chime',[]): sput(t,s_chime()); duck.append((t,1.0))
for t in ev.get('zip',[]): sput(t,s_zip()); duck.append((t,0.7))
# duck BGM ~6 dB under key SFX
g=np.ones(N); G=10**(-6/20)
for t,d in duck:
    i0=int((t-0.03)*SR); i1=int((t+d)*SR); rel=int(0.25*SR)
    i0=max(0,i0)
    g[i0:i1]=np.minimum(g[i0:i1],G)
    r=np.linspace(G,1,rel); j=min(N,i1+rel); g[i1:j]=np.minimum(g[i1:j],r[:j-i1])
g=onepole(g,0.004)
# ---- VO (narration): lead; BGM ducked ~11 dB under speech (150 ms attack / 400 ms release), SFX -5 dB under speech
VOP=__import__('os').environ.get('VO','')
if VOP:
    import scipy.io.wavfile as wf, scipy.signal as ss
    vr,v=wf.read(VOP); v=v.astype(np.float64); v=v/(32768.0 if v.dtype!=np.float64 and np.abs(v).max()>2 else 1.0)
    if v.ndim>1: v=v.mean(axis=1)
    if vr!=SR: v=ss.resample_poly(v,SR,vr)
    VO=np.zeros(N); n=min(N,len(v)); VO[:n]=v[:n]
    env=np.sqrt(np.maximum(onepole(VO**2,1/(0.03*SR)),0)); act=(env>0.04*env.max()).astype(float); act=__import__('scipy.ndimage',fromlist=['x']).maximum_filter1d(act,int(0.35*SR))
    tgt=1-act*(1-10**(-11/20)); dg=np.empty(N); a=1.0; ca=1-np.exp(-1/(0.15*SR)); cr=1-np.exp(-1/(0.4*SR))
    for i in range(N):
        x=tgt[i]; a+= (x-a)*(ca if x<a else cr); dg[i]=a
    sfxg=1-act*(1-10**(-5/20)); sfxg=onepole(sfxg,1/(0.1*SR))
    vo=VO/ (np.abs(VO).max()+1e-9)*0.9
    mix=BGM*g*dg+np.stack([S*sfxg,S*sfxg])*1.0+np.stack([vo,vo])*float(__import__('os').environ.get('VOG','2.2'))
else:
    mix=BGM*g+np.stack([S,S])*1.0
# ---------------- master: BS.1770 integrated loudness -> -16 LUFS, peak limit -1 dBFS ----------------
def lufs(x):
    b1=[1.53512485958697,-2.69169618940638,1.19839281085285];a1=[1,-1.69065929318241,0.73248077421585]
    b2=[1.0,-2.0,1.0];a2=[1,-1.99004745483398,0.99007225036621]
    y=lfilter(b2,a2,lfilter(b1,a1,x,axis=1),axis=1)
    blk=int(0.4*SR);hop=int(0.1*SR);ms=[]
    for i in range(0,y.shape[1]-blk,hop): ms.append((y[:,i:i+blk]**2).mean(axis=1).sum())
    ms=np.array(ms);l=-0.691+10*np.log10(ms+1e-12);ms=ms[l>-70]
    rel=-0.691+10*np.log10(ms.mean())-10;l2=-0.691+10*np.log10(ms+1e-12);ms=ms[l2>rel]
    return -0.691+10*np.log10(ms.mean())
def limit(x,ceil=10**(-2.0/20)):
    from scipy.signal import resample_poly
    up=np.abs(resample_poly(x,4,1,axis=1));n=x.shape[1];pk=up[:,:n*4].reshape(x.shape[0],n,4).max(axis=2).max(axis=0)
    gg=np.minimum(1,ceil/np.maximum(pk,1e-9))
    la=int(0.005*SR);gg=minimum_filter1d(gg,2*la+1)
    out=np.empty_like(gg);a=1.0;rc=1-np.exp(-1/(0.08*SR))
    for i in range(len(gg)):
        a=gg[i] if gg[i]<a else a+(gg[i]-a)*rc; out[i]=a
    return x*out
for _ in range(3):
    l=lufs(mix); mix*=10**((-16-l)/20); mix=limit(mix)
from scipy.signal import resample_poly
tp=20*np.log10(np.abs(resample_poly(mix,4,1,axis=1)).max())
if tp>-1.8: mix*=10**((-1.8-tp)/20)
tp=20*np.log10(np.abs(resample_poly(mix,4,1,axis=1)).max())
l=lufs(mix); pk=tp
print(f'LUFS {l:.2f}  peak {pk:.2f} dBFS')
out=np.clip(mix,-1,1).T
with wave.open(sys.argv[2] if len(sys.argv)>2 else 'out.wav','wb') as w:
    w.setnchannels(2);w.setsampwidth(2);w.setframerate(SR);w.writeframes((out*32767).astype(np.int16).tobytes())
