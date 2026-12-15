#!/usr/bin/env python3
"""두 컴퓨터의 에이전트가 GitHub 이슈로 작업을 나눠 잡기 위한 도구.

필요한 것: git, gh(로그인된 상태). 표준 라이브러리만 쓴다.

  status                      진행 중 작업, 열린 PR, 대기 중 이슈
  new "제목" --area X [--body ...]   이슈 생성 (area: server|engine|ml|web|contract)
  claim N                     이슈 선점 + 브랜치 생성
  note N "내용"               이슈에 에이전트 메모
  release N ["이유"]          선점 해제
  guard                       현재 브랜치가 남의 폴더를 건드렸는지 확인
  pr N                        현재 브랜치로 PR 생성 (Closes #N)
  check-contracts             contracts/*.json 이 올바른 JSON인지 확인
"""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import socket
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
AREAS = {"server", "engine", "ml", "web", "contract"}


def sh(*args: str, check: bool = True) -> str:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        sys.exit(f"실패: {' '.join(args)}\n{r.stderr.strip()}")
    return r.stdout.strip()


def gh_json(*args: str):
    out = sh("gh", *args)
    return json.loads(out) if out else []


def me() -> str:
    return sh("gh", "api", "user", "--jq", ".login")


def tag() -> str:
    return f"[agent:{me()}@{socket.gethostname()}]"


def slug(title: str) -> str:
    # 브랜치 이름은 영문·숫자만: 맥(NFD)과 윈도우(NFC)에서 한글 ref 이름이 어긋나는 것을 막는다
    s = re.sub(r"[^0-9A-Za-z]+", "-", title).strip("-").lower()
    return s[:30] or "task"


def cmd_status(_):
    try:
        busy = gh_json("issue", "list", "--label", "in-progress", "--state", "open",
                       "--json", "number,title,assignees")
        prs = gh_json("pr", "list", "--state", "open", "--json", "number,title,author,headRefName,isDraft")
        todo = gh_json("issue", "list", "--state", "open", "--search", "no:assignee",
                       "--json", "number,title,labels", "--limit", "20")
    except SystemExit as e:  # 오프라인 등: 세션 시작을 막지 않는다
        print(f"[agent status] GitHub 조회 실패, 건너뜀: {e}")
        return
    print("== 진행 중 (손대지 말 것) ==")
    for i in busy or []:
        who = ",".join(a["login"] for a in i["assignees"]) or "?"
        print(f"  #{i['number']} {i['title']}  ({who})")
    if not busy:
        print("  없음")
    print("== 열린 PR ==")
    for p in prs or []:
        d = " [draft]" if p["isDraft"] else ""
        print(f"  !{p['number']} {p['title']}  ({p['author']['login']}, {p['headRefName']}){d}")
    if not prs:
        print("  없음")
    print("== 잡을 수 있는 이슈 ==")
    for i in todo or []:
        labels = ",".join(l["name"] for l in i["labels"])
        print(f"  #{i['number']} {i['title']}  [{labels}]")
    if not todo:
        print("  없음")


def cmd_new(a):
    if not a or "--area" not in a:
        sys.exit('사용법: new "제목" --area server|engine|ml|web|contract [--body "..."]')
    title = a[0]
    area = a[a.index("--area") + 1]
    if area not in AREAS:
        sys.exit(f"area는 {sorted(AREAS)} 중 하나")
    body = a[a.index("--body") + 1] if "--body" in a else ""
    label = "contract" if area == "contract" else f"area:{area}"
    url = sh("gh", "issue", "create", "--title", title, "--label", label,
             "--body", f"{body}\n\n{tag()} 생성")
    print(url)


def cmd_claim(a):
    n = a[0]
    login = me()
    issue = gh_json("issue", "view", n, "--json", "title,assignees,state,labels")
    if issue["state"] != "OPEN":
        sys.exit(f"#{n}은 닫힌 이슈")
    others = [x["login"] for x in issue["assignees"] if x["login"] != login]
    if others:
        sys.exit(f"#{n}은 이미 {','.join(others)}가 잡았다. 다른 이슈를 고르거나 note로 요청할 것.")
    sh("gh", "issue", "edit", n, "--add-assignee", "@me", "--add-label", "in-progress")
    # 동시에 잡은 경우: 다시 읽어서 다른 사람이 있으면 물러난다
    again = gh_json("issue", "view", n, "--json", "assignees")
    if any(x["login"] != login for x in again["assignees"]):
        sh("gh", "issue", "edit", n, "--remove-assignee", "@me")
        sys.exit(f"#{n}을 다른 사람이 동시에 잡아서 물러났다.")
    branch = f"{login}/{n}-{slug(issue['title'])}"
    sh("git", "fetch", "origin", "main")
    exists = sh("git", "rev-parse", "--verify", "--quiet", branch, check=False)
    if exists:
        sh("git", "switch", branch)
    else:
        sh("git", "switch", "-c", branch, "origin/main")
    sh("gh", "issue", "comment", n, "--body", f"{tag()} 선점. 브랜치 `{branch}`")
    print(f"#{n} 선점, 브랜치 {branch}")


def cmd_note(a):
    n, msg = a[0], " ".join(a[1:])
    sh("gh", "issue", "comment", n, "--body", f"{tag()} {msg}")
    print("남김")


def cmd_release(a):
    n = a[0]
    why = " ".join(a[1:]) or "선점 해제"
    sh("gh", "issue", "edit", n, "--remove-assignee", "@me", "--remove-label", "in-progress")
    sh("gh", "issue", "comment", n, "--body", f"{tag()} 해제: {why}")
    print(f"#{n} 해제")


def owners() -> list[tuple[str, list[str]]]:
    rules = []
    for line in (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            pat, *who = line.split()
            rules.append((pat, [w.lstrip("@") for w in who]))
    return rules


def owner_of(path: str, rules) -> list[str]:
    hit: list[str] = []
    for pat, who in rules:  # 마지막 일치가 이긴다 (CODEOWNERS 규칙)
        p = pat.lstrip("/")
        if (p.endswith("/") and path.startswith(p)) or fnmatch.fnmatch(path, p):
            hit = who
    return hit


def cmd_guard(_):
    login = me()
    sh("git", "fetch", "origin", "main")
    files = sh("git", "diff", "--name-only", "origin/main...HEAD").splitlines()
    files += sh("git", "diff", "--name-only").splitlines()
    rules = owners()
    bad = sorted({f for f in files if (o := owner_of(f, rules)) and login not in o})
    shared = sorted({f for f in files if len(owner_of(f, rules)) > 1})
    if bad:
        print("남의 담당 폴더를 건드렸다. 빼거나 담당자에게 이슈로 요청할 것:")
        for f in bad:
            print(f"  {f}  (담당: {','.join(owner_of(f, rules))})")
    if shared:
        print("공동 소유 파일 변경: 상대 승인 필요")
        for f in shared:
            print(f"  {f}")
    if not bad and not shared:
        print("문제 없음")
    sys.exit(1 if bad else 0)


def cmd_pr(a):
    n = a[0]
    title = gh_json("issue", "view", n, "--json", "title")["title"]
    sh("git", "push", "-u", "origin", "HEAD")
    url = sh("gh", "pr", "create", "--title", title, "--body",
             f"Closes #{n}\n\n{tag()}\n\n- [ ] `python tools/agent.py guard` 통과\n- [ ] 테스트 통과")
    print(url)


def cmd_check_contracts(_):
    bad = 0
    for p in sorted((ROOT / "contracts").glob("*.json")):
        try:
            json.loads(p.read_text(encoding="utf-8"))
            print(f"ok   {p.name}")
        except json.JSONDecodeError as e:
            bad += 1
            print(f"FAIL {p.name}: {e}")
    sys.exit(1 if bad else 0)


CMDS = {"status": cmd_status, "new": cmd_new, "claim": cmd_claim, "note": cmd_note,
        "release": cmd_release, "guard": cmd_guard, "pr": cmd_pr,
        "check-contracts": cmd_check_contracts}

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__)
        sys.exit(2)
    need_arg = {"claim", "note", "release", "pr"}
    if sys.argv[1] in need_arg and len(sys.argv) < 3:
        sys.exit(f"{sys.argv[1]}: 이슈 번호가 필요하다")
    CMDS[sys.argv[1]](sys.argv[2:])
