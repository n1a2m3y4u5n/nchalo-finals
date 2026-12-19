// ---------- S0 opening 0-10 ----------
function ProblemShot(t0,t1,sp=1){return Shot(t0,t1,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'공연이 끝나면 | 모두 *역으로','도로는 막히고, 역 앞 줄은 길어집니다',{size:72});
  const cnt=el('div','',R,{position:'absolute',left:'1170px',top:'250px',textAlign:'left'});
  cnt.innerHTML='<div class="n" style="font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1"></div><div style="font-size:34px;font-weight:600;color:#4E5968;margin-top:8px">1시간 안에 역으로</div>';
  const cn=cnt.querySelector('.n');
  const M=Mascot(R,160);const N=46;
  const F=Array.from({length:N},(_,i)=>({s:0.45+i*0.082+hashR(i)*0.12,v:360+hashR(i+50)*90}));
  s.tap=[900,930];
  return LT=>{const lt=LT*sp;cap.update(lt,0.35);c.clearRect(0,0,1920,1080);venue(c);ground(c);station(c);
    // cars jam: decelerate then stop, brake lights on
    const jam=1-Math.exp(-lt/1.2);
    for(let k=0;k<10;k++){const x=-160+k*196+150*jam-(k%3)*12;const br=P(lt,1.4+k*0.08,1.8+k*0.08);car(c,x,838,br*(0.75+0.25*Math.sin(lt*3+k)))}
    // taxi passes without stopping
    if(lt>5.0&&lt<7.0){const tx=-300+(lt-5.0)*1500;taxi(c,tx,906);c.strokeStyle='#191F28';c.lineWidth=4;c.lineCap='round';
      for(let i=0;i<3;i++){c.beginPath();c.moveTo(tx-30-i*12,914+i*12);c.lineTo(tx-120-i*30,914+i*12);c.stroke()}}
    // crowd
    const pts=[];F.forEach((f,i)=>{if(lt<f.s)return;const tx=slotX(i),ty=slotY(i);const x=Math.min(435+f.v*(lt-f.s),tx);const moving=x<tx;
      pts.push({x,y:ty,col:i%2?'#4E5968':'#191F28',ph:moving?(lt-f.s)*9+i:null})});
    pts.sort((a,b)=>a.y-b.y).forEach(p=>fig(c,p.x,p.y,p.col,p.ph));
    // hailing figure at curb
    fig(c,1250,822,'#191F28',null,eo(P(lt,4.6,4.9))*(1-eo(P(lt,6.6,6.9))));
    // 74% roll
    const q=eo(P(lt,1.4,1.8));cnt.style.opacity=q;cnt.style.transform=`translateY(${(1-q)*24}px)`;rollStr(cn,'0','74',eio(P(lt,1.6,3.6)),{suf:'%'});
    // 말랑이: pops up in crowd (jam), then hops out
    const h1=hop(lt,4.3,0.45,60);const h2=hop(lt,7.1,0.55,150);
    let mx=1060,my=800,pose='jam',sq=h1.sq+h2.sq,rot=Math.sin(lt*7)*3*P(lt,4.8,5.2)*(1-P(lt,6.9,7.0));
    if(lt>=7.1){const u=eio(h2.u);mx=lerp(1060,900,u);my=lerp(800,1000,u)+h2.dy;pose=lt<7.1+0.55*0.5?'jam':'base';rot=lerp(0,-6,Math.sin(Math.PI*h2.u))}
    else my=800+h1.dy;
    const op=eo(P(lt,4.3,4.5));M.set(mx,my,pose,{sq,rot,op,show:lt>=4.3});
    M.bub.show('그냥 집에 가긴 아쉬운데?',lt,7.85,9.7,mx+40,my-150,'r');
    s.cam=CAM(lt,[[7.0,10,900,800,1.06]])}})}
// ---------- bridge 25-29: route line splits figures into the alley ----------
function BridgeShot(t0,t1,sp=1){return Shot(t0,t1,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'줄 대신 *2차·3차로','핫플과 숨은 핫플로 귀가 시간을 나눕니다',{size:72});
  const OUT=[4,7,10,13,16];const dest=[1060,1060,780,780,780];
  const path=[[1320,790],[1320,700],[620,700]];const PL=90+700;
  s.tap=[1060,640];
  return LT=>{const lt=LT*sp;cap.update(lt,0.3);c.clearRect(0,0,1920,1080);
    // alley buildings
    [[950,'2차',1060],[670,'3차',780]].forEach(([bx,lab,sx],j)=>{c.fillStyle='#E5E8EB';rr(c,bx,452,220,248,18);c.fill();
      const lit=eo(P(lt,0.9+j*0.45,1.3+j*0.45));
      for(let r=0;r<3;r++)for(let k=0;k<3;k++){c.fillStyle=lit>0.5&&(r+k+j)%2==0?'#1F5BFF':'#fff';rr(c,bx+26+k*62,476+r*58,44,36,6);c.fill()}
      c.globalAlpha=lit;c.fillStyle='#191F28';c.font=`700 34px ${FONT}`;c.textAlign='center';c.textBaseline='alphabetic';c.fillText(lab,sx,436);c.globalAlpha=1});
    c.fillStyle='#E5E8EB';rr(c,1230,520,120,180,14);c.fill();
    ground(c);station(c);
    for(let k=0;k<10;k++){car(c,-10+k*196-(k%3)*12,838,0.8)}
    // route line draws
    const pr=eio(P(lt,0.3,1.5));let rem=PL*pr;c.strokeStyle='#1F5BFF';c.lineWidth=10;c.lineCap='round';c.lineJoin='round';c.beginPath();c.moveTo(...path[0]);
    for(let i=1;i<path.length&&rem>0;i++){const [ax,ay]=path[i-1],[bx,by]=path[i];const L=Math.hypot(bx-ax,by-ay);const f=Math.min(1,rem/L);c.lineTo(ax+(bx-ax)*f,ay+(by-ay)*f);rem-=L}c.stroke();
    [[1060,0.3+1.2*0.42],[780,0.3+1.2*0.78]].forEach(([x,t])=>{const q=eo5(P(lt,t,t+0.3));if(q>0){c.fillStyle='#fff';c.strokeStyle='#1F5BFF';c.lineWidth=6;c.beginPath();c.arc(x,700,12*q+2,0,7);c.fill();c.stroke()}});
    // queue: remaining figures compact, leavers walk the line
    const close=eio(P(lt,1.6,2.8));let r=0;const pts=[];
    for(let i=0;i<40;i++){const oi=OUT.indexOf(i);
      if(oi<0){const ni=r++;const x=lerp(slotX(i),slotX(ni),close),y=lerp(slotY(i),slotY(ni),close);pts.push({x,y,col:i%2?'#4E5968':'#191F28',ph:close>0&&close<1?lt*9+i:null,s:1});continue}
      const t0=0.9+oi*0.16;const u=lt-t0;let x=slotX(i),y=slotY(i),ph=null,sc=1;
      if(u>0){const d=u*300;const d1=Math.abs(slotX(i)-1320);
        if(d<d1){x=slotX(i)+Math.sign(1320-slotX(i))*d;ph=u*9}
        else if(d<d1+90){x=1320;y=lerp(slotY(i),700,(d-d1)/90);sc=lerp(1,0.82,(d-d1)/90);ph=u*9}
        else{x=Math.max(dest[oi]+(oi%2?18:-18),1320-(d-d1-90));y=700;sc=0.82;ph=x>dest[oi]+20||x<dest[oi]-20?u*9:null}}
      pts.push({x,y,col:u>0?'#1F5BFF':(i%2?'#4E5968':'#191F28'),ph,s:sc})}
    pts.sort((a,b)=>a.y-b.y).forEach(p=>fig(c,p.x,p.y,p.col,p.ph,0,p.s));
    s.cam=CAM(lt,[[1.0,9,1000,640,1.05]])}})}
// ---------- ending 70.5-76.5: home, shorter queue ----------
function HomeShot(t0,t1,sp=1){return Shot(t0,t1,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'공연 끝에서 *집까지','역 앞 줄은 짧게, 골목은 고르게',{size:72});
  const M=Mascot(R,150);const H=[[170,'#1F5BFF'],[420,'#1F5BFF'],[670,'#1F5BFF']];
  return LT=>{const lt=LT*sp;cap.update(lt,0.3);c.clearRect(0,0,1920,1080);
    H.forEach(([x],j)=>{c.fillStyle='#D1D6DB';c.beginPath();c.moveTo(x-20,620);c.lineTo(x+90,540);c.lineTo(x+200,620);c.fill();c.fillStyle='#E5E8EB';rr(c,x,612,180,188,10);c.fill();
      const lit=eo(P(lt,2.2+j*0.5,2.6+j*0.5));c.fillStyle=lit>0.5?'#1F5BFF':'#fff';rr(c,x+24,650,48,40,6);c.fill();c.fillStyle='#4E5968';rr(c,x+104,690,52,110,8);c.fill()});
    ground(c);station(c);
    for(let k=0;k<8;k++){const x=((k*260+lt*120)%2200)-200;car(c,x,838,0)}
    for(let i=0;i<10;i++)fig(c,slotX(i),slotY(i),i%2?'#4E5968':'#191F28',null);
    // blue spine along the ground to homes
    const pr=eio(P(lt,0.2,1.4));c.strokeStyle='#1F5BFF';c.lineWidth=10;c.lineCap='round';c.beginPath();c.moveTo(1240,790);c.lineTo(1240-(1240-260)*pr,790);c.stroke();
    // relaxed figures arrive home
    [0,1,2,3,4].forEach(i=>{const t0=0.5+i*0.3;const target=H[i%3][0]+128+(i>2?-40:0);const x=Math.max(target,1240-(lt-t0)*190);const ent=P(lt,t0+(1240-target)/190,t0+(1240-target)/190+0.4);
      if(lt<t0||ent>=1)return;c.globalAlpha=1-ent;fig(c,x,790,'#1F5BFF',x>target?(lt-t0)*6+i:null,0,0.9);c.globalAlpha=1});
    const w=walk(lt,8);const mx=Math.max(560,1300-(lt-0.8)*260);const arrived=mx<=560;const h=hop(lt,3.6,0.5,90);
    M.set(mx,800+(arrived?h.dy:w.dy),arrived?'home':'base',{sq:h.sq,rot:arrived?0:w.rot,op:eo(P(lt,0.8,1.0)),show:lt>0.8});
    M.bub.show('편하게 집까지',lt,3.9,5.6,mx+40,800-150+(arrived?h.dy:0),'r');
    s.cam=CAM(lt,[[1.5,9,700,700,1.05]])}})}
// ch5 illustration: one surge vs. three exit waves (peak -22%, 이용률 30% 시뮬레이션 — numbers.md 8 시뮬레이션 효과)
function WaveShot(t0,t1){return Shot(t0,t1,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,860,'한 번에 몰리지 않게 | *나눠서 역으로','퇴장 순서대로 나눠 출발합니다',{size:72});
  const nb=el('div','',R,{position:'absolute',left:'1120px',top:'420px'});
  nb.innerHTML='<div style="font-size:30px;font-weight:600;color:#4E5968">역 최대 혼잡 15분 도착 인원</div><div style="display:flex;align-items:baseline;gap:16px;margin-top:2px"><span style="font-size:120px;font-weight:800;color:#1F5BFF;line-height:1.05">−<span class="n"></span></span></div><div style="font-size:28px;color:#8B95A1;margin-top:4px">이용률 30% 시뮬레이션</div>';
  const nv=nb.querySelector('.n');const M=Mascot(R,150);
  const X0=1120,X1=1800,YB=380,H=230;const g1=x=>Math.exp(-Math.pow((x-0.42)/0.12,2));
  const g3=x=>[0.22,0.47,0.72].reduce((a,c)=>a+Math.exp(-Math.pow((x-c)/0.105,2)),0);let m3=0;for(let i=0;i<=200;i++)m3=Math.max(m3,g3(i/200));
  const blue=x=>g3(x)/m3*(1-0.2235);
  const W=[0,1,2].map(k=>Array.from({length:9},(_,i)=>({s:1.3+k*1.45+i*0.1+hashR(i+k*20)*0.08,v:330+hashR(i*3+k)*60})));
  return lt=>{cap.update(lt,0.2);c.clearRect(0,0,1920,1080);
    // chart: gray single surge, then blue three waves drawing over it
    c.strokeStyle='#D1D6DB';c.lineWidth=3;c.beginPath();c.moveTo(X0,YB);c.lineTo(X1,YB);c.stroke();
    const pg=p4o(P(lt,0.3,1.1));c.fillStyle='#E5E8EB';c.beginPath();c.moveTo(X0,YB);for(let i=0;i<=120*pg;i++){const x=i/120;c.lineTo(X0+(X1-X0)*x,YB-H*g1(x))}c.lineTo(X0+(X1-X0)*pg,YB);c.fill();
    const pb=eio(P(lt,1.2,2.6));c.strokeStyle='#1F5BFF';c.lineWidth=7;c.lineJoin='round';c.beginPath();for(let i=0;i<=200*pb;i++){const x=i/200;const y=YB-H*blue(x);i?c.lineTo(X0+(X1-X0)*x,y):c.moveTo(X0+(X1-X0)*x,y)}c.stroke();
    c.font=`600 28px ${FONT}`;c.textBaseline='alphabetic';c.textAlign='left';c.globalAlpha=eo(P(lt,0.8,1.2));c.fillStyle='#8B95A1';c.fillText('한 번에 퇴장',X0+(X1-X0)*0.47,YB-H-14);
    c.globalAlpha=eo(P(lt,2.4,2.8));c.fillStyle='#1F5BFF';c.fillText('나눠서 퇴장',X0+(X1-X0)*0.76,YB-H*blue(0.72)-16);c.globalAlpha=1;
    // street: three waves walk from the venue to the station; the queue stays short
    venue(c);ground(c);station(c);
    for(let k=0;k<10;k++){const x=((k*230+lt*90)%2300)-250;car(c,x,838,0)}
    const pts=[];W.forEach((wv,k)=>wv.forEach((f,i)=>{if(lt<f.s)return;const x=435+f.v*(lt-f.s);const fade=P(x,1580,1660);if(fade>=1)return;
      pts.push({x:Math.min(x,1660),y:800-(i%2)*20,col:k===1?'#1F5BFF':(i%2?'#4E5968':'#191F28'),ph:(lt-f.s)*9+i,a:1-fade})}));
    pts.sort((a,b)=>a.y-b.y).forEach(p=>{c.globalAlpha=p.a;fig(c,p.x,p.y,p.col,p.ph);c.globalAlpha=1});
    const q=expo(P(lt,2.6,3.2));nb.style.opacity=q;nb.style.transform=`translateY(${(1-q)*30}px)`;rollStr(nv,'0','22',P(lt,2.7,3.6),{suf:'%'});
    const w=walk(lt,9);const mx=Math.min(1300,600+(lt-2.9)*260);M.set(mx,800+w.dy,'base',{rot:w.rot,show:lt>2.9&&lt<7.5});
    M.bub.show('덜 붐비네',lt,4.6,6.2,mx+40,650,'r');
    s.cam=CAM(lt,[[2.6,9,1400,420,1.04]])}})}
ProblemShot(0,6.667,1.5);BridgeShot(6.667,10,1.2);WaveShot(10,18.9);HomeShot(18.9,25,1);
window.STRIPKEYS=[[0,0],[1,0],[25,1]];window.STRIPVIS=t=>0;
