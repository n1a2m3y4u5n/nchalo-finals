# captions6.json -> [[t_in, t_out, text]] on the v6 timeline (uses the caption agent's absolute times)
# overrides: ① taste ML line, ② pick segment replaced with the "why 숨은 핫플" captions
import json, sys
B=60/108*4
caps=json.load(open(sys.argv[1],encoding='utf8'))
out=[]
for c in caps:
    if (c['seg'],c['scene'])==('step2','pick'): continue
    t=c['text']
    if t.startswith('*취향_예측'): t='직접 만든 *머신러닝 모델이\n고를 때마다 순위를 다시 계산해요'
    a,b=c['abs']; out.append([a,b,t])
PICK=[('왜 *숨은_핫플일까요?',2.0),('인기 골목만 가면\n자리가 모자라요',2.6),('*숨은_핫플은 자리가 남아\n더 싸게 갈 수 있어요',2.8),('그래서 둘을 섞어\n코스를 짜요',3.0)]
A,Z=12*B+0.2,17*B-0.15; k=(Z-A-0.12*3)/sum(d for _,d in PICK); t=A
for s,d in PICK: out.append([t,t+d*k,s]); t+=d*k+0.12
out.sort()
for i in range(len(out)-1): out[i][1]=min(out[i][1],out[i+1][0]-0.05)
bad=[(round(a,2),round(b-a,2)) for a,b,_ in out if b-a<1.5]
print(json.dumps([[round(a,3),round(b,3),s] for a,b,s in out],ensure_ascii=False))
if bad: sys.stderr.write('SHORT %s\n'%bad)
