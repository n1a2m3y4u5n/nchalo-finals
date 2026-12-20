// ---------- v2 shots: real app clips ----------
let pending=[];
function setSrc(im,src){if(im._s===src)return;im._s=src;im.src=src;pending.push(im.decode().catch(()=>{}))}
const pad4=n=>String(n).padStart(4,'0');
// clip(dir,a,n): returns function ct -> frame path ; a = clip start time of extracted folder
function clipF(dir,a,n){return ct=>`cf/${dir}/${pad4(clamp(Math.round((ct-a)*30),0,n-1))}.jpg`}
function clipLayer(ph){const im=ph.layers[0];im.style.imageRendering='auto';return im}
// piecewise linear time map: [[lt,ct],...]
function tmap(pts){return lt=>{if(lt<=pts[0][0])return pts[0][1];for(let i=1;i<pts.length;i++){if(lt<=pts[i][0]){const [a,b]=[pts[i-1],pts[i]];return lerp(a[1],b[1],(lt-a[0])/(b[0]-a[0]))}}return pts[pts.length-1][1]}}
const K=3; // clip px (390 wide) -> image px (1170)

// S1 hook 0-7 (same as v1)
Shot(0,7,(R,s)=>{
  const big=el('div','',R,{position:'absolute',left:'120px',top:'250px',fontSize:'220px',fontWeight:800,letterSpacing:'-0.04em',lineHeight:1});
  const chars=[...'21:30'].map(c=>{const s=el('span','',big,{display:'inline-block'});s.textContent=c;return s});
  const cap=Caption(R,128,510,640,'공연 종료','관객의 74%가 1시간 안에 역으로 향합니다',{size:84});
  const panel=el('div','',R,{position:'absolute',left:'820px',top:'60px',width:'1040px',height:'960px',borderRadius:'28px',overflow:'hidden',background:'#eee'});
  const mc=el('div','',panel,{position:'absolute',left:0,top:0,width:'1606px',height:'1118px',transformOrigin:'0 0'});
  img(A+'cover-map-kakao-user.png',mc,'layer',{width:'1606px',height:'1118px'});
  const ST=[[111,109],[305,534],[515,284]], ORI=[130,315];
  const rings=ST.map(()=>[0,1].map(()=>Ring(mc)));
  const dots=[];for(let i=0;i<150;i++){const a=rnd()*Math.PI*2,r=40+rnd()*170;const k=rnd()<.42?0:(rnd()<.55?1:2);
    dots.push({e:el('div','dot',mc,{width:'14px',height:'14px'}),ox:ORI[0]+Math.cos(a)*r*1.3,oy:ORI[1]+Math.sin(a)*r,k,s:0.7+rnd()*4.6,d:1.3+rnd()*0.9,c:(rnd()-.5)*120})}
  return lt=>{
    let d=0.15;chars.forEach((c,i)=>{const p=eo5(P(lt,d,d+0.55));c.style.opacity=p;c.style.transform=`translateY(${(1-p)*60}px)`;d+=[0.07,0.06,0.05,0.04][i]||0.04});
    cap.update(lt,0.75);
    const k0=960/1118,k=k0*lerp(1,1.22,eio(P(lt,0,7))),fx=300,fy=330,ox=fx-(fx-62)*k0/k,oy=fy-fy*k0/k;
    mc.style.transform=`scale(${k}) translate(${-ox}px,${-oy}px)`;
    const pe=eo(P(lt,0.2,1.0));panel.style.opacity=pe;panel.style.transform=`translateX(${(1-pe)*60}px)`;
    dots.forEach(o=>{const p=P(lt,o.s,o.s+o.d);const on=lt>o.s&&p<1;o.e.style.display=on?'block':'none';if(!on)return;
      const q=eio(p),[tx,ty]=ST[o.k],x=lerp(o.ox,tx,q),y=lerp(o.oy,ty,q),dx=tx-o.ox,dy=ty-o.oy,n=Math.hypot(dx,dy)||1,b=Math.sin(Math.PI*q)*o.c;
      o.e.style.left=(x-dy/n*b-7)+'px';o.e.style.top=(y+dx/n*b-7)+'px';o.e.style.opacity=Math.min(1,p*6,(1-p)*5)*0.85});
    rings.forEach((rr,i)=>rr.forEach((r,j)=>{const per=1.1,base=1.4+i*0.2+j*per/2;const ph=lt<base?-1:base+Math.floor((lt-base)/per)*per;r.update(lt,ph,ST[i][0],ST[i][1],12,60,per)}));
  }});

// S2 AI chat 7-16 (concierge clip, 3 segments)
Shot(7,16,(R,s)=>{
  const cap=Caption(R,120,330,860,'말 한마디로 오늘 밤 코스','AI 상담이 조건을 읽고, 최적화 엔진이 코스를 짭니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);
  const fA=clipF('concierge_2.6',2.6,136),fB=clipF('concierge_8.8',8.8,48),fC=clipF('concierge_44.8',44.8,54);
  const lco=Callout(R);
  const lens=el('div','card',R,{left:'120px',top:'740px',width:'740px',height:'160px',opacity:0});
  const lim=img('',lens,'',{position:'absolute',left:0,top:(-752*740/390)+'px',width:'740px',height:(844*740/390)+'px'});
  const rp=Ripple(ph.ov);const bx=Box(ph.ov,36,2170,640,110);
  const co=Callout(R);co.lab.innerHTML='<div style="font-size:31px;color:#4E5968">막차 전에 끝나는 코스</div><div style="font-size:64px;font-weight:700;color:#1F5BFF;line-height:1.15">00:38 전 종료</div>';
  return lt=>{cap.update(lt);
    // segment A 0-4.5 typing, B 4.6-6.1 answer, C 6.2-9 final
    let src;if(lt<4.6)src=fA(2.6+lt);else if(lt<6.2)src=fB(8.8+(lt-4.6));else src=fC(44.8+(lt-6.2));setSrc(im,src);
    const p=eo(P(lt,0,0.6));ph.set(1200+(1-p)*120,45,1,0,p);
    setSrc(lim,src);const lq=eo5(P(lt,0.7,1.2))*(1-eo(P(lt,4.4,4.7)));lens.style.opacity=lq;lens.style.transform=`translateX(${(1-lq)*60}px) scale(${0.96+0.04*lq})`;
    lco.update(lt,0.75,ph.pt(40,2382),[860,820]);lco.lab.style.opacity=0;if(lt>4.4)R.querySelectorAll('svg.ovl')[0].style.opacity=1-P(lt,4.4,4.7);
    s.cam=CAM(lt,[[7.0,9.5,700,650,1.06]]);
    rp.update(lt,4.05,1026,2382,120);
    // quick flash cut between segments
    const fl=Math.max(1-Math.abs(lt-4.6)/0.08,1-Math.abs(lt-6.2)/0.08,0);ph.content.style.opacity=1-0.6*fl;
    bx.update(lt,7.0);co.update(lt,7.1,ph.pt(36,2225),[960,720]);co.lab.style.left='120px';co.lab.style.top='640px';
  }});

// S3 course cards 16-23 (home clip + hi-res cards)
Shot(16,23,(R,s)=>{
  const ph=Phone(R,['']);const im=clipLayer(ph);const fH=clipF('home_2.0',2.0,150);
  const cap=Caption(R,1400,330,480,'핫플과 숨은 핫플을 | 섞은 코스','코스마다 핫플과 숨은 핫플을 섞고 할인을 달리합니다',{size:58});
  const H=[272,280,280];let y=150;const cards=[1,2,3].map((i)=>{const c=el('div','card',R,{left:'680px',top:y+'px',width:'600px'});y+=H[i-1]*600/716+34;img(G+`hc${i}.png`,c,'',{width:'600px'});return c});
  const ul=el('div','',cards[2],{position:'absolute',left:'72px',top:'84px',height:'6px',background:'#1F5BFF',width:'0px'});
  const frame=el('div','',cards[2],{position:'absolute',inset:'0',border:'6px solid #1F5BFF',borderRadius:'26px',opacity:0});
  return lt=>{cap.update(lt,1.2);const p=eo(P(lt,0,0.6));ph.set(120-(1-p)*80,45,1,0,p);
    setSrc(im,fH(tmap([[0,2.0],[3.5,5.5]])(lt)));
    [1.6,1.75,1.85].forEach((d,i)=>{const q=eo5(P(lt,d,d+0.55));const c=cards[i];c.style.opacity=q*(i<2?lerp(1,0.45,eo(P(lt,3.4,3.8))):1);
      c.style.transform=`translate(${(1-q)*-(140-i*30)}px,0) scale(${0.95+0.05*q})`});
    ul.style.width=300*eio(P(lt,2.7,3.3))+'px';s.cam=CAM(lt,[[3.4,9,980,700,1.06]]);frame.style.opacity=eo(P(lt,3.4,3.8))}});

// S4 course map 23-29 (detail clip start + route trace)
const ROUTE=[[233,262],[205,282],[185,290],[165,300],[148,305],[135,313],[122,326],[135,313],[165,300],[205,282],[238,272],[246,244],[232,224],[216,208],[250,192],[218,166],[205,200],[180,250],[150,285],[95,310],[45,320],[0,328]];
Shot(23,29,(R,s)=>{
  const cap=Caption(R,100,360,640,'동선은 지도 한 장으로','막차 시각에서 거꾸로 출발 시각을 정합니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fD=clipF('detail_0',0,174);
  const NS='http://www.w3.org/2000/svg';const sv=document.createElementNS(NS,'svg');sv.setAttribute('width','1170');sv.setAttribute('height','2532');sv.style.position='absolute';sv.style.left=0;sv.style.top=0;ph.ov.appendChild(sv);
  const pl=document.createElementNS(NS,'polyline');pl.setAttribute('points',ROUTE.map(([x,y])=>`${x*K},${y*K}`).join(' '));
  Object.entries({fill:'none',stroke:'#1F5BFF','stroke-width':'16','stroke-linecap':'round','stroke-linejoin':'round',opacity:'0.92'}).forEach(([k,v])=>pl.setAttribute(k,v));sv.appendChild(pl);
  let L=0;for(let i=1;i<ROUTE.length;i++)L+=Math.hypot(ROUTE[i][0]-ROUTE[i-1][0],ROUTE[i][1]-ROUTE[i-1][1]);L*=K;pl.setAttribute('stroke-dasharray',L);
  const r0=Ring(ph.ov),r2=Ring(ph.ov),r3=Ring(ph.ov);
  const co=Callout(R);co.lab.innerHTML='<div style="font-size:31px;color:#4E5968">1인 결제</div><div class="n" style="font-size:80px;font-weight:700;line-height:1.1"></div>';const num=Num(co.lab.querySelector('.n'));
  return lt=>{cap.update(lt);setSrc(im,fD(0.6+Math.min(lt*0.3,1.2)));
    const zi=eio(P(lt,0.2,1.0)),zo=eio(P(lt,3.4,4.1)),z=zi*(1-zo),sc=lerp(1,1.35,z);
    const [bx,by]=ph.at(585,640,1160,470,1.35);ph.set(lerp(780,bx,z),lerp(45,by,z),sc,0,1);
    const pr=eio(P(lt,1.0,3.0));pl.setAttribute('stroke-dashoffset',L*(1-pr));pl.style.opacity=1-P(lt,3.3,3.7);
    r0.update(lt,0.95,233*K,262*K,30,110);r2.update(lt,1.0+2.0*0.22,122*K,326*K,30,110);r3.update(lt,1.0+2.0*0.62,255*K,190*K,30,110);
    co.update(lt,4.2,ph.pt(840,1572),[1340,560]);co.lab.style.left='1340px';co.lab.style.top='470px';
    num.set(fmt(lerp(17550,14250,eio(P(lt,4.4,5.4))))+'원');num.sweep(lt,5.45);s.cam=CAM(lt,[[4.2,9,1400,560,1.06]])}});

// S5 hidden hotplace voucher 29-36 (detail clip scroll -> timeline)
Shot(29,36,(R,s)=>{
  const cap=Caption(R,100,360,620,'숨은 핫플 금액권 | 25% 할인','좌석 장부가 한 가게로 몰리지 않게 합니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fD=clipF('detail_0',0,174);
  const b1=Box(ph.ov,340,1820,800,90),b2=Box(ph.ov,330,2080,820,170);
  const c1=Callout(R);c1.lab.innerHTML='<div style="font-size:56px;font-weight:700;color:#1F5BFF;line-height:1.1">숨은 핫플</div><div style="font-size:31px;color:#4E5968;margin-top:6px">전원식당 · 식당</div>';
  const c2=Callout(R);c2.lab.innerHTML='<div style="font-size:31px;color:#4E5968">금액권 <span style="text-decoration:line-through">15,000원</span></div><div style="display:flex;align-items:baseline;gap:20px"><span class="n" style="font-size:80px;font-weight:700;line-height:1.1"></span><span class="pc" style="font-size:52px;font-weight:700;color:#1F5BFF">25%</span></div>';
  const n2=Num(c2.lab.querySelector('.n')),pc=c2.lab.querySelector('.pc');
  return lt=>{cap.update(lt,0.5);ph.set(780,45,1,0,1);setSrc(im,fD(tmap([[0,4.4],[0.9,5.3]])(lt)));
    b1.update(lt,1.3);c1.update(lt,1.4,ph.pt(1140,1865),[1340,340]);c1.lab.style.left='1340px';c1.lab.style.top='290px';
    b2.update(lt,3.0);c2.update(lt,3.1,ph.pt(1150,2165),[1340,700]);c2.lab.style.left='1340px';c2.lab.style.top='610px';
    n2.set(fmt(lerp(15000,11200,eio(P(lt,3.5,4.6))))+'원');n2.sweep(lt,4.65);s.cam=CAM(lt,[[1.3,2.9,1300,330,1.06],[3.0,9,1400,680,1.07]]);const q=eo5(P(lt,4.6,5.0));pc.style.opacity=q;pc.style.display='inline-block';pc.style.transform=`translateY(${(1-q)*20}px)`}});

// S6 payment 36-44 (book clip)
Shot(36,44,(R,s)=>{
  const ph=Phone(R,['']);const im=clipLayer(ph);const fB=clipF('book_7.0',7.0,395);
  const cap=Caption(R,760,90,1060,'할인과 교통비를 한 번에','금액권 · 교통비 · 이용료를 한 장으로 결제합니다');
  const rows=[['전원식당 금액권','15,000 → 11,200원',600,130],['교통비','2,550 → 1,550원',785,115],['서비스 이용료','1,500원',975,135]];
  const bands=rows.map(r=>Box(ph.ov,0,r[2],1170,r[3],'band'));const tb=Box(ph.ov,0,1270,1170,340,'band');
  const items=rows.map((r,i)=>{const d=el('div','',R,{position:'absolute',left:'760px',top:(380+i*98)+'px',width:'980px',display:'flex',justifyContent:'space-between',alignItems:'baseline',borderBottom:'2px solid #E5E3DE',paddingBottom:'18px'});
    d.innerHTML=`<span style="font-size:34px;color:#4E5968">${r[0]}</span><span style="font-size:44px;font-weight:700">${r[1]}</span>`;return d});
  const tot=el('div','',R,{position:'absolute',left:'760px',top:'720px',width:'980px',display:'flex',justifyContent:'space-between',alignItems:'baseline'});
  tot.innerHTML='<span style="font-size:40px;font-weight:700">1인 결제</span><span class="n" style="font-size:96px;font-weight:700;letter-spacing:-0.02em"></span>';const tn=Num(tot.querySelector('.n'));
  const rp=Ripple(ph.ov);
  return lt=>{cap.update(lt);const p=eo(P(lt,0,0.6));ph.set(140-(1-p)*80,45,1,0,p);
    setSrc(im,fB(tmap([[0,8.0],[5.4,13.4],[5.6,13.5]])(lt)));
    const T=[1.0,1.9,2.8];
    items.forEach((d,i)=>{const q=eo(P(lt,T[i],T[i]+0.45));d.style.opacity=q;d.style.transform=`translateY(${(1-q)*24}px)`;bands[i].update(lt,T[i]-0.1,T[i+1]?T[i+1]-0.1:3.6)});
    tb.update(lt,3.6,5.3);
    const q=eo(P(lt,3.7,4.1));tot.style.opacity=q;tot.style.transform=`translateY(${(1-q)*24}px)`;tn.set(fmt(lerp(17550,14250,eio(P(lt,3.8,4.9))))+'원');tn.sweep(lt,4.95);s.cam=CAM(lt,[[3.7,5.3,1500,760,1.06]]);
    rp.update(lt,5.45,765,2400,180)}});

// S7 QR 44-49 (book clip tail)
Shot(44,49,(R,s)=>{
  const cap=Caption(R,120,330,860,'결제하면 탑승권 하나','QR 하나로 가게마다 체크인합니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fB=clipF('book_7.0',7.0,395);const bx=Box(ph.ov,120,1860,270,265);
  const co=Callout(R);co.lab.innerHTML='<div style="font-size:31px;color:#4E5968">예약 번호</div><div class="n" style="font-size:80px;font-weight:700;letter-spacing:0.08em;line-height:1.1"></div>';const n=Num(co.lab.querySelector('.n'));
  return lt=>{cap.update(lt,0.3);setSrc(im,fB(tmap([[0,15.6],[2.6,18.2]])(lt)));const p=eo(P(lt,0,0.4));
    const pulse=Math.sin(Math.PI*P(lt,2.4,3.0))*0.04;const [x,y]=ph.at(255,1990,1180+14+255*0.3795,45+14+1990*0.3795,1+pulse);
    ph.set(x,y,1+pulse,0,p);bx.update(lt,2.3);
    co.update(lt,2.9,ph.pt(120,1990),[960,760]);co.lab.style.left='120px';co.lab.style.top='690px';
    n.set('NXY2VD'.slice(0,Math.floor(P(lt,3.2,3.65)*6+1e-4)));n.sweep(lt,3.75);s.cam=CAM(lt,[[2.3,9,700,760,1.07]])}});

// S8 day-of 49-55 (my-night clip)
Shot(49,55,(R,s)=>{
  const cap=Caption(R,120,330,860,'막차까지 남은 시간도 실시간','실시간 도시데이터와 막차 시각으로 다시 계산합니다');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fM=clipF('my-night_0',0,404);
  const b1=Box(ph.ov,30,555,780,225),b2=Box(ph.ov,30,1030,1110,110);
  const co=Callout(R);co.lab.innerHTML='<div style="font-size:31px;color:#4E5968">출발까지</div><div style="font-size:64px;font-weight:700;color:#1F5BFF;line-height:1.15">2시간 30분</div>';
  const co2=Callout(R);co2.lab.innerHTML='<div style="font-size:31px;color:#4E5968">막차까지</div><div style="font-size:64px;font-weight:700;color:#191F28;line-height:1.15">5시간 50분</div>';
  return lt=>{cap.update(lt);const p=eo(P(lt,0,0.6));ph.set(1200+(1-p)*120,45,1,0,p);
    setSrc(im,fM(tmap([[0,0],[3.2,3.2],[6,8.4]])(lt)));
    s.cam=CAM(lt,[[0.9,3.3,1300,330,1.06]]);b1.update(lt,0.9,3.3);co.update(lt,1.0,ph.pt(30,670),[480,700]);co.lab.style.left='120px';co.lab.style.top='640px';
    b2.update(lt,2.0,3.3);co2.update(lt,2.1,ph.pt(30,1085),[480,880]);co2.lab.style.left='120px';co2.lab.style.top='820px';
    const f=1-P(lt,3.3,3.6);[co,co2].forEach(c=>{c.lab.style.opacity=Math.min(+c.lab.style.opacity,f)});R.querySelectorAll('svg.ovl').forEach(s=>s.style.opacity=f)}});

// S9 partner perks 55-63 (my-night tail + home banners)
Shot(55,63,(R,s)=>{
  const cap=Caption(R,120,220,860,'가는 길 혜택까지 한 화면','배스킨라빈스 · 카카오 T · 지쿠, 제휴 협의 전 시연 예시');
  const ph=Phone(R,['']);const im=clipLayer(ph);const fM=clipF('my-night_0',0,404);
  const bx=Box(ph.ov,70,0,1030,470);
  const bans=[1,2,3].map((i,k)=>{const c=el('div','card',R,{left:'120px',top:(520+k*160)+'px',width:'600px'});img(G+`hb${i}.png`,c,'',{width:'600px'});return c});
  return lt=>{cap.update(lt);const p=eo(P(lt,0,0.6));ph.set(1200+(1-p)*120,45,1,0,p);
    const ct=tmap([[0,8.4],[4.9,13.3]])(lt);setSrc(im,fM(ct));
    bx.el.style.top=window.ZIKU_Y+'px';bx.update(lt,2.6);s.cam=CAM(lt,[[2.6,9,1420,250,1.07]]);
    [1.2,1.45,1.65].forEach((d,i)=>{const q=eo5(P(lt,d,d+0.5));bans[i].style.opacity=q;bans[i].style.transform=`translateY(${(1-q)*50}px)`})}});
window.ZIKU_Y=330;

// S10 organizer console 63-71 (console clip)
Shot(63,71,(R,s)=>{
  const wrap=el('div','',R,{position:'absolute',left:'100px',top:'330px',width:'620px'});
  const b=el('div','big',wrap);b.innerHTML='<span class="w1">역 앞 최대 줄</span><br><span class="w2">6,047 → <span class="n" style="color:#1F5BFF"></span>명</span>';
  const sb=el('div','sub',wrap);sb.textContent='주최사 콘솔 시뮬레이션 · 관객 8,100명 입력 기준';
  const w1=b.querySelector('.w1'),w2=b.querySelector('.w2'),n=Num(b.querySelector('.n'));
  const pan=el('div','card',R,{left:'740px',top:'200px',width:'1094px',height:'684px'});
  const inner=el('div','',pan,{position:'absolute',left:0,top:0,width:'1440px',height:'900px',transform:'scale(0.7597)',transformOrigin:'0 0'});
  const im=img('',inner,'layer',{width:'1440px',height:'900px'});const fC=clipF('console-exit_4.5',4.5,333);
  const band=Box(inner,270,522,770,50,'band');const rp=Ripple(inner);
  const tm=tmap([[0,4.5],[4.0,8.5],[6.4,15.5]]);
  return lt=>{const ct=tm(lt);setSrc(im,fC(ct));
    const zz=eio(P(lt,3.3,4.0))*(1-eio(P(lt,5.0,5.6))),ks=lerp(0.7597,1.15,zz);inner.style.transform=`translate(${-zz*(650*1.15-547)}px,${-zz*(546*1.15-342)}px) scale(${ks})`;
    [w1,w2].forEach((w,i)=>{const q=eo(P(lt,0.3+i*0.1,0.8+i*0.1));w.style.opacity=q;w.style.transform=`translateY(${(1-q)*30}px)`;w.style.display='inline-block'});
    const q=eo(P(lt,0.8,1.3));sb.style.opacity=q;
    const p=eo(P(lt,0,0.6));pan.style.opacity=p;pan.style.transform=`translateX(${(1-p)*80}px)`;
    band.update(lt,3.6,4.1);n.set(fmt(lerp(6047,460,eio(P(lt,3.6,4.8)))));n.sweep(lt,4.85);
  }});

// S11 return forecast 71-76.5
Shot(71,76.5,(R,s)=>{
  const wrap=el('div','',R,{position:'absolute',left:'120px',top:'300px',width:'760px'});
  const b=el('div','big',wrap);b.innerHTML='오늘 밤 귀가 예상<br><span class="n" style="color:#1F5BFF"></span>명';
  const sb=el('div','sub',wrap);sb.textContent='직접 학습한 귀가 인원 예측 모델 · 주최사 콘솔';const n=Num(b.querySelector('.n'));
  const card=el('div','card',R,{left:'980px',top:'360px',width:'800px',padding:'40px 50px',boxSizing:'border-box'});
  const ia=img(G+'today_a.png',card,'',{width:'700px',display:'block'});const ib=img(G+'today_b.png',card,'',{width:'700px',display:'block',marginTop:'24px'});
  const bx=el('div','',card,{position:'absolute',left:'34px',top:'122px',width:'440px',height:'54px',border:'7px solid #1F5BFF',borderRadius:'18px',opacity:0});
  return lt=>{const q=eo(P(lt,0.2,0.7));b.style.opacity=q;b.style.transform=`translateY(${(1-q)*30}px)`;sb.style.opacity=eo(P(lt,0.7,1.2));
    n.set(fmt(lerp(0,1985,eio(P(lt,0.5,1.8)))));n.sweep(lt,1.85);s.cam=CAM(lt,[[1.9,9,1300,470,1.06]]);
    const p=eo(P(lt,0.1,0.7));card.style.opacity=p;card.style.transform=`translateX(${(1-p)*80}px)`;
    bx.style.opacity=eo(P(lt,1.9,2.3))}});

// S12 end 76.5-80
Shot(76.5,80,(R,s)=>{
  const box=el('div','',R,{position:'absolute',left:0,right:0,top:'380px',display:'flex',justifyContent:'center',alignItems:'center',gap:'40px'});
  box.innerHTML='<svg width="190" height="130" viewBox="0 0 190 130"><path d="M18 0h154a18 18 0 0 1 18 18v28a19 19 0 0 0 0 38v28a18 18 0 0 1-18 18H18A18 18 0 0 1 0 112V84a19 19 0 0 0 0-38V18A18 18 0 0 1 18 0z" fill="#1F5BFF"/><path d="M60 82 L130 48" stroke="#fff" stroke-width="10" stroke-linecap="round"/><circle cx="58" cy="83" r="12" fill="#fff"/><circle cx="132" cy="47" r="12" fill="#fff"/></svg><div style="font-size:170px;font-weight:800;letter-spacing:-0.04em;line-height:1">N차로</div>';
  const url=el('div','',R,{position:'absolute',left:0,right:0,top:'610px',textAlign:'center',fontSize:'52px',fontWeight:500,color:'#1F5BFF'});url.textContent='nchalo.com';
  return lt=>{const p=eio(P(lt,0.1,0.8));box.style.clipPath=`inset(0 ${(1-p)*100}% 0 0)`;const q=eo(P(lt,0.6,1.1));url.style.opacity=q;url.style.transform=`translateY(${(1-q)*16}px)`}});

window.renderAsync=async t=>{pending=[];render(t);await Promise.all(pending)};
