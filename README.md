# N차로 본선 (CNSAi)

2026 서울 야간경제 활성화 해커톤 본선 개발 레포. 예선 시제품(배정 엔진, 서버, 화면, 수집기)을 그대로 옮겨 와 이어서 개발했다. 대회는 2026-12-19 본선으로 끝났다.

- 대회 자료(예선 기획안, 조사, 데이터, 본선 발표, 시연 영상): [`archive/`](archive/README.md)
- 본선 제출 시점 코드: 태그 `finals-2026-12-19`

```bash
python -m pip install --user -r requirements.txt
python -m uvicorn server.main:app --port 8765 --reload   # http://127.0.0.1:8765/
python -m pytest -q
```

- 남윤수 (`n1a2m3y4u5n`): server, engine, pipeline
- 백진원 (`jwbaik100`): ml, web

## 처음 받는 사람

```bash
gh auth login                 # GitHub CLI 로그인 (한 번만)
git clone https://github.com/n1a2m3y4u5n/nchalo-finals.git
cd nchalo-finals
git config core.hooksPath .githooks   # main 직접 push 차단 (한 번만)
python tools/agent.py status  # 지금 누가 뭘 하는지
```

Claude Code로 이 폴더를 열면 `CLAUDE.md` 규칙과 시작 훅(`.claude/settings.json`)이 자동으로 적용된다. 처음 열 때 훅 실행을 허용할지 물으면 허용한다.

## 작업 흐름

```bash
python tools/agent.py claim 12        # 이슈 12 선점 + 브랜치 생성
# ... 작업, 커밋 ...
python tools/agent.py guard           # 남의 폴더 건드렸는지 확인
python tools/agent.py pr 12           # PR 생성 (Closes #12)
```

자세한 규칙은 `CLAUDE.md`.
