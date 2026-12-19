// ===== v6three: one shared Scene3D canvas, re-parented into whichever shot uses it =====
window.S3DP=(async()=>{if(!window.Scene3D)return;const d=document.createElement('div');Object.assign(d.style,{position:'absolute',left:'0px',top:'0px',width:'1920px',height:'1080px',pointerEvents:'none'});
  window.S3DEL=d;window.S3D=await Scene3D.mount(d,{width:1920,height:1080,dsf:window.devicePixelRatio||1,background:'transparent'})})();
const EDGE='linear-gradient(to bottom,transparent 0,#000 110px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 140px),transparent 100%)';
function use3D(R,shot,t,op=1,off='',mask=EDGE){const S=window.S3D;if(!S)return false;const d=window.S3DEL;if(d.parentNode!==R)R.insertBefore(d,R.firstChild);
  d.style.opacity=op;d.style.transform=off;d.style.transformOrigin='0 0';if(d._m!==mask){d._m=mask;d.style.webkitMaskImage=mask;d.style.maskImage=mask;d.style.webkitMaskComposite='source-in';d.style.maskComposite='intersect'}d.style.display=op>0.001?'block':'none';if(op>0.001)S.render(shot,t);return true}
