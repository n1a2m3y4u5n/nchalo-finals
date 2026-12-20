# 시연 영상에 실제로 적용하는 규칙 (스킬 요약, 1쪽)

출처: choreograph, animation-principles, animation-vocabulary, gstack-design-motion, figma-use, figma-use-motion

## 장면 안 안무 (choreograph)
- 장면마다 리드는 하나: 폰 화면 속 "지금 보는 곳". 큰 자막이 서포트, 콜아웃·밑줄은 장식(페이드만 하거나 선만 그림).
- 컨테이너 하나에 입장 하나. 폰이 슬라이드 인하면 폰 안 UI는 이미 그 자리에 있다. 폰과 자식을 이중으로 등장시키지 않는다.
- 스태거는 균일 금지. 코스 카드 3장은 0 / 90 / 150ms처럼 간격이 줄어들게, 첫 카드가 가장 멀리 움직인다.
- 원인 → 결과만 순차로: 탭 리플 → 화면 전환, 입력 → 전송 → 결과. 나머지는 겹친다(오버랩).
- 보조 모션은 리드의 순간에 묶는다: 카운터는 콜아웃 선이 닿는 프레임에 시작, 리플은 탭 프레임에 시작.
- 퇴장은 동시에, 짧게. 장면 끝의 자막·콜아웃은 한꺼번에 200ms 안에 빠진다.

## 이징·시간 (animation-principles, vocabulary)
- 들어오는 것: ease-out(cubic-bezier(0.22,1,0.36,1)). 화면 안에서 A→B 이동(폰 줌·팬·스크롤): ease-in-out. 선형은 군중 점 흐름 같은 연속 모션만.
- 바운스·scale(0) 금지(gstack). 팝인은 0.94→1.0 + 페이드, 넘침 없음. 선과 막대만 0에서 자란다.
- 길이: 자막 입장 450ms, 리플 600ms, 폰 슬라이드 600ms, 줌·팬 1.2~2s, 경로 draw-on 1.4s, 카운터 0.9~1.2s.
- 숫자는 tabular-nums로 자리 흔들림 없이(Number ticker). 카운터 끝값은 반드시 화면·numbers.md 값.
- 기법 이름: Line drawing(경로), Ripple(탭), Number ticker, Typewriter(입력창), Ken Burns(지도), Speed ramp(장면 전환), Callout(선+라벨), Mask reveal(엔드 카드).

## 렌더 방식 (gstack-design-motion의 캡처 계약을 차용)
- 실시간 녹화 금지. 모든 요소는 시간 t의 순수 함수: `render(t)`가 DOM 상태를 통째로 다시 계산한다. 같은 t → 같은 프레임.
- Playwright로 t = n/30 을 차례로 넣고 1920×1080 PNG 스크린샷 → ffmpeg H.264(yuv420p, CRF 18) 인코딩.
- 배경(종이색)은 움직이지 않는다. 그라데이션·블러 배경·다크 모드 없음.
- 검증: 렌더 뒤 장면마다 프레임 몇 장을 뽑아 눈으로 본다(겹침, 잘린 글자, 튀는 프레임).

## Figma (figma-use, figma-use-motion)
- use_figma 전 스킬 로드, 결과마다 노드 ID 반환, 색은 0~1, 글꼴은 로드 후 수정.
- 스토리보드는 정지 프레임 + 모션 메모로만 작성. Figma 모션 키프레임은 쓰지 않는다(렌더는 HTML 쪽이 원본, export_video는 느리고 비쌈).

## 화면 규칙(사용자 지시)
- 자막은 한국어 한자어 헤드라인체, 큰 줄 20자 안팎 + 작은 줄 하나. 최소 글자 28px.
- 종이 #F8F7F4, 잉크 #191F28, 캡션 #4E5968, 강조 #1F5BFF. 이모지·그라데이션·3D·칩·배지·영문 UI·eyebrow 라벨 금지.
- "숨은 핫플"만 쓴다. 숫자는 numbers.md 또는 스크린샷에 보이는 값만.
