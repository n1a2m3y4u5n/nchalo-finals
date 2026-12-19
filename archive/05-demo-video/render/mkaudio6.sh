S="C:/Users/korea/AppData/Local/Temp/claude/23d779a2dd8545b7/2b40f887-cd17-4f22-bbeb-7f44a8bc9b85/scratchpad"
python - <<PY
import json
B=60/108*4
c1,c2,c3,c4,c5,c6=5*B,12*B,17*B,22*B,28*B,33*B
ev={'tap':[c1+x for x in [2.15,3.65,5.15,6.77,7.4,9.4,13.0]]+[c2+x for x in [3.82,8.1,10.27]]+[c4+x for x in [2.5,6.62]]+[c6+x for x in [2.6,5.76]],
 'typing':[[c1+7.6,c1+8.9]],
 'whoosh':[round(k*B,3) for k in [2,3,5,12,17,22,28,33,38,41]],
 'pop':[1.3,1.42,2.45,2*B+0.4,2*B+1.0]+[c2+2.4+0.5+i*0.18+(0.5 if i>2 else 0) for i in range(6)]+[c1+2.1+i*0.1 for i in range(3)]+[c3+2.3+0.1+i*0.08 for i in range(4)]+[c5+5.3,c6+2.4,c4+10.7,c1+13.6],
 'roll':[[c2+3.8,c2+5.0],[c4+3.9,c4+5.0],[c5+4.2,c5+5.2],[c6+2.7,c6+3.7]],
 'print':[c4+8.0],'chime':[2.222,c3+2.3+0.6+3*1.2,41*B+1.4],
 'zip':[c3+2.3+0.6+i*1.2 for i in range(3)]+[c6+2.65]}
json.dump(ev,open(r'$S/ev6.json','w'))
PY
ADUR=100 CHB=5,12,17,22,28,33,38,41 LIGHT=38 python audio6.py $S/ev6.json ../v6-audio.wav
