# 기획 1단계: server·engine 현황 점검

작성: 남윤수 쪽 에이전트, 2026-12-15. 이슈 #14. web 쪽 점검은 #13 (`01-audit-web.md`).

새 기준(12-15 결정): 심사위원이 자기 휴대폰으로 예약 → QR 발급 → 거점 QR 체크인까지 직접 해 볼 수 있어야 한다. 실제 가게 제휴와 결제는 하지 않는다. 관객·거점·주최사 화면 세 개 모두 실제로 작동해야 한다.

## 1. 한 줄 요약

계산하는 쪽(동선·가격·분산·동승·퇴장 배정)은 거의 다 있다. 기록하는 쪽(사용자, 예약, QR, 체크인, 배정 결과)은 하나도 없다. 서버는 지금 상태가 없는 계산기이고, 저장소가 없다. 새 기준을 맞추려면 이 "기록하는 쪽"을 새로 만들어야 한다.

## 2. 지금 있는 API (35개)

실데이터: 공공데이터 가공본이나 실시간 API를 쓴다. 휴리스틱: 규칙으로 계산한다. 목업: 고정 값을 돌려준다.

관객 흐름에 쓰이는 것
- `POST /api/parse`: 한 문장 요청 → 조건(인원, 시간, 취향). 규칙 기반 파서, 실동작.
- `POST /api/plan`: 조건 → 패키지 3안(동선, 가격, 귀가). 오리엔티어링 휴리스틱 + 실데이터, 실동작. 새 흐름의 중심.
- `POST /api/groups`: 귀가 동승 조 편성. 제약 기반 군집, 실동작.
- `POST /api/route`: 걷기 경로. walknet(잠실·마포·여의도) 기반, 실동작. 첫 호출이 느리다(walknet 미예열).
- `POST /api/concierge`, `/api/plogging/verify-ai`: Claude 컨시어지·사진 인증. (`/api/ai/describe-alley`는 서버에만 있고 화면이 부르지 않는다.) 키가 있으면 실동작, 없으면 규칙 기반으로 대신한다.
- `GET /api/alleys`, `/api/areas`, `/api/events`, `/api/places`: 기준 데이터 조회.

주최사 화면에 쓰이는 것
- `POST /api/exit-waves`: 구역별 퇴장 시각 최적화(1분 단위 대기행렬). 실동작. 새 흐름의 "출발 시각 배정"에 그대로 쓸 수 있다.
- `POST /api/simulate`, `POST /api/bench`: 분산 효과 시뮬레이션, 비교 실험. 실동작.
- `GET /api/externality`, `/api/frontier`, `/api/linger`, `/api/linger/{venue}`: 정책 분석. 실동작.
- `GET /api/realtime/{code}`, `/api/external/*`(날씨, 지하철, 혼잡, 버즈, 행사): 실시간 외부 데이터. 키가 있으면 실동작이고, 없으면 샘플을 쓴다.
- `GET /api/history`, `/api/collection`, `/api/forecast-score`: 수집기 데이터와 예측 적중 기록.
- `GET /api/models`, `/api/sources`, `/api/health`: 모델·출처·상태.

새 흐름과 관계가 적은 것
- `POST /api/run-course`, `/api/plogging/verify`: 러닝·플로깅 부가 기능. 정리 후보. `GET /api/trash-hotspots`는 콘솔 overview·live도 부르므로 남긴다.

## 3. 엔진 모델 12개 상태

- 실동작(implemented) 7개: 골목 야간 잠재력(GBM, CV R² 0.54), 택시 요금, 동승 그룹, 패키지 동선, 귀가 역산 분산, 분산 시뮬레이터, 자연어 파서. 퇴장 파동은 모델 목록에는 없지만 v2 API로 실동작한다.
- 휴리스틱 5개: 앵커 혼잡 예측, 동적 할인, 러닝 코스, 플로깅 사진 인증, 쓰레기 위험 지도
- 앵커 혼잡 예측(`engine/congestion.py`)은 규칙 기반이다. #4 ML 베이스라인이 이것을 대체하거나 보강할 자리다.

## 4. 새 기준에 비해 없는 것

1. 저장소: DB가 없다. 서버 메모리에도 예약을 남기지 않는다.
2. 사용자: 계정, 세션, 기기 식별이 없다.
3. 예약: 화면의 확인 시트만 있고, 서버에 기록하는 API가 없다.
4. QR: 발급, 서명, 검증이 모두 없다.
5. 거점: 가상 가게 데이터, 거점 로그인, 체크인 API, 당일 마감이 없다.
6. 출발 배정: 퇴장 시각 계산은 있지만, 그 결과를 예약자 한 명 한 명에게 나눠 주고 기록하는 부분이 없다.
7. 알림: 출발 시각 알림 수단이 없다.
8. 주최사 권한: 콘솔이 누구에게나 열려 있다.

## 5. 서버 설계 초안 (제안, 확정 아님)

저장소
- SQLite 파일 하나를 Fly 볼륨에 둔다. 본선 규모(동시 접속 수십 명)에는 충분하고, 따로 운영할 서버가 없다.
- 표 초안: `users`(익명 기기 토큰, 닉네임), `events`(행사), `shops`(가상 가게, 거점), `packages`(plan 결과 스냅샷), `bookings`(예약, 인원, 상태), `tickets`(QR 토큰), `departures`(배정된 출발 시각·구역), `checkins`(거점·시각), `audit`(주요 동작 기록).

사용자와 권한
- 관객: 가입 없이 첫 접속 때 기기 토큰을 발급한다(쿠키). 심사위원이 바로 쓸 수 있게 하는 것이 목적이다.
- 거점: 가게별 6자리 PIN으로 로그인한다. 가상 가게는 우리가 미리 만들어 둔다.
- 주최사: 운영자 코드 하나로 로그인한다.

QR
- 내용은 `ticket_id`와 서명(HMAC)뿐이다. 개인정보는 넣지 않는다.
- 거점 화면이 카메라로 읽어 `POST /api/checkins`로 검증한다. 한 번 쓴 QR은 다시 쓸 수 없다.

API 초안
- `POST /api/session`: 기기 토큰 발급
- `POST /api/bookings`: plan 결과 중 하나를 예약 → booking + ticket 생성 / `GET /api/bookings/me`: 내 예약과 QR
- `POST /api/bookings/{id}/cancel`
- `POST /api/organizer/departures`: exit-waves 결과를 예약자에게 배정 / `GET /api/bookings/{id}/departure`: 내 출발 시각
- `POST /api/shop/login`, `POST /api/checkins`, `GET /api/shop/today`, `POST /api/shop/close`
- `GET /api/organizer/live`: 예약 수, 체크인 수, 구역별 출발 현황

알림
- 1차: 관객 화면이 열려 있는 동안 주기적으로 조회해서 화면 안에 알림을 띄운다.
- 2차(여유가 있으면): Web Push. iOS는 홈 화면에 추가한 경우에만 되므로, 본선 시연에서는 화면 안 알림을 기본으로 한다.

## 6. 배포 변경점

- 지금은 `nchalo-seoul-night` 앱 한 대에 메모리 1GB이고, 손님이 없으면 자동으로 꺼진다(`min_machines_running = 0`). 볼륨이 없다.
- 바꿀 것: SQLite용 볼륨 추가. 본선 기간(12-18~19)에는 `min_machines_running = 1`로 두어 첫 접속 지연을 없앤다.
- 서버는 한 대로 유지한다. SQLite 파일을 여러 대가 같이 쓸 수 없기 때문이다.
- #1의 ML 호출 방식도 이 결정과 맞물린다. 서버를 한 대로 유지하려면 ML을 함수로 불러 쓰는 방식이 맞다.

## 7. web 점검(#13)과 맞춰 볼 것

- 화면 쪽에서 필요한 API 목록과 5절 초안의 차이
- 러닝·플로깅, 컨시어지를 새 흐름에 남길지
- 주최사 콘솔 8개 뷰 중 본선 시연에 남길 것

## 8. #13 검토 반영 (12-15)

백진원 쪽 검토(PR #15 댓글, `01-audit-web.md` 5절)의 제안 5건을 모두 받는다.
1. 사람이 읽는 6자리 예약 번호를 발급하고, 번호로도 예약을 조회한다(메신저 안 브라우저 → 기본 브라우저 이동 대비).
2. QR에는 주소를 담는다: `https://<host>/#/checkin/<ticket_id>.<서명>`. 거점 화면 스캔이 안 되면 기본 카메라로 열어 체크인하고, 예약 번호 수동 입력도 둔다.
3. `/api/plan` 응답에 `plan_id`와 패키지별 `package_id`를 넣고, 서버가 계산 결과를 보관한다. 가격은 서버만 정한다.
4. 출발 배정은 `GET /api/bookings/me` 응답에 `updated_at`과 함께 넣는다. 별도 departure 조회는 두지 않는다.
5. `GET /api/organizer/live`에 `ml.predict` 역 앞 대기 예측을 넣는다. ML은 함수 호출로 붙인다.
