# R1. N차로 모형의 학술 근거: 문헌 검증

작성 2026-11-25, 에이전트 R1. N차로 엔진의 구성요소(GFBR 동승, ELI, 피구형 역혼잡 할인, 퇴장 파동 스케줄러, 역 용량, 출발 시각 분포, 순응 0.75/0.43, 골목 좌석 제약, 야간 매출 프런티어, 추가성 B/C)마다 학술 문헌과 공식 기술 문서를 찾아 원문 수치를 대조했다.

- 기존 문서와의 관계
  - E2 §3-5에 "Spitsmijden, INSINC 등 [기억 기반, 원문 미확인]"으로 남아 있던 항목을 이번에 원문으로 확인했다(2-3절).
  - 고베(S80), 교토(S81), 나가오카(S84), COMmmmONS(S85) 실증은 `impact/cases/verification_log.md`에서 이미 확인했으므로 다시 열지 않고 번호로 인용한다.
- 확인 방법
  - 웹 페이지는 WebFetch로 열었다.
  - PDF는 curl로 받아 pypdf로 본문을 추출한 뒤 수치를 검색했다. 추출한 PDF는 INSINC, BART Perks, Currie WCTR, Helbing, Scholl(IDB), 김진호 외, HCA 지침, Green Book 2026이다.
  - 서지 정보는 Crossref, OpenAlex, Europe PMC, RePEc에서 대조했다.
- 확인 상태 표기
  - **확인**: 원문(본문, 전문 PDF, 공식 페이지)을 열어 인용할 수치를 직접 봤다.
  - **초록 확인**: 초록이나 서지 레코드만 봤다. "(서지)"는 초록 없이 서지 레코드만 확인한 고전 문헌이다. 이런 문헌은 이론적 결론만 인용하고 수치는 인용하지 않는다.
  - **미확인**: 열지 못했거나 기대한 수치가 원문에 없었다. 인용하지 않는다(6절).

---

## (a) 요약표

| 구성요소 | 핵심 문헌 | 인용할 수치·결론 | 확인 상태 |
|---|---|---|---|
| 귀가 동승: 공유가능성 | Santi et al. (2014) PNAS | 뉴욕 택시 동승으로 총 주행거리 40% 이상 감소. 공유가능성은 통행 밀도에 대해 빠르게 포화 | 초록 확인 |
| 귀가 동승: 밀도 스케일링 | Tachet et al. (2017) Sci. Rep. | 4개 도시 곡선이 무차원량 하나로 겹침. 뉴욕 공유가능성 99% 이상, 싱가포르·SF 약 97%, 빈 83% | 확인 |
| 귀가 동승: 대용량 배정 | Alonso-Mora et al. (2017) PNAS | 10인승 2,000대(택시의 15%)가 수요 98% 처리, 평균 대기 2.8분, 평균 지연 3.5분 | 확인 |
| 동승 수용성·안전·성별 | Sarriera et al. (2017) TRR 2605 | 997명 조사. 안전 우려가 크고 특히 여성에서 큼. 동성 매칭 선호 | 초록 확인 |
| 〃 | Alonso-González et al. (2021) Transportation 48(4) | 동승을 강하게 싫어하는 응답자는 3분의 1 미만(네덜란드) | 초록 확인 |
| 〃 | Scholl, Oviedo & Sabogal-Cardona (2021) IDB TN-2361 | 멕시코시티. 여성 계수 −0.440, 즉 동승 선택 오즈 0.644배(본문은 "64.4% 감소"로 오기, 5절) | 확인 |
| 〃 (국내 제도) | 택시발전법 시행규칙 개정(2022-06-14 시행) | 세단(경·소·중형)은 동성끼리만 동승. 6~10인승·13인승 이하 승합은 성별 제한 없음. 사전 동의, 본인 확인 | 확인(보도) |
| GFBR 경로 생성 | Cordeau & Laporte (2007) Ann. OR / Gavalas et al. (2014) J. Heuristics | 다인승 수요응답 배차(DARP)와 관광 동선 설계(TTDP) 문제의 표준 정식화 | 초록 확인(서지) |
| 혼잡 할인 이론(병목) | Vickrey (1969) AER; Arnott, de Palma & Lindsey (1990) JUE, (1993) AER | 시간가변 통행료가 줄을 없애고 줄 비용을 효율 이득으로 바꿈(E2 §3-4의 출처) | 초록 확인(서지) |
| 〃 (보상형) | Daganzo & Garcia (2000) Transp. Sci. | 일부 이용자를 "무료"로 두는 통행료로 모두가 이득. 총 이용자 비용 최대 25% 제거 | 초록 확인 |
| 〃 | Yang & Tang (2018) TR-B 110 | 수입 중립 운임 보상 설계: 최적 보상 비율 최대 50%, 총 시간 비용 25% 이상, 평균 통행 비용 20% 이상 감소 | 초록 확인 |
| 〃 | Bliemer & van Amelsfort (2010) Eur. Transport 44 | 낮거나 중간 수준의 보상과 참여율 50% 이하로도 충분. 그 이상은 점점 역효과 | 초록 확인 |
| 〃 (열차 혼잡) | de Palma, Lindsey & Monchambert (2017) JUE 101 | 균일 요금이면 승객이 정시 열차에 과도하게 몰림. 시간대별 요금이 하중을 고름 | 초록 확인 |
| 대기 시간 가중 | Wardman & Whelan (2011) Transport Reviews 31(3) | 208개 가치 메타분석. 혼잡 시 착석 1.19배, 입석 2.32배 | 초록 확인 |
| 순응·채택: 보상 실험 | Ettema, Knockaert & Verhoef (2010) Transp. Letters 2(1) | 하루 3~7유로 보상으로 참여자 피크 통행 약 60% 감소. 보상 종료 후 원래대로 돌아감 | 초록 확인 |
| 〃 | Pluntke & Prabhakar (2013) JOURNEYS (싱가포르 INSINC) | 피크 비중 상대 변화 −7.49%(피크 통행 5회 이상 참여자 −10.1%). 87.6%가 추첨형 보상 선택. 주당 평균 SG$0.30 | 확인 |
| 〃 | Merugu, Prabhakar & Rama (2009) NetEcon (방갈로르 INSTANT) | 약 1만 4천 명, 2008-10~2009-04. 8시 30분 전 도착자 2배, 버스 통근 71분에서 60분 미만으로 단축(Stanford GSB 2014) | 초록 확인 |
| 〃 | Currie (2010) TRR 2146; Currie (2010) WCTR (멜버른) | 무료 조기권 이용자의 23%가 평균 42분 앞당김(2,000~2,600명, 전체 철도 이용자의 약 1.7%). 피크 수요 감소 1.2~1.5% | 확인(WCTR) / 초록 확인(TRR) |
| 〃 | SFCTA (2018) Lessons from Perks (BART) | 약 1만 8천 명 등록. 참여자 피크 통행 −9.6%(시스템), −10.9%(Transbay). 이동 1건당 현금 약 10달러. 종료 후 4개월간 35% 유지 | 확인 |
| 〃 | Halvorsen et al. (2016) TRR 2544 (홍콩 MTR) | 2014-09 조기 할인. 오전, 특히 피크 시작 부분과 통근형 이용자에서 효과 | 초록 확인(수치 미확보) |
| 〃 | JR동일본 오프피크 정기권(2023-03~) | 구매율 8~9%(2023-09~2025-03), 회사 예상 약 17% | 초록 확인(2차 출처) |
| 〃 (추첨형 보상) | Rey et al. (2016) Transport Policy 46 | 추첨형 보상에서 비피크 이동은 상당하지만 균형 예측보다 작음. 위험 태도가 원인 | 초록 확인 |
| 〃 (선결제 이행) | 현대경제연구원(2017), SBS Biz 2024-12-03 인용 | 예약부도율: 음식점 20%, 병원 18%, 미용실 15%, 고속버스 11.7%, 소규모 공연장 10% | 확인(2차 보도) |
| 〃 (현장 실증) | 고베 S80 / 교토 S81 | 고베 상대 이동 0.43. 교토 응답자의 약 40%(53/129)가 행동 변경 | 확인(로그) |
| 출발 시각 분포 | NYU C2SMART (2026) MetLife 월드컵 분석 | 경기 종료 전 이탈 4%(접전)~12%(일방적). 결승은 시상식으로 종료 약 75분 뒤 두 번째 물결 | 확인(보도자료) |
| 역 용량·군중 밀도 | Helbing, Johansson & Al-Abideen (2007) PRE 75 | 국지 밀도 6명/㎡를 넘으면 흐름이 3분의 1 이하로 감소. 국지 최대 밀도는 평균의 약 2배. Fruin "7명/㎡이면 유체" 재인용 | 확인 |
| 〃 | Still, gkstill.com 밀도-유량 | 임계 밀도(최대 유량) 2~3명/㎡. 행사·군중마다 다름 | 확인 |
| 〃 | 김진호·신민정·유소영·김태완 (2018) 대한토목학회논문집 38(6) | 국내 승강장 면적식은 1970년대 일본식이며 주요 공간이 LOS E. 대기공간 LOS D 0.3~0.7㎡/인. 이용객 35%가 승강장 25%를 점유한다는 설계 가정. 15분 환산은 열차 도착형 보행에 부적합 | 확인 |
| 퇴장 파동 스케줄러 | SGSA Green Guide(퇴장 유량) | 최대 퇴장 유량: 평지 82명/m/분, 계단 66명/m/분 | 확인(SGSA 페이지) |
| 〃 (LP) | Ziliaskopoulos (2000) Transp. Sci. 34(1); Chalmet et al. (1982) Fire Tech. 18(1) | 셀전달모형 기반 시스템 최적 동적 배정의 LP 정식화. 시간 확장 네트워크 대피 모형 | 초록 확인 / 초록 확인(서지) |
| 상권 파급(회의론) | Coates & Humphreys (2008) EJW 5(3); Bradbury, Coates & Humphreys (2023) J. Econ. Surveys 37(4) | 경기장 보조금은 지역 개발·소득·고용으로 정당화되지 않음. 경제효과는 "매우 제한적"이라는 오랜 합의 | 초록 확인 |
| 〃 (추정 오류) | Crompton (1995) J. Sport Mgmt 9(1) | 11개 오류 중 "지역 관객 포함", "시간 전환자·우연 방문자 미제외" | 초록 확인 |
| 〃 (인근 지출) | Giri, Sagan & Podgursky (2024) Appl. Sci. 14(18) | 세인트루이스 2019 MLB. 경기일 구장 주변 음식점·주점 지출이 일부 지역에서 최대 38% 증가. 팀별 편차 큼 | 초록 확인 |
| 추가성 | HM Treasury Green Book (2026) | 사중손실, 추가성, 누출, 전위, 대체의 공식 정의(4.17, 7.18항) | 확인 |
| 〃 | HCA Additionality Guide 4판 (2014, 2022-05-24 철회) | 누출 0/10/25/50/75/100%, 전위 0/25/50/75/100%. 승수: 지역 1.05~1.15, 광역 1.3~1.7. 여가 복합승수 1.38(지역)/1.56(광역) | 확인 |
| 묶음 가격 | Adams & Yellen (1976) QJE; Schmalensee (1984) J. Business | 혼합 묶음은 지불의사가 다른 고객을 가르는 가격차별 수단 | 초록 확인(서지) |
| 〃 | Stremersch & Tellis (2002) J. Marketing 66(1) | 묶음 전략 용어·유형 정리와 12개 명제 | 초록 확인 |
| 〃 (이행 위험) | Soman & Gourville (2001) JMR 38(1) | 묶음권은 뒤쪽 구성품 이용을 줄임(4일 스키권, 다회 공연권 결석 증가) | 초록 확인 |
| 〃 | Gourville & Soman (1998) JCR 25(2) | 결제 후 시간이 지날수록 매몰비용 효과가 줄어듦(결제 감가) | 초록 확인 |
| 〃 (여행 묶음) | Kim, Bojanic & Warnick (2009) J. Travel Res. 47(4) | 온라인 여행사 묶음 상품이 개별 구매보다 저렴 | 초록 확인 |
| 야간경제 거버넌스 | Seijas & Gelders (2021) Urban Studies 58(2) | 40개 이상 도시가 밤 시장 또는 그에 준하는 직책을 둠 | 초록 확인 |
| 〃 | GLA (2018) London at Night | 런던 노동자의 3분의 1(160만 명)이 저녁·밤에 일함. 밤 = 18시~06시 | 확인 |
| 〃 (서울) | 신지민·홍찬영·이가인·우영진 (2025) 한국경제지리학회지 28(1) | 서울 야간경제 업종은 업종별로 고유한 집적지를 이룸. 야간 성장 상권은 건대·성수·구로가산, 쇠락 상권은 신촌·동대문·신당 | 초록 확인 |
| ELI·체류 측정 | 서울 생활인구(서울시·KT); KT·서울시 체류인구(2026-05-20 공개) | 생활인구는 KT LTE 신호 기반, 집계구·시간 단위("세계 최초의 LTE 기반 추계"). 체류인구는 250m 격자별 체류 시간 | 확인 |
| 혼잡 예측(실시간 데이터) | Botta, Moat & Preis (2015) R. Soc. Open Sci. 2 | 산시로 10경기: 통화·문자 수정 R² 0.771, 인터넷 R² 0.937, 트위터 수정 R² 0.855 | 확인 |
| 〃 | Deville et al. (2014) PNAS 111(45) | 포르투갈·프랑스 통화기록 10억 건 이상으로 일·주·월 단위 인구 지도 작성 | 초록 확인 |
| 〃 | Rodrigues et al. (2017) IEEE TPAMI 39(11); Pereira et al. (2015) JITS 19(3) | 웹에서 수집한 행사 정보와 교통카드 기록 결합(싱가포르). 최선 기준 모형보다 R² 최대 26% 개선 | 초록 확인 |
| 야간 매출 프런티어 | Koenker & Bassett (1978); Aigner, Lovell & Schmidt (1977) | 분위수 회귀와 확률변경모형(SFA)의 원전 | 초록 확인(서지) |
| 〃 | Aragon, Daouia & Thomas-Agnan (2005) Econometric Theory 21(2); Behr (2010) EJOR 200(2) | 조건부 분위수 프런티어는 이상치에 민감한 DEA·FDH보다 견고. 분위수 회귀 효율 점수가 SFA와 비슷 | 초록 확인 |
| 〃 | Friedman (2001) Ann. Stat. 29(5); Meinshausen (2006) JMLR 7 | 그래디언트 부스팅. 분위수 회귀 숲(조건부 분포 전체 추정) | 초록 확인(서지) / 초록 확인 |

---

## (b) 분야별 노트

### 1. 동승과 공유가능성 (GFBR 동승 단계)

**공유가능성 네트워크 (Santi et al. 2014, PNAS 111(37):13290–13294)** [초록 확인]
- 초록: "cumulative trip length can be cut by 40% or more", "Shareability as a function of trip density saturates fast".
- E2 §3-3의 쌍 판정 그래프와 포아송 근사가 이 틀을 그대로 쓴다. 기획안의 동승 알고리즘 근거 문헌 1순위다.
- 본문 Δ(허용 지연)별 수치는 PMC가 캡차로 막혀 확인하지 못했다. 40%만 인용한다.

**공유가능성 스케일링 법칙 (Tachet et al. 2017, Sci. Rep. 7:42868)** [확인, PMC5337932 본문]
- 4개 도시: "a shareability curve reaching over 99% compared to ~97% for the other three cities".
- 통행 밀도는 뉴욕 344.12, 싱가포르 24.46, SF 12.63, 빈 0.95 통행/시/㎢다. 빈의 최대 공유가능성은 83%다.
- 의미: 밀도가 낮은 빈에서도 83%가 된다. 그러니 밀도를 시간축으로 모으면(GFBR) 소규모 구매자 집단에서도 공유가능성이 빨리 오른다는 E2의 주장(실시간 대비 기대 호환 상대 수 16.4배)과 같은 방향이다.

**대용량 동적 배정 (Alonso-Mora et al. 2017, PNAS 114(3):462–467)** [확인, PMC5255617]
- "2,000 vehicles (15% of the taxi fleet) of capacity 10 or 3,000 of capacity 4 can serve 98% of the demand within a mean waiting time of 2.8 min and mean trip delay of 3.5 min."
- N차로의 대형(6인 이하) 그룹 편성과 막차 시각 제약을 동시에 푸는 배정 문제의 선례로 쓴다. 엔진의 GFBR은 실시간이 아니라 구매 시점의 사전 편성이므로, "같은 계열 문제를 사전 편성으로 단순화했다"고 설명한다.

**동승 수용성, 안전, 성별**
- Sarriera et al. (2017, TRR 2605:109–117) [초록 확인]: 2016년 미국 TNC 이용자 997명 조사. "Safety was a major concern, especially for women". 동성 매칭 선호가 나왔다. 부정적 상호작용 우려가 긍정적 기대보다 이용을 더 크게 억제했다.
- Alonso-González et al. (2021, Transportation 48(4):1733–1765) [초록 확인]: "less than one third of respondents have strong preferences against sharing their rides". 네덜란드 도시 거주자 대상이다.
- Scholl, Oviedo & Sabogal-Cardona (2021, IDB Technical Note 2361) [확인, PDF 본문]
  - 멕시코시티 조사. 여성 더미 계수 −0.440으로, 낯선 사람과 함께 타는 선택의 오즈가 0.644배다(남성 대비 약 36% 낮음).
  - 본문은 이를 "reduces by 64.4% the likelihood"라고 적었는데, 오즈비 0.644를 감소율로 잘못 읽은 표현이다.
  - 같은 표의 +0.760은 2.14배로 올바르게 환산했다. 인용할 때는 "여성의 동승 선택 오즈가 약 3분의 2 수준"으로 쓴다.
- 국내 기준 [확인, 매일신문 2022-06-14, 서울시 미디어허브 2022-01-27]
  - 택시발전법 시행규칙은 "경형·소형·중형택시 등 세단 차량에서의 합승은 같은 성별끼리만" 허용한다. 6~10인승 승용차와 13인승 이하 승합차는 성별 제한이 없다.
  - 사전 동의, 본인 확인, 좌석 고지가 의무다.
  - 엔진 규칙("중형은 같은 성별 ≤4명, 대형은 혼성 ≤6명")은 이 법령과 정확히 일치한다. 기획안에 "법정 동승 기준을 알고리즘 제약으로 내장"이라고 쓸 수 있다.
- 쓰지 말 것
  - Wang et al. (arXiv 2508.10951)은 검색 요약에 "여성 73.30%가 야간 동승 거부"가 있었지만 초록에 없다. 또 동승이 아니라 호출 서비스 연구다.
  - Jetty(멕시코) 연구는 열지 못했다.

### 2. 출발 시각 선택, 병목, 행사 퇴장, 군중 밀도 (퇴장 파동, 역 용량, 출발 분포)

**병목 모형** [초록 확인(서지)]
- Vickrey (1969, AER 59(2):251–260, RePEc에 초록 없음)는 병목 혼잡과 시간가변 통행료의 원전이다.
- Arnott, de Palma & Lindsey (1990, JUE 27:111–130; 1993, AER 83(1):161–179)는 E2 §3-4 표기의 출처다.
- Small (1982, AER 72(3):467–479)는 α-β-γ 일정 지연 비용의 원전이다. 흔히 인용되는 "β/α≈0.61, γ/α≈2.4" 추정치는 원문을 열지 못해 확인하지 못했으므로 인용하지 않는다(5절).

**행사 퇴장 실측 (NYU C2SMART, 2026-07-30 보도자료)** [확인]
- MetLife 경기장의 월드컵 8경기와 2025년 행사 14회를 AI 카메라로 분석했다.
- 종료 전 이탈은 일방적인 경기에서 평균 12%, 접전에서 4%였다.
- 결승은 시상식 때문에 종료 약 75분 뒤에 두 번째 정점이 생겼다.
- 의미
  - E2 §8의 공연 밤 "종료 전 4.3%"가 접전 경기 값(4%)과 같은 크기다. 교차 확인 문장으로 쓴다.
  - 종료 후 프로그램이 자연스럽게 퇴장 물결을 나눈다는 실측이다. N차로의 +0/+10/+25분 시차 출발과 같은 원리다.
- 동료심사 논문이 아니라 보도자료이므로 "사례"로만 쓴다.
- 행사 후 출발 시각에 감마·로그정규 분포를 맞춘 학술 논문은 이번 검색에서 찾지 못했다. 5분 + Gamma(1.66, 15.4)는 우리 실측 맞춤(E2 §8)으로 제시하고, 문헌 공백을 기여점으로 쓴다.

**군중 밀도와 흐름**
- Helbing, Johansson & Al-Abideen (2007, Phys. Rev. E 75:046109) [확인, arXiv 본문]
  - "When a local density of 6 persons per square meter is exceeded, the local flow decreases by a factor of 3 or more".
  - "As a rule of thumb, the maximum local densities are twice as high as the average densities."
  - Fruin 재인용: "At occupancies of about 7 persons per square meter the crowd becomes almost a fluid mass."
- Still(gkstill.com, 밀도-유량 페이지) [확인]: "flow increases, but only until critical density is reached (2-3 people per square metre)". "5명/㎡ 위험선"은 Still 본인 페이지에서 확인하지 못했다. 서울시 "㎡당 5~6명 심각"(E2 §3-2에서 확인)과 Helbing 6명/㎡를 쓴다.
- 김진호 외 (2018, 대한토목학회논문집 38(6):991–999, doi:10.12652/Ksce.2018.38.6.0991) [확인, PDF 본문]
  - 현행 국내 승강장 면적식은 1970년대 일본식을 부분 수정한 것이다. 주요 공간이 LOS E 수준이고, 개선식을 적용하면 LOS D가 된다.
  - 설계지침은 "승강장 이용객수의 35%가 승강장의 25%를 점유한다고 가정"한다. 첨두 15분 환산에는 20% 할증을 적용한다.
  - 대기공간 LOS D는 0.3~0.7㎡/인이다. 런던 지하철은 LOS C 중간값 0.8㎡/인을 쓴다.
  - 도로용량편람(2015): 한국인 표준체형 약 0.2㎡ = LOS E 기준.
  - "열차의 도착에 의해서 보행이 발생하는 시설이므로 … 첨두 15분간의 이용객수로 환산하는 경우는 적정하지 않은 결과"라고 지적한다.
  - 의미: 분 단위 유체 대기행렬(D(t)/D/c)과 열차 간격 톱니 모형을 쓰는 이유를 국내 문헌으로 댈 수 있다.
- TCRP Report 165(TCQSM 3판) 10장의 Fruin 대기공간 LOS 표는 TRB 서버가 접속을 거부해 열지 못했다(미확인). E2 §3-2의 Fruin 수치는 김진호 외(2018)와 Helbing(2007)으로 근거를 바꾼다.

**퇴장 유량과 LP**
- SGSA(영국 경기장안전청) Green Guide 퇴장 페이지 [확인]: "66 persons per metre width per minute on a stepped surface; 82 persons per metre width per minute on a level surface". Green Guide 원문(6판)은 열지 않았다. "8분 퇴장 기준"은 북아일랜드 Red Guide 쪽 표현으로 보여 인용하지 않는다.
- Ziliaskopoulos (2000, Transp. Sci. 34(1):37–49) [초록 확인]: 셀전달모형으로 단일 목적지 시스템 최적 동적 배정을 LP로 푼다. 구역별 퇴장 시각을 LP로 정하는 퇴장 파동 스케줄러의 직접 선례다(행사장 → 단일 역 = 단일 목적지).
- Chalmet, Francis & Saunders (1982, Fire Technology 18(1):90–113) [초록 확인(서지)]: 건물 대피 네트워크 모형으로, 시간 확장 네트워크 흐름의 고전이다.

### 3. 출발 시각을 바꾸는 보상: 효과 크기 (순응·채택 보정)

| 사례 | 보상 | 측정 대상 | 효과 | 지속성 | 상태 |
|---|---|---|---|---|---|
| 네덜란드 Spitsmijden (2006, 승용차) | 하루 €3~7 또는 스마트폰 적립 | 참여자 피크 통행 | **약 −60%** (주로 출발 시각 이동) | 보상 종료 후 원래대로 | 초록 확인 (Ettema et al. 2010) |
| 싱가포르 INSINC (2012, 지하철) | 비피크 3배 적립, 추첨형 게임, 주당 평균 SG$0.30 | 참여자 피크 비중의 **상대** 변화 | −7.49% (피크 5회 이상 −10.1%). 본문 예시는 37.1% → 34.4%로 약 −2.7%p | Magic Box 도입 후 7.46% → 9.34% | 확인 |
| 방갈로르 INSTANT (2008~09, 통근버스) | 이른 도착 적립, 추첨 | 8시 30분 전 도착자 수 | 2배 | 해당 없음 | 초록 확인 |
| 멜버른 Early Bird (2008~, 철도) | 07시 전 도착 무료 | 이용자 중 시간 이동 응답 | 23%, 평균 −42분(−5~−120분) | 피크 수요 −1.2~−1.5%, 과밀은 오히려 증가 | 확인(WCTR) / 초록 확인(TRR) |
| BART Perks (2016~17, 철도) | 보너스 시간대 포인트, 추첨, 월평균 약 $2 | 참여자 피크 통행 | −9.6%(시스템) / −10.9%(Transbay) | 종료 후 4개월간 35% 유지 | 확인 |
| 홍콩 MTR (2014~, 지하철) | 피크 직전 할인 | 출발 시각 분포 | 피크 시작 부분과 통근형 이용자에서 이동 | 탄력성 추정(수치 미확보) | 초록 확인 |
| JR동일본 오프피크 정기권 (2023~) | 정기권 약 10% 할인(2024-10부터 약 15%) | 정기권 구매자 중 선택 비율 | 8~9% (예상 약 17%) | 해당 없음 | 초록 확인 |
| 고베 경기장 앱 (2021) | 대기 시간 비례 포인트 | 150분 시점 이탈(앱 이용자 vs 전체) | 상대 이동 0.43 | 해당 없음 | 확인(S80) |
| 교토 사가 (2024~25) | 디지털 지도 제안 | 응답자 행동 변경 | 약 40% (53/129) | 해당 없음 | 확인(S81) |

- 비용
  - Perks: "about $10 in cash incentives per shifted A.M. weekday Transbay trip, and about $23 total"(운영 지속 가정).
  - INSINC: 6개월 보상 총액 SG$137,639, 등록 22,867명.
  - 멜버른: 무료화로 연 약 600만 호주달러 수입 손실, 피크 열차 2.5~5편성분 절감.
- 공통 구조
  - 참여자 안에서는 10~60%가 움직이지만, 전체 통행에서는 1~2%만 움직인다. 멜버른은 이용자 23%가 이동했어도 피크 수요는 1.2~1.5%만 줄었다. Perks는 10% 이동이 하루 약 170건 감소에 그쳤다("relatively few peak hour riders were enrolled").
  - E3가 말한 "효과는 채택률에 묶여 있다"와 같은 결론이다.
- 추첨형 보상
  - INSINC 참여자의 87.6%가 확정 지급 대신 추첨을 골랐다.
  - 그러나 Rey et al. (2016)의 실험에서는 추첨형 보상의 비피크 이동이 균형 예측보다 작았고, 원인은 위험 태도였다.
  - N차로가 추첨형 보상을 쓰면 수용률 곡선을 하향 보정해야 한다.
- 가입 장벽: Perks 비참여자가 꼽은 1순위 장벽은 "lack of schedule flexibility"였다. 행사 밤 귀가는 통근보다 일정이 유연하므로, 통근 실험보다 이동 여지가 크다고 주장할 수 있다. 다만 막차 제약이 있는 장거리 귀가자는 예외다.

### 4. 혼잡의 피구 교정과 "음의 통행료" (역혼잡통행료 할인)

- **Pareto 개선형 보상**: Daganzo & Garcia (2000, Transp. Sci. 34(3):303–311) [초록 확인]. 매일 일부 통근자를 "free"로 지정하는 시간가변 통행료로, 통행료 수입을 돌려주지 않아도 모두가 나아진다. "Up to 25% of the total user cost can be eliminated."
- **수입 중립 운임-보상**: Yang & Tang (2018, TR-B 110:122–136) [초록 확인]. 철도 병목 모형에서 피크 유료 이용 n회마다 비피크 무료 1회를 준다. "optimal reward ratio up to 50%", "reduction of system total time costs and average equilibrium trip costs by at least 25% and 20%". N차로 할인을 "피크 회피 보상"으로 설명하는 가장 가까운 이론 문헌이다.
- **보상의 체감**: Bliemer & van Amelsfort (2010, European Transport 44:23–40) [초록 확인]. Spitsmijden 실측을 동적 배정 모형으로 확장했다. "low to moderate reward levels and participation levels of 50% or lower are sufficient", "Higher participation and reward levels seem to become increasingly counter-effective."
  - E2 §3-4의 "현행 동적 할인(α=1)은 1원당 0.02의 혼잡 이득, 피구 기본은 2.09"와 같은 방향이다.
  - 할인 예산 상한과 "큰 밤에만 피구형 할인"을 문헌으로 정당화할 수 있다.
- **열차 혼잡 가격**: de Palma, Lindsey & Monchambert (2017, JUE 101:106–122) [초록 확인]. "With no fare or a uniform fare, ridership is too concentrated on timely trains", "Marginal-cost-pricing calls for time-dependent fares that smooth train loads". 역 줄뿐 아니라 차내 혼잡까지 외부비용에 넣을 근거다.
- **기본 원리**: Rouwendal & Verhoef (2006, Transport Policy 13(2):106–114) [초록 확인]. 한계외부비용 과금의 원리와 차선(second-best) 상황에서의 수정이다.
- **대기 가중**: Wardman & Whelan (2011, Transport Reviews 31(3):379–398) [초록 확인]. "The seating multiplier averages 1.19 and the standing multiplier averages 2.32." E2·E1의 대기 가중 2(문헌 1.5~2.5)를 이 값으로 대체할 수 있다. 역 대합실 입석 대기는 2.32에 가깝다.

### 5. 대형 행사의 지역 파급, 추가성 (B/C, 사중·전위·누출)

- **회의론(주류 합의)**
  - Coates & Humphreys (2008, EJW 5(3):294–315) [초록 확인]: 보조금은 "local economic development, income growth or job creation"으로 정당화되지 않는다.
  - Bradbury, Coates & Humphreys (2023, J. Econ. Surveys 37(4):1389–1431) [초록 확인]: "very limited economic impacts of professional sports teams and stadiums"라는 오랜 합의가 최근 연구에서도 유지된다. "welfare improvements … fall well short of covering public outlays".
- **추정 오류 목록**: Crompton (1995, J. Sport Mgmt 9(1):14–35) [초록 확인]. 11개 오류에 "Including local spectators", "Failing to exclude time-switchers and casuals"가 들어 있다. E1의 사중손실 d와 서울 주민 대체율 λ가 정확히 이 두 오류를 막는 장치다.
- **인근 지출 증거**: Giri, Sagan & Podgursky (2024, Appl. Sci. 14(18), doi:10.3390/app14188134) [초록 확인]. 2019 세인트루이스 MLB 시즌의 휴대전화 위치와 지출 데이터를 썼다. 경기일 구장 주변 음식점·주점·주류점 지출이 "up to 38% in certain areas" 늘었다. 효과는 팀별로 크게 다르다.
  - 우리 실측(잠실새내 한 곳에 집중, 행사장 13개 상권 중 2곳만 시즌 증가)과 같은 "있지만 고르지 않다" 구조다.
  - Kuehn "Game Day Spillovers"(경기일 1/4마일 안 경기당 약 5천 달러, 주변 소매점 회피)는 보도로만 확인돼 인용하지 않는다.
- **추가성 공식 지침**
  - HM Treasury Green Book **2026년판** [확인, PDF 메타데이터상 2026-10 작성]. 4.17항: "Deadweight: Outcomes that would have taken place without any intervention." 7.18항은 대체, 누출, 전위를 정의한다. 전위는 "improved outcomes in one place are offset by reduced outcomes in nearby areas"다.
  - E1은 Green Book 2022를 인용하고 있다. **2026년판으로 고쳐야 한다.**
  - HCA Additionality Guide 4판(2014) [확인]은 gov.uk에 "withdrawn 24 May 2022"로 표시돼 있다. 기준표 값은 관행 참고치로만 쓴다.
    - 누출: 없음 0%, 낮음 10%, 중간 25%, 높음 50%, 매우 높음 75%, 전부 100%.
    - 전위: 0/25/50/75/100%.
    - 사중손실: Scottish Enterprise 범위 0/25/50/75/100%.
    - 복합승수: 지역 1.05/1.1/1.15, 광역 1.3/1.5/1.7. 여가(Recreation) 지역 1.38, 광역 1.56.
  - BIS(2009) 평균값(사중 39.5%, 전위 21.5%, 누출 15.8%)은 PDF 인코딩이 깨져 확인하지 못했다(미확인).

### 6. 묶음 가격과 여행·체험 묶음 (패키지 가격, 상인 할인)

- Adams & Yellen (1976, QJE 90(3):475–498)과 Schmalensee (1984, J. Business 57(1):S211–S230) [초록 확인(서지)]: 혼합 묶음이 지불의사가 이질적인 고객을 가르는 가격차별 수단이라는 고전 결과다. E1 §6-4에서 이미 쓰고 있다.
- Stremersch & Tellis (2002, J. Marketing 66(1):55–72) [초록 확인]: 묶음 용어 정리, 두 가지 분류 축, 12개 명제. N차로는 "가격 묶음 + 제품 묶음(이동·좌석 결합)"으로 분류된다.
- Kim, Bojanic & Warnick (2009, J. Travel Res. 47(4):403–412) [초록 확인]: 온라인 여행사의 호텔+항공 묶음은 개별 구매보다 저렴하고, 호텔 등급과 상호작용한다. 할인율 수치는 초록에 없다.
- **이행 위험(우리 가정과 충돌)**: Soman & Gourville (2001, JMR 38(1):30–44) [초록 확인]
  - 묶음 결제는 비용과 혜택을 "탈동조화"해 매몰비용에 대한 주의를 줄인다.
  - 4일 스키권은 1일권 4장보다 마지막 날 이용이 적었다. 다회 공연권 보유자는 단회권 보유자보다 결석이 잦았다.
  - 의미: 3차와 귀가 동승처럼 **묶음의 뒤쪽 구성품**에서 이행률이 떨어질 수 있다.
- **완화 근거**: Gourville & Soman (1998, JCR 25(2):160–174) [초록 확인]. 결제와 소비의 시간 간격이 길수록 매몰비용 효과가 약해진다(결제 감가). 행사 당일 또는 직전 결제는 이행률을 높이는 쪽이다.

### 7. 야간경제 (정책 정합성, 체류 가치)

- Seijas & Gelders (2021, Urban Studies 58(2):316–334) [초록 확인]: 35개 밤 관련 조직·인물 자료를 질적 분석했다. "more than 40 cities have appointed night mayors". 상설 야간 거버넌스 구조가 필요하다는 인식이 커지고 있다.
- GLA (2018) London at Night [확인, 런던시 페이지]: "A third of everyone working in London works at night – that is 1.6 million people." 밤의 정의는 18시~06시로 서울 '24시간 활력경제도시'의 정책 시간대와 같다.
- 신지민 외 (2025, 한국경제지리학회지 28(1):52–66, 서울연구원) [초록 확인]: 사업체 밀집도와 생활인구로 본 서울 야간경제는 업종별 고유 집적지를 이룬다. 야간 성장 상권은 건대·성수·구로가산, 쇠락 상권은 신촌·동대문·신당이다.
  - 국내 학술 근거로 "야간 활동은 공간적으로 몰려 있다"를 쓸 수 있다.
  - 송파 골목은 이 목록에 없다. "아직 야간 집적이 약한 곳으로 흐름을 옮긴다"는 서술과 충돌하지 않는다.
- 체류 측정 [확인, 디지털데일리 2026-05-20]: KT·서울시 체류인구 데이터는 LTE·5G 신호로 250m 격자별 체류 시간을 추정하며 2026-05-20부터 무료 공개됐다. 서울국제정원박람회 분석에서 생활인구 +20.4%, 인근 상권 매출 +31.5%가 나왔다.
  - ELI의 검증 지표(체류 시간)를 서울시 공식 데이터로 바꿀 수 있다.
  - 서울시 계획의 "생활인구·체류시간·상권매출로 효과 점검" 문구와 정확히 맞는다.
- 체류 연장의 가치
  - 일본 COMmmmONS 실증(S85, 확인)에서 음식점 체류 의향 78%가 나왔다.
  - 관광 지출 문헌의 "체류 기간과 지출" 관계(Brida & Scuderi 2013 리뷰)는 원문을 열지 못해 수치를 인용하지 않는다(미확인).

### 8. 실시간 데이터 예측과 프런티어 추정 (ELI, 서지 예측, 야간 매출 프런티어)

- **통신 데이터 인구 추정**
  - Deville et al. (2014, PNAS 111(45):15888–15893) [초록 확인]: 포르투갈·프랑스 통화기록 10억 건 이상으로 일·주·월 단위 인구 밀도 지도를 만들었다.
  - Botta, Moat & Preis (2015, R. Soc. Open Sci. 2:150162) [확인, Europe PMC 본문]
    - 산시로 10경기에서 관중 수와의 관계: 통화·문자 수정 R² 0.771(Spearman 0.927), 인터넷 R² 0.937(0.976), 트위터 수정 R² 0.855.
    - 리브-원-아웃 추정에서 실제 관중 수가 "always within the 95% prediction interval"이었다.
    - 공항(리나테)은 R² 0.14~0.51로 약했다.
    - 의미: 경기장처럼 닫힌 공간에서 통신 데이터가 군중 규모를 잘 잡는다는 근거다. 서울 생활인구(KT LTE, 집계구·시간 단위, "세계 최초의 LTE(4G) 기반의 추계")를 ELI 보조 입력으로 쓰는 근거가 된다.
- **행사 수요 예측**
  - Rodrigues et al. (2017, IEEE TPAMI 39(11):2113–2126) [초록 확인]: 교통카드 기록과 웹에서 계속 수집한 행사 정보를 가우스 과정 가법 모형으로 분해했다. "outperforms the best baseline model by up to 26% in R2".
  - Pereira, Rodrigues & Ben-Akiva (2015, JITS 19(3):273–288) [초록 확인]: 싱가포르 행사 지역 대중교통 도착 예측에서 웹 행사 정보가 분산을 설명한다.
  - 의미: ELI(행사 밤 감지와 잔류 지수)를 "행사 정보 + 교통카드" 결합 예측 계열 연구에 놓을 수 있다.
- **프런티어**
  - 원전: 분위수 회귀는 Koenker & Bassett (1978, Econometrica 46(1):33–50), 확률변경모형은 Aigner, Lovell & Schmidt (1977, J. Econometrics 6(1):21–37, OpenAlex 인용 12,982회).
  - 분위수 프런티어: Aragon, Daouia & Thomas-Agnan (2005, Econometric Theory 21(2):358–389) [초록 확인]은 조건부 분위수 기반 프런티어가 "very sensitive to outliers"인 DEA·FDH보다 견고하다고 보였다. Behr (2010, EJOR 200(2):568–581) [초록 확인]은 "efficiency estimates obtained from quantile regressions resemble SFA-efficiency estimates"라고 했다.
  - 학습기: Friedman (2001, Ann. Stat. 29(5):1189–1232)의 그래디언트 부스팅에 분위수 손실을 쓰는 것이 우리 방식이다. 비교 대상은 Meinshausen (2006, JMLR 7:983–999)의 분위수 회귀 숲이다.
  - 기획안 논리: 야간 매출 프런티어는 비슷한 조건 골목의 상위 분위수를 "도달 가능한 야간 매출"로 본다. SFA처럼 비효율 분포를 가정하지 않고 이상치(대형 점포)에 견고하다(Aragon 2005; Behr 2010).

---

## (c) 기획안에 바로 쓸 문장

1. 같은 방향으로 귀가하는 사람이 많을수록 동승 가능성은 빠르게 포화하며, 뉴욕 택시 자료에서는 동승으로 총 주행거리를 40% 이상 줄일 수 있었습니다 [Santi14].
2. 수용 인원 10명인 차량 2,000대(택시의 15%)가 뉴욕 택시 수요의 98%를 평균 대기 2.8분, 평균 지연 3.5분으로 처리한 연구가 있습니다 [AlonsoMora17]. N차로는 이 배정 문제를 구매 시점의 사전 편성으로 단순화했습니다.
3. 동승의 가장 큰 장벽은 낯선 사람과의 안전 문제이고 특히 여성에서 크므로 [Sarriera17; Scholl21], N차로는 세단에서는 동성끼리만 묶는 법정 동승 기준[택시발전법 시행규칙 2022]을 알고리즘 제약으로 넣었습니다.
4. 병목 이론에서 시간가변 통행료는 줄을 없애고 줄 비용 전부를 효율 이득으로 바꿉니다 [Vickrey69; ADL90]. 일부 이용자에게 혜택을 주는 방식으로도 모두가 나아질 수 있습니다 [DaganzoGarcia00].
5. 수입 중립형 "피크 요금 + 비피크 보상" 설계는 이론상 전체 시간 비용을 25% 이상 줄입니다 [YangTang18]. N차로의 역혼잡통행료 할인은 이 보상을 골목 소비로 지급하는 형태입니다.
6. 보상은 참여율 50% 이하, 중간 수준 금액에서 효과가 충분하고 그 이상은 점점 역효과를 냅니다 [Bliemer10]. N차로가 할인을 큰 행사 밤에만 키우는 이유입니다.
7. 네덜란드 실험에서 하루 3~7유로 보상은 참여자의 출근 피크 통행을 약 60% 줄였지만, 보상을 끊자 원래대로 돌아갔습니다 [Ettema10]. 행사 밤마다 보상하는 N차로 구조가 이 한계를 피합니다.
8. 샌프란시스코 BART Perks는 참여자 약 1만 8천 명의 피크 통행을 약 10% 줄였고, 이동시킨 통행 1건에 현금 약 10달러가 들었습니다 [SFCTA18].
9. 멜버른 무료 조기권은 이용자의 23%를 평균 42분 일찍 출발하게 했지만 전체 피크 수요는 1.2~1.5%만 줄였습니다 [Currie10]. 그래서 N차로는 효과를 채택률별 곡선으로 제시합니다.
10. 군중 밀도가 ㎡당 6명을 넘으면 흐름이 3분의 1 이하로 떨어지고, 국지 최대 밀도는 평균의 약 2배입니다 [Helbing07]. 퇴장 파동 스케줄러는 평균이 아닌 국지 밀도 기준으로 역 유입을 제한합니다.
11. 국내 승강장 설계식은 열차 도착으로 생기는 보행을 15분 평균으로 환산해 혼잡을 과소평가할 수 있습니다 [김진호18]. N차로는 분 단위 유체 대기행렬로 역 용량을 계산합니다.
12. 경기장 자체의 지역경제 효과는 매우 제한적이라는 것이 수십 년간의 합의입니다 [Bradbury23]. 그래서 N차로는 "새 소비 창출"보다 "행사 인파의 골목 재분배"를 성과로 제시합니다.
13. 경기일에는 구장 주변 음식점·주점 지출이 일부 지역에서 최대 38% 늘지만 고르게 퍼지지 않습니다 [Giri24]. 잠실에서도 행사 수요가 잠실새내 한 곳에 몰립니다(우리 실측).
14. 휴대전화 데이터는 경기장 관중 수를 R² 0.77~0.94로 설명합니다 [Botta15]. 서울은 KT LTE 신호 기반 생활인구와 체류인구를 공개하고 있어 [서울 생활인구; KT체류인구26] ELI를 공식 데이터로 검증할 수 있습니다.
15. 상위 분위수 프런티어는 이상치에 강하고 확률변경모형과 비슷한 효율 점수를 냅니다 [Aragon05; Behr10]. N차로의 야간 매출 프런티어는 이를 그래디언트 부스팅으로 구현했습니다 [Friedman01].

---

## (d) 참고문헌 (기획안용 약식)

**동승**
- [Santi14] Santi, P. et al. (2014). Quantifying the benefits of vehicle pooling with shareability networks. *PNAS* 111(37):13290–13294. doi:10.1073/pnas.1403657111
- [Tachet17] Tachet, R. et al. (2017). Scaling law of urban ride sharing. *Sci. Rep.* 7:42868. doi:10.1038/srep42868
- [AlonsoMora17] Alonso-Mora, J. et al. (2017). On-demand high-capacity ride-sharing via dynamic trip-vehicle assignment. *PNAS* 114(3):462–467. doi:10.1073/pnas.1611675114
- [Sarriera17] Morales Sarriera, J. et al. (2017). To share or not to share. *TRR* 2605:109–117. doi:10.3141/2605-11
- [AlonsoGonzalez21] Alonso-González, M.J. et al. (2021). What are the determinants of the willingness to share rides in pooled on-demand services? *Transportation* 48(4):1733–1765. doi:10.1007/s11116-020-10110-2
- [Scholl21] Scholl, L., Oviedo, D., Sabogal-Cardona, O. (2021). Disrupting personal (in)security? *IDB Technical Note* IDB-TN-2361. discovery.ucl.ac.uk/10144495
- [택시발전법 시행규칙 2022] 택시운송사업의 발전에 관한 법률 시행규칙 개정(2022-06-14). 매일신문 2022-06-14 보도. 서울시 미디어허브 2022-01-27(mediahub.seoul.go.kr/archives/2003667)

**병목, 혼잡 가격, 보상**
- [Vickrey69] Vickrey, W.S. (1969). Congestion theory and transport investment. *AER* 59(2):251–260
- [ADL90] Arnott, R., de Palma, A., Lindsey, R. (1990). Economics of a bottleneck. *JUE* 27(1):111–130. doi:10.1016/0094-1190(90)90028-L
- [ADL93] Arnott, R., de Palma, A., Lindsey, R. (1993). A structural model of peak-period congestion. *AER* 83(1):161–179
- [Small82] Small, K.A. (1982). The scheduling of consumer activities: Work trips. *AER* 72(3):467–479
- [DaganzoGarcia00] Daganzo, C.F., Garcia, R.C. (2000). A Pareto improving strategy for the time-dependent morning commute problem. *Transp. Sci.* 34(3):303–311. doi:10.1287/trsc.34.3.303.12296
- [YangTang18] Yang, H., Tang, Y. (2018). Managing rail transit peak-hour congestion with a fare-reward scheme. *TR-B* 110:122–136. doi:10.1016/j.trb.2018.02.005
- [Bliemer10] Bliemer, M.C.J., van Amelsfort, D.H. (2010). Rewarding instead of charging road users. *European Transport* 44:23–40
- [dePalma17] de Palma, A., Lindsey, R., Monchambert, G. (2017). The economics of crowding in rail transit. *JUE* 101:106–122. doi:10.1016/j.jue.2017.06.003
- [RouwendalVerhoef06] Rouwendal, J., Verhoef, E.T. (2006). Basic economic principles of road pricing. *Transport Policy* 13(2):106–114
- [Wardman11] Wardman, M., Whelan, G. (2011). Twenty years of rail crowding valuation studies. *Transport Reviews* 31(3):379–398. doi:10.1080/01441647.2010.519127

**순응과 채택 실증**
- [Ettema10] Ettema, D., Knockaert, J., Verhoef, E. (2010). Using incentives as traffic management tool. *Transportation Letters* 2(1):39–51. doi:10.3328/TL.2010.02.01.39-51
- [Knockaert12] Knockaert, J. et al. (2012). The Spitsmijden experiment: A reward to battle congestion. *Transport Policy* 24:260–272. doi:10.1016/j.tranpol.2012.07.007
- [BenElia11] Ben-Elia, E., Ettema, D. (2011). Rewarding rush-hour avoidance. *TR-A* 45(7):567–582. doi:10.1016/j.tra.2011.03.003
- [Pluntke13] Pluntke, C., Prabhakar, B. (2013). INSINC: A platform for managing peak demand in public transit. *JOURNEYS* (LTA Academy), Sep 2013. web.stanford.edu/~balaji/papers/13INSINC.pdf
- [Merugu09] Merugu, D., Prabhakar, B., Rama, N.S. (2009). An incentive mechanism for decongesting the roads: A pilot program in Bangalore. *ACM NetEcon* 2009
- [Currie10] Currie, G. (2010). Quick and effective solution to rail overcrowding. *TRR* 2146:35–42. doi:10.3141/2146-05. 보조: Currie (2010) Enhancing rail capacity using free fare incentives to shift demand peaks, *WCTR* Lisbon
- [Halvorsen16] Halvorsen, A. et al. (2016). Reducing subway crowding: Analysis of an off-peak discount experiment in Hong Kong. *TRR* 2544:38–46. doi:10.3141/2544-05
- [SFCTA18] San Francisco County Transportation Authority (2018). *Lessons from Perks: Evaluation findings from the BART Perks test program*. sfcta.org
- [Rey16] Rey, D. et al. (2016). An endogenous lottery-based incentive mechanism to promote off-peak usage in congested transit systems. *Transport Policy* 46:46–55. doi:10.1016/j.tranpol.2015.11.010
- [JR동일본] tabiris (2025-05-01), JR동일본 결산 자료 인용. 국토교통성 운수심의회 설명자료(2025-01-23)
- [노쇼17] 현대경제연구원(2017) 예약부도 분석, SBS Biz 2024-12-03 인용
- [S80 고베, S81 교토, S85 COMmmmONS] `research/impact/cases/verification_log.md`

**군중, 역, 퇴장**
- [Helbing07] Helbing, D., Johansson, A., Al-Abideen, H.Z. (2007). Dynamics of crowd disasters: An empirical study. *Phys. Rev. E* 75:046109. arXiv:physics/0701203
- [Still] Still, G.K. Crowd density and flow. gkstill.com/Support/crowd-flow/DensityFlow.html
- [김진호18] 김진호·신민정·유소영·김태완 (2018). 도시철도 및 광역철도 승강장 면적산정식의 개선방안 연구. *대한토목학회논문집* 38(6):991–999. doi:10.12652/Ksce.2018.38.6.0991
- [SGSA] Sports Grounds Safety Authority, Green Guide 퇴장 지침. sgsa.org.uk/physical-factors/circulation/egress
- [C2SMART26] NYU Tandon C2SMART (2026-07-30). What the World Cup taught us about crowd movement. engineering.nyu.edu
- [Ziliaskopoulos00] Ziliaskopoulos, A.K. (2000). A linear programming model for the single destination system optimum dynamic traffic assignment problem. *Transp. Sci.* 34(1):37–49. doi:10.1287/trsc.34.1.37.12281
- [Chalmet82] Chalmet, L.G., Francis, R.L., Saunders, P.B. (1982). Network models for building evacuation. *Fire Technology* 18(1):90–113. doi:10.1007/BF02993491
- [Cordeau07] Cordeau, J.-F., Laporte, G. (2007). The dial-a-ride problem. *Ann. Oper. Res.* 153:29–46. doi:10.1007/s10479-007-0170-8
- [Gavalas14] Gavalas, D. et al. (2014). A survey on algorithmic approaches for solving tourist trip design problems. *J. Heuristics* 20(3):291–328. doi:10.1007/s10732-014-9242-5

**지역 파급, 추가성, 묶음**
- [CoatesHumphreys08] Coates, D., Humphreys, B.R. (2008). Do economists reach a conclusion on subsidies for sports franchises, stadiums, and mega-events? *Econ Journal Watch* 5(3):294–315
- [Bradbury23] Bradbury, J.C., Coates, D., Humphreys, B.R. (2023). The impact of professional sports franchises and venues on local economies. *J. Econ. Surveys* 37(4):1389–1431. doi:10.1111/joes.12533
- [Crompton95] Crompton, J.L. (1995). Economic impact analysis of sports facilities and events: Eleven sources of misapplication. *J. Sport Mgmt* 9(1):14–35. doi:10.1123/jsm.9.1.14
- [Giri24] Giri, A., Sagan, V., Podgursky, M. (2024). The Ballpark Effect. *Appl. Sci.* 14(18). doi:10.3390/app14188134
- [GreenBook26] HM Treasury (2026). *The Green Book: UK Government Guidance on Appraisal*
- [HCA14] Homes and Communities Agency (2014). *Additionality Guide*, 4th ed. (2022-05-24 철회)
- [AdamsYellen76] Adams, W.J., Yellen, J.L. (1976). Commodity bundling and the burden of monopoly. *QJE* 90(3):475–498. doi:10.2307/1886045
- [Schmalensee84] Schmalensee, R. (1984). Gaussian demand and commodity bundling. *J. Business* 57(1):S211–S230. doi:10.1086/296250
- [Stremersch02] Stremersch, S., Tellis, G.J. (2002). Strategic bundling of products and prices. *J. Marketing* 66(1):55–72. doi:10.1509/jmkg.66.1.55.18455
- [SomanGourville01] Soman, D., Gourville, J.T. (2001). Transaction decoupling. *JMR* 38(1):30–44. doi:10.1509/jmkr.38.1.30.18828
- [GourvilleSoman98] Gourville, J.T., Soman, D. (1998). Payment depreciation. *JCR* 25(2):160–174. doi:10.1086/209533
- [Kim09] Kim, J., Bojanic, D.C., Warnick, R.B. (2009). Price bundling and travel product pricing practices used by online channels of distribution. *J. Travel Res.* 47(4):403–412. doi:10.1177/0047287508328658

**야간경제, 예측, 프런티어**
- [Seijas21] Seijas, A., Gelders, M.M. (2021). Governing the night-time city. *Urban Studies* 58(2):316–334. doi:10.1177/0042098019895224
- [GLA18] Greater London Authority (2018). *London at night: An evidence base for a 24-hour city*
- [신지민25] 신지민·홍찬영·이가인·우영진 (2025). 야간경제 활성화를 위한 지역별 수요의 시공간적 분석: 서울시 사례를 중심으로. *한국경제지리학회지* 28(1):52–66. doi:10.23841/egsk.2025.28.1.52
- [서울 생활인구] 서울 열린데이터광장, 서울 생활인구(서울시·KT). data.seoul.go.kr/dataVisual/seoul/seoulLivingPopulation.do
- [KT체류인구26] 디지털데일리 (2026-05-20). KT·서울시 체류인구 데이터 공개
- [Deville14] Deville, P. et al. (2014). Dynamic population mapping using mobile phone data. *PNAS* 111(45):15888–15893. doi:10.1073/pnas.1408439111
- [Botta15] Botta, F., Moat, H.S., Preis, T. (2015). Quantifying crowd size with mobile phone and Twitter data. *R. Soc. Open Sci.* 2:150162. doi:10.1098/rsos.150162
- [Rodrigues17] Rodrigues, F. et al. (2017). A Bayesian additive model for understanding public transport usage in special events. *IEEE TPAMI* 39(11):2113–2126. doi:10.1109/TPAMI.2016.2635136
- [Pereira15] Pereira, F.C., Rodrigues, F., Ben-Akiva, M. (2015). Using data from the web to predict public transport arrivals under special events scenarios. *JITS* 19(3):273–288. doi:10.1080/15472450.2013.868284
- [KoenkerBassett78] Koenker, R., Bassett, G. (1978). Regression quantiles. *Econometrica* 46(1):33–50. doi:10.2307/1913643
- [Aigner77] Aigner, D., Lovell, C.A.K., Schmidt, P. (1977). Formulation and estimation of stochastic frontier production function models. *J. Econometrics* 6(1):21–37. doi:10.1016/0304-4076(77)90052-5
- [Aragon05] Aragon, Y., Daouia, A., Thomas-Agnan, C. (2005). Nonparametric frontier estimation: A conditional quantile-based approach. *Econometric Theory* 21(2):358–389. doi:10.1017/S0266466605050206
- [Behr10] Behr, A. (2010). Quantile regression for robust bank efficiency score estimation. *EJOR* 200(2):568–581. doi:10.1016/j.ejor.2008.12.033
- [Friedman01] Friedman, J.H. (2001). Greedy function approximation: A gradient boosting machine. *Ann. Stat.* 29(5):1189–1232. doi:10.1214/aos/1013203451
- [Meinshausen06] Meinshausen, N. (2006). Quantile regression forests. *JMLR* 7:983–999

---

## (e) 보정 함의: 순응 0.75와 채택률 가정은 방어 가능한가

### e-1. 개념 구분

엔진의 순응 c는 "패키지를 산 사람이 배정된 출발 시각과 동선을 실제로 따르는 비율"이다. 문헌 수치는 서로 다른 것을 잰다.

| 문헌 값 | 무엇을 쟀나 | c와의 관계 |
|---|---|---|
| 고베 0.43, 교토 0.41 | 무료 앱·지도 이용자 중 행동을 바꾼 비율 | 비구속·무결제 조건의 c. **하한** |
| Spitsmijden 약 60% | 하루 €3~7을 받는 자발 참여자의 피크 통행 감소율 | 금전 보상 개인 계약 조건의 c. **중간값 근거** |
| 멜버른 23%, Perks 약 10%, INSINC 7.5~10%(상대) | 등록자 전체(원래 비피크 통행자 포함)의 평균 이동 | 사중 참여자가 섞인 값. c가 아니라 a×c×(1−d)에 가깝다 |
| 노쇼 10~20% (공연장 10%, 음식점 20%) | 예약자가 나타나지 않는 비율 | 선결제·예약의 "출석"만 본 값. c의 **상한** 0.80~0.90 |
| Soman & Gourville | 묶음의 뒤쪽 구성품 결석 증가 | 3차·동승 단계에서 c를 낮추는 방향 |

### e-2. 판정

- **0.75는 "선결제·좌석 예약형" 시나리오로는 방어할 수 있지만, 중앙값으로 쓰기에는 낙관적이다.**
  - 0.75는 측정된 모든 보상형 행동 변화율(0.41~0.60)보다 높다.
  - 대신 선결제 예약의 출석률 상한(0.80~0.90)보다는 낮다.
  - 예: 출석 0.85 × 배정 시각 준수 0.9 ≈ 0.77이므로, 0.75가 되려면 두 단계 모두 높아야 한다.
- 0.75를 지탱하는 설계 조건은 세 가지이고, 기획안에 함께 적어야 한다.
  1. 당일 또는 직전 결제(결제 감가를 피함, Gourville & Soman 1998)
  2. 골목 좌석·동승 좌석 예약과 노쇼 보증금(공연장 노쇼 10% 수준을 목표로)
  3. 지시형이 아니라 슬롯 선택형 화면(고베에서 "지시받는 것"에 대한 불만 확인, S80)
- **권고**
  - 시나리오 세 개로 보고한다: 낙관 0.75(선결제), **중앙 0.60(Spitsmijden 수준)**, 비관 0.43(고베).
  - 엔진 사전분포로는 Beta(9,6)(평균 0.60)을 중앙 시나리오로 추가한다. Beta(12,4)는 "선결제 조건부"라는 이름을 붙인다.
  - 시범의 체크인 로그로 c를 실측해 대체한다는 기존 계획(E2 §3-5)은 유지한다.

### e-3. 채택률 a: 문헌이 가장 크게 경고하는 지점

- 보상형 분산 정책은 모두 "참여자 안에서는 크고 전체에서는 작다"는 결과를 냈다.
  - 멜버른 전체 피크 수요 −1.2~−1.5%.
  - BART는 참여자 10% 이동이 하루 약 170건에 그쳤다.
  - JR동일본 오프피크 정기권은 상시 10~15% 할인과 대대적 홍보에도 구매율 8~9%로, 회사 예상 17%의 절반이었다.
- **E1의 B/C 손익분기 이용률 8.6%(90% 구간 3.4~24.7%)는 대규모 상시 오프피크 상품이 2년 동안 도달한 최고 수준과 같은 크기다.**
  - 시범 단계에서 패키지만으로 B/C 1을 넘기기 어렵다는 E1 결론을 문헌이 뒷받침한다.
  - 주최 계약형 퇴장 분산(참여를 계약으로 확보)이 사업의 축이어야 한다는 E3 결론도 함께 뒷받침한다.
- Bliemer & van Amelsfort(2010)는 참여 50% 이하에서 효과가 충분하고 그 이상은 역효과라고 했다. 이 점은 "높은 채택률을 목표로 할 필요가 없다"는 반대 방향의 근거로도 쓸 수 있다.

### e-4. 지속성

- Spitsmijden은 보상 종료 후 원래대로 돌아갔고, Perks는 35%만 남았다.
- N차로는 행사 밤마다 보상하는 구조라 문제가 작다. 다만 "습관 형성", "보상 없이도 분산이 유지된다"는 주장은 하지 않는다.

### e-5. 우리 가정과 충돌하거나 고쳐야 할 점

1. **군중 밀도: 국지 밀도 보정이 빠져 있다.**
   - Helbing(2007)은 "maximum local densities are twice as high as the average densities"라고 했다. 국내 설계지침도 "이용객 35%가 승강장 25%를 점유"(국지 배율 1.4)를 가정한다.
   - E2 §3-2는 대기 면적 평균 밀도로 "25,000명급·μ 하한 최대 4.9명/㎡, 서울시 심각(≥5) 0분"이라고 했다. 배율 1.4~2를 적용하면 국지 밀도는 6.9~9.8명/㎡로, 심각 단계와 Helbing의 흐름 붕괴 문턱(6명/㎡)을 넘는다.
   - 안전 문장에는 "평균 기준"임을 밝히거나 국지 배율을 넣어 다시 계산해야 한다.
2. **늦게 떠나는 비용 γ < 대기 비용 α 가정에는 직접 문헌이 없다.**
   - 엔진은 γ = 0.25α, β = 993원/분(재보정 p_e로 역산)을 쓴다. 출근 통행 문헌(Small 1982 계열)은 지각 비용을 크게 본다.
   - 행사 후 귀가에서 늦게 떠나는 비용이 작다는 것은 맥락상 타당하지만 가정이다. "실측 이른 출발 비율 p_e로 보정한 값"이라고 쓰고, Small의 수치는 인용하지 않는다(원문 미확인).
3. **대기 가중 2는 문헌과 맞는다.** 입석 혼잡 배수 평균 2.32(Wardman & Whelan 2011)다. 역 대합실 입석 대기에는 2.3을 써도 된다.
4. **여성 구매자의 동승 성사율이 따로 낮을 수 있다.**
   - 동성 제약(법정)과 여성의 낮은 동승 선택 오즈(0.644배, Scholl 2021)가 겹친다.
   - E2 §3-3의 성사율(57~85%)을 성별로 나눠 보고하고, 대형 승합 혼성 그룹이나 여성 전용 그룹 옵션을 검토할 필요가 있다.
5. **묶음의 뒤쪽 구성품 이행.** Soman & Gourville(2001)에 따르면 3차와 귀가 동승의 이행률이 1차보다 낮을 수 있다. 엔진이 단계별로 같은 c를 쓰고 있다면 단계별 감쇠를 민감도에 넣는다.
6. **추첨형 보상.** 선호는 높지만(INSINC 87.6%) 이동 효과는 균형 예측보다 작다(Rey 2016). 추첨을 쓰면 고베 보정 수용률 곡선(4,600원에서 65%)을 그대로 쓰면 안 된다.
7. **INSINC "7.49%"는 상대 변화다.** 피크 비중 37.1% → 34.4%가 −7.3%로 표기된다. 퍼센트포인트로는 약 2.7%p다. "7.5%가 이동했다"로 쓰면 틀린다.
8. **문헌 판 갱신.** E1은 Green Book 2022를 인용하지만 현행은 2026년판이다. HCA Additionality Guide는 2022-05-24 철회됐으므로 "관행 참고값"으로 표기한다.
9. **출발 분포 교차 확인(긍정).** 우리 공연 밤 "종료 전 4.3%"는 MetLife 접전 경기의 종료 전 이탈 4%와 같은 크기다(C2SMART 2026).

---

## 6. 인용하지 말 것 (미확인 또는 불일치)

| 항목 | 이유 |
|---|---|
| Small (1982)의 β/α≈0.61, γ/α≈2.4 | 원문(AER)을 열지 못했고 2차 자료에서도 수치를 확인하지 못함 |
| TCQSM 3판(TCRP 165) Fruin 대기공간 LOS 표 | TRB 서버 접속 거부. 김진호 외(2018), Helbing(2007)으로 대체 |
| Still "5명/㎡ 최대 권장" | Still 본인 페이지에서 확인 안 됨(2~3명/㎡ 임계 밀도만 확인) |
| Green Guide "8분 퇴장 기준" | 북아일랜드 Red Guide 표현으로 보이며 SGSA 페이지에 없음 |
| Kuehn "Game Day Spillovers"(경기당 5천 달러) | 언론 인터뷰로만 확인 |
| BIS(2009) 추가성 평균(사중 39.5%, 전위 21.5%, 누출 15.8%) | PDF 인코딩 손상으로 대조 실패 |
| Brida & Scuderi (2013)의 체류 기간-지출 관계 | 원문 서버 접속 실패 |
| 홍콩 MTR 조기 할인의 이동률·탄력성 수치 | MIT DSpace 429 응답. 초록에는 수치 없음 |
| Wang et al. (arXiv 2025) "여성 73.30% 야간 동승 거부" | 초록에 없음. 동승이 아닌 호출 서비스 연구 |
| Scholl et al. "여성 동승 64.4% 감소" 문구 | 오즈비 0.644를 감소율로 오기. "오즈 약 3분의 2"로 쓸 것 |
| Washington Metro 비피크 요금 효과 | 이번에 찾지 못함. 미국 사례는 BART Perks로 대체 |
| JR동일본 구매율의 1차 자료 수치 | 국토교통성 자료에서 해당 쪽이 이미지라 추출하지 못함. tabiris(결산 자료 인용)로만 확인 |
