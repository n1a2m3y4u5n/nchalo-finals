// ===== v6 chapter data visuals (left region x 96..1220, y 300..980). Each: (R,a,o) -> {update(lt)} ; a = entry time =====
const NSV='http://www.w3.org/2000/svg';
function svgIn(R){const sv=document.createElementNS(NSV,'svg');sv.setAttribute('width','1920');sv.setAttribute('height','1080');Object.assign(sv.style,{position:'absolute',left:0,top:0,overflow:'visible'});R.appendChild(sv);return sv}
function mkS(sv,t,a){const e=document.createElementNS(NSV,t);Object.entries(a).forEach(([k,v])=>e.setAttribute(k,v));sv.appendChild(e);return e}
function txt(R,x,y,s,size,css={}){const d=el('div','',R,{position:'absolute',left:x+'px',top:y+'px',fontSize:size+'px',whiteSpace:'nowrap',fontWeight:600,color:'#191F28',...css});d.innerHTML=s;return d}
function rise(d,lt,a,dy=30){const q=expo(P(lt,a,a+0.6));d.style.opacity=q;d.style.transform=`translateY(${Math.round((1-q)*dy)}px)`;return q}
// 1 취향: liked tags light up, three course rows re-rank by score bars
function VisTaste(R,a,o={}){const tags=o.tags||['조용한','대화하기 좋은','가볍게 한두 잔'];
  const rows=o.rows||['막차 여유 있게 짧게','붐비는 곳 피해서 한잔','둘이서 조용한 술집'];
  // score per row after k tags lit (k=0..3); last row climbs to the top
  const S=o.S||[[0.62,0.55,0.48],[0.58,0.60,0.66],[0.55,0.63,0.80],[0.52,0.64,0.93]];
  const tl=txt(R,96,452,'취향 모델 점수 (예시)',30,{color:'#4E5968',fontWeight:600});
  const T=tags.map((g,i)=>{const d=txt(R,96,366,'',44,{fontWeight:700,padding:'6px 18px',borderRadius:'12px',color:'#8B95A1',border:'3px solid #D1D6DB',background:'#fff'});d.textContent=g;return d});
  let x=96;const tw=tags.map(g=>g.length*44+60);T.forEach((d,i)=>{d.style.left=x+'px';x+=tw[i]+20});
  const R0=500,RH=120;
  const Rw=rows.map((r,i)=>{const w=el('div','',R,{position:'absolute',left:'96px',top:'0px',width:'960px',height:'112px',background:'#fff',borderRadius:'24px',border:'3px solid #E5E8EB',boxSizing:'border-box'});
    const n=txt(w,96,16,'',42,{fontWeight:800});n.textContent=r;const rk=txt(w,34,16,String(i+1),42,{fontWeight:800,color:'#8B95A1'});
    const tr=el('div','',w,{position:'absolute',left:'96px',top:'80px',width:'760px',height:'12px',borderRadius:'6px',background:'#E5E8EB'});
    const fb=el('div','',tr,{position:'absolute',left:0,top:0,height:'12px',borderRadius:'6px',background:'#1F5BFF',width:'0px'});return {w,n,rk,fb,y:R0+i*RH}});
  const tlit=o.tlit||[a+0.9,a+2.0,a+3.1];
  const FM='P(선택) = σ(β + (w+φ)·z)  ·  베이지안 갱신 + 다양성 보정';const fm=txt(R,96,R0+3*RH+8,'',30,{fontFamily:'"Consolas","D2Coding",monospace',fontWeight:600,color:'#4E5968'});
  return {update(lt){rise(tl,lt,a-0.1);T.forEach((d,i)=>{rise(d,lt,a+i*0.08);const on=lt>=tlit[i];d.style.background=on?'#1F5BFF':'#fff';d.style.color=on?'#fff':'#8B95A1';d.style.borderColor=on?'#1F5BFF':'#D1D6DB';
      const pp=P(lt,tlit[i],tlit[i]+0.3);d.style.transform+=` scale(${1+0.08*Math.sin(Math.PI*pp)})`});
    let k=0;tlit.forEach(t=>{if(lt>=t)k++});const kf=k+ (k<3?0:0);const mix=k>0?eio(P(lt,tlit[k-1],tlit[k-1]+0.6)):1;
    const sc=S[0].map((_,i)=>k===0?S[0][i]:lerp(S[k-1][i],S[k][i],mix));
    const rank=sc.map((v,i)=>i).sort((p,q)=>sc[q]-sc[p]);const prevRank=(k===0?S[0]:S[k-1]).map((v,i)=>i).sort((p,q)=>(k===0?S[0]:S[k-1])[q]-(k===0?S[0]:S[k-1])[p]);
    Rw.forEach((r,i)=>{const q=expo(P(lt,a+0.15+i*0.1,a+0.85+i*0.1));const ny=R0+rank.indexOf(i)*RH,py=R0+prevRank.indexOf(i)*RH;const ry=k===0?ny:lerp(py,ny,eio(P(lt,tlit[k-1]+0.2,tlit[k-1]+0.8)));
      r.w.style.opacity=q;r.w.style.transform=`translate(${Math.round((1-q)*-60)}px,${Math.round(ry)}px)`;r.fb.style.width=Math.round(760*sc[i]*expo(P(lt,a+0.4,a+1.2)))+'px';
      const top=rank.indexOf(i)===0&&k>0;r.w.style.borderColor=top?'#1F5BFF':'#E5E8EB';r.rk.textContent=String(rank.indexOf(i)+1);r.rk.style.color=top?'#1F5BFF':'#8B95A1'});
    const fa=tlit[0]+0.2;const n=Math.round(FM.length*P(lt,fa,fa+1.6));fm.textContent=FM.slice(0,n)+(lt>fa&&lt<fa+2.2&&Math.floor(lt*4)%2?'▍':'');fm.style.opacity=lt>fa?1:0}}}
// 2 숨은 상권: alley map with pins, 17% -> 80% roll
function VisHidden(R,a,o={}){const sv=svgIn(R);const MX=96,MY=330,MW=600,MH=620;
  const card=mkS(sv,'rect',{x:MX,y:MY,width:MW,height:MH,rx:28,fill:'#fff',stroke:'#E5E8EB','stroke-width':3});
  const roads=[[0,0.28,1,0.22,26],[0.18,0,0.30,1,22],[0,0.72,1,0.80,18],[0.70,0,0.62,1,18]];const alleys=[];
  for(let i=0;i<9;i++){const h=hashR(i*7+1),v=hashR(i*5+3);alleys.push(i%2?[0.05+0.9*h,0.35+0.3*v,0.05+0.9*h+0.18,0.35+0.3*v+0.08]:[0.38+0.2*h,0.05+0.9*v,0.45+0.2*h,0.05+0.9*v+0.16])}
  const L=[];const ln=(x1,y1,x2,y2,w,c)=>{const e=mkS(sv,'line',{x1:MX+x1*MW,y1:MY+y1*MH,x2:MX+x2*MW,y2:MY+y2*MH,stroke:c,'stroke-width':w,'stroke-linecap':'round'});L.push(e);return e};
  roads.forEach(r=>ln(r[0],r[1],r[2],r[3],r[4],'#E5E8EB'));alleys.forEach(r=>ln(...r,9,'#EEF0F3'));
  const hot=[[0.22,0.26],[0.33,0.30],[0.27,0.18]],hid=[[0.52,0.48],[0.80,0.60],[0.47,0.78]];
  const pins=[...hot.map(p=>({p,blue:0})),...hid.map(p=>({p,blue:1}))].map((q,i)=>{const cx=MX+q.p[0]*MW,cy=MY+q.p[1]*MH;
    const ring=mkS(sv,'circle',{cx,cy,r:0,fill:'none',stroke:'#1F5BFF','stroke-width':4,opacity:0});const dot=mkS(sv,'circle',{cx,cy,r:0,fill:q.blue?'#1F5BFF':'#191F28',stroke:'#fff','stroke-width':6});return {...q,ring,dot,cx,cy,t:a+0.5+i*0.18+(q.blue?0.5:0)}});
  // route through hot -> hidden
  const path=mkS(sv,'path',{d:'M'+[...hot.slice(0,2),...hid].map(p=>`${MX+p[0]*MW} ${MY+p[1]*MH}`).join(' L'),fill:'none',stroke:'#1F5BFF','stroke-width':8,'stroke-linejoin':'round','stroke-linecap':'round',opacity:.9});
  const pl=path.getTotalLength();path.setAttribute('stroke-dasharray',pl+' '+pl);
  const lg=txt(R,MX+30,MY+MH-70,'<span style="display:inline-block;width:20px;height:20px;border-radius:10px;background:#191F28;margin-right:10px"></span>핫플<span style="display:inline-block;width:20px;height:20px;border-radius:10px;background:#1F5BFF;margin:0 10px 0 36px"></span>숨은 핫플',30,{fontWeight:600,color:'#4E5968'});
  const nb=txt(R,750,440,'<div style="font-size:34px;font-weight:700;color:#4E5968">숨은 핫플 섞인 코스</div><div style="font-size:30px;font-weight:500;color:#8B95A1;margin-top:6px">잠실 · 엔진 추천 표본 30개</div><div class="n" style="font-size:168px;font-weight:800;color:#1F5BFF;line-height:1.1;margin-top:18px"></div>',34);
  const nv=nb.querySelector('.n');const g0=[card,...L];
  return {update(lt){const q=expo(P(lt,a,a+0.6));sv.style.opacity=q;sv.style.transform=`translateY(${Math.round((1-q)*40)}px)`;rise(lg,lt,a+0.3);
    pins.forEach(pn=>{const u=P(lt,pn.t,pn.t+0.45);pn.dot.setAttribute('r',(pn.blue?17:14)*spring(u));if(pn.blue&&lt>pn.t+0.3){const ph=((lt-pn.t-0.3)%1.3)/1.3;pn.ring.setAttribute('r',18+40*p2o(ph));pn.ring.setAttribute('opacity',0.7*(1-ph))}});
    path.setAttribute('stroke-dashoffset',pl*(1-eio(P(lt,a+1.6,a+2.8))));
    rise(nb,lt,a+0.6);rollStr(nv,'17','80',P(lt,a+1.4,a+2.6),{suf:'%'})}}}
// 3 교통: mode icons ride the route line to the last-train stop
function icoSvg(kind){const s='stroke="#191F28" stroke-width="6" fill="none" stroke-linecap="round" stroke-linejoin="round"';
  if(kind==='walk')return `<svg width="96" height="96" viewBox="0 0 96 96"><circle cx="52" cy="14" r="9" fill="#191F28"/><path ${s} d="M50 28 L44 56 L30 84 M44 56 L58 70 L62 88 M48 36 L64 48 M48 36 L32 50"/></svg>`;
  if(kind==='bike')return `<svg width="96" height="96" viewBox="0 0 96 96"><circle ${s} cx="22" cy="66" r="16"/><circle ${s} cx="74" cy="66" r="16"/><path ${s} d="M22 66 L40 40 L62 40 L74 66 M40 40 L52 66 L62 40 M36 30 L46 30 M62 40 L58 28 L68 28"/></svg>`;
  if(kind==='kick')return `<svg width="96" height="96" viewBox="0 0 96 96"><circle ${s} cx="20" cy="76" r="9"/><circle ${s} cx="76" cy="76" r="9"/><path ${s} d="M20 76 L68 76 L62 18 L50 18"/></svg>`;
  return `<svg width="96" height="96" viewBox="0 0 96 96"><rect ${s} x="18" y="10" width="60" height="66" rx="14"/><path ${s} d="M18 44 L78 44 M30 88 L38 76 M66 88 L58 76"/><circle cx="34" cy="60" r="5" fill="#191F28"/><circle cx="62" cy="60" r="5" fill="#191F28"/></svg>`}
function VisTransit(R,a,o={}){const sv=svgIn(R);const Y=660,X0=120,X1=1060;const modes=o.modes;const n=modes.length;
  const xs=Array.from({length:n+1},(_,i)=>X0+(X1-X0)*i/n);
  mkS(sv,'line',{x1:X0,y1:Y,x2:X1,y2:Y,stroke:'#E5E8EB','stroke-width':12,'stroke-linecap':'round'});
  const fl=mkS(sv,'line',{x1:X0,y1:Y,x2:X0,y2:Y,stroke:'#1F5BFF','stroke-width':12,'stroke-linecap':'round'});
  const st=xs.map((x,i)=>mkS(sv,'circle',{cx:x,cy:Y,r:0,fill:'#fff',stroke:i===n?'#1F5BFF':'#191F28','stroke-width':7}));
  const lb=modes.map((m,i)=>{const d=txt(R,0,Y+40,'',34,{fontWeight:700,color:'#4E5968',textAlign:'center',width:'300px'});d.textContent=m[1];d.style.left=Math.round((xs[i]+xs[i+1])/2-150)+'px';return d});
  const sn=(o.stops||[]).map((m,i)=>{const d=txt(R,0,Y-200,'',30,{fontWeight:600,color:'#8B95A1',textAlign:'center',width:'240px'});d.textContent=m;d.style.left=Math.round(xs[i]-120)+'px';return d});
  const ic=modes.map(m=>{const d=el('div','',R,{position:'absolute',left:0,top:0,width:'96px',height:'96px'});d.innerHTML=icoSvg(m[0]);return d});
  const stop=txt(R,0,Y+120,`<div style="font-size:34px;font-weight:700;color:#4E5968">${o.stopLabel}</div><div style="font-size:132px;font-weight:800;color:#1F5BFF;line-height:1.1">${o.last}</div><div style="font-size:30px;font-weight:600;color:#8B95A1">${o.stopSub||''}</div>`,34,{left:'96px'});
  const T=Array.from({length:n+1},(_,i)=>a+0.6+i*(o.seg||1.1));
  return {update(lt){const q=expo(P(lt,a,a+0.5));sv.style.opacity=q;
    st.forEach((c,i)=>c.setAttribute('r',(i===n?20:14)*spring(P(lt,a+0.1+i*0.08,a+0.6+i*0.08))));
    let seg=0;for(let i=0;i<n;i++)if(lt>=T[i])seg=i;const u=eio(P(lt,T[seg],T[seg+1]));const hx=lt<T[0]?X0:lerp(xs[seg],xs[seg+1],u);fl.setAttribute('x2',hx);
    ic.forEach((d,i)=>{const on=i===seg&&lt>=T[0]-0.3&&lt<T[n]+0.4;const pop=spring(P(lt,T[i]-0.05,T[i]+0.45));const out=i===n-1?1-p2i(P(lt,T[n],T[n]+0.4)):1;
      d.style.display=on?'block':'none';const bob=Math.abs(Math.sin((lt-T[i])*9))*8;d.style.transform=`translate(${Math.round(hx-48)}px,${Math.round(Y-118-bob)}px) scale(${pop*out})`});
    lb.forEach((d,i)=>{rise(d,lt,a+0.2+i*0.08,20);d.style.color=lt>=T[i]?'#191F28':'#8B95A1'});sn.forEach((d,i)=>rise(d,lt,a+0.3+i*0.08,20));
    rise(stop,lt,T[n]-0.2);if(lt>T[n])st[n].setAttribute('fill','#1F5BFF')}}}
// 4 더 싸게: struck original -> package price
function VisPrice(R,a,o={}){const orig=o.orig||'0',pkg=o.pkg||'0';
  const l1=txt(R,96,340,o.l1||'따로 결제하면',36,{fontWeight:600,color:'#6B7684'});
  const o1=txt(R,96,392,`<span class="n"></span>원`,96,{fontWeight:700,color:'#8B95A1'});const on=o1.querySelector('.n');
  const strike=el('div','',R,{position:'absolute',left:'90px',top:'462px',height:'8px',background:'#191F28',borderRadius:'4px',width:'0px'});
  const l2=txt(R,96,600,o.l2||'패키지로 한 번에',36,{fontWeight:700,color:'#1F5BFF'});
  const p1=txt(R,96,646,`<span class="n"></span><span style="font-size:96px">원</span>`,168,{fontWeight:800,color:'#191F28',lineHeight:1.1});const pn=p1.querySelector('.n');
  const ex=o.extra?txt(R,96,880,o.extra,32,{fontWeight:600,color:'#4E5968'}):null;
  return {update(lt){rise(l1,lt,a);rise(o1,lt,a+0.1);on.textContent=orig;
    strike.style.width=Math.round((o1.offsetWidth+12)*p4o(P(lt,a+0.9,a+1.4)))+'px';
    rise(l2,lt,a+1.3);rise(p1,lt,a+1.4);rollStr(pn,orig,pkg,P(lt,a+1.5,a+2.6),{});if(ex)rise(ex,lt,a+2.8)}}}
// 5 병목: one surge vs three waves, -22%
function VisWave(R,a,o={}){const c=Canvas(R);const X0=96,X1=680,YB=860,H=420;
  const g1=x=>Math.exp(-Math.pow((x-0.42)/0.12,2));const g3=x=>[0.22,0.47,0.72].reduce((s,c)=>s+Math.exp(-Math.pow((x-c)/0.105,2)),0);let m3=0;for(let i=0;i<=200;i++)m3=Math.max(m3,g3(i/200));
  const blue=x=>g3(x)/m3*(1-0.2235);
  const nb=txt(R,730,430,'<div style="font-size:34px;font-weight:700;color:#4E5968">역에 몰리는 인원</div><div style="font-size:30px;font-weight:600;color:#4E5968;margin-top:4px">가장 붐비는 15분 도착 기준</div><div style="font-size:168px;font-weight:800;color:#1F5BFF;line-height:1.1;margin-top:8px">−<span class="n"></span></div><div style="font-size:32px;font-weight:600;color:#4E5968;margin-top:6px">이용률 30% 시뮬레이션 · 순응 75% 가정</div>',34);
  const nv=nb.querySelector('.n');
  return {update(lt){c.clearRect(0,0,1920,1080);const q=P(lt,a,a+0.3);c.globalAlpha=q;
    c.strokeStyle='#D1D6DB';c.lineWidth=4;c.beginPath();c.moveTo(X0,YB);c.lineTo(X1,YB);c.stroke();
    const pg=p4o(P(lt,a+0.2,a+1.0));c.fillStyle='#E5E8EB';c.beginPath();c.moveTo(X0,YB);for(let i=0;i<=160*pg;i++){const x=i/160;c.lineTo(X0+(X1-X0)*x,YB-H*g1(x))}c.lineTo(X0+(X1-X0)*pg,YB);c.fill();
    const pb=eio(P(lt,a+1.0,a+2.4));c.strokeStyle='#1F5BFF';c.lineWidth=9;c.lineJoin='round';c.beginPath();for(let i=0;i<=240*pb;i++){const x=i/240;const y=YB-H*blue(x);i?c.lineTo(X0+(X1-X0)*x,y):c.moveTo(X0+(X1-X0)*x,y)}c.stroke();
    c.font=`700 32px ${FONT}`;c.textAlign='left';c.globalAlpha=q*eo(P(lt,a+0.8,a+1.2));c.fillStyle='#4E5968';c.fillText('한 번에 퇴장',X0+(X1-X0)*0.50,YB-H-10);
    c.globalAlpha=q*eo(P(lt,a+2.2,a+2.6));c.fillStyle='#1F5BFF';c.fillText('나눠서 퇴장',X0+(X1-X0)*0.70,YB-H*blue(0.72)-60);c.globalAlpha=1;
    rise(nb,lt,a+1.8);nv.textContent=Math.round(22*eio(P(lt,a+2.0,a+3.0)))+'%'}}}
// 4b 가는 길 혜택: one big app number with a before -> after line
function VisBig(R,a,o){const l=txt(R,96,360,o.label,36,{fontWeight:700,color:'#4E5968'});
  const ic=el('div','',R,{position:'absolute',left:'96px',top:'430px',width:'96px',height:'96px'});ic.innerHTML=icoSvg(o.icon||'kick');
  const n=txt(R,210,400,'<span class="n"></span>',168,{fontWeight:800,color:'#1F5BFF',lineHeight:1.1});const nv=n.querySelector('.n');
  const s=txt(R,96,640,o.sub,40,{fontWeight:700,color:'#191F28'});const s2=o.sub2?txt(R,96,704,o.sub2,32,{fontWeight:500,color:'#8B95A1'}):null;
  return {update(lt){rise(l,lt,a);const q=spring(P(lt,a+0.1,a+0.7));ic.style.opacity=Math.min(1,q);ic.style.transform=`scale(${q})`;rise(n,lt,a+0.2);nv.textContent=Math.round(lerp(+o.A,+o.B,eio(P(lt,a+0.4,a+1.4))))+(o.suf||'');rise(s,lt,a+1.2);if(s2)rise(s2,lt,a+1.4)}}}
// 2 숨은 상권 v2: why -> three reasons synced to the mini map -> result roll
function lineIco(k){const s='stroke="#191F28" stroke-width="3.2" fill="none" stroke-linecap="round" stroke-linejoin="round"';
  if(k===0)return `<svg width="44" height="44" viewBox="0 0 44 44"><circle ${s} cx="14" cy="14" r="5"/><circle ${s} cx="30" cy="14" r="5"/><path ${s} d="M5 36c1-7 5-10 9-10s8 3 9 10M21 36c1-7 5-10 9-10s8 3 9 10"/></svg>`;
  if(k===1)return `<svg width="44" height="44" viewBox="0 0 44 44"><path ${s} d="M6 18 L9 8 H35 L38 18 Z M8 18 V36 H36 V18 M18 36 V26 H26 V36"/></svg>`;
  return `<svg width="44" height="44" viewBox="0 0 44 44"><path ${s} d="M6 22 L22 6 H38 V22 L22 38 Z"/><circle cx="30" cy="14" r="3" fill="#191F28"/></svg>`}
function VisHidden2(R,o={}){const sv=svgIn(R);const MX=96,MY=360,MW=440,MH=500;const T1=2.5,T2=3.7,T3=4.9,TR=7.0;
  mkS(sv,'rect',{x:MX,y:MY,width:MW,height:MH,rx:26,fill:'#fff',stroke:'#E5E8EB','stroke-width':3});
  const ln=(x1,y1,x2,y2,w,c)=>mkS(sv,'line',{x1:MX+x1*MW,y1:MY+y1*MH,x2:MX+x2*MW,y2:MY+y2*MH,stroke:c,'stroke-width':w,'stroke-linecap':'round'});
  [[0,0.28,1,0.22,22],[0.2,0,0.32,1,18],[0,0.74,1,0.82,14],[0.72,0,0.64,1,14]].forEach(r=>ln(...r,'#E5E8EB'));
  for(let i=0;i<8;i++){const h=hashR(i*7+1),v=hashR(i*5+3);(i%2?ln(0.05+0.8*h,0.35+0.3*v,0.2+0.8*h,0.42+0.3*v,8,'#EEF0F3'):ln(0.4+0.2*h,0.05+0.8*v,0.46+0.2*h,0.2+0.8*v,8,'#EEF0F3'))}
  const P2=(p)=>[MX+p[0]*MW,MY+p[1]*MH];
  const grey=Array.from({length:11},(_,i)=>{const [x,y]=P2([0.1+0.8*hashR(i*13+2),0.1+0.8*hashR(i*11+5)]);return mkS(sv,'circle',{cx:x,cy:y,r:0,fill:'#D1D6DB'})});
  const hot=[[0.24,0.25],[0.33,0.3]].map(p=>{const [x,y]=P2(p);return {x,y,ring:mkS(sv,'circle',{cx:x,cy:y,r:0,fill:'none',stroke:'#191F28','stroke-width':4,opacity:0}),dot:mkS(sv,'circle',{cx:x,cy:y,r:0,fill:'#191F28',stroke:'#fff','stroke-width':5})}});
  const crowd=Array.from({length:14},(_,i)=>{const h=hot[i%2];const a=hashR(i*3+1)*6.28,r=22+hashR(i*7)*26;return mkS(sv,'circle',{cx:h.x+Math.cos(a)*r,cy:h.y+Math.sin(a)*r,r:0,fill:'#4E5968'})});
  const hid=[[0.55,0.5],[0.82,0.62],[0.48,0.8]].map(p=>{const [x,y]=P2(p);return {x,y,ring:mkS(sv,'circle',{cx:x,cy:y,r:0,fill:'none',stroke:'#1F5BFF','stroke-width':4,opacity:0}),dot:mkS(sv,'circle',{cx:x,cy:y,r:0,fill:'#1F5BFF',stroke:'#fff','stroke-width':5})}});
  const path=mkS(sv,'path',{d:'M'+[...hot,...hid].map(p=>`${p.x} ${p.y}`).join(' L'),fill:'none',stroke:'#1F5BFF','stroke-width':7,'stroke-linejoin':'round','stroke-linecap':'round'});const pl=path.getTotalLength();path.setAttribute('stroke-dasharray',pl+' '+pl);
  const lg=txt(R,MX+24,MY+MH-58,'<span style="display:inline-block;width:18px;height:18px;border-radius:9px;background:#191F28;margin-right:8px"></span>핫플<span style="display:inline-block;width:18px;height:18px;border-radius:9px;background:#1F5BFF;margin:0 8px 0 28px"></span>숨은 핫플',28,{fontWeight:600,color:'#4E5968'});
  const why=txt(R,580,352,'왜?',48,{fontWeight:800,color:'#191F28'});
  const RS=['인기 골목에만 몰리면 → 자리 부족·긴 줄','행사 특수는 근처 상권 13곳 중 2곳에만','<span style="color:#1F5BFF">숨은 핫플</span>은 자리가 남아 → 할인 여력'];
  const rows=RS.map((t,i)=>{const d=el('div','',R,{position:'absolute',left:'580px',top:(430+i*140)+'px',width:'640px',opacity:0});
    d.innerHTML=`<div style="position:absolute;left:0;top:6px">${lineIco(i)}</div><div style="margin-left:60px;font-size:42px;font-weight:700;line-height:1.25;color:#191F28;word-break:keep-all">${t}</div>`;return d});
  const res=txt(R,580,360,'<div style="font-size:46px;font-weight:800">그래서 한 곳씩 섞으면</div><div style="font-size:34px;font-weight:700;color:#191F28;margin-top:10px;white-space:normal;width:680px">잠실 · 숨은 핫플 섞인 코스 비율</div><div style="font-size:28px;font-weight:600;color:#4E5968;margin-top:4px">엔진 추천 표본 30개</div><div class="n" style="font-size:168px;font-weight:800;color:#1F5BFF;line-height:1.1;margin-top:6px"></div>',46,{});
  const nv=res.querySelector('.n');
  return {update(lt){const q=expo(P(lt,0.3,0.9));sv.style.opacity=q;rise(lg,lt,0.5);
    hot.forEach((h,i)=>{h.dot.setAttribute('r',15*spring(P(lt,0.6+i*0.12,1.1+i*0.12)));if(lt>T1&&lt<TR){const ph=((lt-T1)%1.1)/1.1;h.ring.setAttribute('r',18+30*p2o(ph));h.ring.setAttribute('opacity',0.6*(1-ph))}else h.ring.setAttribute('opacity',0)});
    crowd.forEach((c,i)=>c.setAttribute('r',6*spring(P(lt,T1+i*0.04,T1+0.4+i*0.04))*(1-P(lt,TR-0.3,TR))));
    grey.forEach((g,i)=>g.setAttribute('r',9*spring(P(lt,T2+i*0.04,T2+0.4+i*0.04))));
    hid.forEach((h,i)=>{h.dot.setAttribute('r',17*spring(P(lt,T3+i*0.15,T3+0.5+i*0.15)));if(lt>T3+0.4){const ph=((lt-T3-0.4)%1.3)/1.3;h.ring.setAttribute('r',18+36*p2o(ph));h.ring.setAttribute('opacity',0.7*(1-ph))}});
    path.setAttribute('stroke-dashoffset',pl*(1-eio(P(lt,TR,TR+1.2))));
    const out=1-p2i(P(lt,TR-0.5,TR-0.1));const wq=expo(P(lt,T1-0.4,T1+0.1));why.style.opacity=wq*out;
    rows.forEach((d,i)=>{const tt=[T1,T2,T3][i];const r=expo(P(lt,tt,tt+0.5));d.style.opacity=r*out;d.style.transform=`translateX(${Math.round((1-r)*-40)}px)`});
    const rq=expo(P(lt,TR,TR+0.5));res.style.opacity=rq;res.style.transform=`translateY(${Math.round((1-rq)*30)}px)`;nv.textContent=Math.round(lerp(17,80,eio(P(lt,TR+0.6,TR+1.8))))+'%'}}}
// 3 결제 v2: why it is cheaper — line-by-line price build (05-price numbers), then the total roll
function VisPrice2(R,a){const rows=[['가게 2곳','22,500원','18,000원','−20%','제휴 가게가 빈자리를 채우는 대가로 할인'],['교통','2,550원','1,550원','−39%','따릉이·걷기를 섞어서'],['N차로 이용료','','+1,500원','',''],['분산 보상','','−100원','','늦게 나가는 순서라서']];
  const Y0=380,RH=96;const D=rows.map((r,i)=>{const d=el('div','',R,{position:'absolute',left:'96px',top:(Y0+i*RH)+'px',width:'1100px',height:RH+'px',opacity:0});
    d.innerHTML=`<div style="position:absolute;left:0;top:0;font-size:42px;font-weight:700;color:#191F28;white-space:nowrap">${r[0]}</div>`+
      (r[1]?`<div style="position:absolute;left:330px;top:4px;font-size:36px;font-weight:600;color:#4E5968;text-decoration:line-through;white-space:nowrap">${r[1]}</div>`:'')+
      `<div style="position:absolute;left:560px;top:0;font-size:42px;font-weight:800;color:#191F28;white-space:nowrap">${r[2]}</div>`+
      (r[3]?`<div style="position:absolute;left:790px;top:4px;font-size:36px;font-weight:800;color:#1F5BFF">${r[3]}</div>`:'')+
      (r[4]?`<div style="position:absolute;left:0;top:54px;font-size:28px;font-weight:500;color:#4E5968;white-space:nowrap">${r[4]}</div>`:'');return d});
  const rule=el('div','',R,{position:'absolute',left:'96px',top:(Y0+4*RH+4)+'px',height:'3px',background:'#191F28',width:'0px'});
  const tot=txt(R,96,Y0+4*RH+20,'<span style="font-size:40px;font-weight:700;color:#4E5968">1인 </span><span style="font-size:40px;font-weight:600;color:#4E5968;text-decoration:line-through">25,050원</span><span style="font-size:40px;color:#4E5968"> → </span><span class="n" style="font-size:96px;font-weight:800;color:#191F28"></span><span style="font-size:56px;font-weight:800;color:#191F28">원</span><span style="font-size:40px;font-weight:800;color:#1F5BFF"> · 4,100원 아껴요</span>',40,{lineHeight:1.15});
  const nv=tot.querySelector('.n');const fn=txt(R,96,Y0+4*RH+142,'',28,{fontWeight:500,color:'#4E5968'});
  const T=[a,a+1.0,a+2.0,a+2.7];
  return {update(lt){D.forEach((d,i)=>{const q=expo(P(lt,T[i],T[i]+0.5));d.style.opacity=q;d.style.transform=`translateX(${Math.round((1-q)*-40)}px)`});
    rule.style.width=Math.round(1080*p4o(P(lt,a+3.4,a+3.9)))+'px';rise(tot,lt,a+3.7);tot.style.transformOrigin='0 50%';tot.style.transform+=` scale(${(1+0.07*Math.sin(Math.PI*P(lt,a+7.2,a+8.2))).toFixed(4)})`;nv.textContent=Math.round(lerp(25050,20950,eio(P(lt,a+4.0,a+5.0)))/50*50).toLocaleString('en-US');rise(fn,lt,a+4.8)}}}
