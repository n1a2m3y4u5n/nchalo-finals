# deterministic synthesized sfx (no downloads): soft taps + airy whooshes
import numpy as np, wave, sys, json
SR=48000; D=80.0
taps=[14.05,45.95]; wh=[5.9,10.2,19.2,25.3,29.2,34.7,40.7,47.7,53.3,58.2,64.8,70.7,76.7]
rolls=[(1.6,3.6),(33.3,34.4),(38.0,39.1),(39.0,39.7),(44.5,45.5),(34.9,35.7),(70.9,71.7),(61.9,63.0)]
pops=[7.85,11.0,46.1,51.6,74.4,77.2]
out=np.zeros(int(SR*D))
rng=np.random.default_rng(3)
def add(t,sig):
    i=int(t*SR); out[i:i+len(sig)]+=sig[:len(out)-i]
tt=np.arange(int(0.08*SR))/SR
tap=(np.sin(2*np.pi*1500*tt)*0.6+np.sin(2*np.pi*2900*tt)*0.25)*np.exp(-tt*70)*0.35
n=int(0.42*SR); x=rng.standard_normal(n)
# simple one-pole lowpass with sweeping cutoff
y=np.zeros(n); a=0
for i in range(n):
    c=0.02+0.25*np.sin(np.pi*i/n); a+=c*(x[i]-a); y[i]=a
env=np.sin(np.pi*np.arange(n)/n)**2
whoosh=y*env*0.5
for t in taps: add(t,tap)
tt2=np.arange(int(0.025*SR))/SR;tick=np.sin(2*np.pi*3200*tt2)*np.exp(-tt2*260)*0.16
for a,b in rolls:
    for k in range(12):
        u=k/11; e=1-(1-u)**2; add(a+(b-a)*e,tick)
tt3=np.arange(int(0.12*SR))/SR;pop=np.sin(2*np.pi*(500+900*tt3/0.12)*tt3)*np.exp(-tt3*40)*0.25
for t in pops: add(t,pop)
for t in wh: add(t-0.18,whoosh)
out=np.clip(out,-1,1)
with wave.open(sys.argv[1],'wb') as w:
    w.setnchannels(1);w.setsampwidth(2);w.setframerate(SR);w.writeframes((out*32767).astype(np.int16).tobytes())
