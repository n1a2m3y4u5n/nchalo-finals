import io,re
def rw(f,pairs):
    s=io.open(f,encoding='utf-8').read()
    for a,b in pairs:
        assert a in s,(f,a[:70]);s=s.replace(a,b,1)
    io.open(f,'w',encoding='utf-8').write(s)
# 8: tap = solid blue dot, larger
rw('build6.py',[("# overlay marks crossfade","C(\"d=el('div','rip',parent,{background:'#191F28'});\",\"d=el('div','rip',parent,{background:'#1F5BFF'});\")\nC(\"dr=34*(1-0.25*Math.sin(Math.PI*q));\",\"dr=50*(1-0.2*Math.sin(Math.PI*q));\")\nC(\"opacity:.16*(1-P(lt,t0+0.2,t0+0.45))\",\"opacity:.8*(1-P(lt,t0+0.25,t0+0.55))\")\n# overlay marks crossfade")])
# CardCrop fade-out end
rw('v6c.js',[
("function CardCrop(R,src,[cx,cy,cw,ch],x,y,k,a,poly){","function CardCrop(R,src,[cx,cy,cw,ch],x,y,k,a,poly,b=999){"),
("return {update(lt){const q=expo(P(lt,a,a+0.6));w.style.opacity=q;","return {update(lt){const q=expo(P(lt,a,a+0.6))*(1-P(lt,b-0.3,b));w.style.opacity=q;w.style.display=q>0.001?'block':'none';"),
])
io.open('v6c.js','a',encoding='utf-8').write("""
// ① chat made readable: the typed request as a big bubble, then the answer and the calc card cropped large
function ChatOverlay(R){const bub=el('div','',R,{position:'absolute',left:'96px',top:'392px',width:'1000px',boxSizing:'border-box',background:'#1F5BFF',color:'#fff',fontSize:'36px',fontWeight:700,lineHeight:1.4,borderRadius:'28px',padding:'20px 30px',opacity:0,wordBreak:'keep-all'});
  bub.textContent='둘이서 1인 3만 원, 3시간 정도, 끝나고 강남 집. 조용하고 대화하기 좋은 곳에서 가볍게 한두 잔';
  const c1=CardCrop(R,'cf/c3chat/0720.jpg',[120,340,640,156],96,580,1.35,10.9,null,13.1);
  const c2=CardCrop(R,'cf/c3chat/0942.jpg',[30,510,720,455],96,560,0.8,13.1);
  return {update(lt){const q=expo(P(lt,9.3,9.8));bub.style.opacity=q;bub.style.transform=`translateY(${Math.round((1-q)*30)}px)`;c1.update(lt);c2.update(lt)}}}
""")
t=io.open('shots6main.js',encoding='utf-8').read()
i=t.index("ChapterShot(S.s1[0]")
t=t[:i]+t[i:].replace("v2d:[{name:'taste',","extra:R=>ChatOverlay(R),v2d:[{name:'none',from:9.2,to:99,rate:0,x:0,y:0,sc:1,hide:'after'},{name:'taste',",1)
# 5: motion on -22% hold
i=t.index("ChapterShot(S.s4a[0]")
t=t[:i]+t[i:].replace("s3d:{shot:'waves'","camc:[[6.5,10.9,474,941,1.22]],s3d:{shot:'waves'",1)
io.open('shots6main.js','w',encoding='utf-8').write(t)
# v6c: v2d with unknown name (no Anim2D) must still hide VR -> already handled (m null). ok
# 5 label, 6 total emphasis
rw('v6vis.js',[
("역 최대 혼잡 15분 도착 인원</div>","역에 몰리는 인원 · 최대 혼잡 15분 도착</div>"),
])
s=io.open('v6vis.js',encoding='utf-8').read()
a="rise(tot,lt,a+3.7);"
assert a in s
s=s.replace(a,"rise(tot,lt,a+3.7);tot.style.transformOrigin='0 50%';tot.style.transform+=` scale(${(1+0.07*Math.sin(Math.PI*P(lt,a+7.2,a+8.2))).toFixed(4)})`;",1)
io.open('v6vis.js','w',encoding='utf-8').write(s)
# 4: problem 3.5명 ; 7: home 23:23
rw('v6ill.js',[
("  const cn=cnt.querySelector('.n');",
 "  const cn=cnt.querySelector('.n');const c2=el('div','',R,{position:'absolute',left:'1400px',top:'60px',textAlign:'left',opacity:0});c2.innerHTML='<div style=\"font-size:34px;font-weight:600;color:#4E5968\">근처에 남는 사람</div><div style=\"font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1.05\">3.5명</div><div style=\"font-size:34px;font-weight:600;color:#4E5968\">100명 중</div>';"),
("const q=eo(P(lt,1.4,1.8));cnt.style.opacity=q;",
 "const q=eo(P(lt,1.4,1.8))*(1-P(LT,4.9,5.2));{const q2=eo(P(LT,5.2,5.6));c2.style.opacity=q2;c2.style.transform=`translateY(${Math.round((1-q2)*24)}px)`}cnt.style.opacity=q;"),
("const M=Mascot(R,150);const H=[[170,'#1F5BFF']","const M=Mascot(R,200);const hm=el('div','',R,{position:'absolute',left:'1420px',top:'90px',opacity:0});hm.innerHTML='<div style=\"font-size:36px;font-weight:700;color:#4E5968\">집 도착</div><div style=\"font-size:150px;font-weight:800;color:#1F5BFF;letter-spacing:-0.03em;line-height:1.05\">23:23</div>';const H=[[170,'#1F5BFF']"),
("return LT=>{const lt=LT*sp;cap.update(lt,0.3);",
 "return LT=>{const lt=LT*sp;cap.update(lt,0.3);{const q=eo(P(LT,1.0,1.5));hm.style.opacity=q;hm.style.transform=`translateY(${Math.round((1-q)*24)}px)`}"),
])
# 1: end card
s=io.open('v6steps.js',encoding='utf-8').read()
i=s.index('function EndShot2');j=s.index('\n// captions6.json',i)
s=s[:i]+"""function EndShot2(t0,t1){return Shot(t0,t1,(R,s)=>{const lg=Logo(R,{x0:600,y0:110,k:6,fast:1.6});
  const url=KLine(R,380,'*nchalo.com',150,{weight:800});const M=Mascot(R,190);
  const row=el('div','',R,{position:'absolute',left:'0px',top:'640px',width:'1920px',display:'flex',justifyContent:'center',alignItems:'center',gap:'40px',opacity:0});
  row.innerHTML='<div style="font-size:52px;font-weight:700;color:#191F28;white-space:nowrap">로그인 없이 바로 체험</div><img src="../../assets/qr-nchalo.png" style="width:220px;height:220px;display:block;border:2px solid #E5E8EB;border-radius:16px;background:#fff;padding:10px">';
  return lt=>{lg.update(lt);url.update(lt,1.0);{const q=p3o(P(lt,1.6,2.1));row.style.opacity=q;row.style.transform=`translateY(${Math.round((1-q)*24)}px)`}
    const h=hop(lt,1.4,0.35,100);const e=p4o(P(lt,1.1,1.7));const wave=Math.sin((lt-2.0)*6.5)*8*P(lt,1.9,2.2);M.set(lerp(2100,1660,e),620+h.dy,lt<1.75?'base':'yay',{sq:h.sq,rot:lt>1.9?wave:lerp(-14,0,e),show:lt>1.1})}})}"""+s[j:]
io.open('v6steps.js','w',encoding='utf-8').write(s)
# 2: intro to 1 bar, shift VO and subs
m=io.open('mk6.py',encoding='utf-8').read()
a="S={};acc=0"
assert a in m
m=m.replace(a,"SHIFT=0.0\nif os.environ.get('INTRO1'): SHIFT=(TL['intro']-1)*B; TL['intro']=1\n"+a,1)
a="pre='window.TL6='"
m=m.replace(a,"subs=[[x-SHIFT,y-SHIFT,z] for x,y,z in subs]\n"+a,1)
a="if os.path.exists(vo): env['VO']=os.path.abspath(vo)"
assert a in m
m=m.replace(a,"""if os.path.exists(vo):
    if SHIFT>0:
        import wave
        w=wave.open(vo,'rb');p=w.getparams();w.readframes(int(round(SHIFT*p.framerate)));rest=w.readframes(p.nframes);w.close()
        o=wave.open('vo_shift.wav','wb');o.setparams(p);o.writeframes(rest);o.close();vo='vo_shift.wav'
    env['VO']=os.path.abspath(vo)""",1)
io.open('mk6.py','w',encoding='utf-8').write(m)
print('ok')
