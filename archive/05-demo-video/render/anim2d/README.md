# anim2d - N차로 2D 캐릭터 애니메이션 모듈

anime.js v5.1.0 (MIT, 공식 npm `animejs`, UMD 번들 `vendor/anime.umd.min.js`) 로 만든 SVG 비네트 6종.
말랑이는 `gen/malang/base.svg` 의 경로를 그대로 사용하고 팔다리(잉크 선), 스쿼시 앤 스트레치, 눈 깜빡임, 행복한 눈만 추가했다.
배경은 투명, 잉크 #191F28, 면 #FFF/#F2F4F6, 포인트 #1F5BFF, 회색 #8B95A1/#D1D6DB. 글자는 전부 한글 28px 이상, 사람은 얼굴 없는 알약형.

| 이름 | 길이(초) | 내용 | 추천 챕터 |
|---|---|---|---|
| `hidden` | 6.4 | 핫플 줄 서기 지나가기, 골목, 숨은 핫플 창문 점등, 앉기, 간판이 -20%로 뒤집힘 | 숨은 핫플 / 패키지 할인 |
| `waves` | 6.8 | 경기장 출구, 1조/2조/3조 시차 퇴장, 말랑이 건널목 안내, 일부는 골목으로 빠짐 | 퇴장 분산(웨이브) |
| `taste` | 5.8 | 조용한 / 대화하기 좋은 / 가볍게 한두 잔 태그 3개를 밟고, 생각 구름 속 막대 3개가 순서를 바꿈 | 취향 학습(ML) |
| `ticket` | 5.6 | 발권기에서 QR 티켓 출력, 말랑이가 받아 들어 올림, 가게 도장 체크인 | 티켓 / 체크인 |
| `transport` | 7.2 | 따릉이 -> 내려서 걷기 -> 지하철 입선, 막차 23:51 시계 초침이 똑딱 (가로 스크롤 1컷) | 귀가 이동수단 |
| `kickboard` | 3.8 | 킥보드로 질주, 속도선, 걷는 사람 추월 | 이동수단 짧은 컷 / 브릿지 |

우선순위(hidden, waves, taste, ticket, transport, kickboard)대로 전부 완성했다.

## 규격
- 모든 비네트는 **900x600** 좌표계(viewBox 0 0 900 600). 컨테이너 크기만 맞추면 비율 유지(`width/height:100%`).
- 1920x1080 프레임 왼쪽 반에 1:1 배치 권장 (예: left 60, top 240, 900x600). 이때 선 굵기 3.5px, 글자 28~38px 이 1080p 기준 그대로다.
- SVG `overflow:hidden` (박스 안에서 잘림). 필요하면 `mount(el, {overflow:'visible'})`.

## 임베드
```html
<script src="anim2d/vendor/anime.umd.min.js"></script>
<script src="anim2d/lib.js"></script>
<script src="anim2d/hidden.js"></script>  <!-- 필요한 것만 -->
<div id="box" style="position:absolute;left:60px;top:240px;width:900px;height:600px"></div>
<script>
  const m = Anim2D.hidden.mount(document.getElementById('box')); // { render(t), duration, svg, state, destroy() }
  // 프레임마다 (t = 챕터 내 시간, 초). 순서/중복 호출 상관없이 같은 프레임.
  m.render(t);
</script>
```
- `file://` 에서 headless Chromium 으로 동작 확인 (Playwright).
- 시간은 전적으로 호출자가 제어: anime.js 타임라인(`autoplay:false`)을 `seek(t*1000)` 로 구동, `Date.now`/rAF 상태 없음.
- 한 컨테이너에 하나씩 mount. 컴프의 `render(t)` 안에서 `m.render(t - chapterStart)` 호출, 챕터 밖에서는 컨테이너를 숨기면 된다.
- 결정성: 같은 t 를 어떤 순서로 불러도 동일 상태(`det.py <이름>` 으로 검증; Chromium 래스터의 안티앨리어싱 수 픽셀 차이 외에는 동일).

## 파일
- `lib.js` 공용: SVG 헬퍼, 말랑이(`Mascot`), 픽토그램 사람(`Person`), anime.js 타임라인 빌더, `register`.
- `hidden.js waves.js taste.js ticket.js transport.js kickboard.js` 비네트.
- `demo.html` 전체 순차 재생 (`?v=이름` 이면 단일, `?v=all` 이면 전체). `window.render(t)`, `window.total` 제공.
- `rend.py <이름|all> [t1,t2,...]` Playwright 로 1920x1080 30fps 프레임 -> mp4 (`previews/`), 시간 목록을 주면 PNG 스틸.
- `det.py <이름>` 시크 순서 결정성 검사.
- `previews/*.mp4` 각 비네트 (종이색 배경 합성 미리보기), `previews/all.mp4` 전체 이어 붙이기.

## 구조 메모
각 비네트는 `Anim2D.lib.register(name, W, H, duration, setup)`. `setup(svg, S)` 가 `{tracks, draw}` 를 반환한다.
`tracks` = 속성별 키프레임 `[시간초, 값, 이징]` (anime.js 이징 이름), 속성 하나당 anime 트윈 하나(키프레임). `draw(S, t)` 는 S 와 t 만으로 SVG 를 갱신하는 순수 함수.
걷기/바퀴/페달 위상은 이동 거리에서 계산해 발이 미끄러지지 않는다.
