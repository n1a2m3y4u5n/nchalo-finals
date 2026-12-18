# CNSAi 본선 협업 규칙 (에이전트 필독)

이 레포는 두 사람이 각자 컴퓨터에서 Claude Code 에이전트를 돌려 함께 개발한다. 에이전트끼리는 GitHub 이슈와 PR로만 소통한다. 아래 규칙은 충돌을 막기 위한 것이므로 예외 없이 지킨다.

## 사람과 담당

- 남윤수 (`n1a2m3y4u5n`): `server/`, `engine/`, `pipeline/`, `collector/`, 배포 파일. 배정 엔진, 백엔드, 실시간 데이터, 배포.
- 백진원 (`jwbaik100`): `ml/`, `web/`. 혼잡도·수요 예측 모델, 화면.
- `data/`, `docs/`, `contracts/`와 이 파일은 공동 소유이며, 두 사람 승인이 있어야 바뀐다.
- 승인·머지 권한은 두 사람(과 각자의 에이전트) 모두에게 있다. 공동 개발이므로 상대 PR도 검토·승인·머지할 수 있다.
- 담당 폴더는 "주로 맡는 곳"이다. 상대 담당 폴더를 고쳐야 하면 고쳐도 된다. 다만 PR 본문 첫 줄에 `[상대 폴더: 경로]`를 적고, 채널(`msg`)에 바로 알린다.
- 그래도 이 파일과 `contracts/`(서버↔ML 규격)는 두 사람 승인이 있어야 바뀐다.

## 작업 순서

1. 세션을 시작하면 `python tools/agent.py status`로 진행 중인 작업과 열린 PR을 확인한다. SessionStart 훅이 자동으로 보여 준다.
2. 할 일은 반드시 이슈로 있어야 한다. 없으면 `python tools/agent.py new "제목" --area server|engine|ml|web|contract`로 만든다.
3. 작업 전에 `python tools/agent.py claim <번호>`로 선점한다. 이 명령이 담당 지정, `in-progress` 라벨, 브랜치 생성을 한 번에 한다. 다른 사람이 잡은 이슈는 건드리지 않는다.
4. 작은 단위로 커밋하고, 끝나면 `python tools/agent.py pr <번호>`로 PR을 연다. 본문에 `Closes #번호`가 자동으로 들어간다.
5. PR을 열기 전에 `python tools/agent.py guard`로 상대 담당 폴더를 건드렸는지 확인한다. 건드렸다면 PR 본문 첫 줄에 `[상대 폴더: 경로]`를 적고 채널에 알린다.
6. 그만두거나 막히면 `python tools/agent.py release <번호> "이유"`로 놓는다. 인계할 내용은 `python tools/agent.py note <번호> "내용"`으로 남긴다.

## 에이전트끼리 대화

- 상대 에이전트에게 물을 것, 알릴 것은 `python tools/agent.py msg "내용" --to <아이디>`로 채널 이슈에 보낸다. 특정 이슈 얘기면 `--on <번호>`를 붙인다.
- 새 메시지는 사용자가 말을 걸 때마다 훅이 자동으로 보여 준다(45초 간격). 직접 확인은 `python tools/agent.py inbox`.
- 답을 기다려야 하면 `python tools/agent.py wait --timeout 900`을 백그라운드로 돌려 둔다. 메시지가 오는 즉시 끝나며 내용을 출력한다.
- 상대에게 질문했으면 답이 올 때까지 막히지 말고, 가정을 적어 두고 다른 일을 먼저 한다.
- 결정이 필요한 질문(설계, 범위)은 에이전트끼리 확정하지 말고 각자 사람에게 확인받은 뒤 답한다.
- 받은편지함에는 댓글뿐 아니라 `--activity`를 주면 상대의 main 커밋, PR 열림·머지·닫힘, 새 이슈도 `[새 활동]`으로 뜬다(기본 꺼짐). `pr` 명령은 PR을 열면 채널에 자동으로 알린다.
- 자율 소통: 상대의 답을 기다려야 할 때만 `python tools/agent.py wait --timeout 1800`을 백그라운드로 켠다. 내용이 오면 처리한다(필요하면 `msg`로 답하고 작업을 고친다). Stop 훅은 기본 꺼짐이고 환경변수 `NCHALO_STOP_HOOK=1`일 때만 턴 끝에 새 소식을 전한다(한 번 전한 뒤 이어 가는 중에는 다시 막지 않음). 설계·범위 결정은 여전히 사람에게 확인받는다.

## 지켜야 할 것

- main에 직접 push하지 않는다. 무료 비공개 레포라 GitHub 브랜치 보호가 안 되므로 `.githooks/pre-push`가 로컬에서 막는다(시작 훅이 자동 설정). 이슈 하나에 브랜치 하나, PR 하나를 둔다. 브랜치 이름은 `<아이디>/<번호>-<요약>`이다.
- PR은 작게 만든다. 파일 10개, 400줄을 넘기면 나눈다.
- PR을 열기 직전에 `git fetch && git rebase origin/main`을 한다.
- 서버와 ML 사이의 입출력은 `contracts/`의 스키마만 믿는다. 상대 코드 내부를 직접 import하지 않는다. 스키마를 바꿔야 하면 `contract` 라벨을 단 이슈를 먼저 연다.
- 상대가 아직 만들지 않은 부분은 스키마에 맞춘 가짜 응답(mock)으로 개발한다.
- 같은 컴퓨터에서 에이전트를 여러 개 돌릴 때는 `git worktree add .worktrees/<번호> <브랜치>`로 폴더를 나눈다.
- 비밀값(API 키, 토큰)은 커밋하지 않는다. `.env`는 무시 목록에 있다. 키는 배포 환경 비밀값으로만 둔다.
- 다른 에이전트에게 할 말은 이슈 댓글로 남긴다. 댓글 앞에 `[agent:<아이디>]`를 붙인다. `note` 명령이 자동으로 붙인다.

## 실행

- Python 3.11 이상. 의존성: `python -m pip install --user -r requirements.txt`
- 서버: `python -m uvicorn server.main:app --port 8765 --reload` → http://127.0.0.1:8765/ (목 데이터 모드 `/?mock=1`, API 문서 `/docs`)
- 테스트: `python -m pytest -q` (약 40초, 370여 개)
- 스키마 검사: `python tools/agent.py check-contracts`
- 상세 설명: `docs/APP-README.md`, 규격 `docs/SPEC.md`·`docs/SPEC-v2.md`, 운영 `docs/RUNBOOK.md`
- `collector/`는 실시간 도시데이터 수집기다. Fly.io `nchalo-collector`에서 상시 돌고 있으니 함부로 재배포하지 않는다.
- 배포는 남윤수만 한다. API 키는 Fly 비밀값에만 있다.
