# contracts/ (공동 소유)

server와 ml이 주고받는 데이터 규격. 서로의 코드를 import하지 않고 이 규격만 믿는다.

- `predict.schema.json`: 역 앞 대기 인원 예측 요청·응답·오류. 확정 v1(#1). server가 `ml.predict(request)`를 함수로 부르고, 결과는 response 아니면 error다.
- `predict.example.json`: 요청, 응답, 오류의 예시(지어낸 값). ml이 붙기 전에는 이 값으로 개발한다.

바꾸는 순서: `contract` 라벨 이슈 → PR → 두 사람 승인 → 머지.
