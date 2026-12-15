# N차로 2단계 명세: 우리만의 독창 요소 (SPEC-v2)

`SPEC.md`의 계약은 그대로 유지한다. 이 문서는 그 위에 얹는 **2단계 추가분**이다. 개념은 `../concept-package.md`, 근거는 `../research/evidence/evidence.md`, 모델 기획은 `../docs/ml-plan.md`.

## 0. 원칙

- **기존 파일 수정 금지 기간:** 1단계 엔진 담당(B)이 `engine/` 테스트를 마무리하는 동안에는 `engine/`의 기존 파일을 고치지 않는다. 새 파일만 만든다. 기존 라우터·가격·러닝에 연결하는 코드는 각자 **`engine/hooks_<이름>.py`** 같은 새 파일에 "연결 함수"로 써 두고, 오케스트레이터가 B 완료 후 통합한다(또는 통합 지시를 따로 보낸다).
- 환경 제약은 SPEC §0 그대로(venv 금지, `python -P`, 웹 검색 불가, 다운로드는 `pipeline/raw/` 또는 자기 raw 폴더).
- 모든 새 기능은 **외부 키가 없어도 동작**해야 한다(규칙 기반·저장 데이터로 대체하고 응답에 `"fallback": true`).
- 결과는 테스트와 함께. 화면에 보일 숫자는 출처 데이터 ID를 같이 돌려준다.

## 1. 독창 요소 목록

| # | 이름 | 종류 | 담당 | 단계 |
|---|---|---|---|---|
| O1 | 체류 전환 지수 ELI (Event Linger Index) | 우리만의 지표·방법론 | G | 구현 |
| O2 | 무(無)일정 행사 감지·예측 모델 | 자체 ML | G | 구현 |
| O3 | 야간 상권 효율 프론티어 (분위수 GBM) | 자체 ML | H | 구현 |
| O4 | 역(逆)혼잡통행료 할인: 한계 외부비용 기반 할인 | 자체 알고리즘 | H | 구현 |
| O5 | 귀가 그룹 우선 역산 경로(GFBR) 벤치마크 | 자체 알고리즘 검증 | H | 구현 |
| O6 | 퇴장 파동 스케줄러: 역 처리용량 기반 구역별 퇴장 시각 최적화 | 자체 알고리즘 | H | 구현 |
| O7 | 실제 보행 네트워크(OSM) + 밝은 길 최단경로 | 외부 데이터 + 알고리즘 | I | 구현 |
| O8 | Claude AI 컨시어지(도구 호출) + 비전 플로깅 인증 + 다국어 | 외부 AI API | J | 구현(키 없으면 대체) |
| O9 | 외부 데이터 어댑터: KOPIS, 기상청 단기예보, 관광공사 집중률, 네이버 데이터랩 | 외부 데이터 | J | 어댑터 구현(키 필요) |
| O10 | 업리프트·밴딧 할인 학습 | 자체 ML | 문서 | 기획(로드맵) |

## 2. 상세

### O1·O2 (G): `engine/linger.py`, `pipeline/build_linger.py`, `data/linger.json`
- 근거 분석(`../research/evidence/scripts/`)의 방법을 제품화한다. 다운로드는 `pipeline/raw/` 재사용 또는 새로 받는다(OA-12921 2024·2025, OA-12252 최신 월).
- **ELI 정의:** 행사일 `ELI = (인근 역 23~01시 초과 승차) ÷ (행사장 역 21~23시 초과 승차)`. 초과 = 같은 요일·비시즌 기준선 대비. 행사장별·월별·요일별 ELI와 신뢰구간(부트스트랩).
- **행사 감지 모델:** 역별 21~23시 승차의 강건 z-점수 + 계절성 제거(STL 또는 요일×월 중앙값) → 행사일 확률. **다음 행사일 예측**: 요일·월·직전 패턴·시즌(야구 4~10월) 특징으로 로지스틱/GBM, 2024 학습 → 2025 검증(정밀도·재현율 보고).
- 함수: `eli(venue_code, period=None) -> dict`, `eli_table() -> list[dict]`, `detected_events(venue_code, year) -> list[dict]`, `event_probability(venue_code, date) -> dict`, `model_card() -> dict`.
- `data/linger.json`: 행사장별 ELI, 감지 행사일, 모델 지표.

### O3·O4·O5·O6 (H): `engine/frontier.py`, `engine/externality.py`, `engine/bench.py`, `engine/exitwave.py`
- **O3 프론티어:** `alley_features_all.json`으로 분위수 GBM(0.5, 0.9) 학습. `achievable = q90`, `gap = achievable − actual`, `efficiency = actual / achievable`. 교차검증 분위수 손실·커버리지 보고. 함수 `train_frontier()`, `frontier_scores(area) -> list[dict]` (code, actual, q50, q90, gap, efficiency, interval). 결과 `data/scores/frontier_scores.json`, 지표 `data/models/frontier_metrics.json`.
- **O4 역혼잡통행료:** 기존 `engine.simulate`를 호출해, 거점·시간 슬롯별로 한 사람을 더 넣었을 때 다른 사람들이 겪는 추가 대기·혼잡(한계 외부비용, 원 환산 가정 명시)을 계산 → 슬롯별 할인 = min(한계 외부비용 × 환급률, 상한). 함수 `externality_table(area, event_id) -> list[dict]`, `pigouvian_discount(area, event_id, stop_ref, slot_start) -> dict`. 기존 `pricing.dynamic_discount`와 비교한 예산 효율(같은 분산 효과에 드는 할인 총액)을 리포트.
- **O5 GFBR 벤치마크:** `engine.simulate`와 `engine.router`/`engine.dispersion`/`engine.grouping`을 호출해 세 전략 비교: ① 독립 경로 후 사후 동승 매칭 ② 실시간 동승(반반택시형, 매칭 반경·대기 한도) ③ GFBR. 지표: 동승 성사율, 앵커·역 15분 피크, 골목 방문 지니, 1인 절감액, 계산 시간. 시드 20개 평균±표준편차. 함수 `run_benchmark(area, event_id, n_users, seeds) -> dict`, 결과 `data/scores/gfbr_benchmark.json`.
- **O6 퇴장 파동:** 공연장 구역(가정: 4~8구역, 정원 비례) 퇴장 시각을 정해 역 승강장 처리용량(열차 간격 × 열차 정원 × 승차 가능 비율, 가정 명시; 열차 시간표 OA-22750 또는 transit.json 활용) 이하로 유량을 유지. 유체 대기행렬 모델 + 탐욕/선형계획(scipy.optimize.linprog). 구역별로 일찍 나가지 않는 대신 골목 쿠폰 배정(고베 사례: 65%가 500엔 이하 보상이면 대기 의향). 함수 `plan_exit_waves(venue_code, attendance, end_time, sections=6) -> dict` (구역별 퇴장 시각, 역 대기 최대·평균, 기존 대비 감소율, 구역별 쿠폰 골목).
- 연결 함수(`engine/hooks_h.py`): 라우터 후보 점수에 프론티어 gap 반영, 가격에 역혼잡통행료 할인 반영. B 완료 후 통합.

### O7 (I): `pipeline/build_walknet.py`, `engine/walknet.py`, `data/walknet_<area>.json`
- Overpass API(`https://overpass-api.de/api/interpreter`)로 세 지역 bbox(SPEC §2)의 보행 가능 도로(highway=footway, path, pedestrian, residential, living_street, service, tertiary, secondary, primary, unclassified, steps, cycleway(보행 허용)) 노드·간선을 받는다. 요청은 지역당 1회, 실패 시 bbox를 나눠 재시도, 1초 이상 간격. 원본은 `pipeline/raw/osm/`.
- 간선에 길이, 가로등 밀도(safety.streetlights 격자), 안심귀갓길 근접, 공원·하천 여부를 붙인다. 지역당 파일 5MB 이하(좌표 반올림, 단순화, 차수 2 노드 축약).
- 함수: `shortest_path(area, a, b, mode='walk'|'run'|'night_safe') -> dict` (line, distance_km, minutes, lit_ratio), `loop_course(area, start, distance_km, prefer='lit') -> dict` (실제 도로 위 루프). A* + 비용 = 길이 × (1 + 어두움 벌점 + 차도 벌점).
- 연결 함수(`engine/hooks_walknet.py`): router의 도보 구간, running.run_course를 실제 경로로 교체하는 래퍼. B 완료 후 통합. OSM 출처 표기 "© OpenStreetMap contributors (ODbL)"을 `data/sources.json` 추가분(`data/sources_v2.json`)에 적는다.

### O8·O9 (J): `server/ai.py`, `server/external.py`, 새 엔드포인트
- **먼저 `claude-api` 스킬을 Skill 도구로 불러 읽고** 그대로 따른다. 모델은 환경변수 `NCHALO_MODEL`(기본 `claude-sonnet-5-5`), 가벼운 작업은 `claude-haiku-5-5`. 키는 `ANTHROPIC_API_KEY`. 키가 없으면 모든 AI 기능은 규칙 기반으로 대체하고 `"fallback": true`.
- **O8 컨시어지:** `POST /api/concierge` `{messages:[{role,content}], area?, lang?}` → Claude 도구 호출로 `engine.nlp.parse_request`, `engine.router.plan_packages`, `engine.congestion.forecast`, `engine.running.run_course` 등을 실행하고, 패키지 + 자연어 설명을 돌려준다. 도구 정의는 엔진 함수 시그니처(SPEC §4)에서 만든다. 응답 `{reply, packages?, tool_calls:[...], model, fallback}`. 다국어(ko/en/ja/zh) 지원.
- **비전 플로깅:** `POST /api/plogging/verify-ai` multipart(photo, meta) → Claude 비전으로 "쓰레기 봉투인지, 채움 정도, 의심 요소" 판별 + 기존 `engine.plogging.verify` 규칙 결과와 결합. 키 없으면 기존 결과만.
- **가게 소개·리뷰 요약:** `POST /api/ai/describe-alley` `{code}` → 골목 데이터(업종 구성, 야간 비중, 이유)로 짧은 소개 문구(한·영). 키 없으면 템플릿 문장.
- **O9 어댑터(`server/external.py`):** 환경변수 키가 있으면 호출, 없으면 저장 데이터·샘플로 대체. ① KOPIS 공연목록·예매상황판(`KOPIS_API_KEY`) → 행사 목록 보강 ② 기상청 단기예보(`DATA_GO_KR_KEY`, 공공데이터포털 15084084) → 강수·기온으로 우천·한파 대안 플래그 ③ 한국관광공사 집중률 예측(`DATA_GO_KR_KEY`) ④ 네이버 데이터랩 검색어 트렌드(`NAVER_CLIENT_ID/SECRET`) → 골목 이름 검색 추세로 "버즈-매출 괴리 지수"(검색은 오르는데 야간 매출 비중은 낮은 골목 = 다음에 뜰 골목). 엔드포인트 `GET /api/external/status`(어떤 키가 설정됐는지), `GET /api/external/weather?area=`, `GET /api/external/buzz?area=`.
- 서버 테스트(`server/tests/test_ai.py`, `test_external.py`)는 네트워크 없이 모킹으로. 기존 54개 테스트가 계속 통과해야 한다.

## 3. 새 API 경로 (G·H·I의 함수를 J가 아닌 오케스트레이터가 서버에 연결)

| 경로 | 함수 |
|---|---|
| GET /api/linger | linger.eli_table + model_card |
| GET /api/linger/{venue}?year= | linger.detected_events + eli |
| GET /api/frontier?area= | frontier.frontier_scores |
| GET /api/externality?area=&event_id= | externality.externality_table |
| POST /api/bench | bench.run_benchmark (캐시된 결과 우선) |
| POST /api/exit-waves | exitwave.plan_exit_waves |
| POST /api/route | walknet.shortest_path |

## 4. 완료 기준
각자 새 모듈 단위 테스트 통과, 결과 JSON 생성, 15~25줄 보고(만든 파일, 지표, 가정, 통합 방법, 남은 일).
