# nchalo-collector: 서울시 실시간 도시데이터 상시 수집기

C 계획(`docs/next/C_data_tech.md`) 백로그 1(수집기 + 시계열 저장소)과 5(이력·예측 성적표 + 수집 기간 표기)의 수집기 쪽 구현이다. 메인 앱 `nchalo-seoul-night` 와 **별도 Fly 앱**이라 메인 앱 배포·정지와 무관하게 계속 돈다.

- 공개 주소(읽기 전용 GET): https://nchalo-collector.fly.dev
- 내부망 주소(메인 앱이 쓰는 곳): `http://nchalo-collector.internal:8080` (Fly 6PN, 같은 org `personal`)
- 머신 `collector-1`(id `817205f970d378`, nrt, shared-cpu-1x 256MB, 상시), 볼륨 `nchalo_data`(`vol_4m37g6p98jewok1v`, 3GB, `/data`)
- 시계열 시작: **2026-11-24 13:45:30 KST** (이 PC 의 로컬 수집기 첫 주기를 백필). Fly 자체 수집은 14:03 KST 부터
- 내부망 전용 공유 카운터 `/internal/counters/{name}` (메인 앱 `server/ai_budget.py` 의 AI 원화 예산 합계)

## 지금 Fly 에 있는 것 (2026-11-24 14:15 KST 기준)

flyctl 이 막히기 전에(이 PC 에서 flyctl.exe 는 처음부터 실행되지 않았다) **Fly GraphQL·Machines API 를 `flyapi.py`(Python httpx)로 직접 불러** 아래를 만들었다. flyctl 바이너리를 복사·우회 실행하지 않았다. 오케스트레이터 지시에 따라 14:15 이후로는 Fly 쪽을 바꾸지 않았고, 이후 배포는 GitHub Actions(`.github/workflows/deploy-collector.yml`)로 한다.

| 자원 | 상태 |
|---|---|
| 앱 `nchalo-collector` (org personal) | 있음, deployed |
| IP | 공유 IPv4 `66.241.124.228`, IPv6 `2a09:8280:1::21e:da78:0` |
| 볼륨 `nchalo_data` | `vol_4m37g6p98jewok1v`, 3GB, nrt, 암호화 |
| secret `SEOUL_API_KEY` | 설정됨(머신 안에서 길이만 확인) |
| secret `NCHALO_INTERNAL_TOKEN` | **없음(대기)**. 아래 "공유 카운터" 절차로 넣는다 |
| 머신 `817205f970d378` | `python:3.12-slim` + machine files(`/app/collector.py`, `/app/places.json`), 14:13 판. 수집·조회 API·예측 성적 사전 계산은 동작, **/internal/counters 는 이 판에 없음**(다음 배포부터) |
| 발급한 토큰 | GraphQL 로 만든 limited access token: 앱 전용 deploy(2시간)·조직 deploy(1시간) 여러 개. 모두 오늘 중 만료, 저장하지 않음 |

다음 배포(워크플로)는 Dockerfile 이미지로 같은 머신을 제자리 갱신한다. 이미지 코드는 `/srv/collector` 에 있고 `fly.toml [processes]` 가 그 경로를 실행하므로, 첫 판의 `/app` 파일이 남아 있어도 섞이지 않는다. 혹시 flyctl 이 이 머신을 갱신하지 못하면(API 로 만든 머신이라) 머신만 지우고(`flyctl machine destroy 817205f970d378 --force -a nchalo-collector`, 볼륨·데이터는 남음) 워크플로를 다시 돌리면 같은 볼륨에 새 머신이 붙는다.

## 구조

```
서울 열린데이터광장 citydata (OA-21285, 장소 1곳 = 1호출, 응답 약 150KB)
        │  urllib, 20초 타임아웃, 호출 간 1초 이상
        ▼
collector.py (표준 라이브러리만, python:3.12-slim 그대로)
  ├─ 스케줄러: 장소별 다음 호출 시각. 대상 지역 23곳 10분, 나머지 98곳 20분, 주기 안에서 고르게 분산
  ├─ 적응형 감속: 한도 오류(ERROR-337·HTTP 429·"트래픽/초과") → 간격 ×2 + 30분 휴식, 3회 연속이면 자정(KST)까지 휴식
  │              인증 오류(INFO-100) → 30분 휴식, 최근 20회 중 10회 이상 오류 → 간격 ×1.5 + 5분 휴식
  │              1시간 동안 오류 0 → 간격 ÷1.5 (최소 1배, 최대 8배)
  ├─ /data/summary/YYYY-MM-DD.jsonl(.gz)  로컬 수집기와 같은 줄 스키마 + "src":"fly"
  ├─ /data/raw/YYYY-MM-DD.jsonl(.gz)      지금 버리던 블록: 인구 전체(성별·연령·상주·REPLACE_YN·FCST_PPLTN 12개),
  │                                        상권 전체(업종·연령·성별·개인/법인), 지하철·버스 5·10·30분·누적 승하차,
  │                                        주차장(PRK_STTS 동적 필드), 따릉이(SBIKE_STTS), 사고·통제, 재난문자,
  │                                        행사, 날씨(24시간 예보 포함), 도로 평균. 충전소·링크별 도로·정류장 목록은 버림
  ├─ /data/nchalo.sqlite (WAL)            obs(장소·수집 시각·출처), fcst(장소·발행 PPLTN_TIME·h 1~12), feed_log(호출 결과)
  │   날짜가 바뀌면 전날 jsonl 을 gzip 으로 묶는다
  ├─ 예측 성적 사전 계산: 121곳 전체 1·3·7·14·30일을 30분마다(30일치는 이 PC 에서도 9초라 요청 중 계산하지 않음)
  └─ HTTP :8080 ([::] IPv4/IPv6 겸용, 공개 요청은 IP 당 분당 120 토큰, 내부망은 제한 없음)
         GET /health  /history  /forecast-score  /coverage  /export          (공개 주소·내부망)
         GET·POST /internal/counters/{name}                                   (내부망 + X-Internal-Token 만)
        ▲
        │ http://nchalo-collector.internal:8080 (5초 타임아웃, 60초 캐시)
메인 앱 app/server/history.py: /api/history · /api/forecast-score · /api/collection
  (로컬 실행 시에는 collect/citydata/*.jsonl 을 직접 읽는다)
메인 앱 app/server/ai_budget.py: NCHALO_AI_LEDGER_URL=http://nchalo-collector.internal:8080 이면 AI 예산을 카운터에 더한다
```

## 배포

**기본 경로: GitHub Actions** `.github/workflows/deploy-collector.yml` (workflow_dispatch 전용). 이 PC 에서는 flyctl.exe 가 Windows 애플리케이션 제어 정책으로 막혀 있다(우회하지 않는다).

1. 저장소 비밀값 `FLY_API_TOKEN` (앱이 이미 있으므로 `fly tokens create deploy -a nchalo-collector` 로 충분), 선택 `NCHALO_INTERNAL_TOKEN`, 선택 `SEOUL_API_KEY`(이미 앱에 설정돼 있어 보통 불필요).
2. Actions → "Deploy collector" → Run workflow (`gh workflow run deploy-collector.yml`).
3. 워크플로: 수집기 오프라인 테스트 → 앱·볼륨이 없을 때만 생성 → 비밀값 stage(값은 출력 안 함) → `flyctl deploy --remote-only --ha=false` → `/health` 확인 + `/internal/...` 이 공개 주소에서 404 인지 확인.

`flyapi.py` 는 첫 배포에 쓴 Fly HTTP API 스크립트다(GraphQL 로 limited access token 을 발급받아 Machines API 호출, 이미지 빌드 없이 `python:3.12-slim` 에 files 주입). 오케스트레이터 지시로 지금은 쓰지 않는다. 읽기 명령(`status`, `health`, `logs`)도 매번 2시간짜리 앱 토큰을 하나 발급한다는 점에 유의한다. 대신 공개 주소(`/health`, `/coverage`)로 상태를 본다.

## 공유 카운터 (`/internal/counters/{name}`)

`server/ai_budget.py`(K3) 계약 그대로다.

```
GET  /internal/counters/ai-budget-2026-11-24              → {"name": "ai-budget-2026-11-24", "values": {"won": 36, "calls": 2, ...}}
POST /internal/counters/ai-budget-2026-11-24  {"add": {"won": 18.0, "calls": 1, ...}, "machine": "<FLY_MACHINE_ID>"}
                                                          → 더한 뒤 합계(같은 형식)
```

- 인증: 헤더 `X-Internal-Token` == 수집기 secret `NCHALO_INTERNAL_TOKEN` (상수 시간 비교). 토큰 미설정이면 503, 틀리면 401.
- 내부망 전용: Fly 프록시(공개 주소)를 거친 요청(`Fly-Client-IP` 헤더)은 404. 6PN(`fdaa:`)·루프백만 받는다.
- 이름·키: `[A-Za-z0-9_.:-]{1,64}`, 키 32개 이하, 값은 유한한 숫자(|값| ≤ 1e12), 본문 4KB 이하. 정수로 떨어지는 합계는 정수로 돌려준다.
- 저장: 볼륨 SQLite `counters(name, key, value)` 에 `BEGIN IMMEDIATE` + UPSERT(원자적, 스레드 8개 × 25회 동시 덧셈 테스트 통과). 더한 내역은 `counter_log` 에 남는다.
- 검증: 로컬에서 실제 `AiBudget` 두 인스턴스(머신 2대 흉내)가 이 서버에 더해 `mode: shared`, 합계 36원·2회로 맞았다.

**토큰 넣기(대기 중)**: 한 번 만든 값을 두 앱에 같이 넣는다. 값은 파일·로그에 남기지 않는다.
```bash
python -c "import secrets; print(secrets.token_hex(24))"   # 출력값을 GitHub 저장소 비밀값 NCHALO_INTERNAL_TOKEN 에 붙여 넣는다
# 수집기: deploy-collector.yml 이 stage 한다
# 메인 앱: deploy.yml 의 secret stage 단계에 같은 줄 추가
#   flyctl secrets set --stage "NCHALO_INTERNAL_TOKEN=$INTERNAL_TOKEN" -a nchalo-seoul-night   (+ env NCHALO_AI_LEDGER_URL)
```

## 호출 예산(하루, 같은 SEOUL_API_KEY)

| 호출 주체 | 계산 | 호출/일 |
|---|---|---|
| Fly 수집기 대상 지역 | 23곳 × 144회(10분) | 3,312 |
| Fly 수집기 나머지 | 98곳 × 72회(20분) | 7,056 |
| **Fly 수집기 합계** | | **10,368** (시간당 432, 분당 7.2) |
| 이 PC 로컬 수집기(계속 실행 중) | 23 × 144 + 98 × 48(30분) | 8,016 |
| 메인 앱 `/api/realtime/{code}` | 장소별 60초 캐시, 사용자 트래픽에 비례 | 가변 |

서울 열린데이터광장 일반 인증키의 공식 일일 한도는 아직 확인하지 못했다(C 계획 부록). 실측(14:13~14:36 KST, 재시작 후): 대상 지역 간격 중앙값 10.0분·나머지 20.0분, 오늘 호출 176회 모두 성공(한도·인증 오류 0건, 감속 배수 1.0). 로컬 수집기는 Fly 수집과 겹치므로, Fly 가 하루 안정적으로 돌면 로컬 수집기를 멈춰 키 부하를 절반으로 줄이는 것을 권한다(결정은 오케스트레이터).

## 저장량과 비용

실측(첫 45건): 원본 블록 1건 평균 14.4KB(gzip 1.8KB), 요약 1건 1.4KB(gzip 0.13KB).

| 항목 | 하루 |
|---|---|
| raw gzip 보관 | 약 19MB (그날 평문 파일은 자정 압축 전까지 최대 약 150MB) |
| summary gzip 보관 | 약 1.4MB |
| SQLite(obs 1만 행 + fcst 약 11만 행 + feed_log) | 약 15~20MB |
| **합계** | **약 35~40MB/일 → 3GB 볼륨으로 약 70일** (12/18 본선까지 약 25일 = 1GB) |

비용(월, 추정): shared-cpu-1x 256MB 상시 약 $2.0~2.3(nrt) + 볼륨 3GB × $0.15 = $0.45 + 볼륨 스냅샷(기본 5일 보관, 사용량 비례) 수 센트 + 공유 IPv4·IPv6 무료 + 수신 트래픽 무료(서울 API 응답 하루 약 1.5GB 는 들어오는 쪽), 나가는 트래픽 소량. **합계 약 $2.5~3/월.** 볼륨이 모자라면 Machines API `PUT /v1/apps/nchalo-collector/volumes/{id}/extend` 로 늘린다(줄이기는 안 됨).

## 데이터 읽는 법

공개 URL 과 내부 주소는 같은 API 다. 시각은 모두 KST. `from`/`to` 에 날짜만 주면 그날 0시~23:59:59.

```bash
curl https://nchalo-collector.fly.dev/health          # 수집 상태, 오늘 행 수, 감속 배수, 최근 오류
curl https://nchalo-collector.fly.dev/coverage        # 수집 기간·행 수·출처별·일별·공백(30분 이상)·실제 간격(최근 24시간)·저장량
curl "https://nchalo-collector.fly.dev/history?code=POI109&from=2026-11-24&to=2026-11-25&fields=congest,ppltn_min,ppltn_max,fcst&dedupe=1"
curl "https://nchalo-collector.fly.dev/history?code=POI109&from=2026-11-24T18:00&to=2026-11-24T23:59&fields=raw.prk,raw.sbike,raw.acdnt"  # raw.* 는 48시간 이하
curl "https://nchalo-collector.fly.dev/forecast-score?code=POI109&days=7"   # code 를 빼면 121곳 전체
curl "https://nchalo-collector.fly.dev/export?kind=summary"                 # 파일 목록
curl -o raw-2026-11-24.jsonl.gz "https://nchalo-collector.fly.dev/export?kind=raw&date=2026-11-24"  # 지난 날은 .gz, 오늘은 평문
```

- `/history`: 기본 필드는 요약 전체에서 `fcst` 만 뺀 것. `fields` 로 고르고(`fcst`, `all`, `raw.<블록>`), `dedupe=1` 이면 같은 PPLTN_TIME 을 한 행으로. `src` 는 `fly`(Fly 수집) 또는 `local`(PC 백필).
- `/forecast-score`: 서울시 `FCST_PPLTN` 의 h번째(1~12) 예측을, 목표 시각 ±15분(`tol`) 안 같은 장소의 실제 관측과 짝지어 리드타임별 `level_acc`(4단계 일치율), `level_within1`, `mae`(인구 범위 중간값 절대오차, 명), `mape_pct`, `bias`, 지속성 기준선(`persistence_acc`, `persistence_mae`)과 `skill_mae_vs_persistence` 를 낸다. 창의 끝은 마지막 관측 시각. 아직 목표 시각이 안 온 짝은 `pending_pairs`.
- 메인 앱(배포 후): `https://nchalo-seoul-night.fly.dev/api/collection` 의 `summary.label` 이 기획안 "수집 기간" 문구다.
- 출처 표기: 서울 열린데이터광장(서울시 실시간 도시데이터, OA-21285). 모든 응답에 `attribution` 이 있다.

## 운영 명령

```bash
curl https://nchalo-collector.fly.dev/health                       # 토큰 없이 상태 확인
python -P collector/tests/test_collector.py                        # 오프라인 테스트(저장소 루트에서)
# flyctl 이 되는 곳(GitHub Actions 러너 등):
flyctl logs -a nchalo-collector
flyctl ssh console -a nchalo-collector -C "ls -la /data /data/raw"
flyctl ssh console -a nchalo-collector -C "python /srv/collector/collector.py import /data/imports/<파일> --src local"
```

**백필(완료)**: `collector/backfill.py` 가 이 PC 의 `collect/citydata/2026-11-24.jsonl`(265행, 13:45:30~13:56:54)을 올려 `src='local'` 로 넣었다(Machines exec 로 gzip 을 base64 15KB 조각씩 전달, exec 본문 한도 16~30KB 사이). 원본은 `/data/imports/local-2026-11-24-20261124T140516.jsonl.gz`. 그 뒤 로컬 행은 Fly 수집과 겹치므로 다시 올릴 필요는 없다. Fly 수집에 공백이 생겨 로컬 파일로 메우려면 flyctl 이 되는 곳에서 `flyctl ssh sftp shell` 로 `/data/imports/` 에 올린 뒤 위의 `import` 명령을 쓴다(같은 code·fetched_at·src 는 무시). `backfill.py` 는 `flyapi.py`(토큰 발급)에 기대므로 지금은 쓰지 않는다.

### 멈추기

- **일시 정지**: `flyctl machine stop 817205f970d378 -a nchalo-collector` (데이터·볼륨 유지, 머신 요금 중단, 볼륨 요금은 계속). 재개는 `flyctl machine start`. 수동 정지는 restart policy(always)가 되살리지 않는다.
- **완전 삭제**: Fly 대시보드에서 앱 `nchalo-collector` 삭제, 또는 `flyctl apps destroy nchalo-collector`. 볼륨과 데이터가 모두 지워지므로 먼저 `/export` 로 받아 둔다.

## 메모

- 로컬 수집기(`app/pipeline/collect_citydata.py`)와 줄 스키마가 같다. Fly 줄에는 `"src": "fly"` 가 더 있다. 바꾸면 `summarize` 두 곳을 같이 바꾼다.
- 예측 성적 규칙은 `collector.py::score_forecasts` 와 `app/server/history.py::score_forecasts` 가 같다(메인 앱 로컬 모드용 사본).
- 메인 앱 uvicorn 은 `0.0.0.0`(IPv4)만 듣기 때문에 내부망에서 메인 앱 쪽으로는 닿지 않는다. 메인 앱 → 수집기 방향만 쓰므로 문제없다.
