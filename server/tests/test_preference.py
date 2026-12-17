"""취향 모델 연결(#127): ml.prefer 가 없어도 동작, 순서만 바꿈, 노출 기록, 요청당 choice 한 번, 후기, 가상 일행 시연.

ml.prefer 대신 #110 규격을 따르는 작은 가짜 함수를 쓴다(ml/ 은 건드리지 않는다).
"""
from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402

from server import preference as pref_mod  # noqa: E402
from server.main import create_app  # noqa: E402
from server.tests.test_booking import client, demo, org  # noqa: E402


class StubPrefer:
    """업종별 가중치 mu 를 선택·후기로 올리는 가짜 모델. 호출 기록을 남긴다."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, req: dict) -> dict:
        self.calls.append(json.loads(json.dumps(req)))
        op = req.get("op")
        if op == "new_user":
            return {"user": {"model_version": "stub-1", "prefs": req.get("prefs") or [], "mu": {}, "n_choices": 0, "n_reviews": 0}}
        user = json.loads(json.dumps(req.get("user") or {"mu": {}, "n_choices": 0, "n_reviews": 0}))
        if op == "rank":
            cs = req["courses"]
            sc = [sum(user["mu"].get(i["poi_kind"], 0.0) for i in c["items"]) / max(len(c["items"]), 1) for c in cs]
            order = sorted(range(len(cs)), key=lambda i: (-sc[i], i))[:req.get("k", 3)]
            return {"model_version": "stub-1", "order": order, "ids": [cs[i]["id"] for i in order], "scores": sc,
                    "explore": {"slot": len(order) - 1, "method": "uniform", "course": order[-1], "eligible": 1, "propensity": 1.0}}
        if op == "choice":
            ch = req.get("chosen")
            if ch is not None:
                for it in req["courses"][ch]["items"]:
                    user["mu"][it["poi_kind"]] = user["mu"].get(it["poi_kind"], 0.0) + 1.0
            user["n_choices"] += 1
            return {"user": user}
        if op == "review":
            k = req["item"]["poi_kind"]
            user["mu"][k] = user["mu"].get(k, 0.0) + (1.0 if req["liked"] else -1.0)
            user["n_reviews"] += 1
            st = dict(req.get("items_state") or {})
            st[req["item"]["id"]] = {"n": st.get(req["item"]["id"], {"n": 0})["n"] + 1}
            return {"user": user, "items_state": st}
        return {"error": {"code": "bad_request", "message": f"모르는 op: {op}"}}

    def ops(self, op: str) -> list[dict]:
        return [c for c in self.calls if c.get("op") == op]


@pytest.fixture(scope="module")
def app():
    return create_app()


@pytest.fixture()
def stub(app):
    s = StubPrefer()
    app.state.preference.prefer_fn = s
    yield s
    app.state.preference.prefer_fn = None


def plan_body(event_id, **extra):
    return {"area": "jamsil", "mode": "event", "event_id": event_id, "party_size": 2, **extra}


def new_event(app):
    o, d = demo(app)
    return o, d["event_id"]


def ids(plan):
    return [p["id"] for p in plan["packages"]]


def test_absent_ml_degrades(app, monkeypatch):
    """ml.prefer 가 없으면 기능이 꺼진다: preference=null, 엔진 순서, explain·seed 는 안내만."""
    svc = app.state.preference
    monkeypatch.setattr(pref_mod, "load_prefer", lambda: None)
    svc.prefer_fn = None
    o, eid = new_event(app)
    c = client(app)
    c.post("/api/session", json={})
    r = c.post("/api/plan?k=3", json=plan_body(eid))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["preference"] is None and body["packages"] and body["plan_id"].startswith("p_")
    ex = c.get("/api/preference/explain").json()
    assert ex["enabled"] is False and ex["shown_order"] == []
    assert o.post("/api/demo/preference-seed").status_code == 503
    assert not app.state.booking_store.q("SELECT 1 FROM pref_exposures")


def test_rank_only_reorders_and_logs_exposure(app, stub):
    o, eid = new_event(app)
    base = client(app).post("/api/plan?k=3", json=plan_body(eid)).json()   # 세션 없음 → 엔진 순서 그대로
    assert base["preference"]["applied"] is False and base["preference"]["reason"] == "no_session"
    engine_ids = ids(base)
    assert len(engine_ids) >= 2

    c = client(app)
    sid = c.post("/api/session", json={}).json()["session_id"]
    svc = app.state.preference
    # 엔진 마지막 후보에 있는 업종을 크게 좋아하는 일행 → 순서가 바뀌어야 한다
    last_kinds = pref_mod.kinds_of_raw(next(p for p in base["packages"] if p["id"] == engine_ids[-1]))
    first_kinds = pref_mod.kinds_of_raw(next(p for p in base["packages"] if p["id"] == engine_ids[0]))
    liked = next((k for k in last_kinds if k not in first_kinds), None)
    assert liked, "시험 전제: 마지막 후보에만 있는 업종이 있어야 한다"
    svc.put_user(sid, {"model_version": "stub-1", "mu": {liked: 9.0}, "n_choices": 0, "n_reviews": 0})
    r = c.post("/api/plan?k=3", json=plan_body(eid)).json()
    assert sorted(ids(r)) == sorted(engine_ids)                     # 후보를 더하거나 빼지 않는다
    assert ids(r) != engine_ids and r["packages"][0]["id"] != engine_ids[0]
    pf = r["preference"]
    assert pf["applied"] is True and pf["model_version"] == "stub-1" and pf["explore_slot"] == len(engine_ids) - 1
    assert pf["request_id"] == r["plan_id"]
    # 저장된 plan 도 보여 준 순서 그대로(예약이 이 순서를 본다)
    assert ids(c.get(f"/api/plans/{r['plan_id']}").json()) == ids(r)
    row = app.state.booking_store.one("SELECT * FROM pref_exposures WHERE request_id=?", (r["plan_id"],))
    assert row["party_key"] == sid and row["event_id"] == eid and row["policy_version"] == "stub-1"
    assert json.loads(row["feasible_ids"]) == engine_ids and json.loads(row["shown_order"]) == ids(r)
    assert json.loads(row["explore"])["propensity"] == 1.0 and row["shown_at"]
    # stop 의 id 는 ref 다(엔진 패키지 stop 에는 id 가 없다)
    asked = stub.ops("rank")[-1]
    refs = {s["ref"] for p in base["packages"] for s in p["stops"] if s.get("poi_kind")}
    assert {i["id"] for c_ in asked["courses"] for i in c_["items"]} <= refs
    # 설명: 엔진 순서와 취향 반영 순서
    ex = c.get("/api/preference/explain").json()
    assert ex["enabled"] and ex["changed"] and [x["id"] for x in ex["baseline_order"]] == engine_ids
    assert [x["id"] for x in ex["shown_order"]] == ids(r)
    assert ex["top_features"][0]["feature"] == liked and ex["party"]["virtual"] is False


def test_model_error_falls_back(app):
    svc = app.state.preference
    svc.prefer_fn = lambda req: {"error": {"code": "internal", "message": "x"}}
    try:
        o, eid = new_event(app)
        c = client(app)
        c.post("/api/session", json={})
        r = c.post("/api/plan?k=3", json=plan_body(eid)).json()
        assert r["preference"]["applied"] is False and r["preference"]["reason"] == "model_error" and r["packages"]
    finally:
        svc.prefer_fn = None


def book_pay(c, plan, package_id, party=2):
    r = c.post("/api/bookings", json={"plan_id": plan["plan_id"], "package_id": package_id, "party_size": party, "nickname": "가상"})
    assert r.status_code == 201, r.text
    b = r.json()
    p = c.post(f"/api/bookings/{b['booking_id']}/pay", json={"method": "virtual"})
    assert p.status_code == 200 and p.json()["status"] == "confirmed"
    return p.json()


def test_choice_once_per_request(app, stub):
    o, eid = new_event(app)
    c = client(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=3", json=plan_body(eid)).json()
    assert plan["preference"]["applied"]
    pick = plan["packages"][1]["id"]
    book_pay(c, plan, pick)
    ch = stub.ops("choice")
    assert len(ch) == 1 and ch[0]["chosen"] == 1                     # 보여 준 순서 기준 번호
    assert [x["id"] for x in ch[0]["courses"]] == ids(plan)          # 노출된 그대로
    # 같은 요청(plan)으로 다시 예약·결제해도, 결제를 또 눌러도 choice 는 한 번
    b2 = book_pay(c, plan, plan["packages"][0]["id"])
    assert c.post(f"/api/bookings/{b2['booking_id']}/pay", json={}).status_code == 200
    assert len(stub.ops("choice")) == 1
    # 이미 고른 요청에 "고르지 않음"을 보내도 반영하지 않는다
    r = c.post(f"/api/plans/{plan['plan_id']}/none")
    assert r.status_code == 200 and r.json()["recorded"] is False
    # 다른 요청: 명시적 "다 별로"는 chosen=null 로 한 번만
    plan2 = c.post("/api/plan?k=3", json=plan_body(eid, prefs=["술"])).json()
    assert c.post(f"/api/plans/{plan2['plan_id']}/none").json()["recorded"] is True
    assert c.post(f"/api/plans/{plan2['plan_id']}/none").json()["recorded"] is False
    assert [x["chosen"] for x in stub.ops("choice")] == [1, None]
    # 남의 요청에는 보낼 수 없다
    other = client(app)
    other.post("/api/session", json={})
    assert other.post(f"/api/plans/{plan2['plan_id']}/none").status_code == 404


def test_review_after_checkin_once(app, stub):
    o, eid = new_event(app)
    c = client(app)
    c.post("/api/session", json={})
    plan = c.post("/api/plan?k=3", json=plan_body(eid)).json()
    pkg = next(p for p in plan["packages"] if any(s.get("kind") == "alley" for s in p["stops"]))
    b = book_pay(c, plan, pkg["id"])
    assert c.post("/api/reviews", json={"booking_id": b["booking_id"], "stop_index": 0, "liked": True}).status_code == 409  # 아직 안 감
    live = o.get(f"/api/organizer/live?event_id={eid}").json()
    pins = {s["shop_id"]: s["pin"] for s in live["shops"]}
    shop = client(app)
    stop0 = b["package"]["stops"][0]
    assert shop.post("/api/shop/login", json={"shop_id": stop0["shop_id"], "pin": pins[stop0["shop_id"]]}).status_code == 200
    assert shop.post("/api/checkins", json={"qr": b["qr"]["url"]}).status_code == 200
    r = c.post("/api/reviews", json={"booking_id": b["booking_id"], "stop_index": 0, "liked": False})
    assert r.status_code == 200 and r.json()["recorded"] is True, r.text
    assert c.post("/api/reviews", json={"booking_id": b["booking_id"], "stop_index": 0, "liked": True}).json()["recorded"] is False
    rv = stub.ops("review")
    assert len(rv) == 1 and rv[0]["liked"] is False
    first_alley = [s for s in pkg["stops"] if s.get("kind") == "alley"][0]
    assert rv[0]["item"]["id"] == first_alley["ref"]
    assert app.state.preference.get_items(eid)                       # 행사별 items_state 저장
    # 다른 사람의 예약에는 후기를 남길 수 없다
    assert client(app).post("/api/reviews", json={"booking_id": b["booking_id"], "stop_index": 0, "liked": True}).status_code == 401


def test_demo_seed_orders_differ_per_party(app, stub):
    o, eid = new_event(app)
    r = o.post("/api/demo/preference-seed")
    assert r.status_code == 200, r.text
    seed = r.json()
    assert seed["virtual"] and all("가상" not in p["label"] for p in seed["parties"])
    by = {p["key"]: p for p in seed["parties"]}
    assert by["dessert"]["n_choices"] >= 3 and by["dessert"]["n_reviews"] >= 3 and by["new"]["n_choices"] == 0
    assert stub.ops("choice") and stub.ops("review")                 # 기록은 실제 choice·review 호출로 만들었다
    assert any(t["feature"] in ("cafe", "dessert") for t in by["dessert"]["top_features"])
    assert any(t["feature"] in ("bar", "restaurant") for t in by["pub"]["top_features"])
    assert o.post("/api/demo/preference-party", json={"party": "nope"}).status_code == 404

    def order_for(party, **extra):
        c = client(app)
        assert o.post("/api/demo/preference-party", json={"party": party}).status_code == 200
        c.cookies.set("nc_sid", by[party]["session_id"])
        plan = c.post("/api/plan?k=3", json=plan_body(eid, **extra)).json()
        ex = c.get("/api/preference/explain").json()
        assert ex["party"]["virtual"] and "가상" not in ex["party"]["label"] and "추천 순서" in ex["note"]
        return ids(plan), [x["id"] for x in ex["baseline_order"]], ex["changed"]

    differ = 0
    for extra in ({}, {"prefs": ["술"]}, {"prefs": ["디저트"]}):
        a, base_a, ch_a = order_for("dessert", **extra)
        b, base_b, _ = order_for("pub", **extra)
        assert sorted(a) == sorted(b) == sorted(base_a)              # 같은 후보, 다른 순서만
        differ += a != b
        assert ch_a == (a != base_a)
    assert differ >= 1                                                # 같은 요청이 일행마다 다른 순서
    # 다시 시드하면 처음부터 다시 만든다(기록이 쌓이지 않는다)
    again = o.post("/api/demo/preference-seed").json()
    assert {p["key"]: p["n_choices"] for p in again["parties"]} == {p["key"]: p["n_choices"] for p in seed["parties"]}
    # 시연 API 는 주최사 로그인이 필요하다
    assert client(app).post("/api/demo/preference-seed").status_code == 403
    assert client(app).post("/api/demo/preference-party", json={"party": "pub"}).status_code == 403
