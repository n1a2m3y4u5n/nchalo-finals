m=open('shots6main.js',encoding='utf8').read()
hdr="""// ===== v6 timeline: segment lengths in bars (window.TL6 from timeline6.json overrides) =====
const B=BAR;
const SEGN=['intro','def','problem','s1','s2a','s2b','s3','s4a','s4b','home','end'];
const SEGB0={intro:2,def:1,problem:2,s1:7,s2a:5,s2b:5,s3:6,s4a:5,s4b:5,home:3,end:4};
const SEGB=Object.assign({},SEGB0,window.TL6||{});const S={};{let acc=0;SEGN.forEach(k=>{S[k]=[acc*B,(acc+SEGB[k])*B];acc+=SEGB[k]})}
const TOTAL=S.end[1];const NOM=k=>SEGB0[k]*B;
window.SEGT=S;
"""
a=m.index('const blue=')
m=hdr+m[a:]
rep=[("IntroShot(0,2*B);","IntroShot(S.intro[0],S.intro[1]);"),
 ("DefShot(2*B,3*B)","DefShot(S.def[0],S.def[1])"),
 ("ProblemShot(3*B,5*B,2.1)","ProblemShot(S.problem[0],S.problem[1],2.1*NOM('problem')/(S.problem[1]-S.problem[0]))"),
 ("ChapterShot(5*B,12*B,0,{","ChapterShot(S.s1[0],S.s1[1],0,{nom:NOM('s1'),"),
 ("ChapterShot(12*B,17*B,1,{","ChapterShot(S.s2a[0],S.s2a[1],1,{nom:NOM('s2a'),"),
 ("ChapterShot(17*B,22*B,2,{","ChapterShot(S.s2b[0],S.s2b[1],2,{nom:NOM('s2b'),"),
 ("ChapterShot(22*B,28*B,3,{","ChapterShot(S.s3[0],S.s3[1],3,{nom:NOM('s3'),"),
 ("ChapterShot(28*B,33*B,4,{","ChapterShot(S.s4a[0],S.s4a[1],4,{nom:NOM('s4a'),"),
 ("ChapterShot(33*B,38*B,2,{","ChapterShot(S.s4b[0],S.s4b[1],2,{nom:NOM('s4b'),"),
 ("HomeShot(38*B,41*B,1.3)","HomeShot(S.home[0],S.home[1],1.3*NOM('home')/(S.home[1]-S.home[0]))"),
 ("EndShot2(41*B,100)","EndShot2(S.end[0],TOTAL)"),
 ("visual:R=>VisPrice(R,2.4,{orig:'25,050',pkg:'20,950',l1:'가게별 정가 · 1인',l2:'N차로 패키지 · 1인',extra:'16% 할인 · 1인 4,100원 아껴요'})","visual:R=>VisPrice2(R,2.4),vy:0"),
 ("engine:[[null,'가게별 <b>분산 할인</b> 자동 산정']],","engine:[[0.5,'패키지로 묶어 <b>제휴 가게 할인</b>을 받아요'],[7.6,'가게별 <b>분산 할인</b> 자동 산정']],"),
]
for x,y in rep:
    assert x in m, x; m=m.replace(x,y)
open('shots6main.js','w',encoding='utf8').write(m); print('ok')
