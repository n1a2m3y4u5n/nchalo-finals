"""기본 남용 방지와 응답 헤더.

- 모든 /api/* 요청 제한. 등급(ai·heavy·search·lookup·auth·read)별 세션+IP 버킷은 security.py(#667),
  POST 는 아래 기존 버킷(메모리 토큰 버킷 두 겹)도 지난다.
  · 클라이언트별: 익명 세션 id(서명한 httpOnly 쿠키 `nchalo_cid` 또는 `X-Client-Id` 헤더)마다 버킷 하나.
    본선장처럼 관객 전체가 공용 Wi-Fi 의 IP 하나를 써도 사람마다 따로 센다.
  · IP별 상한: 같은 IP 전체에 느슨한 상한(기본 클라이언트 한도 × 10). id 를 계속 바꾸는 남용을 막는 바닥.
  · `NCHALO_EVENT_MODE=1` 이면 두 한도를 시연용 하한값 이상으로 올린다.
- 요청 본문 크기 제한(Content-Length 선검사 + 스트리밍 바이트 계수)
- Cache-Control 과 기본 보안 헤더

순수 ASGI 미들웨어로 작성해 스트리밍 응답과 정적 파일에 영향을 주지 않는다.
쿠키 id 는 요청 제한에만 쓰는 무작위 값이다(개인정보 없음, 서버는 메모리 버킷 키로만 들고 있다가 버린다).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import math
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Mapping

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .errors import STATUS_MESSAGES, ApiError, error_response
from . import security as sec

log = logging.getLogger("nchalo.server")

IP_FACTOR = 10.0                 # IP 상한 기본값 = 클라이언트 한도 × 10
# NCHALO_EVENT_MODE=1 일 때의 하한(분당, 버스트). 환경변수 값이 더 크면 그 값을 쓴다.
EVENT_CLIENT_PER_MIN, EVENT_CLIENT_BURST = 120.0, 60.0
EVENT_IP_PER_MIN, EVENT_IP_BURST = 6000.0, 3000.0
NETWORK_429 = "같은 네트워크에서 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."


def event_mode(env: Mapping[str, str] | None = None) -> bool:
    v = (env if env is not None else os.environ).get("NCHALO_EVENT_MODE", "")
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _env_f(env: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(env.get(name, default))
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------- 요청 제한
@dataclass
class RateLimitConfig:
    capacity: float = 30.0          # 클라이언트 버킷 크기(순간 최대 요청 비용)
    refill_per_sec: float = 1.0     # 초당 충전량(분당 60)
    costs: dict[str, float] = field(default_factory=lambda: {
        "/api/simulate": 3.0,
        "/api/plan": 2.0,
    })
    max_clients: int = 20000
    ip_capacity: float | None = None        # 같은 IP 전체 상한. None 이면 capacity × IP_FACTOR
    ip_refill_per_sec: float | None = None  # None 이면 refill_per_sec × IP_FACTOR
    event_mode: bool = False
    # 엔드포인트 등급별 한도(security.DEFAULT_CLASS_LIMITS 형식). None 이면 등급 제한을 끈다(직접 만든 설정·시험).
    class_limits: dict[str, tuple[float, float, float, float]] | None = None

    def ip_config(self) -> "RateLimitConfig":
        cap = self.ip_capacity if self.ip_capacity is not None else self.capacity * IP_FACTOR
        refill = self.ip_refill_per_sec if self.ip_refill_per_sec is not None else self.refill_per_sec * IP_FACTOR
        return RateLimitConfig(capacity=max(cap, 1.0), refill_per_sec=max(refill, 0.0), costs={},
                               max_clients=self.max_clients)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "RateLimitConfig":
        """RATE_LIMIT_PER_MIN/BURST(클라이언트별, 기본 60/30), RATE_LIMIT_IP_PER_MIN/BURST(IP 상한, 기본 ×10),
        NCHALO_EVENT_MODE=1 이면 하한 120/60 · IP 6000/3000."""
        e = env if env is not None else os.environ
        per_min = max(_env_f(e, "RATE_LIMIT_PER_MIN", 60.0), 0.0)
        burst = max(_env_f(e, "RATE_LIMIT_BURST", 30.0), 1.0)
        ip_per_min = max(_env_f(e, "RATE_LIMIT_IP_PER_MIN", per_min * IP_FACTOR), 0.0)
        ip_burst = max(_env_f(e, "RATE_LIMIT_IP_BURST", burst * IP_FACTOR), 1.0)
        ev = event_mode(e)
        if ev:
            per_min, burst = max(per_min, EVENT_CLIENT_PER_MIN), max(burst, EVENT_CLIENT_BURST)
            ip_per_min, ip_burst = max(ip_per_min, EVENT_IP_PER_MIN), max(ip_burst, EVENT_IP_BURST)
        return cls(capacity=burst, refill_per_sec=per_min / 60.0, ip_capacity=ip_burst,
                   ip_refill_per_sec=ip_per_min / 60.0, event_mode=ev, class_limits=sec.class_limits_from_env(e))

    def describe(self) -> dict:
        ip = self.ip_config()
        return {"per_client_per_min": round(self.refill_per_sec * 60, 2), "per_client_burst": self.capacity,
                "per_ip_per_min": round(ip.refill_per_sec * 60, 2), "per_ip_burst": ip.capacity,
                "event_mode": self.event_mode,
                "classes": {k: {"per_session_per_min": v[0], "per_ip_per_min": v[2]}
                            for k, v in (self.class_limits or {}).items()}}


class TokenBucketLimiter:
    def __init__(self, config: RateLimitConfig | None = None, clock=time.monotonic):
        self.config = config or RateLimitConfig()
        self.clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, last_ts)
        self._lock = threading.Lock()
        self._ip: TokenBucketLimiter | None = None
        self._classes: dict[str, TokenBucketLimiter] = {}

    def class_limiter(self, name: str) -> "TokenBucketLimiter | None":
        """등급(ai·heavy·lookup·auth·search·read)의 세션+IP 버킷. 설정에 없는 등급이면 None."""
        limits = (self.config.class_limits or {}).get(name)
        if not limits:
            return None
        hit = self._classes.get(name)
        if hit is None:
            pm, b, ipm, ipb = limits
            hit = self._classes[name] = TokenBucketLimiter(
                RateLimitConfig(capacity=b, refill_per_sec=pm / 60.0, costs={}, max_clients=self.config.max_clients,
                                ip_capacity=ipb, ip_refill_per_sec=ipm / 60.0), clock=self.clock)
        return hit

    @property
    def ip_limiter(self) -> "TokenBucketLimiter":
        if self._ip is None:
            self._ip = TokenBucketLimiter(self.config.ip_config(), clock=self.clock)
        return self._ip

    def take_client(self, client_key: str, ip: str, cost: float = 1.0) -> tuple[bool, float, str | None]:
        """클라이언트 버킷 → IP 상한 순서로 검사. (허용, 다시 시도까지 초, 막힌 범위 'client'|'network'|None)."""
        allowed, retry = self.take(client_key, cost)
        if not allowed:
            return False, retry, "client"
        allowed, retry = self.ip_limiter.take(ip, cost)
        if not allowed:
            self.refund(client_key, cost)  # IP 상한에 걸린 요청은 개인 버킷을 쓰지 않은 것으로 돌린다
            return False, retry, "network"
        return True, 0.0, None

    def refund(self, key: str, cost: float) -> None:
        with self._lock:
            hit = self._buckets.get(key)
            if hit:
                self._buckets[key] = (min(self.config.capacity, hit[0] + cost), hit[1])

    def take(self, key: str, cost: float = 1.0) -> tuple[bool, float]:
        """토큰을 쓰고 (허용 여부, 다시 시도까지 초)를 돌려준다."""
        cfg = self.config
        now = self.clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (cfg.capacity, now))
            tokens = min(cfg.capacity, tokens + (now - last) * cfg.refill_per_sec)
            if tokens >= cost:
                self._buckets[key] = (tokens - cost, now)
                allowed, retry = True, 0.0
            else:
                self._buckets[key] = (tokens, now)
                need = cost - tokens
                retry = need / cfg.refill_per_sec if cfg.refill_per_sec > 0 else 3600.0
                allowed = False
            if len(self._buckets) > cfg.max_clients:
                self._prune(now)
        return allowed, retry

    def _prune(self, now: float) -> None:
        cfg = self.config
        full_after = cfg.capacity / cfg.refill_per_sec if cfg.refill_per_sec > 0 else 3600.0
        stale = [k for k, (_, ts) in self._buckets.items() if now - ts > full_after]
        for k in stale:
            del self._buckets[k]
        if len(self._buckets) > cfg.max_clients:  # 그래도 많으면 오래된 절반 삭제
            for k, _ in sorted(self._buckets.items(), key=lambda kv: kv[1][1])[: len(self._buckets) // 2]:
                del self._buckets[k]

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
        if self._ip is not None:
            self._ip.reset()
        for lim in self._classes.values():
            lim.reset()


def client_ip(scope: Scope) -> str:
    """요청자 IP. TCP 상대가 믿는 프록시(TRUSTED_PROXY_IPS, 기본 127.0.0.1·::1 = cloudflared 터널)일 때만
    CLIENT_IP_HEADER(기본 CF-Connecting-IP) 헤더를 믿는다. 그 밖에는 상대 주소를 쓴다 → 헤더를 꾸며도 소용없다.
    uvicorn --proxy-headers 가 X-Forwarded-For 로 상대 주소를 이미 실제 IP 로 바꿨으면 그 값을 그대로 쓴다."""
    client = scope.get("client")
    peer = client[0] if client else "unknown"
    if peer in sec.trusted_proxies():
        header = (os.environ.get("CLIENT_IP_HEADER", "").strip() or "cf-connecting-ip").lower()
        value = Headers(scope=scope).get(header)
        if value:
            return value.split(",")[0].strip()[:64]
    return peer


# --------------------------------------------------------------------------- 익명 클라이언트 id
CLIENT_COOKIE = "nchalo_cid"
CLIENT_HEADER = "x-client-id"
CLIENT_COOKIE_MAX_AGE = 30 * 86400
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")     # X-Client-Id 형식(예: crypto.randomUUID())
_COOKIE_RE = re.compile(r"^v1\.([A-Za-z0-9_-]{16,32})\.([A-Za-z0-9_-]{22})$")
_SCOPE_KEY = "nchalo.client"
_RANDOM_SECRET = secrets.token_bytes(32)
_warned_secret = False


def _client_secret() -> bytes:
    """쿠키 서명 키. NCHALO_CLIENT_SECRET(머신 여러 대가 같은 값을 써야 쿠키가 머신 사이에서 유지됨).
    없으면 프로세스마다 무작위 키 → 다른 머신에서는 새 쿠키를 받는다(요청 제한이 조금 느슨해질 뿐 안전)."""
    global _warned_secret
    s = os.environ.get("NCHALO_CLIENT_SECRET", "").strip()
    if s:
        return s.encode("utf-8")
    if not _warned_secret:
        _warned_secret = True
        log.info("NCHALO_CLIENT_SECRET 없음: 클라이언트 쿠키를 프로세스별 임시 키로 서명합니다")
    return _RANDOM_SECRET


def _sign(cid: str) -> str:
    mac = hmac.new(_client_secret(), f"nchalo-cid:v1:{cid}".encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode("ascii").rstrip("=")


def make_client_cookie(cid: str) -> str:
    return f"v1.{cid}.{_sign(cid)}"


def verify_client_cookie(value: str | None) -> str | None:
    m = _COOKIE_RE.match((value or "").strip())
    if not m:
        return None
    return m.group(1) if hmac.compare_digest(m.group(2), _sign(m.group(1))) else None


@dataclass
class ClientIdentity:
    key: str                 # 버킷 키: "h:<헤더 id>" 또는 "c:<쿠키 id>"
    ip: str
    source: str              # header | cookie | new
    new_cookie: str | None   # 새로 발급할 쿠키 값(source == new)


def identify_client(scope: Scope) -> ClientIdentity:
    """X-Client-Id(형식이 맞을 때) → 서명이 맞는 nchalo_cid 쿠키 → 새 id 발급 순서."""
    headers = Headers(scope=scope)
    ip = client_ip(scope)
    hid = (headers.get(CLIENT_HEADER) or "").strip()
    if hid and CLIENT_ID_RE.match(hid):
        return ClientIdentity(f"h:{hid}", ip, "header", None)
    cid = verify_client_cookie(cookie_parser(headers.get("cookie", "")).get(CLIENT_COOKIE))
    if cid:
        return ClientIdentity(f"c:{cid}", ip, "cookie", None)
    cid = secrets.token_urlsafe(16)
    return ClientIdentity(f"c:{cid}", ip, "new", make_client_cookie(cid))


def request_client(scope: Scope) -> tuple[str, str]:
    """(클라이언트 버킷 키, IP). GuardMiddleware 가 정한 값을 재사용하고, 없으면 쿠키 발급 없이 다시 계산한다."""
    hit = scope.get(_SCOPE_KEY)
    if isinstance(hit, ClientIdentity):
        return hit.key, hit.ip
    ident = identify_client(scope)
    return (ident.key if ident.source != "new" else f"ip:{ident.ip}"), ident.ip


def _cookie_header(value: str, secure: bool) -> str:
    return (f"{CLIENT_COOKIE}={value}; Path=/; Max-Age={CLIENT_COOKIE_MAX_AGE}; HttpOnly; SameSite=Lax"
            + ("; Secure" if secure else ""))


def _is_page(path: str) -> bool:
    return path == "/" or path.endswith(".html")


# --------------------------------------------------------------------------- 본문 제한
DEFAULT_BODY_LIMIT = 256 * 1024


class _BodyTooLarge(ApiError):
    def __init__(self, limit: int):
        super().__init__(413, STATUS_MESSAGES[413], {"max_bytes": limit})


class GuardMiddleware:
    def __init__(self, app: ASGIApp, limiter: TokenBucketLimiter | None = None,
                 body_limits: dict[str, int] | None = None, default_body_limit: int | None = None,
                 security: "sec.SecurityState | None" = None):
        self.app = app
        self.limiter = limiter if limiter is not None else TokenBucketLimiter(RateLimitConfig.from_env())
        self.body_limits = body_limits or {}
        self.default_body_limit = default_body_limit  # None 이면 경로별 기본(security.body_limit: JSON 64KB)
        self.security = security if security is not None else sec.SecurityState.from_env()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")
        api = path.startswith("/api/") and method != "OPTIONS"
        write = api and method in ("POST", "PUT", "PATCH", "DELETE")
        page = method in ("GET", "HEAD") and _is_page(path)
        if not (api or page):
            await self.app(scope, receive, send)
            return

        # 0) 익명 클라이언트 id. 없으면 서명 쿠키를 새로 발급(index.html 을 받을 때 미리 심어 둔다)
        ident = identify_client(scope)
        if ident.new_cookie and not (write or page):
            # 쿠키 없는 API GET: 쿠키를 발급하지 않고(공용 캐시 가능) IP 를 세션 키로 센다
            ident = ClientIdentity(f"ip:{ident.ip}", ident.ip, "ip", None)
        scope[_SCOPE_KEY] = ident
        if ident.new_cookie:
            cookie = _cookie_header(ident.new_cookie, secure=scope.get("scheme") == "https")
            inner_send = send

            async def send(message: Message) -> None:  # noqa: F811 - 쿠키를 붙인 send 로 바꾼다
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message).append("set-cookie", cookie)
                await inner_send(message)
        if page:
            await self.app(scope, receive, send)
            return

        kind = sec.endpoint_class(path, method)

        # 1) 비상 잠금(NCHALO_LOCKDOWN): AI·계산 요청만 막는다. 예약·QR·정적 화면은 그대로
        if kind in ("ai", "heavy") and self.security.lockdown.active():
            await error_response(503, sec.LOCKDOWN_503, {"retry_after_sec": 30, "scope": "lockdown"},
                                 {"Retry-After": "30"})(scope, receive, send)
            return

        # 2) 등급별 요청 제한(세션 버킷 + IP 상한, security.DEFAULT_CLASS_LIMITS)
        cls_lim = self.limiter.class_limiter(kind)
        if cls_lim is not None:
            allowed, retry, which = cls_lim.take_client(ident.key, ident.ip, 1.0)
            if not allowed:
                await self._too_many(scope, receive, send, retry, which,
                                     NETWORK_429 if which == "network" else sec.CLASS_429.get(kind), kind)
                return

        if not write:
            await self._run(scope, receive, send, path)
            return

        # 3) 쓰기 요청은 기존 클라이언트별 버킷 + IP 상한(RATE_LIMIT_*)도 지난다
        cost = self.limiter.config.costs.get(path, 1.0)
        allowed, retry, which = self.limiter.take_client(ident.key, ident.ip, cost)
        if not allowed:
            if cls_lim is not None:
                cls_lim.refund(ident.key, 1.0)
            await self._too_many(scope, receive, send, retry, which, NETWORK_429 if which == "network" else None, None)
            return

        # 4) 본문 크기 제한
        limit = self.body_limits.get(path) or self.default_body_limit or sec.body_limit(path)
        length = Headers(scope=scope).get("content-length")
        if length is not None:
            try:
                if int(length) > limit:
                    await error_response(413, None, {"max_bytes": limit})(scope, receive, send)
                    return
            except ValueError:
                await error_response(400, "Content-Length 헤더가 올바르지 않습니다.")(scope, receive, send)
                return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge(limit)
            return message

        await self._run(scope, limited_receive, send, path)

    async def _too_many(self, scope: Scope, receive: Receive, send: Send, retry: float, which: str | None,
                        msg: str | None, kind: str | None) -> None:
        secs = max(1, math.ceil(retry))
        detail = {"retry_after_sec": secs, "scope": which}
        if kind:
            detail["class"] = kind
        await error_response(429, msg, detail, {"Retry-After": str(secs)})(scope, receive, send)

    async def _run(self, scope: Scope, receive: Receive, send: Send, path: str) -> None:
        """무거운 계산은 동시 실행 상한(security.ConcurrencyGate) 안에서만 돌린다. 넘치면 503 + Retry-After."""
        if not sec.is_gated(path):
            await self.app(scope, receive, send)
            return
        gate = self.security.gate
        if not await gate.acquire():
            await error_response(503, sec.BUSY_503, {"retry_after_sec": 3, "scope": "busy"},
                                 {"Retry-After": "3"})(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            gate.release()


# --------------------------------------------------------------------------- 응답 헤더
API_CACHEABLE = {"/api/areas", "/api/alleys", "/api/events", "/api/models", "/api/sources"}


def cache_policy(path: str, method: str, status: int) -> str | None:
    if path.startswith("/api/"):
        if method == "GET" and status == 200 and path in API_CACHEABLE:
            return "public, max-age=300"
        return "no-store"
    if path.startswith("/b/") and status == 200:
        return "public, max-age=31536000, immutable"   # 빌드별 주소(#401): 내용이 바뀌면 주소도 바뀐다
    # web/ 의 파일(index.html, js/, css/, mock/, assets/)은 이름에 해시가 없고 ES 모듈을 버전 문자열 없이
    # 불러오므로, 재배포 뒤 옛 모듈과 새 모듈이 섞이지 않게 모두 매번 ETag 로 재검증(304)한다.
    return "no-cache"


class HeadersMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET")

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    policy = cache_policy(path, method, message.get("status", 200))
                    if policy:
                        headers["Cache-Control"] = policy
                for k, v in sec.SECURITY_HEADERS.items():
                    headers.setdefault(k, v)
            await send(message)

        await self.app(scope, receive, send_wrapper)
