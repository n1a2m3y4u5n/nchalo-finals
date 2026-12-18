"""본선 예약 흐름: 세션 · plan 보관 · 예약 · 결제(시연, 실제 청구 없음) · QR · 거점 체크인 · 주최사 배정 · 시연 모드.

규격: contracts/api.md (v1). 저장소는 SQLite 파일 하나(NCHALO_DB_PATH, Fly 볼륨 /data/nchalo.db).
결제는 실제로 청구하지 않는다. 거점은 패키지의 골목 정거장마다 실제 상호로 만든다(#225, 앱 안에는 '가상' 표시를 두지 않는다).
"""
from __future__ import annotations

import base64
import datetime as dt
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, Field

from .errors import ApiError
from .jsonutil import ok
from .schemas import PartyAges
from . import exit_wave_book as _ewb   # 퇴장 파동 예약 관리(#688)


def _review_url(stop: dict) -> str | None:
    """가게 카카오맵·공식 안내 링크(cards.review_url_of 와 같은 규칙). 실패하면 None."""
    try:
        from .cards import review_url_of
        return review_url_of(stop)
    except Exception:  # noqa: BLE001
        return None

log = logging.getLogger("nchalo.booking")
KST = dt.timezone(dt.timedelta(hours=9))

SID_COOKIE, SHOP_COOKIE, ORG_COOKIE = "nc_sid", "nc_shop", "nc_org"
COOKIE_MAX_AGE = 7 * 86400
PLAN_TTL_MIN = 120
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # 0·O·1·I 없음
SECTION_LABELS = "ABCDEFGH"
DEMO_EVENT_BASE = "ev-001"   # KSPO DOME 샘플 콘서트(가상 행사)를 시연 행사로 쓴다
# 정원(#98): 거점(shop) 하나가 한 행사에서 받을 수 있는 최대 인원(party_size 합). NULL 이면 제한 없음.
# 가정: 가상 거점은 좌석 수를 모른다. 거점을 만들 때 engine/capacity 의 골목 정원 공식(가정치, 실측 아님)을 그 골목의
# 가상 거점 수로 나눠 정한다(하한 4명). 골목 근거가 없으면 시연용 기본값을 쓴다. NCHALO_SHOP_CAPACITY 를 두면 그 값이
# 언제나 이긴다(0 이하면 제한 없음). 정한 근거는 shops.capacity_basis 에 남기고, 이미 있는 DB 의 정원은 바꾸지 않는다.
# 자리를 차지하는 예약은 결제 대기(HOLD 시간 안), 확정, 진행 중, 완료다. 취소와 HOLD 를 넘긴 결제 대기는 자리를 비운다.
DEFAULT_SHOP_CAPACITY = 40
PENDING_HOLD_MIN = 30
IDEM_KEY_MAX = 80
DEMO_ALLEY_ITEMS = ["디저트 세트", "음료 1잔", "안주 세트", "식사 1인분"]
# 데모로 둘러보기: 코드 없이 거점·콘솔을 여는 세션. 역할(role)은 서버 auth 표에 남고 2시간 뒤 끝난다.
DEMO_SESSION_MIN = 120
DEMO_RATE_PER_MIN = 30
DEMO_USER_HOURS = 6      # 데모 관객(새로 시작하는 데모 계정) 세션 수명
DEMO_USER_CAP = 3000     # 데모 관객 세션을 이보다 많이 두지 않는다(오래된 것부터 지운다)
SHOP_DEMO, ORG_DEMO = "shop_demo", "org_demo"
DEMO_READONLY_MSG = "데모에서는 실제로 보내지 않아요"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, nickname TEXT, created_at TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS auth(token TEXT PRIMARY KEY, kind TEXT, ref TEXT, created_at TEXT, role TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, session_id TEXT, request_json TEXT, packages_json TEXT,
  created_at TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, title TEXT, venue_code TEXT, venue_name TEXT, area TEXT,
  end_time TEXT, attendance INTEGER, is_demo INTEGER, json TEXT);
CREATE TABLE IF NOT EXISTS shops(id TEXT PRIMARY KEY, event_id TEXT, ref TEXT, name TEXT, alley_code TEXT,
  alley_name TEXT, lat REAL, lng REAL, pin TEXT, closed_at TEXT, capacity INTEGER, capacity_basis TEXT,
  UNIQUE(event_id, ref));
CREATE TABLE IF NOT EXISTS bookings(id TEXT PRIMARY KEY, code TEXT UNIQUE, session_id TEXT, event_id TEXT,
  plan_id TEXT, package_id TEXT, package_json TEXT, party_size INTEGER, nickname TEXT, price_json TEXT,
  status TEXT, paid_at TEXT, created_at TEXT, updated_at TEXT, idem_key TEXT, idem_fp TEXT, cancelled_at TEXT);
CREATE TABLE IF NOT EXISTS booking_sessions(booking_id TEXT, session_id TEXT, PRIMARY KEY(booking_id, session_id));
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, booking_id TEXT UNIQUE, sig TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS departures(booking_id TEXT PRIMARY KEY, section_id TEXT, depart_at TEXT, gate TEXT,
  message TEXT, assigned_at TEXT, exit_json TEXT);
CREATE TABLE IF NOT EXISTS checkins(id INTEGER PRIMARY KEY AUTOINCREMENT, booking_id TEXT, shop_id TEXT,
  stop_index INTEGER, at TEXT, discount_won INTEGER, UNIQUE(booking_id, stop_index));
CREATE TABLE IF NOT EXISTS exit_plans(event_id TEXT PRIMARY KEY, json TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, actor TEXT, action TEXT, detail TEXT);
"""
SCHEMA += _ewb.SCHEMA + ";"


def now() -> dt.datetime:
    return dt.datetime.now(KST).replace(microsecond=0)


def iso(t: dt.datetime | None) -> str | None:
    return t.isoformat() if t else None


def parse_t(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=KST)


def err(status: int, code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(status, message, {"code": code, **extra})


# ---------------------------------------------------------------- 저장소
class Store:
    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("NCHALO_DB_PATH") or str(Path(__file__).resolve().parent.parent / "data" / "nchalo.db")
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            if self.path != ":memory:":
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            self._migrate()
        self.qr_secret = (os.environ.get("NCHALO_QR_SECRET") or self._meta("qr_secret", secrets.token_hex(32))).encode()

    def _migrate(self) -> None:
        """기존 DB 파일에 새 칸을 덧붙인다(#98). 새 DB 는 SCHEMA 에 이미 있다."""
        for tbl, col, typ in (("shops", "capacity", "INTEGER"), ("shops", "capacity_basis", "TEXT"),
                              ("bookings", "idem_key", "TEXT"),
                              ("bookings", "idem_fp", "TEXT"), ("bookings", "cancelled_at", "TEXT"),
                              ("departures", "exit_json", "TEXT"),
                              ("auth", "role", "TEXT"), ("auth", "expires_at", "TEXT")):
            if col not in {r["name"] for r in self.db.execute(f"PRAGMA table_info({tbl})")}:
                self.db.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {typ}")
        # 같은 세션이 같은 키로 예약을 두 번 만들 수 없다(재전송 중복 방지의 마지막 방어선)
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_bookings_idem ON bookings(session_id, idem_key) "
                        "WHERE idem_key IS NOT NULL")

    def _meta(self, k: str, default: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
            if r:
                return r["v"]
            self.db.execute("INSERT INTO meta(k, v) VALUES(?, ?)", (k, default))
            return default

    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            return self.db.execute(sql, args).rowcount

    def tx(self, stmts: list[tuple[str, tuple]]) -> None:
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                for sql, args in stmts:
                    self.db.execute(sql, args)
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def tx_run(self, fn):
        """fn(db) 를 BEGIN IMMEDIATE 한 트랜잭션 안에서 실행한다. 읽기(남은 자리 확인)와 쓰기(INSERT)를 한 묶음으로 둘 때 쓴다."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                out = fn(self.db)
                self.db.execute("COMMIT")
                return out
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def audit(self, actor: str, action: str, detail: Any = None) -> None:
        self.x("INSERT INTO audit(at, actor, action, detail) VALUES(?,?,?,?)",
               (iso(now()), actor, action, json.dumps(detail, ensure_ascii=False) if detail is not None else None))


# ---------------------------------------------------------------- 요청 본문
class SessionBody(BaseModel):
    nickname: str | None = Field(None, max_length=20)


class BookingBody(BaseModel):
    plan_id: str
    package_id: str
    party_size: int = Field(ge=1, le=8)
    party_ages: PartyAges | None = None   # 연령 구성(#379). 있으면 합계가 party_size 와 같아야 한다(예약 인원은 늘 합계)
    nickname: str = Field(min_length=1, max_length=20)
    # 탑승권 도착지(집, 확인 10). 없으면 plan 요청의 home/home_name, 그것도 없으면 집 없이 예약한다.
    home: dict | None = None          # {lat, lng, name?}
    home_name: str | None = Field(None, max_length=40)
    # 코스 시트에서 고른 귀가 선택지 번호(home_plan.home_options 의 순번). 없으면 계획의 기본(default) 선택지.
    home_option: int | None = Field(None, ge=0, le=9)
    # 고른 귀가 수단. 번호가 가리키는 선택지와 다르면 이 수단의 선택지를 찾는다(자차·택시는 home_plan.car·taxi 로 만든다).
    home_kind: Literal["transit", "taxi", "car"] | None = None
    # 정거장 번호 → 고른 금액권 액면(#698). 선택지에 없는 값은 무시하고 엔진 기본 액면을 쓴다.
    vouchers: dict[str, int] | None = Field(None, max_length=8)


class PayBody(BaseModel):
    method: str = "virtual"


class ShopLoginBody(BaseModel):
    shop_id: str
    pin: str = Field(min_length=4, max_length=8)


class CheckinBody(BaseModel):
    qr: str | None = None
    code: str | None = None


class OrgLoginBody(BaseModel):
    code: str


class DeparturesBody(BaseModel):
    event_id: str | None = None   # 없으면 시연 행사(주최사 콘솔 기본)
    sections: int = Field(6, ge=2, le=8)


class DemoShopBody(BaseModel):
    shop_id: str | None = Field(None, max_length=80)


class DemoExitBody(BaseModel):
    kind: str = Field(..., pattern="^(shop|org)$")


class DemoResetBody(BaseModel):
    end_in_min: int = Field(20, ge=0, le=240)


class DemoAdvanceBody(BaseModel):
    to: str = Field("end", pattern="^(end|depart)$")


# ---------------------------------------------------------------- 도우미
def new_code(store: Store) -> str:
    while True:
        c = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not store.one("SELECT 1 FROM bookings WHERE code=?", (c,)):
            return c


def qr_sig(store: Store, ticket_id: str) -> str:
    d = hmac.new(store.qr_secret, ticket_id.encode(), hashlib.sha256).digest()
    return base64.b32encode(d).decode().rstrip("=").lower()[:12]


def public_base(request: Request) -> str:
    env = os.environ.get("NCHALO_PUBLIC_URL", "").rstrip("/")
    return env or str(request.base_url).rstrip("/")


def set_cookie(resp, name: str, value: str, request: Request) -> None:
    resp.set_cookie(name, value, max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https", path="/")


def auth_row(store: Store, request: Request, kind: str, cookie: str) -> sqlite3.Row | None:
    """쿠키의 로그인(ref, role). 만료 시각(데모 세션)이 지났으면 없는 것으로 본다. 코드 로그인은 role·만료가 없다."""
    tok = request.cookies.get(cookie)
    if not tok:
        return None
    r = store.one("SELECT ref, role, expires_at FROM auth WHERE token=? AND kind=?", (tok, kind))
    if r and r["expires_at"]:
        exp = parse_t(r["expires_at"])
        if not exp or exp <= now():
            return None
    return r


def auth_ref(store: Store, request: Request, kind: str, cookie: str) -> str | None:
    r = auth_row(store, request, kind, cookie)
    return r["ref"] if r else None


def is_demo_auth(store: Store, request: Request, kind: str) -> bool:
    r = auth_row(store, request, kind, SHOP_COOKIE if kind == "shop" else ORG_COOKIE)
    return bool(r and r["role"] in (SHOP_DEMO, ORG_DEMO))


def session_id(store: Store, request: Request) -> str | None:
    sid = request.cookies.get(SID_COOKIE)
    if sid and store.one("SELECT 1 FROM sessions WHERE id=?", (sid,)):
        return sid
    return None


def require_session(store: Store, request: Request) -> str:
    sid = session_id(store, request)
    if not sid:
        # 원인 표시(#728): 쿠키가 아예 없음(no_cookie) / 쿠키는 있는데 DB에 없는 세션(unknown_session). 세션 id 는 남기지 않는다.
        why = "unknown_session" if request.cookies.get(SID_COOKIE) else "no_cookie"
        log.warning("no_session %s %s %s", why, request.method, request.url.path)
        raise err(401, "no_session", "세션이 없습니다. 처음 화면을 다시 열어 주세요.", reason=why)
    return sid


def owned_booking(store: Store, request: Request, booking_id: str) -> sqlite3.Row:
    """이 세션의 예약만(다른 사람 예약이면 404). 컨시어지 여행 중 도움(#276)도 같은 검사를 쓴다."""
    sid = require_session(store, request)
    b = store.one("SELECT b.* FROM bookings b JOIN booking_sessions s ON s.booking_id=b.id "
                  "WHERE b.id=? AND s.session_id=?", (booking_id, sid))
    if not b:
        raise err(404, "not_found", "예약을 찾을 수 없습니다.")
    return b


def require_shop(store: Store, request: Request) -> sqlite3.Row:
    ref = auth_ref(store, request, "shop", SHOP_COOKIE)
    shop = store.one("SELECT * FROM shops WHERE id=?", (ref,)) if ref else None
    if not shop:
        raise err(403, "forbidden", "거점 로그인이 필요합니다.")
    return shop


def require_org(store: Store, request: Request, write: bool = False) -> None:
    """write=True 는 실제 상태를 바꾸는 주최사 동작(배정·알림·시연 초기화 등). 데모 콘솔(org_demo)은 거절한다."""
    r = auth_row(store, request, "org", ORG_COOKIE)
    if not r:
        raise err(403, "forbidden", "주최사 로그인이 필요합니다.")
    if write and r["role"] == ORG_DEMO:
        raise err(403, "demo_readonly", DEMO_READONLY_MSG)


def euro(word: str) -> str:
    """'으로/로' 조사: 받침이 없거나 ㄹ 받침이면 '로'. 한글이 아니면(숫자·영문) 읽는 소리 기준으로 대충 고른다."""
    w = (word or "").strip()
    if not w:
        return "로"
    c = w[-1]
    if "가" <= c <= "힣":
        jong = (ord(c) - 0xAC00) % 28
        return "로" if jong in (0, 8) else "으로"
    return "으로" if c in "0136" else "로"


def check_stops(package: dict) -> list[dict]:
    """체크인 대상 정거장: 골목 정거장만(행사장 앵커 제외)."""
    return [s for s in (package.get("stops") or []) if isinstance(s, dict) and s.get("kind") == "alley"]


_KIND_KO = {"restaurant": "식당", "bar": "주점", "pub": "주점", "cafe": "카페", "dessert": "디저트 가게",
            "bakery": "빵집", "karaoke": "노래방", "game": "오락실", "culture": "문화 공간"}


_MARK = re.compile(r"\s*\((?:가상|virtual)\)|\[(?:가상|샘플|시연)\]\s*", re.IGNORECASE)


def clean_name(name) -> str:
    """이름에 남은 '(가상)'·'[시연]' 같은 표식을 지운다(#225). 예전에 저장된 거점·행사 이름에도 쓴다."""
    return _MARK.sub("", str(name or "")).strip()


def shop_name(stop: dict, lang: str = "ko") -> str:
    """거점 이름(#225). 정거장의 실제 상호(인허가 data/pois.json 이름, 없으면 real_place)를 그대로 쓴다.
    상호를 모르는 정거장만 골목 + 업종 + 가게마다 고정된 번호로 부른다(표식 없음). 내부 id(ref, shop_id)는 그대로다."""
    real = clean_name(stop.get("name")) or clean_name((stop.get("real_place") or {}).get("name"))
    if real:
        if lang == "en":
            from engine import textutil
            return textutil.to_english(real)
        return real
    ref = str(stop.get("ref") or f"{stop.get('lat')},{stop.get('lng')}")
    n = int(hashlib.sha1(ref.encode()).hexdigest(), 16) % 90 + 10  # 가게(ref)마다 고정(#64, #79)
    if lang == "en":
        from engine import enlocal, textutil
        alley_en = textutil.to_english((stop.get("alley_name") or "Alley").split("(")[0].strip())
        return f"{alley_en} {enlocal.kind_en(stop.get('poi_kind'))} #{n}"
    alley = (stop.get("alley_name") or "골목").split("(")[0].strip()
    kind = _KIND_KO.get(str(stop.get("poi_kind") or ""), "가게")
    return f"{alley} {kind} {n}호"


_FALLBACK_NAME = re.compile(r"^.+ (?:식당|주점|카페|디저트 가게|빵집|노래방|오락실|문화 공간|가게) \d{2}호$")
_POI_IDX: dict | None = None


def poi_of(ref) -> dict | None:
    """data/pois.json(인허가 상호) 한 곳. ref = POI id. 없으면 None."""
    global _POI_IDX
    if _POI_IDX is None:
        try:
            from engine import data as _edata
            _POI_IDX = {str(p.get("id")): p for p in _edata.pois() if isinstance(p, dict) and p.get("id")}
        except Exception:  # noqa: BLE001  데이터가 없으면 이름 보정 없이 간다
            _POI_IDX = {}
    return _POI_IDX.get(str(ref)) if ref else None


_VAGUE_BIZ = {"기타", "기타 휴게음식점", "일반조리판매", "식품소분업", "편의점"}


def stop_category(stop: dict, poi: dict | None = None) -> str | None:
    """탑승권 순서 줄의 업종('커피숍', '한식'). 인허가 업태(biz) → 카카오 분류 끝 → 종류(카페·식당). 모르면 None."""
    if stop.get("activity_label"):          # 놀거리: '코인노래방 1시간'(#activities)
        return str(stop["activity_label"])
    poi = poi or poi_of(stop.get("ref")) or {}
    for b in (stop.get("biz"), poi.get("biz"), (stop.get("real_place") or {}).get("category")):
        b = str(b or "").split(">")[-1].strip()
        if b and b not in _VAGUE_BIZ:
            return b
    return _KIND_KO.get(str(stop.get("poi_kind") or poi.get("kind") or "")) or None


def _kind_en(stop: dict) -> str | None:
    from engine import enlocal
    return enlocal.kind_en(stop.get("poi_kind")) if stop.get("poi_kind") else None


def real_stop_name(stop: dict) -> str:
    """정거장 실제 상호: 정거장 이름 → data/pois.json 의 같은 ref 이름 → real_place. 다 없을 때만 shop_name 대체 이름."""
    nm = clean_name(stop.get("name"))
    if nm and not _FALLBACK_NAME.match(nm):
        return nm
    poi = poi_of(stop.get("ref"))
    if poi and clean_name(poi.get("name")):
        return clean_name(poi.get("name"))
    return shop_name(stop)


def virtualize_names(packages, lang: str = "ko"):
    """패키지 정거장 이름을 화면용으로 다듬은 사본(#51 → #225). 예전에는 실제 상호를 가상 거점 이름으로 바꿨지만,
    이제는 실제 상호를 그대로 두고 이름이 없는 골목 정거장만 채운다. 이름 속 '(가상)' 표식은 지운다."""
    if not isinstance(packages, list):
        return packages
    out = []
    for p in packages:
        if not isinstance(p, dict):
            out.append(p)
            continue
        q = dict(p)
        stops = []
        for s in p.get("stops") or []:
            if isinstance(s, dict) and (s.get("kind") == "alley" or str(s.get("ref") or "").startswith("OA16094")):
                s = {**s, "name": real_stop_name(s) if lang != "en" else shop_name(s, lang)}
            stops.append(s)
        if "stops" in p:
            q["stops"] = stops
        out.append(q)
    return out


def _env_capacity() -> tuple[bool, int | None]:
    """(환경변수로 정했는가, 정원). 0 이하는 제한 없음(None). 숫자가 아니면 없는 것으로 본다."""
    raw = os.environ.get("NCHALO_SHOP_CAPACITY")
    if raw in (None, ""):
        return False, None
    try:
        n = int(raw)
    except ValueError:
        return False, None
    return True, (n if n > 0 else None)


def default_capacity() -> int | None:
    forced, n = _env_capacity()
    if forced:
        return n
    return DEFAULT_SHOP_CAPACITY


def shop_capacity_for(stop: dict) -> tuple[int | None, str]:
    """새 거점의 (정원, 근거). 환경변수 > 골목 정원 공식(가정치) > 기본값 순서."""
    forced, n = _env_capacity()
    if forced:
        return n, "환경변수 NCHALO_SHOP_CAPACITY"
    try:
        from engine import capacity as _cap
        got = _cap.shop_capacity(stop.get("alley_code"))
    except Exception as e:  # 엔진·자료가 없어도 예약은 막지 않는다
        log.info("거점 정원 공식 계산 실패, 기본값 사용: %r", e)
        got = None
    if got:
        return int(got["capacity"]), got["basis"]
    return DEFAULT_SHOP_CAPACITY, f"골목 근거 없어 기본값 {DEFAULT_SHOP_CAPACITY}명"


def request_fingerprint(body: "BookingBody") -> str:
    """멱등 키가 같을 때 요청 내용이 같은지 비교하는 지문."""
    parts = [body.plan_id, body.package_id, body.party_size, body.nickname.strip()]
    if body.home_option is not None:   # 예전 지문과 같게: 고른 귀가가 있을 때만 붙인다
        parts.append(body.home_option)
    if body.home_kind is not None:
        parts.append(body.home_kind)
    if body.vouchers:
        parts.append(sorted((str(k), int(v)) for k, v in body.vouchers.items()))
    raw = json.dumps(parts, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def reserved_seats(db: sqlite3.Connection, event_id: str, shop_id: str, now_t: dt.datetime) -> int:
    """이 거점을 지나는 살아 있는 예약의 party_size 합. 호출하는 쪽이 같은 트랜잭션 안에 있어야 한다."""
    hold_from = iso(now_t - dt.timedelta(minutes=PENDING_HOLD_MIN))
    r = db.execute(
        "SELECT COALESCE(SUM(b.party_size), 0) n FROM bookings b WHERE b.event_id=? "
        "AND (b.status IN ('confirmed','in_progress','completed') OR (b.status='pending_payment' AND b.created_at>=?)) "
        "AND EXISTS(SELECT 1 FROM json_each(b.package_json, '$.stops') j WHERE json_extract(j.value, '$.shop_id')=?)",
        (event_id, hold_from, shop_id)).fetchone()
    return int(r["n"])


def ensure_shop(store: Store, event_id: str, stop: dict) -> sqlite3.Row:
    ref = str(stop.get("ref") or f"{stop.get('lat')},{stop.get('lng')}")
    row = store.one("SELECT * FROM shops WHERE event_id=? AND ref=?", (event_id, ref))
    if row:
        name = real_stop_name(stop)
        old = row["name"] or ""
        # 예전 가상 이름·대체 이름('골목 카페 36호')은 실제 상호로 고친다(#225, 확인 10)
        if old != name and (old.endswith("(가상)") or (_FALLBACK_NAME.match(old) and not _FALLBACK_NAME.match(name))):
            store.x("UPDATE shops SET name=? WHERE id=?", (name, row["id"]))
            row = store.one("SELECT * FROM shops WHERE id=?", (row["id"],))
        return row
    sid = "sh_" + secrets.token_hex(5)
    pin = f"{secrets.randbelow(10**6):06d}"
    cap, basis = shop_capacity_for(stop)
    store.x("INSERT OR IGNORE INTO shops(id, event_id, ref, name, alley_code, alley_name, lat, lng, pin, capacity, "
            "capacity_basis) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (sid, event_id, ref, real_stop_name(stop), stop.get("alley_code"), stop.get("alley_name"),
             stop.get("lat"), stop.get("lng"), pin, cap, basis))
    return store.one("SELECT * FROM shops WHERE event_id=? AND ref=?", (event_id, ref))


def shift_to_departure(pkg: dict, depart_at: str | None) -> dict:
    """출발 배정이 계획한 공연장 출발 시각과 다르면, 정거장 예정 시각을 그만큼 옮긴다(#67).

    plan은 공연 종료 직후 출발을 가정해 계산하고, 주최사는 구역별로 출발을 늦춘다. 그대로 두면 2차 예정 시각이
    출발 시각보다 이른 예약이 생긴다. 원래 값은 eta_planned 로 남긴다. leave_at 이 없는 예전 예약은 그대로 둔다.
    막차 마감(home_plan.leave_by)은 옮기지 않는다.
    """
    leave, dep = parse_t(pkg.get("leave_at")), parse_t(depart_at)
    if not leave or not dep or leave == dep:
        return pkg
    delta = dep - leave
    out = dict(pkg)
    stops = []
    for s in pkg.get("stops") or []:
        s = dict(s)
        if s.get("eta"):
            s["eta_planned"] = s["eta"]
            s["eta"] = iso(parse_t(s["eta"]) + delta)
        stops.append(s)
    out["stops"] = stops
    h = pkg.get("home")
    if isinstance(h, dict) and h.get("arrive_iso") and parse_t(h["arrive_iso"]):
        t = parse_t(h["arrive_iso"]) + delta
        out["home"] = {**h, "arrive": t.astimezone(KST).strftime("%H:%M"), "arrive_iso": iso(t)}
    # home_plan.home_options 의 출발·도착 시각도 출발 배정만큼 옮겨 탑승권과 내 예약이 같은 시각을 쓰게 한다.
    hp = pkg.get("home_plan")
    if isinstance(hp, dict) and isinstance(hp.get("home_options"), list):
        shifted_opts = []
        for o in hp["home_options"]:
            if not isinstance(o, dict):
                shifted_opts.append(o)
                continue
            o2 = dict(o)
            for k in ("depart_at", "arrive_at"):
                if o2.get(k) and parse_t(o2[k]):
                    o2[k] = iso(parse_t(o2[k]) + delta)
            shifted_opts.append(o2)
        hp = {**hp, "home_options": shifted_opts}
        out["home_plan"] = hp
    # home_plan.leave_by 는 막차에서 거꾸로 잡은 마감이라 출발이 늦어져도 그대로 둔다(#68 검토).
    # 늦어진 마지막 정거장이 그 마감을 넘기면 화면이 경고하도록 표시만 한다.
    lb = parse_t(hp.get("leave_by")) if isinstance(hp, dict) and hp.get("leave_by") else None
    last = parse_t(stops[-1].get("eta")) if stops and stops[-1].get("eta") else None
    if lb and last and last > lb:
        out["late_for_last_train"] = True
    return out


def course_date_of(pkg: dict) -> str | None:
    """예약한 코스의 날짜(KST, YYYY-MM-DD, #633). 저장한 값, 예전 예약은 첫 가게 도착 시각의 날짜."""
    d = pkg.get("course_date")
    if isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", d):
        return d
    for s in pkg.get("stops") or []:
        t = parse_t(s.get("eta")) if isinstance(s, dict) else None
        if t:
            return t.astimezone(KST).date().isoformat()
    return None


def _course_night(t: dt.datetime) -> dt.date:
    """운행일(04시 전은 전날 밤)."""
    return (t - dt.timedelta(hours=4)).date()


def course_night_of(pkg: dict) -> str | None:
    """체크인이 열리는 밤의 날짜: 첫 가게 도착의 운행일(자정 넘긴 공연도 그 전날 밤), 없으면 course_date."""
    for s in pkg.get("stops") or []:
        t = parse_t(s.get("eta")) if isinstance(s, dict) else None
        if t:
            return _course_night(t.astimezone(KST)).isoformat()
    return course_date_of(pkg)


def booking_doc(store: Store, b: sqlite3.Row, base: str) -> dict:
    pkg = json.loads(b["package_json"])
    t = store.one("SELECT * FROM tickets WHERE booking_id=?", (b["id"],))
    d = store.one("SELECT * FROM departures WHERE booking_id=?", (b["id"],))
    if d:
        pkg = shift_to_departure(pkg, d["depart_at"])
    cks = store.q("SELECT * FROM checkins WHERE booking_id=? ORDER BY stop_index", (b["id"],))
    pkg = _repair_stops(store, pkg)
    return {
        "booking_id": b["id"], "code": b["code"], "status": b["status"], "nickname": b["nickname"],
        "party_size": b["party_size"], "event_id": b["event_id"], "course_date": course_date_of(pkg),
        "package": pkg, "price": json.loads(b["price_json"]), "paid_at": b["paid_at"],
        "qr": ({"url": f"{base}/#/checkin/{t['id']}.{t['sig']}", "ticket_id": t["id"]} if t else None),
        "departure": ({"section_id": d["section_id"], "depart_at": d["depart_at"], "gate": d["gate"],
                       "exit": _exit_of(d),
                       "first_stop": (pkg["stops"][0]["name"] if pkg.get("stops") else None), "message": d["message"]}
                      if d else None),
        "checkins": [{"stop_index": c["stop_index"], "shop_id": c["shop_id"], "at": c["at"],
                      "discount_won": c["discount_won"]} for c in cks],
        "created_at": b["created_at"], "updated_at": b["updated_at"],
        "cancelled_at": b["cancelled_at"] if "cancelled_at" in b.keys() else None,
    }


def _exit_of(d: sqlite3.Row) -> dict | None:
    """배정된 실제 출구 {id, name, short, lat, lng, approx, source}(#348). 출구 자료가 없는 공연장·예전 배정은 None."""
    raw = d["exit_json"] if "exit_json" in d.keys() else None
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _repair_stops(store: Store, pkg: dict) -> dict:
    """예전 예약의 대체 이름('골목 카페 36호')을 거점 ref 의 실제 상호로, 업종(category)이 없으면 채운다(확인 10). 저장값은 그대로."""
    stops = pkg.get("stops") or []
    if not any(isinstance(s, dict) and (not s.get("category") or _FALLBACK_NAME.match(str(s.get("name") or ""))) for s in stops):
        return pkg
    out = []
    for s in stops:
        if isinstance(s, dict) and s.get("shop_id"):
            r = store.one("SELECT ref, name FROM shops WHERE id=?", (s["shop_id"],))
            poi = poi_of(r["ref"]) if r else None
            s = dict(s)
            if poi and clean_name(poi.get("name")) and _FALLBACK_NAME.match(str(s.get("name") or "")):
                s["name"] = clean_name(poi["name"])
            if not s.get("category") and re.search(r"[가-힣]", str(s.get("name") or "")):  # 영어 예약은 한글 업종을 넣지 않는다
                s["category"] = stop_category({"ref": r["ref"] if r else None}, poi)
        out.append(s)
    return {**pkg, "stops": out}


def touch(store: Store, booking_id: str, status: str | None = None) -> None:
    if status:
        store.x("UPDATE bookings SET status=?, updated_at=? WHERE id=?", (status, iso(now()), booking_id))
    else:
        store.x("UPDATE bookings SET updated_at=? WHERE id=?", (iso(now()), booking_id))


def origin_of(pkg: dict) -> dict:
    """공연장(첫 정거장) 좌표와 계획한 출발 시각. 내 예약 지도의 출발점과 #67 시각 보정에 쓴다."""
    first = (pkg.get("stops") or [None])[0]
    if not isinstance(first, dict) or first.get("kind") == "alley":
        return {}
    out = {"leave_at": first.get("depart") or first.get("arrive")}
    if first.get("lat") is not None and first.get("lng") is not None:
        out["origin"] = {"name": first.get("name"), "lat": first.get("lat"), "lng": first.get("lng")}
    return out


def _ll_of(x) -> tuple[float, float] | None:
    if isinstance(x, dict) and isinstance(x.get("lat"), (int, float)) and isinstance(x.get("lng"), (int, float)):
        return float(x["lat"]), float(x["lng"])
    return None


def _home_station(ll: tuple[float, float]) -> tuple[dict | None, float | None]:
    """집에서 가장 가까운 지하철역(stations_seoul.json)과 걸어서 걸리는 분. 3km 밖이면 (None, None)."""
    try:
        from engine import data as _edata, geo as _geo
        sts = _edata.seoul_stations()
    except Exception:  # noqa: BLE001
        return None, None
    if not sts:
        return None, None
    st = min(sts, key=lambda x: _geo.dist_km(ll, (x["lat"], x["lng"])))
    if _geo.dist_km(ll, (st["lat"], st["lng"])) > 3.0:
        return None, None
    return st, round(_geo.walk_minutes((st["lat"], st["lng"]), ll))


def _geo_dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    from engine import geo as _geo
    return _geo.dist_km(a, b)


def _geo_route_factor() -> float:
    from engine import geo as _geo
    return _geo.ROUTE_FACTOR


def _picked_home_option(pkg: dict) -> dict | None:
    """계획·예약의 고른(또는 기본) 귀가 선택지. 없으면 None."""
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    if not isinstance(hp, dict):
        return None
    opts = [o for o in (hp.get("home_options") or []) if isinstance(o, dict) and isinstance(o.get("sections"), list)]
    if not opts:
        return None
    ch = pkg.get("home_choice") if isinstance(pkg.get("home_choice"), dict) else None
    if ch and ch.get("mode"):
        for o in opts:
            if o.get("default") and _mode_of(o) == ch["mode"]:
                return o
        for o in opts:
            if _mode_of(o) == ch["mode"]:
                return o
    return next((o for o in opts if o.get("default")), opts[0])


def _trivial_walk(sec: dict) -> bool:
    return (sec.get("mode") == "walk"
            and not (float(sec.get("minutes") or 0) >= 1)
            and not (float(sec.get("distance_m") or 0) >= 80))


def home_of(pkg: dict, req: dict | None = None, given: dict | None = None, given_name: str | None = None) -> dict | None:
    """탑승권 도착지(집) {name, label:'집', lat, lng, arrive(HH:MM), arrive_iso, station?, walk_min?, walk_m?} (확인 10).

    어디서: 예약 요청의 home/home_name → plan 요청(req)의 home/home_name → 계획의 'home' 정거장. 좌표도 이름도 없으면 None
    (막차 역을 도착지로 지어내지 않는다). 도착 시각·마지막 도보 구간은 고른 귀가 선택지(home_options)의 실제 구간을 먼저 쓴다.
    선택지가 없을 때만 계획의 집 정거장 도착 시각·가까운 역 어림, 집이 다를 때만 막차 기준 추정."""
    req = req or {}
    en = (pkg.get("meta") or {}).get("lang") == "en"
    stop = next((s for s in reversed(pkg.get("stops") or []) if isinstance(s, dict) and s.get("kind") == "home"), None)
    ll = _ll_of(given) or _ll_of(req.get("home")) or _ll_of(stop)
    generic = {"집", "Home", "home", ""}
    names = [given_name, (given or {}).get("name"), req.get("home_name"),
             (req.get("home") or {}).get("name") if isinstance(req.get("home"), dict) else None]
    names = [(stop or {}).get("name")] + names if en else names + [(stop or {}).get("name")]  # 영어 계획은 정거장 이름이 이미 영어
    name = next((clean_name(n) for n in names if clean_name(n) not in generic), None)
    if not ll and not name:
        return None
    out: dict = {"name": name, "label": "Home" if en else "집"}
    stop_ll = _ll_of(stop)
    same_home = stop is not None and (not ll or not stop_ll or _geo_dist(ll, stop_ll) <= 1.5)
    opt = _picked_home_option(pkg) if same_home else None
    opt_mode = _mode_of(opt) if opt else None
    if ll:
        out.update(lat=ll[0], lng=ll[1])
        # 실제 귀가 구간(home_options)이 있으면 마지막 도보 구간(역·분·거리)을 쓰고, 택시·자차면 역 도보를 붙이지 않는다.
        used_opt = False
        if opt is not None:
            used_opt = True
            if opt_mode == "transit":
                secs = [s for s in (opt.get("sections") or []) if isinstance(s, dict) and not _trivial_walk(s)]
                last = secs[-1] if secs else None
                if last and last.get("mode") == "walk":
                    prev_ride = next((s for s in reversed(secs[:-1]) if s.get("mode") in ("subway", "bus", "train")), None)
                    raw_from = last.get("from_name") or (prev_ride.get("to_name") if prev_ride else None)
                    stn = str(raw_from or "").removesuffix("역").strip() or None
                    if en and stn:
                        from engine import textutil
                        stn = textutil.to_english(stn)
                    if stn:
                        out["station"] = stn
                    out["walk_min"] = max(1, round(float(last.get("minutes") or 0)))
                    if _num(last.get("distance_m")) and float(last["distance_m"]) > 0:
                        out["walk_m"] = round(float(last["distance_m"]))
        if not used_opt:
            st, walk = _home_station(ll)
            if st:
                stn = str(st.get("name") or "").removesuffix("역") or None
                if en and stn:
                    from engine import textutil
                    stn = textutil.to_english(stn)
                out.update(station=stn, walk_min=walk)
        if not name and out.get("station"):  # 이름을 모르면 가까운 역 동네 이름으로 부른다(마곡나루 → 마곡나루)
            out["name"] = out["station"]
        elif not name:
            st, _ = _home_station(ll)
            if st:
                stn = str(st.get("name") or "").removesuffix("역") or None
                if en and stn:
                    from engine import textutil
                    stn = textutil.to_english(stn)
                if stn:
                    out["name"] = stn
    out["name"] = out.get("name") or ("Home" if en else "집")
    # 집 도착 시각의 값은 하나다: 고른 귀가 선택지(home_options)의 arrive_at → 계획의 집 정거장 도착 시각.
    # 계획의 집과 예약한 집이 다른 곳일 때만(집 정거장이 없거나 1.5km 넘게 떨어짐) 막차 기준으로 추정한다.
    t = None
    if opt is not None and opt.get("arrive_at"):
        try:
            t = parse_t(opt["arrive_at"])
        except (TypeError, ValueError):
            t = None
    if t is None and same_home:
        try:
            t = parse_t(stop.get("arrive"))
        except (TypeError, ValueError):
            t = None
    if t is None:
        hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan") or {}
        d = hp.get("detail") or {}
        if hp.get("mode") == "subway" and ll and d.get("last_train_iso") and _ll_of(d):
            try:
                ride = _geo_dist(_ll_of(d), ll) * _geo_route_factor() / 30.0 * 60.0
                t = parse_t(d["last_train_iso"]) + dt.timedelta(minutes=round(ride + (out.get("walk_min") or 10)))
            except (TypeError, ValueError):
                t = None
    if t is None and stop:
        try:
            t = parse_t(stop.get("arrive"))
        except (TypeError, ValueError):
            t = None
    if t is not None:
        out.update(arrive=t.astimezone(KST).strftime("%H:%M"), arrive_iso=iso(t))
    return out


_HOME_ROW = re.compile(r"^(귀가|Subway home|Bus home)")


def _mode_of(o: dict) -> str:
    """귀가 선택지의 수단: 'taxi' | 'car' | 'transit' (web course-b.js modeOfOption 과 같다)."""
    secs = [x for x in (o.get("sections") or []) if isinstance(x, dict)]
    if o.get("kind") == "car" or (secs and all(x.get("mode") == "car" for x in secs)):
        return "car"
    if o.get("kind") == "taxi" or (secs and all(x.get("mode") == "taxi" for x in secs)):
        return "taxi"
    return "transit"


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _plus_min(t: str | None, m) -> str | None:
    try:
        return (dt.datetime.fromisoformat(t) + dt.timedelta(minutes=float(m))).isoformat() if t and _num(m) else None
    except ValueError:
        return None


def synth_options(pkg: dict, hp: dict, base: list) -> list:
    """home_plan.taxi·car 로 만든 귀가 선택지(web course-b.js synthOptions 와 같은 규칙·순서). 그 수단이 home_options 에 없을 때만."""
    shops = [x for x in (pkg.get("stops") or []) if isinstance(x, dict) and x.get("kind") != "home"]
    last = shops[-1] if shops else {}
    d = next((o for o in base if o.get("default")), base[0] if base else {})
    d0 = d.get("depart_at") or last.get("depart") or last.get("arrive")
    at = [last["lat"], last["lng"]] if _num(last.get("lat")) and _num(last.get("lng")) else None
    have = {_mode_of(o) for o in base}
    out = []
    t = hp.get("taxi") if isinstance(hp.get("taxi"), dict) else None
    if "taxi" not in have and t and _num(t.get("minutes")) and _num(t.get("fare_won")):
        o = {"kind": "taxi", "default": False, "synthetic": True, "depart_at": d0, "arrive_at": _plus_min(d0, t["minutes"]),
             "total_min": t["minutes"], "fare_won": t["fare_won"], "source": "estimate" if t.get("approx") else t.get("source"),
             "sections": [{"mode": "taxi", "minutes": t["minutes"], "from_name": last.get("name"), "start_point": at}]}
        if isinstance(t.get("path"), list):
            o["path"] = t["path"]
        out.append(o)
    c = hp.get("car") if isinstance(hp.get("car"), dict) else None
    if "car" not in have and c and _num(c.get("minutes")):
        cost = (c.get("fuel_won") if _num(c.get("fuel_won")) else 0) + (c.get("toll_won") if _num(c.get("toll_won")) else 0)
        o = {"kind": "car", "default": False, "synthetic": True, "depart_at": d0, "arrive_at": _plus_min(d0, c["minutes"]),
             "total_min": c["minutes"], "cost_won": cost or None, "fuel_won": c.get("fuel_won"), "toll_won": c.get("toll_won"),
             "approx": bool(c.get("approx")) or c.get("source") != "kakao",
             "sections": [{"mode": "car", "minutes": c["minutes"], "from_name": last.get("name"), "start_point": at}]}
        tx = next((x for x in base + out if _mode_of(x) == "taxi" and isinstance(x.get("path"), list) and len(x["path"]) >= 2), None)
        path = c.get("path") if isinstance(c.get("path"), list) else c.get("geometry") if isinstance(c.get("geometry"), list) else tx["path"] if tx else None  # 자차 선이 없으면 택시 도로 선
        if path:
            o["path"] = path
        out.append(o)
    return out


def apply_home_option(pkg: dict, index: int | None, kind: str | None = None) -> dict:
    """고른 귀가 선택지를 패키지에 반영한 사본. 선택지가 없거나 번호·수단이 맞지 않으면 그대로.
    - 선택지 = home_options + home_plan.taxi·car 로 만든 것. 고른 것만 default:true, 스냅숏에 home_choice{index, kind, mode}.
    - 번호가 가리키는 선택지의 수단이 kind 와 다르면 그 수단의 첫 선택지(대중교통은 기본 길)를 고른다.
    - 집 도착 = 고른 길 도착. 택시·자차: 결제에서 귀가 대중교통 줄을 빼고 합계를 줄이며 0원 줄(separate_won)로 '따로 내요'를 남긴다."""
    if index is None and kind is None:
        return pkg
    hp = pkg.get("home_plan") or (pkg.get("ride_home") or {}).get("home_plan")
    if not isinstance(hp, dict):
        return pkg
    base = [o for o in (hp.get("home_options") or []) if isinstance(o, dict) and isinstance(o.get("sections"), list)]
    opts = base + synth_options(pkg, hp, base)
    if not opts:
        return pkg
    if index is None or not (0 <= index < len(opts)) or (kind and _mode_of(opts[index]) != kind):
        if not kind:
            return pkg
        cand = [i for i, o in enumerate(opts) if _mode_of(o) == kind]
        if kind == "transit":
            cand = [i for i in cand if opts[i].get("default")] or cand
        if not cand:
            return pkg
        index = cand[0]
    out = copy.deepcopy(pkg)
    hp2 = out.get("home_plan") or (out.get("ride_home") or {}).get("home_plan")
    opts = copy.deepcopy(opts)
    for i, o in enumerate(opts):
        o["default"] = i == index
    hp2["home_options"] = opts
    o = opts[index]
    mode = _mode_of(o)
    out["home_choice"] = {"index": index, "kind": o.get("kind"), "mode": mode}
    if o.get("arrive_at"):   # 집 도착 시각은 고른 길의 도착(탑승권·내 예약이 집 정거장 시각을 쓴다)
        for st in out.get("stops") or []:
            if isinstance(st, dict) and st.get("kind") == "home":
                st["arrive"] = o["arrive_at"]
    if mode != "transit" and isinstance(out.get("price"), dict):
        pr = out["price"]
        rows = [r for r in (pr.get("breakdown") or []) if isinstance(r, dict)]
        gone = [r for r in rows if _HOME_ROW.match(str(r.get("name") or ""))]
        keep = [r for r in rows if r not in gone]
        dl = sum(int(r.get("list") or 0) for r in gone)
        dp = sum(int(r.get("package") or 0) for r in gone)
        en = (out.get("meta") or {}).get("lang") == "en"
        fare = o.get("fare_won")
        if mode == "taxi" and _num(fare) and fare > 0:
            keep.append({"name": "Taxi home (paid separately)" if en else "귀가 택시 (따로 내요)", "kind": "taxi", "list": 0, "package": 0,
                         "separate_won": int(round(fare)), "approx": o.get("source") != "kakao_navi", "funded_by": ""})
        if mode == "car":
            cost = o.get("cost_won")
            keep.append({"name": "Driving home (paid separately)" if en else "귀가 자차 (따로 내요)", "kind": "car", "list": 0, "package": 0,
                         "separate_won": int(round(cost)) if _num(cost) else 0,
                         "minutes": int(round(o["total_min"])) if _num(o.get("total_min")) else None, "approx": True, "funded_by": ""})
        pr["breakdown"] = keep
        if "list_total" in pr:
            pr["list_total"] = int(pr.get("list_total") or 0) - dl
        if "package_total" in pr:
            pr["package_total"] = int(pr.get("package_total") or 0) - dp
        if "saving" in pr:
            pr["saving"] = int(pr.get("saving") or 0) - (dl - dp)
    return out


def snapshot_package(store: Store, event_id: str, pkg: dict, party: int, req: dict | None = None,
                     home: dict | None = None, home_name: str | None = None) -> tuple[dict, dict]:
    """예약에 남길 패키지 요약과 가격. 가격은 서버가 plan 결과로 다시 계산한다(1인 가격 × 인원)."""
    stops = []
    en = (pkg.get("meta") or {}).get("lang") == "en"
    for i, s in enumerate(check_stops(pkg)):
        shop = ensure_shop(store, event_id, s)
        item = s.get("item") or {}
        stops.append({"index": i, "shop_id": shop["id"], "name": (s.get("name") or shop["name"]) if en else real_stop_name(s),
                      "category": _kind_en(s) if en else stop_category(s), "alley_name": s.get("alley_name"),
                      "tier": s.get("tier"),   # 핫플·숨은 핫플(#651), 내 예약 종류 줄에 글자로
                      "item": item.get("name"), "poi_kind": s.get("poi_kind"),
                      **({"voucher_face": int(item["voucher"].get("face") or item.get("list") or 0),
                          "paid_won": int(item.get("package") or 0)} if item.get("voucher") else {}),
                      "eta": s.get("arrive"), "lat": s.get("lat"), "lng": s.get("lng"),
                      # 내 예약 가게 시트(12-19): 1인 정가·결제가, 카카오맵 리뷰 링크, 머무는 분(계획 때 값 그대로)
                      **({"price_list": int(item["list"]), "price_pay": int(item["package"])}
                         if isinstance(item.get("list"), (int, float)) and isinstance(item.get("package"), (int, float)) else {}),
                      **({"review_url": _review_url(s)} if _review_url(s) else {}),
                      **({"dwell_min": s["dwell_min"]} if isinstance(s.get("dwell_min"), (int, float)) else {}),
                      "discount_won": max(0, int(item.get("list", 0)) - int(item.get("package", 0))) * party})
    p = pkg.get("price") or {}
    per = bool(p.get("per_person", True))
    mul = party if per else 1
    price = {"list_total": int(p.get("list_total", 0)) * mul, "package_total": int(p.get("package_total", 0)) * mul,
             "saving": int(p.get("saving", 0)) * mul,
             "per_person": int(p.get("package_total", 0)) if per else round(int(p.get("package_total", 0)) / party)}
    snap = {"package_id": pkg.get("id"), "title": (pkg.get("title") if en else pkg.get("title_ko") or pkg.get("title")), "area": pkg.get("area"),
            **({"mode": pkg["mode"]} if pkg.get("mode") else {}),
            "stops": stops, "ride_home": pkg.get("ride_home"), "home_plan": pkg.get("home_plan"),
            "after_last_train": pkg.get("after_last_train"), **origin_of(pkg),
            **{k: pkg[k] for k in ("package_name", "package_name_ko", "package_name_en") if pkg.get(k)}}   # 내 예약에 보일 패키지 이름
    if pkg.get("home_choice"):
        snap["home_choice"] = pkg["home_choice"]
    if isinstance(pkg.get("exit_wave"), dict):
        snap["exit_wave"] = pkg["exit_wave"]   # 퇴장 순서(#688)
    first_t = parse_t((req or {}).get("start")) or next((parse_t(s.get("eta")) for s in snap["stops"] if s.get("eta")), None)
    if first_t:
        snap["course_date"] = first_t.astimezone(KST).date().isoformat()   # 예약에 코스 날짜를 남긴다(#633)
    home = home_of(pkg, req, home, home_name)
    if home:
        snap["home"] = home
    return snap, price


def parse_qr(raw: str) -> tuple[str, str] | None:
    s = raw.strip()
    if "#/checkin/" in s:
        s = s.split("#/checkin/", 1)[1]
    s = s.split("?")[0].strip("/")
    if "." not in s:
        return None
    tid, sig = s.split(".", 1)
    return (tid, sig) if tid.startswith("t_") else None


# ---------------------------------------------------------------- 라우트
def register_booking_routes(app: FastAPI, deps: Any, store: Store | None = None) -> Store:
    st = deps.st
    store = store or Store()
    app.state.booking_store = store

    def venue_ll(extra: dict) -> dict:
        """공연장 좌표: 행사 json에 없으면 시연 행사의 기준 행사(ev-001 = KSPO DOME)에서 가져온다(#88)."""
        if extra.get("lat") is not None:
            return {"lat": extra.get("lat"), "lng": extra.get("lng")}
        for e in st.store.get("events", []) or []:
            if isinstance(e, dict) and e.get("id") == extra.get("base") and e.get("lat") is not None:
                return {"lat": e.get("lat"), "lng": e.get("lng")}
        return {"lat": None, "lng": None}

    def find_event(event_id: str) -> dict | None:
        r = store.one("SELECT * FROM events WHERE id=?", (event_id,))
        if r:
            try:
                extra = json.loads(r["json"] or "{}") if "json" in r.keys() else {}
            except ValueError:
                extra = {}
            return {"id": r["id"], "title": r["title"], "venue_code": r["venue_code"], "venue_name": r["venue_name"],
                    "area": r["area"], "end": r["end_time"], "expected_attendance": r["attendance"],
                    "is_demo": bool(r["is_demo"]), "companion": bool(extra.get("companion")), **venue_ll(extra)}
        for e in st.store.get("events", []) or []:
            if isinstance(e, dict) and e.get("id") == event_id:
                return e
        return None

    # ------------------------------------------------ 관객
    @app.post("/api/session")
    def create_session(request: Request, body: SessionBody | None = None):
        sid = session_id(store, request)
        nick = (body.nickname.strip() if body and body.nickname else None) or None
        if sid:
            store.x("UPDATE sessions SET last_seen=?, nickname=COALESCE(?, nickname) WHERE id=?", (iso(now()), nick, sid))
        else:
            sid = "s_" + secrets.token_urlsafe(18)
            store.x("INSERT INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)",
                    (sid, nick, iso(now()), iso(now())))
        r = store.one("SELECT * FROM sessions WHERE id=?", (sid,))
        resp = ok({"session_id": sid, "nickname": r["nickname"], "created_at": r["created_at"]})
        set_cookie(resp, SID_COOKIE, sid, request)
        return resp

    @app.get("/api/plans/{plan_id}")
    def get_plan(plan_id: str):
        p = store.one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if not p:
            raise err(404, "not_found", "패키지 목록을 찾을 수 없습니다.")
        if parse_t(p["expires_at"]) < now():
            raise err(410, "plan_expired", "패키지 목록이 만료되었습니다. 다시 검색해 주세요.")
        from .places import attach_real_places  # 상세 화면 새로고침용: 참고용 실제 가게 정보를 붙인다
        return ok({"plan_id": p["id"], "request": json.loads(p["request_json"]),
                   "packages": attach_real_places(json.loads(p["packages_json"])), "expires_at": p["expires_at"]})

    @app.get("/api/plans/{plan_id}/seats")
    def plan_seats(plan_id: str, party_size: int = Query(2, ge=1, le=12)):
        """이 인원이 그대로 예약되는 패키지만 가려 준다(#649). 409 뒤 '다른 동선 보기'가 자리가 모자란 같은 코스를 다시 고르게 하지 않는다.
        읽기 전용: 예약 잡기와 같은 정원 계산(reserved_seats)으로, 모자라거나 마감한 가게와 남은 자리를 알려 준다."""
        p = store.one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if not p:
            raise err(404, "not_found", "패키지 목록을 찾을 수 없습니다.")
        if parse_t(p["expires_at"]) < now():
            raise err(410, "plan_expired", "패키지 목록이 만료되었습니다. 다시 검색해 주세요.")
        req = json.loads(p["request_json"])
        event_id = req.get("event_id") or f"free-{req.get('area')}-{(req.get('start') or '')[:10]}"
        t_now, rows = now(), []
        snaps = [(pkg, snapshot_package(store, event_id, pkg, party_size, req)[0]) for pkg in json.loads(p["packages_json"])]
        with store.lock:
            for pkg, snap in snaps:
                short = []
                for sh in sorted({x["shop_id"] for x in snap["stops"]}):
                    shop = store.db.execute("SELECT * FROM shops WHERE id=?", (sh,)).fetchone()
                    if shop["closed_at"]:
                        short.append({"shop_id": sh, "name": shop["name"], "remaining": 0, "closed": True})
                    elif shop["capacity"] is not None:
                        left = max(int(shop["capacity"]) - reserved_seats(store.db, event_id, sh, t_now), 0)
                        if party_size > left:
                            short.append({"shop_id": sh, "name": shop["name"], "remaining": left, "closed": False})
                rows.append({"package_id": pkg.get("id"), "bookable": not short, "short": short})
        return ok({"plan_id": plan_id, "party_size": party_size, "packages": rows})

    @app.post("/api/plans/{plan_id}/packages/{package_id}/home-route")
    def upgrade_home_route(plan_id: str, package_id: str):
        """상세를 열 때: 귀가 구간이 자체 라우터·근사면 카카오 실제 경로로 올려 그 패키지를 돌려준다(home_upgrade.py)."""
        p = store.one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if not p:
            raise err(404, "not_found", "패키지 목록을 찾을 수 없습니다.")
        if parse_t(p["expires_at"]) < now():
            raise err(410, "plan_expired", "패키지 목록이 만료되었습니다. 다시 검색해 주세요.")
        from .home_upgrade import upgrade_package
        from .places import attach_real_places
        pkg = upgrade_package(store, plan_id, package_id)
        if pkg is None:
            raise err(404, "not_found", "그 패키지를 찾을 수 없습니다.")
        return ok({"plan_id": plan_id, "package": attach_real_places([pkg])[0]})

    @app.post("/api/bookings", status_code=201)
    def create_booking(body: BookingBody, request: Request):
        sid = require_session(store, request)
        if body.party_ages is not None and body.party_ages.total != body.party_size:
            raise err(422, "validation", "party_ages 의 합계가 party_size 와 같아야 합니다.")
        p = store.one("SELECT * FROM plans WHERE id=?", (body.plan_id,))
        if not p:
            raise err(404, "not_found", "패키지 목록을 찾을 수 없습니다. 다시 검색해 주세요.")
        if parse_t(p["expires_at"]) < now():
            raise err(410, "plan_expired", "패키지 목록이 만료되었습니다. 다시 검색해 주세요.")
        pkg = next((x for x in json.loads(p["packages_json"]) if x.get("id") == body.package_id), None)
        if not pkg:
            raise err(404, "not_found", "그 패키지를 찾을 수 없습니다.")
        if pkg.get("sold_out_reason"):   # 매진 패키지는 예약을 받지 않는다(#759, 사용성 시험 N04)
            raise err(409, "sold_out", str(pkg["sold_out_reason"]) + " 다른 패키지를 골라 주세요.")
        from .home_upgrade import upgrade_package   # 귀가 구간이 아직 자체 라우터면 예약 전에 실제 경로로(저장본이 예약 스냅샷이 된다)
        pkg = upgrade_package(store, body.plan_id, body.package_id) or pkg
        pkg = apply_home_option(pkg, body.home_option, body.home_kind)
        if body.vouchers:                       # 상세에서 고른 금액권 액면(#698): 서버가 같은 규칙으로 값을 다시 센다
            from engine import voucher as _voucher
            pkg = _voucher.apply_faces(pkg, body.vouchers)
        req = json.loads(p["request_json"])
        event_id = req.get("event_id") or f"free-{req.get('area')}-{(req.get('start') or '')[:10]}"
        key = request.headers.get("Idempotency-Key")
        key = key.strip() if key is not None else None
        if key is not None and not (1 <= len(key) <= IDEM_KEY_MAX):
            raise err(422, "validation", f"Idempotency-Key 는 1~{IDEM_KEY_MAX}자여야 합니다.")
        fp = request_fingerprint(body) if key else None

        def replay(db) -> sqlite3.Row | None:
            """같은 세션·같은 키의 예약이 있으면 돌려주고, 내용이 다르면 409."""
            if not key:
                return None
            old = db.execute("SELECT * FROM bookings WHERE session_id=? AND idem_key=?", (sid, key)).fetchone()
            if old and old["idem_fp"] != fp:
                raise err(409, "idempotency_conflict", "같은 Idempotency-Key 로 다른 내용의 예약을 보낼 수 없습니다.")
            return old

        with store.lock:
            found = replay(store.db)
        if found:
            return ok(booking_doc(store, found, public_base(request)), status_code=200)
        if pkg.get("exit_wave"):   # 파동 정원이 찼으면 다음 파동으로(#688)
            with store.lock:
                pkg = _ewb.place(pkg, body.party_size,
                                 _ewb.loads(store.db, event_id, _ewb.hold_from(now(), PENDING_HOLD_MIN)))
        snap, price = snapshot_package(store, event_id, pkg, body.party_size, req, body.home, body.home_name)
        if body.party_ages is not None:
            snap["party_ages"] = body.party_ages.model_dump()
        bid, code = "b_" + secrets.token_hex(8), new_code(store)

        def write(db):
            # 읽기(재전송·마감·정원)와 INSERT 를 같은 BEGIN IMMEDIATE 안에서 한다. 동시 요청이 같은 남은 자리를 보지 못한다.
            again = replay(db)
            if again:
                return again, False
            t_now = now()
            for sh in sorted({s["shop_id"] for s in snap["stops"]}):
                shop = db.execute("SELECT * FROM shops WHERE id=?", (sh,)).fetchone()
                if shop["closed_at"]:
                    raise err(409, "closed", f"{shop['name']}은(는) 마감해 새 예약을 받지 않습니다.", shop_id=sh)
                cap = shop["capacity"]
                if cap is not None:
                    left = max(int(cap) - reserved_seats(db, event_id, sh, t_now), 0)
                    if body.party_size > left:
                        raise err(409, "sold_out",
                                  f"{shop['name']}의 남은 자리가 {left}석이라 {body.party_size}명은 예약할 수 없습니다. "
                                  "다른 패키지를 골라 주세요.", shop_id=sh, remaining=left)
            t = iso(t_now)
            db.execute("INSERT INTO bookings(id, code, session_id, event_id, plan_id, package_id, package_json, party_size, "
                       "nickname, price_json, status, created_at, updated_at, idem_key, idem_fp) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (bid, code, sid, event_id, body.plan_id, body.package_id, json.dumps(snap, ensure_ascii=False),
                        body.party_size, body.nickname.strip(), json.dumps(price), "pending_payment", t, t, key, fp))
            db.execute("INSERT INTO booking_sessions(booking_id, session_id) VALUES(?,?)", (bid, sid))
            _ewb.record(db, bid, event_id, snap.get("exit_wave"), body.party_size, t)
            return db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone(), True

        b, created = store.tx_run(write)
        if created:
            store.audit(sid, "booking.create", {"booking_id": bid, "code": code})
        return ok(booking_doc(store, b, public_base(request)), status_code=201 if created else 200)

    def my_booking(request: Request, booking_id: str) -> sqlite3.Row:
        return owned_booking(store, request, booking_id)

    @app.post("/api/bookings/{booking_id}/pay")
    def pay(booking_id: str, request: Request, body: PayBody | None = None):
        b = my_booking(request, booking_id)
        if b["status"] == "pending_payment":
            tid = "t_" + secrets.token_urlsafe(12)
            t = iso(now())
            store.tx([
                ("UPDATE bookings SET status='confirmed', paid_at=?, updated_at=? WHERE id=?", (t, t, booking_id)),
                ("INSERT OR IGNORE INTO tickets(id, booking_id, sig, created_at) VALUES(?,?,?,?)",
                 (tid, booking_id, qr_sig(store, tid), t)),
            ])
            store.audit(b["session_id"], "booking.pay", {"booking_id": booking_id, "method": (body.method if body else "virtual")})
            pref = getattr(app.state, "preference", None)
            if pref is not None:  # 결제 확정 = 보여 준 코스 중 이 패키지를 골랐다(요청당 한 번, #127)
                pref.on_confirmed(b)
        elif b["status"] == "cancelled":
            raise err(409, "cancelled", "취소된 예약입니다.")
        return ok(booking_doc(store, store.one("SELECT * FROM bookings WHERE id=?", (booking_id,)), public_base(request)))

    @app.get("/api/bookings/me")
    def my_bookings(request: Request):
        sid = require_session(store, request)
        rows = store.q("SELECT b.* FROM bookings b JOIN booking_sessions s ON s.booking_id=b.id "
                       "WHERE s.session_id=? ORDER BY b.created_at DESC", (sid,))
        base = public_base(request)
        return ok({"bookings": [booking_doc(store, b, base) for b in rows], "server_time": iso(now())})

    @app.get("/api/bookings/lookup")
    def lookup(code: str, request: Request):
        b = store.one("SELECT * FROM bookings WHERE code=?", (code.strip().upper(),))
        if not b:
            raise err(404, "not_found", "그 예약 번호가 없습니다.")
        sid = session_id(store, request)
        if sid:
            store.x("INSERT OR IGNORE INTO booking_sessions(booking_id, session_id) VALUES(?,?)", (b["id"], sid))
        return ok(booking_doc(store, b, public_base(request)))

    @app.post("/api/bookings/{booking_id}/cancel")
    def cancel(booking_id: str, request: Request):
        b = my_booking(request, booking_id)
        if b["status"] not in ("confirmed", "pending_payment"):
            raise err(409, "not_cancellable", "체크인을 시작했거나 끝난 예약은 취소할 수 없습니다.")
        touch(store, booking_id, "cancelled")
        store.x("UPDATE bookings SET cancelled_at=? WHERE id=?", (iso(now()), booking_id))
        store.audit(b["session_id"], "booking.cancel", {"booking_id": booking_id})
        return ok(booking_doc(store, store.one("SELECT * FROM bookings WHERE id=?", (booking_id,)), public_base(request)))

    # ------------------------------------------------ 거점
    @app.get("/api/shops")
    def shops(event_id: str | None = None):
        if event_id:
            rows = store.q("SELECT * FROM shops WHERE event_id=? ORDER BY name", (event_id,))
        else:  # 거점 로그인 목록: 최신 시연 행사 거점 + 예약이 살아 있는 행사의 거점만(#60)
            rows = store.q(
                "SELECT s.* FROM shops s WHERE s.event_id=(SELECT id FROM events WHERE is_demo=1 ORDER BY end_time DESC LIMIT 1) "
                "OR EXISTS(SELECT 1 FROM bookings b WHERE b.event_id=s.event_id AND b.status IN ('confirmed','in_progress')) "
                "ORDER BY (s.event_id LIKE 'demo-%') DESC, s.name")
        return ok({"shops": [{"shop_id": r["id"], "event_id": r["event_id"], "name": r["name"],
                              "alley_code": r["alley_code"], "alley_name": r["alley_name"], "lat": r["lat"],
                              "lng": r["lng"], "closed_at": r["closed_at"]} for r in rows]})

    @app.post("/api/shop/login")
    def shop_login(body: ShopLoginBody, request: Request):
        shop = store.one("SELECT * FROM shops WHERE id=?", (body.shop_id,))
        if not shop or not hmac.compare_digest(str(shop["pin"]).encode(), body.pin.strip().encode()):  # 비ASCII 입력도 403(#667)
            raise err(403, "forbidden", "가게 또는 PIN이 맞지 않습니다.")
        tok = secrets.token_urlsafe(24)
        store.x("INSERT INTO auth(token, kind, ref, created_at) VALUES(?,?,?,?)", (tok, "shop", shop["id"], iso(now())))
        resp = ok({"shop_id": shop["id"], "name": shop["name"], "event_id": shop["event_id"]})
        set_cookie(resp, SHOP_COOKIE, tok, request)
        return resp

    def shop_items(shop: sqlite3.Row) -> list[dict]:
        out = []
        for b in store.q("SELECT * FROM bookings WHERE event_id=? AND status IN ('confirmed','in_progress','completed')",
                         (shop["event_id"],)):
            d = store.one("SELECT depart_at FROM departures WHERE booking_id=?", (b["id"],))
            pkg = json.loads(b["package_json"])
            for s in (shift_to_departure(pkg, d["depart_at"]) if d else pkg).get("stops", []):
                if s.get("shop_id") == shop["id"]:
                    c = store.one("SELECT at FROM checkins WHERE booking_id=? AND stop_index=?", (b["id"], s["index"]))
                    out.append({"booking_id": b["id"], "code": b["code"], "nickname": b["nickname"],
                                "party_size": b["party_size"], "stop_index": s["index"], "eta": s.get("eta"),
                                "checked_in_at": c["at"] if c else None})
        return sorted(out, key=lambda x: (x["checked_in_at"] is not None, x["eta"] or ""))

    @app.get("/api/shop/today")
    def shop_today(request: Request):
        shop = require_shop(store, request)
        items = shop_items(shop)
        return ok({"shop": {"shop_id": shop["id"], "name": shop["name"], "event_id": shop["event_id"],
                            "alley_name": shop["alley_name"], "closed_at": shop["closed_at"],
                            "demo": is_demo_auth(store, request, "shop")},
                   "items": items,
                   "counts": {"expected": len(items), "checked_in": sum(1 for i in items if i["checked_in_at"])}})

    @app.post("/api/checkins")
    def checkin(body: CheckinBody, request: Request):
        shop = require_shop(store, request)
        if shop["closed_at"]:
            raise err(409, "closed", "오늘 마감한 거점입니다.")
        b = None
        if body.qr:
            parsed = parse_qr(body.qr)
            if not parsed:
                raise err(400, "invalid_qr", "N차로 QR이 아닙니다.")
            tid, sig = parsed
            t = store.one("SELECT * FROM tickets WHERE id=?", (tid,))
            if not t or not hmac.compare_digest(str(t["sig"]).encode(), sig.encode()) or not hmac.compare_digest(qr_sig(store, tid).encode(), sig.encode()):
                raise err(400, "invalid_qr", "QR이 올바르지 않습니다.")
            b = store.one("SELECT * FROM bookings WHERE id=?", (t["booking_id"],))
        elif body.code:
            b = store.one("SELECT * FROM bookings WHERE code=?", (body.code.strip().upper(),))
        if b and is_demo_auth(store, request, "shop") and not store.one(
                "SELECT 1 FROM events WHERE id=? AND is_demo=1", (b["event_id"],)):
            b = None  # 데모 거점은 시연 행사 예약만 본다(다른 행사 예약은 있는지도 알리지 않는다)
        if not b:
            raise err(404, "not_found", "예약을 찾을 수 없습니다.")
        snap = json.loads(b["package_json"])
        day = course_night_of(snap)
        if day and day > _course_night(now()).isoformat():   # 아직 오지 않은 날의 예약은 그 날부터 체크인(#633)
            raise err(409, "not_today", f"{int(day[5:7])}월 {int(day[8:10])}일 예약이라 그 날부터 체크인할 수 있어요.", course_date=day)
        stops = snap.get("stops", [])
        mine = [s for s in stops if s.get("shop_id") == shop["id"]]
        if not mine:
            raise err(409, "wrong_shop", "이 거점이 들어 있지 않은 예약입니다.", stops=[s.get("name") for s in stops])
        stop = mine[0]
        prev = store.one("SELECT at FROM checkins WHERE booking_id=? AND stop_index=?", (b["id"], stop["index"]))
        if prev:
            raise err(409, "already_checked_in", "이미 체크인한 예약입니다.", at=prev["at"])
        if b["status"] not in ("confirmed", "in_progress"):
            msg = {"pending_payment": "결제 전 예약입니다.", "cancelled": "취소된 예약입니다.",
                   "completed": "이미 모든 거점을 거친 예약입니다."}.get(b["status"], "체크인할 수 없는 예약입니다.")
            raise err(409, b["status"], msg)
        t = iso(now())
        disc = int(stop.get("discount_won") or 0)
        try:
            store.x("INSERT INTO checkins(booking_id, shop_id, stop_index, at, discount_won) VALUES(?,?,?,?,?)",
                    (b["id"], shop["id"], stop["index"], t, disc))
        except sqlite3.IntegrityError:
            raise err(409, "already_checked_in", "이미 체크인한 예약입니다.")
        done = store.one("SELECT COUNT(*) n FROM checkins WHERE booking_id=?", (b["id"],))["n"]
        touch(store, b["id"], "completed" if done >= len(stops) else "in_progress")
        store.audit(f"shop:{shop['id']}", "checkin", {"booking_id": b["id"], "stop_index": stop["index"]})
        doc = booking_doc(store, store.one("SELECT * FROM bookings WHERE id=?", (b["id"],)), public_base(request))
        return ok({"ok": True, "booking": doc, "stop_index": stop["index"], "discount_won": disc})

    @app.post("/api/shop/close")
    def shop_close(request: Request):
        shop = require_shop(store, request)
        if is_demo_auth(store, request, "shop"):
            raise err(403, "demo_readonly", "데모에서는 실제로 마감하지 않아요")
        t = shop["closed_at"] or iso(now())
        store.x("UPDATE shops SET closed_at=? WHERE id=?", (t, shop["id"]))
        return ok({"closed_at": t})

    # ------------------------------------------------ 주최사
    @app.post("/api/organizer/login")
    def org_login(body: OrgLoginBody, request: Request):
        want = os.environ.get("NCHALO_ORG_CODE", "")
        if not want:
            want = "nchalo-demo"
            log.warning("NCHALO_ORG_CODE 없음: 로컬 기본 운영자 코드 사용")
        if not hmac.compare_digest(body.code.strip().encode(), want.encode()):  # 비ASCII 입력도 403(#667)
            raise err(403, "forbidden", "운영자 코드가 맞지 않습니다.")
        tok = secrets.token_urlsafe(24)
        store.x("INSERT INTO auth(token, kind, ref, created_at) VALUES(?,?,?,?)", (tok, "org", "org", iso(now())))
        resp = ok({"ok": True})
        set_cookie(resp, ORG_COOKIE, tok, request)
        return resp

    # ------------------------------------------------ 데모로 둘러보기 (코드 없이, 2시간, 실제 상태는 못 바꾼다)
    from collections import deque
    from .guards import client_ip
    _demo_hits: dict[str, deque] = {}
    _demo_lock = threading.Lock()

    def demo_rate(request: Request) -> None:
        """데모 입구는 IP마다 1분에 DEMO_RATE_PER_MIN 번까지."""
        ip = client_ip(request.scope)
        t = now().timestamp()
        with _demo_lock:
            if len(_demo_hits) > 5000:
                _demo_hits.clear()
            q = _demo_hits.setdefault(ip, deque())
            while q and q[0] <= t - 60:
                q.popleft()
            if len(q) >= DEMO_RATE_PER_MIN:
                raise err(429, "rate_limited", "잠시 뒤 다시 눌러 주세요.")
            q.append(t)

    def demo_token(kind: str, ref: str, role: str) -> str:
        tok = secrets.token_urlsafe(24)
        t = now()
        store.x("INSERT INTO auth(token, kind, ref, created_at, role, expires_at) VALUES(?,?,?,?,?,?)",
                (tok, kind, ref, iso(t), role, iso(t + dt.timedelta(minutes=DEMO_SESSION_MIN))))
        return tok

    def set_demo_cookie(resp, name: str, tok: str, request: Request) -> None:
        resp.set_cookie(name, tok, max_age=DEMO_SESSION_MIN * 60, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")

    def demo_shop_rows() -> list[sqlite3.Row]:
        ev = store.one("SELECT id FROM events WHERE is_demo=1 ORDER BY end_time DESC LIMIT 1")
        rows = store.q("SELECT * FROM shops WHERE event_id=? ORDER BY name", (ev["id"],)) if ev else []
        return sorted(rows, key=lambda r: -len(shop_items(r)))  # 올 예약이 있는 가게부터(둘러볼 게 있게)

    @app.get("/api/demo/shops")
    def demo_shops():
        return ok({"shops": [{"shop_id": r["id"], "event_id": r["event_id"], "name": r["name"],
                              "alley_name": r["alley_name"]} for r in demo_shop_rows()]})

    @app.post("/api/demo/shop")
    def demo_shop(request: Request, body: DemoShopBody | None = None):
        demo_rate(request)
        rows = demo_shop_rows()
        if not rows:
            raise err(404, "not_found", "시연 거점이 아직 없어요.")
        want = body.shop_id if body else None
        shop = next((r for r in rows if r["id"] == want), None) if want else rows[0]
        if not shop:
            raise err(404, "not_found", "시연 거점이 아니에요.")
        resp = ok({"shop_id": shop["id"], "name": shop["name"], "event_id": shop["event_id"], "demo": True,
                   "expires_in_min": DEMO_SESSION_MIN})
        set_demo_cookie(resp, SHOP_COOKIE, demo_token("shop", shop["id"], SHOP_DEMO), request)
        return resp

    @app.post("/api/demo/org")
    def demo_org(request: Request):
        demo_rate(request)
        resp = ok({"ok": True, "demo": True, "expires_in_min": DEMO_SESSION_MIN})
        set_demo_cookie(resp, ORG_COOKIE, demo_token("org", "org", ORG_DEMO), request)
        return resp

    @app.post("/api/demo/user")
    def demo_user(request: Request):
        """데모 관객 입구(로그인 화면 "데모로 둘러보기"): 들어올 때마다 새 관객 세션(sd_…)을 준다.
        이전 데모의 예약·취향이 이어지지 않는다. 6시간 뒤 쿠키가 끝나고, 들어올 때 오래되거나 넘치는 데모 세션을 지운다."""
        demo_rate(request)
        prune_demo_users()
        sid = "sd_" + secrets.token_urlsafe(18)
        t = iso(now())
        store.x("INSERT INTO sessions(id, nickname, created_at, last_seen) VALUES(?,?,?,?)", (sid, None, t, t))
        resp = ok({"session_id": sid, "demo": True, "expires_in_min": DEMO_USER_HOURS * 60})
        resp.set_cookie(SID_COOKIE, sid, max_age=DEMO_USER_HOURS * 3600, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")
        return resp

    def prune_demo_users() -> None:
        """기한(6시간)이 지난 데모 관객 세션과, 최근 DEMO_USER_CAP 개를 넘는 것을 지운다. 예약 행 자체는 남긴다."""
        cutoff = iso(now() - dt.timedelta(hours=DEMO_USER_HOURS))
        old = [r["id"] for r in store.q("SELECT id FROM sessions WHERE substr(id, 1, 3)='sd_' AND created_at < ?", (cutoff,))]
        old += [r["id"] for r in store.q("SELECT id FROM sessions WHERE substr(id, 1, 3)='sd_' AND created_at >= ? "
                                         "ORDER BY created_at DESC LIMIT -1 OFFSET ?", (cutoff, DEMO_USER_CAP - 1))]
        for sid in old:
            store.x("DELETE FROM sessions WHERE id=?", (sid,))
            store.x("DELETE FROM booking_sessions WHERE session_id=?", (sid,))
            for tbl in ("pref_users", "pref_surveys"):
                try:
                    store.x(f"DELETE FROM {tbl} WHERE party_key=?", (sid,))
                except sqlite3.Error:
                    pass  # 취향 모델이 꺼진 서버

    @app.get("/api/demo/whoami")
    def demo_whoami(request: Request):
        # org·shop: 데모든 코드·인증번호 로그인이든 세션이 있는가(세션 없이 /api/organizer/events·/api/shop/today 를 불러 403 이 나지 않게)
        return ok({"shop_demo": is_demo_auth(store, request, "shop"), "org_demo": is_demo_auth(store, request, "org"),
                   "org": auth_row(store, request, "org", ORG_COOKIE) is not None,
                   "shop": auth_row(store, request, "shop", SHOP_COOKIE) is not None})

    @app.post("/api/demo/exit")
    def demo_exit(request: Request, body: DemoExitBody):
        """데모 세션만 끝낸다(코드로 들어온 세션은 건드리지 않는다)."""
        cookie = SHOP_COOKIE if body.kind == "shop" else ORG_COOKIE
        tok = request.cookies.get(cookie)
        ended = bool(tok) and store.x("DELETE FROM auth WHERE token=? AND role IN (?,?)", (tok, SHOP_DEMO, ORG_DEMO)) > 0
        resp = ok({"ended": ended})
        if ended:
            resp.delete_cookie(cookie, path="/")
        return resp

    def exit_plan(event: dict, sections: int, concurrent: list[dict] | None = None) -> dict:
        """퇴장 계획. concurrent 는 같은 밤 같은 역을 쓰는 다른 행사(multi_event.engine_concurrent)."""
        from . import multi_event
        from .v2 import call_v2
        kw = multi_event.plan_inputs(event)
        vc, att, end = kw.pop("venue_code"), kw.pop("attendance"), kw.pop("end_time")
        if kw.get("center") is None:
            kw.pop("center", None)
        if concurrent:
            kw["concurrent"] = concurrent
        return call_v2(st, "exitwave", "plan_exit_waves", vc, att, end, sections, **kw)

    _preview: dict[tuple, dict] = {}

    def preview_plan(ev: dict, concurrent: list[dict] | None = None) -> dict | None:
        """저장하지 않는 퇴장 계획(역 이름·대기열 예측용). 행사·종료 시각·같은 밤 행사별로 한 번만 계산한다."""
        key = (ev.get("id"), ev.get("end"), tuple((c["id"], c["end_time"], c["attendance"]) for c in concurrent or []))
        if key not in _preview:
            try:
                _preview.clear() if len(_preview) > 16 else None
                _preview[key] = exit_plan(ev, 6, concurrent)
            except Exception as e:  # 계산 실패는 예측 없음으로
                log.info("미리보기 퇴장 계획 실패: %s", e)
                _preview[key] = None
        return _preview[key]

    def org_area() -> str:
        return os.environ.get("NCHALO_ORG_AREA") or "jamsil"

    def org_event(event_id: str | None) -> dict:
        """주최사 콘솔이 보는 행사. event_id 가 없으면 시연 행사. 주최사 지역 밖의 행사는 거절한다(#95)."""
        if not event_id:
            d = store.one("SELECT id FROM events WHERE is_demo=1 ORDER BY end_time DESC")
            if not d:
                raise err(404, "not_found", "시연 행사가 없습니다. event_id 를 주거나 시연을 초기화해 주세요.")
            event_id = d["id"]
        ev = find_event(event_id)
        if not ev:
            raise err(404, "not_found", "행사를 찾을 수 없습니다.")
        if ev.get("area") and ev["area"] != org_area():
            raise err(422, "event_not_in_area", "이 주최사 지역의 행사가 아닙니다.", area=org_area(), event_area=ev.get("area"))
        return ev

    def exit_forecast(ev: dict) -> dict | None:
        """행사장 역 21~23시 초과 승차 총량 예측과 80·90% 구간(ml.exit_total, #196·#274). 학습한 4곳만, 없으면 None."""
        try:
            from ml.exit_total import exit_total  # type: ignore
            from engine.linger import is_holiday
            end = ev.get("end")
            d = (dt.datetime.fromisoformat(end).astimezone(KST) if end else now()).date()
            r = exit_total(str(ev.get("venue_code") or ""), d.isoformat(), holiday=is_holiday(d))
        except Exception:  # noqa: BLE001 - 모델이 없어도 콘솔은 돈다
            return None
        if not isinstance(r, dict) or "error" in r:
            return None
        return {**r, "date": d.isoformat(),
                "note": f"{d.isoformat()} 밤 값(행사 끝나는 날의 요일·시즌·공휴일만 보고 낸 값). 실제 밤마다 차이가 커서 80% 구간을 함께 본다."}

    def concurrent_of(ev: dict) -> list[dict]:
        from . import multi_event
        return multi_event.concurrent_for(st, store, ev)

    @app.post("/api/organizer/departures")
    def departures(body: DeparturesBody, request: Request):
        require_org(store, request, write=True)
        from . import multi_event
        ev = org_event(body.event_id)
        body.event_id = ev["id"]
        conc = concurrent_of(ev)
        plan = exit_plan(ev, body.sections, multi_event.engine_concurrent(conc))
        secs = [s for s in (plan.get("sections") or []) if isinstance(s, dict)]
        if not secs:
            raise err(503, "exit_plan_failed", "퇴장 배정을 계산하지 못했습니다.")
        books = store.q("SELECT * FROM bookings WHERE event_id=? AND status IN ('confirmed','in_progress') "
                        "ORDER BY created_at", (body.event_id,))
        # 구역 인원 비율대로 예약을 나눈다(늦게 나가는 구역부터 채우면 골목 손님이 늦은 파동을 맡는다).
        order = sorted(secs, key=lambda s: s.get("release_offset_min", 0), reverse=True)
        total = sum(max(1, int(s.get("size", 1))) for s in order)
        quota, acc = [], 0.0
        for s in order:
            acc += max(1, int(s.get("size", 1))) / total * len(books)
            quota.append(round(acc))
        t, stmts, by = iso(now()), [], {}
        # 실제 출구가 있는 공연장이면 일행마다 첫 가게(없으면 역) 쪽으로 가까운 출구를 인원 균형을 보며 고른다(#348).
        from engine import venue_exits
        exits = ((plan.get("venue_exits") or {}).get("exits") or [])
        st_ll = plan.get("station") or {}
        st_dest = (st_ll["lat"], st_ll["lng"]) if st_ll.get("lat") is not None and st_ll.get("lng") is not None else None
        def dest_of(b):
            s0 = (json.loads(b["package_json"]).get("stops") or [{}])[0]
            return (s0["lat"], s0["lng"]) if isinstance(s0.get("lat"), (int, float)) and isinstance(s0.get("lng"), (int, float)) else st_dest
        picks = venue_exits.assign(exits, [{"size": b["party_size"] or 1, "dest": dest_of(b)} for b in books]) if exits and books else []
        for i, b in enumerate(books):
            k = next(j for j, q in enumerate(quota) if i < q) if quota and i < quota[-1] else len(order) - 1
            s = order[k]
            label = SECTION_LABELS[secs.index(s) % len(SECTION_LABELS)]
            dep = parse_t(s.get("release_time"))
            first = (json.loads(b["package_json"]).get("stops") or [{}])[0]
            alley = (first.get("alley_name") or "골목").split("(")[0].strip()
            ex = venue_exits.public_exit(picks[i]) if picks else None
            door = ex["name"] if ex else f"{label}구역 출구"
            msg = f"{dep.strftime('%H:%M')}에 {door}{euro(door.rstrip(')'))} 나와 {alley}{euro(alley)} 가세요"
            stmts.append(("INSERT OR REPLACE INTO departures(booking_id, section_id, depart_at, gate, message, assigned_at, exit_json) "
                          "VALUES(?,?,?,?,?,?,?)", (b["id"], label, iso(dep), f"{label}구역 출구", msg, t,
                                                    json.dumps(ex, ensure_ascii=False) if ex else None)))
            stmts.append(("UPDATE bookings SET updated_at=? WHERE id=?", (t, b["id"])))
            by.setdefault(label, {"section_id": label, "depart_at": iso(dep), "count": 0})["count"] += 1
        stmts.append(("INSERT OR REPLACE INTO exit_plans(event_id, json, created_at) VALUES(?,?,?)",
                      (body.event_id, json.dumps(plan, ensure_ascii=False, default=str), t)))
        store.tx(stmts)
        store.audit("org", "departures", {"event_id": body.event_id, "assigned": len(books)})
        return ok({"assigned": len(books), "by_section": sorted(by.values(), key=lambda x: x["depart_at"]),
                   "exit_plan": summarize_plan(plan), "event_id": ev["id"],
                   "concurrent_events": multi_event.public_concurrent(conc)})

    def plan_sections(plan: dict | None) -> list[dict]:
        """퇴장 계획의 구역을 지도용으로(#88). section_id 는 배정과 같은 라벨(A~H, 계획 속 순서)."""
        secs = [x for x in ((plan or {}).get("sections") or []) if isinstance(x, dict)]
        return [{"section_id": SECTION_LABELS[i % len(SECTION_LABELS)], "gate": x.get("gate"), "exit": x.get("exit"),
                 "release_time": x.get("release_time"), "size": x.get("size"), "walk_min": x.get("walk_min")}
                for i, x in enumerate(secs)]

    def summarize_plan(plan: dict | None) -> dict | None:
        if not plan:
            return None
        out = {k: plan.get(k) for k in ("station", "n_sections", "reduction", "all_at_once", "waves", "timeline", "venue_exits")
               if k in plan}
        out["sections"] = plan_sections(plan)
        return out

    def station_forecast(ev: dict, plan: dict | None, conc: list[dict] | None = None) -> dict | None:
        try:
            import ml  # noqa: F401  (#4: ml.predict, 함수 호출 규격은 contracts/predict.schema.json)
            from ml import predict as _ml_predict  # type: ignore
            st_name = ((plan or {}).get("station") or {}).get("name")
            if st_name and callable(_ml_predict):
                end = parse_t(ev.get("end")) or now()
                req = {"station_id": st_name, "event_id": ev.get("id"), "start": iso(end),
                       "horizon_min": 60, "step_min": 5}
                att = ev.get("attendance") or ev.get("expected_attendance")
                if att and ev.get("is_demo"):  # contracts/predict.schema.json v1.1: 시연 행사처럼 data/events.json에 없는 행사
                    req["event"] = {"end": iso(end), "expected_attendance": float(att)}
                res = _ml_predict(req)
                if isinstance(res, dict) and res.get("points"):
                    pts, used = res["points"], []
                    for c in conc or []:  # 같은 역을 쓰는 같은 밤 행사의 예측을 시각별로 더한다(#95). 실패한 행사는 뺀다
                        try:
                            r2 = _ml_predict({**req, "event_id": None,
                                              "event": {"end": c["end"], "expected_attendance": float(c["attendance"] or 0)}})
                            p2 = (r2 or {}).get("points") or []
                            if len(p2) == len(pts):
                                pts = [{**a, **{k: round(float(a[k]) + float(b[k]), 1) for k in ("queue_people", "p10", "p90")
                                                if k in a and k in b}} for a, b in zip(pts, p2)]
                                used.append(c["id"])
                        except Exception as e:  # noqa: BLE001
                            log.info("동시 행사 예측 제외 %s: %s", c.get("id"), e)
                    return {"station": st_name, "points": pts, "source": "ml", "concurrent_included": used}
        except Exception as e:  # ML이 없거나 실패하면 퇴장 계획의 대기열로 대신한다
            log.info("ml.predict 사용 안 함: %s", e)
        if not plan:
            return None
        tl = plan.get("timeline") or {}
        pts = []
        if isinstance(tl, list):  # exit_waves timeline: [{"t", "queue_waves", ...}, ...] (#44)
            pts = [{"t": x.get("t"), "queue_people": x.get("queue_waves", x.get("queue"))}
                   for x in tl if isinstance(x, dict) and x.get("t") is not None]
        elif isinstance(tl, dict):
            ts = tl.get("t") or tl.get("time") or []
            qs = tl.get("queue_waves") or tl.get("queue") or []
            pts = [{"t": a, "queue_people": b} for a, b in zip(ts, qs)]
        return {"station": (plan.get("station") or {}).get("name"), "points": pts, "source": "rule",
                "concurrent_included": [c["id"] for c in ((plan.get("concurrent") or {}).get("events") or [])
                                        if c.get("shared_station")]}

    @app.get("/api/organizer/live")
    def live(request: Request, event_id: str | None = None):
        require_org(store, request)
        demo_view = is_demo_auth(store, request, "org")  # 데모 콘솔에는 거점 PIN을 주지 않는다
        from . import multi_event
        ev = org_event(event_id)
        event_id = ev["id"]
        conc = concurrent_of(ev)
        cnt = {r["status"]: r["n"] for r in store.q(
            "SELECT status, COUNT(*) n FROM bookings WHERE event_id=? GROUP BY status", (event_id,))}
        shops_out = []
        for s in store.q("SELECT * FROM shops WHERE event_id=? ORDER BY name", (event_id,)):
            items = shop_items(s)
            shops_out.append({"shop_id": s["id"], "name": s["name"], "pin": None if demo_view else s["pin"],
                              "expected": len(items),
                              "checked_in": sum(1 for i in items if i["checked_in_at"]), "closed_at": s["closed_at"]})
        deps_rows = store.q("SELECT d.* FROM departures d JOIN bookings b ON b.id=d.booking_id "
                            "WHERE b.event_id=? AND b.status!='cancelled'", (event_id,))
        by: dict[str, dict] = {}
        for d in deps_rows:
            by.setdefault(d["section_id"], {"section_id": d["section_id"], "depart_at": d["depart_at"], "count": 0})["count"] += 1
        active = sum(cnt.get(k, 0) for k in ("confirmed", "in_progress", "completed"))
        p = store.one("SELECT json FROM exit_plans WHERE event_id=?", (event_id,))
        plan = json.loads(p["json"]) if p else None
        fc_plan = plan or preview_plan(ev, multi_event.engine_concurrent(conc))  # 배정 전에도 역 앞 대기 예측을 보여 준다(#52)
        return ok({
            "event": {"event_id": event_id, "title": ev.get("title"), "venue_name": ev.get("venue_name"),
                      "end_time": ev.get("end"), "attendance": ev.get("expected_attendance"),
                      "is_demo": bool(ev.get("is_demo")), "lat": ev.get("lat"), "lng": ev.get("lng")},
            "bookings": {"total": sum(cnt.values()), "pending_payment": cnt.get("pending_payment", 0),
                         "confirmed": cnt.get("confirmed", 0), "checked_in_any": cnt.get("in_progress", 0) + cnt.get("completed", 0),
                         "completed": cnt.get("completed", 0), "cancelled": cnt.get("cancelled", 0)},
            "shops": shops_out,
            "departures": {"assigned": len(deps_rows), "unassigned": max(0, active - len(deps_rows)),
                           "by_section": sorted(by.values(), key=lambda x: x["depart_at"] or "")},
            "station_forecast": station_forecast(ev, fc_plan, [c for c in conc if c["counted"]]),
            "exit_forecast": exit_forecast(ev),
            "concurrent_events": multi_event.public_concurrent(conc),
            "exit_plan": summarize_plan(plan),
            # 배정 전에는 미리보기 계획의 구역을 준다: "퇴장 배정 실행" 전에도 출구가 지도에 보인다(#88)
            "sections": plan_sections(fc_plan), "sections_assigned": bool(plan),
            "server_time": iso(now()), "demo": demo_view,
        })

    @app.get("/api/organizer/events")
    def org_events(request: Request):
        """콘솔 맨 위 '행사 고르기'. 주최사 지역의 오늘 밤 행사(없으면 가장 가까운 다음 밤)와 각 행사의 같은 밤 행사."""
        require_org(store, request)
        from . import multi_event
        rows = multi_event.tonight(st, store, org_area(), now())
        default = store.one("SELECT id FROM events WHERE is_demo=1 ORDER BY end_time DESC")
        cnt = {r["event_id"]: r["n"] for r in store.q(
            "SELECT event_id, COUNT(*) n FROM bookings WHERE status!='cancelled' GROUP BY event_id")}
        out = []
        for r in rows:
            out.append({k: r.get(k) for k in ("id", "name", "venue", "venue_code", "end", "start", "area", "attendance",
                                              "virtual", "is_demo", "station", "tonight_basis", "night")}
                       | {"concurrent_events": multi_event.public_concurrent(multi_event.concurrent_for(st, store, r)),
                          "bookings": cnt.get(r.get("id"), 0)})
        # 기본 행사: 시연 행사에 예약이 없고 다른 행사에 예약이 있으면 그 행사(콘솔이 0팀으로 열리지 않게)
        did = default["id"] if default else (out[0]["id"] if out else None)
        busiest = max(out, key=lambda e: e["bookings"], default=None)
        if busiest and busiest["bookings"] and not cnt.get(did, 0):
            did = busiest["id"]
        return ok({"area": org_area(), "default_event_id": did,
                   "events": out, "server_time": iso(now())})

    # ------------------------------------------------ 시연 모드
    def base_event() -> dict:
        for e in st.store.get("events", []) or []:
            if isinstance(e, dict) and e.get("id") == DEMO_EVENT_BASE:
                return e
        raise err(503, "no_demo_base", "시연용 기준 행사가 없습니다.")

    @app.post("/api/organizer/demo/reset")
    def demo_reset(request: Request, body: DemoResetBody | None = None):
        require_org(store, request, write=True)
        base = base_event()
        end = now() + dt.timedelta(minutes=(body.end_in_min if body else 20))
        eid = "demo-" + end.strftime("%m%d")
        old = [r["id"] for r in store.q("SELECT id FROM bookings WHERE event_id=?", (eid,))]
        stmts: list[tuple[str, tuple]] = []
        for bid in old:
            for tbl, col in (("tickets", "booking_id"), ("departures", "booking_id"), ("checkins", "booking_id"),
                             ("booking_sessions", "booking_id")):
                stmts.append((f"DELETE FROM {tbl} WHERE {col}=?", (bid,)))
        stmts += [("DELETE FROM bookings WHERE event_id=?", (eid,)), ("DELETE FROM shops WHERE event_id=?", (eid,)),
                  ("DELETE FROM exit_plans WHERE event_id=?", (eid,)),
                  ("INSERT OR REPLACE INTO events(id, title, venue_code, venue_name, area, end_time, attendance, is_demo, json) "
                   "VALUES(?,?,?,?,?,?,?,1,?)",
                   (eid, "KSPO DOME 콘서트", base.get("venue_code"), base.get("hall") or base.get("venue_name"),
                    base.get("area"), iso(end), int(base.get("expected_attendance") or 15000),
                    json.dumps({"base": DEMO_EVENT_BASE}))) ]
        from . import multi_event
        stmts += multi_event.make_companions(eid, base, end)  # 같은 밤 함께 끝나는 가상 행사(시연용, 예약 없음)
        store.tx(stmts)
        # 시연 거점: 시연 행사 기준 plan을 한 번 돌려 나오는 골목 정거장마다 가상 가게를 깐다.
        shops_out = []
        try:
            req = {"area": base.get("area"), "mode": "event", "event_id": DEMO_EVENT_BASE, "start": iso(end),
                   "duration_min": 180, "party_size": 2, "prefs": [], "lang": "ko"}
            for pkg in st.engine.call("router", "plan_packages", req, k=3) or []:
                for s in check_stops(pkg):
                    ensure_shop(store, eid, s)
        except Exception as e:
            log.warning("시연 거점 생성 일부 실패: %s", e)
        for r in store.q("SELECT * FROM shops WHERE event_id=? ORDER BY name", (eid,)):
            shops_out.append({"shop_id": r["id"], "name": r["name"], "pin": r["pin"]})
        store.audit("org", "demo.reset", {"event_id": eid, "end_time": iso(end)})
        return ok({"event_id": eid, "end_time": iso(end), "base_event_id": DEMO_EVENT_BASE, "shops": shops_out})

    @app.post("/api/organizer/demo/advance")
    def demo_advance(request: Request, body: DemoAdvanceBody | None = None):
        require_org(store, request, write=True)
        ev = store.one("SELECT * FROM events WHERE is_demo=1 ORDER BY end_time DESC")
        if not ev:
            raise err(404, "not_found", "시연 행사가 없습니다. 먼저 초기화해 주세요.")
        to = body.to if body else "end"
        t0 = now()
        deps_rows = store.q("SELECT d.* FROM departures d JOIN bookings b ON b.id=d.booking_id WHERE b.event_id=?",
                            (ev["id"],))
        first = min((parse_t(d["depart_at"]) for d in deps_rows), default=None)
        end = parse_t(ev["end_time"])
        shift = (t0 - end) if to == "end" else ((t0 - first) if first else (t0 - end))
        stmts = [("UPDATE events SET end_time=? WHERE id=?", (iso(end + shift), ev["id"]))]
        t = iso(t0)
        for d in deps_rows:
            nd = parse_t(d["depart_at"]) + shift
            msg = d["message"]
            old_hm = parse_t(d["depart_at"]).strftime("%H:%M")
            stmts.append(("UPDATE departures SET depart_at=?, message=? WHERE booking_id=?",
                          (iso(nd), msg.replace(old_hm, nd.strftime("%H:%M"), 1), d["booking_id"])))
            stmts.append(("UPDATE bookings SET updated_at=? WHERE id=?", (t, d["booking_id"])))
        store.tx(stmts)
        from . import multi_event
        multi_event.shift_companions(store, shift)
        new_first = (first + shift) if first else None
        return ok({"event_id": ev["id"], "end_time": iso(end + shift), "first_depart_at": iso(new_first)})

    return store


def remember_plan(store: Store, request: Request, req: dict, packages: list) -> str:
    """/api/plan 결과 보관. 예약은 이 plan_id와 package_id만 받고 가격은 여기서 다시 읽는다."""
    pid = "p_" + secrets.token_urlsafe(12)
    t = now()
    ev_id = (req or {}).get("event_id")
    if ev_id and isinstance(packages, list):   # 이미 찬 퇴장 파동은 다음 순서로 표시(#688)
        with store.lock:
            _ewb.mark_plan(store.db, ev_id, packages, _ewb.hold_from(t, PENDING_HOLD_MIN), (req or {}).get("party_size") or 1)
    store.x("INSERT INTO plans(id, session_id, request_json, packages_json, created_at, expires_at) VALUES(?,?,?,?,?,?)",
            (pid, session_id(store, request), json.dumps(req, ensure_ascii=False, default=str),
             json.dumps(packages, ensure_ascii=False, default=str), iso(t), iso(t + dt.timedelta(minutes=PLAN_TTL_MIN))))
    return pid


# ---------------------------------------------------------------- 시연 행사 도우미 (#40)
import re as _re

_ISO = _re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2})$")


def _base_event(events: list) -> dict | None:
    return next((e for e in events if isinstance(e, dict) and e.get("id") == DEMO_EVENT_BASE), None)


def demo_events(store: Store, events: list) -> list[dict]:
    """DB의 시연 행사를 /api/events 행 모양으로. 기준 행사의 필드를 물려받고 시각만 시연 값으로 바꾼다."""
    base = _base_event(events) or {}
    out = []
    for r in store.q("SELECT * FROM events WHERE is_demo=1 ORDER BY end_time DESC"):
        end = parse_t(r["end_time"])
        b_start, b_end = parse_t(base.get("start")), parse_t(base.get("end"))
        start = end - (b_end - b_start) if (b_start and b_end) else end - dt.timedelta(hours=3)
        out.append({**base, "id": r["id"], "title": r["title"], "start": iso(start), "end": iso(end),
                    "expected_attendance": r["attendance"], "source": "demo", "is_demo": True,
                    "note": "종료 시각은 주최사 화면의 초기화·시간 당기기로 바뀐다.",
                    "occurrences": [end.date().isoformat()]})
    return out


_CLOCK = _re.compile(r"(?<![\d:])([01]\d|2[0-3]):([0-5]\d)(?![\d:])")
_TEXT_KEYS = {"explain", "why", "why_en", "end_times"}   # 시각이 문장·표시 문자열로 박혀 있는 필드
_FIXED_HOURS = ("반딧불이", "Bandi")                     # 운행 시간이 정해진 안내(23:20~05:30)는 옮기지 않는다


def _clock_map(obj: Any, delta: dt.timedelta) -> dict[str, str]:
    """막차(last_train_iso)·귀가 마감(leave_by) ISO 에서 '옛 HH:MM → 옮긴 HH:MM' 표를 만든다. 초 단위까지 ISO 와 맞추려는 것이다.
    같은 옛 HH:MM 이 서로 다른 값으로 옮겨지면(초가 다른 경우) 그 항목은 뺀다(아래 delta 계산으로 대신한다)."""
    out: dict[str, str | None] = {}

    def add(v: Any) -> None:
        if not isinstance(v, str):
            return
        try:
            t = parse_t(v)
        except ValueError:
            return
        if not t:
            return
        a, b = t.astimezone(KST).strftime("%H:%M"), (t + delta).astimezone(KST).strftime("%H:%M")
        out[a] = b if out.get(a, b) == b else None

    def scan(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("last_train_iso", "leave_by"):
                    add(v)
                else:
                    scan(v)
        elif isinstance(x, list):
            for v in x:
                scan(v)

    scan(obj)
    return {a: b for a, b in out.items() if b}


def _shift_clock_text(s: str, delta: dt.timedelta, cmap: dict[str, str]) -> str:
    """문장 속 HH:MM 을 같은 만큼 옮긴다. 막차·마감처럼 ISO 가 있는 시각은 표(cmap)를 먼저 쓴다."""
    if any(w in s for w in _FIXED_HOURS):
        return s

    def sub(m: "_re.Match[str]") -> str:
        hm = m.group(0)
        if hm in cmap:
            return cmap[hm]
        return (dt.datetime(2000, 1, 1, int(m.group(1)), int(m.group(2))) + delta).strftime("%H:%M")

    return _CLOCK.sub(sub, s)


def shift_demo_times(obj: Any, events: list, demo_end: str) -> Any:
    """기준 행사(ev-001) 날짜로 계산된 패키지의 모든 시각을 (시연 종료 - 기준 종료)만큼 옮긴다.
    ISO 필드뿐 아니라 설명 문장(explain·dispersion.why·why_en)과 end_times 속 'HH:MM'도 같은 만큼 옮겨 구조화 필드와 맞춘다.
    반딧불이버스처럼 운행 시간이 정해진 안내는 그대로 둔다."""
    base = _base_event(events)
    b_end, d_end = parse_t((base or {}).get("end")), parse_t(demo_end)
    if not b_end or not d_end:
        return obj
    delta = d_end - b_end
    cmap = _clock_map(obj, delta)

    def walk(x: Any, text: bool = False) -> Any:
        if isinstance(x, dict):
            return {k: walk(v, k in _TEXT_KEYS) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, text) for v in x]
        if isinstance(x, str):
            if _ISO.match(x):
                try:
                    return (dt.datetime.fromisoformat(x) + delta).isoformat()
                except ValueError:
                    return x
            if text:
                return _shift_clock_text(x, delta, cmap)
        return x

    return _sync_last_train(walk(obj))


def _hm(iso_s: Any) -> str | None:
    try:
        t = parse_t(iso_s) if isinstance(iso_s, str) else None
    except ValueError:
        return None
    return t.astimezone(KST).strftime("%H:%M") if t else None


def _sync_home_plan(hp: dict) -> tuple[dict, str | None]:
    """home_plan 한 개의 막차 표시 문자열을 detail.last_train_iso 에서 다시 만든다. (고친 사본, 막차 HH:MM)."""
    hp = dict(hp)
    det = hp.get("detail") if isinstance(hp.get("detail"), dict) else None
    hm = _hm(det.get("last_train_iso")) if det else None
    if det and hm:
        hp["detail"] = {**det, "last_train": hm}
        if hp.get("last_train") is not None:
            hp["last_train"] = hm
    bd = hp.get("binding")  # 막차 바인딩(#318)도 같은 ISO에서: "23:59"가 남아 탑승권마다 막차 시각이 달라지지 않게
    bhm = _hm(bd.get("last_train_iso")) if isinstance(bd, dict) else None
    if bhm:
        chain = bd.get("chain")
        if isinstance(chain, list) and len(chain) == 1 and isinstance(chain[0], dict):
            chain = [{**chain[0], "last_train": bhm}]
        hp["binding"] = {**bd, "last_train": bhm, **({"chain": chain} if isinstance(chain, list) else {})}
        hm = hm or bhm
    fb = hp.get("fallback")
    fhm = _hm(fb.get("last_train_iso")) if isinstance(fb, dict) else None
    if fhm:
        hp["fallback"] = {**fb, "last_train": fhm}
    return hp, hm


def _sync_last_train(obj: Any) -> Any:
    """시각을 옮기면 ISO 문자열만 움직이고 'HH:MM' 표시 문자열은 그대로라 서로 어긋난다(예: last_train "23:59" vs
    last_train_iso 19:06). 표시 문자열을 같은 ISO 에서 다시 만든다. 대상은 home_plan(과 detail·fallback),
    ride_home.home_plan, 귀가 구간(지하철)의 last_train, ride_home.last_train.time 이다."""
    if isinstance(obj, list):
        return [_sync_last_train(x) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out = dict(obj)
    hm = None
    if isinstance(out.get("home_plan"), dict):
        out["home_plan"], hm = _sync_home_plan(out["home_plan"])
    ride = out.get("ride_home")
    if isinstance(ride, dict):
        ride = dict(ride)
        if isinstance(ride.get("home_plan"), dict):
            ride["home_plan"], rhm = _sync_home_plan(ride["home_plan"])
            hm = hm or rhm
        if hm and isinstance(ride.get("last_train"), dict) and ride["last_train"].get("time") is not None:
            ride["last_train"] = {**ride["last_train"], "time": hm}
        out["ride_home"] = ride
    if hm and isinstance(out.get("legs"), list):
        out["legs"] = [{**leg, "last_train": hm} if isinstance(leg, dict) and leg.get("mode") == "subway"
                       and leg.get("last_train") is not None else leg for leg in out["legs"]]
    return out
