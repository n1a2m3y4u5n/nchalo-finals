# ml/ (담당: 백진원)
역 앞 대기 인원 예측 모델. 입출력은 `contracts/predict.schema.json`(확정 v1)을 따른다.

## 쓰는 법

```python
from ml import predict

result = predict({"station_id": "종합운동장", "event_id": "ev-002",
                  "start": "2026-12-12T21:00:00+09:00", "horizon_min": 60, "step_min": 5})
if "error" in result:
    ...  # {"error": {"code": "unknown_station", "message": "..."}}
else:
    result["points"]  # [{"t", "queue_people", "p10", "p90"}, ...]
```

- 공개 진입점은 `ml.predict` 하나다. 예외를 던지지 않고, 실패하면 `{"error": {"code", "message"}}`를 돌려준다.
- 오류 코드: `bad_request`, `unknown_station`, `unknown_event`, `internal`. (`out_of_range`는 규격에 있지만 지금 모델은 쓰지 않는다.)
- `data/events.json`에 없는 행사(시연 행사)는 요청에 `"event": {"end": "...", "expected_attendance": 15000}`를 실어 보낸다. 이 필드는 규격 보완 제안(#46)이다.

## 베이스라인 (`baseline.py`, `baseline-0.2`)

1분 단위 대기열 계산이다. 매 분 `대기 = max(0, 대기 + 도착 - 처리용량)`.

- 도착: 평소 승차 인원 + 행사 종료 후 20분 동안 몰려오는 귀가 인파(관객 전원이 이 역으로 온다고 본다).
- 처리용량과 평소 승차: `data/station_capacity.json`의 시간대별 값(18:00~25:00, 15분 간격). 막차 뒤에는 처리용량이 0이다.
- 그 파일에 없는 역이나 18시 이전은 `data/transit.json`의 평소 이용객으로 대신한다(처리용량 = 평소 최대 시간대 이용객의 3배).
- `queue_people`은 구간 `[t, t+step)`의 평균이다. `p10`/`p90`은 역으로 오는 인원을 ±30% 바꿔 다시 계산한 값이다.

## 데이터

- `data/transit.json`, `data/events.json`, `data/station_capacity.json`을 읽는다. 없으면 `ml/fixtures/`의 표본(종합운동장 한 역, 지어낸 공연 하나)을 읽는다.
- `station_id`는 역 이름이다(`종합운동장`). `transit.json`의 `station_ids`(`218`, `4130`)도 받는다.
- 처리용량 파일은 기준일(2026-12-18) 하루치라, 요일과 공휴일에 따른 차이는 반영하지 못한다.

## 평가 (`evaluate.py`, `compare.py`)

`evaluate(response, observed)`가 평균 절대 오차(MAE)와 p10~p90 구간 적중률을 돌려준다.

대기 인원 실측이 없어서, engine 퇴장 시뮬레이션 결과(`data/scores/exit_waves.json`의 한꺼번에 퇴장 대기열)를 기준값으로 쓴다. `python -m ml.compare`가 줄이 생기는 행사 14건을 종료 후 2시간 동안 비교한다.

| | 평균 MAE | p10~p90 적중률 |
|---|---|---|
| `baseline-0.1` (처리용량 고정) | 약 4,561명 | 약 0.63 |
| `baseline-0.2` (처리용량 파일) | 약 955명 | 약 0.87 |

- 기준 최대 대기는 행사에 따라 3,382~46,483명이다. 14건 모두 MAE가 2,400명 이하이고, 가장 큰 것은 `ev-006`(잠실, 새해 0시 30분 종료)의 약 2,322명이다.
- **이 수치는 실제 정확도가 아니다.** 처리용량 파일이 기준 시뮬레이션과 같은 식(`engine/exitwave.py`)에서 나왔으므로, 같은 가정을 공유하는 두 계산이 얼마나 가까운지를 잰 것이다. 현장 실측과의 오차는 아직 모른다.
- `Params`의 귀가 인파 모양(20분, 10분에 최대)은 이 비교에서 오차가 가장 작은 조합이다.

## 테스트

```
python -m pytest ml -q
```
