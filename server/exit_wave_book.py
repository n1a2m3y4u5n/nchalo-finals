"""예약 = 퇴장 파동 관리(#688).

계획(engine.exit_pkg)이 패키지마다 퇴장 파동(exit_wave)을 배정한다. 예약할 때 그 파동의 N차로 정원
(파동 구역 관객 × exit_pkg.NCHALO_SHARE, 가정)이 이미 찼으면 다음 파동으로 옮겨 예약하고, 파동별 인원을
exit_wave_bookings 표에 남긴다. 계획을 저장할 때도 같은 규칙으로 '다 찼어요 → 다음 순서'를 미리 표시한다.
SQL 은 모두 ? 자리표시자만 쓴다.
"""
from __future__ import annotations

import datetime as dt
import sqlite3

from engine import exit_pkg, geo

SCHEMA = ("CREATE TABLE IF NOT EXISTS exit_wave_bookings(booking_id TEXT PRIMARY KEY, event_id TEXT, wave INTEGER, "
          "leave_at TEXT, party INTEGER, capacity INTEGER, moved_from INTEGER, created_at TEXT)")
LIVE = ("(b.status IN ('confirmed','in_progress','completed') OR (b.status='pending_payment' AND b.created_at>=?))")


def loads(db: sqlite3.Connection, event_id: str, hold_from: str) -> dict[int, int]:
    """파동별 살아 있는 예약 인원 합."""
    rows = db.execute("SELECT w.wave, COALESCE(SUM(w.party), 0) n FROM exit_wave_bookings w "
                      "JOIN bookings b ON b.id=w.booking_id WHERE w.event_id=? AND " + LIVE + " GROUP BY w.wave",
                      (event_id, hold_from)).fetchall()
    return {int(r["wave"]): int(r["n"]) for r in rows}


def pick(ew: dict, party: int, load: dict[int, int]) -> tuple[dict | None, bool]:
    """배정 파동부터 정원이 남는 첫 파동. (파동, 모두 찼는지). 다 찼으면 원래 파동을 돌려준다."""
    waves = sorted(ew.get("waves") or [], key=lambda w: w["wave"])
    start = next((w for w in waves if w["wave"] == ew.get("wave")), None)
    if start is None:
        return None, False
    for w in waves:
        if w["wave"] < start["wave"]:
            continue
        if load.get(w["wave"], 0) + party <= int(w.get("capacity") or 0):
            return w, False
    return start, True


def _sch(ew: dict) -> dict:
    return {"station": ew.get("station"), "less_crowded": ew.get("less_crowded", False),
            "waves": [{**w, "sections": [], "size": 0} for w in ew.get("waves") or []]}


def note(pkg: dict, frm: int, to: dict) -> str:
    t = geo.hhmm(geo.parse_iso(to["leave_at"]))
    if (pkg.get("meta") or {}).get("lang") == "en":
        return f"Exit wave {frm} is full, moved to wave {to['wave']} ({t})"
    return f"{frm}번째 순서는 다 찼어요 → {to['wave']}번째 순서 {t}"


def place(pkg: dict, party: int, load: dict[int, int]) -> dict:
    """정원을 보고 패키지의 파동을 정한다(찼으면 다음 파동으로 옮기고 시간표·설명을 맞춘다)."""
    ew = pkg.get("exit_wave")
    if not isinstance(ew, dict) or not ew.get("waves"):
        return pkg
    w, full = pick(ew, party, load)
    if w is None:
        return pkg
    if w["wave"] == ew["wave"]:
        return {**pkg, "exit_wave": {**ew, "full": True}} if full else pkg
    frm = ew.get("moved_from") or ew["wave"]
    out = exit_pkg.apply_wave(pkg, _sch(ew), w, moved_from=frm)
    out["exit_wave"]["note"] = note(out, frm, w)
    return out


def mark_plan(db: sqlite3.Connection, event_id: str | None, packages: list, hold_from: str, party: int = 1) -> None:
    """계획 저장 전: 이미 찬 파동의 패키지를 다음 파동으로 옮겨 표시한다(목록 제자리 수정)."""
    if not event_id or not isinstance(packages, list) or not any(isinstance(p, dict) and p.get("exit_wave") for p in packages):
        return
    load = loads(db, event_id, hold_from)
    for i, p in enumerate(packages):
        if isinstance(p, dict) and p.get("exit_wave"):
            packages[i] = place(p, max(1, int(party or 1)), load)


def record(db: sqlite3.Connection, booking_id: str, event_id: str, ew: dict | None, party: int, t: str) -> None:
    if not isinstance(ew, dict) or not ew.get("wave"):
        return
    cap = next((w.get("capacity") for w in ew.get("waves") or [] if w["wave"] == ew["wave"]), ew.get("capacity"))
    db.execute("INSERT OR REPLACE INTO exit_wave_bookings(booking_id, event_id, wave, leave_at, party, capacity, moved_from, "
               "created_at) VALUES(?,?,?,?,?,?,?,?)",
               (booking_id, event_id, int(ew["wave"]), ew.get("leave_at"), int(party), cap, ew.get("moved_from"), t))


def summary(db: sqlite3.Connection, event_id: str, hold_from: str) -> list[dict]:
    """콘솔용: 파동별 예약 수·인원·정원."""
    rows = db.execute("SELECT w.wave, MIN(w.leave_at) leave_at, MAX(w.capacity) capacity, COUNT(*) bookings, "
                      "COALESCE(SUM(w.party), 0) people, COALESCE(SUM(CASE WHEN w.moved_from IS NOT NULL THEN 1 ELSE 0 END), 0) moved "
                      "FROM exit_wave_bookings w JOIN bookings b ON b.id=w.booking_id WHERE w.event_id=? AND " + LIVE +
                      " GROUP BY w.wave ORDER BY w.wave", (event_id, hold_from)).fetchall()
    return [{"wave": r["wave"], "leave_at": r["leave_at"], "capacity": r["capacity"], "bookings": r["bookings"],
             "people": r["people"], "moved_in": r["moved"]} for r in rows]


def hold_from(now_t: dt.datetime, hold_min: int) -> str:
    return (now_t - dt.timedelta(minutes=hold_min)).isoformat()
