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
    M.bub.show('덜 붐비네',lt,4.6,6.2,mx+40,705,'r');
    s.cam=CAM(lt,[[2.6,9,1400,420,1.04]])}})}
