"""귀가 지하철 구간 온디맨드 승급(#609 후속). plan 한 번에 카카오에 물을 수 있는 횟수가 정해져 있어(kakao_transit.PER_REQUEST)
나머지 패키지의 귀가 구간은 자체 라우터(source=local, 역 사이 직선)로 남는다. 그 패키지를 상세로 열거나 예약할 때
카카오 길찾기를 한 번 더 물어 실제 선로 모양(path)·역·시간으로 바꾸고 plans 행에 저장한다(예약은 그 저장본을 복사한다).

- 카카오 호출은 kakao_transit 의 30분 캐시(좌표 소수 3자리)를 거친다. 같은 구간 다시 열어도 호출 없음.
- 실패(한도·막힘·결과 없음)는 10분 동안 다시 묻지 않는다(키는 plan·패키지·집 좌표·시각).
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from engine import plan_extras

from . import kakao_transit

FAIL_TTL_S = 600
_fail: dict[tuple, float] = {}
_lock = threading.Lock()
_search = None


def _fetch():
    """카카오만 쓴다(ODsay 는 하루 10번뿐이라 온디맨드에 쓰지 않는다). 키가 없으면 None."""
    global _search
    if not kakao_transit.enabled():
        return None
    if _search is None:
        _search = kakao_transit.make_search()
    return _search


def upgrade_package(store: Any, plan_id: str, package_id: str, *, fetch=None) -> dict | None:
    """plans 행의 패키지 하나를 승급해 저장하고 그 패키지를 돌려준다. 승급할 게 없거나 못 했으면 있는 그대로(없으면 None)."""
    row = store.one("SELECT * FROM plans WHERE id=?", (plan_id,))
    if not row:
        return None
    pkgs = json.loads(row["packages_json"])
    pkg = next((x for x in pkgs if x.get("id") == package_id), None)
    if pkg is None:
        return None
    if not plan_extras.needs_home_upgrade(pkg):
        return pkg
    fetch = fetch or _fetch()
    if fetch is None:
        return pkg
    q = json.loads(row["request_json"])
    home = q.get("home") or {}
    fk = (plan_id, package_id, round(float(home.get("lat") or 0), 3), round(float(home.get("lng") or 0), 3), int(time.time() // 600))
    with _lock:
        if _fail.get(fk, 0) > time.time():
            return pkg
    try:
        done = plan_extras.upgrade_home(pkg, q, fetch)
    except Exception:  # noqa: BLE001 - 승급 실패로 상세·예약을 막지 않는다
        done = False
    if not done:
        with _lock:
            if len(_fail) > 2000:
                _fail.clear()
            _fail[fk] = time.time() + FAIL_TTL_S
        return pkg
    store.x("UPDATE plans SET packages_json=? WHERE id=?", (json.dumps(pkgs, ensure_ascii=False, default=str), plan_id))
    return pkg
