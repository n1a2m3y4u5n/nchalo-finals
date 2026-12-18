"""퇴장 파동을 패키지에 넣는다(#688).

O6 퇴장 파동(engine.exitwave.plan_exit_waves)은 행사장을 4~8개 구역으로 나눠 구역마다 퇴장 시각을 정한다.
같은 퇴장 시각(release_offset_min)을 쓰는 구역 묶음을 '파동'이라 부르고, 1파 = 가장 먼저 나가는 묶음이다.

패키지마다 파동 하나를 배정한다.
  - 분산 배정(router.assign_dispersion)이 준 출발 지연(start_offset_min)을 파동 시각으로 바꾼다(겹쳐 더하지 않는다).
    첫 구간 출발 = 종료 시각 + 파동 지연. 중간 거점은 같은 만큼 옮기고, 마지막 거점의 출발(귀가 시각)은 그대로 두어
    막차 가드레일·동승 그룹 출발을 건드리지 않는다(마지막 거점 체류가 MIN_LAST_DWELL 분 아래로 줄면 그 파동은 못 쓴다).
  - 후보 파동은 분산 지연 범위(dispersion.OFFSETS, 0~40분) 안의 것만. 패키지끼리 같은 파동을 피하고, 그다음 지연 변화가 작은 쪽.
  - 늦은 파동(2파 이후)의 보상은 이미 있는 분산 보상(역혼잡통행료, pkg.pigouvian.discount_won)을 그대로 쓰고,
    그게 없으면 exitwave 의 늦은 구역 골목 쿠폰 금액을 쓴다. 새 보상 체계는 만들지 않는다.
  - 행사장 코드·종료 시각이 없는 행사, 행사 모드가 아닌 계획은 그대로 둔다.

파동별 N차로 정원 = 파동 구역 인원 합 × NCHALO_SHARE (가정). 예약할 때 이 정원이 차면 다음 파동으로 옮긴다(server/booking.py).
"""
from __future__ import annotations

import os
import re
import threading
from datetime import timedelta

from . import data, dispersion, geo

# 가정: 행사 관객 중 N차로로 예약해 퇴장 순서를 받는 몫. 파동 정원 = 그 파동 구역 인원 × 이 값.
NCHALO_SHARE = 0.03
MIN_WAVE_CAP = 4            # 파동 정원 하한(명) — 작은 행사에서도 한 일행은 받는다
MAX_WAVE_OFFSET = max(dispersion.OFFSETS)    # 분산 지연 범위(40분) 밖의 파동은 패키지에 쓰지 않는다
MIN_LAST_DWELL = 15         # 마지막 거점 최소 체류(분). 파동으로 늦게 출발해도 이만큼은 머문다
SECTIONS = 6                # /api/exit-waves·주최사 콘솔 기본값과 같다
ASSUMPTION = (f"파동별 N차로 정원 = 그 파동 구역 관객 × {NCHALO_SHARE:.0%} (N차로 예약 비율 가정). "
              "차면 다음 파동으로 옮긴다.")

_cache: dict[tuple, dict | None] = {}
_lock = threading.Lock()


def enabled() -> bool:
    return os.environ.get("NCHALO_EXIT_WAVE_PKG", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _plan(venue_code: str, attendance, end: str, event_id: str | None) -> dict | None:
    key = (venue_code, attendance, end, event_id)
    with _lock:
        if key in _cache:
            return _cache[key]
    try:
        from . import exitwave
        p = exitwave.plan_exit_waves(venue_code, attendance, end, SECTIONS, event_id=event_id)
    except Exception:       # 계산 실패 → 파동 없이 예전처럼
        p = None
    with _lock:
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = p
    return p


def waves_of(plan: dict) -> list[dict]:
    """구역을 퇴장 지연별로 묶은 파동 목록(1파부터)."""
    by: dict[int, dict] = {}
    for s in plan.get("sections") or []:
        off = int(s.get("release_offset_min") or 0)
        w = by.setdefault(off, {"offset_min": off, "leave_at": s.get("release_time"), "size": 0, "sections": [],
                                "coupon_won": 0})
        w["size"] += int(s.get("size") or 0)
        w["sections"].append(s.get("id"))
        w["coupon_won"] = max(w["coupon_won"], int((s.get("coupon") or {}).get("value_won") or 0))
    out = []
    for i, off in enumerate(sorted(by)):
        w = by[off]
        out.append({"wave": i + 1, **w, "capacity": max(MIN_WAVE_CAP, int(round(w["size"] * NCHALO_SHARE)))})
    return out


def schedule_for(event: dict) -> dict | None:
    """행사 하나의 파동 표. venue_code·종료 시각이 없으면 None."""
    if not event or not event.get("venue_code") or not event.get("end"):
        return None
    plan = _plan(event["venue_code"], event.get("attendance"), event["end"], event.get("id"))
    if not plan or not plan.get("sections"):
        return None
    st = plan.get("station") or {}
    red = (plan.get("reduction") or {}).get("queue_max_pct") or 0
    return {"end_time": plan.get("end_time") or event["end"], "station": st.get("name"),
            "less_crowded": bool(red > 0), "queue_max_cut_pct": red, "waves": waves_of(plan)}


def _body_stops(pkg: dict) -> list[int]:
    return [i for i, s in enumerate(pkg.get("stops") or []) if s.get("kind") != "home" and s.get("role") != "home"]


def _feasible(pkg: dict, delta: int) -> bool:
    idx = _body_stops(pkg)
    if len(idx) < 2:
        return delta == 0
    last = pkg["stops"][idx[-1]]
    try:
        dwell = geo.minutes_between(geo.parse_iso(last["arrive"]) + timedelta(minutes=delta), geo.parse_iso(last["depart"]))
    except (KeyError, TypeError, ValueError):
        return delta == 0
    return dwell >= MIN_LAST_DWELL


def shift(pkg: dict, delta: int) -> dict:
    """첫 출발~마지막 거점 도착을 delta 분 옮긴다. 마지막 거점 출발(귀가)과 귀가 이후는 그대로."""
    if not delta:
        return pkg
    idx = _body_stops(pkg)
    d = timedelta(minutes=delta)
    stops = [dict(s) for s in pkg["stops"]]
    for n, i in enumerate(idx):
        s = stops[i]
        if n > 0 and s.get("arrive"):
            s["arrive"] = geo.iso(geo.parse_iso(s["arrive"]) + d)
        if n < len(idx) - 1 and s.get("depart"):
            s["depart"] = geo.iso(geo.parse_iso(s["depart"]) + d)
        if n > 0 and s.get("arrive") and s.get("depart"):
            s["dwell_min"] = round(geo.minutes_between(geo.parse_iso(s["arrive"]), geo.parse_iso(s["depart"])), 1)
    return {**pkg, "stops": stops}


def _reward(pkg: dict, w: dict) -> int | None:
    if w["wave"] <= 1 or w["offset_min"] <= 0:
        return None
    pig = pkg.get("pigouvian") or {}
    won = int(pig.get("discount_won") or 0) if pig.get("applied") else 0
    return (won or int(w.get("coupon_won") or 0)) or None


def entry(pkg: dict, sch: dict, w: dict, moved_from: int | None = None) -> dict:
    out = {"wave": w["wave"], "leave_at": w["leave_at"], "offset_min": w["offset_min"], "wait_min": w["offset_min"],
           "station": sch.get("station"), "less_crowded": sch.get("less_crowded", False), "capacity": w["capacity"],
           "reward_won": _reward(pkg, w), "assumption": ASSUMPTION,
           "waves": [{k: x.get(k) for k in ("wave", "offset_min", "leave_at", "capacity", "coupon_won")} for x in sch["waves"]]}
    if moved_from:
        out["moved_from"] = moved_from
    return out


def _fix_text(pkg: dict, old: int, new: int) -> None:
    """분산 설명 속 'N분 늦게 출발'을 파동 지연으로 맞추고, 옛 지연 기준 혼잡 예측 문장은 뺀다."""
    disp = pkg.get("dispersion")
    if not isinstance(disp, dict) or old == new:
        return
    rep = (f"행사 종료 {new}분 늦게 출발" if new else "")
    why0 = disp.get("why") or ""
    why = re.sub(r",? ?행사 종료 \d+분 늦게 출발", (", " + rep) if rep else "", why0)
    pkg["dispersion"] = {**disp, "start_offset_min": new, "offset_before_wave": old, "why": why}
    ex = []
    for line in pkg.get("explain") or []:
        if line == why0:
            line = why
        elif "분 뒤 출발하면" in str(line) or "min later:" in str(line):
            continue
        ex.append(line)
    pkg["explain"] = ex


def _line(pkg: dict, ew: dict) -> str:
    t = geo.hhmm(geo.parse_iso(ew["leave_at"]))
    if (pkg.get("meta") or {}).get("lang") == "en":
        return f"Exit wave {ew['wave']}: leave the venue at {t}" + (f" ({ew['station']} less crowded)" if ew["less_crowded"] else "")
    s = f"퇴장 순서: {ew['wave']}번째 순서로 {t}에 나가요"
    if ew["less_crowded"] and ew.get("station"):
        s += f" ({ew['station']}역이 덜 붐벼요)"
    if ew.get("reward_won"):
        s += f". 늦게 나가는 분산 보상 {ew['reward_won']:,}원"
    return s


def apply_wave(pkg: dict, sch: dict, w: dict, moved_from: int | None = None) -> dict:
    """패키지에 파동 w 를 배정한다(시간표·설명·exit_wave)."""
    old = int((pkg.get("dispersion") or {}).get("start_offset_min") or 0)
    pkg = shift(dict(pkg), w["offset_min"] - old)
    _fix_text(pkg, old, w["offset_min"])
    ew = entry(pkg, sch, w, moved_from)
    pkg["exit_wave"] = ew
    pkg["explain"] = [x for x in (pkg.get("explain") or []) if not str(x).startswith(("퇴장 순서:", "Exit wave"))]
    ex = pkg["explain"]
    at = next((i for i, x in enumerate(ex) if str(x).startswith(("단품 합계", "Separately"))), len(ex))
    ex.insert(at, _line(pkg, ew))
    return pkg


def attach(packages: list[dict]) -> list[dict]:
    """행사 패키지들에 파동을 나눠 배정한다. 조건이 안 맞으면 입력 그대로."""
    if not packages or not enabled():
        return packages
    sch_by: dict = {}
    used: dict = {}
    out = []
    for pkg in packages:
        meta = pkg.get("meta") or {}
        ev_id = meta.get("event_id")
        if pkg.get("mode") != "event" or not ev_id:
            out.append(pkg)
            continue
        if ev_id not in sch_by:
            try:
                sch_by[ev_id] = schedule_for(data.event(ev_id))
            except (KeyError, TypeError, ValueError):
                sch_by[ev_id] = None
        sch = sch_by[ev_id]
        if not sch:
            out.append(pkg)
            continue
        old = int((pkg.get("dispersion") or {}).get("start_offset_min") or 0)
        seen = used.setdefault(ev_id, set())
        cands = [w for w in sch["waves"] if w["offset_min"] <= MAX_WAVE_OFFSET
                 and _feasible(pkg, w["offset_min"] - old)]
        if not cands:
            out.append(pkg)
            continue
        w = min(cands, key=lambda w: (w["wave"] in seen, abs(w["offset_min"] - old), -w["offset_min"]))
        seen.add(w["wave"])
        out.append(apply_wave(pkg, sch, w))
    return out
