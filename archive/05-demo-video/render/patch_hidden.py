m=open('shots6main.js',encoding='utf8').read()
a=m.index("ChapterShot(12*B,17*B,1,");b=m.index("// ② 고르기 (자동 교통)")
m=m[:a]+"""ChapterShot(12*B,17*B,1,{step:blue('②')+' 고르기 · 취향에 맞춘 2차·3차·귀가 코스 중 하나',shrinkAt:2.3,vy:20,mpos:[1185,1010],
  engine:[[0.5,'<b>숨은 핫플</b> = 덜 알려졌지만 자리가 남은 골목 가게'],[7.0,'직접 만든 <b>코스 최적화 엔진</b> · 시간창 오리엔티어링 67ms']],
  parts:[{dir:'c3course',a:0,from:0,tm:[[0,2.6],[11.2,13.8]]}],
  taps:[[3.82,390,1060],[8.1,390,1232],[10.27,390,1376]],
  calls:[{t:3.2,end:5.9,box:[64,1205,652,287]},{t:9.55,end:10.2,box:[120,318,288,40]}],
  visual:R=>VisHidden2(R),hops:[4.9,8.0],poses:[[2.6,'jam'],[4.9,'yay']]}).tin='curve';
"""+m[b:]
open('shots6main.js','w',encoding='utf8').write(m);print('ok')
