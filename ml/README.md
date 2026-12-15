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
- 처리용량: 그 역의 평소 최대 시간대 이용객. 평소에는 줄이 생기지 않는다고 본다.
- `queue_people`은 구간 `[t, t+step)`의 평균이다. `p10`/`p90`은 관객 중 이 역으로 오는 비율을 ±30% 바꿔 다시 계산한 값이다.

`Params`의 값(역 이용 비율 0.5, 귀가 인파 45분 등)은 전부 가정치다. 대기 인원 정답 데이터가 아직 없어서 맞춰 보지 못했다.

## 데이터

- `data/transit.json`, `data/events.json`이 있으면 그것을 읽는다(PR #6에서 들어올 예정).
- 없으면 `ml/fixtures/`의 표본을 읽는다. 종합운동장 한 역과 지어낸 공연 하나뿐이다.
- 역 코드는 `transit.json`의 `station_ids`(예: 종합운동장 `218`, `4130`)를 쓰고, 앞자리 0은 무시한다.
- 공휴일은 아직 평일로 취급한다.

## 평가 (`evaluate.py`)

`evaluate(response, observed)`가 평균 절대 오차(MAE)와 p10~p90 구간 적중률을 돌려준다.

## 테스트

```
python -m pytest ml -q
```
