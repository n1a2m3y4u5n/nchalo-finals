// ===== v4x: 말랑이, odometer, clock, illustrated scenes =====
const FONT="'Noto Sans KR',sans-serif";
const MAL={};['base','thinking','discount','hurry','jam','home','yay'].forEach(n=>MAL[n]=G+'malang/'+n+'.svg');
function Bubble(parent){
  const b=el('div','',parent,{position:'absolute',left:0,top:0,display:'none',background:'#fff',border:'3px solid #191F28',borderRadius:'26px',padding:'14px 28px',fontSize:'34px',fontWeight:700,color:'#191F28',whiteSpace:'nowrap',zIndex:60});
  const tx=el('span','',b,{position:'relative',zIndex:2});
  const tail=el('div','',b,{position:'absolute',bottom:'-12px',width:'20px',height:'20px',background:'#fff',borderRight:'3px solid #191F28',borderBottom:'3px solid #191F28',transform:'rotate(45deg)'});
  return {show(text,lt,a,z,x,y,side='r'){
    const on=lt>=a&&lt<=z+0.25;b.style.display=on?'block':'none';if(!on)return;
    const pin=eo5(P(lt,a,a+0.35)),pout=eio(P(lt,z,z+0.25));
    const n=Math.ceil(text.length*P(lt,a+0.08,a+0.08+text.length*0.04));
    tx.innerHTML=text.slice(0,n)+'<span style="opacity:0">'+text.slice(n)+'</span>';
    if(side==='r'){b.style.left=(x-34)+'px';b.style.right='auto';tail.style.left='24px';tail.style.right='auto';b.style.transformOrigin='34px 100%'}
    else{b.style.left='auto';b.style.right=(1920-x-34)+'px';tail.style.right='24px';tail.style.left='auto';b.style.transformOrigin='calc(100% - 34px) 100%'}
    b.style.top=(y-14)+'px';
    b.style.transform=`translateY(-100%) translateY(${-10*pin+8*pout}px) scale(${(0.55+0.45*pin)*(1-0.15*pout)})`;b.style.opacity=pin*(1-pout)}};
}
function Mascot(parent,size=160,before){
  const w=el('div','',parent,{position:'absolute',left:0,top:0,width:size+'px',height:size+'px',transformOrigin:'50% 95%',zIndex:55,display:'none'});
  if(before)parent.insertBefore(w,before);
  const ims={};Object.keys(MAL).forEach(k=>{ims[k]=img(MAL[k],w,'',{position:'absolute',left:0,top:0,width:size+'px',height:size+'px',display:'none'})});
  let cur=null;const bub=Bubble(parent);
  return {w,bub,size,set(x,y,pose='base',o={}){const {sq=0,rot=0,op=1,flip=false,show=true}=o;
    const vis=show&&op>0.001;w.style.display=vis?'block':'none';if(!vis)return;
    if(cur!==pose){if(cur)ims[cur].style.display='none';ims[pose].style.display='block';cur=pose}
    const s2=sq+0.018*Math.sin(GT*3.4);
    w.style.transform=`translate(${x-size/2}px,${y-size*0.95}px) rotate(${rot}deg) scale(${(1+s2)*(flip?-1:1)},${1-s2})`;w.style.opacity=op}};
}
// hop with anticipation, stretch and landing squash; returns dy (up negative), sq
function hop(lt,t0,dur=0.5,h=80){let dy=0,sq=0;
  if(lt>t0-0.14&&lt<t0)sq=0.14*Math.sin(Math.PI*P(lt,t0-0.14,t0));
  else if(lt>=t0&&lt<t0+dur){const u=(lt-t0)/dur;dy=-h*4*u*(1-u);sq=-0.12*Math.sin(Math.PI*u)}
  else if(lt>=t0+dur&&lt<t0+dur+0.32){const u=P(lt,t0+dur,t0+dur+0.32);sq=0.16*Math.sin(Math.PI*u)*(1-0.5*u)}
  return {dy,sq,u:clamp((lt-t0)/dur)}}
const walk=(lt,f=9)=>({dy:-Math.abs(Math.sin(lt*f))*9,rot:Math.sin(lt*f)*4});
// odometer: per-digit slot roll between two strings
function rollStr(elm,A,B,p,o={}){const {dir=1,turns=2,suf=''}=o;const key=A+'>'+B+suf;
  if(elm._k!==key){elm._k=key;elm.innerHTML='';elm.style.display='inline-flex';elm.style.alignItems='flex-start';
    const L=Math.max(A.length,B.length),pa=A.padStart(L,' '),pb=B.padStart(L,' ');elm._cols=[];
    const nd=pb.replace(/[^0-9]/g,'').length;let di=0;
    for(let i=0;i<L;i++){const ca=pa[i],cb=pb[i];
      if(/[0-9]/.test(cb)){const c=el('span','',elm,{display:'inline-block',height:'1.15em',lineHeight:'1.15em',overflow:'hidden'});
        const s=el('span','',c,{display:'block',lineHeight:'1.15em'});s.innerHTML=Array.from({length:30},(_,k)=>k%10).join('<br>');
        const da=/[0-9]/.test(ca)?+ca:0,db=+cb;const tn=Math.min(nd-1-di,turns);di++;
        let d=db-da;if(dir>0&&d<0)d+=10;if(dir<0&&d>0)d-=10;if(d!==0||tn>0)d+=dir*10*tn;
        elm._cols.push({s,da,d,c,fade:ca===' '})}
      else{const c=el('span','',elm,{display:'inline-block',height:'1.15em',lineHeight:'1.15em'});c.textContent=cb===' '?'':cb}}
    if(suf){const c=el('span','',elm,{display:'inline-block',height:'1.15em',lineHeight:'1.15em'});c.textContent=suf}}
  const n=elm._cols.length;elm._cols.forEach((c,k)=>{const q=eio(clamp(p*1.25-k*0.25/Math.max(1,n-1)));const pos=c.da+c.d*q;const m=((pos%10)+10)%10;
    c.s.style.transform=`translateY(${-(m+10)*1.15}em)`;if(c.fade)c.c.style.opacity=Math.min(1,q*3)})}
Num=(old=>function(e){const o=old(e);const v=e.firstChild;o.roll=(a,b,p,suf='')=>rollStr(v,fmt(a),fmt(b),p,{dir:b<a?-1:1,suf});return o})(Num);

// ---------- canvas drawing ----------
function rr(c,x,y,w,h,r){c.beginPath();c.roundRect(x,y,w,h,r)}
function fig(c,x,y,col,ph=null,arm=0,s=1){const bob=ph===null?0:Math.abs(Math.sin(ph))*4;y-=bob;
  c.save();c.translate(x,y);c.scale(s*1.45,s*1.45);c.fillStyle=col;c.strokeStyle=col;c.lineCap='round';
  c.beginPath();c.arc(0,-62,10.5,0,7);c.fill();rr(c,-12,-48,24,34,11);c.fill();
  const sw=ph===null?0:Math.sin(ph)*8;c.lineWidth=8;c.beginPath();c.moveTo(-5,-16);c.lineTo(-5-sw,-2+bob);c.moveTo(5,-16);c.lineTo(5+sw,-2+bob);c.stroke();
  if(arm>0){c.lineWidth=7;c.beginPath();c.moveTo(9,-42);c.lineTo(9+10*arm,-42-30*arm);c.stroke()}
  c.restore()}
function car(c,x,y,brake,col='#8B95A1'){c.fillStyle=col;rr(c,x+28,y-20,70,26,10);c.fill();rr(c,x,y,132,42,14);c.fill();
  if(brake>0){c.fillStyle=`rgba(192,80,77,${brake})`;rr(c,x+3,y+9,11,16,4);c.fill()}}
function taxi(c,x,y){c.fillStyle='#fff';c.strokeStyle='#191F28';c.lineWidth=3;rr(c,x+34,y-22,74,28,10);c.fill();c.stroke();rr(c,x,y,150,44,14);c.fill();c.stroke();
  rr(c,x+28,y-62,94,40,10);c.fill();c.stroke();c.fillStyle='#191F28';c.font=`700 28px ${FONT}`;c.textAlign='center';c.textBaseline='middle';c.fillText('택시',x+75,y-41)}
function station(c,qx=1590){c.fillStyle='#D1D6DB';rr(c,1630,646,180,154,0);c.fill();c.fillStyle='#E5E8EB';for(let i=0;i<5;i++){c.fillRect(1640,664+i*28,160,12)}
  c.fillStyle='#191F28';rr(c,1612,622,216,26,8);c.fill();c.fillRect(1620,646,10,154);c.fillRect(1810,646,10,154);
  c.fillStyle='#1F5BFF';rr(c,1662,520,116,84,20);c.fill();c.fillStyle='#fff';c.font=`700 48px ${FONT}`;c.textAlign='center';c.textBaseline='middle';c.fillText('역',1720,564)}
function venue(c){c.fillStyle='#D1D6DB';c.beginPath();c.ellipse(310,478,236,74,0,Math.PI,0);c.fill();c.fillStyle='#E5E8EB';rr(c,74,470,472,330,30);c.fill();
  c.fillStyle='#4E5968';rr(c,378,640,124,160,16);c.fill();c.fillStyle='#4E5968';c.font=`700 36px ${FONT}`;c.textAlign='center';c.textBaseline='middle';c.fillText('공연장',290,590)}
function ground(c){c.fillStyle='#E5E8EB';c.fillRect(0,830,1920,132);c.fillStyle='#fff';for(let x=20;x<1920;x+=120)c.fillRect(x,893,60,6);c.fillStyle='#D1D6DB';c.fillRect(0,798,1920,4)}
const slotX=k=>1585-Math.floor(k/2)*42-(k%2)*21, slotY=k=>800-(k%2)*20;
function hashR(i){let x=Math.sin(i*127.1+311.7)*43758.5453;return x-Math.floor(x)}
function Canvas(R){const cv=el('canvas','',R,{position:'absolute',left:0,top:0});cv.width=1920;cv.height=1080;return cv.getContext('2d')}

// ---------- S0 opening 0-10 ----------
Shot(0,10,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'공연이 끝나면 | 모두 *역으로','도로는 막히고, 역 앞 줄은 길어집니다',{size:72});
  const cnt=el('div','',R,{position:'absolute',left:'1170px',top:'250px',textAlign:'left'});
  cnt.innerHTML='<div class="n" style="font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1"></div><div style="font-size:34px;font-weight:600;color:#4E5968;margin-top:8px">1시간 안에 역으로</div>';
  const cn=cnt.querySelector('.n');
  const M=Mascot(R,160);const N=46;
  const F=Array.from({length:N},(_,i)=>({s:0.45+i*0.082+hashR(i)*0.12,v:360+hashR(i+50)*90}));
  s.tap=[900,930];
  return lt=>{cap.update(lt,0.35);c.clearRect(0,0,1920,1080);venue(c);ground(c);station(c);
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
    s.cam=CAM(lt,[[7.0,10,900,800,1.06]])}});

// ---------- bridge 25-29: route line splits figures into the alley ----------
Shot(25,29,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'줄 대신 *2차·3차로','핫플과 숨은 핫플로 귀가 시간을 나눕니다',{size:72});
  const OUT=[4,7,10,13,16];const dest=[1060,1060,780,780,780];
  const path=[[1320,790],[1320,700],[620,700]];const PL=90+700;
  s.tap=[1060,640];
  return lt=>{cap.update(lt,0.3);c.clearRect(0,0,1920,1080);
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
    s.cam=CAM(lt,[[1.0,9,1000,640,1.05]])}});

// ---------- S7 ticket 47.5-53 ----------
Shot(47.5,53,(R,s)=>{
  const cap=Caption(R,120,180,900,'결제하면 *탑승권 하나','QR 하나로 가게마다 체크인합니다');
  const tk=el('div','card',R,{left:0,top:'540px',width:'700px',height:'300px',overflow:'visible'});
  tk.innerHTML=`<div style="position:absolute;left:44px;top:34px;font-size:28px;color:#4E5968;font-weight:600">N차로 탑승권</div>
  <div style="position:absolute;left:44px;top:76px;font-size:56px;font-weight:800;letter-spacing:-0.02em">잠실 → 강남역</div>
  <div style="position:absolute;left:44px;top:160px;font-size:30px;color:#4E5968">출발 21:30 · 귀가 00:39</div>
  <div style="position:absolute;left:44px;top:214px;font-size:28px;color:#4E5968">예약 번호 <b class="code" style="color:#191F28;font-size:40px;letter-spacing:0.08em;margin-left:10px"></b></div>
  <div class="tear" style="position:absolute;left:492px;top:18px;width:0;border-left:4px dashed #1F5BFF;height:0"></div>`;
  const qc=el('canvas','',tk,{position:'absolute',left:'520px',top:'64px',width:'160px',height:'160px'});qc.width=168;qc.height=168;const q=qc.getContext('2d');
  const scan=el('div','',tk,{position:'absolute',left:'512px',width:'176px',height:'4px',background:'#1F5BFF',top:'64px',opacity:0});
  const code=tk.querySelector('.code'),tear=tk.querySelector('.tear');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fB=clipF('book_7.0',7.0,395);const bx=Box(ph.ov,120,1860,270,265);el('div','',ph.ov,{position:'absolute',left:'723px',top:'1519px',width:'340px',height:'72px',background:'#fff'});
  const M=Mascot(R,140,ph.root);
  const G21=21,mods=[];for(let y=0;y<G21;y++)for(let x=0;x<G21;x++){const f=(a,b)=>x>=a&&x<a+7&&y>=b&&y<b+7;const fin=f(0,0)||f(14,0)||f(0,14);
    let on;if(fin){const lx=x<7?x:x-14,ly=y<7?y:y-14;on=lx==0||lx==6||ly==0||ly==6||(lx>=2&&lx<=4&&ly>=2&&ly<=4)}else on=hashR(x*31+y*7)>0.52;if(on)mods.push({x,y,r:fin?0.02*((x+y)%7):hashR(x*13+y*17+5)})}
  s.tap=[960,700];
  return lt=>{cap.update(lt,0.3);setSrc(im,fB(tmap([[0,16.4],[2.6,18.2]])(lt)));
    const p=eo(P(lt,0,0.4));ph.set(1180,45,1,0,p);bx.update(lt,0.5,2.0);
    const sl=eo5(P(lt,0.9,1.9));const tx=lerp(1120,240,sl);tk.style.left=tx+'px';tk.style.opacity=sl>0?1:0;tk.style.transform=`rotate(${-2*Math.sin(Math.PI*sl)}deg)`;
    tear.style.height=264*eio(P(lt,1.7,2.2))+'px';
    q.clearRect(0,0,168,168);q.fillStyle='#191F28';const qp=P(lt,2.0,3.1);mods.forEach(m=>{if(m.r<=qp*1.02){const a=clamp((qp*1.02-m.r)*8);q.globalAlpha=a;q.fillRect(m.x*8,m.y*8,8,8)}});q.globalAlpha=1;
    const sp=P(lt,3.2,3.9);scan.style.opacity=sp>0&&sp<1?1:0;scan.style.top=(64+168*eio(sp))+'px';
    code.textContent='NXY2VD'.slice(0,Math.floor(P(lt,2.2,2.7)*6+1e-4));
    // 말랑이 carries the ticket out, then cheers
    const w=walk(lt,11);const h=hop(lt,4.0,0.5,90);const carry=lt<2.0;
    const mx=carry?tx+90:lerp(tx+90,tx-40,eio(P(lt,2.0,2.5)));const my=(carry?900+w.dy*(sl<1?1:0):900)+h.dy;
    M.set(mx,my,lt<3.95?'base':'yay',{sq:h.sq,rot:carry&&sl<1?w.rot:0,op:eo(P(lt,0.95,1.1)),show:lt>0.95});
    M.bub.show('예약 완료',lt,4.1,5.2,mx+40,Math.min(my-140,520),'r');
    s.cam=CAM(lt,[[2.0,9,620,690,1.06]])}});

// ---------- S9 perks + 지쿠 58-64.5 ----------
Shot(58,64.5,(R,s)=>{
  const cap=Caption(R,120,200,860,'가는 길 *혜택까지 한 화면','배스킨라빈스 · 카카오 T · 지쿠, 제휴 협의 전 시연 예시');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fM=clipF('my-night_0',0,404);
  const bx=Box(ph.ov,70,330,1030,470);
  const bans=[1,2,3].map((i,k)=>{const c=el('div','card',R,{left:'120px',top:(480+k*150)+'px',width:'600px'});img(G+`hb${i}.png`,c,'',{width:'600px'});return c});
  const ct=el('div','',R,{position:'absolute',left:'120px',top:'470px'});
  ct.innerHTML='<div style="font-size:34px;color:#4E5968;font-weight:600">전원식당까지 <span class="w" style="position:relative;display:inline-block">걸어서 19분<span class="st" style="position:absolute;left:-4px;right:-4px;top:52%;height:4px;background:#1F5BFF;transform-origin:0 50%;transform:scaleX(0)"></span></span></div><div style="display:flex;align-items:baseline;gap:18px;margin-top:6px"><span style="font-size:52px;font-weight:700">킥보드</span><span class="n" style="font-size:150px;font-weight:800;color:#1F5BFF;line-height:1"></span></div>';
  const cn=ct.querySelector('.n'),st=ct.querySelector('.st');
  const NS='http://www.w3.org/2000/svg';const sc=el('div','',R,{position:'absolute',left:0,top:0,width:'220px',height:'200px'});
  sc.innerHTML=`<svg width="220" height="200" viewBox="0 0 220 200"><path d="M40 170H170L186 40" stroke="#191F28" stroke-width="9" fill="none" stroke-linecap="round" stroke-linejoin="round"/><path d="M168 40H204" stroke="#191F28" stroke-width="9" stroke-linecap="round"/><g class="w1"><circle cx="40" cy="176" r="18" fill="#fff" stroke="#191F28" stroke-width="7"/><path d="M28 176H52" stroke="#191F28" stroke-width="4"/></g><g class="w2"><circle cx="176" cy="176" r="18" fill="#fff" stroke="#191F28" stroke-width="7"/><path d="M164 176H188" stroke="#191F28" stroke-width="4"/></g></svg>`;
  const w1=sc.querySelector('.w1'),w2=sc.querySelector('.w2');
  const lines=[0,1,2].map(i=>el('div','',R,{position:'absolute',height:'5px',borderRadius:'3px',background:'#191F28',top:(880+i*22)+'px'}));
  const M=Mascot(R,130);
  return lt=>{cap.update(lt);const p=eo(P(lt,0,0.6));ph.set(1200+(1-p)*120,45,1,0,p);
    setSrc(im,fM(tmap([[0,8.4],[4.9,13.3]])(lt)));bx.update(lt,1.9);
    [0.8,0.95,1.1].forEach((d,i)=>{const q=eo5(P(lt,d,d+0.5)),o=eio(P(lt,2.9+i*0.07,3.3+i*0.07));bans[i].style.opacity=q*(1-o);bans[i].style.transform=`translate(${-180*o}px,${(1-q)*50}px)`});
    const cq=eo(P(lt,3.2,3.6));ct.style.opacity=cq;ct.style.transform=`translateY(${(1-cq)*24}px)`;st.style.transform=`scaleX(${eio(P(lt,3.6,4.0))})`;
    rollStr(cn,'19','7',eio(P(lt,3.9,5.0)),{dir:-1,turns:1,suf:'분'});
    // ride
    const u=P(lt,3.3,5.6);const e=1-Math.pow(1-u,4);const x=lerp(-260,880,e);const v=4*Math.pow(1-u,3);const lean=-6*v/4;
    const show=lt>3.3&&lt<6.6;sc.style.display=show?'block':'none';M.set(x+105,935-24,'base',{show,rot:lean,sq:u>=1?0.1*Math.sin(Math.PI*P(lt,5.6,5.9)):0});
    sc.style.transform=`translate(${x}px,${930-176}px) rotate(${lean*0.5}deg)`;const rot=e*1140/(Math.PI*18)*180/Math.PI*0.3;w1.setAttribute('transform',`rotate(${rot} 40 176)`);w2.setAttribute('transform',`rotate(${rot} 176 176)`);
    lines.forEach((l,i)=>{const L=v*(90-i*20);l.style.display=show&&L>4?'block':'none';l.style.width=L+'px';l.style.left=(x-30-L-i*10)+'px'});
    s.cam=CAM(lt,[[1.9,2.9,1420,250,1.06],[3.4,9,560,700,1.05]])}});

// ---------- S10 exit order 64.5-70.5 ----------
Shot(64.5,70.5,(R,s)=>{
  const cap=Caption(R,120,300,760,'*퇴장_순서까지 | 예약에 포함','공연장을 나서는 순서도 탑승권에 담깁니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fB=clipF('book_7.0',7.0,395);
  el('div','',ph.ov,{position:'absolute',left:'723px',top:'1519px',width:'340px',height:'72px',background:'#fff'});const bx=Box(ph.ov,60,1345,1060,95);const b2=Box(ph.ov,60,1455,1060,130,'band'),b3=Box(ph.ov,60,1615,1060,120,'band');
  const co=Callout(R);co.lab.innerHTML='<div style="font-size:31px;color:#4E5968">21:30 퇴장</div><div style="font-size:64px;font-weight:700;color:#1F5BFF;line-height:1.15">첫 번째 순서</div>';
  return lt=>{cap.update(lt);const p=eo(P(lt,0,0.6));ph.set(1200+(1-p)*120,45,1,0,p);
    setSrc(im,fB(tmap([[0,19.2],[1.2,20.1]])(lt)));
    bx.update(lt,1.4);co.update(lt,1.5,ph.pt(60,1392),[860,760]);co.lab.style.left='120px';co.lab.style.top='680px';
    b2.update(lt,3.0,3.8);b3.update(lt,3.6,5.6);
    s.cam=CAM(lt,[[1.4,9,900,720,1.06]])}});

// ---------- ending 70.5-76.5: home, shorter queue ----------
Shot(70.5,76.5,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'공연 끝에서 *집까지','역 앞 줄은 짧게, 골목은 고르게',{size:72});
  const M=Mascot(R,150);const H=[[170,'#1F5BFF'],[420,'#1F5BFF'],[670,'#1F5BFF']];
  return lt=>{cap.update(lt,0.3);c.clearRect(0,0,1920,1080);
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
    s.cam=CAM(lt,[[1.5,9,700,700,1.05]])}});

// ---------- end card 76.5-80 ----------
Shot(76.5,80,(R,s)=>{
  const box=el('div','',R,{position:'absolute',left:0,right:0,top:'380px',display:'flex',justifyContent:'center',alignItems:'center',gap:'40px'});
  box.innerHTML='<svg width="190" height="130" viewBox="0 0 190 130"><path d="M18 0h154a18 18 0 0 1 18 18v28a19 19 0 0 0 0 38v28a18 18 0 0 1-18 18H18A18 18 0 0 1 0 112V84a19 19 0 0 0 0-38V18A18 18 0 0 1 18 0z" fill="#1F5BFF"/><path d="M60 82 L130 48" stroke="#fff" stroke-width="10" stroke-linecap="round"/><circle cx="58" cy="83" r="12" fill="#fff"/><circle cx="132" cy="47" r="12" fill="#fff"/></svg><div style="font-size:170px;font-weight:800;letter-spacing:-0.04em;line-height:1">N차로</div>';
  const url=el('div','',R,{position:'absolute',left:0,right:0,top:'610px',textAlign:'center',fontSize:'52px',fontWeight:500,color:'#1F5BFF'});url.textContent='nchalo.com';
  const M=Mascot(R,180);
  return lt=>{const p=eio(P(lt,0.1,0.8));box.style.clipPath=`inset(0 ${(1-p)*100}% 0 0)`;const q=eo(P(lt,0.6,1.1));url.style.opacity=q;url.style.transform=`translateY(${(1-q)*16}px)`;
    const h=hop(lt,0.7,0.5,120);const wave=Math.sin((lt-1.4)*6)*8*P(lt,1.3,1.6);
    M.set(1450,560+h.dy+lerp(260,0,eo5(P(lt,0.5,0.75))),lt<0.95?'base':'yay',{sq:h.sq,rot:lt>1.3?wave:0,op:eo(P(lt,0.5,0.7)),show:lt>0.5})}});
