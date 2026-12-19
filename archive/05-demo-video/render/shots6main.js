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
