# engine/fixtures — 합성(SYNTHETIC) 데이터

`engine.data.load(name)`은 `app/data/{name}.json`이 없을 때만 이 폴더를 쓴다. 테스트에서 실제 데이터 대신
쓰려면 환경변수 `NCHALO_FIXTURES_ONLY=1`.

- 생성기: `python engine/fixtures/_build_fixtures.py` (시드 2026, 결정적). 요약은 `_meta.json`.
- 스키마: SPEC §3 그대로 (areas, places, alleys, alley_features_all, pois, transit, safety, hourly_profiles,
  events, od_demand, sources).
- **실제 값과 합성 값의 구분**
  - 잠실 상권 30곳의 이름·상권코드·중심좌표·야간 매출 비중·분기 매출: `research/evidence/out`
    (OA-15572·OA-15560 2025년 4분기, 에이전트 F 분석)에서 옮겼다. 단 `3119901`·`3129902`·`3129903`·`3129904`
    4곳은 코드·좌표·매출액이 근사(합성)다. 야간 비중 정의는 evidence 기준(21~06시).
  - 그 밖의 모든 값(점포 수, 업종 매출 구성, 유동인구, 주거 비율, 소음, 가게 이름, 역 승하차 곡선, 막차,
    따릉이 대여소, 가로등, 산책로, 행사, 생활이동 목적지 분포, 서울 전체 상권 700곳)은 합성이다.
  - 서울 전체 상권(`alley_features_all`)의 야간 비중 분포는 evidence 3-4 표의 유형별 분위수에 맞췄다.
- 행사(`events.json`)는 `"source": "sample"`인 가상 행사다.
