"""tools/agent.py 의 활동 피드와 Stop 훅 로직. 네트워크 없이 sh를 가짜로 바꿔 검사한다."""
import importlib.util
import io
import json
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location(
    "agent_tool", pathlib.Path(__file__).resolve().parent.parent / "tools" / "agent.py")
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)

SINCE = "2026-12-16T00:00:00Z"
NEW = "2026-12-16T01:00:00Z"
OLD = "2026-12-15T23:00:00Z"
ME, OTHER = "n1a2m3y4u5n", "jwbaik100"


def fake_sh(routes):
    """gh api 경로의 접두어로 응답을 고르는 가짜 sh. 부른 경로를 calls에 쌓는다."""
    calls = []

    def _sh(*args, check=True):
        calls.append(args)
        path = args[2] if args[:2] == ("gh", "api") else " ".join(args)
        for prefix, resp in routes.items():
            if path.startswith(prefix) or prefix in path:
                return resp if isinstance(resp, str) else json.dumps(resp)
        return ""
    _sh.calls = calls
    return _sh


def commit(sha, msg, login, t):
    return {"sha": sha, "html_url": f"https://x/{sha}", "author": {"login": login} if login else None,
            "commit": {"message": msg, "author": {"name": "이름"}, "committer": {"date": t}}}


def pr(n, author, created, merged=None, closed=None):
    return {"number": n, "title": f"제목{n}", "html_url": f"https://x/pr/{n}", "user": {"login": author},
            "created_at": created, "merged_at": merged, "closed_at": closed or merged}


def issue(n, author, created, closed=None, closed_by=None, is_pr=False, labels=()):
    d = {"number": n, "title": f"이슈{n}", "html_url": f"https://x/i/{n}", "user": {"login": author},
         "created_at": created, "closed_at": closed, "closed_by": {"login": closed_by} if closed_by else None,
         "labels": [{"name": x} for x in labels]}
    if is_pr:
        d["pull_request"] = {}
    return d


def st():
    return {"repo": "o/r", "login": ME, "default": "main", "channel": "8", "since": SINCE}


def bodies(items):
    return sorted(i["body"] for i in items)


def test_commits_skip_mine_and_old(monkeypatch):
    routes = {"repos/o/r/commits": [commit("abcdef123", "고침\n자세히", OTHER, NEW),
                                     commit("1111111", "내 것", ME, NEW),
                                     commit("2222222", "경계", OTHER, SINCE)]}
    monkeypatch.setattr(agent, "sh", fake_sh(routes))
    out = agent._activity(st(), SINCE)
    assert bodies(out) == ["main 커밋 abcdef1 고침"]
    assert out[0]["kind"] == "activity" and out[0]["who"] == OTHER


def test_commit_without_github_login_uses_git_name(monkeypatch):
    monkeypatch.setattr(agent, "sh", fake_sh({"repos/o/r/commits": [commit("abcdef123", "m", None, NEW)]}))
    assert agent._activity(st(), SINCE)[0]["who"] == "이름"


def test_pr_opened_merged_closed(monkeypatch):
    routes = {
        "repos/o/r/pulls?": [pr(1, OTHER, NEW),                       # 남이 열었음
                             pr(2, ME, NEW),                          # 내가 열었음: 제외
                             pr(3, OTHER, OLD, merged=NEW),           # 오래전 열림, 새로 머지
                             pr(4, OTHER, OLD, closed=NEW),           # 머지 없이 닫힘
                             pr(5, OTHER, OLD, closed=OLD)],          # 옛일
        "repos/o/r/pulls/3": {"merged_by": {"login": OTHER}},
    }
    monkeypatch.setattr(agent, "sh", fake_sh(routes))
    assert bodies(agent._activity(st(), SINCE)) == [
        "PR #1 열림: 제목1", "PR #3 머지됨: 제목3", "PR #4 닫힘: 제목4"]


def test_pr_merged_by_me_is_skipped(monkeypatch):
    routes = {"repos/o/r/pulls?": [pr(3, OTHER, OLD, merged=NEW)],
              "repos/o/r/pulls/3": {"merged_by": {"login": ME}}}
    monkeypatch.setattr(agent, "sh", fake_sh(routes))
    assert agent._activity(st(), SINCE) == []


def test_issues_open_close_skip_prs_channel_and_mine(monkeypatch):
    routes = {"repos/o/r/issues?": [
        issue(10, OTHER, NEW),
        issue(11, ME, NEW),
        issue(12, OTHER, NEW, is_pr=True),
        issue(13, OTHER, NEW, labels=["agent-channel"]),
        issue(14, ME, OLD, closed=NEW, closed_by=OTHER),
        issue(15, OTHER, OLD, closed=NEW, closed_by=ME)]}
    monkeypatch.setattr(agent, "sh", fake_sh(routes))
    assert bodies(agent._activity(st(), SINCE)) == ["이슈 #10 열림: 이슈10", "이슈 #14 닫힘: 이슈14"]


def test_api_call_budget(monkeypatch):
    s = fake_sh({"repos/o/r/commits": [], "repos/o/r/pulls?": [], "repos/o/r/issues?": []})
    monkeypatch.setattr(agent, "sh", s)
    agent._activity(st(), SINCE)
    assert len(s.calls) == 3


def test_one_source_failing_keeps_others(monkeypatch):
    base = fake_sh({"repos/o/r/commits": [commit("abcdef123", "m", OTHER, NEW)]})

    def flaky(*args, check=True):
        if "pulls?" in " ".join(args):
            raise SystemExit("실패")
        return base(*args, check=check)
    monkeypatch.setattr(agent, "sh", flaky)
    assert len(agent._activity(st(), SINCE)) == 1


def test_fetch_new_toggle(monkeypatch):
    monkeypatch.setattr(agent, "sh", fake_sh({"repos/o/r/commits": [commit("abcdef123", "m", OTHER, NEW)]}))
    assert [m["kind"] for m in agent._fetch_new(st())] == ["activity"]
    assert agent._fetch_new(st(), activity=False) == []


def test_format_activity_line():
    line = agent._format_msgs([{"kind": "activity", "who": OTHER, "body": "PR #1 열림: x", "url": "u", "num": "1", "t": NEW}], {})[0]
    assert line == f"[새 활동] {OTHER}: PR #1 열림: x (u)"


# ---------------------------------------------------------------- Stop 훅

@pytest.fixture
def hook(monkeypatch):
    monkeypatch.setenv("NCHALO_STOP_HOOK", "1")
    state = {"repo": "o/r", "login": ME, "default": "main", "channel": "8", "since": SINCE}
    saved = []
    monkeypatch.setattr(agent, "_load_state", lambda: state)
    monkeypatch.setattr(agent, "_save_state", lambda s: saved.append(dict(s)))

    def run(stdin, routes):
        monkeypatch.setattr(agent, "sh", fake_sh(routes))
        monkeypatch.setattr(agent.sys, "stdin", io.StringIO(stdin))
        agent.cmd_inbox(["--stop-hook", "--activity"])
    run.state, run.saved = state, saved
    return run


ROUTES = {"repos/o/r/commits": [commit("abcdef123", "고침", OTHER, NEW)]}


def test_stop_hook_active_is_silent(hook, capsys):
    hook('{"stop_hook_active": true}', ROUTES)
    assert capsys.readouterr().out == "" and hook.state["since"] == SINCE


def test_stop_hook_blocks_with_news(hook, capsys):
    hook("{}", ROUTES)
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "block"
    assert out["reason"].startswith(agent.STOP_REASON) and "abcdef1 고침" in out["reason"]
    assert hook.state["since"] == NEW and "stop_checked" in hook.state


def test_stop_hook_nothing_new(hook, capsys):
    hook("", {})
    assert capsys.readouterr().out == ""


def test_stop_hook_throttled(hook, capsys):
    hook.state["stop_checked"] = agent._time.time()
    hook("{}", ROUTES)
    assert capsys.readouterr().out == ""


def test_stop_hook_gh_failure_silent(hook, capsys, monkeypatch):
    def boom(*a, **k):
        raise SystemExit("gh 없음")
    monkeypatch.setattr(agent, "sh", boom)
    monkeypatch.setattr(agent.sys, "stdin", io.StringIO("{}"))
    agent.cmd_inbox(["--stop-hook", "--activity"])
    assert capsys.readouterr().out == ""


def test_stop_hook_bad_stdin_still_works(hook, capsys):
    hook("not json", ROUTES)
    assert json.loads(capsys.readouterr().out)["decision"] == "block"


def test_stop_hook_off_by_default(hook, capsys, monkeypatch):
    monkeypatch.delenv("NCHALO_STOP_HOOK")
    hook("{}", ROUTES)
    assert capsys.readouterr().out == ""
