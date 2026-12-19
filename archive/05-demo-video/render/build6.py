# v6 assembler: python build6.py <shots-file.js> <out.html> <DUR>
import sys, re
shots_js=open(sys.argv[1],encoding='utf8').read();
import os
cp=os.path.join('..','captions6.json')
if os.path.exists(cp) and 'window.CAPSUB=' not in shots_js:
    import subprocess; j=subprocess.run([sys.executable,'cap6.py',cp],capture_output=True,text=True,encoding='utf8',env={**os.environ,'PYTHONIOENCODING':'utf8'})
    shots_js='window.CAPSUB='+j.stdout.strip()+';\n'+shots_js; print('captions6.json in', j.stderr.strip())
OUT=sys.argv[2]; DUR=sys.argv[3]
c=open('lib4.html',encoding='utf8').read()
def C(a,b):
    global c
    assert a in c, a[:80]; c=c.replace(a,b)
# integer-pixel resting transforms, no idle drift/float on phones
C("set(x,y,sc=1,scroll=0,o=1){x+=-16*(SP-0.5);y+=5*Math.sin(GT*1.6);","set(x,y,sc=1,scroll=0,o=1){x=Math.round(x);y=Math.round(y);")
C("update(lt,t0,[x1,y1],[x2,y2]){","update(lt,t0,[x1,y1],[x2,y2]){x1=Math.round(x1);y1=Math.round(y1);x2=Math.round(x2);y2=Math.round(y2);")
C("d=el('div','rip',parent,{background:'#191F28'});","d=el('div','rip',parent,{background:'#1F5BFF'});")
C("dr=34*(1-0.25*Math.sin(Math.PI*q));","dr=50*(1-0.2*Math.sin(Math.PI*q));")
C("opacity:.16*(1-P(lt,t0+0.2,t0+0.45))","opacity:.8*(1-P(lt,t0+0.25,t0+0.55))")
# overlay marks crossfade around seams instead of being scaled/blurred
C(".big,.sub,.lbl{word-break:keep-all;overflow-wrap:normal}",".big,.sub,.lbl{word-break:keep-all;overflow-wrap:normal}\n.box,.band,svg.ovl,.lbl,.rip,.ring{filter:opacity(var(--of,1))}\n.shot{overflow:visible}")
# caption highlight + inline-block words (same as v4/v5)
C("const sp=el('span','',b);sp.textContent=t;words.push(sp)});",
  "const hl=t[0]==='*';if(hl)t=t.slice(1);t=t.replace(/_/g,' ');const sp=el('span','',b,{display:'inline-block'});if(hl){Object.assign(sp.style,{position:'relative',padding:'0 12px',margin:'0 -2px'});sp._bar=el('span','',sp,{position:'absolute',left:0,right:0,top:'8%',bottom:'4%',background:'#1F5BFF',borderRadius:'10px',transformOrigin:'0 50%',transform:'scaleX(0)'});el('span','',sp,{position:'relative'}).textContent=t;sp._w=el('span','',sp,{position:'absolute',left:'12px',top:0,color:'#fff'});sp._w.textContent=t}else sp.textContent=t;words.push(sp)});")
C("sp.style.filter=p<1?`blur(${(1-p)*8}px)`:'none';","sp.style.filter=p<1?`blur(${(1-p)*8}px)`:'none';if(sp._bar){const h=eio(P(lt,d+0.35,d+0.8));sp._bar.style.transform=`scaleX(${h})`;sp._w.style.clipPath=`inset(0 ${(1-h)*100}% 0 0)`}")
v=open('v4x.js',encoding='utf8').read(); vh=v[:v.index('// ---------- S0 opening')]
eas="const p4i=x=>x*x*x*x, p4o=x=>1-Math.pow(1-x,4), p3i=x=>x*x*x, expo=x=>x>=1?1:1-Math.pow(2,-10*x), p2i=x=>x*x, p2o=x=>1-(1-x)*(1-x);\n"
i=c.index('// S1 hook 0-7'); j=c.index('const TR=0.5;'); k=c.index('window.ready=')
tail=c[j:k]; a=tail.index('// progress motif'); b=tail.index('function tmapG'); tail=tail[:a]+tail[b:]
tail=tail.replace('const TR=0.5;','const TR=0.6;')
r=open('render6.js',encoding='utf8').read()
out=c[:i]+vh+'\n'+eas+'function tmapG(pts){return lt=>{if(lt<=pts[0][0])return pts[0][1];for(let i=1;i<pts.length;i++){if(lt<=pts[i][0]){const [a,b]=[pts[i-1],pts[i]];return lerp(a[1],b[1],(lt-a[0])/(b[0]-a[0]))}}return pts[pts.length-1][1]}}\n'+open('v6x.js',encoding='utf8').read()+'\n'+shots_js+f'\nconst DUR={DUR};'+tail.replace('function tmapG','function tmapG_old')+r+"\nwindow.renderAsync=async t=>{pending=[];render(t);await Promise.all(pending)};\n"+c[k:]
open(OUT,'w',encoding='utf8').write(out); print('ok',OUT)
