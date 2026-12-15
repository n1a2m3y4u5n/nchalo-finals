# ml/ (담당: 백진원)
혼잡도·수요 예측 모델. 입출력은 `contracts/predict.schema.json`을 따른다.

## 쓰는 법

```python
from ml import predict, PredictError

response = predict({"station_id": "218", "event_id": None,
                    "start": "2026-12-18T21:00:00+09:00", "horizon_min": 60, "step_min": 5})
```

공개 진입점은 `ml.predict` 하나다. 잘못된 요청은 `PredictError`를 던지고, `code`는 `bad_request`, `unknown_station`, `unknown_event` 중 하나다.

## 베이스라인 (`baseline.py`, `baseline-0.1`)

1분 단위 대기열 계산이다. 매 분 `대기 = max(0, 대기 + 도착 - 처리용량)`.

- 도착: 역의 평소 시간대별 이용객(평일/주말) + 행사 종료 후 귀가 인파.
- 처리용량: 그 역의 평소 최대 시간대 이용객의 3배. 평소에는 줄이 생기지 않는다고 본다.
- `queue_people`은 구간 `[t, t+step)`의 평균이다. `p10`/`p90`은 역으로 오는 인원을 ±30% 바꿔 다시 계산한 값이다.

## 데이터

- `data/transit.json`, `data/events.json`을 읽는다. 없으면 `ml/fixtures/`의 표본(종합운동장 한 역, 지어낸 공연 하나)을 읽는다.
- `station_id`는 역 이름(`종합운동장`)과 `transit.json`의 `station_ids`(`218`, `4130`, 앞자리 0 무시)를 모두 받는다. 코드 체계는 #1에서 확정한다.
- 공휴일은 아직 평일로 취급한다.

## 평가 (`evaluate.py`, `compare.py`)

`evaluate(response, observed)`가 평균 절대 오차(MAE)와 p10~p90 구간 적중률을 돌려준다.

대기 인원 실측이 없어서, engine 퇴장 시뮬레이션 결과(`data/scores/exit_waves.json`의 한꺼번에 퇴장 대기열)를 기준값으로 쓴다. `python -m ml.compare`가 줄이 생기는 행사 14건을 종료 후 2시간 동안 비교한다.

- 현재 평균 MAE는 약 4,561명이다(기준 최대 대기 3,382~46,483명). `Params` 기본값은 이 오차가 가장 작게 나온 조합이다.
- 14건 중 8건은 MAE 1,500명 이하다. 나머지는 두 가지 이유로 크게 어긋난다.
  - 심야 행사(`ev-006` 약 36,000명, `ev-204` 약 4,800명): 기준 시뮬레이션은 심야 배차 감소와 막차를 반영하는데 베이스라인은 처리용량이 고정이다.
  - 평소 이용객이 많은 역(잠실 `ev-005`, 홍대입구 `ev-102`·`ev-103`, 여의도 `ev-202`): 처리용량을 평소 이용객에서 잡다 보니 열차 수송력 기준인 시뮬레이션보다 크게 나와 줄을 과소 예측한다.

## 테스트

```
python -m pytest ml -q
```
