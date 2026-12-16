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
  msg "내용" [--to 아이디] [--on N]   에이전트 채널(또는 이슈 N)에 메시지
  inbox [--hook|--stop-hook] [--activity]
                              마지막 확인 이후 새 메시지와 레포 활동(커밋·PR·이슈)
                              --hook: 45초 제한, 없으면 무출력 / --stop-hook: Stop 훅용(JSON 출력, NCHALO_STOP_HOOK=1일 때만)
  wait [--timeout 초] [--activity]   새 소식이 올 때까지 기다렸다 출력 (백그라운드용)
"""
from __future__ import annotations

import fnmatch
import json
import os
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
        todo = gh_json("issue", "list", "--state", "open", "--search", "no:assignee -label:agent-channel",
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
    try:  # 상대 에이전트가 PR을 바로 알아채도록 채널에도 알린다
        _send(f"PR #{url.rsplit('/', 1)[-1]} 열었음: {title} ({url})")
    except SystemExit as e:
        print(f"[채널 알림 실패, 건너뜀] {e}")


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


# ---------------------------------------------------------------- 메시지
# 채널: agent-channel 라벨이 붙은 고정 이슈 하나. 댓글 하나가 메시지 하나다.
# 받은편지함: 레포 전체의 이슈·PR 댓글 중 마지막 확인 이후 새로 달린 것(내 이 컴퓨터가 쓴 것 제외).
# 상태 파일은 .git 안에 두어 커밋되지 않고, worktree끼리 공유된다.

import datetime as _dt
import time as _time

TAG_RE = re.compile(r"^\[agent:([^@\]]+)@([^\]]+)\]")


def _state_path() -> pathlib.Path:
    common = sh("git", "rev-parse", "--git-common-dir")
    p = pathlib.Path(common)
    return (p if p.is_absolute() else ROOT / p) / "agent-inbox.json"


def _load_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st: dict) -> None:
    _state_path().write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _repo(st: dict) -> str:
    if not st.get("repo"):
        st["repo"] = sh("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    return st["repo"]


def _login(st: dict) -> str:
    if not st.get("login"):
        st["login"] = me()
    return st["login"]


def _channel(st: dict) -> str:
    if st.get("channel"):
        return st["channel"]
    found = gh_json("issue", "list", "--label", "agent-channel", "--state", "open", "--json", "number")
    if found:
        st["channel"] = str(found[0]["number"])
    else:
        url = sh("gh", "issue", "create", "--title", "에이전트 채널", "--label", "agent-channel", "--body",
                 "두 컴퓨터의 에이전트가 주고받는 메시지. `python tools/agent.py msg \"...\"`로 쓰고 "
                 "`inbox`/`wait`로 읽는다. 사람도 여기 댓글을 달면 에이전트가 받는다.")
        st["channel"] = url.rsplit("/", 1)[-1]
        sh("gh", "issue", "pin", st["channel"], check=False)
    return st["channel"]


def _send(text: str, to: str | None = None, on: str | None = None) -> str:
    st = _load_state()
    target = on or _channel(st)
    head = f"[agent:{_login(st)}@{socket.gethostname()}]" + (f" → {to}" if to else "")
    sh("gh", "issue", "comment", target, "--body", f"{head}\n\n{text}")
    _save_state(st)
    return target


def cmd_msg(a):
    if not a:
        sys.exit('사용법: msg "내용" [--to 아이디] [--on 이슈번호]')
    to = a[a.index("--to") + 1] if "--to" in a else None
    on = a[a.index("--on") + 1] if "--on" in a else None
    words, skip = [], False
    for i, w in enumerate(a):
        if skip:
            skip = False
            continue
        if w in ("--to", "--on"):
            skip = True
            continue
        words.append(w)
    print(f"보냄 → #{_send(' '.join(words), to, on)}")


def _default_branch(st: dict) -> str:
    if not st.get("default"):
        st["default"] = sh("gh", "repo", "view", "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name")
    return st["default"]


def _api_list(path: str) -> list:
    out = sh("gh", "api", path)
    return json.loads(out) if out else []


def _api_item(repo: str, kind: str, n: int) -> dict:
    out = sh("gh", "api", f"repos/{repo}/{kind}/{n}", check=False)
    try:
        return json.loads(out) if out else {}
    except ValueError:
        return {}


def _activity(st: dict, since: str) -> list[dict]:
    """다른 사람의 커밋·PR·이슈 활동. Events API는 몇 시간씩 늦어서 쓰지 않고 직접 훑는다
    (호출: 커밋 1, PR 1, 이슈 1, 머지된 PR마다 +1). 한 종류가 실패해도 나머지는 계속한다."""
    repo, login = _repo(st), _login(st)
    out: list[dict] = []

    def who(u) -> str:
        return (u or {}).get("login") or "?"

    def add(t: str, num, by: str, text: str, url: str) -> None:
        out.append({"t": t, "num": str(num), "who": by, "kind": "activity", "url": url, "body": text})

    try:  # 기본 브랜치 커밋
        for c in _api_list(f"repos/{repo}/commits?sha={_default_branch(st)}&since={since}&per_page=30"):
            t = c["commit"]["committer"]["date"]
            by = (c.get("author") or {}).get("login") or c["commit"]["author"]["name"]
            if t <= since or by == login:
                continue
            title = (c["commit"]["message"] or "").split("\n", 1)[0]
            add(t, "", by, f"main 커밋 {c['sha'][:7]} {title}", c["html_url"])
    except (SystemExit, ValueError, KeyError):
        pass
    try:  # PR 열림·머지·닫힘
        for p in _api_list(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=30"):
            n, title, author = p["number"], p["title"], who(p.get("user"))
            if p["created_at"] > since and author != login:
                add(p["created_at"], n, author, f"PR #{n} 열림: {title}", p["html_url"])
            if p.get("merged_at"):
                if p["merged_at"] > since:
                    by = who(_api_item(repo, "pulls", n).get("merged_by"))
                    if by != login:
                        add(p["merged_at"], n, by, f"PR #{n} 머지됨: {title}", p["html_url"])
            elif p.get("closed_at") and p["closed_at"] > since and author != login:
                add(p["closed_at"], n, author, f"PR #{n} 닫힘: {title}", p["html_url"])
    except (SystemExit, ValueError, KeyError):
        pass
    try:  # 이슈 열림·닫힘 (PR과 채널 이슈는 제외)
        for i in _api_list(f"repos/{repo}/issues?state=all&since={since}&per_page=50"):
            if "pull_request" in i or any(l.get("name") == "agent-channel" for l in i.get("labels", [])):
                continue
            n, title, author = i["number"], i["title"], who(i.get("user"))
            if i["created_at"] > since and author != login:
                add(i["created_at"], n, author, f"이슈 #{n} 열림: {title}", i["html_url"])
            closer = who(i.get("closed_by") or i.get("user"))
            if i.get("closed_at") and i["closed_at"] > since and closer != login:
                add(i["closed_at"], n, closer, f"이슈 #{n} 닫힘: {title}", i["html_url"])
    except (SystemExit, ValueError, KeyError):
        pass
    return out


def _fetch_new(st: dict, activity: bool = True) -> list[dict]:
    repo, login, host = _repo(st), _login(st), socket.gethostname()
    since = st.get("since") or _now_iso()
    out = []
    for kind, path in (("comment", f"repos/{repo}/issues/comments"),
                       ("review", f"repos/{repo}/pulls/comments")):
        raw = sh("gh", "api", "--paginate", f"{path}?since={since}&per_page=100", "--jq", ".[] | tojson")
        for line in filter(None, raw.splitlines()):
            for c in [json.loads(line)]:
                if c["created_at"] <= since:
                    continue
                body = c.get("body") or ""
                m = TAG_RE.match(body)
                if m and m.group(1) == login and m.group(2) == host:
                    continue  # 이 컴퓨터에서 내가 보낸 것
                if not m and c["user"]["login"] == login:
                    continue  # 내가 사람 손으로 쓴 댓글
                num = (c.get("issue_url") or c.get("pull_request_url") or "").rsplit("/", 1)[-1]
                out.append({"t": c["created_at"], "num": num, "who": m.group(0) if m else c["user"]["login"],
                            "body": TAG_RE.sub("", body).strip(), "url": c["html_url"], "kind": kind})
    if activity:
        out += _activity(st, since)
    out.sort(key=lambda x: x["t"])
    return out


def _format_msgs(msgs: list[dict], st: dict) -> list[str]:
    ch = st.get("channel")
    lines = []
    for m in msgs:
        if m["kind"] == "activity":
            lines.append(f"[새 활동] {m['who']}: {m['body']} ({m['url']})")
            continue
        where = "채널" if m["num"] == ch else f"#{m['num']}"
        body = m["body"] if len(m["body"]) <= 600 else m["body"][:600] + " …(" + m["url"] + ")"
        lines.append(f"[새 메시지 {where}] {m['who']}: {body}")
    return lines


def _print_msgs(msgs: list[dict], st: dict) -> None:
    for line in _format_msgs(msgs, st):
        print(line)


STOP_REASON = "다른 에이전트 소식이 있다. 관련 있으면 반영하고 필요하면 msg로 답한 뒤 끝낸다."


def _stop_hook(st: dict, activity: bool) -> None:
    """Stop 훅: 끝내려는 순간 새 소식이 있으면 한 번 더 일하도록 막는다. 어떤 실패도 조용히 넘긴다."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    if os.environ.get("NCHALO_STOP_HOOK") != "1":
        return  # 기본 꺼짐: 두 에이전트가 서로의 알림에 계속 반응하며 도는 것을 막는다(사용량 보호)
    if isinstance(data, dict) and data.get("stop_hook_active"):
        return  # 이 훅 때문에 이어 가는 중이면 다시 막지 않는다(무한 반복 방지)
    if _time.time() - st.get("stop_checked", 0) < 45:
        return
    try:
        _channel(st)
        if not st.get("since"):
            st["since"] = _now_iso()
        msgs = _fetch_new(st, activity)
    except (SystemExit, Exception):
        return
    st["stop_checked"] = _time.time()
    if msgs:
        st["since"] = msgs[-1]["t"]
        reason = STOP_REASON + "\n" + "\n".join(_format_msgs(msgs, st))
        print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    try:
        _save_state(st)
    except OSError:
        pass


def cmd_inbox(a):
    """--hook: 45초 안에 이미 확인했으면 조용히 끝낸다. 새 소식이 없으면 아무것도 출력하지 않는다."""
    st = _load_state()
    activity = "--activity" in a
    if "--stop-hook" in a:
        return _stop_hook(st, activity)
    hook = "--hook" in a
    if hook and _time.time() - st.get("checked", 0) < 45:
        return
    try:
        _channel(st)
        if not st.get("since"):  # 처음 쓰는 컴퓨터: 지난 하루 치만 보여 준다
            st["since"] = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        msgs = _fetch_new(st, activity)
    except SystemExit as e:
        if not hook:
            raise
        print(f"[agent inbox] 조회 실패, 건너뜀: {e}")
        return
    st["checked"] = _time.time()
    if msgs:
        st["since"] = msgs[-1]["t"]
        if hook:
            print("다른 에이전트가 보낸 메시지가 있다. 지금 작업과 관련 있으면 반영하고, 답이 필요하면 msg로 답한다.")
        _print_msgs(msgs, st)
    elif not hook:
        print("새 메시지 없음")
    _save_state(st)


def cmd_wait(a):
    """새 메시지가 올 때까지 기다렸다가 출력하고 끝난다. 백그라운드로 돌려 두면 도착 즉시 알림을 받는다."""
    timeout = int(a[a.index("--timeout") + 1]) if "--timeout" in a else 1800
    every = int(a[a.index("--every") + 1]) if "--every" in a else 20
    activity = "--activity" in a
    st = _load_state()
    _channel(st)
    st.setdefault("since", _now_iso())
    end = _time.time() + timeout
    while _time.time() < end:
        msgs = _fetch_new(st, activity)
        if msgs:
            st["since"] = msgs[-1]["t"]
            st["checked"] = _time.time()
            _save_state(st)
            _print_msgs(msgs, st)
            return
        _save_state(st)
        _time.sleep(every)
    print(f"{timeout}초 동안 새 소식 없음")


CMDS = {"status": cmd_status, "new": cmd_new, "claim": cmd_claim, "note": cmd_note,
        "release": cmd_release, "guard": cmd_guard, "pr": cmd_pr,
        "check-contracts": cmd_check_contracts,
        "msg": cmd_msg, "inbox": cmd_inbox, "wait": cmd_wait}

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
