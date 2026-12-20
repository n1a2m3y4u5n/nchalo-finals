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
