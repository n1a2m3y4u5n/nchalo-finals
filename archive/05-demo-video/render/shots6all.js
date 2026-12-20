window.TL6={"intro": 1, "def": 3, "problem": 4, "s1": 7, "s2a": 8, "s2b": 3, "s3": 8, "s4a": 6, "s4b": 4, "home": 3, "end": 3};
window.CAPSUB=[[2.421777777777778, 5.201777777777778, "N차로는 공연이 끝난 뒤의 2차"], [5.241777777777778, 8.671777777777777, "3차, 그리고 귀가까지 한 번에\n예약하는 앱입니다"], [9.088777777777779, 13.83077777777778, "잠실에서 야구 경기가 끝나면\n한 시간 안에 관객의 74%가 역으로"], [13.870777777777779, 17.65977777777778, "몰리지만, 근처에 남는 사람은\n100명 중 3.5명뿐입니다"], [17.977777777777778, 19.39777777777778, "먼저 취향을 고르면"], [19.43777777777778, 22.76777777777778, "직접 만든 취향 모델이 고를 때마다\n순위를 다시 매깁니다"], [22.80777777777778, 26.567777777777778, "이어서 AI 상담에 인원과 예산을\n말하듯 적으면 막차와 혼잡"], [26.607777777777777, 29.83777777777778, "귀가 경로를 따져 코스를 짜 줍니다"], [29.87777777777778, 33.29177777777778, "어떤 단계를 거쳤는지도 펼쳐\n볼 수 있습니다"], [33.53377777777778, 36.37377777777778, "추천 코스에는 숨은 핫플이 섞여\n있습니다"], [36.41377777777778, 38.22977777777778, "인기 골목은 자리가 모자라고"], [38.269777777777776, 41.888777777777776, "행사 특수는 근처 상권\n열세 곳 중 두 곳에만 돌아가지만"], [41.98377777777778, 45.03377777777778, "숨은 핫플은 자리가 남아 할인할\n여유가 있어서입니다"], [45.07377777777778, 46.73177777777778, "그 결과 잠실 추천 코스 가운데"], [46.77177777777778, 50.95377777777778, "숨은 핫플이 섞인 비율이\n17%에서 80%로 늘었습니다"], [51.31077777777778, 55.99077777777778, "귀갓길은 막차 시각에서 거꾸로 계산해\n따릉이와 걷기"], [56.03077777777778, 57.70077777777778, "지하철을 이어 줍니다"], [57.97777777777778, 62.47477777777778, "패키지가 싼 이유는 제휴 가게가\n빈자리를 채우는 대가로 20%"], [62.547777777777775, 66.47777777777776, "교통은 따릉이와 걷기를 섞어 39%를\n할인하기 때문입니다"], [66.51777777777777, 72.09277777777777, "이용료 1,500원을 내도 1인\n25,050원이 20,950원이 되고"], [72.33777777777777, 75.31477777777778, "결제 한 번이면 QR 탑승권 한 장이\n나옵니다"], [75.75577777777777, 79.49577777777776, "공연이 끝나면 배정된 순서대로\n구역별로 나눠서 나갑니다"], [79.53577777777777, 83.71077777777776, "이용률 30%를 가정한\n시뮬레이션에서는 가장 붐비는"], [83.75077777777777, 88.17677777777777, "15분 동안 역에 도착하는 인원이\n22% 줄었습니다"], [89.08877777777778, 91.70677777777777, "가는 길 혜택도 시연해 두었는데"], [91.96877777777777, 97.09777777777776, "걸어서 49분 걸리는 길을\n킥보드로 16분 만에 갈 수 있습니다"], [98.57777777777777, 103.66677777777777, "이렇게 공연이 끝난 순간부터 집에\n도착할 때까지 한 번에 이어집니다"], [104.64477777777778, 108.06377777777777, "지금 N차로닷컴에서 로그인 없이\n써 보실 수 있습니다"]];
// ===== v6three: one shared Scene3D canvas, re-parented into whichever shot uses it =====
window.S3DP=(async()=>{if(!window.Scene3D)return;const d=document.createElement('div');Object.assign(d.style,{position:'absolute',left:'0px',top:'0px',width:'1920px',height:'1080px',pointerEvents:'none'});
  window.S3DEL=d;window.S3D=await Scene3D.mount(d,{width:1920,height:1080,dsf:window.devicePixelRatio||1,background:'transparent'})})();
const EDGE='linear-gradient(to bottom,transparent 0,#000 110px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 140px),transparent 100%)';
function use3D(R,shot,t,op=1,off='',mask=EDGE){const S=window.S3D;if(!S)return false;const d=window.S3DEL;if(d.parentNode!==R)R.insertBefore(d,R.firstChild);
  d.style.opacity=op;d.style.transform=off;d.style.transformOrigin='0 0';if(d._m!==mask){d._m=mask;d.style.webkitMaskImage=mask;d.style.maskImage=mask;d.style.webkitMaskComposite='source-in';d.style.maskComposite='intersect'}d.style.display=op>0.001?'block':'none';if(op>0.001)S.render(shot,t);return true}

// ===== v6c: clip helpers, oversized cursor, chapter shot (headline overlay + visual + phone + bbox callouts) =====
let pending=[];
function setSrc(im,src){if(im._s===src)return;im._s=src;im.src=src;pending.push(im.decode().catch(()=>{}))}
const pad4=n=>String(n).padStart(4,'0');
function clipF(dir,a,n){return ct=>`cf/${dir}/${pad4(clamp(Math.round((ct-a)*30),0,n-1))}.jpg`}
function clipLayer(ph){const im=ph.layers[0];im.style.imageRendering='auto';return im}
function tmap(pts){return lt=>{if(lt<=pts[0][0])return pts[0][1];for(let i=1;i<pts.length;i++){if(lt<=pts[i][0]){const [a,b]=[pts[i-1],pts[i]];return lerp(a[1],b[1],(lt-a[0])/(b[0]-a[0]))}}return pts[pts.length-1][1]}}
const Q=1.5; // clips3 px (780 wide) -> phone image px (1170)
// oversized cursor (house arrow, white body + ink stroke), tip-targeted, enters from below, click = 0.84 squash
function Cursor(R){const c=el('div','',R,{position:'absolute',left:0,top:0,width:'96px',height:'96px',zIndex:80,transformOrigin:'21% 14%',filter:'drop-shadow(0 4px 6px rgba(0,0,0,.25))',display:'none'});
  c.innerHTML='<svg width="96" height="96" viewBox="0 0 24 24"><path d="M5 3.2 L5 19.6 L9.1 15.7 L11.9 21.6 L14.6 20.4 L11.8 14.6 L17.6 14.6 Z" fill="#fff" stroke="#191F28" stroke-width="1.4" stroke-linejoin="round"/></svg>';
  const tipX=5/24*96, tipY=3.2/24*96;
  // path: list of taps [{t,x,y}] in stage coords; cursor glides to each 0.55s before, exits down after the last
  return {update(lt,taps,tEnd){if(!taps.length){c.style.display='none';return}
    const enter=taps[0].t-0.85;if(lt<enter||lt>tEnd+0.6){c.style.display='none';return}c.style.display='block';
    let x=taps[0].x,y=1200,sc=1;
    if(lt<taps[0].t-0.05){const u=p3o(P(lt,enter,taps[0].t-0.1));x=taps[0].x;y=lerp(1220,taps[0].y,u)}
    else{let k=0;for(let i=0;i<taps.length;i++)if(lt>=taps[i].t-0.6)k=i;const a=taps[Math.max(0,k-1)],b=taps[k];
      if(k>0&&lt<b.t-0.05){const u=p3o(P(lt,b.t-0.6,b.t-0.1));x=lerp(a.x,b.x,u);y=lerp(a.y,b.y,u)}else{x=b.x;y=b.y}
      const last=taps[taps.length-1];if(lt>last.t+0.35){const u=p2i(P(lt,Math.max(last.t+0.35,tEnd-0.5),tEnd));y=lerp(last.y,1240,u);x=lerp(last.x,last.x+60,u)}
      taps.forEach(tp=>{if(lt>=tp.t&&lt<tp.t+0.32)sc=lt<tp.t+0.1?lerp(1,0.84,p2i((lt-tp.t)/0.1)):lerp(0.84,1,p2o((lt-tp.t-0.1)/0.22))})}
    c.style.transform=`translate(${Math.round(x-tipX)}px,${Math.round(y-tipY)}px) scale(${sc})`}}}
const p3o=x=>1-Math.pow(1-x,3);
// chapter shot: step line (what you're doing) + point headline (why it's good) as a kinetic overlay, data visual left, app clip right
function ChapterShot(t0,t1,ci,cfg){return Shot(t0,t1,(R,s)=>{const C=CHAPTERS[ci];
  const VR=el('div','',R,{position:'absolute',left:0,top:0,width:'1920px',height:'1080px',transform:`translateY(${cfg.vy??50}px)`});const vis=cfg.visual?cfg.visual(VR):null;
  const eng=(cfg.engine||[]).map(([t,h])=>{const d=el('div','',R,{position:'absolute',left:'96px',top:'318px',fontSize:'42px',fontWeight:700,color:'#191F28',whiteSpace:'nowrap',letterSpacing:'-0.015em',opacity:0});d.innerHTML=h.replace(/<b>/g,'<span style="color:#1F5BFF">').replace(/<\/b>/g,'</span>');return {t,d}});
  const head=el('div','',R,{position:'absolute',left:'96px',top:'170px',width:'1220px',transformOrigin:'0 0'});
  const sl=el('div','',R,{position:'absolute',left:'96px',top:'100px',fontSize:'44px',fontWeight:700,color:'#4E5968',whiteSpace:'nowrap',letterSpacing:'-0.01em'});sl.innerHTML=cfg.step;sl.style.display='none';
  const hl=KLine(head,0,cfg.head||C.head,120,{x:0,w:1220,align:'left',weight:800});
  const ph=Phone(R,['']);const im=clipLayer(ph);const PX=cfg.px||1330;
  const parts=cfg.parts.map(p=>({...p,f:clipF(p.dir,p.a,p.n||9999),tm:tmap(p.tm)}));
  parts.forEach((p,i)=>(window.CLIPMAP=window.CLIPMAP||[]).push({dir:p.dir,t0,from:p.from,to:i+1<parts.length?parts[i+1].from:t1-t0,tm:p.tm}));
  const boxes=(cfg.calls||[]).map(cl=>{const [x,y,w,h]=cl.box;const b=Box(ph.ov,x*Q-12,y*Q-12,w*Q+24,h*Q+24);return {cl,b}});
  const rp=Ripple(ph.ov);const cur=Cursor(R);const M=Mascot(R,cfg.msize||220);
  const taps=(cfg.taps||[]).map(([t,x,y])=>({t,ix:x*Q,iy:y*Q}));
  const tg=cfg.tag?txt(R,96,cfg.tagY||780,cfg.tag,32,{fontWeight:600,color:'#4E5968',opacity:0}):null;
  const v2=(cfg.v2d||[]).map(o=>{const box=el('div','',R,{position:'absolute',left:o.x+'px',top:o.y+'px',width:'900px',height:'600px',transformOrigin:'0 0',transform:`scale(${o.sc||1})`,opacity:0});return {o,box,m:(window.Anim2D&&Anim2D[o.name])?Anim2D[o.name].mount(box):null}});
  const ex=cfg.extra?cfg.extra(R):null;
  const shrinkAt=cfg.shrinkAt??1.9;s.tap=[1560,520];
  const WARP=(cfg.nom||(t1-t0))/(t1-t0);
  return LT=>{const lt=LT*WARP;
    const sq=expo(P(lt,0.0,0.5));sl.style.opacity=sq;sl.style.transform=`translateY(${Math.round((1-sq)*30)}px)`;
    hl.update(lt,0.05);const n=P(lt,shrinkAt,shrinkAt+0.75);const nn=n<0.1?0.04*p2i(n/0.1):n<0.75?0.04+0.84*eio((n-0.1)/0.65):0.88+0.12*p2o((n-0.75)/0.25);
    head.style.transform=`scale(${1-0.48*nn})`;
    const pin=cfg.phoneIn??0.1;const pe=expo(P(lt,pin,pin+0.85));let px=PX+Math.round((1-pe)*700),py=46,pk=1;
    if(cfg.camc){ph.set(px,py,1,0,1);const c=CAM(lt,cfg.camc.map(([a,b,x,y,z])=>{const [fx,fy]=ph.pt(x*Q,y*Q);return [a,b,fx,fy,z]}));if(c.k>1){pk=c.k;px=c.x-pk*(c.x-px);py=c.y-pk*(c.y-py)}}
    ph.set(px,py,pk,0,1);
    let part=parts[0];parts.forEach(p=>{if(lt>=p.from)part=p});setSrc(im,part.f(part.tm(lt)));
    const fl=parts.slice(1).reduce((m,p)=>Math.max(m,1-Math.abs(lt-p.from)/0.08),0);ph.content.style.opacity=1-0.5*Math.max(0,fl);
    if(cfg.s3d){const q=1-P(lt,cfg.s3d.to-0.5,cfg.s3d.to+0.1);if(q>0||window.S3DEL&&window.S3DEL.parentNode===R)use3D(R,cfg.s3d.shot,LT*cfg.s3d.rate,q,cfg.s3d.off||'')}
    {let vo=1;v2.forEach(({o,box,m})=>{const q=P(lt,o.from,o.from+0.3)*(1-P(lt,o.to-0.3,o.to));box.style.opacity=q;box.style.display=q>0.001?'block':'none';if(m&&q>0.001)m.render(Math.max(0,(LT-o.from/WARP))*o.rate);
      vo*=o.hide==='before'?P(lt,o.to-0.3,o.to+0.2):1-P(lt,o.from-0.3,o.from);});VR.style.opacity=vo}
    if(vis)vis.update(lt);if(ex)ex.update(lt);
    eng.forEach((e,i)=>{const nx=eng[i+1];const a=Math.max(e.t??(shrinkAt+0.45),cfg.engMin??0);const q=expo(P(lt,a,a+0.5))*(nx?1-P(lt,nx.t-0.25,nx.t):1);e.d.style.opacity=q;e.d.style.transform=`translateY(${Math.round((1-q)*20)}px)`});
    boxes.forEach(({cl,b})=>b.update(lt,cl.t,cl.end??99));
    const tp=taps.map(t=>{const [x,y]=ph.pt(t.ix,t.iy);return {t:t.t,x,y}});cur.update(lt,tp,cfg.curEnd??((t1-t0)*WARP-0.3));
    taps.forEach(t=>{if(lt>=t.t&&lt<t.t+0.7)rp.update(lt,t.t,t.ix,t.iy,150)});
    // mascot: hops in, then reacts (hops) on the beats it is given
    const e=p4o(P(lt,0.3,0.85));let h=hop(lt,0.55,0.5,130);(cfg.hops||[]).forEach(ht=>{if(lt>ht-0.2&&lt<ht+0.9)h=hop(lt,ht,0.42,70)});
    let pose=lt<0.8?'base':C.pose;(cfg.poses||[]).forEach(([pt,pp])=>{if(lt>=pt)pose=pp});
    const [mx,my]=cfg.mpos||[1180,1000];M.set(lerp(mx+320,mx,e),my+h.dy,pose,{sq:h.sq,rot:lerp(-10,0,e),show:lt>0.3});
    if(tg)tg.style.opacity=expo(P(lt,0.2,0.7));
    s.cam=cfg.cam?CAM(lt,cfg.cam):null}})}
window.renderAsync=async t=>{pending=[];render(t);await Promise.all(pending)};

function CardCrop(R,src,[cx,cy,cw,ch],x,y,k,a,poly,b=999){const w=el('div','',R,{position:'absolute',left:x+'px',top:y+'px',width:Math.round(cw*k)+'px',height:Math.round(ch*k)+'px',overflow:'hidden',borderRadius:'24px',opacity:0,transformOrigin:'50% 50%'});if(poly)w.style.clipPath='polygon('+poly.map(([px,py])=>Math.round((px-cx)*k)+'px '+Math.round((py-cy)*k)+'px').join(',')+')';
  const im=document.createElement('img');im.src=src;Object.assign(im.style,{position:'absolute',left:Math.round(-cx*k)+'px',top:Math.round(-cy*k)+'px',width:Math.round(780*k)+'px'});w.appendChild(im);
  return {update(lt){const q=expo(P(lt,a,a+0.6))*(1-P(lt,b-0.3,b));w.style.opacity=q;w.style.display=q>0.001?'block':'none';w.style.transform=`translateY(${Math.round((1-q)*40)}px) scale(${(1+0.04*P(lt,a+0.6,a+8)).toFixed(4)})`}}}

// ① chat made readable: the typed request as a big bubble, then the answer and the calc card cropped large
function ChatOverlay(R){const bub=el('div','',R,{position:'absolute',left:'96px',top:'392px',width:'1000px',boxSizing:'border-box',background:'#1F5BFF',color:'#fff',fontSize:'36px',fontWeight:700,lineHeight:1.4,borderRadius:'28px',padding:'20px 30px',opacity:0,wordBreak:'keep-all'});
  bub.textContent='둘이서 1인 3만 원, 3시간 정도, 끝나고 강남 집. 조용하고 대화하기 좋은 곳에서 가볍게 한두 잔';
  const c1=CardCrop(R,'cf/c3chat/0720.jpg',[120,340,640,156],96,580,1.35,10.9,null,13.1);
  const c2=CardCrop(R,'cf/c3chat/0942.jpg',[30,510,720,455],96,392,1.05,13.1);
  return {update(lt){const q=expo(P(lt,9.3,9.8));bub.style.opacity=q*(1-P(lt,12.8,13.1));bub.style.transform=`translateY(${Math.round((1-q)*30)}px)`;c1.update(lt);c2.update(lt)}}}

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

// ---------- S0 opening 0-10 ----------
function ProblemShot(t0,t1,sp=1){return Shot(t0,t1,(R,s)=>{
  const c=Canvas(R);
  const cap=Caption(R,100,110,900,'공연이 끝나면 | 대부분 *역으로','도로는 막히고, 역 앞 줄은 길어집니다',{size:72});
  const cnt=el('div','',R,{position:'absolute',left:'1170px',top:'250px',textAlign:'left'});
  cnt.innerHTML='<div class="n" style="font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1"></div><div style="font-size:34px;font-weight:600;color:#4E5968;margin-top:8px">1시간 안에 역으로</div>';
  const cn=cnt.querySelector('.n');const c2=el('div','',R,{position:'absolute',left:'1400px',top:'60px',textAlign:'left',opacity:0});c2.innerHTML='<div style="font-size:34px;font-weight:600;color:#4E5968">근처에 남는 사람</div><div style="font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1.05">3.5명</div><div style="font-size:34px;font-weight:600;color:#4E5968">100명 중</div>';
  const M=Mascot(R,160);const N=46;
  const F=Array.from({length:N},(_,i)=>({s:0.45+i*0.082+hashR(i)*0.12,v:360+hashR(i+50)*90}));
  s.tap=[900,930];
    return LT=>{const lt=LT*sp;cap.update(lt,0.35);if(window.S3D){(c.canvas||c).style.display='none';cnt.style.left='1480px';cnt.style.top='70px';use3D(R,'surge',Math.min(6.5,0.25+LT*0.78),1,'translate(400px,330px) scale(0.7)')}c.clearRect(0,0,1920,1080);venue(c);ground(c);station(c);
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
    const q=eo(P(lt,1.4,1.8))*(1-P(LT,4.9,5.2));{const q2=eo(P(LT,5.2,5.6));c2.style.opacity=q2;c2.style.transform=`translateY(${Math.round((1-q2)*24)}px)`}cnt.style.opacity=q;cnt.style.transform=`translateY(${(1-q)*24}px)`;rollStr(cn,'0','74',eio(P(lt,1.6,3.6)),{suf:'%'});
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
    return LT=>{const lt=LT*sp;cap.update(lt,0.3);if(window.S3D){(c.canvas||c).style.display='none';use3D(R,'home',Math.min(4.5,LT*0.75),1,'translate(60px,40px) scale(0.95)','linear-gradient(to bottom,transparent 0,transparent 300px,#000 420px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 220px),transparent 100%)')}c.clearRect(0,0,1920,1080);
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
  const M=Mascot(R,200);const hm=el('div','',R,{position:'absolute',left:'1420px',top:'90px',opacity:0});hm.innerHTML='<div style="font-size:36px;font-weight:700;color:#4E5968">집 도착</div><div style="font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1.05">23:23</div>';const H=[[170,'#1F5BFF'],[420,'#1F5BFF'],[670,'#1F5BFF']];
    return LT=>{const lt=LT*sp;cap.update(lt,0.3);{const q=eo(P(LT,1.0,1.5));hm.style.opacity=q;hm.style.transform=`translateY(${Math.round((1-q)*24)}px)`}if(window.S3D){(c.canvas||c).style.display='none';use3D(R,'home',Math.min(4.5,LT*0.75),1,'translate(60px,40px) scale(0.95)','linear-gradient(to bottom,transparent 0,transparent 300px,#000 420px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 220px),transparent 100%)')}c.clearRect(0,0,1920,1080);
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

// ===== v6 explainer layer: definition card, 4-step "how to use" strip, subtitles, end card =====
let STEPS=[['말하기',11.11],['고르기',26.67],['결제하기',48.89],['따라가기',62.22]];
// overrides v6x Strip(): top-left step strip (numbers + plain verbs), visible over the app section
function Strip(){const SG=window.SEGT;if(SG)STEPS=[['말하기',SG.s1[0]],['고르기',SG.s2a[0]],['결제하기',SG.s3[0]],['따라가기',SG.s4a[0]]];const V0=STEPS[0][1],V1=SG?SG.home[1]:91.11;const g=el('div','',stage,{position:'absolute',left:0,top:0,width:'1920px',height:'1080px',zIndex:1000,pointerEvents:'none'});
  const SB=Subs(window.CAPSUB||window.SUBLIST||[]);const PT=el('div','',stage,{position:'absolute',left:'64px',bottom:'64px',fontSize:'30px',fontWeight:600,color:'#4E5968',zIndex:1001,opacity:0,whiteSpace:'nowrap'});PT.textContent='시연 가격 · 제휴 협의 전';const PT0=SG?SG.s2a[0]+2.2:40,PT1=SG?SG.s3[1]:80;const sv=svgIn(g);const X=[96,356,616,906],Y=50;
  const base=mkS(sv,'line',{x1:X[0]+22,y1:Y,x2:X[3]+22,y2:Y,stroke:'#D1D6DB','stroke-width':4,'stroke-linecap':'round'});
  const fl=mkS(sv,'line',{x1:X[0]+22,y1:Y,x2:X[0]+22,y2:Y,stroke:'#1F5BFF','stroke-width':4,'stroke-linecap':'round'});
  const st=STEPS.map(([v],i)=>{const c=mkS(sv,'circle',{cx:X[i]+22,cy:Y,r:22,fill:'#F8F7F4',stroke:'#C9C5BC','stroke-width':4});
    const n=el('div','',g,{position:'absolute',left:X[i]+'px',top:(Y-22)+'px',width:'44px',height:'44px',lineHeight:'44px',textAlign:'center',fontSize:'26px',fontWeight:800,color:'#8B95A1'});n.textContent=i+1;
    const l=el('div','',g,{position:'absolute',left:(X[i]+56)+'px',top:(Y-21)+'px',fontSize:'32px',fontWeight:700,color:'#8B95A1',background:'#F8F7F4',paddingRight:'10px',whiteSpace:'nowrap'});l.textContent=v;return {c,n,l}});
  return t=>{SB(t);PT.style.opacity=Math.min(P(t,PT0,PT0+0.3),1-P(t,PT1-0.3,PT1));let k=-1;STEPS.forEach(([v,a],i)=>{if(t>=a)k=i});const vis=eo(P(t,V0+0.3,V0+0.8))*(1-eo(P(t,V1-0.5,V1-0.1)));g.style.opacity=vis;if(vis<=0)return;
    const fx=k<0?X[0]:X[k]+(k<3?(X[k+1]-X[k])*0.0:0);fl.setAttribute('x2',fx+22);
    st.forEach((s,i)=>{const on=i<=k,cur=i===k;const pp=cur?spring(P(t,STEPS[i][1]+0.1,STEPS[i][1]+0.7)):1;
      s.c.setAttribute('fill',on?'#1F5BFF':'#F8F7F4');s.c.setAttribute('stroke',on?'#1F5BFF':'#C9C5BC');s.c.setAttribute('r',22*(cur?(0.8+0.2*pp):1));
      s.n.style.color=on?'#fff':'#8B95A1';s.l.style.color=cur?'#191F28':(on?'#4E5968':'#8B95A1')})}}
// subtitles (captions-overlay rail): one bottom-centered line, >=1.5 s each, keep-all
function Subs(list){const g=el('div','',stage,{position:'absolute',left:0,top:0,width:'1920px',height:'1080px',zIndex:1001,pointerEvents:'none'});
  const b=el('div','',g,{position:'absolute',left:'50%',bottom:'54px',transform:'translateX(-50%)',fontSize:'40px',textAlign:'center',fontWeight:700,color:'#191F28',background:'#fff',border:'2px solid #E5E8EB',borderRadius:'16px',padding:'4px 26px',whiteSpace:'nowrap',letterSpacing:'-0.01em',lineHeight:1.3,display:'none'});
  return t=>{const c=list.find(([a,z])=>t>=a&&t<z);if(!c){b.style.display='none';return}const [a,z,s]=c;b.style.display='block';
    if(b._s!==s){b.innerHTML=s.replace(/\*(\S+)/g,'<span style="color:#1F5BFF">$1</span>').replace(/_/g,' ').replace(/\n/g,'<br>');b._s=s}
    const q=Math.min(p3o(P(t,a,a+0.25)),1-p2i(P(t,z-0.2,z)));b.style.opacity=q;b.style.transform=`translate(-50%,${Math.round((1-q)*14)}px)`}}
// definition card right after the logo
function DefShot(t0,t1){return Shot(t0,t1,(R,s)=>{
  const k1=KLine(R,250,'*N차로',96,{weight:800});
  const k2=KLine(R,420,'공연이 끝난 뒤 2차·3차·귀가를 | *한_번에_예약하는 앱',84,{weight:800});
  const M=Mascot(R,200);s.tap=[960,600];
  return lt=>{k1.update(lt,0.05);k2.update(lt,0.35);const h=hop(lt,0.9,0.45,110);const e=p4o(P(lt,0.5,1.0));
    M.set(lerp(2050,1720,e),900+h.dy,lt<1.2?'base':'yay',{sq:h.sq,rot:lerp(-12,0,e),show:lt>0.5});s.cam=CAM(lt,[[0.6,9,960,480,1.03]])}})}
function EndShot2(t0,t1){return Shot(t0,t1,(R,s)=>{const lg=Logo(R,{x0:600,y0:110,k:6,fast:1.6});
  const url=KLine(R,380,'*nchalo.com',150,{weight:800});const M=Mascot(R,190);
  const row=el('div','',R,{position:'absolute',left:'0px',top:'640px',width:'1920px',display:'flex',justifyContent:'center',alignItems:'center',gap:'40px',opacity:0});
  row.innerHTML='<div style="font-size:52px;font-weight:700;color:#191F28;white-space:nowrap">로그인 없이 바로 체험</div><img src="../../assets/qr-nchalo.png" style="width:220px;height:220px;display:block;border:2px solid #E5E8EB;border-radius:16px;background:#fff;padding:10px">';
  return lt=>{lg.update(lt);url.update(lt,1.0);{const q=p3o(P(lt,1.6,2.1));row.style.opacity=q;row.style.transform=`translateY(${Math.round((1-q)*24)}px)`}
    const h=hop(lt,1.4,0.35,100);const e=p4o(P(lt,1.1,1.7));const wave=Math.sin((lt-2.0)*6.5)*8*P(lt,1.9,2.2);M.set(lerp(2100,1660,e),620+h.dy,lt<1.75?'base':'yay',{sq:h.sq,rot:lt>1.9?wave:lerp(-14,0,e),show:lt>1.1})}})}
// captions6.json drop-in: entries keyed by clip (+ clip-relative in/out s) or by segment name (+ relative in/out s)
const CLIPDIR={'01-onboard':'c3onb','02-chat':'c3chat','03-course':'c3course','04-map':'c3map','05-price':'c3price','06-ticket':'c3ticket','07-guide':'c3guide','08-handle':'c3handle'};
const SEG0={logo:0,intro:0,definition:2*BAR,def:2*BAR,problem:3*BAR,home:38*BAR,ending:38*BAR,end:41*BAR,endcard:41*BAR,'end card':41*BAR};
function clipToGlobal(dir,ct,after){let best=null;(window.CLIPMAP||[]).forEach(m=>{if(m.dir!==dir)return;const tm=m.tm;
    for(let i=1;i<tm.length;i++){const [l0,c0]=tm[i-1],[l1,c1]=tm[i];if(c1===c0)continue;if(ct>=Math.min(c0,c1)-1e-6&&ct<=Math.max(c0,c1)+1e-6){const lt=l0+(ct-c0)/(c1-c0)*(l1-l0);
      if(lt>=m.from-1e-6&&lt<=m.to+1e-6){const g=m.t0+lt;if(g>=after-0.05&&(best===null||g<best))best=g}}}});return best}
function capsToSubs(caps){const out=[];let after=0;(caps.entries||caps).forEach(c=>{let a=null,b=null;const tx=c.text||c.caption||c.line;
    if(c.clip){const d=CLIPDIR[c.clip.replace(/\.mp4$/,'')]||c.clip;a=clipToGlobal(d,c.in??c.start,after);b=clipToGlobal(d,c.out??c.end,a??after)}
    else{const k=(c.segment||c.name||'').toLowerCase();const z=SEG0[k];if(z!==undefined){a=z+(c.in??c.start??0);b=z+(c.out??c.end)}}
    if(a===null||b===null||!tx){console.log('cap skip',JSON.stringify(c));return}if(b-a<1.5)b=a+1.5;out.push([a,b,tx]);after=b});
  out.sort((p,q)=>p[0]-q[0]);for(let i=0;i+1<out.length;i++)if(out[i][1]>out[i+1][0]-0.05)out[i][1]=out[i+1][0]-0.05;return out}
document.head.insertAdjacentHTML('beforeend','<style>.sub{font-size:38px!important;font-weight:600!important;color:#4E5968!important}</style>');

// ===== v6 timeline: segment lengths in bars (window.TL6 from timeline6.json overrides) =====
const B=BAR;
const SEGN=['intro','def','problem','s1','s2a','s2b','s3','s4a','s4b','home','end'];
const SEGB0={intro:2,def:1,problem:2,s1:7,s2a:5,s2b:5,s3:6,s4a:5,s4b:5,home:3,end:4};
const SEGB=Object.assign({},SEGB0,window.TL6||{});const S={};{let acc=0;SEGN.forEach(k=>{S[k]=[acc*B,(acc+SEGB[k])*B];acc+=SEGB[k]})}
const TOTAL=S.end[1];const NOM=k=>SEGB0[k]*B;
window.SEGT=S;
const blue=n=>`<span style="color:#1F5BFF">${n}</span>`;
IntroShot(S.intro[0],S.intro[1]);
DefShot(S.def[0],S.def[1]).tin='curve';
ProblemShot(S.problem[0],S.problem[1],2.1*NOM('problem')/(S.problem[1]-S.problem[0])).tin='scale';
// ① 말하기 (취향 예측): survey -> AI 상담
ChapterShot(S.s1[0],S.s1[1],0,{nom:NOM('s1'),vy:40,step:blue('①')+' 말하기 · 공연·인원·예산을 AI 상담에',engine:[[null,'직접 만든 <b>취향 모델</b> · 고를 때마다 갱신'],[12.9,'AI 상담이 <b>예측 모델·최적화 엔진</b>을 직접 호출']],shrinkAt:1.6,curEnd:14.4,
  parts:[{dir:'c3onb',a:18.5,from:0,tm:[[0,19.4],[6.77,26.17],[7.0,26.4]]},{dir:'c3chat',a:0,from:7.0,tm:[[7.0,3.5],[7.4,4.01],[7.6,4.4],[8.9,9.38],[9.4,10.5],[9.7,11.6],[10.3,20.0],[10.9,23.62],[11.7,25.4],[12.3,26.6],[13.0,27.67],[15.7,31.4]]}],
  taps:[[2.15,153,494],[3.65,390,494],[5.15,509,1269],[6.77,390,1576],[7.4,352,1594],[9.4,690,1594],[13.0,390,446]],
  calls:[{t:13.6,end:15.4,box:[32,513,716,449]}],
  extra:R=>ChatOverlay(R),v2d:[{name:'none',from:9.2,to:99,rate:0,x:0,y:0,sc:1,hide:'after'},{name:'taste',from:0.2,to:3.0,rate:1.9,x:60,y:500,sc:0.78,hide:'before'}],visual:R=>VisTaste(R,2.0,{tlit:[2.15,3.65,5.15]}),hops:[2.15,3.65,5.15],poses:[[6.9,'yay'],[9.6,'thinking'],[13.0,'yay']]}).tin='curve';
// ② 고르기 (숨은 핫플)
ChapterShot(S.s2a[0],S.s2a[1],1,{nom:NOM('s2a'),step:blue('②')+' 고르기 · 취향에 맞춘 2차·3차·귀가 코스 중 하나',shrinkAt:2.3,vy:20,mpos:[1185,1010],
  engine:[[0.5,'<b>숨은 핫플</b> = 덜 알려졌지만 자리가 남은 골목 가게'],[7.0,'직접 만든 <b>코스 최적화 엔진</b> · 패키지 생성 67ms']],
  parts:[{dir:'c3course',a:0,from:0,tm:[[0,2.6],[11.2,13.8]]}],
  taps:[[3.82,390,1060],[8.1,390,1232],[10.27,390,1376]],
  calls:[{t:3.2,end:5.9,box:[64,1205,652,287]},{t:9.55,end:10.2,box:[120,318,288,40]}],
  v2d:[{name:'hidden',from:0.25,to:2.35,rate:1.9,x:60,y:300,sc:0.95,hide:'before'}],visual:R=>VisHidden2(R),hops:[4.9,8.0],poses:[[2.6,'jam'],[4.9,'yay']]}).tin='curve';
// ② 고르기 (자동 교통)
ChapterShot(S.s2b[0],S.s2b[1],2,{nom:NOM('s2b'),step:blue('②')+' 고르기 · 가는 길과 귀가 교통까지 코스에',engine:[[null,'막차까지 역산하는 <b>귀가 경로 계산</b> · 외부 연계 15종']],vy:30,
  parts:[{dir:'c3course',a:0,from:0,tm:[[0,14.2],[3.0,17.3],[3.6,19.97],[5.4,20.6]]},{dir:'c3map',a:0,from:5.4,tm:[[5.4,9.0],[11.2,15.6]]}],
  taps:[[8.08,500,540],[10.5,400,460]],
  calls:[{t:3.7,end:5.3,box:[40,1314,700,175]},{t:6.5,end:8.0,box:[0,112,780,709]}],camc:[[7.6,10.6,390,844,1.12]],
  v2d:[{name:'transport',from:2.5,to:99,rate:1.4,x:60,y:380,sc:0.95,hide:'after'}],visual:R=>VisTransit(R,2.3,{modes:[['bike','따릉이 35분'],['walk','걷기 4분'],['metro','지하철 39분']],stops:['20:40 출발','21:15 1차','21:54 2차','23:23 집'],stopLabel:'종합운동장역 2호선 막차',last:'23:51',stopSub:'32분 여유 두고 거꾸로 계산',seg:1.2}),
  hops:[6.4],poses:[[6.4,'home']]}).tin='curve';
// ③ 결제하기 (더 싸게): price -> 1인 결제 -> pay -> ticket QR
ChapterShot(S.s3[0],S.s3[1],3,{nom:NOM('s3'),engMin:2.7,step:blue('③')+' 결제하기 · 결제 1번에 탑승권(QR) 1장',engine:[[0.5,'패키지로 묶어 <b>제휴 가게 할인</b> 적용'],[7.6,'가게별 <b>분산 할인</b> 자동 산정']],
  parts:[{dir:'c3price',a:0,from:0,tm:[[0,1.6],[3.6,5.2]]},{dir:'c3price',a:0,from:3.6,tm:[[3.6,21.9],[6.4,24.0],[6.95,24.35]]},{dir:'c3ticket',a:0,from:6.95,tm:[[6.95,0.0],[8.7,1.6],[10.3,3.8],[13.4,6.2]]}],
  taps:[[2.5,390,1608],[6.62,507,1600]],
  calls:[{t:0.7,end:2.3,box:[40,1006,700,156]},{t:5.4,end:6.7,box:[273,1544,467,112]},{t:11.1,end:13.2,box:[80,1097,176,176]}],camc:[[11.0,12.1,168,1185,1.45]],
  v2d:[{name:'ticket',from:11.1,to:99,rate:1.5,x:70,y:420,sc:0.9,hide:'after'}],visual:R=>VisPrice2(R,2.4),vy:0,mpos:[1150,330],hops:[5.0,6.62,10.7],poses:[[6.62,'yay']]}).tin='curve';
// ④ 따라가기 (병목 억제): ticket exit order
ChapterShot(S.s4a[0],S.s4a[1],4,{nom:NOM('s4a'),step:blue('④')+' 따라가기 · 당일 퇴장 순서대로 나와 골목 → 집',engine:[[4.0,'<b>퇴장 파동 엔진</b> · 1분 단위 대기행렬 + 선형계획']],
  camc:[[6.5,10.9,20,941,1.15]],s3d:{shot:'waves',to:4.0,rate:1.55,off:'translate(140px,150px) scale(0.9)'},phoneIn:3.7,
  parts:[{dir:'c3ticket',a:0,from:0,tm:[[0,0.3],[3.7,0.3],[11.2,1.9]]}],
  calls:[{t:4.7,end:10.8,box:[240,875,468,132]}],
  visual:R=>VisWave(R,4.3),mpos:[640,1010],hops:[6.6],poses:[[6.6,'yay']]}).tin='curve';
// ④ 따라가기 (가는 길 혜택 + 길 안내)
ChapterShot(S.s4b[0],S.s4b[1],2,{nom:NOM('s4b'),step:blue('④')+' 따라가기 · 길 안내와 가는 길 혜택까지',head:'가는 길도 | *더_빠르게',
  parts:[{dir:'c3guide',a:0,from:0,tm:[[0,14.0]]}],phoneIn:99,extra:R=>CardCrop(R,'cf/c3guide/0420.jpg',[40,860,700,225],1040,420,1.15,0.6,[[40,860],[740,860],[740,1047],[200,1047],[200,1085],[40,1085]]),tag:'시연 예시 · 제휴 협의 전',tagY:770,
  v2d:[{name:'kickboard',from:0.2,to:4.1,rate:1.25,x:60,y:290,sc:0.78,hide:'before'}],visual:R=>VisBig(R,4.1,{label:'가는 길 혜택 · 지쿠 킥보드',icon:'kick',A:'0',B:'33',suf:'분 단축',sub:'걸어서 49분 → 킥보드 16분'}),hops:[2.6,5.76],poses:[[2.7,'yay']]}).tin='curve';
HomeShot(S.home[0],S.home[1],1.3*NOM('home')/(S.home[1]-S.home[0])).tin='scale';
EndShot2(S.end[0],TOTAL).tin='curve';
window.SUBLIST=[
 [6.85,8.9,'공연이 끝나면 모두 역으로 몰려요'],[8.9,11.0,'근처 골목은 그냥 지나치죠'],
 [11.3,14.5,'먼저 좋아하는 분위기를 고르면'],[14.5,18.0,'고를수록 *추천 순위가 바뀌어요'],[18.2,21.0,'AI 상담에 공연·인원·예산을 말하면'],[21.0,24.0,'AI가 혼잡·막차까지 계산해서'],[24.0,26.5,'계산 다섯 가지를 펼쳐 볼 수 있어요'],
 [26.9,29.6,'취향에 맞춘 코스가 나와요'],[29.6,32.3,'*숨은_핫플은 덜 알려졌지만'],[32.3,35.0,'자리가 있는 골목 가게예요'],[35.0,37.6,'마음에 드는 코스를 골라요'],
 [38.0,41.0,'가는 길도 알아서 짜 줘요'],[41.0,44.4,'따릉이·걷기·지하철을 섞고'],[44.4,48.7,'막차 시간에 맞춰 거꾸로 계산해요'],
 [49.1,52.0,'코스 전체를 한 번에 결제해요'],[52.0,55.0,'1인 4,100원 아껴요'],[55.0,57.8,'결제 버튼은 한 번이면 끝'],[57.8,60.0,'결제하면 *QR_탑승권 한 장'],[60.0,62.1,'가게·교통 체크인을 한 장으로'],
 [62.4,65.2,'당일엔 *퇴장_순서대로 나와요'],[65.2,68.0,'구역별로 나가는 시간을 나눠'],[68.0,70.6,'역이 덜 붐비게 해요'],[70.6,73.2,'늦게 나가면 분산 보상도 받아요'],
 [73.5,76.3,'길 안내도 앱에서 바로'],[76.3,79.2,'가는 길 혜택으로 킥보드를 타면'],[79.2,81.8,'걷는 것보다 33분 빨라요'],[81.8,84.3,'막차까지 남은 시간도 보여 줘요'],
 [84.7,87.8,'골목에서 2차·3차를 즐기고'],[87.8,91.0,'막차 전에 편하게 집까지']];

