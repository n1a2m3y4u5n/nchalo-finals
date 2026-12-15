"""이 PC 의 로컬 수집 파일(collect/citydata/YYYY-MM-DD.jsonl)을 Fly 수집기 볼륨으로 올린다.

- 파일을 gzip → base64 조각(15KB, exec 본문 한도)으로 나눠 Machines API exec 로 `collector.py b64put` 에 넘기고,
  마지막에 `b64commit NAME SHA256` 이 해시를 확인한 뒤 SQLite(obs·fcst, src='local')에 넣는다.
- 원본은 /data/imports/ 에 그대로 남는다. (code, fetched_at, src) 가 같으면 무시하므로 여러 번 돌려도 된다.
- 로컬 수집기는 멈추지 않는다. 쓰는 중인 마지막 줄(개행 없음)은 빼고 올린다.

    python -P collector/backfill.py                      # collect/citydata/*.jsonl 전부
    python -P collector/backfill.py --files 2026-11-24.jsonl
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flyapi  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHUNK = 15_000  # base64 문자 수(Machines exec 요청 본문 한도가 16~30KB 사이: 30KB 는 413)


def complete_bytes(p: Path) -> bytes:
    data = p.read_bytes()
    cut = data.rfind(b"\n")
    return data[: cut + 1] if cut >= 0 else b""


def upload(p: Path, src: str) -> dict:
    data = complete_bytes(p)
    if not data:
        return {"file": p.name, "skipped": "empty"}
    n_lines = data.count(b"\n")
    gz = gzip.compress(data, 9)
    sha = hashlib.sha256(gz).hexdigest()
    name = f"{src}-{p.stem}-{time.strftime('%Y%m%dT%H%M%S')}.jsonl.gz"
    b64 = base64.b64encode(gz).decode()
    parts = [b64[i:i + CHUNK] for i in range(0, len(b64), CHUNK)]
    for i, part in enumerate(parts):
        cmd = ["python", flyapi.collector_path(), "b64put", name, part] + (["--reset"] if i == 0 else [])
        res = flyapi.exec_cmd(cmd, timeout=60)
        if res.get("exit_code"):
            raise RuntimeError(f"b64put 실패 {i}: {res.get('stderr', '')[:300]}")
    res = flyapi.exec_cmd(["python", flyapi.collector_path(), "b64commit", name, sha, "--src", src], timeout=120)
    if res.get("exit_code"):
        raise RuntimeError(f"b64commit 실패: {res.get('stdout', '')[:300]} {res.get('stderr', '')[:300]}")
    out = json.loads((res.get("stdout") or "{}").strip().splitlines()[-1])
    out.pop("bytes", None)  # b64commit 의 bytes 는 gz 크기
    return {"file": p.name, "lines": n_lines, "raw_bytes": len(data), "gz_bytes": len(gz), "chunks": len(parts), **out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "collect" / "citydata"))
    ap.add_argument("--files", nargs="*", help="파일 이름(기본: *.jsonl 전부)")
    ap.add_argument("--src", default="local")
    a = ap.parse_args()
    d = Path(a.dir)
    files = [d / f for f in a.files] if a.files else sorted(d.glob("????-??-??.jsonl"))
    if not files:
        sys.exit(f"올릴 파일이 없습니다: {d}")
    for p in files:
        print(json.dumps(upload(p, a.src), ensure_ascii=False), flush=True)
    cov = json.loads(flyapi.exec_cmd(flyapi.local_get("/coverage")).get("stdout") or "{}")
    print(json.dumps({"period": cov.get("period"), "by_source": cov.get("by_source"), "rows": cov.get("rows")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
