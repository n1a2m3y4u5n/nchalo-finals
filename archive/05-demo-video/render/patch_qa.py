import re,io
def rw(f,pairs):
    s=io.open(f,encoding='utf-8').read()
    for a,b in pairs:
        assert a in s,(f,a[:60]);s=s.replace(a,b)
    io.open(f,'w',encoding='utf-8').write(s)
# ChapterShot: camc (clip-px focal keys) + persistent tag
rw('v6c.js',[
("    s.cam=cfg.cam?CAM(lt,cfg.cam):null}})}",
 "    if(tg)tg.style.opacity=expo(P(lt,0.2,0.7));\n    s.cam=cfg.camc?CAM(lt,cfg.camc.map(([a,b,x,y,z])=>{const [px,py]=ph.pt(x*Q,y*Q);return [a,b,px,py,z]})):cfg.cam?CAM(lt,cfg.cam):null}})}"),
("  const shrinkAt=cfg.shrinkAt??1.9;",
 "  const tg=cfg.tag?txt(R,96,cfg.tagY||780,cfg.tag,32,{fontWeight:600,color:'#4E5968',opacity:0}):null;\n  const shrinkAt=cfg.shrinkAt??1.9;"),
])
rw('v6x.js',[("고를수록 정확해지는 | *취향_순위","고를수록 내게 맞춰지는 | *취향_순위")])
rw('v6vis.js',[
("const tl=txt(R,96,318,'고른 취향',30,{color:'#6B7684',fontWeight:600});",
 "const tl=txt(R,96,452,'취향 모델 점수 (예시)',30,{color:'#4E5968',fontWeight:600});"),
("const R0=470,RH=128;","const R0=500,RH=120;"),
("<div style=\"font-size:30px;font-weight:500;color:#8B95A1;margin-top:6px\">이용률 30% 시뮬레이션</div>",
 "<div style=\"font-size:32px;font-weight:600;color:#4E5968;margin-top:6px\">이용률 30% 시뮬레이션 · 순응 75% 가정</div>"),
("<div style=\"font-size:30px;font-weight:600;color:#6B7684;margin-top:10px;white-space:normal;width:640px\">숨은 핫플 섞인 코스 · 잠실 · 엔진 추천 표본 30개</div>",
 "<div style=\"font-size:34px;font-weight:700;color:#191F28;margin-top:10px;white-space:normal;width:680px\">잠실 · 숨은 핫플 섞인 코스 비율</div><div style=\"font-size:28px;font-weight:600;color:#4E5968;margin-top:4px\">엔진 추천 표본 30개</div>"),
])
# shots: s1 vy, s3 payment-loading cut + QR punch, s2b map push, s4b sheet push + partner tag
rw('shots6main.js',[
("{nom:NOM('s1'),vy:70,","{nom:NOM('s1'),vy:40,"),
("{dir:'c3price',a:0,from:3.6,tm:[[3.6,21.9],[6.4,24.0],[7.2,24.62],[7.8,25.3]]},{dir:'c3ticket',a:0,from:7.8,tm:[[7.8,0.0],[9.3,1.6],[10.6,3.8],[13.4,6.2]]}]",
 "{dir:'c3price',a:0,from:3.6,tm:[[3.6,21.9],[6.4,24.0],[6.95,24.35]]},{dir:'c3ticket',a:0,from:6.95,tm:[[6.95,0.0],[8.7,1.6],[10.3,3.8],[13.4,6.2]]}]"),
("calls:[{t:0.7,end:2.3,box:[40,1006,700,156]},{t:5.4,end:6.7,box:[273,1544,467,112]},{t:10.7,end:13.2,box:[80,1097,176,176]}],",
 "calls:[{t:0.7,end:2.3,box:[40,1006,700,156]},{t:5.4,end:6.7,box:[273,1544,467,112]},{t:10.7,end:13.2,box:[80,1097,176,176]}],camc:[[10.6,11.8,168,1185,1.8]],"),
("calls:[{t:3.7,end:5.3,box:[40,1314,700,175]},{t:6.5,end:8.0,box:[0,112,780,709]}],",
 "calls:[{t:3.7,end:5.3,box:[40,1314,700,175]},{t:6.5,end:8.0,box:[0,112,780,709]}],camc:[[7.6,10.6,420,470,1.3]],"),
("parts:[{dir:'c3guide',a:0,from:0,tm:[[0,12.6],[2.6,15.6],[3.6,16.8],[5.0,18.0],[6.0,19.6],[11.2,24.8]]}],",
 "parts:[{dir:'c3guide',a:0,from:0,tm:[[0,12.6],[2.6,15.6],[3.6,16.8],[5.0,18.0],[6.0,19.6],[11.2,24.8]]}],camc:[[5.6,11,390,1380,1.55]],tag:'시연 예시 · 제휴 협의 전',tagY:770,"),
(",sub2:'앱 길 안내 화면 기준'}","}"),
])
print('ok')
