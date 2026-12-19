import re
s=open('shots4.js',encoding='utf8').read()
def cut(a,b):
    global s
    i=s.index(a); j=s.index(b); s=s[:i]+s[j:]
cut('// S1 hook','// S2 AI chat')
cut('// S7 QR','// S8 day-of')
cut('// S9 partner','// S10 organizer')
cut('// S10 organizer','window.renderAsync')
def R(a,b):
    global s
    assert a in s, a[:80]; s=s.replace(a,b)
for a,b in [('7,16','10,19'),('16,23','19,25'),('23,29','29,34.5'),('29,36','34.5,40.5'),('36,44','40.5,47.5'),('49,55','53,58')]:
    R(f'Shot({a},',f'Shot({b},')
R("'말 한마디로 오늘 밤 코스'","'말 한마디로 오늘 밤 *코스'")
R("'핫플과 숨은 핫플을 | 섞은 코스'","'핫플과 *숨은_핫플을 | 섞은 코스'")
R("'동선은 지도 한 장으로'","'동선은 *지도 한 장으로'")
R("'숨은 핫플 금액권 | 25% 할인'","'숨은 핫플 금액권 | *25%_할인'")
R("'할인과 교통비를 한 번에'","'할인과 교통비를 *한_번에'")
R("'막차까지 남은 시간도 실시간'","'막차까지 남은 시간도 *실시간'")
# S2 mascot peek (thinking)
R("const lco=Callout(R);\n  const lens","const M=Mascot(R,150,ph.root);\n  const lco=Callout(R);\n  const lens")
R("    s.cam=CAM(lt,[[7.0,9.5,700,650,1.06]]);","    s.cam=CAM(lt,[[7.0,9.5,700,650,1.06]]);\n    {const o=eo5(P(lt,0.5,1.0))*(1-eio(P(lt,2.7,3.1)));const mx=1290-150*o;M.set(mx,780,'thinking',{rot:-8*o,op:1,show:o>0.01});M.bub.show('오늘 밤 어디 갈까?',lt,1.0,2.6,mx-30,640,'l')}")
# S4 pins
PIN='<svg width="96" height="120" viewBox="0 0 96 120"><path d="M48 116C48 116 8 72 8 46a40 40 0 0 1 80 0c0 26-40 70-40 70z" fill="#1F5BFF" stroke="#fff" stroke-width="6"/><circle cx="48" cy="46" r="15" fill="#fff"/></svg>'
R("const r0=Ring(ph.ov),r2=Ring(ph.ov),r3=Ring(ph.ov);","const r0=Ring(ph.ov),r2=Ring(ph.ov),r3=Ring(ph.ov);\n  const pins=[[233,262,0.6],[122,326,1.1],[255,190,1.9]].map(([x,y,t])=>{const d=el('div','',ph.ov,{position:'absolute',left:(x*K-48)+'px',top:(y*K-118)+'px',width:'96px',height:'120px',transformOrigin:'50% 100%',opacity:0,zIndex:5});d.innerHTML='"+PIN+"';return {d,t}});")
R("r0.update(lt,0.95,233*K,262*K,30,110);r2.update(lt,1.0+2.0*0.22,122*K,326*K,30,110);r3.update(lt,1.0+2.0*0.62,255*K,190*K,30,110);",
  "r0.update(lt,0.95,233*K,262*K,30,110);r2.update(lt,1.45,122*K,326*K,30,110);r3.update(lt,2.25,255*K,190*K,30,110);\n    pins.forEach(({d,t})=>{const u=P(lt,t,t+0.35),v=P(lt,t+0.35,t+0.62);const sv=Math.sin(Math.PI*v);d.style.transform=`translateY(${-300*(1-u*u)}px) scale(${1+0.16*sv},${1-0.2*sv})`;d.style.opacity=lt>t?(1-P(lt,3.5,3.8)):0});")
R("num.set(fmt(lerp(17550,14250,eio(P(lt,4.4,5.4))))+'원');num.sweep(lt,5.45);","num.roll(17550,14250,P(lt,4.3,5.4),'원');num.sweep(lt,5.45);")
# S5 rolls
R("n2.set(fmt(lerp(15000,11200,eio(P(lt,3.5,4.6))))+'원');","n2.roll(15000,11200,P(lt,3.5,4.6),'원');rollStr(pc,'0','25',P(lt,4.5,5.2),{suf:'%'});")
R("pc.style.opacity=q;pc.style.display='inline-block';","pc.style.opacity=Math.min(1,q*2);pc.style.display='inline-flex';")
# S6 price moment + mascot tap
R("""tot.innerHTML='<span style="font-size:40px;font-weight:700">1인 결제</span><span class="n" style="font-size:96px;font-weight:700;letter-spacing:-0.02em"></span>';const tn=Num(tot.querySelector('.n'));""",
  """tot.innerHTML='<span style="font-size:40px;font-weight:700">1인 결제</span><span style="text-align:right"><span class="old" style="position:relative;display:inline-block;font-size:40px;color:#8B95A1;font-weight:600">17,550원<span class="st" style="position:absolute;left:-4px;right:-4px;top:50%;height:5px;background:#1F5BFF;transform-origin:0 50%;transform:scaleX(0)"></span></span><br><span class="n" style="font-size:96px;font-weight:700;letter-spacing:-0.02em"></span></span>';const tn=Num(tot.querySelector('.n'));const st=tot.querySelector('.st');
  const sv=el('div','',R,{position:'absolute',left:'1340px',top:'940px',fontSize:'40px',fontWeight:700,padding:'6px 18px'});sv.innerHTML='<span class="bg" style="position:absolute;inset:0;background:#1F5BFF;border-radius:10px;transform-origin:0 50%;transform:scaleX(0)"></span><span style="position:relative">3,300원 아껴요</span><span class="b" style="position:absolute;left:18px;top:6px;color:#fff">3,300원 아껴요</span>';const svb=sv.querySelector('.bg'),svw=sv.querySelector('.b');
  const M=Mascot(R,130);""")
R("tn.set(fmt(lerp(17550,14250,eio(P(lt,3.8,4.9))))+'원');tn.sweep(lt,4.95);",
  "st.style.transform=`scaleX(${eio(P(lt,3.8,4.15))})`;tn.roll(17550,14250,P(lt,4.0,5.0),'원');{const h=eio(P(lt,5.0,5.45));sv.style.opacity=lt>5.0?1:0;svb.style.transform=`scaleX(${h})`;svw.style.clipPath=`inset(0 ${(1-h)*100}% 0 0)`}\n    {s.tap=ph.pt(765,2400);const [bx_,by_]=s.tap;const hh=hop(lt,5.0,0.45,160);const u=eio(hh.u);const mx=lerp(bx_+260,bx_+30,u),my=lerp(1090,by_+40,u)+hh.dy;M.set(mx,my,'discount',{sq:hh.sq,op:eo(P(lt,4.7,4.9)),show:lt>4.7,rot:lerp(10,0,u)});M.bub.show('한 번에 결제',lt,5.6,6.8,mx+40,my-130,'r')}")
# ---- v5: no 금액권 ----
R("'숨은 핫플 금액권 | *25%_할인'","'숨은 핫플 | *25%_할인'")
R('금액권 <span style="text-decoration:line-through">15,000원</span>','숨은 핫플 할인 <span style="text-decoration:line-through">15,000원</span>')
R("const b1=Box(ph.ov,340,1820,800,90),b2=Box(ph.ov,330,2080,820,170);",
  "el('div','',ph.ov,{position:'absolute',left:'355px',top:'1758px',width:'600px',height:'96px',background:'#fff'});const b1=Box(ph.ov,300,1440,880,170),b2=Box(ph.ov,330,1850,820,95);")
R("c1.update(lt,1.4,ph.pt(1140,1865),[1340,340])","c1.update(lt,1.4,ph.pt(1180,1525),[1340,340])")
R("c2.update(lt,3.1,ph.pt(1150,2165),[1340,700])","c2.update(lt,3.1,ph.pt(1150,1897),[1340,700])")
R("setSrc(im,fD(tmap([[0,4.4],[0.9,5.3]])(lt)));","setSrc(im,fD(5.3));")
R("'금액권 · 교통비 · 이용료를 한 장으로 결제합니다'","'가게 · 교통비 · 이용료를 한 장으로 결제합니다'")
R("['전원식당 금액권',","['전원식당 (숨은 핫플)',")
assert '금액권' not in s.replace("'금액권",""), [l for l in s.split('\n') if '금액권' in l]
s=s.replace("const DUR=80;","").replace("window.renderAsync=async t=>{pending=[];render(t);await Promise.all(pending)};","")
v=open('v4x.js',encoding='utf8').read()
c=open('lib4.html',encoding='utf8').read()
def C(a,b):
    global c
    assert a in c, a[:80]; c=c.replace(a,b)
C("const sp=el('span','',b);sp.textContent=t;words.push(sp)});",
  "const hl=t[0]==='*';if(hl)t=t.slice(1);t=t.replace(/_/g,' ');const sp=el('span','',b,{display:'inline-block'});if(hl){Object.assign(sp.style,{position:'relative',padding:'0 12px',margin:'0 -2px'});sp._bar=el('span','',sp,{position:'absolute',left:0,right:0,top:'8%',bottom:'4%',background:'#1F5BFF',borderRadius:'10px',transformOrigin:'0 50%',transform:'scaleX(0)'});el('span','',sp,{position:'relative'}).textContent=t;sp._w=el('span','',sp,{position:'absolute',left:'12px',top:0,color:'#fff'});sp._w.textContent=t}else sp.textContent=t;words.push(sp)});")
C("sp.style.filter=p<1?`blur(${(1-p)*8}px)`:'none';","sp.style.filter=p<1?`blur(${(1-p)*8}px)`:'none';if(sp._bar){const h=eio(P(lt,d+0.35,d+0.8));sp._bar.style.transform=`scaleX(${h})`;sp._w.style.clipPath=`inset(0 ${(1-h)*100}% 0 0)`}")
C("const fm=tmapG([[0,0],[6.5,0],[16,0.18],[23,0.333],[36,0.5],[44,0.666],[55,0.85],[63,1]]);","const fm=tmapG([[0,0],[9.5,0],[25,0.18],[29.5,0.333],[40.5,0.666],[64.5,0.85],[72,1]]);")
newr=open('render4.js',encoding='utf8').read()
i=c.index('// S1 hook 0-7'); j=c.index('const TR=0.5;'); k=c.index('window.ready=')
tail=c[j:k]
vi=v.index('// ---------- S0 opening');out=c[:i]+v[:vi]+'\n'+s+'\n'+v[vi:]+'\nconst DUR=80;'+tail+newr+"\nwindow.renderAsync=async t=>{pending=[];render(t);await Promise.all(pending)};\n"+c[k:]
out=out.replace('const TR=0.5;','const TR=0.6;').replace('.shot{position:absolute;inset:0;display:none;background:var(--paper)}','.shot{position:absolute;inset:0;display:none;background:var(--paper);overflow:hidden}')
assert 'overflow:hidden}' in out and 'const TR=0.6;' in out
import os
open(os.environ.get('OUT','comp4.html'),'w',encoding='utf8').write(out)
print('ok')
