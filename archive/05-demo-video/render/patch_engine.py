m=open('shots6main.js',encoding='utf8').read()
E={"말하기 · 공연·인원·예산을 AI 상담에',":"engine:[[null,'직접 만든 <b>머신러닝</b> 취향 모델 · 고를 때마다 학습'],[12.9,'AI 상담이 <b>예측 모델·최적화 엔진</b>을 직접 호출']],",
 "고르기 · 가는 길과 귀가 교통까지 코스에',":"engine:[[null,'막차까지 역산하는 <b>귀가 경로 계산</b> · 실시간 교통 API 15종']],vy:30,",
 "결제하기 · 결제 1번에 탑승권(QR) 1장',":"engine:[[null,'가게별 <b>분산 할인</b> 자동 산정']],",
 "따라가기 · 당일 퇴장 순서대로 나와 골목 → 집',":"engine:[[null,'<b>퇴장 파동 엔진</b> · 1분 단위 대기행렬 + 선형계획']],"}
for k,x in E.items():
    assert k in m,k.encode('unicode_escape'); m=m.replace(k,k+x,1)
open('shots6main.js','w',encoding='utf8').write(m)
c=open('cap6.py',encoding='utf8').read()
if 'OVR=' not in c:
    c=c.replace("caps=json.load(open(sys.argv[1],encoding='utf8')); out=[]; groups={}","caps=json.load(open(sys.argv[1],encoding='utf8')); out=[]; groups={}\nOVR={'*취향_예측 · 고를수록\\n정확해지는 취향 순위':'직접 만든 *머신러닝 모델이\\n고를 때마다 순위를 다시 계산해요'}\nfor c in caps: c['text']=OVR.get(c['text'],c['text'])\nimport os\nPICK=[('왜 *숨은_핫플일까요?',2.0),('인기 골목만 가면\\n자리가 모자라요',2.6),('*숨은_핫플은 자리가 남아\\n더 싸게 갈 수 있어요',2.8),('그래서 둘을 섞어\\n코스를 짜요',3.0)]\ncaps=[c for c in caps if (c['seg'],c['scene'])!=('step2','pick')]+[{'seg':'step2','scene':'pick','in':0,'out':d,'text':t} for t,d in PICK]")
    open('cap6.py','w',encoding='utf8').write(c)
print('ok')
