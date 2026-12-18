"""보안 기본기(#667): 엔드포인트 등급별 요청 제한, 무거운 계산 동시 실행 상한, 비상 잠금, 보안 헤더 값.

GuardMiddleware(guards.py)가 이 모듈의 함수와 객체를 쓴다. 여기에는 ASGI 미들웨어가 없다.

등급(endpoint_class)
- ai      : AI 상담·설명·코스 고치기. 세션 15/분, 같은 IP 300/분.
- heavy   : 계획·문장 해석·시뮬레이션·경로·귀가 경로 등 CPU 를 쓰는 요청. 세션 30/분, 같은 IP 600/분.
- search  : 장소 검색 자동완성. 세션 60/분, IP 1200/분.
- lookup  : 예약 번호 조회. 번호 대입을 막으려고 세션 10/분, IP 60/분.
- auth    : 거점 PIN·운영자 코드 로그인. 세션 10/분, IP 30/분.
- read    : 그 밖의 GET /api. 세션 300/분, IP 3000/분(본선장 공용 IP 하나에 심사위원 여럿).
- write   : 그 밖의 POST /api. guards.RateLimitConfig(RATE_LIMIT_*)의 기존 버킷만 쓴다.
세션 = 서명한 nchalo_cid 쿠키(또는 X-Client-Id). 쿠키 없는 GET 은 IP 를 세션 키로 쓴다.

무거운 계산(heavy·ai 중 계산이 큰 것)은 동시에 NCHALO_HEAVY_CONCURRENCY(기본 5)개만 돌리고,
NCHALO_HEAVY_QUEUE(기본 30)개까지 줄 세운다. 줄이 꽉 차거나 NCHALO_HEAVY_WAIT_SEC(기본 15초) 안에
차례가 오지 않으면 503 + Retry-After 로 돌려준다(화면은 #653 에서 다시 시도한다).

비상 잠금: 환경변수 NCHALO_LOCKDOWN=1 이거나 잠금 파일(NCHALO_LOCKDOWN_FILE, 기본 <앱>/../local/LOCKDOWN)이
있으면 ai·heavy 요청만 503 "잠시 혼잡해요" 로 막는다. 정적 화면, 예약 조회·내 예약, QR 체크인은 그대로 된다.
파일 방식은 서버를 다시 켜지 않고 2초 안에 켜고 끌 수 있다.
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

APP_DIR = Path(__file__).resolve().parent.parent

# --------------------------------------------------------------------------- 등급
AI_PATHS = {"/api/concierge", "/api/concierge/stream", "/api/ai/describe-alley", "/api/console/ask",
            "/api/plan/revise"}
HEAVY_PATHS = {"/api/plan", "/api/parse", "/api/simulate", "/api/groups", "/api/exit-waves", "/api/bench",
               "/api/route", "/api/dissolve-sim"}
SEARCH_PATHS = {"/api/geo/search"}            # 입력하면서 찾는 자동완성(카카오 로컬 호출)
HEAVY_PREFIXES = ("/api/plans/",)          # /api/plans/{id}/packages/{pid}/home-route (귀가 경로·업그레이드)
LOOKUP_PATHS = {"/api/bookings/lookup"}
AUTH_PATHS = {"/api/shop/login", "/api/organizer/login"}
# 동시 실행 상한을 거는 경로(계산이 큰 것). AI 는 외부 응답을 기다리는 시간이 대부분이라 /api/plan/revise 만 넣는다.
GATED_PATHS = {"/api/plan", "/api/plan/revise", "/api/simulate", "/api/groups", "/api/exit-waves", "/api/bench",
               "/api/route", "/api/dissolve-sim"}


def endpoint_class(path: str, method: str) -> str:
    if path in AI_PATHS:
        return "ai"
    if path in LOOKUP_PATHS:
        return "lookup"
    if path in AUTH_PATHS:
        return "auth"
    if path in SEARCH_PATHS:
        return "search"
    if path in HEAVY_PATHS or (method == "POST" and path.startswith(HEAVY_PREFIXES) and path.endswith("/home-route")):
        return "heavy"
    return "read" if method in ("GET", "HEAD") else "write"


def is_gated(path: str) -> bool:
    return path in GATED_PATHS or (path.startswith("/api/plans/") and path.endswith("/home-route"))


# (세션 분당, 세션 버스트, IP 분당, IP 버스트)
DEFAULT_CLASS_LIMITS: dict[str, tuple[float, float, float, float]] = {
    "ai": (15.0, 8.0, 300.0, 150.0),
    "heavy": (30.0, 15.0, 600.0, 300.0),
    "search": (60.0, 30.0, 1200.0, 600.0),
    "lookup": (10.0, 5.0, 60.0, 20.0),
    "auth": (10.0, 5.0, 30.0, 10.0),
    "read": (300.0, 150.0, 3000.0, 1500.0),
}

CLASS_429 = {
    "ai": "AI 요청이 잠시 많아요. 조금 뒤 다시 물어봐 주세요.",
    "heavy": "코스 계산 요청이 많아요. 잠시 뒤 다시 시도해 주세요.",
    "search": "장소 검색을 너무 빠르게 했어요. 잠시 뒤 다시 찾아 주세요.",
    "lookup": "예약 번호 조회를 너무 자주 했어요. 잠시 뒤 다시 시도해 주세요.",
    "auth": "로그인 시도가 너무 많아요. 잠시 뒤 다시 시도해 주세요.",
}


def _env_f(env: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(env.get(name, default))
    except (TypeError, ValueError):
        return default


def class_limits_from_env(env: Mapping[str, str] | None = None) -> dict[str, tuple[float, float, float, float]]:
    """RATE_<등급>_PER_MIN / _BURST / _IP_PER_MIN / _IP_BURST 로 바꿀 수 있다(예: RATE_HEAVY_PER_MIN=40)."""
    e = env if env is not None else os.environ
    out = {}
    for name, (pm, b, ipm, ipb) in DEFAULT_CLASS_LIMITS.items():
        u = f"RATE_{name.upper()}"
        out[name] = (max(_env_f(e, f"{u}_PER_MIN", pm), 0.0), max(_env_f(e, f"{u}_BURST", b), 1.0),
                     max(_env_f(e, f"{u}_IP_PER_MIN", ipm), 0.0), max(_env_f(e, f"{u}_IP_BURST", ipb), 1.0))
    return out


# --------------------------------------------------------------------------- 클라이언트 IP
def trusted_proxies() -> set[str]:
    raw = os.environ.get("TRUSTED_PROXY_IPS", "127.0.0.1,::1")
    return {p.strip() for p in raw.split(",") if p.strip()}


# --------------------------------------------------------------------------- 동시 실행 상한
class ConcurrencyGate:
    """동시 실행 max_active 개 + 대기 max_queue 개. 이벤트 루프에 묶이지 않게 짧게 기다리며 확인한다."""

    def __init__(self, max_active: int = 5, max_queue: int = 30, max_wait: float = 15.0, poll: float = 0.05):
        self.max_active = max(1, int(max_active))
        self.max_queue = max(0, int(max_queue))
        self.max_wait = max_wait
        self.poll = poll
        self.active = 0
        self.waiting = 0
        self.rejected = 0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "ConcurrencyGate":
        e = env if env is not None else os.environ
        return cls(int(_env_f(e, "NCHALO_HEAVY_CONCURRENCY", 5)), int(_env_f(e, "NCHALO_HEAVY_QUEUE", 30)),
                   _env_f(e, "NCHALO_HEAVY_WAIT_SEC", 15.0))

    async def acquire(self) -> bool:
        if self.active < self.max_active:
            self.active += 1
            return True
        if self.waiting >= self.max_queue:
            self.rejected += 1
            return False
        self.waiting += 1
        deadline = time.monotonic() + self.max_wait
        try:
            while time.monotonic() < deadline:
                await asyncio.sleep(self.poll)
                if self.active < self.max_active:
                    self.active += 1
                    return True
        finally:
            self.waiting -= 1
        self.rejected += 1
        return False

    def release(self) -> None:
        self.active = max(0, self.active - 1)

    def describe(self) -> dict:
        return {"max_active": self.max_active, "max_queue": self.max_queue, "active": self.active,
                "waiting": self.waiting, "rejected": self.rejected}


BUSY_503 = "지금 코스를 짜는 요청이 몰려 있어요. 잠시 뒤 다시 시도해 주세요."
LOCKDOWN_503 = "잠시 혼잡해요. 조금 뒤 다시 시도해 주세요. 이미 한 예약과 QR 은 그대로 쓸 수 있어요."


# --------------------------------------------------------------------------- 비상 잠금
class Lockdown:
    def __init__(self, ttl: float = 2.0):
        self.ttl = ttl
        self._at = -1e9
        self._on = False

    @staticmethod
    def path() -> Path:
        p = os.environ.get("NCHALO_LOCKDOWN_FILE", "").strip()
        return Path(p) if p else APP_DIR.parent / "local" / "LOCKDOWN"

    def active(self) -> bool:
        if os.environ.get("NCHALO_LOCKDOWN", "").strip().lower() in ("1", "true", "yes", "on"):
            return True
        now = time.monotonic()
        if now - self._at >= self.ttl:
            self._at = now
            try:
                self._on = self.path().is_file()
            except OSError:
                self._on = False
        return self._on


# --------------------------------------------------------------------------- 본문 크기
JSON_BODY_LIMIT = 64 * 1024
LARGE_BODY_LIMIT = 256 * 1024
# 대화 기록·코스 전체를 함께 보내는 요청만 크게 둔다.
LARGE_BODY_PATHS = {"/api/bookings", "/api/concierge", "/api/concierge/stream", "/api/console/ask",
                    "/api/plan/revise", "/api/route", "/api/bench", "/api/exit-waves", "/api/groups",
                    "/api/simulate", "/api/reviews"}


def body_limit(path: str) -> int:
    return LARGE_BODY_LIMIT if path in LARGE_BODY_PATHS else JSON_BODY_LIMIT


# --------------------------------------------------------------------------- 보안 헤더
# 오늘은 보고 전용(Report-Only)으로만 보낸다. 브라우저 콘솔의 위반 기록을 보고 고친 뒤 강제로 바꾼다.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://dapi.kakao.com "
    "https://*.daumcdn.net http://*.daumcdn.net",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://fonts.googleapis.com",
    "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net",
    "img-src 'self' data: blob: https: http://*.daumcdn.net http://*.kakao.com",
    "connect-src 'self' https://*.kakao.com https://*.daumcdn.net https://tiles.openfreemap.org "
    "https://*.openstreetmap.org https://*.basemaps.cartocdn.com https://cdn.jsdelivr.net https://unpkg.com",
    "worker-src 'self' blob:",
    "media-src 'self' blob:",
    "frame-src 'self' https://*.kakao.com",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
])
# 카메라는 거점 QR 스캔(views/shop.js), 위치는 내 위치(live-loc.js). 음성 입력은 없어 마이크는 막는다.
PERMISSIONS_POLICY = "geolocation=(self), camera=(self), microphone=(), payment=(), usb=()"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": PERMISSIONS_POLICY,
    "Content-Security-Policy-Report-Only": CSP,
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}

CORS_ORIGINS = ["https://nchalo.com", "https://www.nchalo.com"]
CORS_LOCAL_RE = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"


@dataclass
class SecurityState:
    """앱마다 하나. GuardMiddleware 와 /api/health?detail=1 이 같이 본다."""
    gate: ConcurrencyGate
    lockdown: Lockdown

    @classmethod
    def from_env(cls) -> "SecurityState":
        return cls(ConcurrencyGate.from_env(), Lockdown())
