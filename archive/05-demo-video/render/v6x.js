// ===== v6x: logo assembly, chapter cards, point strip =====
const BEAT=60/108, BAR=4*BEAT;
const spring=(u,z=0.55,w=11)=>u<=0?0:u>=1.6?1:1-Math.exp(-z*w*u)*Math.cos(w*Math.sqrt(1-z*z)*u); // gentle, ~5% overshoot
const MARK_TICKET="M4.5 0H31.5C32.6935 0 33.8381 0.474106 34.682 1.31802C35.5259 2.16193 36 3.30653 36 4.5V8.25C35.0054 8.25 34.0516 8.64509 33.3484 9.34835C32.6451 10.0516 32.25 11.0054 32.25 12C32.25 12.9946 32.6451 13.9484 33.3484 14.6517C34.0516 15.3549 35.0054 15.75 36 15.75V19.5C36 20.6935 35.5259 21.8381 34.682 22.682C33.8381 23.5259 32.6935 24 31.5 24H4.5C3.30653 24 2.16193 23.5259 1.31802 22.682C0.474106 21.8381 0 20.6935 0 19.5L0 15.75C0.994562 15.75 1.94839 15.3549 2.65165 14.6517C3.35491 13.9484 3.75 12.9946 3.75 12C3.75 11.0054 3.35491 10.0516 2.65165 9.34835C1.94839 8.64509 0.994562 8.25 0 8.25L0 4.5C0 3.30653 0.474106 2.16193 1.31802 1.31802C2.16193 0.474106 3.30653 0 4.5 0Z";
// Logo: blue route line draws in from the left, becomes the ticket's route; ticket pops; dots pop; wordmark lands.
function Logo(R,o={}){const {x0=420,y0=300,k=10,T=0,fast=1}=o;const NS='http://www.w3.org/2000/svg';
  const sv=document.createElementNS(NS,'svg');sv.setAttribute('width','1920');sv.setAttribute('height','1080');Object.assign(sv.style,{position:'absolute',left:0,top:0,overflow:'visible'});R.appendChild(sv);
  const mk=(tag,a,p=sv)=>{const e=document.createElementNS(NS,tag);Object.entries(a).forEach(([q,v])=>e.setAttribute(q,v));p.appendChild(e);return e};
  const sx=x=>x0+x*k, sy=y=>y0+y*k;
  const lead=mk('path',{d:`M-60 ${sy(15.75)} L${sx(10.5)} ${sy(15.75)}`,stroke:'#1F5BFF','stroke-width':2.4*k,'stroke-linecap':'round',fill:'none'});
  const g=mk('g',{});const tk=mk('path',{d:MARK_TICKET,fill:'#1F5BFF'},g);
  const curve=mk('path',{d:`M${sx(10.5)} ${sy(15.75)} C${sx(15)} ${sy(15.75)} ${sx(19.5)} ${sy(8.25)} ${sx(25.5)} ${sy(8.25)}`,stroke:'#1F5BFF','stroke-width':2.4*k,'stroke-linecap':'round',fill:'none'});
  const d1=mk('circle',{cx:sx(10.5),cy:sy(15.75),r:2.25*k,fill:'#fff'}),d2=mk('circle',{cx:sx(25.5),cy:sy(8.25),r:2.25*k,fill:'#fff'});
  const LL=sx(10.5)+60;const CL=curve.getTotalLength?curve.getTotalLength():200;
  const wm=el('div','',R,{position:'absolute',left:(sx(36)+64)+'px',top:(sy(12)-118)+'px',fontSize:'220px',fontWeight:800,letterSpacing:'-0.04em',lineHeight:'236px',color:'#191F28',whiteSpace:'nowrap'});
  const chars=[...'N차로'].map(c=>{const s=el('span','',wm,{display:'inline-block'});s.textContent=c;return s});
  const f=x=>T+x/fast;
  return {wm,right:sx(36)+64+560,update(lt){
    const a=p4o(P(lt,f(0.1),f(0.8)));lead.setAttribute('stroke-dasharray',`${LL} ${LL}`);
    const rt=eio(P(lt,f(1.2),f(1.65)));lead.setAttribute('stroke-dashoffset',LL*(1-a)-LL*rt);lead.style.opacity=rt>=1?0:1;
    const c=p4o(P(lt,f(0.65),f(1.15)));curve.setAttribute('stroke-dasharray',`${CL} ${CL}`);curve.setAttribute('stroke-dashoffset',CL*(1-c));
    const u=P(lt,f(1.0),f(1.0)+0.9);const sc=spring(u*1.6);const cx=sx(18),cy=sy(12);
    g.setAttribute('transform',`translate(${cx},${cy}) scale(${(0.35+0.65*sc)*k}) translate(-18,-12)`);g.style.opacity=u>0?1:0;
    const wc=clamp(u*3);curve.setAttribute('stroke',wc>=1?'#fff':`rgb(${Math.round(31+224*wc)},${Math.round(91+164*wc)},255)`);
    [[d1,f(1.3)],[d2,f(1.42)]].forEach(([d,t0])=>{const s=spring(P(lt,t0,t0+0.6)*1.6);d.setAttribute('r',2.25*k*s);d.style.opacity=lt>t0?1:0});
    chars.forEach((s,i)=>{const t0=f(1.5)+i*0.07*(1-i*0.08);const q=expo(P(lt,t0,t0+0.55));s.style.opacity=Math.min(1,q*1.4);
      s.style.transform=`translateY(${(1-q)*70}px)`;s.style.filter=q<0.999?`blur(${(1-q)*12}px)`:'none'})}};
}
// center-aligned kinetic line with blue-block highlight on *words
function KLine(R,y,txt,size=72,opt={}){const w=el('div','',R,{position:'absolute',left:(opt.x??0)+'px',top:y+'px',width:(opt.w??1920)+'px',textAlign:opt.align||'center',fontSize:size+'px',fontWeight:opt.weight||700,lineHeight:1.22,letterSpacing:'-0.02em',color:opt.color||'#191F28',wordBreak:'keep-all'});
  const words=[];txt.split(/(\s+)/).forEach(t=>{if(!t)return;if(t==='|'){w.appendChild(document.createElement('br'));return}if(/^\s+$/.test(t)){w.appendChild(document.createTextNode(' '));return}
    const hl=t[0]==='*';if(hl)t=t.slice(1);t=t.replace(/_/g,' ');const sp=el('span','',w,{display:'inline-block',position:'relative'});
    if(hl){Object.assign(sp.style,{padding:'0 0.14em',margin:'0 0.02em'});sp._bar=el('span','',sp,{position:'absolute',left:0,right:0,top:'6%',bottom:'2%',background:'#1F5BFF',borderRadius:(size*0.14)+'px',transformOrigin:'0 50%',transform:'scaleX(0)'});
      el('span','',sp,{position:'relative'}).textContent=t;sp._w=el('span','',sp,{position:'absolute',left:'0.14em',top:0,color:'#fff'});sp._w.textContent=t}else sp.textContent=t;words.push(sp)});
  return {w,update(lt,t0=0){let d=t0;words.forEach((sp,i)=>{const q=expo(P(lt,d,d+0.6));sp.style.opacity=Math.min(1,q*1.5);sp.style.transform=`translateY(${(1-q)*64}px)`;sp.style.filter=q<0.999?`blur(${(1-q)*10}px)`:'none';
    if(sp._bar){const h=eio(P(lt,d+0.28,d+0.68));sp._bar.style.transform=`scaleX(${h})`;sp._w.style.clipPath=`inset(0 ${(1-h)*100}% 0 0)`}d+=Math.max(0.045,0.11*Math.pow(0.84,i))})}};
}
const CHAPTERS=[
  {name:'취향 예측',head:'고를수록 내게 맞춰지는 | *취향_순위',pose:'thinking'},
  {name:'숨은 상권',head:'*숨은_핫플 섞은 코스',pose:'home',num:{label:'숨은 핫플 섞인 코스 · 잠실',a:'17',b:'80',suf:'%'}},
  {name:'자동 교통',head:'막차까지 | *교통수단_자동_계산',pose:'hurry'},
  {name:'더 싸게',head:'*결제_1회로 | 더 싸게',pose:'discount'},
  {name:'병목 억제',head:'몰리지 않게 | *나눠서_퇴장',pose:'jam'}];
// chapter headline card: kinetic headline, route line draws under it and ends in a dot (iris origin for the next seam)
function ChapterCard(t0,ci,dur=BAR){const C=CHAPTERS[ci];
  return Shot(t0,t0+dur,(R,s)=>{const two=C.head.includes('|');const hy=two?300:360;
    const hl=KLine(R,hy,C.head,112,{x:180,w:1300,align:'left',weight:800});
    const NS='http://www.w3.org/2000/svg';const sv=document.createElementNS(NS,'svg');sv.setAttribute('width','1920');sv.setAttribute('height','1080');Object.assign(sv.style,{position:'absolute',left:0,top:0});R.appendChild(sv);
    const ly=two?640:560;const ln=document.createElementNS(NS,'path');ln.setAttribute('d',`M-40 ${ly} L1180 ${ly}`);Object.entries({stroke:'#1F5BFF','stroke-width':10,'stroke-linecap':'round',fill:'none','stroke-dasharray':'1220 1220'}).forEach(([a,v])=>ln.setAttribute(a,v));sv.appendChild(ln);
    const dot=document.createElementNS(NS,'circle');Object.entries({cx:1180,cy:ly,r:0,fill:'#fff',stroke:'#1F5BFF','stroke-width':8}).forEach(([a,v])=>dot.setAttribute(a,v));sv.appendChild(dot);
    let num=null,nv=null;if(C.num){num=el('div','',R,{position:'absolute',left:'180px',top:(ly+44)+'px'});num.innerHTML=`<div style="font-size:34px;font-weight:600;color:#4E5968">${C.num.label}</div><div style="display:flex;align-items:baseline;gap:22px;margin-top:4px;font-weight:800;color:#1F5BFF;font-size:96px;line-height:1.1"><span>${C.num.a==='0'?'':C.num.a+C.num.suf}</span>${C.num.a==='0'?'':'<span style="font-size:56px;color:#8B95A1">→</span>'}<span>${C.num.pre||''}<span class="n"></span></span></div>`;nv=num.querySelector('.n')}
    const M=Mascot(R,230);s.tap=[1180,ly];
    return lt=>{hl.update(lt,0.2);const p=p4o(P(lt,0.35,1.1));ln.setAttribute('stroke-dashoffset',1220*(1-p));dot.setAttribute('r',14*spring(P(lt,1.0,1.6)*1.6));
      if(num){const q=expo(P(lt,0.85,1.35));num.style.opacity=q;num.style.transform=`translateY(${(1-q)*30}px)`;rollStr(nv,C.num.a,C.num.b,P(lt,1.0,1.8),{suf:C.num.suf})}
      const h=hop(lt,0.5,0.5,140);const e=p4o(P(lt,0.3,0.8));M.set(lerp(2080,1620,e),(two?780:740)+h.dy,lt<0.75?'base':C.pose,{sq:h.sq,rot:lerp(-12,0,e),show:lt>0.3});
      s.cam=CAM(lt,[[0.9,9,700,500,1.04]])}})}
// bottom point strip (route style): five stops fill with the chapters
function Strip(){const g=el('div','',stage,{position:'absolute',left:0,top:0,width:'1920px',height:'1080px',zIndex:1000,pointerEvents:'none'});
  const NS='http://www.w3.org/2000/svg';const sv=document.createElementNS(NS,'svg');sv.setAttribute('width','1920');sv.setAttribute('height','1080');sv.style.position='absolute';g.appendChild(sv);
  const X0=520,X1=1400,Y=1058;const mk=(t,a)=>{const e=document.createElementNS(NS,t);Object.entries(a).forEach(([k,v])=>e.setAttribute(k,v));sv.appendChild(e);return e};
  mk('line',{x1:X0,y1:Y,x2:X1,y2:Y,stroke:'#D1D6DB','stroke-width':4,'stroke-linecap':'round'});const fl=mk('line',{x1:X0,y1:Y,x2:X0,y2:Y,stroke:'#1F5BFF','stroke-width':4,'stroke-linecap':'round'});
  const st=CHAPTERS.map((C,i)=>{const x=X0+(X1-X0)*i/4;const c=mk('circle',{cx:x,cy:Y,r:9,fill:'#F8F7F4',stroke:'#C9C5BC','stroke-width':4});
    const l=el('div','',g,{position:'absolute',left:(x-100)+'px',width:'200px',top:'1006px',textAlign:'center',fontSize:'28px',fontWeight:500,color:'#8B95A1'});l.textContent=C.name;return {c,l}});
  const head=mk('circle',{cx:X0,cy:Y,r:7,fill:'#1F5BFF'});
  return (t,keys,vis)=>{const f=tmapG(keys)(t);const x=X0+(X1-X0)*f;fl.setAttribute('x2',x);head.setAttribute('cx',x);
    st.forEach((s,i)=>{const on=f>=i/4-1e-3&&t>=keys[1][0];s.c.setAttribute('stroke',on?'#1F5BFF':'#C9C5BC');s.c.setAttribute('fill',on?'#1F5BFF':'#F8F7F4');s.l.style.color=on?'#191F28':'#8B95A1';s.l.style.fontWeight=on?700:500});
    g.style.opacity=vis(t)}}
// logo intro shot
function IntroShot(t0,t1){return Shot(t0,t1,(R,s)=>{const lg=Logo(R,{x0:400,y0:290,k:10});
  const tag=KLine(R,640,'공연 뒤의 *밤을_잇다',76,{weight:700});const M=Mascot(R,210);s.tap=[960,540];
  return lt=>{lg.update(lt);tag.update(lt,2.75);
    const h=hop(lt,2.45,0.33,120);const e=p4o(P(lt,2.1,2.78));M.set(lerp(2100,1640,e),530+h.dy,lt<2.75?'base':'yay',{sq:h.sq,rot:lerp(-14,0,e),show:lt>2.1});
    s.cam=CAM(lt,[[2.6,9,960,480,1.035]])}})}
function EndShot(t0,t1){return Shot(t0,t1,(R,s)=>{const lg=Logo(R,{x0:400,y0:290,k:10,fast:1.6});
  const url=KLine(R,650,'nchalo.com',60,{weight:600,color:'#1F5BFF'});const M=Mascot(R,210);
  return lt=>{lg.update(lt);url.update(lt,1.3);const h=hop(lt,1.4,0.35,100);const e=p4o(P(lt,1.1,1.7));
    const wave=Math.sin((lt-2.0)*6.5)*8*P(lt,1.9,2.2);M.set(lerp(2100,1640,e),530+h.dy,lt<1.75?'base':'yay',{sq:h.sq,rot:lt>1.9?wave:lerp(-14,0,e),show:lt>1.1})}})}
