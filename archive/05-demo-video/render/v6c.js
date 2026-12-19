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
