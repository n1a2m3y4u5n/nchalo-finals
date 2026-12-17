# N차로 시제품 (app/)

AI 야간 동선 패키지 "N차로"의 시제품. FastAPI 서버(`server/`)가 분석 엔진(`engine/`)과 가공 데이터(`data/`)를 API로 내보내고, 정적 프런트엔드(`web/`)를 같은 출처에서 서빙한다. 계약서는 `SPEC.md`.

## 로컬 실행

가상환경을 만들지 않는다(SPEC §0). 필요한 패키지는 이미 설치되어 있다. 새 PC라면 `python -m pip install --user -r requirements.txt`.

```bash
cd app
python -m uvicorn server.main:app --port 8765          # http://127.0.0.1:8765/
python -m uvicorn server.main:app --port 8765 --reload # 개발 중 자동 재시작
```

- 화면: `http://127.0.0.1:8765/` (목 데이터 모드는 `/?mock=1`)
- API 문서(Swagger): `http://127.0.0.1:8765/docs`
- 상태 확인: `http://127.0.0.1:8765/api/health?detail=1` (엔진 함수 준비 현황 포함)

### 환경변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `SEOUL_API_KEY` | 없음 | 서울 열린데이터광장 인증키. 있으면 `/api/realtime/{code}` 가 121곳 모두 실제 호출. 없으면 샘플 키로 POI009(광화문·덕수궁)만 실제 호출하고 나머지는 혼잡 예측값(`"simulated": true`) |
| `CLIENT_IP_HEADER` | 없음 | 요청 제한에 쓸 클라이언트 IP 헤더(Fly는 `Fly-Client-IP`). 비우면 소켓 주소 |
| `RATE_LIMIT_PER_MIN` / `RATE_LIMIT_BURST` | 60 / 30 | POST `/api/*` **클라이언트별** 토큰 버킷. 클라이언트 = 서명한 httpOnly 쿠키 `nchalo_cid`(서버가 `index.html`·첫 POST 응답에서 발급) 또는 `X-Client-Id` 헤더(16~64자 `[A-Za-z0-9_-]`). `/api/simulate`·`/api/plogging/verify` 는 3, `/api/plan` 은 2를 쓴다 |
| `RATE_LIMIT_IP_PER_MIN` / `RATE_LIMIT_IP_BURST` | 600 / 300 | 같은 IP 전체 상한(기본 클라이언트 한도 × 10). 넘으면 429 `scope: network` |
| `NCHALO_EVENT_MODE` | 없음 | `1` 이면 행사(본선) 모드: 클라이언트 120/60, IP 6000/3000, AI 클라이언트 10/5·IP 300/100 이상으로 올린다 |
| `NCHALO_CLIENT_SECRET` | 없음(프로세스별 임시 키) | 클라이언트 쿠키 HMAC 서명 키. 머신이 여러 대면 같은 값을 넣는다 |
| `CORS_ORIGINS` | 없음 | 추가 허용 출처(쉼표 구분). localhost·127.0.0.1 은 항상 허용 |
| `APP_VERSION` | 0.1.0 | `/api/health` 의 version |
| `ANTHROPIC_API_KEY` | 없음 | O8 Claude 기능(컨시어지·비전 플로깅·골목 소개). 없으면 규칙 기반·템플릿으로 대체(`"fallback": true`). 주의: 이 키가 있으면 `engine.nlp` 의 LLM 보강 훅도 `/api/parse` 에서 켜진다 |
| `NCHALO_MODEL` / `NCHALO_LIGHT_MODEL` / `NCHALO_VISION_MODEL` | claude-sonnet-5-5 / claude-haiku-5-5 / (NCHALO_MODEL) | 컨시어지 / 골목 소개 / 비전 판정 모델 |
| `NCHALO_EFFORT` / `NCHALO_MAX_TOKENS` | medium / 8000 | 컨시어지 호출 1회의 effort 와 max_tokens(생각 포함) |
| `NCHALO_AI_TIMEOUT_SEC` / `NCHALO_CONCIERGE_DEADLINE_SEC` | 30 / 60 | Claude 호출 1회 타임아웃 / 컨시어지 전체 마감 |
| `AI_RATE_PER_MIN` / `AI_RATE_BURST` / `AI_DAILY_LIMIT` | 6 / 3 / 500 | Claude 를 실제로 부르는 요청의 클라이언트별 토큰 버킷(넘으면 429) / 프로세스당 하루 호출 상한(넘으면 규칙 기반) |
| `AI_IP_RATE_PER_MIN` / `AI_IP_BURST` | 60 / 30 | AI 요청의 같은 IP 전체 상한 |
| `NCHALO_AI_DAILY_BUDGET_WON` / `NCHALO_USD_KRW` | 3000 / 1500 | AI 원화 일일 예산(KST). 호출마다 `usage` × 가격표(`server/ai_budget.py` 맨 위, 공식 가격 페이지로 확인) × 환율. 다 쓰면 규칙 기반(`fallback_reason: budget_exhausted`) |
| `NCHALO_AI_LEDGER_URL` / `NCHALO_INTERNAL_TOKEN` | 없음 | 수집기 공유 카운터(`GET/POST /internal/counters/ai-budget-YYYY-MM-DD`). 있으면 모든 머신이 하루 합계 하나를 쓴다(재시작에도 유지) |
| `FLY_MACHINE_COUNT` / `WEB_CONCURRENCY` | Fly 2·로컬 1 / 1 | 공유 카운터가 없거나 안 될 때 프로세스당 예산 = 예산 ÷ (머신 수 × 워커 수). `WEB_CONCURRENCY` 는 uvicorn 워커 수이기도 하다 |
| `NCHALO_AI_LEDGER_PATH` | 없음 | 로컬 누적을 JSON 파일로도 남긴다(로컬 PC·볼륨용. Fly 루트 파일 시스템은 재시작 때 초기화) |
| `NCHALO_CONCIERGE_CACHE_SEC` | 600 | 같은 컨시어지 요청(대화·지역·언어·모델) 응답 캐시. `cached: true`, Claude 를 다시 부르지 않음. `0` 이면 끈다 |
| `NCHALO_SERVER_FALLBACK` | 1 | Sonnet·Opus 5.5 거절 시 서버 측 대체(`fallbacks: "default"`) 사용 여부 |
| `DATA_GO_KR_KEY` | 없음 | 공공데이터포털: 기상청 단기예보·초단기실황(15084084), 한국관광공사 관광지 집중률. 디코딩 키·16진 키는 서버가 인코딩, `%` 가 든 인코딩 키는 그대로 쓴다. 미활성 키(`SERVICE_KEY_IS_NOT_REGISTERED_ERROR`)는 `fallback_reason: key_not_registered` |
| `KOPIS_API_KEY` / `KOPIS_DETAIL_LIMIT` | 없음 / 20 | KOPIS 공연목록·상세·시설·예매상황판 → `/api/external/events`. 상세 조회는 요청당 상위 20개까지 |
| `SEOUL_SUBWAY_API_KEY` | 없음 | 서울시 지하철 실시간 도착정보 → `/api/external/subway`(30초 캐시). 없으면 `transit.json` 막차 시각 |
| `EXTERNAL_TIMEOUT_SEC` / `EXTERNAL_CACHE_TTL_SEC` | 5 / 600 | 외부 어댑터 타임아웃 / 성공 응답 캐시(실패는 60초) |
| `NCHALO_WALKNET_DISABLE` | 없음 | `1` 이면 O7 보행 네트워크를 끈다. 기본은 서버 시작 시 `engine.hooks_walknet.install()`(router 도보 구간·`running.run_course` 를 OSM 실제 경로로) 후 백그라운드 `warm()`(세 지역 그래프 적재, 지역당 약 1초) |
| `NCHALO_PIGOUVIAN` | 1 | O4 역혼잡통행료 분산 보상. 행사 패키지 가격에 `분산 보상 (역혼잡통행료)` 별도 항목(list 0, package −할인, 행사 주최·서울시 재원)을 더한다. 가게 할인은 그대로. `0` 이면 끈다 |

## API 요약 (SPEC §5)

| 메서드 | 경로 | 비고 |
|---|---|---|
| GET | `/api/health` | `?detail=1` 이면 엔진 준비 현황 |
| GET | `/api/areas` | |
| GET | `/api/places?area=&when=` | 각 장소에 `congestion` = `engine.congestion.forecast` (기본 현재 시각, `when` 은 선택). 예측 실패 장소는 `null` |
| GET | `/api/alleys?area=` | `data/scores/alley_scores.json` 이 있으면 그것, 없으면 시작 시 `score_alleys` 결과를 메모리에 둔다 |
| GET | `/api/events?area=` | 샘플 행사 |
| POST | `/api/parse` | `{"text", "defaults"?}` |
| POST | `/api/plan?k=3` | router req. `start` 가 없으면 행사 종료 시각 또는 현재 시각(10분 올림) |
| POST | `/api/simulate` | `{"area","event_id","n_users","seed"?}`. 같은 요청은 10분 캐시 |
| POST | `/api/groups` | `{"buyers": [...], "max_size"?}` |
| POST | `/api/run-course` | `{"area","start"?,"distance_km","plogging","when"?}`. `start` 가 없으면 지역 중심 |
| POST | `/api/plogging/verify` | multipart `photo`(JPEG/PNG/WEBP/GIF, 5MB 이하) + `meta`(JSON 문자열) |
| GET | `/api/trash-hotspots?area=` | area 를 빼면 모든 지역 |
| GET | `/api/realtime/{code}` | 실시간 도시데이터 요약(5초 타임아웃, 60초 캐시, 실패 시 예측값으로 대체) |
| GET | `/api/models` | |
| GET | `/api/sources` | `sources.json` + 필수 출처 문구 |
| POST | `/api/concierge` | O8. `{"messages":[{"role","content"}], "area"?, "lang": ko\|en\|ja\|zh}` → `{reply, packages, request, tool_calls:[{name,input_summary,ok,ms}], model, fallback}`. Claude 가 엔진 함수(parse_request, plan_packages, forecast_congestion, run_course, list_alleys, list_events, simulate_dispersion, get_weather, subway_arrivals)를 도구로 최대 5라운드 호출. 선택 `booking_id`·`position`(내 예약만)이 있으면 여행 중 도움 도구 get_my_itinerary·replan_remaining·compare_modes 와 카드 replan·modes (contracts/api.md) |
| POST | `/api/plogging/verify-ai` | O8. `/api/plogging/verify` 와 같은 업로드 제한. Claude 비전 판정과 규칙 판정이 **둘 다** 통과해야 인증(`agreement`, `rule`, `ai`, `suspicious`). AI 가 거절하면 QR 봉투를 사용 처리하지 않는다 |
| POST | `/api/ai/describe-alley` | O8. `{"code","lang"}` → 2~3문장 골목 소개(가벼운 모델, 24시간 캐시). 키 없으면 템플릿 |
| GET | `/api/external/status` | 어떤 키가 설정됐는지(true/false만, 값은 절대 안 나감), 어댑터별 마지막 호출 결과·실패 이유, AI 한도·사용량·원화 예산(`ai.budget`: spent_today_won, remaining_won, exhausted, mode) |
| GET | `/api/external/weather?area=` | 기상청 초단기실황 + 단기예보(격자는 지역 중심에서 LCC 변환) → 비·눈·한파·바람 플래그, 실내 대안 권고 |
| GET | `/api/external/events?area=` | 샘플 행사 + KOPIS 회차(`source: kopis`, `times_known: true`): 공연목록(31일·100행, 쪽 넘김) → 공연상세 회차 안내·공연 시간 → 시설 좌표(600m 안 121곳 장소 코드)·좌석. 예상 관객 = 좌석 × 가정 점유율(75%, 예매 10위 안 90%, 3위 안 95%). 상세·시설 24시간 캐시 |
| GET | `/api/external/crowd?area=` | 한국관광공사 관광지 집중률 예측(자치구별, 7일) |
| GET | `/api/external/subway?station=` | 다음 열차·막차 여부. 실패하면 저장 시간표 막차 시각(`fallback: true`) |
| GET | `/api/linger` | O1·O2. `{"table": eli_table(), "model": model_card(), "venues": venues()}`. 5분 캐시 |
| GET | `/api/linger/{venue}?year=` | O1·O2. `venue` = POI109 / slug(`jamsil-sports`) / 한국어 이름. → `{venue, eli, eli_by_month, eli_by_weekday, eli_by_year, events, data_sources}`. 없는 행사장 404 |
| GET | `/api/frontier?area=` | O3. `frontier.api_payload(area)` → `{area, alleys:[{code,name,actual,q10,q50,q90,achievable,gap,efficiency,interval,...}], model:{cv 지표}, data_sources, fallback}`. area 를 빼면 서울 전체(1,566곳). 라우터에는 연결하지 않음 |
| GET | `/api/externality?area=&event_id=` | O4. `externality.api_payload` → `{event_id, event_title, reference, table:[15분 슬롯×거점 mec_won·discount_won], budget, assumptions, simulated}`. 인자별 10분 캐시. 없는 행사 404 |
| POST | `/api/exit-waves` | O6. `{"venue_code","attendance"?,"end_time"?,"sections":4~8,"event_id"?,"max_hold_min"?}` → 구역별 퇴장 시각·역 대기·쿠폰 골목. 인자별 10분 캐시(첫 계산 약 1초) |
| POST | `/api/bench` | O5. `{"area"?,"event_id"?,"n_users"?,"seeds"?}`. 기본 조건(저장된 `data/scores/gfbr_benchmark.json`)이면 캐시(시드 20개), 다른 조건은 요청 중 계산이라 시드 5개·이용자 1,000명 이하로 줄이고 `live: true, capped` 표시. 토큰 버킷 비용 5 |
| POST | `/api/route` | O7. `{"area","a"\|"from","b"\|"to","mode": walk\|run\|night_safe}` (좌표는 `{"lat","lng"}` 또는 `[lat,lng]`) → `{line, distance_km, minutes, lit_ratio, ..., fallback}`. 그래프가 없으면 직선×1.3(`fallback: true`), 네트워크에서 너무 먼 점은 400 |
| GET | `/api/external/buzz?area=` | 야간 모멘텀 지수(키 불필요): 21~24시 매출 비중의 전년 동분기 대비 변화(%p) + 같은 유형 서울 상권 중 백분위 → `next_hot` (네이버 데이터랩은 쓰지 않음) |

`/api/models` 는 B 의 `engine.registry.models()` 뒤에 2단계 모델 11개(`"phase": "v2"`, `available`, `headline`, 지표)를 붙인다(`server/v2.py::extra_models`). `/api/sources` 는 `sources_v2.json`(OSM 보행 네트워크)을 붙이고 "보행 경로: © OpenStreetMap contributors (ODbL)" 문구를 더한다.

오류는 모두 `{"error": "한국어 메시지", "detail": ...}`. 2단계 경로는 엔진 KeyError → 404, ValueError → 400. 엔진 함수가 아직 없으면 503, 입력 검증 실패는 422, 요청 제한 초과는 429(`Retry-After`), 본문 초과는 413. AI 경로는 POST 토큰 버킷 비용이 크다(컨시어지·비전 5, 골목 소개 2).

장애 대응·본선 규모 조정은 `RUNBOOK.md`, 부하 테스트는 `loadtest/run.py`(로컬 서버 전용).

## 테스트

```bash
cd app
python -m unittest discover -s server/tests -t . -v
python -m unittest discover -s engine/tests -t .
```

가짜 엔진(`server/tests/fake_engine.py`)을 `EngineBridge(modules=...)` 로 주입하므로 `engine/` 이 미완성이어도 돈다. 실시간 도시데이터 파서는 저장된 실제 응답(`server/tests/fixtures/sample_citydata.json`)으로 검사한다.

## 배포 (Fly.io)

설정 파일: `Dockerfile`, `.dockerignore`, `fly.toml` (앱 `nchalo-seoul-night`, 리전 `nrt`, 512MB, 유휴 시 정지, `/api/health` 헬스체크). 이미지에는 `engine/ server/ web/ data/` 만 들어가고 `pipeline/`(raw 포함)과 `tests/` 는 빠진다. 컨테이너는 비루트 사용자로 `uvicorn server.main:app --host 0.0.0.0 --port 8080 --proxy-headers` 를 실행한다.

```bash
cd app
fly auth login
fly launch --no-deploy --copy-config --name nchalo-seoul-night   # 앱 이름이 이미 있으면 fly.toml 의 app 을 바꾼다
fly secrets set SEOUL_API_KEY=<서울 열린데이터광장 인증키>         # 선택. 없으면 POI009 만 실측
fly secrets set ANTHROPIC_API_KEY=<키> DATA_GO_KR_KEY=<키> KOPIS_API_KEY=<키> SEOUL_SUBWAY_API_KEY=<키>  # 모두 선택
fly deploy
fly status && curl https://nchalo-seoul-night.fly.dev/api/health
```

- 첫 요청은 머신이 깨어나는 데 몇 초 걸린다(`min_machines_running = 0`).
- `web/` 의 모든 파일은 `Cache-Control: no-cache`(ETag 재검증)로 나간다. 파일명에 해시가 없고 ES 모듈을 버전 문자열 없이 불러오므로, 재배포 직후에도 옛 모듈과 새 모듈이 섞이지 않는다. 읽기 전용 GET API(areas·alleys·events·models·sources)는 5분, 나머지 API는 `no-store`.
- `data/` 는 30MB 이하로 유지한다(SPEC §3). 이미지에 그대로 들어간다.

## 출처 표기

화면과 `/api/sources` 에 다음 문구를 표시한다.
- 출처: 서울 열린데이터광장
- 출처: 서울특별시·KT, 서울시 통신데이터 (생활인구·생활이동 등 KT 통신데이터를 쓴 경우, `sources.json` 에서 자동 감지)
- 지도: © OpenStreetMap contributors (타일: OpenStreetMap)
- 보행 경로: © OpenStreetMap contributors (ODbL) (`sources_v2.json` 이 있으면 자동)
