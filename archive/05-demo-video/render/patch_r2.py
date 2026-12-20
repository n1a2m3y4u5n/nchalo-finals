import io
def rw(f,pairs):
    s=io.open(f,encoding='utf-8').read()
    for a,b in pairs:
        assert a in s,(f,a[:70]);s=s.replace(a,b)
    io.open(f,'w',encoding='utf-8').write(s)
# 4: no clip at world box
rw('build6.py',[(".rip,.ring{filter:opacity(var(--of,1))}\\n.shot{overflow:hidden}\")",".rip,.ring{filter:opacity(var(--of,1))}\\n.shot{overflow:visible}\")")])
# 3D: transform origin, mask, edge fade
rw('v6three.js',[
("function use3D(R,shot,t,op=1,off=''){","const EDGE='linear-gradient(to bottom,transparent 0,#000 110px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 140px),transparent 100%)';\nfunction use3D(R,shot,t,op=1,off='',mask=EDGE){"),
("d.style.opacity=op;d.style.transform=off;","d.style.opacity=op;d.style.transform=off;d.style.transformOrigin='0 0';if(d._m!==mask){d._m=mask;d.style.webkitMaskImage=mask;d.style.maskImage=mask;d.style.webkitMaskComposite='source-in';d.style.maskComposite='intersect'}"),
])
HOMEMASK="linear-gradient(to bottom,transparent 0,transparent 300px,#000 420px,#000 calc(100% - 70px),transparent 100%),linear-gradient(to right,transparent 0,#000 90px,#000 calc(100% - 220px),transparent 100%)"
rw('v6ill.js',[
("'공연이 끝나면 | 모두 *역으로'","'공연이 끝나면 | 대부분 *역으로'"),
("use3D(R,'surge',Math.min(6.5,0.25+LT*0.78))","use3D(R,'surge',Math.min(6.5,0.25+LT*0.78),1,'translate(400px,330px) scale(0.7)')"),
("use3D(R,'home',Math.min(4.5,LT*0.75),1,'translate(130px,150px)')","use3D(R,'home',Math.min(4.5,LT*0.75),1,'translate(60px,40px) scale(0.95)','"+HOMEMASK+"')"),
])
# 11: drop the small step line; 1: engine after headline settles
rw('v6c.js',[
("sl.innerHTML=cfg.step;","sl.innerHTML=cfg.step;sl.style.display='none';"),
("const a=e.t??(shrinkAt+0.45);","const a=Math.max(e.t??(shrinkAt+0.45),cfg.engMin??0);"),
])
# 10, 7: labels and formula
rw('v6vis.js',[
("베이지안 갱신 + MMR 다양성';const fm=txt(R,96,R0+3*RH+8,'',30,{fontFamily:'\"Consolas\",\"D2Coding\",monospace',fontWeight:500,color:'#6B7684'});",
 "베이지안 갱신 + 다양성 보정';const fm=txt(R,96,R0+3*RH+8,'',30,{fontFamily:'\"Consolas\",\"D2Coding\",monospace',fontWeight:600,color:'#4E5968'});"),
("c.fillStyle='#8B95A1';c.fillText('한 번에 퇴장',","c.fillStyle='#4E5968';c.fillText('한 번에 퇴장',"),
("const fn=txt(R,96,Y0+4*RH+142,'시연 가격 · 제휴 협의 전',28,{fontWeight:500,color:'#8B95A1'});","const fn=txt(R,96,Y0+4*RH+142,'',28,{fontWeight:500,color:'#8B95A1'});"),
])
s=io.open('v6vis.js',encoding='utf-8').read()
i=s.index('function VisPrice2');j=s.index('\nfunction',i+10) if '\nfunction' in s[i+10:] else len(s)
blk=s[i:j]
import re
blk2=blk.replace("#8B95A1","#4E5968").replace("#6B7684","#4E5968")
s=s[:i]+blk2+s[j:]
io.open('v6vis.js','w',encoding='utf-8').write(s)
# 12 subtitles up; 6 persistent demo-price tag (stage level); end card QR
rw('v6steps.js',[
("left:'50%',bottom:'8px',transform:'translateX(-50%)',fontSize:'40px'","left:'50%',bottom:'54px',transform:'translateX(-50%)',fontSize:'40px'"),
("  const SB=Subs(window.CAPSUB||window.SUBLIST||[]);",
 "  const SB=Subs(window.CAPSUB||window.SUBLIST||[]);const PT=el('div','',stage,{position:'absolute',right:'64px',bottom:'64px',fontSize:'30px',fontWeight:600,color:'#4E5968',zIndex:1001,opacity:0,whiteSpace:'nowrap'});PT.textContent='시연 가격 · 제휴 협의 전';const PT0=SG?SG.s2a[0]+2.2:40,PT1=SG?SG.s3[1]:80;"),
("  return t=>{SB(t);","  return t=>{SB(t);PT.style.opacity=Math.min(P(t,PT0,PT0+0.3),1-P(t,PT1-0.3,PT1));"),
("const url=KLine(R,640,'*nchalo.com · 로그인 없이 바로',64,{weight:700});const M=Mascot(R,210);",
 "const url=KLine(R,640,'*nchalo.com · 로그인 없이 바로',64,{weight:700});const M=Mascot(R,210);\n  const qr=el('div','',R,{position:'absolute',left:'1410px',top:'610px',width:'260px',textAlign:'center',opacity:0});qr.innerHTML='<img src=\"../../assets/qr-nchalo.png\" style=\"width:200px;height:200px;display:block;margin:0 auto;border:2px solid #E5E8EB;border-radius:16px;background:#fff;padding:10px\"><div style=\"font-size:30px;font-weight:700;color:#4E5968;margin-top:12px\">로그인 없이 바로 체험</div>';"),
("return lt=>{lg.update(lt);url.update(lt,1.2);","return lt=>{lg.update(lt);url.update(lt,1.2);{const q=p3o(P(lt,1.8,2.3));qr.style.opacity=q;qr.style.transform=`translateY(${Math.round((1-q)*24)}px)`}"),
])
# 7: copy
rw('shots6main.js',[
("'직접 만든 <b>머신러닝</b> 취향 모델 · 고를 때마다 학습'","'직접 만든 <b>취향 모델</b> · 고를 때마다 갱신'"),
("시간창 오리엔티어링 67ms","패키지 생성 67ms"),
("실시간 교통 API 15종","외부 연계 15종"),
])
rw('anim2d/hidden.js',[("hot(10, '핫플', '대기 50분'); hot(285, '핫플', '대기 40분');","hot(10, '핫플', ''); hot(285, '핫플', '');")])
print('ok')
