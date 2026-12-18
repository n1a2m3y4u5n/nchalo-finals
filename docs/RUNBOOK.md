# N차로 장애 대응 리허설 (본선 12/18~19)

운영 주소 `https://nchalo-seoul-night.fly.dev` · 앱 `nchalo-seoul-night` · 리전 `nrt`. 명령은 `app/`에서 실행한다.
키 값은 화면·로그·이 문서에 적지 않는다. `fly secrets set`·`fly scale`은 머신을 다시 시작한다(메모리의 요청 제한 버킷과 로컬 AI 예산 누적이 0이 된다).

## 0. 본선 전날(12/17) 체크리스트

| 순서 | 할 일 | 명령 / 확인 |
|---|---|---|
| 1 | 행사 모드 켜기(공용 Wi-Fi 한 IP에서 100명 이상) | `fly secrets set NCHALO_EVENT_MODE=1` |
| 2 | 쿠키 서명 키(머신이 여러 대일 때 쿠키가 머신 사이에서 유지됨) | `fly secrets set NCHALO_CLIENT_SECRET=$(python -c "import secrets;print(secrets.token_hex(32))")` |
| 3 | 규모 키우기(5장) | `fly scale vm shared-cpu-4x --memory 2048` → `fly secrets set WEB_CONCURRENCY=3` (머신은 1대 유지: DB가 머신별 볼륨이라 2대면 예약이 갈라진다) |
| 4 | AI 예산: 머신·워커 수와 예산 | `fly secrets set FLY_MACHINE_COUNT=1 NCHALO_AI_DAILY_BUDGET_WON=30000` (기본 3,000원은 컨시어지 약 30회분) |
| 5 | 유휴 정지 끄기 | `fly.toml`의 `min_machines_running = 1`로 바꾸고 `fly deploy`(18일 아침까지 유지, 19일 끝나면 0으로 되돌림) |
| 6 | 미리 깨우기 | 4장의 pre-warm 스크립트 |
| 7 | 상태 확인 | `curl -s https://nchalo-seoul-night.fly.dev/api/external/status` → `ai.budget.exhausted=false`, `ai.limits.event_mode=true`, `keys.*` |
| 8 | 오프라인 대비 | 발표 노트북에서 로컬 서버를 한 번 띄워 본다(1장). 휴대폰 핫스팟 준비 |

리허설(12/17)에서 아래 1~4장을 각각 한 번씩 일부러 일으켜 본다: Wi-Fi 끊기, 서울 API 실패, AI 키 제거, 머신 정지 후 첫 요청.

## 1. 본선장 Wi-Fi가 끊겼을 때

증상: 화면이 "네트워크 오류"를 띄우고, `/api/health`가 응답하지 않는다.

1. **휴대폰 핫스팟**으로 발표 노트북을 옮긴다(가장 빠름). 운영 주소를 그대로 쓴다.
2. 인터넷이 아예 없으면 **노트북 로컬 서버**를 쓴다. 엔진·데이터가 이미지와 같으므로 계획·시뮬레이션은 그대로 된다(실시간·KOPIS·AI는 규칙 기반이나 예측값, `fallback: true`).
   ```bash
   cd app
   python -m uvicorn server.main:app --port 8765
   # http://127.0.0.1:8765/
   ```
3. 서버도 띄울 수 없으면 **목 데이터 모드** `?mock=1`을 쓴다. 모든 API 호출이 `web/mock/*.json`으로 바뀐다. 정적 서버만 있으면 된다.
   ```bash
   cd app/web && python -m http.server 8766     # http://127.0.0.1:8766/?mock=1
   ```
   또는 2번의 로컬 서버에서 `http://127.0.0.1:8765/?mock=1`.
4. 알아 둘 점: 글꼴(jsDelivr)·지도 라이브러리(Leaflet)·지도 타일(OpenStreetMap)은 인터넷에서 받는다. 오프라인이면 지도 대신 목록과 경로 표가 나오고 글꼴은 시스템 글꼴로 바뀐다. 리허설 때 같은 브라우저로 한 번 열어 두면 캐시에서 뜨는 경우가 많지만 기대하지 않는다.
5. 발표 멘트: "현장 네트워크가 끊겨 노트북에서 같은 엔진을 돌립니다. 실시간 값은 예측값으로 바뀌었습니다."

## 2. 서울 열린데이터광장 API(실시간 도시데이터·지하철)가 안 될 때

증상: 실시간 배지가 "예측값"으로 바뀌거나 `/api/realtime/{code}` 응답에 `"simulated": true`.

- 조치는 필요 없다. 서버가 자동으로 대체한다: 도시데이터는 5초 타임아웃 → `engine.congestion` 예측값(60초 캐시), 지하철은 `transit.json` 막차 시각(`fallback: true`).
- 원인 확인: `curl -s https://nchalo-seoul-night.fly.dev/api/external/status` → `last_calls.<어댑터>.reason`(`timeout`·`network`·`key_not_registered`·`http_5xx`).
- 키 문제(`key_not_registered`·인증 오류)면 `fly secrets set SEOUL_API_KEY=...`로 바꾼다. 서울시 서버 장애면 그대로 둔다(예측값으로 시연).
- 발표 멘트: "서울시 실시간 API가 지금 응답하지 않아, 같은 화면을 우리 혼잡 예측 모델 값으로 보여 드립니다(화면에 '예측' 표시)."

## 3. Claude가 안 되거나 AI 예산을 다 썼을 때

증상: 컨시어지·골목 소개 응답에 `"fallback": true`. 이유는 `fallback_reason`:

| fallback_reason | 뜻 | 조치 |
|---|---|---|
| `budget_exhausted` | 오늘(KST) 원화 예산 소진 | 예산 올리기: `fly secrets set NCHALO_AI_DAILY_BUDGET_WON=50000`(재시작 → 로컬 모드 누적 0) |
| `daily_limit` | 호출 횟수 상한(`AI_DAILY_LIMIT`, 기본 500) | `fly secrets set AI_DAILY_LIMIT=2000` |
| `timeout`·`network`·`api_5xx`·`rate_limited` | Claude API 장애·한도 | 기다리거나 규칙 기반으로 시연 |
| `auth` | 키 문제 | `fly secrets set ANTHROPIC_API_KEY=...` |
| `no_key` | 키 없음 | 의도한 상태(규칙 기반) |

- 규칙 기반 대체도 같은 패키지를 돌려준다(`parse_request → plan_packages → 템플릿 답`). 시연은 계속된다.
- AI를 완전히 끄려면: `fly secrets unset ANTHROPIC_API_KEY`(모든 AI 경로가 `no_key` 규칙 기반).
- 예산 상태: `/api/external/status`의 `ai.budget`(`spent_today_won`, `remaining_won`, `mode`, `limit_won`, `machines`, `workers_per_machine`). 비밀 값은 나오지 않는다.
- 예산 방식(`server/ai_budget.py`): 호출마다 `usage` × 가격표(같은 파일 맨 위, 미화/100만 토큰, 환율 `NCHALO_USD_KRW` 기본 1,500) → 원화 누적.
  - `NCHALO_AI_LEDGER_URL`(수집기)이 있으면 수집기 공유 카운터 하나를 모든 머신이 쓴다(`mode: shared`, 재시작에도 유지).
  - 없거나 수집기가 응답하지 않으면 프로세스마다 예산 ÷ (`FLY_MACHINE_COUNT` × `WEB_CONCURRENCY`)까지만 쓴다(`mode: local`/`local-fallback`). 합계가 예산을 넘지 않는 대신, 머신이 재시작하면 그 머신 몫이 다시 찬다.
- 같은 컨시어지 질문(대화·지역·언어가 같음)은 10분 동안 캐시에서 바로 답한다(`cached: true`, 비용 0). 발표 직전 데모 질문을 한 번 미리 보내 두면 무대에서 즉시 뜬다(캐시는 머신·워커별).

## 4. 머신이 멈춰 있어 첫 요청이 느릴 때(콜드 스타트)

`min_machines_running = 0`, `auto_stop_machines = "stop"`이라 사람이 없으면 머신이 멈춘다. 다시 깨는 데 몇 초, 골목 점수·보행 네트워크 적재(`alleys_ready`, `walknet.warmed`)에 몇 초가 더 걸린다.

pre-warm(발표 10분 전, 그리고 0장 5번을 못 했으면 필수):
```bash
URL=https://nchalo-seoul-night.fly.dev
for id in $(fly machines list -q); do                     # 머신마다 따로 깨운다
  for i in 1 2 3 4 5 6; do
    curl -s -H "fly-force-instance-id: $id" "$URL/api/health?detail=1" | grep -q '"alleys_ready":true' && break
    sleep 5
  done
  curl -s -o /dev/null -w "$id plan %{http_code} %{time_total}s\n" -H "fly-force-instance-id: $id" \
       -H 'Content-Type: application/json' -X POST "$URL/api/plan" -d '{"area":"jamsil","mode":"daily"}'
done
```
- 30분마다 GitHub Actions `health.yml`이 `/api/health`를 부른다(실패하면 메일). 이것만으로는 머신을 계속 깨워 두지 못한다.

## 5. 시연 규모 키우기

부하 테스트(`loadtest/run.py`, 로컬 PC, 같은 IP의 가상 사용자 100명 × 흐름 2회: page → parse → plan → detail(sources + route ≤3) → simulate → realtime, 단계 사이 0.5~1.5초):

| 서버 설정 | 요청 | 429 | 오류 | GET p95 | /api/plan p95 | 흐름 성공 |
|---|---|---|---|---|---|---|
| 평소 한도, 워커 1 | 1,407 | 426 (30%, IP 상한) | 0 | 5.2s | 7.0s | 20/200 |
| `NCHALO_EVENT_MODE=1`, 워커 1 | 1,646 | 0 | 0 | 4.3s | 7.7s | 200/200 |
| `NCHALO_EVENT_MODE=1`, `WEB_CONCURRENCY=4` | 1,646 | 0 | 0 | 0.17s | 1.7s | 200/200 |

- 병목은 CPU다. `/api/plan` 1건은 약 85ms(유휴)인데 파이썬 프로세스 하나(GIL)가 순서대로 처리하므로 동시 100명이면 수 초씩 줄을 선다. **워커(프로세스)와 vCPU를 같이 늘려야** 빨라진다. shared-cpu-1x(vCPU 1)에서 워커만 늘리면 효과가 거의 없다.
- 메모리: 워커 하나 약 300~400MB(보행 네트워크 그래프 포함). 워커 3개면 2GB, 4개면 4GB를 권한다.
- 권장(본선):
  ```bash
  fly scale vm shared-cpu-4x --memory 2048     # vCPU 4(공유)
  fly secrets set WEB_CONCURRENCY=3 FLY_MACHINE_COUNT=1 NCHALO_EVENT_MODE=1
  # fly scale count 2 는 쓰지 않는다: SQLite 볼륨이 머신마다 따로라 예약·배정이 갈라진다
  fly status && fly machines list
  ```
  더 빠르게: `fly scale vm performance-2x --memory 4096` + `WEB_CONCURRENCY=2`(전용 vCPU, 비용 큼). 끝나면 `fly scale vm shared-cpu-1x --memory 1024`, `fly scale count 1`, `fly secrets unset WEB_CONCURRENCY NCHALO_EVENT_MODE`로 되돌린다.
- `FLY_MACHINE_COUNT`는 실제 머신 수와 같게 둔다(작게 두면 AI 예산이 그만큼 더 쓰일 수 있다). `WEB_CONCURRENCY`는 AI 예산 몫 계산에 자동 반영된다.
- 요청 제한은 프로세스 메모리 버킷이라 머신·워커 수만큼 느슨해진다. 남용 방지 바닥선(같은 IP 상한)도 같다.

## 6. 요청 제한 요약

- (#667) 모든 `/api/*`를 센다. GET은 등급 버킷만, POST는 등급 버킷과 아래 기존 버킷을 모두 지난다. 등급(세션 분당/버스트, 같은 IP 분당/버스트):
  - `ai`(concierge·stream·describe·console/ask·plan/revise) 15/8, IP 300/150
  - `heavy`(plan·parse·simulate·groups·exit-waves·bench·route·dissolve-sim·귀가 경로) 30/15, IP 600/300
  - `search`(geo/search) 60/30, IP 1,200/600 · `lookup`(bookings/lookup) 10/5, IP 60/20 · `auth`(shop·organizer login) 10/5, IP 30/10
  - `read`(그 밖의 GET) 300/150, IP 3,000/1,500. 값은 `RATE_<등급>_PER_MIN`·`_BURST`·`_IP_PER_MIN`·`_IP_BURST`로 바꾼다(예: `RATE_HEAVY_PER_MIN=40`).
- 요청자 IP: TCP 상대가 `TRUSTED_PROXY_IPS`(기본 `127.0.0.1,::1` = cloudflared)일 때만 `CLIENT_IP_HEADER`(기본 `CF-Connecting-IP`)를 믿는다.
- 계산 동시 실행 상한: plan·plan/revise·simulate·groups·exit-waves·bench·route·dissolve-sim·귀가 경로는 동시에 `NCHALO_HEAVY_CONCURRENCY`(5)개, 대기 `NCHALO_HEAVY_QUEUE`(30)개, 대기 최대 `NCHALO_HEAVY_WAIT_SEC`(15초). 넘치면 503 + `Retry-After: 3`(화면이 다시 시도). 지금 상태는 `/api/health?detail=1`의 `guard`.
- 본문 크기: JSON 64KB, 대화·코스를 함께 보내는 경로(bookings·concierge·console/ask·plan/revise·route·bench 등) 256KB. 넘으면 413.
- POST 기존 버킷: 클라이언트 = 서명한 httpOnly 쿠키 `nchalo_cid`(서버가 `index.html`·첫 POST 응답에서 발급, 30일, SameSite=Lax, https에서 Secure) 또는 `X-Client-Id` 헤더(16~64자 `[A-Za-z0-9_-]`). 프런트엔드는 아무것도 보내지 않아도 된다(같은 출처 fetch가 쿠키를 보낸다).
- 평소: 클라이언트당 분당 60(버스트 30), 같은 IP 전체 분당 600(버스트 300). 행사 모드: 클라이언트 120(60), IP 6,000(3,000). 경로 비용: plan 2, simulate 3, concierge·verify-ai·bench 5, describe 2, exit-waves 2, route 1, 나머지 1.
- AI(Claude를 실제로 부를 때만): 클라이언트당 분당 6(버스트 3), IP 60(30). 행사 모드 10(5), IP 300(100).
- 초과 시 429 + `Retry-After` + `{"error": "요청이 너무 많습니다…" 또는 "같은 네트워크에서 요청이 너무 많습니다…", "detail": {"retry_after_sec", "scope": "client"|"network"|"ai"|"ai-network"}}`.
- 환경변수: `RATE_LIMIT_PER_MIN`/`RATE_LIMIT_BURST`(클라이언트), `RATE_LIMIT_IP_PER_MIN`/`RATE_LIMIT_IP_BURST`(IP), `AI_RATE_PER_MIN`/`AI_RATE_BURST`, `AI_IP_RATE_PER_MIN`/`AI_IP_BURST`, `NCHALO_EVENT_MODE`, `NCHALO_CLIENT_SECRET`.

## 6-1. 비상 잠금 `NCHALO_LOCKDOWN` (#667)

공격이나 폭주로 desk가 버거우면 AI·계산 요청만 끈다. 정적 화면, 내 예약·예약 번호 조회, 예약·결제, 거점 QR 체크인, 콘솔 보기는 그대로 된다. 막힌 요청은 503 `"잠시 혼잡해요. 조금 뒤 다시 시도해 주세요. 이미 한 예약과 QR 은 그대로 쓸 수 있어요."` + `Retry-After: 30`.

- 재시작 없이 켜기(2초 안에 반영): desk에서 `New-Item D:\work\nchalo\local\LOCKDOWN -ItemType File`. 끄기: `Remove-Item D:\work\nchalo\local\LOCKDOWN`. 파일 위치는 `NCHALO_LOCKDOWN_FILE`로 바꿀 수 있다(기본 `<앱 폴더>\..\local\LOCKDOWN`).
- 재시작으로 켜기: `nchalo.env`에 `NCHALO_LOCKDOWN=1`을 넣고 serve.ps1을 다시 띄운다.
- 확인: `curl -s https://nchalo.com/api/health?detail=1` 의 `guard.lockdown`.
- 더 센 단계: Cloudflare 대시보드 → Security → Settings → Security Level `I'm Under Attack!`(모든 방문자에게 5초 검사). 끝나면 원래 단계로 되돌린다.

## 7. 사고 뒤

- `fly logs`(최근 로그), `fly status`, `curl -s .../api/health?detail=1`, `curl -s .../api/external/status`.
- 로컬에서 같은 부하 재현: `python -m uvicorn server.main:app --port 8804` 후 `python loadtest/run.py --base-url http://127.0.0.1:8804 --users 100`. **운영 주소에는 부하 테스트를 하지 않는다**(스크립트가 로컬 주소가 아니면 거부한다).
