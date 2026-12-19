import json,sys
N=json.load(open(sys.argv[1],encoding='utf8'));out=[]
for n in N:
    off=n['abs_speech'][0]-n['speech'][0]
    for s in n['subs']: out.append([round(off+s['t0'],3),round(off+s['t1']+0.15,3),s['text']])
out.sort()
for i in range(len(out)-1):
    if out[i][1]>out[i+1][0]-0.04: out[i][1]=out[i+1][0]-0.04
sys.stdout.write(json.dumps(out,ensure_ascii=False))
