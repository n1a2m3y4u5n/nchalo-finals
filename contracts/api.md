# N차로 본선 API 규격 v1

이슈 #23. 범위는 `docs/plan/02-scenario-scope.md` 7절의 "반드시"다. 기존 API(`/api/parse`, `/api/plan`, `/api/exit-waves` 등)는 그대로 두고, 아래를 더한다. 바꾸려면 `contract` 이슈부터 연다.

## 0. 공통

- 모든 요청과 응답은 JSON이고 UTF-8이다. 시각은 KST 오프셋을 붙인 ISO 8601이다(`2026-12-18T21:52:00+09:00`).
- 오류 응답은 기존 서버 형식을 따른다: HTTP 4xx/5xx + `{"error": "<사람이 읽는 한국어>", "detail": {"code": "<영문 코드>", …}}`. 화면은 `detail.code`로 분기하고 `error`를 그대로 보여 준다. 입력 검증 실패(422)는 `detail`이 필드 목록이다.
- 주요 오류 코드: `no_session`(401), `forbidden`(403), `not_found`(404), `plan_expired`(410), `already_checked_in`(409, `detail.at`에 처음 체크인 시각), `closed`(409), `wrong_shop`(409), `invalid_qr`(400), `cancelled`·`completed`·`pending_payment`(409, 체크인할 수 없는 상태), `not_cancellable`(409), `exit_plan_failed`(503), `sold_out`·`idempotency_conflict`(409, 예약), `not_visited`(409, 후기), `model_unavailable`(503, 취향 시연)
- 인증은 세 종류이고 모두 HttpOnly 쿠키다. 화면은 같은 출처로만 부르므로 따로 헤더를 붙이지 않는다.
  - 관객: `nc_sid` (익명 세션). `POST /api/session`이 준다.
  - 거점: `nc_shop` (가게 하나에 묶임). `POST /api/shop/login`이 준다.
  - 주최사: `nc_org`. `POST /api/organizer/login`이 준다.
- 예약 번호(`code`)는 6자리 대문자·숫자이고 헷갈리는 글자(0, O, 1, I)는 쓰지 않는다. 예: `K7P3XM`.

## 1. 관객

### `POST /api/session`
쿠키가 있으면 그대로, 없으면 새로 발급한다. 화면은 첫 로드 때 한 번 부른다.
- 요청: `{}` 또는 `{"nickname": "윤수"}`
- 응답: `{"session_id": "s_…", "nickname": "윤수" | null, "created_at": "…"}`

### `POST /api/plan` (기존, 응답에 필드 추가)
- 응답에 `plan_id`가 추가되고, 각 패키지의 `id`가 `package_id`로 쓰인다. 서버는 이 결과를 2시간 보관한다.
- 응답: `{"plan_id": "p_…", "request": {…}, "packages": [{"id": "pkg-…", …기존 필드}], "preference": {…} | null}`
- `packages[].ride_home`(귀가지를 보냈을 때)에 선택 필드 세 개가 더해진다(#170). 귀가지가 없거나 `ml.ride_match`를 못 불러오면 세 필드 모두 생략한다.
  - `p_match`: 0~1. 같은 밤 모의 구매자 풀에서 내 일행이 동승 조로 묶일 확률. 모의 구매자 기준 값이며 실측 성사율이 아니다(해외 실증 9.8~20.8%).
  - `p_low`: 0~1. 보정 하한(`p_match` 이하).
  - `p_basis`: 항상 `"simulation"`.
  - 화면은 `p_match`가 있을 때만 "동승 성사 가능성 약 N% (모의)"로 보여 주고, 성사되지 않으면 막차·택시 안내로 간다고 밝힌다. 없으면 기존 문구를 유지한다. `/api/packages`와 Booking의 `package.ride_home`에도 같은 필드가 실린다.
- `packages[].stops[].real_place`(#211, 선택 필드, 골목 정류장에만): 참고용 실제 가게 정보. 예약·거점 이름은 계속 가상(`…호(가상)`)이고 이 필드만 실제 상호를 담는다. `{"name", "category", "phone", "address", "place_url", "opened_year", "source": "kakao" | "license", "affiliated": false}`.
  - `source="kakao"`: 서버에 `KAKAO_REST_API_KEY`가 있고 카카오 로컬 검색에서 이름이 비슷하고(유사도 0.6 이상) 150m 안인 결과를 찾았을 때. `phone`·`address`·`place_url`이 채워질 수 있다.
  - `source="license"`: 키가 없거나 실패·시간 초과·일치 없음. 서울시 인허가(OA-16094)의 상호·업종·개업 연도만 있고 `phone`·`address`·`place_url`은 `null`이다. 화면은 "밤 영업 여부 확인 필요"를 보여 준다.
  - `/api/plan`, `/api/concierge`, `GET /api/plans/{plan_id}` 응답에만 실린다. 예약·티켓·QR·가게 콘솔·주최사 응답과 보관된 plan에는 없다. 필드가 없으면 화면은 아무것도 그리지 않는다. 결과는 서버 메모리에 6시간만 둔다.
- `preference`(#127, 추가 필드): 취향 모델(`ml.prefer`)이 순서를 바꿨는지. 모델이 없으면 `null`, 실패하면 `applied: false`이고 엔진 원래 순서 그대로다.
  `{"model_version": "pref-0.2", "applied": true, "explore_slot": 2 | null, "order_changed": true, "request_id": "p_…"}` 또는 `{"model_version", "applied": false, "explore_slot": null, "reason": "…"}`

### `GET /api/geo/search?q=…` (#375)

- 전국 장소·주소 검색(카카오 키워드, 없으면 주소). 응답 `{"q", "items": [{"name", "addr", "lat", "lng"}]}`(최대 8건). 키가 없거나 실패하면 `items: []`.

### `POST /api/concierge` (기존, 응답에 필드 추가)
패키지를 돌려줄 때 `plan_id`가 함께 온다. 예약은 `/api/plan`과 같은 방식으로 한다.

여행 중 도움(#276, 선택 요청 필드): `{"booking_id": "b_…", "position": {"lat","lng"}}`. `booking_id`는 이 세션의 예약만 쓸 수 있다(남의 예약·없는 예약은 404, 세션 없음은 401). 있으면 일정 설명(`get_my_itinerary`)·남은 일정 제안(`replan_remaining`)·이동 수단 비교(`compare_modes`) 도구가 켜지고 계획(`plan_packages`)과 조건 질문은 꺼진다. `position`을 생략하면 마지막 체크인 거점, 그것도 없으면 출발지 좌표를 쓴다. 이 답은 캐시하지 않는다. 응답 `cards`에 두 종류가 더 생긴다. 서버는 예약을 바꾸지 않는다(참고용 제안).

규칙만 계산(확인 15, 선택 요청 필드): `{"rule_only": true}`. Claude 를 부르지 않고 규칙 경로로만 답한다(`fallback: true`, `fallback_reason: "rule_only"`, 도구 `ms`는 0). 화면은 AI 답이 25초 안에 오지 않을 때 같은 말을 이것으로 다시 보낸다. 여행 중 규칙 답은 "다시 짜"·"줄여" 같은 말이면 `replan_remaining`으로 남은 일정 안을 낸다.
- `{"type":"replan","advisory":true,"options":[{"label","changes":[{"from","to"}],"stops":[{name,kind,lat,lng,time}],"arrive_home","last_train_margin_min","approx","last_train"?,"station"?,"leave_by"?,"buffer_ok"?,"home_mode"?,"home_fare_won"?}],"current":{arrive_home,last_train_margin_min,last_train,station},"notes":[…]}` 안은 최대 2개이고 모두 막차를 탈 수 있는 안이다. `changes[].from`이 `null`이면 추가. `last_train_margin_min`은 역 도착 뒤 막차까지 남는 분(택시 귀가면 `null`).
- `{"type":"modes","to","items":[{"mode":"walk|bike|subway|bus|taxi","minutes","approx","fare_won"?,"arrive"?,"last_train_margin_min"?,"last_train"?,"last_train_ok"?,"note"?}]}` 빠른 순. ODsay·카카오 길찾기가 되면 `approx:false`, 아니면 거리 근사. 따릉이는 대여소 위치만 알아 항상 근사.

### `POST /api/concierge/stream` (새, #378)
`/api/concierge`와 같은 요청을 받아 같은 답을 `text/event-stream`으로 준다. 답보다 먼저 AI가 하는 일을 한 줄씩 보낸다. 헤더 `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`. 각 사건은 `data: {json}` 한 줄이고, 10초마다 `: ping` 주석이 온다.
- `{"type":"tool_start","id":"s1","name","label"}` 도구(또는 모델 차례 `model`·`model_more`)를 시작. `label`은 한국어 문장("막차 시간을 확인하는 중").
- `{"type":"tool_done","id","name","label","ok","summary"}` 끝남. `summary`는 짧은 결과("후보 3개", "막차 23:48") 또는 `""`. 실패면 `ok:false`.
- `{"type":"thinking","text"}` 모델 생각 요약의 짧은 한국어 발췌(120자 이하). 한국어 요약이 없으면 오지 않는다.
- `{"type":"answer","data":{…}}` 마지막. `data`는 `/api/concierge` 응답 본문과 같다.
- `{"type":"error","status","error","detail","retry_after"}` 429 등. `booking_id` 권한 오류(401·404)는 스트림 전에 일반 HTTP 오류로 온다.
규칙 경로(키 없음·`rule_only`)도 `parse_request`·`plan_packages` 단계를 보낸다. 화면은 스트림을 못 쓰면(404·연결 끊김) 같은 요청을 `/api/concierge`로 다시 보낸다.

### `GET /api/plans/{plan_id}`
보관한 plan 다시 받기(패키지 상세 주소 공유, 새로고침 대비).
- 응답: `{"plan_id", "request", "packages", "expires_at"}`
- 오류: `not_found`, `plan_expired`

### `POST /api/bookings`
plan 결과 중 패키지 하나를 예약한다. 가격은 서버가 보관한 plan에서 다시 계산한다(화면이 보낸 가격은 받지 않는다). 예약은 `pending_payment` 상태로 만들어진다.
- 요청: `{"plan_id": "p_…", "package_id": "pkg-…", "party_size": 2, "nickname": "윤수"}` (party_size 1~8, nickname 1~20자)
- 응답(201): `Booking` (아래 5절)
- 요청 헤더 `Idempotency-Key`(선택, 1~80자, #98·#114): 같은 세션·같은 키·같은 본문이면 새로 만들지 않고 기존 예약을 **200**으로 돌려준다(처음 만들 때는 201). 화면은 예약 버튼을 누를 때마다 키 하나를 만들고 재시도에는 같은 키를 쓴다.
- 오류: `plan_expired`, `not_found`, `validation`(422, 키 길이 포함), `idempotency_conflict`(409, 같은 키에 다른 본문), `sold_out`(409, `detail: {shop_id, remaining}`, 정원 초과), `closed`(409, 거점 마감)
- 응답 본문 스키마는 바뀌지 않는다.

### `POST /api/plans/{plan_id}/none`
취향 모델용 "다 별로". **사용자가 버튼을 직접 눌렀을 때만** 보낸다(앱을 닫거나 그냥 나가는 것은 보내지 않는다).
- 응답: `{"recorded": true | false, "request_id": "p_…"}`
- 오류: `no_session`, `not_found`(취향을 반영한 목록이 아니거나 다른 일행의 plan)

### `POST /api/reviews`
다녀온 거점의 좋았어요/별로예요. 체크인한 거점마다 한 번.
- 요청: `{"booking_id": "b_…", "stop_index": 0, "liked": true}` (`liked`는 JSON bool)
- 응답: `{"recorded": true | false, "reason": null | "already_reviewed" | "model_unavailable" | "model_error"}`
- 오류: `no_session`, `not_found`, `not_visited`(409, 체크인하지 않은 거점)

### `GET /api/preference/explain?plan_id=…`
현재 일행이 배운 취향과, 가장 최근(또는 `plan_id`) 목록의 엔진 순서 → 취향 반영 순서. 화면의 "왜 이 순서인가" 패널용.
- 응답: `{"enabled", "model_version", "party": {label, virtual, n_choices, n_reviews, prefs}, "top_features": [{feature, label, weight, direction}], "baseline_order": […], "shown_order": [{id, title, kinds, rank, score, moved}], "changed", "explore_slot", "request_id", "note", "reason"?}`

### 취향 모델 규칙 (#110, #107 검토)
- 선택(choice)은 결제 확정 때 plan_id당 **한 번** 자동 반영된다(같은 request_id 중복 반영 없음, 취소 뒤 재결제도 한 번).
- `chosen: null`(고르지 않음)은 위 `none`을 눌렀을 때만이다.
- 취향 상태는 **일행(세션) 단위**이며 구성원 개인 프로필로 복사하지 않는다.
- 거점 키는 패키지 stop의 `ref`다. 노출 기록에는 탐색 자리의 `propensity`(uniform일 때 1/m)를 남긴다.
- `ml.prefer` 입출력: `op` = `new_user | rank | choice | review`, 예외 없이 `{"error": {code, message}}`. `user`·`items_state`는 서버가 그대로 저장했다 돌려주는 불투명 JSON이다(`user.mu`만 explain이 읽는다).

### `POST /api/bookings/{booking_id}/pay`
가상 결제. 카드 정보는 받지 않는다. 성공하면 상태가 `confirmed`가 되고 QR이 생긴다.
- 요청: `{"method": "virtual"}`
- 응답: `Booking`

### `GET /api/bookings/me`
내 세션의 예약 목록(최근 순). 화면은 15초마다 부르고, 예약의 `updated_at`이 바뀌면 알림을 띄운다.
- 응답: `{"bookings": [Booking, …], "server_time": "…"}`

### `GET /api/bookings/lookup?code=K7P3XM`
예약 번호로 한 건 조회. 세션이 달라도 된다(메신저 안 브라우저 대비). 조회에 성공하면 그 예약을 지금 세션에도 묶는다.
- 응답: `Booking`

### `POST /api/bookings/{booking_id}/cancel`
`confirmed`이고 아직 체크인 전일 때만 된다.
- 응답: `Booking`

### `POST /api/bookings/{booking_id}/change-requests` (#670)
예약 뒤 시간 변경 요청: 손님이 한 가게 사장님에게 도착 시각을 바꿔 달라고 묻는다. **예약(코스·가격·막차·다른 가게 시각)은 바뀌지 않는다.** 요청과 답만 남긴다.
- 요청: `{"stop_index": 1, "minutes": 30, "note": "공연이 늦게 끝나요" | null}` — `minutes` 는 -60~120, 5분 단위, 0 아님(음수 = 당기기), `note` 100자까지
- 응답(201): `ChangeRequest` = `{"request_id": "cr_…", "booking_id", "shop_id", "stop_index", "minutes", "eta": "…" | null, "want_at": "…" | null, "note", "status": "pending", "created_at", "answered_at": null}`
- 같은 가게에 기다리는(`pending`) 요청이 있으면 그것은 `replaced` 가 되고 새 요청이 대신한다.
- 오류: `not_changeable`(결제 전·취소·완료), `bad_minutes`, `no_shop`(공연장·집처럼 가게가 없는 정거장), `already_checked_in`

### `GET /api/bookings/{booking_id}/change-requests`
- 응답: `{"requests": [ChangeRequest, …]}` (최근 것부터). `status`: `pending` | `accepted` | `declined` | `replaced`

## 2. 거점 (가상 가게)

### `GET /api/shops?event_id=…`
로그인 화면용 가게 목록. PIN은 내보내지 않는다.
- 응답: `{"shops": [{"shop_id": "sh_…", "name": "송리단 야간식당(가상)", "alley_code": "3110…", "alley_name": "송리단길", "lat": …, "lng": …}]}`

### `POST /api/shop/login`
- 요청: `{"shop_id": "sh_…", "pin": "123456"}`
- 응답: `{"shop_id": "sh_…", "name": "…"}` + `nc_shop` 쿠키

### `GET /api/shop/today`
이 가게에 오늘 올 예약. 체크인 여부와 예정 시각을 함께 준다.
- 응답: `{"shop": {…, "closed_at": null}, "items": [{"booking_id", "code", "nickname", "party_size", "stop_index", "eta", "checked_in_at": null | "…"}], "counts": {"expected": 12, "checked_in": 5}}`

### `POST /api/checkins`
QR 주소 전체, `<ticket>.<sig>` 부분, 예약 번호 중 하나를 받는다.
- 요청: `{"qr": "https://…/#/checkin/t_….abcd"}` 또는 `{"code": "K7P3XM"}`
- 응답: `{"ok": true, "booking": Booking, "stop_index": 0, "discount_won": 8000}`
- 오류: `invalid_qr`, `already_checked_in`(응답 본문에 처음 체크인한 시각), `wrong_shop`(이 가게가 그 예약의 다음 거점이 아님), `closed`

### `GET /api/shop/change-requests` (#670)
이 가게에 온 시간 변경 요청(기다리는 것 먼저, `replaced` 는 빼고). 데모 로그인은 시연 행사 예약만.
- 응답: `{"requests": [ChangeRequest + {"code", "nickname", "party_size"}]}`

### `POST /api/shop/change-requests/{request_id}`
- 요청: `{"accept": true | false}` → 응답: `ChangeRequest`(`accepted` | `declined`)
- 오류: `not_found`(다른 가게 요청 포함), `already_answered`

### `POST /api/shop/close`
당일 마감. 이후 이 가게의 체크인은 `closed` 오류.
- 응답: `{"closed_at": "…"}`

## 3. 주최사

### `POST /api/organizer/login`
- 요청: `{"code": "<운영자 코드>"}` (값은 서버 환경변수 `NCHALO_ORG_CODE`)
- 응답: `{"ok": true}` + `nc_org` 쿠키

### `GET /api/organizer/live?event_id=…`
"오늘 운영" 화면 한 장에 필요한 것 전부.
- 응답:
  - `event`: `{event_id, title, venue_name, end_time, attendance}`
  - `bookings`: `{total, confirmed, checked_in_any, completed, cancelled}`
  - `shops`: `[{shop_id, name, pin, expected, checked_in, closed_at}]` (주최사만 보므로 시연용 PIN을 함께 준다)
  - `departures`: `{assigned: 30, unassigned: 4, by_section: [{section_id, depart_at, count}]}`
  - `station_forecast`: `{station, points: [{t, queue_people, p10, p90}], source: "ml" | "rule"}` (ML이 없으면 규칙 기반)
  - `exit_plan`: 마지막 배정에 쓴 `/api/exit-waves` 결과 요약 또는 null

### `POST /api/organizer/departures`
퇴장 배정 실행. `/api/exit-waves`로 구역별 퇴장 시각을 구하고, 확정된 예약을 구역에 나눠 넣어 예약마다 `departure`를 쓴다. 다시 실행하면 덮어쓴다.
- 요청: `{"event_id": "…", "sections": 6}`
- 응답: `{"assigned": 30, "by_section": […], "exit_plan": {…}}`

### `POST /api/organizer/demo/reset`
시연 데이터 초기화. 시연 행사(`demo-MMDD`, KSPO DOME 샘플 콘서트 `ev-001` 기준)를 "지금부터 20분 뒤 종료"로 다시 만들고, 예약·체크인·배정을 지우고, 가상 가게를 다시 깐다.
- 요청: `{"end_in_min": 20}`
- 응답: `{"event_id": "demo-…", "end_time": "…", "shops": [{shop_id, name, pin}]}` (시연용이라 PIN을 돌려준다)

### `POST /api/organizer/demo/advance`
시간 당기기. 시연 행사의 종료 시각과 배정된 출발 시각을 지금 기준으로 앞당긴다.
- 요청: `{"to": "end" | "depart"}`: `end`면 종료 시각을 지금으로, `depart`면 첫 출발 시각을 지금으로
- 응답: `{"end_time": "…", "first_depart_at": "…"}`

### `POST /api/demo/preference-seed`, `POST /api/demo/preference-party` (주최사 로그인, 시연 전용)
가상 일행 3팀(디저트·카페 / 술집·노포 / 기록 없음)의 취향 기록을 선택·후기 경로로 만들고(`seed`), 이 브라우저를 그중 한 일행으로 바꾼다(`party`, 요청 `{"party": "dessert" | "pub" | "new"}`, 세션 쿠키 교체). 모두 가상 데이터다.
- 오류: `forbidden`, `not_found`(시연 행사·가상 일행 없음), `model_unavailable`(503)

## 4. QR

- 내용: `https://<호스트>/#/checkin/<ticket_id>.<sig>`
- `ticket_id`: `t_` + 무작위 16자. `sig`: `HMAC-SHA256(NCHALO_QR_SECRET, ticket_id)` 앞 12자(base32).
- 개인정보는 넣지 않는다. 체크인 기록은 `checkins` 표에 남고, QR 자체는 같은 예약의 다음 거점에서 다시 쓴다(거점마다 한 번).
- 관객이 이 주소를 자기 휴대폰으로 열면 내 예약 화면(QR 크게 보기)으로 간다. 거점 쿠키가 있는 기기에서 열면 체크인을 시도한다.

## 5. Booking 객체

```json
{
  "booking_id": "b_…",
  "code": "K7P3XM",
  "status": "pending_payment | confirmed | in_progress | completed | cancelled",
  "nickname": "윤수",
  "party_size": 2,
  "event_id": "…",
  "package": {
    "package_id": "pkg-…",
    "title": "공연 끝, 송리단길 2차",
    "stops": [{"index": 0, "shop_id": "sh_…", "name": "…", "alley_name": "…", "eta": "…", "lat": …, "lng": …}],
    "ride_home": {…기존 plan의 ride_home},
    "home_plan": {…기존 plan의 home_plan(막차 역산 귀가 계획)} | null,
    "after_last_train": false
  },
  "price": {"list_total": 64000, "package_total": 51000, "saving": 13000, "per_person": 25500},
  "paid_at": "…" | null,
  "qr": {"url": "https://…/#/checkin/t_….sig", "ticket_id": "t_…"} | null,
  "departure": {"section_id": "B", "depart_at": "…", "gate": "B구역 출구", "first_stop": "…", "message": "21:52에 B구역 출구로 나와 송리단길로 가세요"} | null,
  "checkins": [{"stop_index": 0, "shop_id": "sh_…", "at": "…", "discount_won": 8000}],
  "created_at": "…",
  "updated_at": "…"
}
```

상태 변화: `pending_payment` →(pay)→ `confirmed` →(첫 체크인)→ `in_progress` →(마지막 거점 체크인)→ `completed`. `confirmed`에서만 `cancelled`로 갈 수 있다.

## 6. 보행 경로 (기존 `POST /api/route`, 응답에 선택 필드 추가, #203)

기존 필드(`line`, `distance_km`, `minutes`, `fallback` 등)는 그대로다. 걸어서 30분을 넘는 구간(`minutes > 30`, `mode`가 `run`이 아닐 때)에만 선택 필드 `transit`이 더해진다. 30분 이하이면 필드가 없다.

```json
"transit": {
  "mode": "transit", "recommended": true, "threshold_min": 30, "walk_min": 95,
  "estimated": true, "minutes": 55,
  "from_station": {"name": "한성백제", "lines": ["9"], "lat": 37.5164, "lng": 127.1165, "walk_min": 11} | null,
  "to_station": {"name": "학여울", "lines": ["3"], "lat": 37.4967, "lng": 127.0706, "walk_min": 17} | null,
  "transfer": true,
  "basis": "…"
}
```

- 역 이름·노선·좌표는 `data/transit.json`의 실제 지하철역이다(두 점에서 직선 1.5km 안, 가장 가까운 역). 시각표는 없으므로 `minutes`는 항상 추정이다(`estimated: true`): 역까지 걷기 + 대기 5분 + 역 간 직선거리×1.3÷30km/h + 걷기, 노선이 다르면(`transfer: true`) 환승 10분을 가정한다.
- 가까운 역이 없으면 `from_station`·`to_station`이 `null`이고 버스 추정(직선×1.3÷18km/h+8분)만 `minutes`에 담는다.
- 추정이 걷는 시간(`walk_min`)보다 길면 `transit` 필드를 아예 내지 않는다.
- 화면은 `transit`이 있으면 "걸어서 N분" 대신 "대중교통 약 M분 (추정)"을 권하고, 역 이름이 있으면 함께 보인다. 없으면 기존 표시 그대로다.

## 부록: DB (SQLite, 파일 하나, Fly 볼륨 `/data/nchalo.db`)

- `sessions(id PK, nickname, created_at, last_seen)`
- `plans(id PK, session_id, request_json, packages_json, created_at, expires_at)`
- `events(id PK, title, venue_code, venue_name, area, end_time, attendance, is_demo, json)`
- `shops(id PK, event_id, name, alley_code, alley_name, lat, lng, pin_hash, closed_at)`
- `bookings(id PK, code UNIQUE, session_id, event_id, plan_id, package_id, package_json, party_size, nickname, price_json, status, paid_at, created_at, updated_at)`
- `booking_sessions(booking_id, session_id)`: 예약 번호 조회로 묶인 세션
- `tickets(id PK, booking_id UNIQUE, sig, created_at)`
- `departures(booking_id PK, section_id, depart_at, gate, message, assigned_at)`
- `checkins(id PK, booking_id, shop_id, stop_index, at, discount_won, UNIQUE(booking_id, stop_index))`
- `audit(id PK, at, actor, action, detail_json)`

환경변수: `NCHALO_DB_PATH`(기본 `./data/nchalo.db`, 로컬), `NCHALO_QR_SECRET`, `NCHALO_ORG_CODE`, `NCHALO_PUBLIC_URL`(QR 주소의 호스트). 비밀값은 Fly 비밀값으로만 둔다.

## 부록: 시연 행사로 plan 받기

화면은 `POST /api/plan`에 `{"area": "jamsil", "mode": "event", "event_id": "demo-MMDD", "party_size": 2, …}`를 보낸다. 서버는 기준 행사(`ev-001`)로 계산하고 시작 시각은 시연 행사의 종료 시각을 쓴다. 예약은 `demo-MMDD`에 묶인다. 현재 시연 행사 ID는 `POST /api/organizer/demo/reset` 응답이나 `GET /api/shops`의 `event_id`로 알 수 있다.

## home_plan 귀가 보강 필드 (#406, 모두 선택·하위 호환)

- `home_plan.car` = `{minutes, distance_km, toll_won (int|null), toll_approx (bool), fuel_won, source ("kakao"|"estimate"), approx, from, geometry ([[lat,lng],...]|null)}` — 마지막 가게 → 실제 집(지방 집이면 집까지) 자차 비교. 계획·가격은 바꾸지 않는다.
- `home_plan.route.sections[]` — `mode: "bus"` 구간 가능(`bus_no`, `line`, `start`, `end`, `minutes`, `stations`, `path`). 지하철 경로가 없거나 모두 막차 뒤면 버스만 경로를 쓴다(ODsay, 요청당 1회·10분 단위 캐시).
- `home_plan.last_mile` = `{mode ("walk"|"taxi"), from, distance_km, minutes, fare_won?, approx, note?, source ("route"|"estimate"), geometry ([[lat,lng],[lat,lng]] 직선)}` — 역 자료 밖(수원 등)은 대표 역, 지방 집은 도착 역·터미널 → 집.
- `home_plan.intercity.last_departure_known` 은 여전히 `false`(KTX·SRT·고속버스 막차 자료 없음).
- `home_plan.home_options[]` (선택, 대중교통 귀가에서만) — 집까지 가는 선택지 최대 5개(대중교통 4 + 택시). 기존 `home_plan.route`는 그대로이며 `default: true`인 선택지가 그 경로다(맨 앞).
  - `{kind ("fastest"|"fewest_transfers"|"subway_only"|"bus_only"|"night_bus"|"recommended"|"taxi"), label ("가장 빠른 길"|"환승 적은 길"|"지하철만"|"버스만"|"심야버스"|"추천 길"|"택시"), default, depart_at, arrive_at, total_min (대기 포함), fare_won?, fare_approx?, walk_min, transfers, last_departure? ("HH:MM", 첫 승차역 막차), last_train_tight?, source ("odsay"|"seoul"|"local"|"kakao"|"kakao_navi"|"estimate"), path? ([[lat,lng],...], 택시만), sections[]}`
  - `sections[]` = `{mode ("walk"|"subway"|"bus"|"taxi"|"train"), minutes, distance_m?, line?, bus_no?, bus_type?, line_color?, from_name?, to_name?, direction? (방면), stops?, exit_no? (내릴 출구), start_exit_no?, path? ([[lat,lng],...]), start_point? ([lat,lng])}` — 모르는 값은 키가 없다.
  - 같은 응답(ODsay path[]·서울시 itemList·자체 지하철 라우터)에서만 만들고 추가 외부 호출은 없다. 같은 경로는 한 번만. 심야버스는 출발 23:30~05:00에 N버스를 타는 경로만. 택시는 카카오모빌리티 요금(`home_plan.car.taxi_won`)이 있으면 `source: "kakao_navi"`(요금·시간과 함께 도로를 따라 그린 `path` ≤300점, `sections[0].path`도 같은 값; 출발·도착 약 50m·시 단위로 24시간 캐시), 없거나 실패하면 근사(`estimate`, `path` 키 없음 → 지도는 직선). 예약(`snapshot_package`)의 `home_plan`에도 그대로 남는다.
- `home_plan.car.taxi_won` (선택) — 카카오모빌리티 길찾기가 준 택시 요금.
