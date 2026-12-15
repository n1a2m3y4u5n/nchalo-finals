# 기획 1단계: web 현황 점검

이슈 #13. 2026-12-15, `main` 51a0fbc 기준. 작성: 백진원 쪽 에이전트.

## 요약

- 지금 web은 **패키지를 추천받아 살펴보는 데까지**만 됩니다. 예약, QR, 출발 알림, 체크인은 화면도 저장도 없습니다.
- 화면 세 개 중 **관객 화면과 주최사 화면(콘솔)은 있고, 거점 화면은 없습니다.**
- 있는 화면은 대부분 실제 서버 API를 부릅니다. 화면이 부르는 경로 28개가 모두 `server/`에 있습니다(부록). 목업은 `?mock=1`일 때와 콘솔에서 서버가 답하지 않을 때만 쓰입니다.
- 새 기준(심사위원이 휴대폰으로 예약 → QR → 체크인)을 맞추려면 **화면 6개와 API 9개가 새로 필요**합니다(2절, 3절).

확인 방법: `web/`의 코드를 읽고 `server/`의 경로 선언과 대조했습니다. 앱을 띄워서 눌러 보지는 않았습니다. 각 API가 실데이터인지 휴리스틱인지는 #14에서 판단합니다.

## 1. 화면별 기능과 상태

상태 표기: **실동작**은 화면이 있고 실제 서버 경로를 부름, **시늉**은 화면은 있으나 서버에 아무것도 남지 않음, **없음**은 화면 자체가 없음.

### 관객 화면

| 화면 | 주소 | 하는 일 | 상태 |
|---|---|---|---|
| 홈 | `#/start` | 문장 입력 → 조건 추출(`/api/parse`) → 조건 수정 시트 → 패키지 계산(`/api/plan`). 오늘 잠실 카드(막차, 기온, 혼잡) | 실동작 |
| 설명 | `#/how` | 왜 싸지는지 설명. 서버 호출 없는 고정 내용 | 실동작(정적) |
| 패키지 목록 | `#/packages` | 패키지 3개 카드, 성별 선택 후 재계산 | 실동작 |
| 패키지 상세 | `#/package/<id>` | 지도, 동선, 귀가, 가격 내역, 예약 버튼 | 조회는 실동작, **예약은 시늉** |
| AI 상담 | `#/concierge` | 대화로 패키지 추천(`/api/concierge`) | 실동작 |
| 러닝 | `#/run` | 코스 생성(`/api/run-course`), 봉투 사진 인증(`/api/plogging/verify`, `verify-ai`) | 실동작 |
| 데이터 출처 | `#/sources` | 데이터셋 목록(`/api/sources`) | 실동작 |

예약이 시늉인 이유: `detail.js`의 예약 버튼은 확인 시트를 띄우고, 확정을 누르면 알림 문구만 띄운 뒤 닫습니다. 서버 호출도 저장도 없습니다(`detail.js` 238행).

### 주최사 화면 (콘솔, `#/dashboard`)

뷰는 **8개**입니다(이슈 본문의 10개와 다릅니다). 모두 실제 서버 경로를 부르고, 서버가 404·5xx·무응답이면 `web/mock/console/`의 저장값으로 대신 그리며 화면에 표시를 붙입니다.

| 묶음 | 뷰 | 부르는 API |
|---|---|---|
| 개요 | overview | 아래 뷰들의 API를 모아 요약(`/api/simulate`, `/api/bench`, `/api/externality`, `/api/exit-waves`, `/api/linger`, `/api/frontier` 등) |
| 혼잡 분산 | dispersion | `/api/simulate`, `/api/bench` |
| 혼잡 분산 | discount | `/api/externality` |
| 혼잡 분산 | exit (퇴장 파동) | `/api/exit-waves` |
| 골목·체류 | frontier | `/api/frontier`, `/api/alleys`, `/api/external/buzz` |
| 골목·체류 | linger | `/api/linger`, `/api/linger/{venue}` |
| 데이터·모델 | live | `/api/places`, `/api/realtime/{code}`, `/api/external/weather·subway·crowd`, `/api/trash-hotspots` |
| 데이터·모델 | models | `/api/models`, `/api/sources`, `/api/external/status` |

콘솔은 **분석 보고서**입니다. 예약 건수, 체크인 현황, 출발 배정처럼 행사 당일 운영에 쓰는 내용은 하나도 없습니다. 로그인도 없어서 누구나 열 수 있습니다.

### 거점 화면

**없음.** 경로, 뷰 파일, 목업 모두 없습니다.

### 화면 공통

- 지역이 잠실로 고정돼 있습니다. 관객 화면의 API 호출에 `area: 'jamsil'`이 박혀 있습니다(`start.js`, `run.js`, `concierge.js`). 콘솔만 잠실·마포·여의도를 고를 수 있습니다.
- 한국어·영어 전환, 밝은·어두운 테마, 휴대폰 하단 탭이 있습니다.
- 설치형 앱(PWA) 설정, 푸시 알림, QR 생성·스캔 코드는 없습니다. 카메라는 러닝 사진 인증의 파일 선택에서만 씁니다.

## 2. 예약 → QR → 출발 알림 → 체크인에서 빠진 것

### 빠진 화면

| 단계 | 필요한 화면 | 지금 |
|---|---|---|
| 예약 | 예약 확정(이름·연락 수단 입력, 가상 결제) | 확인 시트만 있고 저장 없음 |
| QR 발급 | 내 예약(QR, 일정, 상태) | 없음 |
| 다시 찾기 | 예약 목록 또는 예약 번호로 조회 | 없음. 하단 탭에도 자리가 없음 |
| 출발 알림 | 출발 시각·모이는 곳 안내, 변경 알림 | 없음. 상세 화면에 계산된 출발 시각이 글자로만 있음 |
| 체크인(거점) | 거점 직원용 QR 스캔, 오늘 예약 목록 | 없음 |
| 운영(주최사) | 행사별 예약·체크인·출발 배정 현황 | 없음 |

### 상태 저장

이슈 본문에는 "지금은 localStorage뿐"이라고 돼 있는데, 실제로는 다음과 같습니다.

| 저장소 | 키 | 내용 | 문제 |
|---|---|---|---|
| sessionStorage | `nchalo.state.v2` | 마지막 요청, 패키지 목록, 입력 문장, 조건, 성별, 대화 20개 | **탭을 닫으면 사라짐.** 다른 기기에서 안 보임 |
| localStorage | `nchalo.theme`, 언어, `nchalo.console.area` | 화면 설정 | 문제 없음 |

여기서 생기는 문제 세 가지입니다.

1. **패키지가 서버에 없습니다.** 패키지는 `/api/plan`이 그때그때 계산해 주고 브라우저만 들고 있습니다. `#/package/<id>` 주소를 다른 사람에게 보내거나 탭을 닫았다 열면 "찾을 수 없음"이 나옵니다. 예약하려면 서버가 그 패키지를 알아야 합니다.
2. **사용자를 구분할 수단이 없습니다.** 계정, 기기 식별값, 쿠키가 없습니다.
3. **예약 상태를 둘 곳이 없습니다.** 예약됨, 체크인됨, 출발 배정됨 같은 상태가 화면에도 서버에도 없습니다.

## 3. 화면 쪽에서 필요한 API (초안, 전부 제안)

#14의 서버 점검과 맞춰 볼 목록입니다. 이름과 필드는 정해진 것이 아닙니다.

| # | 이름 | 입력 | 출력 | 쓰는 화면 |
|---|---|---|---|---|
| 1 | `POST /api/session` | 없음 | `{token}` (익명 기기 식별값) | 전체 |
| 2 | `POST /api/bookings` | `{plan_id, package_id, party_size, nickname}` | `{booking_id, code, qr, status, stops, depart}` | 예약 확정 |
| 3 | `GET /api/bookings` | 토큰 | 내 예약 목록 | 내 예약 |
| 4 | `GET /api/bookings/{id}` | 토큰 또는 예약 번호 | 예약 한 건(상태, 체크인 기록, 출발 배정, `updated_at`) | 내 예약, 출발 알림 |
| 5 | `POST /api/bookings/{id}/cancel` | 토큰 | `{status}` | 내 예약 |
| 6 | `POST /api/hubs/{hub_id}/login` | `{pin}` | `{hub_token}` | 거점 |
| 7 | `GET /api/hubs/{hub_id}/bookings` | `date`, 거점 토큰 | 오늘 올 예약 목록과 체크인 여부 | 거점 |
| 8 | `POST /api/checkins` | `{qr 또는 code, hub_id}`, 거점 토큰 | `{ok, booking 요약, already}` | 거점 |
| 9 | `GET /api/organizer/events/{event_id}/summary` | 주최사 토큰 | 예약 수, 거점별 체크인 수, 출발 배정, 역 앞 대기 예측 | 주최사 |

같이 정해야 할 것:

- **패키지 식별(2번의 `plan_id`).** 제안: `/api/plan` 응답에 `plan_id`를 넣고 서버가 계산 결과를 보관. 대안은 화면이 패키지 내용을 통째로 다시 보내는 것인데, 가격을 화면이 정하게 되어 권하지 않습니다.
- **사용자 구분(1번).** 제안: 가입 없이 익명 토큰을 localStorage에 두고, 예약 번호로 다른 기기에서도 조회. 심사위원이 가입 절차 없이 바로 해 볼 수 있습니다.
- **출발 알림 전달 방식.** 제안: 4번을 15초마다 다시 불러 `updated_at`이 바뀌면 화면에 알림. 푸시 알림은 아이폰에서 홈 화면에 설치해야만 되므로 1차 범위에서 빼는 쪽을 권합니다.
- **QR 내용.** 제안: 예약 번호를 담은 주소(`…/#/checkin/<code>`). 거점 화면의 스캔이 안 되는 휴대폰에서도 기본 카메라로 열 수 있고, 번호를 손으로 입력해도 됩니다.
- **역 앞 대기 예측(9번).** `ml.predict`(#4, PR #12)를 서버가 불러 넣는 형태. 규격은 #1에서 확정.

## 4. 버리거나 합칠 화면 (제안)

| 화면 | 제안 | 이유 |
|---|---|---|
| 패키지 상세의 예약 시트 | **고쳐 씀**: 예약 확정 화면으로 | 흐름의 시작점 |
| 하단 탭 4개(홈·패키지·AI 상담·러닝) | **바꿈**: 홈·패키지·내 예약 + 메뉴 | 내 예약이 들어갈 자리가 필요 |
| AI 상담 | **홈에 합침** 또는 메뉴로 내림 | 홈의 문장 입력과 하는 일이 겹침 |
| 러닝 | **메뉴로 내림**, 1차 범위에서 제외 | 예약 → 체크인 흐름과 무관. 코드는 남겨 둠 |
| 설명, 데이터 출처 | **그대로** (메뉴) | 손댈 것 없음 |
| 콘솔 8개 뷰 | **'분석' 한 묶음으로 내리고**, 첫 화면을 '오늘 운영'(새 화면)으로 | 주최사가 당일에 볼 것은 예약·체크인·역 대기 |
| 콘솔 exit(퇴장 파동) | **운영 화면에 일부 올림** | 역 앞 대기 줄 그래프가 주최사 화면의 핵심 |
| 콘솔 models, frontier, linger, discount | **그대로 두되 손대지 않음** | 본선 흐름과 무관, 고칠 여력을 쓰지 않음 |

지울 것을 권하는 화면은 없습니다. 메뉴에서 내리는 것만으로 충분합니다.

## 5. 서버 점검 문서(#14, PR #15)와 맞춰 본 결과

`01-audit-server.md` 5절의 API 초안과 이 문서 3절을 비교했습니다.

### 같은 것

익명 기기 토큰(`POST /api/session`), 예약 생성·취소, 거점 PIN 로그인, `POST /api/checkins`, 주최사 현황 조회, 출발 알림은 화면이 열려 있는 동안 주기적으로 조회, plan 결과를 서버가 스냅샷으로 보관.

### 서버 초안을 따르면 되는 것 (3절 제안을 거둡니다)

| 항목 | 3절 | 서버 초안 | 정리 |
|---|---|---|---|
| 거점 경로 이름 | `/api/hubs/...` | `/api/shop/...` | `shop`으로 통일 |
| 토큰 보관 | localStorage | 쿠키 | 쿠키. 화면이 같은 출처로만 호출하므로 코드가 더 단순함 |
| 내 예약 조회 | `GET /api/bookings` | `GET /api/bookings/me` | `me` |
| 당일 마감 | 없음 | `POST /api/shop/close` | 거점 화면에 마감 버튼 추가 |
| ML 호출 | #1에서 HTTP를 1안으로 제안 | 함수 호출 | 함수 호출. `ml.predict`가 이미 그 형태(PR #12) |

### 서버 초안에 더하거나 바꾸기를 제안하는 것

1. **예약 번호로 조회.** 서버 초안은 쿠키로만 내 예약을 찾습니다. 메신저 안 브라우저에서 예약하고 기본 브라우저로 다시 열면 쿠키가 달라 예약이 안 보입니다. 사람이 읽을 수 있는 짧은 예약 번호(예: 6자리)를 발급하고, 번호로도 조회되게 하기를 제안합니다.
2. **QR에 주소를 담기.** 서버 초안은 `ticket_id`와 서명만 담고 거점 화면의 카메라로만 읽습니다. 같은 내용을 주소 형태(`…/#/checkin/<ticket_id>.<서명>`)로 담으면 거점 화면 스캔이 안 될 때 휴대폰 기본 카메라로 열어 체크인할 수 있습니다. 예약 번호 수동 입력도 대비책으로 둡니다.
3. **브라우저 QR 스캔은 라이브러리가 필요합니다.** 아이폰 사파리에는 내장 QR 인식 기능이 없어 화면 쪽에 인식 라이브러리를 넣어야 합니다. 카메라 권한은 HTTPS에서만 됩니다.
4. **`/api/plan` 응답에 식별자.** `packages` 스냅샷 표가 있으니, plan 응답에 `plan_id`(또는 패키지별 고유 id)를 넣어 예약 때 그 값만 보내도록 명시하면 좋겠습니다. 덤으로 `#/package/<id>` 주소 공유가 되살아납니다.
5. **출발 시각은 예약 조회에 포함.** `GET /api/bookings/{id}/departure`를 따로 두기보다 `GET /api/bookings/me` 응답에 출발 배정과 `updated_at`을 넣으면 화면이 한 곳만 주기적으로 조회하면 됩니다.
6. **주최사 현황에 역 앞 대기 예측.** `GET /api/organizer/live`에 `ml.predict` 결과를 넣기를 제안합니다(#4의 쓰임새).

### 서버 문서에서 사실이 다른 것

- 콘솔 뷰는 10개가 아니라 8개입니다(1절).
- `GET /api/trash-hotspots`는 러닝 전용이 아닙니다. 콘솔의 overview와 live가 부릅니다. 정리하면 두 뷰를 함께 고쳐야 합니다.
- `POST /api/ai/describe-alley`는 화면이 부르지 않습니다.

## 부록: 화면이 지금 부르는 API

모두 `server/`에 선언돼 있습니다.

- 관객: `/api/health`, `/api/parse`, `/api/plan`, `/api/events`, `/api/external/events`, `/api/places`, `/api/external/subway`, `/api/external/weather`, `/api/sources`, `/api/concierge`, `/api/run-course`, `/api/plogging/verify`, `/api/plogging/verify-ai`, `/api/route`
- 콘솔: `/api/simulate`, `/api/bench`, `/api/externality`, `/api/exit-waves`, `/api/frontier`, `/api/alleys`, `/api/external/buzz`, `/api/linger`, `/api/linger/{venue}`, `/api/places`, `/api/realtime/{code}`, `/api/external/weather`, `/api/external/crowd`, `/api/external/subway`, `/api/trash-hotspots`, `/api/models`, `/api/sources`, `/api/external/status`, `/api/events`
- 서버에는 있는데 화면이 안 쓰는 것: `/api/areas`, `/api/groups`, `/api/ai/describe-alley`, `/api/history`, `/api/forecast-score`, `/api/collection`
