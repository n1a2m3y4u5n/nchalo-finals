# R4. N차로 기획안 추가 학술 근거: 추천·코스·퇴장·소비·가격·상인·학습

작성 2026-11-26. R1(`R1_papers.md`)이 다루지 않은 일곱 분야의 문헌을 원문으로 확인했다. 분야는 숨은 장소 추천과 방문 분산, 다중 거점 코스, 행사 퇴장과 군중 밀도, 문화·체험 소비와 야간관광, 예약금과 유연 상품, 소상공인 플랫폼 참여, 콜드스타트와 탐색-활용이다. R1에 있는 문헌과 R1 '6. 인용하지 말 것'의 항목은 다시 넣지 않았다.

- 확인 방법
  - 출판사 페이지, doi.org, arXiv, PMC·Europe PMC, J-STAGE, KoreaScience, 기관 저장소의 원문을 WebFetch로 열었다.
  - 초록이 막힌 경우 OpenAlex, Crossref, Europe PMC API로 서지와 초록을 대조했다.
  - PDF는 받아서 pdftotext로 본문을 추출한 뒤 수치를 검색했다(Gallego & Phillips 2004, Kimes 2011, Ito·Ida·Tanaka 작업논문 등).
  - 분야 2의 KU Leuven 저자 원고 두 편은 텍스트 변환 서비스(r.jina.ai)로 읽었다.
- 확인 상태 표기
  - **[확인]**: 본문이나 전문에서 인용할 수치를 직접 봤다.
  - **[초록 확인]**: 초록이나 서지 레코드에서 봤다. 이런 문헌은 초록에 있는 결론과 수치만 인용한다.
  - **[미확인]**: 열지 못했거나 기대한 수치가 원문에 없었다. 인용하지 않는다(10절).
- 한계
  - 조사 도중 세션의 웹 검색 한도(200회)가 소진됐다. 그 뒤로는 DOI와 URL을 이미 아는 문헌만 직접 열었다.
  - 그래서 분야 1, 2, 5, 7의 한국(KCI) 문헌과 POI·음식점 추천에 밴딧을 쓴 논문은 찾지 못했다. 국내 문헌은 분야 3, 4, 6에 모여 있다.
  - 이 공백은 10절에 적었고, 검색 한도가 다시 차면 보완한다.

---

## 0. 요약: 기획안에 바로 쓸 근거 10개

| # | 근거 (한 줄) | 기획안 위치 | 키, 상태 |
|---|---|---|---|
| 1 | 그룹별 출발 시각을 계산해 내보내면 전체 퇴장 시간은 약 5% 늘고 최대 밀도는 35% 준다. | 4-4 차별성, 주최사 B2B 영업 | [Murakami20] 확인 |
| 2 | 역 체류 상한(ρmax·S)과 열차 반출률(2C/Δt)로 퇴장 그룹 수와 시차를 정하는 규제퇴장 식이 있고, 개찰기 25명/분/대·계단 35명/분/m(행사 43)·승강장 0.45㎡/인 같은 설계 계수가 공식 지침에 있다. | 4-5 퇴장 LP 제약과 계수 | [Miyagawa23] 확인, [NetworkRail23] 확인 |
| 3 | 행정안전부 가이드라인(2024)은 관람객 1만 명 이상 경기장을 중점관리대상으로 지정하고 개최자에게 분산퇴장 유도를 요구하며, 실외 위험 기준을 5인/㎡로 둔다. | 주최사 영업, 정책 정합성, 8장 안전 지표 | [MOIS24] 확인 |
| 4 | 덜 알려진 명소 정보를 받은 관광객은 인기 명소 주변 관측 확률이 88% 낮았고 만족도는 차이가 없었다. 반면 일반 협업 필터링은 113만 명 무작위 실험에서 총합 다양성을 낮췄다. | 4-4 차별성(분산 항을 목적함수에 명시) | [Mitas23] 확인, [LeeHosanagar19] 초록 확인 |
| 5 | 거점을 삽입한 뒤 개선하는 반복 지역 탐색은 시간창 오리엔티어링의 단일 경로 표준 68개 인스턴스(Solomon·Cordeau 기반)에서 최적해 대비 평균 1.8% 격차를 평균 1.0초에 냈다. | 4-5 코스 엔진, 8장 벤치마크 | [Vansteenwegen09] 확인 |
| 6 | 전역 계수에 개인·아이템 계수를 더한 혼합모형은 링크드인 채용 추천 지원을 20~40% 늘렸고, 가우시안 사전 로지스틱 + 톰슨 샘플링은 광고 실험에서 LinUCB·ε-greedy보다 후회가 낮고 지연 피드백에 강했다. | 4-5 취향 모형 | [Zhang16] 초록 확인, [ChapelleLi11] 확인 |
| 7 | 판매자가 나중에 배정하는 할인 상품(유연 상품)은 수요가 거점 사이에 고르지 않을 때 이득이 가장 크고(유연 운임을 특정 할인 운임과 같게 둔 시뮬레이션에서 기대 수입 +17%), 식당 고객 4분의 3 이상이 할인 대가로 비혼잡 시간 이동에 동의했다. | 4-4 상품 정의, 사업모델 | [GallegoPhillips04] 확인, [Susskind04] 초록 확인 |
| 8 | 그루폰 참여 식당의 42%가 손해를 봤고, 연구자는 유휴 용량에만 할인을 걸라고 권고했다. | 사업모델, 상인 모집 | [Dholakia10] 확인 |
| 9 | 예치형 약정은 수락률이 13.7%(보상형 90.0%)로 낮지만 수락자의 이행은 13.2%p 높았고, 작은 벌금은 가격으로 읽혀 위반이 늘 수 있다. | 예약금 설계(환급형 보증 + 별도 준수 보상) | [Halpern15] 초록 확인, [GneezyRustichini00a] 초록 확인 |
| 10 | 691가구에 피크 가격 3단계를 무작위 배정하자 14.0·15.4·16.6%로 단조 감소했고 반복해도 유지됐지만, 요청만 한 효과는 반복하면 사라졌다. | 8장 분산 보상액 무작위 실험 설계 | [Ito18] 확인(작업논문) |

---

## 1. 관광·도시 추천의 인기 편향 완화와 방문 분산

이 분야의 결론은 세 가지다. 첫째, 덜 알려진 장소 정보만 줘도 실제 방문이 옮겨 가고 만족도는 떨어지지 않는다(Mitas 2023, 무작위 현장실험). 둘째, 일반 협업 필터링은 사람들을 같은 곳으로 모은다(Lee & Hosanagar 2019). 셋째, 분산 가중치는 적당할 때만 양쪽 모두에 이롭다(Merinov & Ricci 2024). N차로는 정보 넛지에 가격 유인을 더하고, 분산을 목적함수에 명시한다는 점에서 이 연구들과 이어지면서 다르다.

**[Mitas23] Mitas, O., Badal, R., Verhoeven, M., Verstraten, K., de Graaf, L., Mitasova, H., Weijdema, W., Klijs, J. (2023). Tell me where to go: An experiment in spreading visitor flows in the Netherlands. *IJERPH* 20(8):5441. doi:10.3390/ijerph20085441** [확인, Europe PMC 전문]
- 설계: 2×2 무작위 배정이다. 정보 종류(인기 명소 또는 정책 우선 명소)와 전달 방식(수동형 앱 또는 대화형 추천 'Zoey')을 교차했다. 269명을 배정했고(조건별 71, 65, 61, 72명), GPS 자료는 155명, 마지막 날 평가는 132명이 남겼다.
- 방문 분산 결과
  - 정책 정보·수동형 집단은 인기 명소 근처에서 기록될 확률이 0.12배였다(본문 "88% less").
  - 정책 정보 집단은 정책 명소 근처에서 기록될 확률이 1.8배(수동형)~2.0배(대화형)였다.
  - 정책 정보·대화형 집단은 도심에서 기록될 확률이 0.15배였다.
- 경험 결과: 긍정 감정(F=1.028, p=0.3812)과 휴가 총점(F=0.5418, p=0.6546)에 차이가 없었다. 정보원 평가는 대화형 6.7~7.3점, 수동형 약 5점이었다(F=10.11, p<0.001).
- 활용: 8장 검증 설계(무작위 배정, 위치 추적, 만족도 동시 측정의 본보기)와 4-4 차별성(정보만으로도 이동이 바뀌며, N차로는 여기에 가격 유인과 출발 시각 배정을 더함).
- 예시 문장: "네덜란드 무작위 현장실험에서 덜 알려진 명소 정보를 받은 관광객은 인기 명소 주변에서 관측될 확률이 88% 낮았지만, 휴가 감정과 만족도는 통계적으로 차이가 없었습니다 [Mitas23]."

**[Merinov24] Merinov, P., Ricci, F. (2024). Positive-sum impact of multistakeholder recommender systems for urban tourism promotion and user utility. *RecSys '24*:939–944. doi:10.1145/3640457.3688173** [초록 확인, 볼차노대 저장소]
- 확장판: Merinov, P., Ricci, F. (2026). Positive-sum impact of multistakeholder recommendations for urban tourism. *Applied Soft Computing* 190:114582. doi:10.1016/j.asoc.2026.114582 [초록 확인]
- 세 관광도시 로그로 시뮬레이션했다. 관광객 효용과 덜 알려진 장소 홍보를 선형으로 섞은 추천이 관광객 효용을 높이면서 인기 장소 방문객도 줄였고, 저자는 이를 "positive-sum impact"라고 불렀다.
- 홍보 가중치가 너무 작거나 너무 크면 관광지와 관광객 모두 손해를 본다.
- 활용: 4-5 알고리즘(숨은 골목 가중치 λ를 적당한 범위에 둠)과 8장(가중치를 여러 단계로 나눠 시범에서 실측).
- 예시 문장: "관광객 효용과 비인기 장소 홍보를 선형 결합한 추천은 이용자 효용과 인기 장소 혼잡 완화를 함께 달성할 수 있지만, 홍보 가중치가 지나치면 양쪽 모두 손해를 봅니다 [Merinov24]. N차로는 이 가중치를 시범에서 여러 단계로 나눠 실측합니다."

**[Merinov22] Merinov, P., Massimo, D., Ricci, F. (2022). Sustainability driven recommender systems. *IIR 2022*, CEUR-WS Vol-3177, paper22. ceur-ws.org/Vol-3177/paper22.pdf** [확인, 전문]
- 목적식은 max Σ x_i·[u_v,i + α·u_e,i(t)]이고, 환경효용은 u_e(t) = 1 − (occupancy/maxcapacity)²다. 정원에 차면 0이 되고 넘으면 음수가 된다.
- 실험 설정은 POI 20곳, 정원 10명, 여행자 유형 5종, 도착률 분당 1.4명이다. 새 이용자는 여행자 유형을 스스로 골라 콜드스타트를 처리한다.
- α=0.2에서 "RS greatly improves environment utility while slightly reducing user utility"였고, α=4에서는 정원 제약을 모두 지켰다. 결과는 그림으로만 제시돼 수치표는 없다.
- 활용: 4-5 알고리즘(N차로 코스 목적함수의 거점 정원 항과 같은 구조), 4-4 차별성(가상 마을 시뮬레이션이며 실제 준수와 가격을 다루지 않음).

**[Migliorini21] Migliorini, S., Carra, D., Belussi, A. (2021). Distributing tourists among POIs with an adaptive trip recommendation system. *IEEE Trans. Emerging Topics in Computing* 9(4):1765–1779. doi:10.1109/TETC.2019.2920484** [초록 확인, OpenAlex]
- 앞서 내보낸 추천이 만들 혼잡과 과거 혼잡 추정치를 함께 반영해 일정을 짠다. 다목적 최적화를 분산 모의 담금질로 풀고, 베로나카드 실제 방문 자료에서 추천 품질을 유지하며 과밀을 피했다.
- 활용: 4-5 알고리즘(관객을 순차 배정하면서 잔여 정원을 갱신하는 방식의 선례).

**[Balakrishnan21] Balakrishnan, G., Wörndl, W. (2021). Multistakeholder recommender systems in tourism. CEUR-WS Vol-2974, paper3. ceur-ws.org/Vol-2974/paper3.pdf** [확인, 전문]
- 암스테르담 Airbnb 매물로 사용자 조사(N=101)를 했다. 재순위 기준별 긍정 응답은 이용자 효용 기준 "over 64%", 공급자 효용 기준 "less than 40%", 도시 효용 기준 46%였다.
- 다른 이해관계자 때문에 결과가 달라질 수 있음을 수용한 비율은 73.3%, 다른 이해관계자 이익이 반영될 때 알려줘야 한다는 비율은 81.2%였다.
- 활용: UX와 사업모델(분산 배정의 이유를 결제 화면에 고지).
- 예시 문장: "관광 추천 이용자의 81.2%는 다른 이해관계자의 이익이 추천에 반영될 때 이를 알려 주기를 원했습니다 [Balakrishnan21]. N차로는 '혼잡 분산에 협조하는 대가로 할인한다'는 교환 조건을 결제 화면에 명시합니다."

**[LeeHosanagar19] Lee, D., Hosanagar, K. (2019). How do recommender systems affect sales diversity? A cross-category investigation via randomized field experiment. *Information Systems Research* 30(1):239–259. doi:10.1287/isre.2018.0800** [초록 확인, Wharton 워킹페이퍼 초록]
- 북미 대형 소매업체에서 상품 82,290개, 이용자 1,138,238명을 대상으로 무작위 현장실험을 했다. 협업 필터링은 총합 판매 다양성을 낮췄고, 개인 소비 다양성은 오히려 늘 수 있었다. 틈새 상품은 절대 판매가 늘었지만 점유율은 줄었다.
- 함께 인용: Fleder, D., Hosanagar, K. (2009). Blockbuster culture's next rise or fall. *Management Science* 55(5):697–712. doi:10.1287/mnsc.1080.0974 [초록 확인]. "Recommenders can push each person to new products, but they often push users toward the same products."
- 활용: 4-4 차별성(일반 협업 필터링만 쓰면 잠실새내 쏠림이 강화되므로 분산 항을 목적함수에 명시함).
- 예시 문장: "113만 명 대상 무작위 현장실험에서 협업 필터링은 개인의 탐색은 넓혔지만 비슷한 이용자를 같은 상품으로 몰아 총합 다양성을 낮췄습니다 [LeeHosanagar19]. 그래서 N차로는 취향 점수와 별도로 골목 분산 항을 목적함수에 둡니다."

**[Massimo21] Massimo, D., Ricci, F. (2021). Popularity, novelty and relevance in point of interest recommendation: An experimental analysis. *Information Technology & Tourism* 23(4):473–508. doi:10.1007/s40558-021-00214-5** [초록 확인]
- 온라인 사용자 연구에서 인기 POI를 주로 추천한 시스템은 정밀도는 높았지만 새롭고 적합한 추천을 만드는 능력이 떨어졌다. 적합성과 참신성을 함께 노린 시스템이 이용자가 좋아한 항목에서 가장 좋은 성과를 냈다.
- 활용: 8장 KPI(정밀도 외에 참신성·커버리지 지표를 둠). 지표 정의는 Kaminskas, M., Bridge, D. (2016). Diversity, serendipity, novelty, and coverage. *ACM TiiS* 7(1):1–42. doi:10.1145/2926720 [초록 확인]을 따른다.

**[Abdollahpouri17/19] Abdollahpouri, H., Burke, R., Mobasher, B. (2017). Controlling popularity bias in learning-to-rank recommendation. *RecSys '17*:42–46. doi:10.1145/3109859.3109912; (2019). Managing popularity bias in recommender systems with personalized re-ranking. arXiv:1901.07555** [초록 확인]
- 2017년 논문은 정규화로 롱테일 커버리지와 정확도의 교환을 조절했고 "without substantial loss in ranking performance"를 보고했다. 2019년 논문은 어떤 추천기에도 붙일 수 있는 "post-processing step" 재순위화를 제안했다.
- 활용: 4-5 알고리즘(숨은 골목 가중을 취향 점수 뒤의 후처리 재순위로 구현).

**[Luca16] Luca, M. (2016). Reviews, reputation, and revenue: The case of Yelp.com. *Harvard Business School Working Paper* 12-016(2016년 3월 개정). econpapers.repec.org/RePEc:hbs:wpaper:12-016** [초록 확인]
- 워싱턴주 세무 자료와 Yelp 평점의 반올림 경계를 쓴 회귀불연속 설계다. "a one-star increase in Yelp rating leads to a 5-9 percent increase in revenue". "ratings do not affect restaurants with chain affiliation".
- 활용: 사업모델(플랫폼 노출의 한계효과는 체인이 아닌 독립 점포에서 크다).
- 예시 문장: "온라인 평판 노출은 독립 음식점 매출을 별점 1점당 5~9% 움직였지만 체인점에는 영향이 없었습니다 [Luca16]. 플랫폼 노출의 효과는 N차로가 겨냥하는 골목 독립 점포에서 가장 큽니다."

**연구 공백 근거**: Banerjee, A. (2023). Fairness and sustainability in multistakeholder tourism recommender systems. *UMAP '23*:274–279. doi:10.1145/3565472.3595607 [초록 확인]은 "little attention has been given to generating sustainable recommendations"라고 썼다. Banerjee, A., Banik, P., Wörndl, W. (2023). A review on individual and multistakeholder fairness in tourism recommender systems. *Frontiers in Big Data* 6:1168692. doi:10.3389/fdata.2023.1168692 [초록 확인]은 과잉관광과 과소관광을 함께 고려해야 한다고 결론 내렸다. 4-4 차별성의 "선행연구는 시뮬레이션과 연구계획 단계"라는 문장에 쓴다.

---

## 2. 다중 거점 코스 추천과 오리엔티어링

이 분야의 결론은 N차로 코스 문제가 이미 표준 벤치마크와 성능 기록이 있는 문제 계열(OPTW, TOPTW, MCTOPMTW)에 속한다는 것이다. 삽입 기반 지역 탐색은 표준 인스턴스에서 최적해 대비 평균 1.8% 격차를 약 1초에 낸다. 다만 확인한 원문 중 2-opt를 명시한 것은 없으므로, N차로의 "탐욕 삽입 + 2-opt"는 "삽입 후 순서 개선"이라는 같은 계열로 설명하고 2-opt 자체의 성능 수치는 인용하지 않는다.

**[Vansteenwegen09] Vansteenwegen, P., Souffriau, W., Vanden Berghe, G., Van Oudheusden, D. (2009). Iterated local search for the team orienteering problem with time windows. *Computers & Operations Research* 36(12):3281–3290. doi:10.1016/j.cor.2009.03.008** [확인, KU Leuven 저자 원고 전문]
- 알고리즘은 삽입 단계("The insertion step tries to add new visits to a tour, one by one.")와 shake 단계("The Shake Step is used to escape local optima.")로만 이루어진다.
- Righini & Salani가 만든 단일 경로 68개 인스턴스(Solomon 기반 58개, Cordeau 기반 10개)에서 "The average gap with the optimal solution for all these instances is only 1.8%." "The average computation time is 1.0 seconds." 최악의 경우는 "with 288 locations, the gap is 9.4%"였다.
- 경로 3~20개인 다중 경로 39개 인스턴스에서는 평균 17.9초가 걸렸고 최악 격차는 10.0%였다. 정확해법의 가장 빠른 방법은 "more than 400 seconds"가 걸렸다(Pentium 4 1.8GHz).
- 연구 동기는 개인화 전자 관광 가이드이며, 원문은 "it is required to solve TOPTW with high quality in only a few seconds."라고 썼다.
- 활용: 4-5 알고리즘, 8장 검증 설계.
- 예시 문장: "N차로의 코스 생성기는 거점을 하나씩 삽입한 뒤 순서를 개선하는 구조로, 같은 계열의 반복 지역 탐색은 표준 벤치마크 68개 인스턴스에서 최적해 대비 평균 1.8% 격차를 평균 1.0초에 냈습니다 [Vansteenwegen09]."

**[Aghezzaf16] Aghezzaf, B., El Fahim, H. (2016). Iterated local search algorithm for solving the orienteering problem with soft time windows. *SpringerPlus* 5:1781. doi:10.1186/s40064-016-3440-6** [확인, PMC 전문]
- 벤치마크: "29 VRPTW test instances of Solomon", "10 Multi-depot Vehicle Routing Problem (MDVRP) test instances of Cordeau", Montemanni & Gambardella의 C200, R200, RC200, PR11-20 묶음.
- 표 3은 Vansteenwegen09의 ILS를 기준 CPU로 환산해 다시 보고한다(최고 기지해 대비 격차, 괄호는 계산 시간).

| 인스턴스 묶음 | 격차 (계산 시간) |
|---|---|
| C100 | 1.2% (0.2초) |
| R100 | 2.0% (0.2초) |
| RC100 | 3.1% (0.2초) |
| PR01-10 | 4.7% (1.0초) |
| C200 | 2.3% (0.9초) |
| R200 | 3.3% (0.9초) |
| RC200 | 3.6% (0.8초) |
| PR11-20 | 9.6% (1.1초) |

- 저자들의 HILS는 같은 묶음에서 0.3~9.4% 격차, 0.1~8.3초였다.
- 활용: 8장 검증 설계(N차로 코스 엔진도 같은 인스턴스로 격차와 응답 시간을 함께 보고).

**[Souffriau13] Souffriau, W., Vansteenwegen, P., Vanden Berghe, G., Van Oudheusden, D. (2013). The multiconstraint team orienteering problem with multiple time windows. *Transportation Science* 47(1):53–63. doi:10.1287/trsc.1110.0377** [초록 확인, EconPapers]
- 거점마다 시간창이 하나 이상 있는 문제다. ILS와 GRASP 하이브리드로 "an average run has a score gap of only 5.19% with known high quality solutions", "using 1.5 seconds of computational time"이었다. "For 32% of the test instances, the known high quality solution was found or improved."
- Gunawan16에 따르면 추가 제약은 "budget limitations for entrance fees and 'max-n type constraints'"이고 해법은 "suited for solving problems in real-time"이다.
- 활용: 4-5(공방 클래스·심야 영화 회차는 복수 시간창, 패키지 유형별 거점 수와 종류 제한은 max-n type 제약).
- 예시 문장: "공방 클래스 회차나 심야 영화 상영 시각처럼 한 거점이 여러 시작 시각을 갖는 상황은 다중 시간창 팀 오리엔티어링(MCTOPMTW)으로 정식화되며, 이 문제는 평균 1.5초에 기존 고품질 해 대비 5.19% 격차로 풀렸습니다 [Souffriau13]."

**[Gunawan16] Gunawan, A., Lau, H.C., Vansteenwegen, P. (2016). Orienteering problem: A survey of recent variants, solution approaches and applications. *EJOR* 255(2):315–332. doi:10.1016/j.ejor.2016.04.059** [확인, 저자 원고 전문 앞부분]
- 변형 정의: OPTW는 "a visit to a node can only start during this time window", TOPTW는 "The OPTW is extended to the TOPTW when m > 1.", 필수 방문이 있는 변형은 "It is required to perform all mandatory tasks over the planning horizon". 시간 의존 OP(TDOP)에 시간창을 더한 TDOPTW도 정리했다.
- 2010년 이후 "71 additional references"가 늘었고, ILS와 SAILS가 "currently the state-of-the-art algorithms for the OPTW and TOPTW problems"라고 정리했다. "several mobile and web-based decision support applications have been introduced".
- 활용: 4-5 문제 정의, 4-4 관련 연구.

**[Lim15] Lim, K.H., Chan, J., Leckie, C., Karunasekera, S. (2015). Personalized tour recommendation based on user interests and points of interest visit durations. *IJCAI-15*:1778–1783. ijcai.org/proceedings/2015/253** [초록 확인]
- "Our tour recommendation problem is modelled using a formulation of the Orienteering problem," "considers user trip constraints such as time limits and the need to start and end at specific POIs." 4개 도시 Flickr 자료로 체류 시간 기반 관심도가 방문 빈도 기반보다 낫다는 결과를 냈다.
- 활용: 4-5(시작점은 경기장 출구, 종료점은 막차 정류장, 시간 예산은 막차 시각까지).

**[Lim17] Lim, K.H., Chan, J., Karunasekera, S., Leckie, C. (2017). Personalized itinerary recommendation with queuing time awareness. *SIGIR 2017*:325–334. doi:10.1145/3077136.3080778** [초록 확인]
- 기존 시스템은 "do not automatically determine and consider queuing times"이며, 대기는 "longer queuing times at peak hours"처럼 시각에 따라 달라진다. 5개 테마파크, 9년치 Flickr 자료로 평가했다.
- 활용: 4-4 차별성. 기존 연구는 대기를 주어진 값으로 보고 피하는 코스를 짰지만, N차로는 관객마다 시각과 골목을 다르게 배정해 대기 자체를 줄인다.

**[Lim19] Lim, K.H., Chan, J., Karunasekera, S., Leckie, C. (2019). Tour recommendation and trip planning using location-based social media: A survey. *Knowledge and Information Systems* 60(3):1247–1275. doi:10.1007/s10115-018-1297-4** [초록 확인]
- 현실 제약으로 "limited time for touring, uncertain traffic conditions, inclement weather," "group travel, queuing times and crowdedness."를 꼽았다.
- 활용: 4-4. N차로는 이 가운데 혼잡을 개인 추천의 제약이 아니라 집단 배정의 목표로 다룬다.

**[Gavalas15] Gavalas, D., Kasapakis, V., Konstantopoulos, C., Pantziou, G., Vathis, N., Zaroliagis, C. (2015). The eCOMPASS multimodal tourist tour planner. *Expert Systems with Applications* 42(21):7303–7316. doi:10.1016/j.eswa.2015.05.046** [초록 확인]
- 대중교통을 반영하고("incorporates multimodality (i.e. time dependency) within its routing logic") 식당 방문을 일정에 넣었다("scheduling lunch breaks at affordable restaurants"). 아테네와 베를린에서 "positive user attitude"를 보고했다.
- 활용: 4-4. 거점과 대중교통을 한 코스로 묶은 선례는 있지만, 행사 직후 집중 수요에 막차·동승 귀가와 출발 시각 배정까지 묶은 것은 N차로가 다르다. R1의 Gavalas et al. (2014) J. Heuristics 서베이와는 다른 문헌이다.

**[Anagnostopoulos17] Anagnostopoulos, A., Atassi, R., Becchetti, L., Fazzone, A., Silvestri, F. (2017). Tour recommendation for groups. *Data Mining and Knowledge Discovery* 31(5):1157–1188. doi:10.1007/s10618-016-0477-7** [초록 확인]
- "Making the entire group as happy as possible in general conflicts with the objective" that "no member becomes disappointed." 그룹 전체 만족, 개인 만족, 코스 길이를 함께 고려한 정식화를 제시했다.

**[Masthoff04] Masthoff, J. (2004). Group modeling: Selecting a sequence of television items to suit a group of viewers. *User Modeling and User-Adapted Interaction* 14(1):37–85. doi:10.1023/B:USER.0000010138.79319.fd** [초록 확인]
- "Average Strategy (a.k.a. Additive Utilitarian), the Average Without Misery Strategy and the Least Misery Strategy"를 검토했고, 참가자는 공정성과 개인 불만 회피를 중시했다. 순서에서는 첫 항목과 마지막 항목이 만족도에 크게 작용했다.
- 활용: 4-5(2~4명 동행 그룹 점수는 평균을 쓰되 한 명이라도 매우 낮게 본 거점은 뺌). 마지막 항목 효과는 "귀가 직전 마지막 거점의 품질을 보장한다"는 설계 문장에 쓴다.

**[RuizMeza22] Ruiz-Meza, J., Montoya-Torres, J.R. (2022). A systematic literature review for the tourist trip design problem. *Operations Research Perspectives* 9:100228. doi:10.1016/j.orp.2022.100228** [초록 확인]
- 관광 일정 설계 문제에서 "being the Orienteering Problem the most widely applied in specialized literature."
- 활용: 4-5 모형 선택 근거.

**보조 문헌**
- Vansteenwegen, P., Souffriau, W., Van Oudheusden, D. (2011). The orienteering problem: A survey. *EJOR* 209(1):1–10. doi:10.1016/j.ejor.2010.03.045 [초록 확인]. "challenging applications in logistics, tourism and other fields were modelled as orienteering problems".
- Labadie, N., Mansini, R., Melechovský, J., Wolfler Calvo, R. (2012). The team orienteering problem with time windows: An LP-based granular variable neighborhood search. *EJOR* 220(1):15–27. doi:10.1016/j.ejor.2012.01.030 [초록 확인]. "allowing to improve the best know values for 25 test instances."(원문 오타 그대로)
- Montemanni, R., Gambardella, L.M. (2009). An ant colony system for the team orienteering problem with time windows. *Foundations of Computing and Decision Sciences* 34(4):287–306 [초록 확인]. c/r/rc200, pr11-20 인스턴스의 출처다.
- Lim, K.H. et al. (2018). *Knowledge and Information Systems* 54(2):375–406. doi:10.1007/s10115-017-1056-y [초록 확인]. "a weighted updating of user interests based on the recency of their POI visits"로 10개 도시 자료를 썼다. 취향 갱신 부분에서 톰슨 샘플링과 짝지어 쓴다.

**N차로 제약과 문제 변형 이름의 대응**

| N차로 제약 | 대응 변형 | 근거와 상태 |
|---|---|---|
| 거점 영업시간 | OPTW, 사람이 여럿이면 TOPTW | Gunawan16 [확인], Vansteenwegen09 [확인] |
| 공방·영화 회차(고정 시작 시각) | 복수 시간창(MCTOPMTW). 각 회차를 폭이 좁은 시간창으로 보고 하나를 고름 | Souffriau13 [초록 확인]. 회차를 시간창으로 보는 해석은 N차로 팀의 모형화 |
| 막차 마감 | 종료 노드가 정해진 시간 예산(Tmax) | Lim15 [초록 확인] |
| 패키지 유형별 거점 수(1~3)와 종류 | max-n type 제약 | Gunawan16이 설명한 Souffriau13의 제약 |
| 시간대별 이동 시간(대중교통, 막차) | 시간 의존 OP(TDOPTW) | Gunawan16 [확인] |
| 귀가 교통 노드 등 반드시 들를 지점 | 필수 방문 OP | Gunawan16 [확인] |
| 거점 좌석 용량과 혼잡 | 표준 OP 변형에는 없음. 대기를 다룬 Lim17이 가장 가까움 | 4-4 차별성 근거 |
| 동행 그룹 | 그룹 투어 추천과 집계 전략 | Anagnostopoulos17, Masthoff04 [초록 확인] |

---

## 3. 행사·경기장 퇴장과 군중 밀도

이 분야의 결론은 "구역별로 시차를 두고 내보내면 퇴장 시간은 조금 늘고 최대 밀도는 크게 준다"는 것이 실험과 시뮬레이션으로 반복 확인됐다는 것이다(Murakami 2020: 시간 +5%, 최대 밀도 −35%). 또 역 처리 능력을 상한으로 놓고 그룹 수와 시차를 닫힌 식으로 정하는 모형(Miyagawa 2023)이 있어, N차로 퇴장 LP의 "역 유입 상한" 제약을 문헌 식으로 쓸 수 있다. 국내에서는 행정안전부 가이드라인(2024)이 1만 명 이상 경기장을 중점관리대상으로 지정하고 주최자에게 분산퇴장 유도를 요구한다. 이것이 주최사 B2B 영업의 제도 근거다.

### 3-1. 시차 퇴장과 역 유입 제어

**[Miyagawa23] Miyagawa, R., Yanagisawa, D., Jia, X., Nishinari, K. (2023). Effective regulated egress at large event venues. *JSIAM Letters* 15:113–116. doi:10.14495/jsiaml.15.113** [확인, J-STAGE 전문]
- 규제퇴장을 "Regulated egress, a method in which people are divided into several groups and each group is allowed to egress in turn"으로 정의한다.
- 행사장에서 약 100m 도로를 거쳐 역에 이르는 모형이다. 역 체류 인원이 ρmax·S를 넘으면 "particles are not allowed to enter the station (entry control)"이 적용된다.
- 역 반출률은 Q2 = 2C/Δt다(C는 열차 1편 탑승 가능 인원, Δt는 배차 간격, 상·하행 합산). 역이 넘치지 않는 그룹 간 시차는 τNS = (Q1−Q2)/Q2 · tG(tG = M/(N·Q1)), 넘침이 없는 최소 그룹 수는 Nmin = M/(ρmax·S − C) · (1 − Q2/Q1)이다.
- 파라미터는 관객 M 40,000명, 역 면적 S 2,000㎡, C 1,000명, Δt 300초, ρmax 3명/㎡, 출구 유량 10명/초이며, 이때 Nmin = 1.6이다(조사 중 검산 일치). 좌석 대기 불편 계수 a=1에서 (Nmin, Ncp) = (1.6, 5), a=2에서 (Nmin, Ncp, Nopt) = (1.6, 3, 5.3)이었다.
- 활용: 4-5 알고리즘(LP의 역 유입 상한 제약과 그룹 수 하한), 8장 검증 설계.
- 예시 문장: "N차로의 시차 퇴장 LP는 역 체류 인원이 ρmax×S를 넘지 않도록 구역별 퇴장 시각을 정하고, 역 반출률은 열차 정원과 배차 간격으로 계산한 2C/Δt를 상한으로 둡니다. 이는 일본 대형 행사장 규제퇴장 모형의 정식화와 같습니다 [Miyagawa23]."

**[Murakami20] Murakami, H., Feliciani, C., Shimura, K., Nishinari, K. (2020). A system for efficient egress scheduling during mass events and small-scale experimental demonstration. *Royal Society Open Science* 7(12):201465. doi:10.1098/rsos.201465** [확인, Europe PMC 전문]
- 초록: "an increase in total egress time by only 5% allowed to reduce the maximum density by 35%."
- 36명 실험(표 4): 동시 퇴장은 36.45초, 최대 밀도 1.099명/㎡였고, 계산된 최적 지연을 적용하자 38.35초, 0.715명/㎡였다. 회의장 예시에서는 밀도가 2.92명/㎡에서 0.41명/㎡로 줄고 퇴장 시간은 255초에서 337초로 늘었다.
- 목적함수는 "the product between egress time and density should be minimized"이고, 경기장에는 "optimal egress time could be roughly estimated in advance based on ticket sales"를 제안했다.
- 활용: 4-4 차별성, 4-5 알고리즘, 주최사 B2B 영업.
- 예시 문장: "그룹별 출발 시각을 계산해 내보낸 실험에서 전체 퇴장 시간은 약 5% 늘었지만 최대 밀도는 35% 줄었습니다 [Murakami20]. N차로는 이 원리를 경기장 밖 역 유입 구간과 골목 체류까지 넓힙니다."

**[Haase16] Haase, K., Al Abideen, H.Z., Al-Bosta, S., Kasper, M., Koch, M., Müller, S., Helbing, D. (2016). Improving pilgrim safety during the Hajj: An analytical and operational research approach. *Interfaces* 46(1):74–90. doi:10.1287/inte.2015.0833** [확인, 함부르크대 공개 PDF]
- 용량 상한은 "somewhat more than one pilgrim per sqm"이고, "Densities higher than 4.4 pilgrims per sqm were considered critical."
- 모형은 "more than three million binary variables and more than 50,000 constraints"이며 "less than five minutes"에 풀렸다. 혼잡 시 "groups may be kept in their camps until the congestion is resolved". 2007~2014년에 군중사고가 없었다. 프란츠 에델만상 수상 논문이다.
- 활용: 4-5(시간대·경로별 집단 배정을 수리계획으로 푼 실운영 선례), 주최사 B2B 영업.
- 예시 문장: "하지(Hajj) 순례자 약 200만 명을 시간대와 경로별로 배정한 혼합정수계획은 자원별 용량을 ㎡당 1명 남짓으로 묶어 2007~2014년 군중사고 없이 운영됐습니다 [Haase16]. N차로의 구역별 퇴장 LP는 같은 구조를 경기장 1회 퇴장 규모로 옮긴 것입니다."

**[Niwa22] 丹羽了, 鷹見竣希, 重中秀介, 大西正輝 (2022). スタジアムにおける分散退場オペレーションの効果分析. DEIM2022 A33-3. proceedings-of-deim.github.io/DEIM2022/papers/A33-3.pdf** [확인, 전문]
- 수용 55,000명 돔 구장을 CrowdWalk로 모형화했다(혼잡도는 2m 이내 접촉 횟수의 합). "分散退場オペレーションを行うことで混雑度を下げる効果がある", "観客数が多くなり混雑度が大きくなる時，分散退場オペレーションの効果は大きくなる".
- 돔 구장에서 그룹 간 시차의 효과는 "25000 人は 250 秒程，30000 人は 300 秒程，35000 人は 400 秒程，40000 人は 500 秒程から変化が少なくなっていて"였다.
- 출구에 가까운 그룹부터 내보내는 순서가 늘 최선은 아니었다(콘코스 폭 때문에 B, A, C 순서가 우세).
- 축구장 수치는 표 1의 관객 범위와 본문 서술이 맞지 않으므로 돔 수치만 쓴다.
- 활용: 4-5(잠실 2만 3천~2만 5천 명 규모에서 구역 간 시차 탐색 범위), 주최사 영업(퇴장 순서도 최적화 대상).
- 예시 문장: "돔 구장 시뮬레이션에서 그룹 간 시차를 늘릴수록 혼잡도가 줄었고, 관객 2만 5천 명이면 약 250초에서 효과가 포화됐습니다 [Niwa22]. N차로는 잠실 규모에서 구역 간 시차를 이 범위에서 탐색하고, 퇴장 순서도 함께 최적화합니다."

**[Urata24] 浦田桂一郎, 柳澤大地, 西成活裕 (2024). 東京ドームからの帰宅シミュレーション. 交通流数理研究会 심포지엄 예고 mstf2024-02. mathematical-society-of-traffic-flow.github.io/symposium/pdf/mstf2024-02.pdf** [확인, 전문 2쪽]
- "入口の流量と出口の流量が釣り合う時が最適である". 콘서트형은 "ドーム退出率が 4.3 [人/sec] 付近になれば，赤信号時間は 80 秒"(청신호 40초 고정), 스포츠형은 "ドーム退出率は 3.5 [人/sec] になるよう規制退場させるのが良い".
- 활용: 4-5(퇴장률을 하류 병목 처리율과 맞추는 균형 제약). 심포지엄 예고이므로 보조 근거로 쓴다.

**[Fukuma21] 福間愛富 외 (2021). スポーツイベントにおける帰宅分散実現のための帰宅行動分析(2): 定量的分析. エンタテインメントコンピューティングシンポジウム2021論文集:313–321. hdl.handle.net/20.500.14094/90008752** [확인, 고베대 저장소 전문]
- 기존 방식의 문제: "退出時間や退出ルートを強制的に分散させる手法で帰宅分散が行われているが，このような指示は観客の不満につながってしまう".
- 노에비어 스타디움 고베의 2019년 평균 관객은 21,257명이다. "試合開始後 120 分から 179 分までの 1 時間に 9268 人が実際 2 つの駅を利用"했고, 두 역의 평소 승차는 "3641 人/日"과 "11090 人/日"이다.
- 경기 종료 후 평균 36분까지 "デーゲームでは 7 割以上の人が，ナイターでは 8 割以上の人が会場を後にしている".
- "少額のインセンティブによって帰宅分散を実現できる可能性"를 제시하고, 대기 시간에 따라 포인트를 주어 주변 음식점에서 쓰게 하는 앱을 설계했다. R1에서 인용한 고베 실증(S80)의 사전 분석 논문이다.
- 활용: 4-4 차별성(강제 분산은 불만을 낳으므로 인센티브로 유도), 8장(통신사 위치 자료 기준선).
- 예시 문장: "고베에서는 관객 약 2만 1천 명 중 9천 2백여 명이 경기 직후 1시간 안에 하루 승차 3천~1만 1천 명 규모의 두 역으로 몰렸고, 연구진은 강제 분산 대신 대기 시간에 비례한 소액 인센티브를 제안했습니다 [Fukuma21]. N차로는 할인과 출발 시각 배정을 하나의 거래로 묶어 이를 한 단계 진전시킵니다."

**[Kaitsuji10] 貝辻正利, 北後明彦 (2010). 大規模イベント「ジャパン・カウントダウン2001」の高密度群集滞留の予見と危機の回避が出来なかった要因に関する事例分析. 神戸大学大学院工学研究科・システム情報学研究科紀要 2:1–13. doi:10.5047/gseku.j.2010.003** [확인, 고베대 저장소 전문]
- "駅の改札処理能力（12,000 人/h）に対して，歩道橋の流出は推計で 23 時～24 時の 1 時間に約 1 万 4 千人...改札待ち滞留が発生".
- 전망 공간 "75 ㎡、平均密度は 12 人/㎡", 계단 아래 7명/㎡, 보도교 북쪽 4명/㎡로 추정했다. 실제 방문객은 55,000명으로 예측 25,000명의 2.2배였다.
- 아카시 보도교 사고(2001-07) 7개월 전 같은 장소의 사례이며, 주석에서 사고조사보고서 인터뷰의 "密度 12～13 人/㎡"를 재인용했다.
- 활용: 4-4, 주최사 B2B 영업(행사장 밖 역 처리 능력을 상한으로 둔 퇴장 계획이 필요한 이유).
- 예시 문장: "아카시 보도교 사고 7개월 전, 같은 보도교에서 시간당 약 1만 4천 명이 처리 능력 1만 2천 명의 개찰구로 몰려 ㎡당 12명 수준의 정체가 생겼습니다 [Kaitsuji10]. 퇴장 계획은 행사장 출구가 아니라 역 개찰 처리 능력을 상한으로 세워야 합니다."

**[Minegishi23] 峯岸良和 (2023). スタジアムにおける退出・帰宅群集性状のトレーサー観測とそれに見る避難時における群集制御の考察. 日本建築学会計画系論文集 88(803):1–12. doi:10.3130/aija.88.1** [초록 확인, J-STAGE 영문 초록]
- 8개 경기장 퇴장 군중을 동행 관찰했다. 일부 경기장은 출구 폐쇄, 임시 펜스, 유도원으로 장외 혼잡을 조절했고, 자유 보행을 허용한 경기장에서는 체류가 생기지 않았다. 저자는 비상 대피 때는 자유 보행이 바람직하다고 결론 냈다.
- 활용: 8장 안전 제약. N차로는 출구를 막는 물리적 규제 대신 할인 인센티브로 시차를 유도한다.

### 3-2. 역 승강장·계단 밀도와 처리 능력 기준

**[NetworkRail23] Network Rail (2023). Station Capacity Planning, Design Manual NR/GN/CIV/100/03, Version 2.0 (2023-12-02). networkrail.co.uk/wp-content/uploads/2023/12/NR-GN-CIV-100-03-Station-Capacity-Planning-guidance.pdf** [확인, 108쪽 전문]

| 요소 | 정상 운영 | 계획된 혼란 | 비계획 혼란 |
|---|---|---|---|
| 승강장 대기 | 0.93㎡/인 | 0.45㎡/인 | 0.28㎡/인 |
| 계단 일방향 | 35명/분/m | 43명/분/m | 43명/분/m |
| 통로 일방향 | 50명/분/m | 65명/분/m | 65명/분/m |
| 개찰기 | 25명/분/대 | 25명/분/대 | 25명/분/대 |
| 에스컬레이터 | 100명/분 | 100명/분 | 100명/분 |

- 환산 기준: "100 people/min ... is equivalent to: Four unidirectional gates, One escalator, 2.9m stair, 2m passageway".
- 4.4절은 특별 행사 때 "'stop and hold' measures to ease pressure on key pinch points"를 명시하고, 시설로 감당이 안 되면 "diverting passengers to other stations or partial station closures"가 필요하다고 본다.
- 면적 기준을 밀도로 바꾸면 0.93, 0.45, 0.28㎡/인은 각각 약 1.1, 2.2, 3.6명/㎡다(우리 계산).
- 활용: 4-5(역 유입 상한 계수를 국내 역 실측 치수에 곱함), 8장.
- 예시 문장: "역 유입 상한은 영국 Network Rail 지침의 개찰기 1대당 분당 25명, 계단 폭 1m당 분당 35명(행사 등 계획된 혼란 시 43명), 승강장 대기 1인당 0.45㎡(계획된 혼란) 기준을 종합운동장역·잠실새내역 실측 치수에 곱해 산정합니다 [NetworkRail23]."

**[MOIS24] 행정안전부 (2024-09). 다중운집인파사고 안전관리 가이드라인.** 원문 PDF는 서울대 첨부파일로 열었다(cse.snu.ac.kr/api/v1/file/1730252035876_[붙임3] 240905 다중운집인파사고 안전관리 가이드라인(배포용).pdf). [확인, 26쪽 전문]
- 수용 기준(1쪽): "실외 공간: (여유) 2인/㎡, (주의) 3인~4인/㎡, (위험) 5인/㎡", 실내는 "2인/m2"다.
- 중점관리대상(참고1): "관람객 1만명 이상 입장 가능한 경기(경기장) ※ 인파 해산 시 지하철역 인접에 따른 혼잡 발생 지역".
- 행사 종료 시 조치: "행사 개최자는 계획에 따라 분산퇴장 유도, 인근 지하철역 출입 인파 관리 (지하철 교차 정차, 무정차 통과, 출구 및 입구 구분 운영 등)".
- 주기적 밀집 사례로 "잠실역 28.6만/1일"을 적었다. 재난안전법 제3조 사회재난 유형에 다중운집인파사고가 반영됐다('24.7.17. 시행).
- 같은 문서 안에서 AI CCTV 단계는 "위험6명/㎡"으로 실외 위험 5인/㎡과 다르다. 인용할 때는 1쪽 수용 기준(5인/㎡)을 쓴다.
- 요청한 2023년판 인파관리 지침은 찾지 못해 2024년 9월판으로 대신했다.
- 활용: 주최사 B2B 영업, 4-4 차별성, 8장 안전 지표.
- 예시 문장: "행정안전부 가이드라인(2024)은 관람객 1만 명 이상 경기장을 지하철역 혼잡 때문에 중점관리대상으로 지정하고 행사 개최자에게 분산퇴장 유도를 요구합니다 [MOIS24]. N차로의 구역별 퇴장 스케줄은 주최사가 이 의무를 이행하는 실무 도구입니다."

### 3-3. 이태원 참사 이후 국내 연구

**[김현철23] 김현철·임형준·이승현·주영범·권순조 (2023). 군중 밀집 위험도 시뮬레이션 기반의 인파 관리 안전대책 수립. *한국안전학회지* 38(2):96–103. doi:10.14346/JKOSOS.2023.38.2.96** [초록 확인, KoreaScience]
- "the likelihood of accidents increases when the crowd density exceeds a turbulence threshold of 5-6 /m2". 이태원 골목을 폭 3.2~4m, 길이 45m의 좁은 내리막으로 기술하고, 수치지형도 기반 3D 모델로 보행로별 밀집 위험을 예측했다.
- 활용: 4-4(골목 거점 배정 인원을 보행 면적 기준으로 제한), 8장 안전 지표.
- 예시 문장: "N차로는 골목 거점에 보내는 인원을 골목 보행 면적으로 제한해, 이태원 사례 분석이 사고 가능성이 커진다고 본 ㎡당 5~6명보다 충분히 낮게 유지합니다 [김현철23]."

**[임사랑24] 임사랑·임원빈·신상훈 (2024). Delph-AHP기법을 이용한 이태원 압사 사고에 대한 원인 및 대처방안 조사 연구. *한국안전경영과학회지* 26(2):1–10. doi:10.12812/ksms.2024.26.2.001** [확인, KoreaScience 전문]
- 전문가 17명 조사에서 "교육적 대책이 0.437로 가장 높았고 관리적 대책이 0.325로 두 번째로 나타났고 기술적 대책이 0.238로 가장 낮았다". 관리적 대책 1순위는 '대규모 군중의 통제절차 마련'(0.326)이었다. 사고 시점 원인으로 "하향 방향으로 통행량 증가가 9명(52.9%)"이었다.
- 본문의 밀도 수치(Johansson 10명/㎡, Kolli 5.26명/㎡)는 재인용이므로 쓰지 않는다.
- 활용: 4-4, 주최사 B2B 영업("군중 통제절차를 사전에 계산해 주는 도구").

**[왕순주23] 왕순주 (2023). 군중집회 시의 안전: 군중압박의 기초 조사. *한국방재안전학회논문집* 16(1):49–60. doi:10.21729/ksds.2023.16.1.49** [확인]
- 군중압박(crowd packing), 군중눌림(crowd crush) 등 한글 용어를 제안하고, RAMP 분석 항목으로 "얼마나 많은 사람들이 이 역, 승차장을 사용할 수 있는가?"를 든다. 수치는 없다. 용어 통일에 쓴다.

**보조**: Feliciani, C., Corbetta, A., Haghani, M., Nishinari, K. (2023). Trends in crowd accidents based on an analysis of press reports. *Safety Science* 164:106174 [초록 확인]. "the frequency of crowd accidents has been unambiguously on the rise over the last 120 years." 1장 문제 제기에 쓴다.

### 3-4. 퇴장 LP 제약에 바로 넣을 수치

| 항목 | 값 | 출처 |
|---|---|---|
| 역 체류 상한(행사, 계획된 혼란) | 0.45㎡/인(약 2.2명/㎡) | NetworkRail23 |
| 역 체류 상한(평상) | 0.93㎡/인(약 1.1명/㎡) | NetworkRail23 |
| 역 체류 가정값(모형 예시) | ρmax 3명/㎡ | Miyagawa23 |
| 실외 위험 단계 | 주의 3~4명/㎡, 위험 5명/㎡ | MOIS24 |
| 위험 밀도 | 4.4명/㎡ 초과 | Haase16 |
| 사고 가능성 증가 | 5~6명/㎡ 초과 | 김현철23 |
| 개찰 처리 능력 | 설계 25명/분/대. 현장 사례 시간당 12,000명 | NetworkRail23 / Kaitsuji10 |
| 계단 | 35명/분/m(행사 43) | NetworkRail23 |
| 에스컬레이터 | 100명/분/대 | NetworkRail23 |
| 열차 반출률 | 2C/Δt | Miyagawa23 |

- 개찰 처리 능력은 출처마다 다르다. Kaitsuji10의 시간당 12,000명을 개찰기 5대로 나누면 대당 분당 40명이다(개찰기 대수는 조사 에이전트가 원문에서 읽은 값). 설계 상한에는 25명을 쓰고 40명은 민감도 분석에만 쓴다.
- R1의 Helbing(2007) "국지 밀도는 평균의 약 2배"를 함께 적용하면, 평균 2.2명/㎡ 상한은 국지 4.4명/㎡ 안팎이 되어 Haase16의 위험 기준과 맞닿는다. 따라서 역 대합실 평균 밀도 상한은 2.2명/㎡ 이하로 두는 것이 안전하다.

---

## 4. 문화·체험 소비와 야간관광

이 분야의 결론은 세 가지다. 첫째, 공연 관객은 공연장 밖에서 실제로 돈을 쓴다. 미국 뱅고어 야외 콘서트 41회 분석에서 관객 1인당 지역 식당 지출이 33.81~52.31달러였다(Gabe & Lisac 2014). 둘째, 동행이 있으면 지출이 커진다(조우정·최의열 2016). 셋째, 심야 문화행사는 음주 중심 야간경제의 대안으로 확산돼 왔고(Evans 2012), 야간관광에서도 시간 분산이 과잉관광의 해법으로 제시됐다(Song·Kim·Park 2020). 1인당 지출 수치는 대부분 초록 수준이므로 기획안에는 "크기의 예시"로만 쓴다.

**[GabeLisac14] Gabe, T.M., Lisac, N.A. (2014). A note on the effects of popular music concerts on hospitality sales: The case of Waterfront Concerts in Bangor, Maine. *Review of Regional Studies* 44(1):61–74. doi:10.52324/001c.8083** [초록 확인, OpenAlex 초록 복원과 학술지 서지]
- 2010~2012년 야외 콘서트 41회를 대상으로 월별 과세 매출(식당·숙박)을 관객 수에 회귀했다.
- 원문: "of between $33.81 and $52.31 per attendee on restaurant meals,", "and $18.92 to $23.12 per concertgoer on lodging in the Bangor region.", "an estimated 29 to 31 percent of attendees spend the night in the local area".
- 활용: 4-4 차별성(공연장 밖 지출이 실재함), 8장(골목 매출을 관객 수에 회귀하는 추정 방식). R1이 미확인으로 남긴 "체류-지출 관계"(Brida & Scuderi 2013)를 일부 대신한다.
- 예시 문장: "미국 뱅고어 야외 콘서트 분석에서 관객 1인당 지역 식당 지출은 33.81~52.31달러로 추정됐습니다 [GabeLisac14]. N차로는 이렇게 공연장 밖으로 흘러나가는 지출을 숨은 골목으로 유도합니다."

**[PineGilmore98] Pine, B.J. II, Gilmore, J.H. (1998). Welcome to the experience economy. *Harvard Business Review* 76(4):97–105. PMID 10181589** [초록 확인]
- 서비스가 범용화되면서 차별화의 원천이 경험 연출로 옮겨 간다고 주장한다. 원문: "Leading-edge companies are finding that it lies in staging experiences." 경험은 기업이 서비스를 무대로, 상품을 소품으로 써서 개인을 참여시킬 때 생긴다고 정의한다.
- 활용: 4-4(식사형·체험형·문화형·산책형 패키지가 '공연 뒤 밤 시간을 하나의 연출된 경험'으로 묶는다는 개념 근거).

**[유창근12] 유창근 (2012). 한류관광콘서트 방문객의 소비지출 패턴 및 경제적 파급효과. 한국관광서비스학회 학술대회 21:1–15. RISS 상세(control_no=69595eba53ff098747de9c1710b0298d)** [초록 확인, 학술대회 발표논문]
- 원문: "관람객들의 인천지역에서 사용한 총 지출 비용은 218,610원 으로 나타났으며". 생산유발액은 약 1,788백만 원, 소득유발액은 약 347백만 원이었다. 인구통계, 관람행동, 국적에 따라 지출 항목이 달랐다.
- 숙박 포함 여부 등 항목 구성은 원문에서 확인하지 못했으므로 "1인당 지역 내 총지출" 이상으로 해석하지 않는다.
- 활용: 4-4(K-pop 공연 관객의 지역 지출을 보여 주는 국내 근거).

**[조송현14] 조송현·한준영·추나영·김애랑 (2014). 한국프로야구 Fan Cost Index 탐색. *한국스포츠산업경영학회지* 19(5):139–148. RISS 상세(control_no=a6801f54f9a4c5c37ecd42904f0c5d65)** [초록 확인, 국문 초록]
- 2013년 야구장 현장 설문 280부. 원문: "약 4인 집단 기준으로 약 117,000원 정도를 한국프로야구 관람객들이 지출하는 것으로 확인하였다", "1인 평균 12,700원 정도의 입장료를 지출하였다". 맥주 약 7,600원, 치킨 약 8,600원, 평균 동반 인원 3.3명이었다.
- 활용: 사업모델(패키지 가격대의 기준선). 2013년 가격이므로 물가를 보정해 쓴다.

**[조우정16] 조우정·최의열 (2016). 프로야구 관람객의 소비지출 결정요인 분석. *한국체육학회지* 55(1):457–467. RISS 상세(control_no=3da2d640088c5b13d18150b21a227875)** [초록 확인, 영문 초록]
- 창원 주민 372명을 대상으로 3만 원 이상 지출 여부를 로지스틱 회귀로 분석했다. 소득, 거주지, 동반자, 지각된 사회심리적 효과가 유의했다.
- 혼자 온 관람객은 친구·동료와 온 관람객보다 3만 원 이상 지출 가능성이 낮았다(원문 ".36 times less likely to pay 30,000 won more"). 사회심리적 효과가 1단위 오르면 오즈가 "increased by 1.37 times"였다.
- 원문 표현이 오즈비 0.36인지 모호하므로 "동행 관람객이 더 많이 쓴다"는 방향만 인용한다.
- 활용: 사업모델(2인 이상 동행 패키지를 기본 상품으로 둠).

**[Evans12] Evans, G. (2012). Hold back the night: Nuit Blanche and all-night events in capital cities. *Current Issues in Tourism* 15(1-2):35–49. doi:10.1080/13683500.2011.634893** [초록 확인]
- "Late night events are an increasing feature of city entertainment and tourism." 뉘 블랑슈, 문화축제, 박물관의 밤이 심야 폭음과 단일 용도 도심 문제의 대안이 된다고 보고, 런던 야간경제와 박물관 연장 개장을 비교했다. 초록에 수치는 없다.
- 활용: 4-4(문화형·체험형 패키지가 음주 중심 야간경제의 대안이라는 근거).
- 예시 문장: "심야 문화행사는 음주 중심 야간경제의 대안으로 확산돼 왔습니다 [Evans12]. N차로가 식당·술집뿐 아니라 심야 영화관, 야간 전시, 공방 클래스를 거점으로 넣는 이유입니다."

**[SongKimPark20] Song, H., Kim, M., Park, C. (2020). Temporal distribution as a solution for over-tourism in night tourism: The case of Suwon Hwaseong in South Korea. *Sustainability* 12(6):2182. doi:10.3390/su12062182** [초록 확인]
- 야간 방문객을 선호 시간과 계절로 나누고 선택실험으로 한계지불의사를 추정했다. "The results from the CE revealed that the MWTP for attributes was different in those groups.", "it was confirmed that temporal and seasonal distribution can be one solution of over-tourism."
- 활용: 4-4(시간 분산), 8장(시간대별 할인 수용도를 선택실험으로 측정).
- 예시 문장: "수원화성 야간관광 연구는 선호 시간대별로 지불의사가 다른 집단이 있고 시간 분산이 과잉관광의 해법이 될 수 있음을 보였습니다 [SongKimPark20]. N차로는 이를 출발 시각 배정과 할인의 교환으로 구현합니다."

**[Chen20] Chen, N., Wang, Y., Li, J., Wei, Y., Yuan, Q.M. (2020). Examining structural relationships among night tourism experience, lovemarks, brand satisfaction, and brand loyalty on "Cultural Heritage Night" in South Korea. *Sustainability* 12(17):6723. doi:10.3390/su12176723** [초록 확인]
- 문화재 야행 방문객 487명을 분석했다. "tourists' entertainment and educational experience significantly influence their lovemarks". 심미적 경험은 브랜드 존경에만 유의했고, 러브마크는 만족과 충성도를 높였다.
- 활용: 4-4(체험형 패키지에 배우는 요소가 있는 공방 클래스를 우선 편성).

**[송민경26] 송민경·김상혁 (2026). 야간관광 특화도시 조성사업이 야간관광수요에 미친 효과 분석: 인천광역시를 대상으로. *이벤트컨벤션연구* 22(1):199–221. doi:10.31927/asec.22.1.10** [초록 확인]
- 인천 방문객과 소비지출 자료에 합성통제법을 적용해 "significantly increased both nighttime visitor numbers and consumption expenditure"를 보고했다. 초록에 효과 크기 수치는 없다.
- 활용: 8장 검증 설계(참여 골목과 합성 대조군의 야간 매출 차이로 효과 측정).

**[Zmyslony20] Zmyślony, P., Pawlusiński, R. (2020). Tourism and the night-time economy: The perspective article. *Tourism Review* 75(1):194–197. doi:10.1108/TR-05-2019-0158** [초록 확인]
- 관광과 야간경제의 관계를 양과 음의 피드백 루프로 정리하고, 두 영역은 "should be considered and planned just through the prism of their feedback loops"라고 했다. 선택적 문헌검토에 기반한 짧은 관점 논문이다.
- 활용: 8장(매출과 함께 과밀 지표를 성과지표로 둠).

**보조 문헌**
- 정형우·박현호·김동한 (2019). 서울 밤도깨비 야시장 서비스품질 평가(영문 제목 "Satisfaction evaluation of festival service quality that utilized non-connected material"). *관광레저연구* 31(4):179–197. doi:10.31336/jtlr.2019.4.31.4.179 [초록 확인]. 유효 표본 235부의 수정 IPA에서 쇼핑상품 다양성, 가격, 음식 위생이 우선 개선 영역이었다. 국문 제목은 확인하지 못했다.
- Maulana, A. 외 (2026). Economic impacts of K-pop event tourism: A CGE-based assessment of IU's concert in Indonesia. *International Journal of Event and Festival Management*:1–22. doi:10.1108/IJEFM-09-2025-0163 [초록 확인]. 관람객 267명과 사업자 32명 조사로 경제 효과를 "equivalent to IDR 418.65 billion at current prices"로 추정했고, 지출이 지배적 사업자에 쏠리지 않도록 조정이 필요하다고 제언했다. "행사 소비가 몇몇 업소에 쏠린다"는 문제 제기에 쓴다.

---

## 5. 행동경제학과 가격 설계 근거 (예약금, 유연 상품, 무작위 보상 실험)

이 분야의 결론은 네 가지다. 첫째, "판매자가 나중에 배정하는 할인 상품"은 수익관리의 유연 상품으로 이론이 정립돼 있고, 수요가 거점 사이에 고르지 않을 때 이득이 가장 크다(Gallego & Phillips 2004). 둘째, 예치금은 참여율을 낮추지만 받아들인 사람의 이행을 높인다(Halpern 2015). 셋째, 작은 벌금은 "가격"으로 읽혀 역효과가 날 수 있고(Gneezy & Rustichini 2000), 노쇼율이 이미 낮은 곳에서는 벌금이 효과가 없다(Blæhr 2018). 넷째, 보상 수준을 무작위로 여러 단계 배정하면 용량-반응 곡선을 직접 얻는다(Ito·Ida·Tanaka 2018).

### 5-1. 유연성에 할인을 주는 상품 설계

**[GallegoPhillips04] Gallego, G., Phillips, R. (2004). Revenue management of flexible products. *Manufacturing & Service Operations Management* 6(4):321–337. doi:10.1287/msom.1040.0054** [확인, 저자 공개 PDF 본문]
- 정의: "A flexible product is a menu of two or more alternative, typically substitute, products offered by a constrained supplier". 판매자는 "the right to assign customers who purchase a flexible product to one of the alternatives at a time near the end of the booking process"를 가진다. 예시는 할인된 "JFK-SFO morning" 항공권이다.
- 초록: "Flexible products have the advantage of increasing overall demand and enabling better capacity utilization at the cost of potentially cannibalizing high-fare demand for specific products."
- 수치(표 2, 수요 유발이 없다고 가정한 경우): 기준 수입 29,178달러 대비, 유연 상품 운임이 특정 상품 할인 운임과 같을 때(α=1) 기대 수입이 17.0%(정적 통제), 17.6%(동적 통제) 늘었다. 이득은 유연 운임이 특정 운임의 약 70%보다 높을 때 유지됐다("greater than 70% of the specific fare").
- 결론: "flexible products would have the highest benefit when the constituent-specific products have total demand that is low relative to capacity and when specific demand is unevenly distributed among flights".
- N차로 활용(4-4 차별성, 가격 설계): N차로 패키지는 "출발 시각과 골목을 판매자가 나중에 배정하는 유연 상품"이다. 유연 상품의 이득이 가장 큰 조건(수요가 용량보다 낮은 곳과 몰리는 곳이 섞인 상태)이 바로 "잠실새내에 몰리고 숨은 골목은 비는" 행사 밤의 구조다.
- 예시 문장: "N차로 패키지는 수익관리 이론의 '유연 상품'입니다. 관객은 시각과 골목의 배정권을 플랫폼에 넘기는 대가로 할인을 받고, 플랫폼은 그 배정권으로 몰린 수요를 빈 용량으로 옮깁니다. 유연 상품은 수요가 거점 사이에 고르지 않게 퍼져 있을 때 이득이 가장 큽니다 [GallegoPhillips04]."

**[FayXie08] Fay, S., Xie, J. (2008). Probabilistic goods: A creative way of selling products and services. *Marketing Science* 27(4):674–690. doi:10.1287/mksc.1070.0318** [초록 확인, OpenAlex]
- 초록: 여러 품목 중 하나를 받을 "확률적 상품"을 기존 상품에 추가하면 가상의 상품으로 시장을 세분할 수 있고, 판매자의 수요 불확실성으로 인한 이윤 손실을 줄이며 "capacity and demand" 불일치를 풀어 효율을 높인다.
- N차로 활용(4-4): "어느 골목이 될지 미리 모르는" 패키지를 싼 값에 파는 것이 시장 세분 수단이라는 근거다. 시각과 골목을 직접 고르는 정가 상품과 배정형 할인 상품을 함께 두는 메뉴 설계의 이론 근거로 쓴다.

**[Jerath10] Jerath, K., Netessine, S., Veeraraghavan, S.K. (2010). Revenue management with strategic customers: Last-minute selling and opaque selling. *Management Science* 56(3):430–448. doi:10.1287/mnsc.1090.1125** [초록 확인, OpenAlex]
- 초록: 막판 할인은 소비자가 할인을 기다리게 만들어 장기 수입을 깎을 수 있다. Hotwire 같은 불투명 판매는 이를 막는다. "opaque selling becomes more preferred over direct last-minute selling as the probability of having high demand increases".
- N차로 활용(가격 설계): 상인이 행사 후 빈 좌석을 "공개 할인"으로 팔면 단골이 할인을 기다리는 잠식이 생긴다. 배정형(불투명) 패키지 안에서만 할인을 주면 정가 손님을 지킨다는 상인 설득 논리로 쓴다.

**[CampbellSavelsbergh06] Campbell, A.M., Savelsbergh, M.W.P. (2006). Incentive schemes for attended home delivery services. *Transportation Science* 40(3):327–341. doi:10.1287/trsc.1050.0136** [초록 확인, OpenAlex]
- 초록: "we examine the use of incentives to influence consumer behavior to reduce delivery costs". 두 가지 인센티브 형태의 최적화 모형을 제안하고 시뮬레이션으로 가치를 보였다.

**[Yang16] Yang, X., Strauss, A.K., Currie, C.S.M., Eglese, R. (2016). Choice-based demand management and vehicle routing in e-fulfillment. *Transportation Science* 50(2):473–488. doi:10.1287/trsc.2014.0549** [초록 확인, OpenAlex]
- 초록: 배송 시간대(슬롯)마다 인센티브나 요금을 붙여 고객을 비용 효율적인 슬롯으로 유도한다. 과거 예약 자료로 다항 로짓 선택 모형을 추정하고, 추가 주문의 미래 배송 비용을 예상하는 동적 가격이 업계 관행보다 이윤을 "significantly" 높였다(실데이터 시뮬레이션).
- N차로 활용(4-5 알고리즘): 출발 슬롯별 할인은 "배송 슬롯 가격(slot pricing)"과 같은 구조다. 슬롯 선택을 로짓으로 추정하고 슬롯의 혼잡 비용을 동적으로 반영하는 설계의 선례다.

### 5-2. 예약금·벌금·보증과 노쇼

**[Kimes11] Kimes, S.E. (2011). Customer attitudes towards restaurant reservations policies. *Journal of Revenue and Pricing Management* 10(3):244–260. doi:10.1057/rpm.2009.24** [확인, Cornell eCommons 원고 본문]
- 초록: "Respondents considered table-holding policies and credit card guarantees to be the most acceptable and fairest of the five policies considered." "customers who were more familiar with a policy were more likely to consider that policy to be acceptable and fair."
- 본문 수치(1=매우 공정, 7=매우 불공정): 테이블 유지 정책 2.69, 신용카드 보증 3.30. 신용카드 보증의 익숙함은 3.67, 이해 가능성 4.62, 수용성 4.27이었다.
- 본문: 호텔·항공은 보증이 "reduces the no-show rate since customers are forced to become more responsible"라고 정리했다. 다만 이것은 선행 관행의 서술이고, 이 논문이 노쇼 감소율을 측정한 것은 아니다.
- N차로 활용(가격 설계): 예약금은 소비자가 공정하다고 보는 축에 든다. 익숙할수록 수용성이 오르므로, 예약금을 "환급형 보증"으로 설명하고 결제 화면에서 조건을 명확히 보여 준다.

**[Blaehr18] Blæhr, E.E., Væggemose, U., Søgaard, R. (2018). Effectiveness and cost-effectiveness of fining non-attendance at public hospitals: A randomised controlled trial from Danish outpatient clinics. *BMJ Open* 8(4):e019969. doi:10.1136/bmjopen-2017-019969** [초록 확인, Europe PMC]
- 외래 예약 6,746건을 2015년 5~11월에 DKK 250(약 34유로) 벌금 고지군과 대조군으로 무작위 배정했다. 두 군 모두 미취소 예약 중 불참이 약 5%였다(대조군 3,413건 중 131건). 결론: "fining non-attendance does not seem to further reduce non-attendance"(기저 불참률 약 5% 수준에서).
- N차로 활용(8장 검증, 한계 인정): 노쇼율이 이미 낮은 곳에서는 벌금이 추가 효과를 내지 못한다. 예약금의 목적은 노쇼율이 높은 구간(국내 음식점 약 20%, 현대경제연구원 2017)을 낮추는 것이고, 효과는 시범에서 예약금 유무를 나눠 실측한다고 쓴다.

**[GneezyRustichini00a] Gneezy, U., Rustichini, A. (2000). A fine is a price. *Journal of Legal Studies* 29(1):1–17. doi:10.1086/468061** [초록 확인, OpenAlex]
- 초록: 어린이집이 늦은 하원에 벌금을 도입하자 늦게 오는 부모 수가 "increased significantly"했고, 벌금을 없앤 뒤에도 줄지 않았다. 벌금이 불완전 계약 안에서 "가격"으로 읽힌 것이다.
- N차로 활용(가격 설계, 위험 관리): 3,000원 예약금이 "노쇼해도 되는 값"으로 읽히면 역효과가 날 수 있다. 그래서 N차로는 예약금을 벌금이 아니라 "출석하면 돌려받는 보증금"으로, 거점 좌석을 다른 사람에게 넘기는 취소 기능과 함께 설계한다.

**[GneezyRustichini00b] Gneezy, U., Rustichini, A. (2000). Pay enough or don't pay at all. *Quarterly Journal of Economics* 115(3):791–810. doi:10.1162/003355300554917** [초록 확인, OpenAlex]
- 초록: "the effect of monetary compensation on performance was not monotonic". 돈을 준 처리군 안에서는 금액이 클수록 성과가 높았지만, 작은 금액을 받은 피험자는 아무것도 받지 않은 피험자보다 성과가 낮았다.
- N차로 활용(8장 검증 설계): 분산 보상액 무작위 실험에 "0원(안내만)" 군을 반드시 넣어야 하는 이유다. 아주 작은 보상이 안내만 한 경우보다 못할 수 있으므로, 수용률 곡선을 0원부터 그린다.

**[Halpern15] Halpern, S.D. et al. (2015). Randomized trial of four financial-incentive programs for smoking cessation. *NEJM* 372(22):2108–2117. doi:10.1056/NEJMoa1414293** [초록 확인, Europe PMC]
- 2,538명을 보상형(약 800달러)과 예치형(환급 가능한 예치금 150달러 + 보상 650달러)에 무작위 배정했다. 배정 수락률은 보상형 90.0%, 예치형 13.7%였다. 6개월 지속 금연은 보상형 15.7%, 예치형 10.2%였다.
- 그러나 "among the estimated 13.7% of the participants who would accept participation", 금연율은 예치형이 13.2%p(95% CI 3.1~22.8) 높았다.
- N차로 활용(가격 설계): 예치금은 참여율을 크게 낮추지만, 받아들인 사람의 이행은 크게 높인다. 그래서 N차로는 예치 금액을 1인 3,000원으로 작게 두고, 이행 보상(환급)을 따로 얹는 혼합형을 쓴다. 채택률과 준수율의 교환 관계를 8장 실험에서 함께 측정한다.

**[Gine10] Giné, X., Karlan, D., Zinman, J. (2010). Put your money where your butt is: A commitment contract for smoking cessation. *AEJ: Applied Economics* 2(4):213–235. doi:10.1257/app.2.4.213** [초록 확인, OpenAlex]
- 6개월 예치 후 검사에 통과하면 돌려받고 실패하면 기부되는 상품(CARES)을 제안받은 흡연자 중 11%가 가입했다. 무작위로 제안받은 집단은 대조군보다 6개월 검사 통과 확률이 3%p 높았고, 12개월 불시 검사에서도 효과가 유지됐다.
- N차로 활용: 자발적 예치형 약정은 가입률이 낮아도 의도-처치(ITT) 효과가 남는다는 근거다.

**[Bryan10] Bryan, G., Karlan, D., Nelson, S. (2010). Commitment devices. *Annual Review of Economics* 2:671–698. doi:10.1146/annurev.economics.102308.124324** [초록 확인, OpenAlex]
- 약정 장치에 대한 실험·현장 증거 리뷰. "hard and soft commitments"를 구분하고 약정 장치 설계의 정책 함의를 논의한다.
- N차로 활용: 3,000원 예약금은 금전적 손실이 작은 "부드러운 약정(soft commitment)"에 가깝다고 분류하는 근거다.

**[공정위25] 공정거래위원회 소비자분쟁해결기준 개정(2025년 말 시행, 뉴시스 2025-12-31 보도)** [확인, 보도]
- 음식점 노쇼 위약금 상한을 "총 이용금액 10% 이하"에서 예약 기반 음식점(오마카세·파인다이닝 등)과 단체 예약은 "총 이용금액 40% 이하", 일반 음식점은 "20% 이하"로 올렸다. 위약금은 "문자메시지 등 알기 쉬운 방법으로 사전에 고지해야" 적용된다.
- N차로 활용(제도 정합성): 1인 3,000원 예약금은 일반 음식점 상한(이용금액의 20%) 안에 들어가는 수준이고, 결제 단계의 사전 고지로 고지 요건을 충족한다. 시행일은 기사에 없어 공정위 고시로 확인해야 한다.

### 5-3. 보상·가격을 무작위로 바꾼 현장 실험

**[Ito18] Ito, K., Ida, T., Tanaka, M. (2018). Moral suasion and economic incentives: Field experimental evidence from energy demand. *AEJ: Economic Policy* 10(1):240–267. doi:10.1257/pol.20160093** [게재본 초록 확인, RIETI DP 15-E-014 작업논문 본문 확인]
- 교토 게이한나 지역 691가구를 대조군, 도덕적 설득군(절전 요청), 경제적 인센티브군(피크 시간 요금 65·85·105센트/kWh)으로 무작위 배정했다.
- 도덕적 설득은 처음 며칠 8% 감소였지만 반복하자 대조군과 구별되지 않았다. 피크 요금군은 65·85·105센트에서 각각 14.0%, 15.4%, 16.6% 감소로 가격이 높을수록 단조 증가했고 반복해도 유지됐다.
- 실험 종료 후 3개월에도 인센티브군은 7.4%(여름), 6.7%(겨울) 낮게 유지됐다(습관 형성).
- N차로 활용(8장 검증 설계): 보상 수준을 무작위로 여러 단계 배정하면 용량-반응 곡선을 직접 얻을 수 있다는 설계 선례다. 또 "안내만 하는 분산 요청"은 빨리 효과가 사라지므로 금전 보상과 비교할 대조군으로 둔다.
- 예시 문장: "일본 교토의 691가구 무작위 실험에서 절전 요청만 한 집단의 효과는 반복할수록 사라졌지만, 피크 요금을 세 단계로 무작위 배정한 집단은 14.0~16.6% 감소가 유지됐습니다 [Ito18]. N차로 시범도 분산 보상액을 0원(안내만)부터 여러 단계로 무작위 제시해 수용률 곡선을 직접 추정합니다."

**[Kreindler24] Kreindler, G.E. (2024). Peak-hour road congestion pricing: Experimental evidence and equilibrium implications. *Econometrica* 92(4):1233–1268. doi:10.3982/ECTA18422** [초록 확인, OpenAlex]
- 벵갈루루 통근자를 대상으로 출발 시각 선택 모형에 맞춰 혼잡 요금 현장 실험을 설계하고 GPS 자료로 실행했다. 응답은 "moderate schedule inflexibility and a high value of time"을 보였다. 균형 시뮬레이션에서는 최적 혼잡 요금의 통행 시간 단축과 후생 이득이 작았다.
- N차로 활용(8장 검증, 4-4 차별성): 출발 시각별 요금을 무작위로 바꿔 일정 유연성 계수를 추정하는 실험 설계의 최신 선례다. 동시에 "출근 시간 분산의 후생 이득은 작을 수 있다"는 경고이므로, N차로는 통근이 아니라 밀도가 위험 수준까지 오르는 행사 퇴장 수 분에 집중한다고 쓴다.

**[Wolak11] Wolak, F.A. (2011). Do residential customers respond to hourly prices? Evidence from a dynamic pricing experiment. *AER* 101(3):83–87. doi:10.1257/aer.101.3.83** [초록 확인, OpenAlex]
- 워싱턴 D.C. 가구의 동적 가격 실험. 시간 단위 가격 신호에 대한 수요 감소율이 4배 긴 기간의 같은 가격 인상과 거의 같았다.

**[JessoeRapson14] Jessoe, K., Rapson, D.S. (2014). Knowledge is (less) power: Experimental evidence from residential energy use. *AER* 104(4):1417–1438. doi:10.1257/aer.104.4.1417** [초록 확인, OpenAlex]
- 무작위 실험에서 실시간 사용 정보를 받은 가구는 일시적 가격 인상에 "three standard deviations more" 반응했다.
- N차로 활용(4-5, UI 설계): 보상 금액만이 아니라 "지금 역 앞 혼잡도"를 함께 보여 주면 같은 보상에서 반응이 커진다는 근거다.

### 5-4. 손실 프레임과 환급형 보상

**[HossainList12] Hossain, T., List, J.A. (2012). The behavioralist visits the factory: Increasing productivity using simple framing manipulations. *Management Science* 58(12):2151–2167. doi:10.1287/mnsc.1120.1544** [초록 확인, OpenAlex]
- 중국 공장 자연 현장 실험. 손실·이득 프레임 조건부 보너스 모두 생산성을 높였고, 팀은 손실 프레임에 더 강하게 반응했다. "total team productivity is enhanced by 1% purely due to framing manipulation." 효과는 표본 기간 내내 유지됐다.

**[Fryer22] Fryer, R.G., Levitt, S.D., List, J.A., Sadoff, S. (2022). Enhancing the efficacy of teacher incentives through framing: A field experiment. *AEJ: Economic Policy* 14(4):269–299. doi:10.1257/pol.20190287** [초록 확인, OpenAlex]
- 보너스를 미리 주고 성과가 부족하면 돌려받는 손실 프레임은 수학 성취를 0.124 표준편차 높였다. 연말에 주는 이득 프레임은 약 0.051 표준편차로 유의하지 않았다. 첫 번째 물결에서 효과가 컸고 두 번째 물결에서는 없었다.
- N차로 활용(가격 설계): "할인을 먼저 주고, 배정 시각을 어기면 환급분을 잃는" 구조가 사후 보상보다 강할 수 있다는 근거다. 단, 재현이 고르지 않으므로 8장 실험에서 손실 프레임과 이득 프레임을 나란히 시험한다.

### 5-5. 이 분야를 N차로 가격 설계에 옮기면
- 예약금은 "노쇼 벌금"이 아니라 "출석하면 돌려받는 보증금"으로 설명한다. 작은 벌금은 가격으로 읽혀 역효과가 날 수 있다(GneezyRustichini00a).
- 예치금은 수락률을 크게 낮추지만 수락자의 이행은 높인다(Halpern15). 그래서 예치는 1인 3,000원으로 작게 두고, 배정 시각 준수 보상을 따로 얹는다.
- 분산 보상액 무작위 실험에는 0원(안내만) 군을 넣는다. 작은 보상이 무보상보다 못할 수 있고(GneezyRustichini00b), 안내만 한 효과는 반복하면 사라진다(Ito18).
- 할인을 먼저 주고 위반 시 환급분을 잃는 손실 프레임을 이득 프레임과 나란히 시험한다(HossainList12; Fryer22).
- 노쇼율이 이미 낮은 거점에서는 예약금 효과가 없을 수 있으므로(Blaehr18), 효과는 거점별 기저 노쇼율로 나눠 보고한다.

---

## 6. 소상공인의 플랫폼 참여

이 분야의 결론은 네 가지다. 첫째, 딜 플랫폼은 상인 3분의 2에게 이익이었지만 식당은 42%가 손해를 봤고, 연구자는 유휴 용량에만 할인을 걸라고 권고했다(Dholakia 2010). 둘째, 할인 바우처는 덜 알려졌고 한계비용이 낮은 업체에서 수익성이 높다(Edelman 외 2016). 숨은 골목 상점이 정확히 이 조건이다. 셋째, 식당 고객 4분의 3 이상이 할인 대가로 비혼잡 시간대로 옮기겠다고 답했다(Susskind 외 2004). 넷째, 수수료는 수준보다 구조가 중요하다. 수수료 상한은 독립 식당에 역효과를 냈고(Li & Wang 2025), 정률 수수료는 조정에 실패하며(Feldman 외 2023), 다층 수수료는 소상공인의 거래비용을 높였다(라 티 화이·여찬구 2026). 상권 단위 공동 사업은 효과가 작거나 오래가지 않았다(Daunfeldt 외 2024; 송혜진 2026).

**[Dholakia10] Dholakia, U.M. (2010). How effective are Groupon promotions for businesses? Rice University Working Paper(2010-09-28판). SSRN 1696327. ssrn.com/abstract=1696327** [확인, 전문 17쪽]
- 미국 19개 도시, 13개 업종의 150개 업체가 응답했다(응답률 41.7%). "the promotion was profitable for 66% and unprofitable for 32% of respondents".
- 수익을 낸 업체와 손해를 본 업체를 비교하면, 액면을 넘겨 쓴 고객 비율이 50%와 25%, 정가 재방문율이 31%와 13%였다.
- "42% of the restaurants in our study (20 of 48) reported unprofitable Groupon promotions." 전체 응답자의 42%가 다시 하지 않겠다고 답했다.
- 권고: "the promoted items should be chosen judiciously so that the business is able to use unutilized capacity".
- 활용: 상인 모집(행사 후 빈 시간대 좌석만 내놓게 함), 4-4(그루폰식 상시 할인과의 차별).
- 예시 문장: "그루폰에 참여한 식당의 42%가 손해를 봤고, 연구자는 유휴 용량에만 할인을 걸라고 권고했습니다 [Dholakia10]. N차로는 상인이 행사 후 빈 시간대 좌석만 할인가로 내놓도록 설계합니다."

**[Edelman16] Edelman, B., Jaffe, S., Kominers, S.D. (2016). To Groupon or not to Groupon: The profitability of deep discounts. *Marketing Letters* 27(1):39–53. doi:10.1007/s11002-014-9289-y** [초록 확인, 저자 페이지]
- 할인 바우처가 업체에 이익이 되는 경로를 가격차별과 광고로 본다. "Offering vouchers tends to be more profitable for firms which are patient or relatively unknown, and for firms with low marginal costs." "our analysis reveals the narrow conditions in which vouchers are likely to increase firm profits."
- 활용: 상인 모집 대상 선정(덜 알려졌고 빈 좌석의 한계비용이 낮은 숨은 골목 상점).
- 예시 문장: "할인 바우처는 덜 알려졌고 한계비용이 낮은 업체에서 수익성이 높습니다 [Edelman16]. N차로가 유명 상권이 아니라 숨은 골목 상점의 빈 좌석을 모집하는 이유입니다."

**[Susskind04] Susskind, A.M., Reynolds, D., Tsuchiya, E. (2004). An evaluation of guests' preferred incentives to shift time-variable demand in restaurants. *Cornell HRAQ* 45(1):68–84. doi:10.1177/0010880403260108** [초록 확인]
- 고객은 "generally would be willing to shift their dining time to off-peak hours in exchange for discounts on menu items." "Better than three-quarters of the 367 respondents agreed that they would accept an incentive for an off-peak time."
- 활용: 사업모델(시각 배정과 할인의 교환이 수용 가능함), 8장(수용도 설문 설계). 진술 의향이므로 실제 이행률은 시범에서 따로 잰다.
- 예시 문장: "식당 고객 367명 중 4분의 3 이상이 할인을 받으면 비혼잡 시간대로 식사를 옮기겠다고 답했습니다 [Susskind04]. 할인 대가로 방문 시각을 배정하는 N차로의 교환 구조는 소비자가 이미 받아들이는 방식입니다."

**[Kimes98] Kimes, S.E., Chase, R.B., Choi, S., Lee, P.Y., Ngonzi, E.N. (1998). Restaurant revenue management: Applying yield management to the restaurant industry. *Cornell HRAQ* 39(3):32–39. doi:10.1177/001088049803900308** [초록 확인]
- 수익관리의 시간 기반 원리를 식당에 적용하고, 품목 마진 대신 식사 시간을 반영한 좌석시간당 매출(RevPASH 계열) 지표를 쓰자고 제안했다.
- 활용: 상인 설득 지표("행사 후 빈 좌석시간을 채워 좌석시간당 매출을 높이는 도구").
- 함께 인용: Kimes, S.E., Wirtz, J. (2002). *Cornell HRAQ* 43(1):31–37. doi:10.1177/0010880402431003 [초록 확인]. 시간대별 가격 차등은 "is likely to be okay with customers provided the different price schemes seem fair".

**[Byers12] Byers, J.W., Mitzenmacher, M., Zervas, G. (2012). The Groupon effect on Yelp ratings: A root cause analysis. *ACM EC '12*:248–265. doi:10.1145/2229012.2229034** [초록 확인]
- Yelp 리뷰 700만 건 이상을 분석했다. 그루폰을 판매한 업체는 "their Yelp ratings decline significantly"였다. 저자들은 그루폰 이용자 리뷰가 "real, unbiased customers"의 평가일 가능성도 제시했다.
- 활용: 8장 부작용 지표(참여 상점의 평점 변화를 시범 기간 추적).

**[LiWang25] Li, Z., Wang, G. (2025). Regulating powerful platforms: Evidence from commission fee caps. *Information Systems Research* 36(1):126–140. doi:10.1287/isre.2022.0191** [초록 확인]
- 미국 14개 시·주의 배달 수수료 상한 규제를 분석했다. 상한 이후 독립 식당은 "experience a decline in orders and revenue, whereas chain restaurants gain an advantage." 원인은 플랫폼의 "prioritizing chain restaurants in customer recommendations and increasing delivery fees for consumers"였다. 초록에 효과 크기 수치는 없다.
- 활용: 사업모델(수수료율과 노출 규칙을 함께 공개), 4-4.
- 예시 문장: "배달 수수료 상한 이후 플랫폼이 체인점 노출을 늘려 독립 식당 매출이 줄었습니다 [LiWang25]. N차로는 수수료율과 함께 숨은 골목 우선 배정 규칙을 공개합니다."

**[Feldman23] Feldman, P., Frazelle, A.E., Swinney, R. (2023). Managing relationships between restaurants and food delivery platforms: Conflict, contracts, and coordination. *Management Science* 69(2):812–823. doi:10.1287/mnsc.2022.4390** [초록 확인]
- 주문당 정률 수수료 계약은 "fails to coordinate the system because the platform does not internalize its effect on dine-in revenues". 수수료 상한은 "can increase restaurant revenue but do not solve the coordination issue". 대안 계약은 "protects restaurant margins by ensuring a lower bound on its revenue per delivery order".
- 활용: 사업모델(N차로는 매장 방문형이라 매장 매출 잠식이 작지만, 상인에게 건당 최저 수입을 보장하는 수수료 구조를 검토).

**[라티화이26] 라 티 화이·여찬구 (2026). 온라인 플랫폼 수수료의 다층구조가 소상공인의 수익성에 미치는 영향: 거래비용이론 관점에서. *물류학회지* 36(4):149–160. doi:10.17825/klr.2026.36.4.149** [초록 확인]
- 최근 3개월 안에 플랫폼에서 판매한 소상공인 330명을 구조방정식으로 분석했다. 수수료를 "중개수수료뿐만 아니라 광고비, 결제수수료, 프로모션비용, 물류서비스 이용료"로 이루어진 다층구조로 정의했다. "수수료 다층구조는 탐색비용, 협상비용 및 전환비용에 모두 유의한 정(+)의 영향을 미치는 것으로 나타났다". 수익성을 유의하게 낮춘 것은 협상비용뿐이었다.
- 활용: 상인 모집 조건("광고비 없는 단일 수수료").
- 예시 문장: "중개수수료, 광고비, 결제수수료가 겹친 다층 수수료 구조는 소상공인의 거래비용을 높였습니다 [라티화이26]. N차로는 광고비 없는 단일 수수료를 상인 모집 조건으로 내겁니다."

**[Daunfeldt24] Daunfeldt, S.-O., Mihaescu, O., Rudholm, N. (2024). Effects of business improvement districts on firm performance, property values and urban safety: An empirical study of five small to medium-sized Swedish towns. *Regional Studies* 58(3):552–564. doi:10.1080/00343404.2023.2228353** [초록 확인]
- 자발적 BID(상권 공동조직)는 "increased labour productivity for incumbent firms within the BID by about 7%", "mainly through an increase in revenues."였지만 "decreasing sharply during the third year after implementation"였다. 안전과 부동산 가치 효과는 대부분 유의하지 않았다.
- 활용: 상인 모집(골목 공동 참여의 근거), 8장(효과 지속성 추적).
- 예시 문장: "자발적 상권 공동조직은 참여 업체의 생산성을 약 7% 높였지만 3년째에 효과가 급감했습니다 [Daunfeldt24]. N차로는 골목 공동 참여를 정기 경기·공연 일정에 묶어 수요가 계속 들어오게 합니다."

**[송혜진26] 송혜진 (2026). 골목형상점가 지정효과 분석: 경기도 상권 단위 매출을 중심으로. *부동산산업연구* 9(3):3–28. RISS 상세(control_no=190ecc90347bfd084884a65323211ff0)** [초록 확인]
- 2017~2023년 상권-분기 패널에 이중차분과 사건연구를 적용했다. 지정 상권은 이미 매출 상위권(백분위 중앙값 81)이었다. "처치효과 약-0.07%", "95% 신뢰구간은 약 6%를 넘는 매출 증대를 배제한다".
- 활용: 4-4 차별성(지정·시설 지원만으로는 매출이 늘지 않으므로 수요를 직접 연결해야 함), 8장(DID 설계 참고).
- 예시 문장: "골목형상점가 지정의 매출 효과는 약 −0.07%로 확인되지 않았습니다 [송혜진26]. N차로는 지정이나 시설 지원이 아니라 행사 관객이라는 수요를 골목에 직접 연결합니다."

**보조 문헌**
- 오수진 (2026). 경북 성주군 야간관광 정책 촉매효과 분석. *관광진흥연구* 14(se7):47–64. riss.kr/link?id=A110432013 [초록 확인]. 성주군은 "지역상인의 자발적 참여 전환을 근거로 2단계(공간 집적 및 거점 형성)에 초기 진입"했지만, 저자 스스로 "외생요인이 통제되지 않아 관찰된 변화를 정책의 인과효과로 귀속시키기 어려우며"라고 한계를 적었다. 8장에서 대조군 설계가 필요한 이유로 쓴다.
- 김명환 (2022). *한국정책과학학회보* 26(3):109–131. doi:10.31553/kpsr.2022.9.26.3.109 [초록 확인]. "가맹점 고액 수수료 등이 사회 문제로 떠오르면서" 지자체가 공공배달앱을 도입했다고 분석했다. 수치는 없다.
- 배경한 외 (2023). *벤처창업연구* 18(6):117–132. doi:10.16972/apjbve.18.6.202312.117 [초록 확인]. "entering the platform and using the platform service enable sales increase and cost reduction". 수치는 없다.

---

## 7. 콜드스타트 취향 예측과 탐색-활용

이 분야의 결론은 N차로 취향 모형 σ(b_i + (w+θ_u)·x_i)가 광고·채용 추천에서 실운영으로 검증된 구조라는 것이다. 전역 가중치에 개인 편차를 더하고(GLMix), 개인 가중치를 사전분포로 축소하며(Bing adPredictor), 사후표본으로 탐색하는(Chapelle & Li) 세 요소가 모두 선례가 있다. 다만 확인한 사례는 광고, 뉴스, 채용 분야이고 POI·음식점 분야 밴딧 논문은 이번에 찾지 못했다(10절).

★는 N차로 모형과 구조가 가장 가까운 문헌이다.

**★[ChapelleLi11] Chapelle, O., Li, L. (2011). An empirical evaluation of Thompson sampling. *NIPS 24*:2249–2257. papers.nips.cc/paper/2011/hash/e53a0a2978c28872a4505bdb51db06dc-Abstract.html** [확인, 전문]
- 정규화 로지스틱 회귀에 가중치별 독립 사전분포 N(m_i, q_i⁻¹)를 두고, 라플라스 근사로 매시간 배치 갱신하며, 사후분포에서 가중치를 뽑아 광고를 고른다.
- 디스플레이 광고 실험(표 2, CTR 후회율 %): 톰슨 샘플링 3.72(α=0.5)·3.81(α=1), LinUCB 최선 4.14, ε-greedy 최선 4.98, 활용만 5.00, 무작위 31.95. 95% 신뢰구간에 실제 CTR이 "95.1% of the time" 들어갔다.
- 피드백 지연(표 1): UCB 대비 톰슨 샘플링의 후회 비율이 지연 1단계에서 2.65, 1,000단계에서 3.82로 커졌다.
- 주의: 맥락과 광고는 실제이지만 클릭은 시뮬레이션이다("the clicks are simulated"). "실제 매출 증가"로 쓰지 않는다.
- 활용: 4-5(구조가 같고, 공연 뒤 결과가 몰려 들어오는 배치 갱신에 강건함).
- 예시 문장: "가중치별 가우시안 사전분포를 둔 로지스틱 모형에 톰슨 샘플링을 결합하면 광고 실험에서 CTR 후회가 3.72%로 LinUCB(4.14%)와 ε-greedy(4.98%)보다 낮았고, 피드백이 늦게 모일수록 UCB 대비 우위가 커졌습니다 [ChapelleLi11]. 행사 밤 결과가 한꺼번에 들어오는 N차로에 맞는 성질입니다."

**★[Graepel10] Graepel, T., Quiñonero Candela, J., Borchert, T., Herbrich, R. (2010). Web-scale Bayesian click-through rate prediction for sponsored search advertising in Microsoft's Bing search engine. *ICML-10*:13–20. icml.cc/Conferences/2010/papers/901.pdf** [확인, 전문]
- 가중치마다 가우시안 믿음을 두고 온라인으로 갱신하는 베이지안 프로빗 회귀(adPredictor)로 "now driving 100% Sponsored Search traffic"이었다.
- 14일 운영 자료 학습에서 adPredictor는 상대 정보이득 61.24%, AUC 95.6%로, 보정한 나이브 베이즈(33.86%, 89.3%)보다 높았다.
- 사용자 ID 가중치는 관측이 적으면 사전분포에 머물고 자주 관측된 값만 사전에서 멀어진다("The peak of the triangle represents the prior", 그림 4). 개인 계수 축소와 같은 동작이다. 사후분포에서 가중치를 뽑아 탐색하는 방식도 제시했지만("an idea that goes back to Thompson") 탐색 효과 수치는 없다.
- 활용: 4-5(θ_u 축소의 실운영 근거).
- 예시 문장: "Bing 검색광고 전량에 쓰인 베이지안 프로빗 모형은 사용자별 가중치를 관측이 적으면 사전분포에 머물게 해 신규 사용자에게 과적합하지 않았습니다 [Graepel10]. N차로의 개인 계수 θ_u도 같은 방식으로 0 쪽으로 축소됩니다."

**★[Zhang16] Zhang, X., Zhou, Y., Ma, Y., Chen, B.-C., Zhang, L., Agarwal, D. (2016). GLMix: Generalized linear mixed models for large-scale response prediction. *KDD '16*:363–372. doi:10.1145/2939672.2939684** [초록 확인]
- 전역 회귀계수에 사용자별·아이템별 계수를 더하는 혼합모형이다("introduce ID-level coefficients in addition to the global regression coefficients"). 링크드인 채용공고 추천에 배포해 "20% to 40% more job applications"를 얻었다.
- 활용: 4-5(w + θ_u + b_i 구조와 사실상 같은 실서비스 사례).
- 예시 문장: "전역 계수에 개인별·아이템별 계수를 더하는 혼합모형은 링크드인 채용 추천에서 지원 건수를 20~40% 늘렸습니다 [Zhang16]. N차로 취향 모형은 같은 구조에 베이지안 축소와 사후표본 탐색을 더한 것입니다."

**★[Agarwal14] Agarwal, D., Long, B., Traupman, J., Xin, D., Zhang, L. (2014). LASER: A scalable response prediction platform for online advertising. *WSDM '14*:173–182. doi:10.1145/2556195.2556252** [초록 확인]
- 대규모 로지스틱 회귀에 탐색-활용용 톰슨 샘플링을 더한 링크드인 광고 플랫폼이다. 오프라인 실험과 A/B 테스트에서 매출과 CTR이 올랐다고 보고했지만 개선 폭 수치는 초록에 없다.

**★[Hong22] Hong, J., Kveton, B., Zaheer, M., Ghavamzadeh, M. (2022). Hierarchical Bayesian bandits. *AISTATS 2022*, PMLR 151. arXiv:2111.06929** [초록 확인]
- 사용자별 파라미터가 공통 상위 파라미터에서 나오는 계층 사전분포를 두고 계층 톰슨 샘플링(HierTS)을 제안했다. 사전분포가 정보적일수록 후회가 줄어든다는 상한을 증명했다.
- 활용: 4-5(w를 공유 상위 파라미터, θ_u를 개인 편차로 보는 이론 근거).

**[AgarwalChen09] Agarwal, D., Chen, B.-C. (2009). Regression-based latent factor models. *KDD '09*:19–28. doi:10.1145/1557019.1557029** [초록 확인]
- 사용자·아이템 잠재요인을 각자의 속성 회귀로 추정해 "a single unified framework to address both cold and warm start"를 제공했다. 야후 첫 화면 콘텐츠 추천 등에서 기존 방법보다 유의하게 개선했다.
- 활용: 4-5(신규 관객의 사전분포 평균을 연령대, 동행 형태, 행사 종류 같은 속성 회귀로 정함).

**[Li10] Li, L., Chu, W., Langford, J., Schapire, R.E. (2010). A contextual-bandit approach to personalized news article recommendation. *WWW 2010*:661–670. arXiv:1003.0146** [초록 확인]
- 야후 첫 화면 무작위 로그 3,300만 건 이상으로 오프라인 재생 평가를 했다. "a 12.5% click lift compared to a standard context-free bandit algorithm"이고, 자료가 적을수록 우위가 컸다.
- 활용: 4-5, 8장(시범 기간 일부 관객에게 무작위 코스를 제시해 오프라인 정책 평가 자료를 쌓음).
- 예시 문장: "맥락 밴딧은 야후 뉴스 추천에서 맥락 없는 밴딧 대비 클릭을 12.5% 늘렸고 자료가 희소할수록 우위가 컸습니다 [Li10]. N차로는 시범 기간 일부 관객에게 무작위 코스를 제시해 같은 방식의 오프라인 평가 자료를 쌓습니다."

**[Zhao13] Zhao, X., Zhang, W., Wang, J. (2013). Interactive collaborative filtering. *CIKM '13*:1411–1420. doi:10.1145/2505515.2505690** [초록 확인]
- 확률적 행렬분해에 톰슨 샘플링과 UCB를 결합해 "any user can immediately receive sequential recommendations without providing ratings beforehand". MovieLens, EachMovie, Netflix 콜드스타트 사용자에서 기준선보다 유의하게 나았다.

**[AgrawalGoyal13] Agrawal, S., Goyal, N. (2013). Thompson sampling for contextual bandits with linear payoffs. *ICML 2013*, PMLR 28(3):127–135. proceedings.mlr.press/v28/agrawal13.html** [초록 확인]
- 선형 맥락 밴딧 톰슨 샘플링의 첫 이론 보장이다. 고확률 후회 상한은 Õ(d^{3/2}√T)로 정보이론 하한과 √d 배 이내다.

**[Russo18] Russo, D., Van Roy, B., Kazerouni, A., Osband, I., Wen, Z. (2018). A tutorial on Thompson sampling. *Foundations and Trends in Machine Learning* 11(1):1–96. arXiv:1707.02038** [초록 확인]
- 톰슨 샘플링의 적용 조건과 다른 알고리즘과의 관계를 정리한 튜토리얼이다. 교과서적 정의 인용에 쓴다.

---

## 8. 기획안에 바로 넣을 문장 예시

### 8-1. 4-4 차별성

1. 관광 추천 연구는 덜 알려진 장소 정보만으로도 방문을 옮길 수 있음을 무작위 현장실험으로 보였습니다 [Mitas23]. 그러나 선행연구는 정보 제공이나 시뮬레이션 단계에 머물렀고 [Merinov24; Banerjee23a], N차로는 가격 유인, 출발 시각 배정, 귀가 교통을 하나의 거래로 묶어 준수를 계약으로 확보합니다.
2. 일반 협업 필터링은 개인의 탐색은 넓혀도 사람들을 같은 곳으로 몰아 총합 다양성을 낮춥니다 [LeeHosanagar19]. N차로는 취향 점수와 별도로 골목 분산 항과 거점 정원 항을 목적함수에 명시합니다 [Merinov22].
3. 기존 일정 추천은 대기 시간을 주어진 값으로 보고 피하는 코스를 찾았습니다 [Lim17]. N차로는 관객마다 출발 시각과 골목을 다르게 배정해 대기와 밀집 자체를 줄입니다.
4. 일본 경기장의 규제퇴장은 출구 폐쇄와 지시에 의존해 관객 불만을 낳았습니다 [Fukuma21; Minegishi23]. N차로는 할인과 환급형 보상으로 관객이 시차를 스스로 고르게 합니다.
5. N차로 패키지는 수익관리 이론의 '유연 상품'입니다 [GallegoPhillips04]. 관객은 시각과 골목의 배정권을 넘기는 대가로 할인을 받고, 상인은 행사 후 빈 좌석만 내놓아 상시 딜 할인의 손실을 피합니다 [Dholakia10; Edelman16].
6. 골목형상점가 지정은 매출을 뚜렷하게 늘리지 못했고 [송혜진26], 상권 공동조직의 효과도 3년째에 급감했습니다 [Daunfeldt24]. N차로는 지정이나 시설 지원이 아니라 정기 행사 관객이라는 수요를 골목에 직접 연결합니다.
7. 심야 문화행사는 음주 중심 야간경제의 대안으로 확산돼 왔습니다 [Evans12]. N차로가 심야 영화관, 야간 전시, 공방 클래스를 거점에 넣는 이유입니다.

### 8-2. 4-5 알고리즘

1. 코스 문제는 영업시간이 있는 오리엔티어링(OPTW)에 회차를 위한 복수 시간창과 패키지 유형별 거점 수 제한을 더한 변형으로, TOPTW·MCTOPMTW 계열에 속합니다 [Gunawan16; Souffriau13]. 삽입 후 순서를 개선하는 같은 계열 휴리스틱은 표준 벤치마크에서 최적해 대비 평균 1.8% 격차를 약 1초에 냈습니다 [Vansteenwegen09].
2. 시작점은 경기장 출구, 종료점은 막차 정류장 또는 동승 택시 승차 지점, 시간 예산은 막차 시각까지로 둡니다 [Lim15].
3. 2~4명 동행 그룹의 거점 점수는 구성원 점수의 평균을 쓰되, 한 명이라도 매우 낮게 본 거점은 뺍니다(Average Without Misery) [Masthoff04; Anagnostopoulos17].
4. 취향 모형 σ(b_i + (w+θ_u)·x_i)는 전역 계수에 개인·아이템 계수를 더한 혼합모형과 같은 구조입니다 [Zhang16]. 개인 계수는 관측이 적으면 사전분포에 머물도록 축소하고 [Graepel10], 신규 관객의 사전 평균은 연령대·동행 형태·행사 종류 같은 속성 회귀로 정합니다 [AgarwalChen09].
5. 추천은 사후분포에서 뽑은 가중치로 고르는 톰슨 샘플링을 씁니다. 이 방식은 피드백이 늦게 몰려 들어올 때 UCB보다 강건하고 [ChapelleLi11], 계층 사전분포를 쓰면 사전 정보가 많을수록 후회가 줄어든다는 이론 보장이 있습니다 [Hong22].
6. 숨은 골목 가중은 취향 점수 뒤의 후처리 재순위로 적용합니다 [Abdollahpouri17]. 가중치가 지나치면 이용자와 지역 모두 손해를 보므로 [Merinov24], 시범에서 여러 단계로 실측합니다.
7. 관객은 구매 순서대로 배정하고, 앞서 배정한 인원이 만들 혼잡을 다음 배정에 반영합니다 [Migliorini21].
8. 구역별 퇴장 LP는 역 체류 인원 ≤ ρmax·S와 역 반출률 2C/Δt를 제약으로 둡니다 [Miyagawa23]. 계수는 개찰기 25명/분/대, 계단 35명/분/m(행사 43명), 승강장 대기 0.45㎡/인을 종합운동장역·잠실새내역 실측 치수에 곱해 정합니다 [NetworkRail23]. 이는 하지 순례자를 시간대별로 배정한 혼합정수계획과 같은 구조입니다 [Haase16].
9. 돔 구장 시뮬레이션에서 그룹 간 시차 효과는 관객 2만 5천 명일 때 약 250초에서 포화됐으므로 [Niwa22], 잠실 구역 간 시차는 이 근처에서 탐색하고 퇴장 순서도 함께 최적화합니다.

### 8-3. 8장 검증 설계

1. 분산 보상액은 0원(안내만), 소액, 중액, 고액으로 무작위 제시해 수용률 곡선을 직접 추정합니다. 교토 691가구 실험은 가격 3단계 무작위 배정으로 14.0~16.6%의 단조 반응을 얻었고, 요청만 한 효과는 반복하면 사라졌습니다 [Ito18]. 작은 보상이 무보상보다 못할 수 있으므로 0원 군을 반드시 둡니다 [GneezyRustichini00b].
2. 출발 시각별 보상을 무작위로 바꿔 일정 유연성을 추정한 벵갈루루 실험 설계를 참고합니다 [Kreindler24].
3. 예약금 효과는 예약금 유무와 손실·이득 프레임을 교차 배정해 측정합니다 [Halpern15; HossainList12; Fryer22]. 기저 노쇼율이 낮은 거점에서는 효과가 없을 수 있으므로 거점별로 나눠 봅니다 [Blaehr18].
4. 분산 효과는 무작위 배정, 위치 추적, 만족도를 함께 잰 네덜란드 현장실험 설계를 따릅니다 [Mitas23].
5. 골목 매출 효과는 참여 골목과 합성 대조군, 또는 이중차분으로 추정합니다 [송민경26; 송혜진26]. 외생요인을 통제하지 않으면 인과효과로 볼 수 없다는 선행연구의 한계를 피합니다 [오수진26].
6. 추천 품질은 정밀도와 함께 참신성, 커버리지를 KPI로 둡니다 [Kaminskas16; Massimo21]. 시범 기간 일부 관객에게 무작위 코스를 제시해 오프라인 정책 평가 자료를 쌓습니다 [Li10].
7. 코스 엔진은 Solomon·Cordeau 기반 OPTW 표준 인스턴스에서 최적해 대비 격차와 응답 시간을 함께 보고합니다 [Vansteenwegen09; Aghezzaf16].
8. 안전 지표는 역 대합실의 평균 밀도와 국지 밀도를 함께 보고하고, 행안부 실외 위험 기준 5인/㎡와 Haase16의 4.4명/㎡보다 낮게 유지됐는지를 판정합니다 [MOIS24; Haase16].
9. 부작용 지표로 참여 상점의 평점 변화 [Byers12]와 효과의 지속성 [Daunfeldt24]을 추적합니다.

### 8-4. 참고문헌용 약식 표기

- 본문에는 대괄호 키([Murakami20])나 "(Murakami 외, 2020)"로 적는다. 한 문장에 여러 개면 세미콜론으로 잇는다.
- 기획안 참고문헌란에는 아래 약식을 쓴다. 전체 서지는 9절에 있다.
  - Murakami 외 (2020). *R. Soc. Open Sci.* 7(12):201465.
  - Miyagawa 외 (2023). *JSIAM Letters* 15:113–116.
  - Network Rail (2023). *Station Capacity Planning* NR/GN/CIV/100/03 v2.0.
  - 행정안전부 (2024). 다중운집인파사고 안전관리 가이드라인.
  - Haase 외 (2016). *Interfaces* 46(1):74–90.
  - Mitas 외 (2023). *IJERPH* 20(8):5441.
  - Lee & Hosanagar (2019). *ISR* 30(1):239–259.
  - Vansteenwegen 외 (2009). *Comput. Oper. Res.* 36(12):3281–3290.
  - Souffriau 외 (2013). *Transp. Sci.* 47(1):53–63.
  - Gunawan 외 (2016). *EJOR* 255(2):315–332.
  - Zhang 외 (2016). *KDD '16*:363–372.
  - Chapelle & Li (2011). *NIPS 24*:2249–2257.
  - Graepel 외 (2010). *ICML-10*:13–20.
  - Gallego & Phillips (2004). *M&SOM* 6(4):321–337.
  - Susskind 외 (2004). *Cornell HRAQ* 45(1):68–84.
  - Dholakia (2010). Rice Univ. WP, SSRN 1696327.
  - Halpern 외 (2015). *NEJM* 372(22):2108–2117.
  - Gneezy & Rustichini (2000). *J. Legal Stud.* 29(1):1–17.
  - Ito, Ida, Tanaka (2018). *AEJ: Econ. Policy* 10(1):240–267.
  - Gabe & Lisac (2014). *Rev. Reg. Stud.* 44(1):61–74.

---

## 9. 참고문헌 목록

상태 표기는 맨 위의 기준을 따른다. "확인(작업논문)"은 게재본과 같은 연구의 작업논문 본문에서 수치를 봤다는 뜻이다.

**분야 1. 숨은 장소 추천과 방문 분산**
- [Mitas23] Mitas, O. et al. (2023). Tell me where to go: An experiment in spreading visitor flows in the Netherlands. *IJERPH* 20(8):5441. doi:10.3390/ijerph20085441 [확인]
- [Merinov24] Merinov, P., Ricci, F. (2024). Positive-sum impact of multistakeholder recommender systems for urban tourism promotion and user utility. *RecSys '24*:939–944. doi:10.1145/3640457.3688173 [초록 확인]
- [Merinov26] Merinov, P., Ricci, F. (2026). Positive-sum impact of multistakeholder recommendations for urban tourism. *Applied Soft Computing* 190:114582. doi:10.1016/j.asoc.2026.114582 [초록 확인]
- [Merinov22] Merinov, P., Massimo, D., Ricci, F. (2022). Sustainability driven recommender systems. *IIR 2022*, CEUR-WS Vol-3177, paper22 [확인]
- [Migliorini21] Migliorini, S., Carra, D., Belussi, A. (2021). Distributing tourists among POIs with an adaptive trip recommendation system. *IEEE TETC* 9(4):1765–1779. doi:10.1109/TETC.2019.2920484 [초록 확인]
- [Balakrishnan21] Balakrishnan, G., Wörndl, W. (2021). Multistakeholder recommender systems in tourism. CEUR-WS Vol-2974, paper3 [확인]
- [LeeHosanagar19] Lee, D., Hosanagar, K. (2019). How do recommender systems affect sales diversity? *ISR* 30(1):239–259. doi:10.1287/isre.2018.0800 [초록 확인]
- [Fleder09] Fleder, D., Hosanagar, K. (2009). Blockbuster culture's next rise or fall. *Management Science* 55(5):697–712. doi:10.1287/mnsc.1080.0974 [초록 확인]
- [Massimo21] Massimo, D., Ricci, F. (2021). Popularity, novelty and relevance in point of interest recommendation. *Information Technology & Tourism* 23(4):473–508. doi:10.1007/s40558-021-00214-5 [초록 확인]
- [Kaminskas16] Kaminskas, M., Bridge, D. (2016). Diversity, serendipity, novelty, and coverage. *ACM TiiS* 7(1):1–42. doi:10.1145/2926720 [초록 확인]
- [Abdollahpouri17] Abdollahpouri, H., Burke, R., Mobasher, B. (2017). Controlling popularity bias in learning-to-rank recommendation. *RecSys '17*:42–46. doi:10.1145/3109859.3109912 [초록 확인]
- [Abdollahpouri19] Abdollahpouri, H., Burke, R., Mobasher, B. (2019). Managing popularity bias in recommender systems with personalized re-ranking. arXiv:1901.07555 [초록 확인]
- [Luca16] Luca, M. (2016). Reviews, reputation, and revenue: The case of Yelp.com. HBS Working Paper 12-016 [초록 확인]
- [Banerjee23a] Banerjee, A. (2023). Fairness and sustainability in multistakeholder tourism recommender systems. *UMAP '23*:274–279. doi:10.1145/3565472.3595607 [초록 확인]
- [Banerjee23b] Banerjee, A., Banik, P., Wörndl, W. (2023). A review on individual and multistakeholder fairness in tourism recommender systems. *Frontiers in Big Data* 6:1168692. doi:10.3389/fdata.2023.1168692 [초록 확인]

**분야 2. 다중 거점 코스와 오리엔티어링**
- [Vansteenwegen09] Vansteenwegen, P., Souffriau, W., Vanden Berghe, G., Van Oudheusden, D. (2009). Iterated local search for the team orienteering problem with time windows. *Computers & OR* 36(12):3281–3290. doi:10.1016/j.cor.2009.03.008 [확인(저자 원고)]
- [Aghezzaf16] Aghezzaf, B., El Fahim, H. (2016). Iterated local search algorithm for solving the orienteering problem with soft time windows. *SpringerPlus* 5:1781. doi:10.1186/s40064-016-3440-6 [확인]
- [Souffriau13] Souffriau, W. et al. (2013). The multiconstraint team orienteering problem with multiple time windows. *Transportation Science* 47(1):53–63. doi:10.1287/trsc.1110.0377 [초록 확인]
- [Gunawan16] Gunawan, A., Lau, H.C., Vansteenwegen, P. (2016). Orienteering problem: A survey of recent variants, solution approaches and applications. *EJOR* 255(2):315–332. doi:10.1016/j.ejor.2016.04.059 [확인(저자 원고)]
- [Gunawan15] Gunawan, A., Lau, H.C., Lu, K. (2015). An iterated local search algorithm for solving the orienteering problem with time windows. *EvoCOP 2015*, LNCS 9026:61–73. doi:10.1007/978-3-319-16468-7_6 [초록 확인]
- [Labadie12] Labadie, N. et al. (2012). The team orienteering problem with time windows: An LP-based granular variable neighborhood search. *EJOR* 220(1):15–27. doi:10.1016/j.ejor.2012.01.030 [초록 확인]
- [Vansteenwegen11] Vansteenwegen, P., Souffriau, W., Van Oudheusden, D. (2011). The orienteering problem: A survey. *EJOR* 209(1):1–10. doi:10.1016/j.ejor.2010.03.045 [초록 확인]
- [Montemanni09] Montemanni, R., Gambardella, L.M. (2009). An ant colony system for the team orienteering problem with time windows. *Foundations of Computing and Decision Sciences* 34(4):287–306. arXiv:2305.07305 [초록 확인]
- [Lim15] Lim, K.H., Chan, J., Leckie, C., Karunasekera, S. (2015). Personalized tour recommendation based on user interests and points of interest visit durations. *IJCAI-15*:1778–1783 [초록 확인]
- [Lim17] Lim, K.H. et al. (2017). Personalized itinerary recommendation with queuing time awareness. *SIGIR 2017*:325–334. doi:10.1145/3077136.3080778 [초록 확인]
- [Lim18] Lim, K.H. et al. (2018). *Knowledge and Information Systems* 54(2):375–406. doi:10.1007/s10115-017-1056-y [초록 확인]
- [Lim19] Lim, K.H. et al. (2019). Tour recommendation and trip planning using location-based social media: A survey. *Knowledge and Information Systems* 60(3):1247–1275. doi:10.1007/s10115-018-1297-4 [초록 확인]
- [Gavalas15] Gavalas, D. et al. (2015). The eCOMPASS multimodal tourist tour planner. *Expert Systems with Applications* 42(21):7303–7316. doi:10.1016/j.eswa.2015.05.046 [초록 확인]
- [Anagnostopoulos17] Anagnostopoulos, A. et al. (2017). Tour recommendation for groups. *Data Mining and Knowledge Discovery* 31(5):1157–1188. doi:10.1007/s10618-016-0477-7 [초록 확인]
- [Masthoff04] Masthoff, J. (2004). Group modeling: Selecting a sequence of television items to suit a group of viewers. *UMUAI* 14(1):37–85. doi:10.1023/B:USER.0000010138.79319.fd [초록 확인]
- [RuizMeza22] Ruiz-Meza, J., Montoya-Torres, J.R. (2022). A systematic literature review for the tourist trip design problem. *Operations Research Perspectives* 9:100228. doi:10.1016/j.orp.2022.100228 [초록 확인]

**분야 3. 행사 퇴장과 군중 밀도**
- [Miyagawa23] Miyagawa, R., Yanagisawa, D., Jia, X., Nishinari, K. (2023). Effective regulated egress at large event venues. *JSIAM Letters* 15:113–116. doi:10.14495/jsiaml.15.113 [확인]
- [Murakami20] Murakami, H., Feliciani, C., Shimura, K., Nishinari, K. (2020). A system for efficient egress scheduling during mass events and small-scale experimental demonstration. *R. Soc. Open Sci.* 7(12):201465. doi:10.1098/rsos.201465 [확인]
- [Haase16] Haase, K. et al. (2016). Improving pilgrim safety during the Hajj: An analytical and operational research approach. *Interfaces* 46(1):74–90. doi:10.1287/inte.2015.0833 [확인]
- [Niwa22] 丹羽了·鷹見竣希·重中秀介·大西正輝 (2022). スタジアムにおける分散退場オペレーションの効果分析. DEIM2022 A33-3 [확인]
- [Urata24] 浦田桂一郎·柳澤大地·西成活裕 (2024). 東京ドームからの帰宅シミュレーション. 交通流数理研究会 mstf2024-02 [확인]
- [Fukuma21] 福間愛富 외 (2021). スポーツイベントにおける帰宅分散実現のための帰宅行動分析(2): 定量的分析. エンタテインメントコンピューティングシンポジウム2021:313–321. hdl.handle.net/20.500.14094/90008752 [확인]
- [Kaitsuji10] 貝辻正利·北後明彦 (2010). 大規模イベント「ジャパン・カウントダウン2001」の高密度群集滞留の予見と危機の回避が出来なかった要因に関する事例分析. 神戸大学大学院工学研究科・システム情報学研究科紀要 2:1–13. doi:10.5047/gseku.j.2010.003 [확인]
- [Minegishi23] 峯岸良和 (2023). スタジアムにおける退出・帰宅群集性状のトレーサー観測とそれに見る避難時における群集制御の考察. 日本建築学会計画系論文集 88(803):1–12. doi:10.3130/aija.88.1 [초록 확인]
- [NetworkRail23] Network Rail (2023). Station Capacity Planning, Design Manual NR/GN/CIV/100/03 v2.0 [확인]
- [MOIS24] 행정안전부 (2024-09). 다중운집인파사고 안전관리 가이드라인 [확인]
- [김현철23] 김현철·임형준·이승현·주영범·권순조 (2023). 군중 밀집 위험도 시뮬레이션 기반의 인파 관리 안전대책 수립. *한국안전학회지* 38(2):96–103. doi:10.14346/JKOSOS.2023.38.2.96 [초록 확인]
- [임사랑24] 임사랑·임원빈·신상훈 (2024). Delph-AHP기법을 이용한 이태원 압사 사고에 대한 원인 및 대처방안 조사 연구. *한국안전경영과학회지* 26(2):1–10. doi:10.12812/ksms.2024.26.2.001 [확인]
- [왕순주23] 왕순주 (2023). 군중집회 시의 안전: 군중압박의 기초 조사. *한국방재안전학회논문집* 16(1):49–60. doi:10.21729/ksds.2023.16.1.49 [확인]
- [Feliciani23] Feliciani, C., Corbetta, A., Haghani, M., Nishinari, K. (2023). Trends in crowd accidents based on an analysis of press reports. *Safety Science* 164:106174 [초록 확인]

**분야 4. 문화·체험 소비와 야간관광**
- [GabeLisac14] Gabe, T.M., Lisac, N.A. (2014). A note on the effects of popular music concerts on hospitality sales. *Review of Regional Studies* 44(1):61–74. doi:10.52324/001c.8083 [초록 확인]
- [PineGilmore98] Pine, B.J. II, Gilmore, J.H. (1998). Welcome to the experience economy. *Harvard Business Review* 76(4):97–105 [초록 확인]
- [유창근12] 유창근 (2012). 한류관광콘서트 방문객의 소비지출 패턴 및 경제적 파급효과. 한국관광서비스학회 학술대회 21:1–15 [초록 확인]
- [조송현14] 조송현·한준영·추나영·김애랑 (2014). 한국프로야구 Fan Cost Index 탐색. *한국스포츠산업경영학회지* 19(5):139–148 [초록 확인]
- [조우정16] 조우정·최의열 (2016). 프로야구 관람객의 소비지출 결정요인 분석. *한국체육학회지* 55(1):457–467 [초록 확인]
- [Evans12] Evans, G. (2012). Hold back the night: Nuit Blanche and all-night events in capital cities. *Current Issues in Tourism* 15(1-2):35–49. doi:10.1080/13683500.2011.634893 [초록 확인]
- [SongKimPark20] Song, H., Kim, M., Park, C. (2020). Temporal distribution as a solution for over-tourism in night tourism: The case of Suwon Hwaseong. *Sustainability* 12(6):2182. doi:10.3390/su12062182 [초록 확인]
- [Chen20] Chen, N. et al. (2020). Examining structural relationships among night tourism experience, lovemarks, brand satisfaction, and brand loyalty on "Cultural Heritage Night" in South Korea. *Sustainability* 12(17):6723. doi:10.3390/su12176723 [초록 확인]
- [송민경26] 송민경·김상혁 (2026). 야간관광 특화도시 조성사업이 야간관광수요에 미친 효과 분석: 인천광역시를 대상으로. *이벤트컨벤션연구* 22(1):199–221. doi:10.31927/asec.22.1.10 [초록 확인]
- [Zmyslony20] Zmyślony, P., Pawlusiński, R. (2020). Tourism and the night-time economy: The perspective article. *Tourism Review* 75(1):194–197. doi:10.1108/TR-05-2019-0158 [초록 확인]
- [정형우19] 정형우·박현호·김동한 (2019). *관광레저연구* 31(4):179–197. doi:10.31336/jtlr.2019.4.31.4.179 [초록 확인, 국문 제목 미확인]
- [Maulana26] Maulana, A. et al. (2026). Economic impacts of K-pop event tourism: A CGE-based assessment of IU's concert in Indonesia. *IJEFM*:1–22. doi:10.1108/IJEFM-09-2025-0163 [초록 확인]

**분야 5. 예약금, 유연 상품, 무작위 보상 실험**
- [GallegoPhillips04] Gallego, G., Phillips, R. (2004). Revenue management of flexible products. *M&SOM* 6(4):321–337. doi:10.1287/msom.1040.0054 [확인]
- [FayXie08] Fay, S., Xie, J. (2008). Probabilistic goods: A creative way of selling products and services. *Marketing Science* 27(4):674–690. doi:10.1287/mksc.1070.0318 [초록 확인]
- [Jerath10] Jerath, K., Netessine, S., Veeraraghavan, S.K. (2010). Revenue management with strategic customers: Last-minute selling and opaque selling. *Management Science* 56(3):430–448. doi:10.1287/mnsc.1090.1125 [초록 확인]
- [CampbellSavelsbergh06] Campbell, A.M., Savelsbergh, M.W.P. (2006). Incentive schemes for attended home delivery services. *Transportation Science* 40(3):327–341. doi:10.1287/trsc.1050.0136 [초록 확인]
- [Yang16] Yang, X., Strauss, A.K., Currie, C.S.M., Eglese, R. (2016). Choice-based demand management and vehicle routing in e-fulfillment. *Transportation Science* 50(2):473–488. doi:10.1287/trsc.2014.0549 [초록 확인]
- [Kimes11] Kimes, S.E. (2011). Customer attitudes towards restaurant reservations policies. *J. Revenue and Pricing Management* 10(3):244–260. doi:10.1057/rpm.2009.24 [확인(Cornell eCommons 원고)]
- [Blaehr18] Blæhr, E.E., Væggemose, U., Søgaard, R. (2018). Effectiveness and cost-effectiveness of fining non-attendance at public hospitals: A randomised controlled trial from Danish outpatient clinics. *BMJ Open* 8(4):e019969. doi:10.1136/bmjopen-2017-019969 [초록 확인]
- [GneezyRustichini00a] Gneezy, U., Rustichini, A. (2000). A fine is a price. *J. Legal Studies* 29(1):1–17. doi:10.1086/468061 [초록 확인]
- [GneezyRustichini00b] Gneezy, U., Rustichini, A. (2000). Pay enough or don't pay at all. *QJE* 115(3):791–810. doi:10.1162/003355300554917 [초록 확인]
- [Halpern15] Halpern, S.D. et al. (2015). Randomized trial of four financial-incentive programs for smoking cessation. *NEJM* 372(22):2108–2117. doi:10.1056/NEJMoa1414293 [초록 확인]
- [Gine10] Giné, X., Karlan, D., Zinman, J. (2010). Put your money where your butt is. *AEJ: Applied* 2(4):213–235. doi:10.1257/app.2.4.213 [초록 확인]
- [Bryan10] Bryan, G., Karlan, D., Nelson, S. (2010). Commitment devices. *Annual Review of Economics* 2:671–698. doi:10.1146/annurev.economics.102308.124324 [초록 확인]
- [공정위25] 공정거래위원회 소비자분쟁해결기준 개정(음식점 노쇼 위약금). 뉴시스 2025-12-31 보도(mobile.newsis.com/view/NISX20251231_0003461509) [확인(보도)]
- [Ito18] Ito, K., Ida, T., Tanaka, M. (2018). Moral suasion and economic incentives: Field experimental evidence from energy demand. *AEJ: Economic Policy* 10(1):240–267. doi:10.1257/pol.20160093. 작업논문: RIETI DP 15-E-014 (2015) [확인(작업논문), 게재본 초록 확인]
- [Kreindler24] Kreindler, G.E. (2024). Peak-hour road congestion pricing: Experimental evidence and equilibrium implications. *Econometrica* 92(4):1233–1268. doi:10.3982/ECTA18422 [초록 확인]
- [Wolak11] Wolak, F.A. (2011). Do residential customers respond to hourly prices? *AER* 101(3):83–87. doi:10.1257/aer.101.3.83 [초록 확인]
- [JessoeRapson14] Jessoe, K., Rapson, D.S. (2014). Knowledge is (less) power. *AER* 104(4):1417–1438. doi:10.1257/aer.104.4.1417 [초록 확인]
- [HossainList12] Hossain, T., List, J.A. (2012). The behavioralist visits the factory. *Management Science* 58(12):2151–2167. doi:10.1287/mnsc.1120.1544 [초록 확인]
- [Fryer22] Fryer, R.G., Levitt, S.D., List, J.A., Sadoff, S. (2022). Enhancing the efficacy of teacher incentives through framing: A field experiment. *AEJ: Economic Policy* 14(4):269–299. doi:10.1257/pol.20190287 [초록 확인]

**분야 6. 소상공인 플랫폼 참여**
- [Dholakia10] Dholakia, U.M. (2010). How effective are Groupon promotions for businesses? Rice University WP. SSRN 1696327 [확인]
- [Edelman16] Edelman, B., Jaffe, S., Kominers, S.D. (2016). To Groupon or not to Groupon. *Marketing Letters* 27(1):39–53. doi:10.1007/s11002-014-9289-y [초록 확인]
- [Susskind04] Susskind, A.M., Reynolds, D., Tsuchiya, E. (2004). An evaluation of guests' preferred incentives to shift time-variable demand in restaurants. *Cornell HRAQ* 45(1):68–84. doi:10.1177/0010880403260108 [초록 확인]
- [Kimes98] Kimes, S.E. et al. (1998). Restaurant revenue management. *Cornell HRAQ* 39(3):32–39. doi:10.1177/001088049803900308 [초록 확인]
- [KimesWirtz02] Kimes, S.E., Wirtz, J. (2002). *Cornell HRAQ* 43(1):31–37. doi:10.1177/0010880402431003 [초록 확인]
- [Byers12] Byers, J.W., Mitzenmacher, M., Zervas, G. (2012). The Groupon effect on Yelp ratings. *ACM EC '12*:248–265. doi:10.1145/2229012.2229034 [초록 확인]
- [LiWang25] Li, Z., Wang, G. (2025). Regulating powerful platforms: Evidence from commission fee caps. *ISR* 36(1):126–140. doi:10.1287/isre.2022.0191 [초록 확인]
- [Feldman23] Feldman, P., Frazelle, A.E., Swinney, R. (2023). Managing relationships between restaurants and food delivery platforms. *Management Science* 69(2):812–823. doi:10.1287/mnsc.2022.4390 [초록 확인]
- [라티화이26] 라 티 화이·여찬구 (2026). 온라인 플랫폼 수수료의 다층구조가 소상공인의 수익성에 미치는 영향. *물류학회지* 36(4):149–160. doi:10.17825/klr.2026.36.4.149 [초록 확인]
- [Daunfeldt24] Daunfeldt, S.-O., Mihaescu, O., Rudholm, N. (2024). Effects of business improvement districts on firm performance, property values and urban safety. *Regional Studies* 58(3):552–564. doi:10.1080/00343404.2023.2228353 [초록 확인]
- [송혜진26] 송혜진 (2026). 골목형상점가 지정효과 분석: 경기도 상권 단위 매출을 중심으로. *부동산산업연구* 9(3):3–28 [초록 확인]
- [오수진26] 오수진 (2026). 경북 성주군 야간관광 정책 촉매효과 분석. *관광진흥연구* 14(se7):47–64 [초록 확인]
- [김명환22] 김명환 (2022). *한국정책과학학회보* 26(3):109–131. doi:10.31553/kpsr.2022.9.26.3.109 [초록 확인]
- [배경한23] 배경한 외 (2023). *벤처창업연구* 18(6):117–132. doi:10.16972/apjbve.18.6.202312.117 [초록 확인]

**분야 7. 콜드스타트와 탐색-활용**
- [ChapelleLi11] Chapelle, O., Li, L. (2011). An empirical evaluation of Thompson sampling. *NIPS 24*:2249–2257 [확인]
- [Graepel10] Graepel, T. et al. (2010). Web-scale Bayesian click-through rate prediction for sponsored search advertising in Microsoft's Bing search engine. *ICML-10*:13–20 [확인]
- [Zhang16] Zhang, X. et al. (2016). GLMix: Generalized linear mixed models for large-scale response prediction. *KDD '16*:363–372. doi:10.1145/2939672.2939684 [초록 확인]
- [Agarwal14] Agarwal, D. et al. (2014). LASER: A scalable response prediction platform for online advertising. *WSDM '14*:173–182. doi:10.1145/2556195.2556252 [초록 확인]
- [Hong22] Hong, J., Kveton, B., Zaheer, M., Ghavamzadeh, M. (2022). Hierarchical Bayesian bandits. *AISTATS 2022*, PMLR 151. arXiv:2111.06929 [초록 확인]
- [AgarwalChen09] Agarwal, D., Chen, B.-C. (2009). Regression-based latent factor models. *KDD '09*:19–28. doi:10.1145/1557019.1557029 [초록 확인]
- [Li10] Li, L., Chu, W., Langford, J., Schapire, R.E. (2010). A contextual-bandit approach to personalized news article recommendation. *WWW 2010*:661–670. arXiv:1003.0146 [초록 확인]
- [Zhao13] Zhao, X., Zhang, W., Wang, J. (2013). Interactive collaborative filtering. *CIKM '13*:1411–1420. doi:10.1145/2505515.2505690 [초록 확인]
- [AgrawalGoyal13] Agrawal, S., Goyal, N. (2013). Thompson sampling for contextual bandits with linear payoffs. *ICML 2013*, PMLR 28(3):127–135 [초록 확인]
- [Russo18] Russo, D. et al. (2018). A tutorial on Thompson sampling. *Foundations and Trends in Machine Learning* 11(1):1–96. arXiv:1707.02038 [초록 확인]

---

## 10. 인용하지 말 것 (미확인 또는 불일치)

| 분야 | 항목 | 이유 |
|---|---|---|
| 1 | BUas(2025) 'Guiding the flow' 코펜하겐 "숨은 명소 지도를 받은 관광객이 덜 알려진 지역을 탐색할 확률 거의 12배" | 검색 요약에서만 봤고 학술지 출판본을 확인하지 못함 |
| 1 | 독일 관광지 방문객 5,557명 혼잡 인식 조사 | 검색 요약에서만 봄 |
| 1 | Lee & Hosanagar "하위 80% 상품 매출 비중 37%→27%" | 대학 보도자료에서만 봄. 이용자 수도 다른 기사(약 84.6만 명)와 어긋남 |
| 1 | Merinov & Ricci(2024)의 구체적 감소율 | 본문 PDF가 403으로 막힘 |
| 1 | "Banerjee·Banik·Wörndl 2023, Fairness and sustainability in multistakeholder..." 표기 | 잘못된 서지. 이 제목은 Banerjee 단독 UMAP 논문 |
| 1 | Dietz·Wörndl 혼잡 고려 관광 추천 | 실재와 서지를 확인하지 못함 |
| 1 | Migliorini 외 "혼잡 고려 추천이 새 첨두 시간을 만든다" | 검색 요약에서만 봄. ARTEMIS(2024, ISF 28(2))는 초록에 수치가 없어 보조로만 씀 |
| 2 | Vansteenwegen09 출판본 초록의 "best known 대비 1.8%", "factor of several hundreds" 문구 | 검색 요약에서만 봄. 저자 원고는 1.8%를 "최적해 대비"로 적음. 원고 문장을 씀 |
| 2 | Gunawan 외(2017, JORS) "50 new best solutions" | 원문을 열지 못함 |
| 2 | Gunawan16 표 5의 57.9%, 57.2% | 최고 기지해를 찾은 비율이며 평균 격차가 아님 |
| 2 | Vansteenwegen(2009, LNEMS 624) "TOPTW 평균 2.7% 격차" | 요약 기준으로만 봄 |
| 2 | City Trip Planner(2011, ESWA 38(6)), Souffriau 외(2008)의 응답 시간 | 초록을 열지 못함. 실시간 근거는 Vansteenwegen09("only a few seconds")와 Souffriau13(1.5초)로 대신함 |
| 2 | Garcia 외(2013), Gavalas 외(2015, C&OR 62), Tricoire 외(2010), Palomo-Martínez 외(2017)의 수치 | 본문과 초록을 열지 못함. 문제 변형 이름을 대는 용도로만 씀 |
| 2 | "Vansteenwegen 등이 2-opt를 사용했다", 2-opt 자체의 성능 수치 | 확인한 원문에 2-opt가 없음. N차로는 "삽입 후 순서 개선 계열"로 설명 |
| 2 | Lim 연구의 도시 수 | IJCAI 2015는 4개, KAIS 2018은 10개 도시. 섞지 말 것 |
| 3 | 아카시 보도교 "㎡당 13~15명" | 검색 요약에서만 봄. 확인된 값은 Kaitsuji10이 사고조사보고서 인터뷰를 재인용한 "12~13人/㎡" |
| 3 | 아카시 사고 부상자 수 | 183명(위키)과 247명(Kaitsuji10 주석)이 다름 |
| 3 | Haghani & Lovreglio(2022, Science 378), Haghani & Sarvi(2018)의 위험 밀도, Haghani 인터뷰 "7명/㎡" | 초록이 비었거나 검색 요약에서만 봄 |
| 3 | Cheng, Lu, Zhao(2020, IJERPH 17(11)) 베이징 올림픽공원역 위험 수치 | PMC 차단으로 본문 미확인 |
| 3 | 이재영·원민수(2025, 한국ITS학회논문지 24(6)), DEVS CrowdSim(2025, 한국시뮬레이션학회 34(4)) | 검색 요약에서만 봄 |
| 3 | 스톡홀름 PTV Viswalk 45,000명 퇴장, 산마메스 경기장 입장 연구 | 벤더 블로그와 검색 요약에서만 봄 |
| 3 | 행정안전부 2023년 인파관리 지침, 2026년 지침서와 표준조례안 | 2023년판은 찾지 못했고 2026년 자료는 기사 요약만 봄. 2024년 9월 가이드라인을 씀 |
| 3 | 임사랑24 본문의 Johansson 10명/㎡, Kolli 5.26명/㎡ | 재인용이므로 원전을 확인해야 함 |
| 3 | Miyagawa23의 좌석 밀도 2.5명/㎡ | 구단 웹페이지 재인용 |
| 3 | MOIS24의 AI CCTV "위험 6명/㎡" | 같은 문서의 실외 위험 5인/㎡과 불일치. 1쪽 수용 기준을 씀 |
| 3 | Niwa22 축구장 수치 | 표 1의 관객 범위와 본문 서술이 맞지 않음. 돔 구장 수치만 씀 |
| 3 | 일본 국토교통성 역 혼잡 기준, London Underground SPSG(2012), TCQSM 3판 Fruin 표 | 찾지 못했거나 본문을 열지 않음 |
| 4 | Taylor Swift Eras Tour 지역 소비 수치 | 언론 보도와 검색 요약에서만 봄. 관련 2025년 논문(IJDR)을 열지 못함 |
| 4 | BTS 부산 콘서트 경제효과 | 원문 보고서를 찾지 못함 |
| 4 | Paltauski(2026, SSRN) 대형 콘서트의 도시 경제효과 | 초록이 없고 동료심사 전 |
| 4 | Hsieh & Chang(2006, Tourism Management 27(1)) 대만 야시장 | 다른 논문의 표절 고지 레코드에서만 초록을 봄 |
| 4 | Gabe & Lisac(2013) MPRA 워킹페이퍼 수치 | 같은 내용의 2014년 학술지판을 인용할 것 |
| 4 | 조우정16의 "혼자 온 관람객 오즈 0.36배" 단정 | 원문 ".36 times less likely" 표현이 모호. 방향만 인용 |
| 4 | 유창근12의 218,610원 항목 구성(숙박 포함 여부) | 원문 본문을 열지 못함 |
| 5 | Resos No-Show Index(예치·카드 보증 시 노쇼 0.80%, 미적용 2.47%) | 업계 지수이며 원문과 방법을 보지 못함 |
| 5 | "미슐랭 식당 92%가 카드 보증 요구", "보증 시 노쇼 최대 1%, 미적용 10~30%" | 예약 업체 블로그 수치로 이해관계가 있음 |
| 5 | 요르단 King Abdullah University Hospital "노쇼 수수료 도입 후 출석 증가" | 의견 기사에 2차 인용으로만 나옴 |
| 5 | Kheirkhah 외(2016, BMC HSR) 전화 시스템 효과 | 초록(16.3%→15.8%)과 본문(16.3%→15.2%)의 수치가 다름. 수수료 연구도 아님 |
| 5 | 외식업중앙회 노쇼 실태조사(150명), "외식업 10곳 중 6곳 노쇼 피해" | 보도로만 봤고 표본과 방법을 보지 못함 |
| 5 | Ito·Ida·Tanaka "가격군 17%, 설득군 8%" 요약 | 서론의 14%·17%와 표 2 여름 값 14.0·15.4·16.6%가 조금 다름. 게재본 본문을 열지 못해 작업논문 표 2 값을 "작업논문 기준"으로 씀 |
| 5 | Kreindler(2024)의 시간가치·일정 유연성 추정치 | 초록에 수치가 없고 본문을 열지 못함 |
| 5 | 공정위 노쇼 위약금 개정의 시행일 | 기사에 없음. 공정위 고시로 확인해야 함 |
| 5 | Kimes11의 "카드 보증이 노쇼를 줄인다" | 호텔·항공 관행을 서술한 문장이며 이 논문이 측정한 값이 아님 |
| 6 | Kumar & Rajan(2012, JAMS 40(1)) 소셜 쿠폰 | 서지만 확인 |
| 6 | Dholakia(2011) 다중 사이트 연구 "달러형 딜 47%, 품목형 딜 59% 수익" | 검색 요약에서만 봄. 2010년판 수치를 쓸 것 |
| 6 | Brooks(2008, J. Public Econ. 92(1-2)), Ellen·Schwartz·Voicu(2007) BID 효과 | 초록을 열지 못함 |
| 6 | Kimes 가격 공정성 점수(쿠폰 2.2/7, 시간대 가격 2.99/7) | 업계 잡지 검색 요약에서만 봄 |
| 6 | "배달 수수료 주문당 최대 30%" | 검색 요약에서만 봄 |
| 6 | Eatigo 등 비피크 할인 플랫폼 연구, 해피아워 효과 연구 | 찾지 못함 |
| 6 | Shim·Moon·Lee(2026) 배달앱 수수료 부담과 신뢰 | 소비자 대상 연구라 상인 참여 근거로 쓰면 오용 |
| 6 | 신성수(2021, 외식경영연구 24(7)) | 초록에 수수료율 수치가 없음 |
| 7 | Chapelle & Li 광고 결과를 "실제 매출 증가"로 표현 | 클릭은 시뮬레이션("the clicks are simulated") |
| 7 | LASER(Agarwal14)의 매출·CTR 개선 폭 | 초록에 수치가 없음 |
| 7 | Bendada 외(2020, RecSys) 디저 캐러셀 밴딧 | 초록에 콜드스타트·A/B 수치가 없음. 정성적으로만 인용 가능 |
| 7 | Kawale 외(2015, NeurIPS) 행렬분해 톰슨 샘플링 | 원문을 열지 않음 |
| 공통 | 분야 1, 2, 5, 7의 KCI 국내 문헌, POI·음식점·관광 추천에 밴딧이나 계층 베이지안을 쓴 논문 | 웹 검색 한도 소진으로 찾지 못함. 근거 없이 국내 문헌을 적지 말 것 |
