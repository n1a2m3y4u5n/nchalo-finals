# contracts/ (공동 소유)

server와 ml이 주고받는 데이터 규격. 서로의 코드를 import하지 않고 이 규격만 믿는다.

- `predict.schema.json`: 혼잡도 예측 요청·응답. 아직 초안이다. 첫 contract 이슈에서 두 사람이 확정한다.
- `predict.example.json`: 가짜 응답(mock) 예시. 상대 쪽이 완성되기 전에는 이 값으로 개발한다.

바꾸는 순서: `contract` 라벨 이슈 → PR → 두 사람 승인 → 머지.
