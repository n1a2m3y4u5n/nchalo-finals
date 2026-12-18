"""취향 모델 연결 (#127, 규격 #110): 일행(세션)별 학습 상태 저장, 순위 반영, 노출 기록, 선택·후기 학습, 가상 일행 시연.

`ml.prefer(request) -> dict` 를 함수로 부른다(ml/ 은 백진원 담당, 서버는 내부를 읽지 않는다).
- op: new_user | rank | choice | review. 예외 없이 실패하면 {"error": {...}} 를 돌려준다.
- `user`(일행별)와 `items_state`(행사별)는 ML 이 만든 불투명 JSON 이다. 서버는 그대로 저장했다 돌려준다.
  예외는 설명 화면(explain)이 특징 이름과 가중치(`user["mu"]`)를 읽는 곳 하나뿐이고, 없으면 건너뛴다.
- `ml.prefer` 가 없거나 실패하면 기능을 끄고 엔진 원래 순서를 그대로 둔다(`"preference": null` 또는 `applied: false`).
- rank 는 엔진이 이미 만든 실행 가능한 후보 안에서 순서만 바꾼다. 실행 가능성 판단은 엔진 몫이다.

학습 규칙(#110 리뷰)
- 코스 선택(choice)은 요청(plan_id) 하나에 한 번만 반영한다. 예약 결제 확정 때 보낸다.
- chosen=null("고르지 않음")은 사용자가 명시적으로 "다 별로"를 눌렀을 때만 보낸다(앱을 닫았다고 보내지 않는다).
- user 상태는 일행(세션) 단위이며 구성원 개인 프로필로 복사하지 않는다.
- 후기(review)는 체크인한 거점마다 한 번.

시연 데이터는 모두 가상이다. 가상 일행의 기록은 위 선택·후기 경로를 실제로 호출해 만들며, 추천 정확도 향상을 주장하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import logging
import os
from dataclasses import dataclass
from typing import Any, Callable, Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from .booking import SID_COOKIE, Store, check_stops, err, iso, now, require_org, require_session, session_id, set_cookie
from . import taste as taste_mod
from .jsonutil import ok

log = logging.getLogger("nchalo.preference")

PREF_SCHEMA = """
CREATE TABLE IF NOT EXISTS pref_users(party_key TEXT PRIMARY KEY, user_json TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS pref_items(event_id TEXT PRIMARY KEY, items_json TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS pref_exposures(request_id TEXT PRIMARY KEY, event_id TEXT, party_key TEXT, policy_version TEXT,
  feasible_ids TEXT, shown_order TEXT, explore TEXT, scores TEXT, candidates TEXT, shown_at TEXT);
CREATE INDEX IF NOT EXISTS ix_pref_exp_party ON pref_exposures(party_key);
CREATE TABLE IF NOT EXISTS pref_choices(request_id TEXT PRIMARY KEY, party_key TEXT, chosen INTEGER, source TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS pref_reviews(booking_id TEXT, stop_index INTEGER, party_key TEXT, item_id TEXT, liked INTEGER,
  at TEXT, PRIMARY KEY(booking_id, stop_index));
CREATE TABLE IF NOT EXISTS pref_surveys(party_key TEXT PRIMARY KEY, survey_json TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS pref_undo(request_id TEXT PRIMARY KEY, party_key TEXT, user_before TEXT, user_after TEXT, at TEXT);
"""

# 취향 설문(확인 14 · 2차)이 보낼 수 있는 말. engine/router.py PREF_KINDS 와 ml/preference.py PREF_PRIOR 의 어휘와 같다.
TASTE_WORDS = ("술", "디저트", "카페", "맛집", "노포", "야경", "산책", "조용")

KIND_KO = {"restaurant": "식당", "bar": "술집", "cafe": "카페", "dessert": "디저트", "spot": "명소"}
FEATURE_KO = {**KIND_KO, "price": "비싼 가격대", "quiet": "조용한 분위기", "hidden": "숨은 골목", "market": "시장·골목상권"}
FEATURE_EN = {"restaurant": "Restaurants", "bar": "Pubs", "cafe": "Cafes", "dessert": "Desserts", "spot": "Attractions",
              "price": "Pricey places", "quiet": "Quiet atmosphere", "hidden": "Hidden alleys", "market": "Markets & alley districts"}
HONESTY_EN = "Choices and reviews reorder the next recommendations for each party."
LABEL_EN = {"dessert": "Party A - likes desserts and cafes",
            "pub": "Party B - likes pubs and old-school spots",
            "new": "Party C - no history, first-time party"}


def party_label(party: dict, lang: str = "ko") -> str:
    return LABEL_EN.get(party["key"], party["label"]) if lang == "en" else party["label"]


HONESTY = "선택·후기가 일행마다 다음 추천 순서를 바꿉니다."

# ---------------------------------------------------------------- 가상 일행(시연)
DEMO_PARTIES = [
    {"key": "dessert", "label": "일행 A · 디저트·카페를 좋아함", "prefs": ["디저트", "카페"],
     "likes": {"cafe", "dessert"}, "dislikes": {"bar"}},
    {"key": "pub", "label": "일행 B · 술집·노포를 좋아함", "prefs": ["술", "노포"],
     "likes": {"bar", "restaurant"}, "dislikes": {"cafe", "dessert"}},
    {"key": "new", "label": "일행 C · 기록 없음, 처음 쓰는 일행", "prefs": [], "likes": set(), "dislikes": set()},
]
# 가상 일행의 과거 기록을 만들 때 쓰는 요청 변형. 서로 다른 후보 3개 묶음이 나온다.
SEED_VARIANTS = [{}, {"prefs": ["술"]}, {"prefs": ["디저트"]}, {"budget_per_person": 30000}, {"duration_min": 150},
                 {"prefs": ["카페"]}, {"party_size": 4}, {"prefs": ["노포"]}]


def demo_sid(key: str) -> str:
    return f"s_demo_pref_{key}"


def load_prefer() -> Callable[[dict], dict] | None:
    """ml.prefer 를 늦게 불러온다. 없거나 import 가 실패하면 None(기능 끔)."""
    try:
        import ml  # type: ignore
        fn = getattr(ml, "prefer", None)
        return fn if callable(fn) else None
    except Exception as e:
        log.info("ml.prefer 사용 안 함: %s", e)
        return None


def course_of(pkg: dict, idx: int) -> dict:
    """패키지 → #110 courses[] 한 칸. 거점 id 는 stop 의 ref(엔진 패키지에는 id 가 없다)."""
    items = []
    for s in pkg.get("stops") or []:
        if isinstance(s, dict) and s.get("poi_kind"):
            items.append(item_of(s))
    return {"id": str(pkg.get("id") or f"c{idx}"), "items": items}


def item_of(stop: dict) -> dict:
    ref = str(stop.get("ref") or f"{stop.get('lat')},{stop.get('lng')}")
    return {"id": ref, "poi_kind": stop.get("poi_kind"), "list_price": stop.get("list_price"),
            "potential": stop.get("potential"), "alley_type": stop.get("alley_type")}


def kinds_of(pkg: dict) -> list[str]:
    return [KIND_KO.get(str(s.get("poi_kind")), str(s.get("poi_kind"))) for s in pkg.get("stops") or []
            if isinstance(s, dict) and s.get("poi_kind")]


def event_id_of(req: dict) -> str:
    return req.get("event_id") or f"free-{req.get('area')}-{(req.get('start') or '')[:10]}"


@dataclass
class Ranked:
    packages: list
    info: dict | None                 # 응답의 preference 필드 (None = 기능 꺼짐)
    record: dict | None = None        # 노출 기록(plan_id 가 정해지면 저장)


class ReviewBody(BaseModel):
    booking_id: str
    stop_index: int = Field(ge=0, le=20)
    liked: bool


class TasteBody(BaseModel):
    """취향 설문. prefs 는 TASTE_WORDS 안의 말만 쓴다. 예산·걷기는 엔진 조건이라 모델이 아니라 설명 화면에만 쓴다."""
    prefs: list[str] = Field(default_factory=list, max_length=8)
    budget_per_person: int | None = Field(None, ge=0, le=2_000_000)
    indoor: bool | None = None
    walk: Literal["little", "lots", "taxi"] | None = None
    # 보기(#471): 엔진이 가게 업종·이름으로 맞추는 키만(server/taste.py KEYS). 모르는 키는 422.
    eat: list[str] = Field(default_factory=list, max_length=20)
    drink: list[str] = Field(default_factory=list, max_length=20)
    mood: list[str] = Field(default_factory=list, max_length=20)
    avoid: list[str] = Field(default_factory=list, max_length=20)
    play: list[str] = Field(default_factory=list, max_length=20)   # 하고 싶은 것(노래방·보드게임 등)
    note: str = Field("", max_length=1000)


class PartyBody(BaseModel):
    party: str = Field(min_length=1, max_length=20)


class PreferenceService:
    def __init__(self, store: Store, prefer: Callable[[dict], dict] | None = None):
        self.store = store
        self._prefer = prefer              # 테스트·시연이 직접 넣는 함수. 없으면 ml.prefer 를 늦게 찾는다.
        self.explore = os.environ.get("NCHALO_PREF_EXPLORE", "uniform")   # uniform | thompson | off
        with store.lock:
            store.db.executescript(PREF_SCHEMA)

    # ------------------------------------------------ ml 호출
    @property
    def prefer_fn(self) -> Callable[[dict], dict] | None:
        return self._prefer or load_prefer()

    @prefer_fn.setter
    def prefer_fn(self, fn):
        self._prefer = fn

    @property
    def available(self) -> bool:
        return self.prefer_fn is not None

    def call(self, req: dict) -> dict:
        fn = self.prefer_fn
        if fn is None:
            return {"error": {"code": "unavailable", "message": "ml.prefer 없음"}}
        try:
            out = fn(req)
        except Exception as e:  # 규격상 던지지 않지만 서버는 어떤 경우에도 죽지 않는다
            return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
        return out if isinstance(out, dict) else {"error": {"code": "internal", "message": "dict 가 아님"}}

    # ------------------------------------------------ 저장
    def get_user(self, party: str) -> dict | None:
        r = self.store.one("SELECT user_json FROM pref_users WHERE party_key=?", (party,))
        return json.loads(r["user_json"]) if r else None

    def put_user(self, party: str, user: Any) -> None:
        self.store.x("INSERT OR REPLACE INTO pref_users(party_key, user_json, updated_at) VALUES(?,?,?)",
                     (party, json.dumps(user, ensure_ascii=False), iso(now())))

    def get_items(self, event_id: str) -> dict | None:
        r = self.store.one("SELECT items_json FROM pref_items WHERE event_id=?", (event_id,))
        return json.loads(r["items_json"]) if r else None

    def put_items(self, event_id: str, items: Any) -> None:
        self.store.x("INSERT OR REPLACE INTO pref_items(event_id, items_json, updated_at) VALUES(?,?,?)",
                     (event_id, json.dumps(items, ensure_ascii=False), iso(now())))

    def ensure_user(self, party: str, prefs: list | None) -> dict | None:
        """저장된 일행 상태. 없으면 new_user 로 만들어 저장한다. 실패하면 None."""
        user = self.get_user(party)
        if user is not None:
            return user
        res = self.call({"op": "new_user", "prefs": list(prefs or [])})
        if "error" in res or not isinstance(res.get("user"), dict):
            log.warning("new_user 실패: %s", res.get("error"))
            return None
        self.put_user(party, res["user"])
        return res["user"]

    def get_survey(self, party: str | None) -> dict | None:
        if not party:
            return None
        r = self.store.one("SELECT survey_json FROM pref_surveys WHERE party_key=?", (party,))
        return json.loads(r["survey_json"]) if r else None

    def seed(self, party: str, survey: dict) -> dict | None:
        """설문으로 일행 취향을 심는다(op=reseed: 배운 만큼은 두고 사전평균만 바꾼다). 실패하면 None."""
        with self.store.lock:
            res = self.call({"op": "reseed", "user": self.get_user(party), "prefs": list(survey.get("prefs") or [])})
            if "error" in res or not isinstance(res.get("user"), dict):
                log.warning("reseed 실패: %s", res.get("error"))
                return None
            self.put_user(party, res["user"])
            self.store.x("INSERT OR REPLACE INTO pref_surveys(party_key, survey_json, updated_at) VALUES(?,?,?)",
                         (party, json.dumps(survey, ensure_ascii=False), iso(now())))
            return res["user"]

    @staticmethod
    def learned(user: Any) -> bool:
        """설문·조건 취향·선택·후기 중 하나라도 있어 순서를 바꿀 근거가 있는지."""
        u = user if isinstance(user, dict) else {}
        return bool(u.get("prefs") or u.get("n_choices") or u.get("n_reviews"))

    # ------------------------------------------------ 순위
    def rank_packages(self, party: str | None, req: dict, packages: Any, k: int) -> Ranked:
        """엔진 후보를 취향 순으로 다시 놓는다. 후보를 더하거나 빼지 않는다."""
        if not self.available:
            return Ranked(packages, None)
        version = None

        def off(reason: str) -> Ranked:
            return Ranked(packages, {"model_version": version, "applied": False, "explore_slot": None, "reason": reason})

        if not party:
            return off("no_session")
        if not isinstance(packages, list) or len(packages) < 2 or not all(isinstance(p, dict) for p in packages):
            return off("too_few_candidates")
        courses = [course_of(p, i) for i, p in enumerate(packages)]
        ids = [c["id"] for c in courses]
        if len(set(ids)) != len(ids):
            return off("duplicate_ids")
        event_id = event_id_of(req)
        with self.store.lock:
            user = self.ensure_user(party, req.get("prefs"))
            if user is None:
                return off("model_error")
            ask = {"op": "rank", "user": user, "courses": courses, "items_state": self.get_items(event_id), "k": min(k, len(courses)),
                   "explore": None if self.explore == "off" else self.explore,
                   "seed": int(hashlib.sha1((party + "|" + "|".join(ids)).encode()).hexdigest()[:8], 16)}
            res = self.call(ask)
        version = res.get("model_version")
        order = res.get("order")
        if ("error" in res or not isinstance(order, list) or not order or len(set(order)) != len(order)
                or not all(isinstance(i, int) and 0 <= i < len(packages) for i in order)):
            log.warning("rank 결과를 쓰지 않음: %s", res.get("error") or "순서 형식 오류")
            return off("model_error")
        full = order + [i for i in range(len(packages)) if i not in order]   # k 보다 후보가 많으면 나머지는 엔진 순서로
        shown = [packages[i] for i in full]
        explore = res.get("explore") if isinstance(res.get("explore"), dict) else None
        slot = explore.get("slot") if explore else None
        pid = [str(p["id"]) if p.get("id") is not None else ids[i] for i, p in enumerate(packages)]
        info = {"model_version": version, "applied": True, "explore_slot": slot, "order_changed": full != list(range(len(packages))),
                # 엔진 원래 순서(baseline_ids)와 보이는 순서(shown_ids): 화면이 "원래 순서로 보기"와 재정렬 움직임에 쓴다
                "baseline_ids": pid, "shown_ids": [pid[i] for i in full],
                "learned": self.learned(user), "survey": self.get_survey(party) is not None,
                "prefs": list(user.get("prefs") or []), "n_choices": user.get("n_choices", 0), "n_reviews": user.get("n_reviews", 0)}
        record = {"event_id": event_id, "party_key": party, "policy_version": version, "feasible_ids": ids,
                  "shown_order": [ids[i] for i in full], "explore": explore, "scores": res.get("scores"),
                  "candidates": [{"id": ids[i], "title": packages[i].get("title_ko") or packages[i].get("title"),
                                  "kinds": kinds_of(packages[i])} for i in range(len(packages))]}
        return Ranked(shown, info, record)

    def record_exposure(self, ranked: Ranked, plan_id: str) -> None:
        r = ranked.record
        if not r:
            return
        if ranked.info is not None:
            ranked.info["request_id"] = plan_id
        try:
            self.store.x("INSERT OR IGNORE INTO pref_exposures(request_id, event_id, party_key, policy_version, feasible_ids, "
                         "shown_order, explore, scores, candidates, shown_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (plan_id, r["event_id"], r["party_key"], r["policy_version"],
                          json.dumps(r["feasible_ids"], ensure_ascii=False), json.dumps(r["shown_order"], ensure_ascii=False),
                          json.dumps(r["explore"], ensure_ascii=False), json.dumps(r["scores"], ensure_ascii=False),
                          json.dumps(r["candidates"], ensure_ascii=False), iso(now())))
        except Exception as e:
            log.warning("노출 기록 실패: %s", e)

    # ------------------------------------------------ 선택 · 후기
    def apply_choice(self, party: str, request_id: str, courses: list[dict], chosen: int | None, source: str) -> bool:
        """요청 하나에 한 번만 choice 를 반영한다. 반영했으면 True."""
        if not self.available:
            return False
        with self.store.lock:
            if self.store.one("SELECT 1 FROM pref_choices WHERE request_id=?", (request_id,)):
                return False
            user = self.ensure_user(party, None)
            if user is None:
                return False
            res = self.call({"op": "choice", "user": user, "courses": courses, "chosen": chosen})
            if "error" in res or not isinstance(res.get("user"), dict):
                log.warning("choice 실패(%s): %s", request_id, res.get("error"))
                return False
            self.put_user(party, res["user"])
            self.store.x("INSERT OR REPLACE INTO pref_undo(request_id, party_key, user_before, user_after, at) VALUES(?,?,?,?,?)",
                         (request_id, party, json.dumps(user, ensure_ascii=False), json.dumps(res["user"], ensure_ascii=False), iso(now())))
            self.store.x("INSERT INTO pref_choices(request_id, party_key, chosen, source, at) VALUES(?,?,?,?,?)",
                         (request_id, party, chosen, source, iso(now())))
            return True

    def undo_choice(self, party: str, request_id: str) -> str | None:
        """방금 반영한 코스 선택을 되돌린다("취소"). 그 뒤 다른 학습이 있었으면 되돌리지 않는다. 되돌렸으면 None, 아니면 이유."""
        with self.store.lock:
            r = self.store.one("SELECT * FROM pref_undo WHERE request_id=? AND party_key=?", (request_id, party))
            if not r:
                return "not_found"
            cur = self.get_user(party)
            if cur is None or json.dumps(cur, ensure_ascii=False) != r["user_after"]:
                return "changed_since"
            self.put_user(party, json.loads(r["user_before"]))
            self.store.x("DELETE FROM pref_undo WHERE request_id=?", (request_id,))
            self.store.x("UPDATE pref_choices SET source='undone' WHERE request_id=?", (request_id,))  # 같은 요청은 다시 반영하지 않는다
            return None

    def apply_review(self, party: str, event_id: str, item: dict, liked: bool) -> bool:
        if not self.available:
            return False
        with self.store.lock:
            user = self.ensure_user(party, None)
            if user is None:
                return False
            res = self.call({"op": "review", "user": user, "items_state": self.get_items(event_id), "item": item, "liked": liked})
            if "error" in res or not isinstance(res.get("user"), dict):
                log.warning("review 실패: %s", res.get("error"))
                return False
            self.put_user(party, res["user"])
            if res.get("items_state") is not None:
                self.put_items(event_id, res["items_state"])
            return True

    def shown_courses(self, plan_id: str) -> tuple[list[dict], list[dict]] | None:
        p = self.store.one("SELECT packages_json FROM plans WHERE id=?", (plan_id,))
        if not p:
            return None
        pk = [x for x in json.loads(p["packages_json"]) if isinstance(x, dict)]
        return pk, [course_of(x, i) for i, x in enumerate(pk)]

    def on_confirmed(self, booking: Any) -> None:
        """예약 결제 확정 → 보여 준 코스 중 이 패키지를 골랐다. 노출 기록이 있는 요청만, 같은 일행만."""
        try:
            exp = self.store.one("SELECT party_key FROM pref_exposures WHERE request_id=?", (booking["plan_id"],))
            if not exp or exp["party_key"] != booking["session_id"]:
                return
            got = self.shown_courses(booking["plan_id"])
            if not got:
                return
            pk, courses = got
            idx = next((i for i, x in enumerate(pk) if x.get("id") == booking["package_id"]), None)
            if idx is not None:
                self.apply_choice(exp["party_key"], booking["plan_id"], courses, idx, "booking")
        except Exception as e:  # 학습 실패가 결제를 막으면 안 된다
            log.warning("예약 확정 choice 실패: %s", e)

    # ------------------------------------------------ 설명
    def explain(self, party: str | None, plan_id: str | None = None, lang: str = "ko") -> dict:
        out: dict[str, Any] = {"enabled": self.available, "model_version": None, "party": None, "top_features": [],
                               "baseline_order": [], "shown_order": [], "changed": False, "explore_slot": None,
                               "request_id": None, "note": HONESTY_EN if lang == "en" else HONESTY}
        if not self.available:
            out["reason"] = "model_unavailable"
            return out
        if not party:
            out["reason"] = "no_session"
            return out
        s = self.store.one("SELECT nickname FROM sessions WHERE id=?", (party,))
        user = self.get_user(party)
        label = s["nickname"] if s else None
        demo = next((p for p in DEMO_PARTIES if demo_sid(p["key"]) == party), None)
        if demo and lang == "en":
            label = party_label(demo, "en")
        out["party"] = {"label": label, "virtual": party.startswith("s_demo_pref_"),
                        "n_choices": (user or {}).get("n_choices", 0), "n_reviews": (user or {}).get("n_reviews", 0),
                        "prefs": (user or {}).get("prefs", []), "survey": self.get_survey(party)}
        out["top_features"] = self.top_features(user, lang=lang)
        row = (self.store.one("SELECT * FROM pref_exposures WHERE request_id=? AND party_key=?", (plan_id, party)) if plan_id
               else self.store.one("SELECT * FROM pref_exposures WHERE party_key=? ORDER BY rowid DESC LIMIT 1", (party,)))
        if not row:
            out["reason"] = "no_exposure"
            return out
        cand = {c["id"]: c for c in json.loads(row["candidates"] or "[]")}
        scores = json.loads(row["scores"] or "null")
        feasible, shown = json.loads(row["feasible_ids"]), json.loads(row["shown_order"])
        explore = json.loads(row["explore"] or "null")
        score_by = {cid: scores[i] for i, cid in enumerate(feasible)} if isinstance(scores, list) and len(scores) == len(feasible) else {}

        def line(cid: str, pos: int, moved: int = 0) -> dict:
            c = cand.get(cid, {})
            return {"id": cid, "title": c.get("title"), "kinds": c.get("kinds", []), "rank": pos + 1,
                    "score": score_by.get(cid), "moved": moved}

        out.update(model_version=row["policy_version"], request_id=row["request_id"], changed=shown != feasible,
                   explore_slot=(explore or {}).get("slot"), baseline_order=[line(c, i) for i, c in enumerate(feasible)],
                   # moved: 엔진 순위 - 보이는 순위. 양수면 취향 때문에 위로 올라온 것
                   shown_order=[line(c, i, feasible.index(c) - i if c in feasible else 0) for i, c in enumerate(shown)])
        return out

    @staticmethod
    def top_features(user: Any, limit: int = 3, lang: str = "ko") -> list[dict]:
        mu = user.get("mu") if isinstance(user, dict) else None
        if not isinstance(mu, dict):
            return []
        rows = [(f, float(v)) for f, v in mu.items() if isinstance(v, (int, float)) and abs(v) >= 0.15]
        likes = sorted((r for r in rows if r[1] > 0), key=lambda r: -r[1])[:limit]
        dislikes = sorted((r for r in rows if r[1] < 0), key=lambda r: r[1])[:2]
        return [{"feature": f, "label": (FEATURE_EN if lang == "en" else FEATURE_KO).get(f, f), "weight": round(v, 3), "direction": "like" if v > 0 else "dislike"}
                for f, v in likes + dislikes]


# ---------------------------------------------------------------- 가상 일행 시드
def taste_score(course_kinds: list[str], party: dict) -> float:
    ks = [k for k in course_kinds]
    if not ks:
        return 0.0
    return sum((1.0 if k in party["likes"] else -1.0 if k in party["dislikes"] else 0.0) for k in ks) / len(ks)


def seed_demo(svc: PreferenceService, event_id: str, plan_fn: Callable[[dict], list], lang: str = "ko") -> list[dict]:
    """가상 일행의 과거 기록을 선택·후기 경로로 실제로 만든다. 같은 행사에서 다시 부르면 처음부터 다시 만든다."""
    store = svc.store
    keys = [demo_sid(p["key"]) for p in DEMO_PARTIES]
    with store.lock:
        marks = ",".join("?" * len(keys))
        for tbl in ("pref_users", "pref_exposures", "pref_choices"):
            store.x(f"DELETE FROM {tbl} WHERE party_key IN ({marks})", tuple(keys))
        store.x("DELETE FROM pref_items WHERE event_id=?", (event_id,))
        pools = [p for p in (plan_fn(v) for v in SEED_VARIANTS) if isinstance(p, list) and len(p) >= 2]
        out = []
        for party in DEMO_PARTIES:
            sid = demo_sid(party["key"])
            store.x("INSERT OR REPLACE INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)",
                    (sid, party["label"], iso(now()), iso(now())))
            svc.ensure_user(sid, party["prefs"])
            if party["likes"] or party["dislikes"]:
                for n, pool in enumerate(pools):
                    shown = [p for p in pool[:3] if isinstance(p, dict)]
                    courses = [course_of(p, i) for i, p in enumerate(shown)]
                    best = max(range(len(shown)), key=lambda i: (taste_score(kinds_of_raw(shown[i]), party), -i))
                    svc.apply_choice(sid, f"seed:{party['key']}:{n}", courses, best, "seed")
                    for s in shown[best].get("stops") or []:
                        kind = s.get("poi_kind")
                        if s.get("kind") != "alley" or kind not in party["likes"] | party["dislikes"]:
                            continue
                        svc.apply_review(sid, event_id, item_of(s), kind in party["likes"])
            u = svc.get_user(sid) or {}
            out.append({"key": party["key"], "session_id": sid, "label": party_label(party, lang), "prefs": party["prefs"],
                        "n_choices": u.get("n_choices", 0), "n_reviews": u.get("n_reviews", 0),
                        "top_features": svc.top_features(u, lang=lang)})
        store.audit("org", "preference.seed", {"event_id": event_id, "rounds": len(pools)})
    return out


def kinds_of_raw(pkg: dict) -> list[str]:
    return [str(s.get("poi_kind")) for s in pkg.get("stops") or [] if isinstance(s, dict) and s.get("poi_kind")]


# ---------------------------------------------------------------- 라우트
def register_preference_routes(app: FastAPI, deps: Any, store: Store, service: PreferenceService | None = None) -> PreferenceService:
    svc = service or PreferenceService(store)
    app.state.preference = svc
    st = deps.st

    @app.get("/api/preference/explain")
    def explain(request: Request, plan_id: str | None = None, lang: Literal["ko", "en"] = "ko"):
        """현재 일행이 배운 취향과, 가장 최근(또는 plan_id) 목록의 엔진 순서 → 취향 반영 순서."""
        return ok(svc.explain(session_id(store, request), plan_id, lang))

    @app.post("/api/preference/prefs")
    def seed_prefs(body: TasteBody, request: Request):
        """취향 설문 저장. 세션 쿠키가 없으면 여기서 만든다(첫 추천부터 이 취향으로 순서를 정한다)."""
        bad = [p for p in body.prefs if p not in TASTE_WORDS]
        if bad:
            raise err(422, "bad_request", f"모르는 취향 말: {', '.join(bad)}")
        if body.budget_per_person is not None and not taste_mod.valid_budget(body.budget_per_person):
            raise err(422, "bad_request", "1인 예산은 5,000원 단위로 5,000원 이상 300,000원 이하여야 합니다.")
        for g in taste_mod.KEYS:
            unknown = [k for k in getattr(body, g) if k not in taste_mod.KEYS[g]]
            if unknown:
                raise err(422, "bad_request", f"모르는 보기({g}): {', '.join(unknown)}")
        note = taste_mod.clean_note(body.note)
        if len(note) > taste_mod.NOTE_MAX:
            raise err(422, "bad_request", f"그 밖에 원하는 것은 {taste_mod.NOTE_MAX}자까지 쓸 수 있어요.")
        sid, new = session_id(store, request), False
        if not sid:
            sid, new = "s_" + secrets.token_urlsafe(18), True
            store.x("INSERT INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)", (sid, None, iso(now()), iso(now())))
        survey = {"prefs": list(dict.fromkeys(body.prefs)), "budget_per_person": body.budget_per_person,
                  "indoor": body.indoor, "walk": body.walk, "note": note,
                  "eat": taste_mod.clean_keys("eat", body.eat), "mood": taste_mod.clean_keys("mood", body.mood),
                  "drink": taste_mod.fix_drink(taste_mod.clean_keys("drink", body.drink)), "avoid": taste_mod.clean_keys("avoid", body.avoid),
                  "play": taste_mod.clean_keys("play", body.play)}
        user = svc.seed(sid, survey) if svc.available else None
        out = {"session_id": sid, "seeded": user is not None, "survey": survey,
               "reason": None if user is not None else ("model_unavailable" if not svc.available else "model_error"),
               "top_features": svc.top_features(user)}
        resp = ok(out)
        if new:
            set_cookie(resp, SID_COOKIE, sid, request)
        return resp

    @app.get("/api/preference/prefs")
    def get_prefs(request: Request):
        """이 일행의 설문과 배운 횟수(메뉴 "내 취향 바꾸기" 줄, 설문 다시 하기의 처음 값)."""
        sid = session_id(store, request)
        user = svc.get_user(sid) if sid else None
        return ok({"survey": svc.get_survey(sid), "learned": svc.learned(user),
                   "n_choices": (user or {}).get("n_choices", 0), "n_reviews": (user or {}).get("n_reviews", 0)})

    @app.post("/api/preference/choice/{plan_id}/undo")
    def undo_choice(plan_id: str, request: Request):
        """예약 뒤 토스트의 "취소": 그 예약으로 배운 코스 선택을 되돌린다."""
        sid = require_session(store, request)
        why = svc.undo_choice(sid, plan_id)
        if why == "not_found":
            raise err(404, "not_found", "되돌릴 선택 기록이 없습니다.")
        return ok({"undone": why is None, "reason": why})

    @app.post("/api/plans/{plan_id}/none")
    def none_of_these(plan_id: str, request: Request):
        """"다 별로"를 명시적으로 눌렀을 때만. 앱을 닫거나 그냥 나가는 것은 보내지 않는다."""
        sid = require_session(store, request)
        got = svc.shown_courses(plan_id)
        exp = store.one("SELECT party_key FROM pref_exposures WHERE request_id=?", (plan_id,))
        if not got or not exp or exp["party_key"] != sid:
            raise err(404, "not_found", "취향을 반영한 패키지 목록을 찾을 수 없습니다.")
        recorded = svc.apply_choice(sid, plan_id, got[1], None, "none")
        return ok({"recorded": recorded, "request_id": plan_id})

    @app.post("/api/reviews")
    def review(body: ReviewBody, request: Request):
        """다녀온 거점의 좋았어요/별로예요. 체크인한 거점마다 한 번."""
        sid = require_session(store, request)
        b = store.one("SELECT b.* FROM bookings b JOIN booking_sessions s ON s.booking_id=b.id WHERE b.id=? AND s.session_id=?",
                      (body.booking_id, sid))
        if not b:
            raise err(404, "not_found", "예약을 찾을 수 없습니다.")
        if not store.one("SELECT 1 FROM checkins WHERE booking_id=? AND stop_index=?", (b["id"], body.stop_index)):
            raise err(409, "not_visited", "체크인한 거점만 후기를 남길 수 있습니다.")
        if store.one("SELECT 1 FROM pref_reviews WHERE booking_id=? AND stop_index=?", (b["id"], body.stop_index)):
            return ok({"recorded": False, "reason": "already_reviewed"})
        p = store.one("SELECT packages_json FROM plans WHERE id=?", (b["plan_id"],))
        stops = []
        if p:
            pkg = next((x for x in json.loads(p["packages_json"]) if x.get("id") == b["package_id"]), None)
            stops = check_stops(pkg) if pkg else []
        if body.stop_index >= len(stops):
            raise err(404, "not_found", "그 거점의 정보를 찾을 수 없습니다.")
        item = item_of(stops[body.stop_index])
        if not svc.available:
            return ok({"recorded": False, "reason": "model_unavailable"})
        with store.lock:
            done = svc.apply_review(sid, b["event_id"], item, body.liked)
            if done:
                store.x("INSERT OR IGNORE INTO pref_reviews(booking_id, stop_index, party_key, item_id, liked, at) VALUES(?,?,?,?,?,?)",
                        (b["id"], body.stop_index, sid, item["id"], int(body.liked), iso(now())))
        return ok({"recorded": done, "reason": None if done else "model_error"})

    # ------------------------------------------------ 시연 (주최사 로그인 필요, 모두 가상 데이터)
    def demo_event_row():
        return store.one("SELECT * FROM events WHERE is_demo=1 ORDER BY end_time DESC")

    @app.post("/api/demo/preference-seed")
    def preference_seed(request: Request, lang: Literal["ko", "en"] = "ko"):
        """가상 일행 3팀(디저트·카페 / 술집·노포 / 기록 없음)의 취향 기록을 선택·후기 경로로 만든다."""
        require_org(store, request, write=True)
        if not svc.available:
            raise err(503, "model_unavailable", "취향 모델(ml.prefer)이 없어 시연 기록을 만들 수 없습니다.")
        ev = demo_event_row()
        if not ev:
            raise err(404, "not_found", "시연 행사가 없습니다. 먼저 시연 초기화를 해 주세요.")
        from .booking import DEMO_EVENT_BASE
        base = next((e for e in st.store.get("events", []) or [] if isinstance(e, dict) and e.get("id") == DEMO_EVENT_BASE), {})

        def plan_fn(variant: dict) -> list:
            req = {"area": base.get("area"), "mode": "event", "event_id": DEMO_EVENT_BASE, "start": ev["end_time"],
                   "duration_min": 180, "party_size": 2, "prefs": [], "lang": "ko", **variant}
            return st.engine.call("router", "plan_packages", req, k=3) or []

        parties = seed_demo(svc, ev["id"], plan_fn, lang)
        return ok({"event_id": ev["id"], "virtual": True, "parties": parties, "note": HONESTY_EN if lang == "en" else HONESTY})

    @app.post("/api/demo/preference-party")
    def preference_party(body: PartyBody, request: Request, lang: Literal["ko", "en"] = "ko"):
        """시연용으로 이 브라우저를 가상 일행 중 하나로 바꾼다(세션 쿠키 교체). 그 일행의 취향이 /api/plan 순서에 반영된다."""
        require_org(store, request, write=True)
        party = next((p for p in DEMO_PARTIES if p["key"] == body.party), None)
        if not party or not store.one("SELECT 1 FROM sessions WHERE id=?", (demo_sid(party["key"]),)):
            raise err(404, "not_found", "시연 일행이 없습니다. 먼저 /api/demo/preference-seed 를 불러 주세요.")
        resp = ok({"party": party["key"], "session_id": demo_sid(party["key"]), "label": party_label(party, lang), "virtual": True})
        set_cookie(resp, SID_COOKIE, demo_sid(party["key"]), request)
        return resp

    return svc
