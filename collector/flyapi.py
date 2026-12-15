"""nchalo-collector 를 Fly HTTP API 로 배포·점검한다(이 PC 에서는 flyctl.exe 가 애플리케이션 제어 정책으로 막힘).

주의(2026-11-24 14:15 이후): 오케스트레이터 지시로 이 스크립트로 Fly 를 바꾸지 않는다. 배포는 GitHub Actions
`.github/workflows/deploy-collector.yml` 로 한다. 첫 배포 기록과 비상용으로만 남긴다(README "지금 Fly 에 있는 것").

인증: 환경변수 FLY_API_TOKEN(있으면) 또는 ~/.fly/config.yml 의 사용자 토큰(fo1_)으로 GraphQL 을 부르고,
Machines API 용으로 이 앱에만 쓰는 deploy 토큰(2시간)을 그때그때 발급받아 메모리에만 둔다. 토큰은 출력·저장하지 않는다.

    python -P collector/flyapi.py deploy           앱·IP·볼륨·머신 생성 또는 갱신(collector.py·places.json 을 files 로 주입)
    python -P collector/flyapi.py secrets          환경변수 SEOUL_API_KEY 를 앱 secret 으로 설정(값은 출력하지 않음)
    python -P collector/flyapi.py status           머신 상태·체크
    python -P collector/flyapi.py health|coverage  머신 안에서 localhost:8080 호출(exec)
    python -P collector/flyapi.py exec -- CMD...   머신 안에서 명령 실행
    python -P collector/flyapi.py logs             최근 로그
    python -P collector/flyapi.py stop|start       머신 정지·시작(수집 중단·재개)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

APP = "nchalo-collector"
ORG = "personal"
REGION = "nrt"
VOLUME = "nchalo_data"
VOLUME_GB = 3
IMAGE = "python:3.12-slim"
MACHINE_NAME = "collector-1"
CODE_DIR = "/srv/collector"  # Dockerfile 과 같은 경로
HERE = Path(__file__).resolve().parent
GQL = "https://api.fly.io/graphql"
MACH = "https://api.machines.dev/v1"

ENV = {
    "NCHALO_DATA_DIR": "/data",
    "PORT": "8080",
    "FAST_INTERVAL_SEC": "600",
    "SLOW_INTERVAL_SEC": "1200",
    "MAX_BACKOFF_FACTOR": "8",
    "PYTHONUNBUFFERED": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
}

_tok: dict[str, str] = {}


def _user_token() -> str:
    t = os.environ.get("FLY_API_TOKEN", "").strip()
    if t:
        return t
    cfg = (Path.home() / ".fly" / "config.yml").read_text(encoding="utf-8")
    m = re.search(r"^access_token:\s*(.+)$", cfg, re.M)
    if not m:
        sys.exit("~/.fly/config.yml 에 access_token 이 없습니다 (fly auth login 필요)")
    parts = [p.strip() for p in m.group(1).strip().strip('"').split(",")]
    fo = [p for p in parts if p.startswith("fo1_")]
    return fo[0] if fo else ",".join(parts)


def _auth(t: str) -> dict:
    if t.startswith("FlyV1 ") or t.startswith("Bearer "):
        return {"Authorization": t}
    return {"Authorization": ("FlyV1 " + t) if t.startswith("fm") else ("Bearer " + t)}


def gql(query: str, variables: dict | None = None, token: str | None = None) -> dict:
    r = httpx.post(GQL, json={"query": query, "variables": variables or {}}, headers=_auth(token or _user_token()),
                   timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(json.dumps(body["errors"], ensure_ascii=False)[:500])
    return body["data"]


def org_id() -> str:
    for n in gql("query { organizations { nodes { id slug } } }")["organizations"]["nodes"]:
        if n["slug"] == ORG:
            return n["id"]
    sys.exit(f"org {ORG} 없음")


def app_info() -> dict | None:
    try:
        return gql("query($n:String!){ app(name:$n){ id name status } }", {"n": APP})["app"]
    except RuntimeError as e:
        if "Could not find App" in str(e):
            return None
        raise


def app_ips() -> dict:
    return gql("query($n:String!){ app(name:$n){ ipAddresses { nodes { address type } } sharedIpAddress } }",
               {"n": APP}, token=machines_token())["app"]


def _mint(profile: str, expiry: str, params: dict | None = None) -> str:
    i = {"name": f"{APP}-cli-{profile}-{int(time.time())}", "organizationId": org_id(), "profile": profile,
         "expiry": expiry}
    if params:
        i["profileParams"] = params
    d = gql("mutation($i: CreateLimitedAccessTokenInput!){ createLimitedAccessToken(input:$i){ "
            "limitedAccessToken { tokenHeader } } }", {"i": i})
    return d["createLimitedAccessToken"]["limitedAccessToken"]["tokenHeader"]


def machines_token() -> str:
    """Machines API·앱 GraphQL 용 이 앱 전용 deploy 토큰(2시간). 메모리에만 둔다."""
    if "m" in _tok:
        return _tok["m"]
    env = os.environ.get("FLY_API_TOKEN", "").strip()
    if env.startswith("FlyV1 ") or env.startswith("fm2_"):
        _tok["m"] = env
        return env
    app = app_info()
    if not app:
        sys.exit("앱이 아직 없습니다. deploy 를 먼저 실행하세요")
    _tok["m"] = _mint("deploy", "2h", {"app_id": app["id"]})
    return _tok["m"]


def mapi(method: str, path: str, body: dict | None = None, timeout: float = 90, ok=(200, 201, 202)) -> httpx.Response:
    r = httpx.request(method, MACH + path, json=body, headers=_auth(machines_token()), timeout=timeout)
    if r.status_code not in ok:
        raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:400]}")
    return r


# --------------------------------------------------------------------------- 구성
def files_payload() -> list[dict]:
    out = []
    for name in ("collector.py", "places.json"):
        data = (HERE / name).read_bytes()
        out.append({"guest_path": f"{CODE_DIR}/{name}", "raw_value": base64.b64encode(data).decode()})
    return out


_path_cache: dict[str, str] = {}


def collector_path() -> str:
    """머신 안 collector.py 경로. 이미지 배포(/srv/collector)와 첫 API 배포(/app) 둘 다 지원."""
    if "p" not in _path_cache:
        res = exec_cmd(["python", "-c", "import os;print('/srv/collector/collector.py' if "
                        "os.path.exists('/srv/collector/collector.py') else '/app/collector.py')"], timeout=30)
        _path_cache["p"] = (res.get("stdout") or "/app/collector.py").strip()
    return _path_cache["p"]


def machine_config(volume_id: str, autostop="off") -> dict:
    return {
        "image": IMAGE,
        "env": ENV,
        "files": files_payload(),
        "init": {"cmd": ["python", "-u", f"{CODE_DIR}/collector.py", "serve"]},
        "guest": {"cpu_kind": "shared", "cpus": 1, "memory_mb": 256},
        "mounts": [{"volume": volume_id, "path": "/data"}],
        "restart": {"policy": "always"},
        "auto_destroy": False,
        "services": [{
            "protocol": "tcp", "internal_port": 8080,
            "autostop": autostop, "autostart": True, "min_machines_running": 1,
            "ports": [{"port": 80, "handlers": ["http"], "force_https": True},
                      {"port": 443, "handlers": ["tls", "http"]}],
            "checks": [{"type": "http", "interval": "30s", "timeout": "5s", "grace_period": "30s",
                        "method": "GET", "path": "/health"}],
        }],
        "metadata": {"fly_platform_version": "v2", "fly_process_group": "app", "nchalo": "collector"},
    }


# --------------------------------------------------------------------------- 명령
def ensure_app() -> dict:
    app = app_info()
    if app:
        print(f"app {APP} 있음 (status={app['status']})")
        return app
    # 앱 생성만 조직 단위 토큰(1시간)이 필요하다. 이후는 앱 전용 deploy 토큰을 쓴다.
    org_tok = _mint("deploy_organization", "1h")
    r = httpx.post(MACH + "/apps", json={"app_name": APP, "org_slug": ORG}, headers=_auth(org_tok), timeout=60)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"create app -> {r.status_code} {r.text[:300]}")
    print(f"app {APP} 생성")
    return app_info() or {}


def ensure_ips() -> None:
    app = app_ips() or {}
    have = {n["type"] for n in (app.get("ipAddresses") or {}).get("nodes", [])}
    if app.get("sharedIpAddress"):
        have.add("shared_v4")
    for typ in ("v6", "shared_v4"):
        if typ in have:
            continue
        gql("mutation($i: AllocateIPAddressInput!){ allocateIpAddress(input:$i){ app { name } } }",
            {"i": {"appId": APP, "type": typ}}, token=machines_token())
        print(f"IP {typ} 할당")


def ensure_volume() -> str:
    vols = [v for v in mapi("GET", f"/apps/{APP}/volumes").json() if v.get("state") not in ("destroyed", "pending_destroy")]
    for v in vols:
        if v["name"] == VOLUME:
            print(f"volume {VOLUME} 있음 ({v['id']}, {v['size_gb']}GB, {v['region']})")
            return v["id"]
    v = mapi("POST", f"/apps/{APP}/volumes", {"name": VOLUME, "region": REGION, "size_gb": VOLUME_GB,
                                              "encrypted": True}).json()
    print(f"volume {VOLUME} 생성 ({v['id']}, {VOLUME_GB}GB)")
    return v["id"]


def list_machines() -> list[dict]:
    return mapi("GET", f"/apps/{APP}/machines").json()


def the_machine() -> dict:
    ms = [m for m in list_machines() if m.get("state") != "destroyed"]
    if not ms:
        sys.exit("머신이 없습니다. deploy 를 먼저 실행하세요")
    return ms[0]


def wait_started(mid: str, instance_id: str | None = None) -> None:
    q = "state=started&timeout=60" + (f"&instance_id={instance_id}" if instance_id else "")
    try:
        mapi("GET", f"/apps/{APP}/machines/{mid}/wait?{q}", timeout=90)
        print("machine started")
    except RuntimeError as e:
        print("wait:", e)


def cmd_deploy(_a) -> None:
    ensure_app()
    ensure_ips()
    vol = ensure_volume()
    ms = [m for m in list_machines() if m.get("state") != "destroyed"]
    for autostop in ("off", False):
        cfg = machine_config(vol, autostop)
        try:
            if ms:
                m = ms[0]
                r = mapi("POST", f"/apps/{APP}/machines/{m['id']}", {"config": cfg, "region": REGION}).json()
                print(f"machine {r['id']} 갱신")
            else:
                r = mapi("POST", f"/apps/{APP}/machines", {"name": MACHINE_NAME, "region": REGION, "config": cfg}).json()
                print(f"machine {r['id']} 생성")
            wait_started(r["id"], r.get("instance_id"))
            return
        except RuntimeError as e:
            if autostop == "off" and "autostop" in str(e):
                print("autostop 문자열 거부 → false 로 재시도")
                continue
            raise


def cmd_secrets(_a) -> None:
    val = os.environ.get("SEOUL_API_KEY", "").strip()
    if not val:
        sys.exit("환경변수 SEOUL_API_KEY 가 없습니다")
    gql("mutation($i: SetSecretsInput!){ setSecrets(input:$i){ app { name } } }",
        {"i": {"appId": APP, "secrets": [{"key": "SEOUL_API_KEY", "value": val}]}}, token=machines_token())
    print("secret SEOUL_API_KEY 설정됨 (값은 출력하지 않음)")


def cmd_status(_a) -> None:
    for m in list_machines():
        print(json.dumps({k: m.get(k) for k in ("id", "name", "state", "region", "instance_id", "private_ip",
                                                "updated_at")}, ensure_ascii=False))
        for c in m.get("checks") or []:
            print("  check", c.get("name"), c.get("status"), (c.get("output") or "")[:120])
    app = app_ips() or {}
    print("ips:", [n["address"] for n in (app.get("ipAddresses") or {}).get("nodes", [])], app.get("sharedIpAddress"))


def exec_cmd(command: list[str], timeout: int = 60) -> dict:
    m = the_machine()
    r = mapi("POST", f"/apps/{APP}/machines/{m['id']}/exec", {"command": command, "timeout": timeout},
             timeout=timeout + 30)
    return r.json()


def _print_exec(res: dict) -> None:
    sys.stdout.write(res.get("stdout") or "")
    if res.get("stderr"):
        sys.stderr.write(res["stderr"])
    if res.get("exit_code"):
        print(f"(exit {res['exit_code']})")


def local_get(path: str) -> list[str]:
    return ["python", "-c", "import sys,urllib.request;sys.stdout.write(urllib.request.urlopen("
            f"'http://127.0.0.1:8080{path}',timeout=30).read().decode())"]


def cmd_exec(a) -> None:
    _print_exec(exec_cmd(a.command, a.timeout))


def cmd_get(a) -> None:
    path = {"health": "/health", "coverage": "/coverage"}.get(a.cmd, a.path if hasattr(a, "path") else "/health")
    res = exec_cmd(local_get(path))
    try:
        print(json.dumps(json.loads(res.get("stdout") or "{}"), ensure_ascii=False, indent=1))
    except ValueError:
        _print_exec(res)


def cmd_logs(a) -> None:
    m = the_machine()
    url = f"https://api.fly.io/api/v1/apps/{APP}/logs"
    r = httpx.get(url, params={"instance": m["id"]}, headers=_auth(machines_token()), timeout=60)
    if r.status_code != 200:
        print("logs", r.status_code, r.text[:300])
        return
    for e in (r.json().get("data") or [])[-a.n:]:
        at = e.get("attributes") or {}
        print(at.get("timestamp"), (at.get("message") or "").rstrip())


def cmd_stop(_a) -> None:
    m = the_machine()
    mapi("POST", f"/apps/{APP}/machines/{m['id']}/stop", {})
    print(f"machine {m['id']} stop 요청 (restart policy=always 라도 수동 stop 은 유지된다)")


def cmd_start(_a) -> None:
    m = the_machine()
    mapi("POST", f"/apps/{APP}/machines/{m['id']}/start", {})
    print(f"machine {m['id']} start 요청")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("deploy", "secrets", "status", "health", "coverage", "stop", "start"):
        sub.add_parser(name)
    s = sub.add_parser("get")
    s.add_argument("path")
    s = sub.add_parser("logs")
    s.add_argument("-n", type=int, default=60)
    s = sub.add_parser("exec")
    s.add_argument("--timeout", type=int, default=60)
    s.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    if a.cmd == "exec" and a.command and a.command[0] == "--":
        a.command = a.command[1:]
    {"deploy": cmd_deploy, "secrets": cmd_secrets, "status": cmd_status, "health": cmd_get, "coverage": cmd_get,
     "get": cmd_get, "exec": cmd_exec, "logs": cmd_logs, "stop": cmd_stop, "start": cmd_start}[a.cmd](a)


if __name__ == "__main__":
    main()
