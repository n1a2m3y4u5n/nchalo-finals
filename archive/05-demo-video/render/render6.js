
shots.sort((a,b)=>a.t0-b.t0);
// seams (cut-the-curve / seam-craft): curve = default LEFT boundary, iris = zoom-through from a tap, scale = zoom-through,
// rack = rack-focus blur-cut on the same surface, line = blue spine wipe (moves LEFT with the current)
const TIN=window.TIN6||{};
shots.forEach(s=>s.tin=s.tin||TIN[s.t0]||'curve');
const LB=el('div','',world,{position:'absolute',top:0,left:0,width:'14px',height:'1080px',background:'#1F5BFF',zIndex:900,display:'none'});
const SC=k=>`translate(${960*(1-k)}px,${540*(1-k)}px) scale(${k})`;
// u = raw progress through the seam window [0,1]; returns wrapper props
function tr(type,u,dir,src){
  if(type==='curve'){const c=0.5;
    if(dir==='out'){if(u>=c)return {op:0};const k=u/c;return {tf:`translateX(${-230*p4i(k)}px)`,op:1-Math.min(1,k/0.97),blur:10*k}}
    if(u<c)return {op:0};const k=(u-c)/(1-c);return {tf:`translateX(${230*(1-p4o(k))}px)`,op:0.35+0.65*p4o(k),blur:10*(1-p4o(k))}}
  if(type==='scale'){const c=0.33;
    if(dir==='out'){if(u>=c)return {op:0};const k=u/c;return {tf:SC(1+0.2*p3i(k)),op:1-0.85*k,zb:18*p3i(k)}}
    if(u<c)return {op:0};const k=expo((u-c)/(1-c));return {tf:SC(0.75+0.25*k),op:0.15+0.85*k,zb:18*(1-k)}}
  if(type==='iris'){
    if(dir==='out'){const k=Math.min(1,u/0.7);return {tf:SC(1+0.2*p3i(k)),zb:18*p3i(k)}}
    const [x,y]=src.tap||[960,540];const k=expo(u);return {clip:`circle(${2300*k}px at ${x}px ${y}px)`,tf:SC(0.82+0.18*k)}}
  if(type==='rack'){const c=0.4;
    if(dir==='out'){if(u>=c)return {op:0};const k=p2i(u/c);return {tf:SC(1+0.04*k),zb:10*k}}
    if(u<c)return {op:0};const k=p2o((u-c)/(1-c));return {tf:SC(1.04-0.04*k),zb:10*(1-k)}}
  if(type==='line'){const p=eio(u);if(dir==='in'){LB.style.display='block';LB.style.transform=`translateX(${1920*(1-p)-7}px)`;return {clip:`inset(0 0 0 ${100*(1-p)}%)`}}return {tf:`translateX(${-220*p}px)`}}
  return {}}
const STRIP=Strip();
window.render=function(t){GT=t;LB.style.display='none';
  shots.forEach((s,i)=>{const nx=shots[i+1];const vis=t>=s.t0&&(nx?t<nx.t0+TR:t<=DUR+0.01);
    s.root.style.display=vis?'block':'none';s.root.style.zIndex=i;if(!vis)return;
    const lt=t-s.t0;SP=clamp(lt/(s.t1-s.t0));s.cam=null;s.update(lt);
    let tf='',clip='none',blur=0,zb=0,op=1;
    const add=r=>{if(r.tf)tf+=' '+r.tf;if(r.clip)clip=r.clip;if(r.blur)blur=Math.max(blur,r.blur);if(r.zb)zb=Math.max(zb,r.zb);if(r.op!==undefined)op*=r.op};
    if(i>0&&lt<TR)add(tr(s.tin,lt/TR,'in',shots[i-1]));
    if(nx&&t>=nx.t0)add(tr(nx.tin,(t-nx.t0)/TR,'out',s));
    if(s.cam&&s.cam.k>1){const {x,y,k}=s.cam;tf+=` translate(${x*(1-k)}px,${y*(1-k)}px) scale(${k})`}
    {const of=(i>0?P(lt,TR,TR+0.2):1)*(nx?1-P(t,nx.t0-0.2,nx.t0):1);s.root.style.setProperty('--of',of.toFixed(3))}
    s.root.style.transformOrigin='0 0';s.root.style.transform=tf;s.root.style.clipPath=clip;s.root.style.opacity=op;
    if(zb>0.3)s.root.style.filter=`blur(${zb.toFixed(2)}px)`;
    else if(blur>0.3){const g=blurs[(nx&&t>=nx.t0)?1:0];g.setAttribute('stdDeviation',`${blur} 0`);s.root.style.filter=`url(#${g.parentNode.id})`}else s.root.style.filter='none'});
  STRIP(t,window.STRIPKEYS,window.STRIPVIS)};
