"""예약 뒤 시간 변경 요청 (#670): 손님이 가게 사장님에게 "도착을 30분 늦춰도 될까요?"를 보내고, 사장님이 수락·거절한다.

예약 자체(코스·가격·막차·다른 가게 시각)는 바꾸지 않는다. 요청과 답만 남긴다. 그래서 수락돼도 다음 일정과 막차는 그대로이고,
화면은 그 사실을 함께 알린다. 가게별로 따로 묻는다(한 요청 = 한 가게 한 번).

  POST /api/bookings/{booking_id}/change-requests   {stop_index, minutes, note?}  손님(내 예약만). 같은 가게에 기다리는 요청이 있으면 새 요청이 대신한다.
  GET  /api/bookings/{booking_id}/change-requests                                   손님: 이 예약의 요청 목록(최근 것부터)
  GET  /api/shop/change-requests                                                    사장님: 이 가게에 온 요청(기다리는 것 먼저)
  POST /api/shop/change-requests/{request_id}       {accept}                        사장님: 수락·거절(한 번만)

minutes: -60~120, 5분 단위, 0 아님(음수 = 당기기). 체크인한 가게, 취소·완료된 예약, 가게가 없는 정거장(공연장·집)은 요청할 수 없다.
데모 사장님 로그인은 시연 행사 예약만 본다(체크인과 같은 규칙).
"""
from __future__ import annotations

import datetime as dt
import secrets
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from .booking import (Store, booking_doc, err, is_demo_auth, iso, now, owned_booking, parse_t, public_base,
                      require_shop)
from .jsonutil import ok

TABLE = ("CREATE TABLE IF NOT EXISTS change_requests(id TEXT PRIMARY KEY, booking_id TEXT, shop_id TEXT, "
         "stop_index INTEGER, minutes INTEGER, eta TEXT, want_at TEXT, note TEXT, status TEXT, "
         "created_at TEXT, answered_at TEXT)")
MIN_SHIFT, MAX_SHIFT, STEP = -60, 120, 5
NOTE_MAX = 100


class ChangeBody(BaseModel):
    stop_index: int
    minutes: int = Field(ge=MIN_SHIFT, le=MAX_SHIFT)
    note: str | None = Field(default=None, max_length=NOTE_MAX)


class AnswerBody(BaseModel):
    accept: bool


def _doc(r: Any) -> dict:
    return {"request_id": r["id"], "booking_id": r["booking_id"], "shop_id": r["shop_id"], "stop_index": r["stop_index"],
            "minutes": r["minutes"], "eta": r["eta"], "want_at": r["want_at"], "note": r["note"], "status": r["status"],
            "created_at": r["created_at"], "answered_at": r["answered_at"]}


def register_change_routes(app: FastAPI, store: Store) -> None:
    store.x(TABLE)

    @app.post("/api/bookings/{booking_id}/change-requests", status_code=201)
    def ask(booking_id: str, body: ChangeBody, request: Request):
        b = owned_booking(store, request, booking_id)
        if b["status"] not in ("confirmed", "in_progress"):
            raise err(409, "not_changeable", "결제를 마친 진행 전·진행 중 예약만 시간을 바꿔 달라고 할 수 있어요.")
        if body.minutes == 0 or body.minutes % STEP:
            raise err(400, "bad_minutes", "5분 단위로, 0분이 아닌 시간을 골라 주세요.")
        pkg = booking_doc(store, b, public_base(request))["package"]   # 출발 배정이 있으면 옮긴 시각 기준
        stop = next((s for s in pkg.get("stops") or [] if s.get("index") == body.stop_index), None)
        if not stop or not stop.get("shop_id"):
            raise err(404, "no_shop", "그 일정에는 시간을 물어볼 가게가 없어요.")
        if store.one("SELECT 1 FROM checkins WHERE booking_id=? AND stop_index=?", (booking_id, body.stop_index)):
            raise err(409, "already_checked_in", "이미 체크인한 가게예요.")
        eta = parse_t(stop.get("eta") or stop.get("arrive"))
        want = iso(eta + dt.timedelta(minutes=body.minutes)) if eta else None
        t = iso(now())
        rid = "cr_" + secrets.token_urlsafe(9)
        note = (body.note or "").strip() or None
        store.tx([
            ("UPDATE change_requests SET status='replaced', answered_at=? WHERE booking_id=? AND stop_index=? AND status='pending'",
             (t, booking_id, body.stop_index)),
            ("INSERT INTO change_requests(id, booking_id, shop_id, stop_index, minutes, eta, want_at, note, status, created_at) "
             "VALUES(?,?,?,?,?,?,?,?,?,?)",
             (rid, booking_id, stop["shop_id"], body.stop_index, body.minutes, iso(eta) if eta else None, want, note, "pending", t)),
        ])
        store.audit(b["session_id"], "change.ask", {"booking_id": booking_id, "stop_index": body.stop_index, "minutes": body.minutes})
        return ok(_doc(store.one("SELECT * FROM change_requests WHERE id=?", (rid,))), status_code=201)

    @app.get("/api/bookings/{booking_id}/change-requests")
    def mine(booking_id: str, request: Request):
        owned_booking(store, request, booking_id)
        rows = store.q("SELECT * FROM change_requests WHERE booking_id=? ORDER BY created_at DESC", (booking_id,))
        return ok({"requests": [_doc(r) for r in rows]})

    def shop_rows(shop: Any, request: Request) -> list:
        sql = ("SELECT c.*, b.code, b.nickname, b.party_size, b.event_id FROM change_requests c JOIN bookings b ON b.id=c.booking_id "
               "WHERE c.shop_id=? AND c.status != 'replaced' AND b.status IN ('confirmed','in_progress','completed')")
        if is_demo_auth(store, request, "shop"):
            sql += " AND EXISTS(SELECT 1 FROM events e WHERE e.id=b.event_id AND e.is_demo=1)"
        return store.q(sql + " ORDER BY (c.status='pending') DESC, c.created_at DESC", (shop["id"],))

    @app.get("/api/shop/change-requests")
    def for_shop(request: Request):
        shop = require_shop(store, request)
        return ok({"requests": [{**_doc(r), "code": r["code"], "nickname": r["nickname"], "party_size": r["party_size"]}
                                for r in shop_rows(shop, request)]})

    @app.post("/api/shop/change-requests/{request_id}")
    def answer(request_id: str, body: AnswerBody, request: Request):
        shop = require_shop(store, request)
        r = next((x for x in shop_rows(shop, request) if x["id"] == request_id), None)
        if not r:
            raise err(404, "not_found", "요청을 찾을 수 없어요.")
        if r["status"] != "pending":
            raise err(409, "already_answered", "이미 답한 요청이에요.", answer=r["status"])
        t = iso(now())
        store.x("UPDATE change_requests SET status=?, answered_at=? WHERE id=? AND status='pending'",
                ("accepted" if body.accept else "declined", t, request_id))
        store.audit(f"shop:{shop['id']}", "change.answer", {"request_id": request_id, "accept": body.accept})
        return ok(_doc(store.one("SELECT * FROM change_requests WHERE id=?", (request_id,))))
