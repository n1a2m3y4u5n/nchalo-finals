"""AI 비용 가드: 원화 일일 예산 (docs/next/C_data_tech.md E11, 백로그 6).

호출 횟수가 아니라 돈으로 막는다. Claude 응답의 `usage`(input_tokens, output_tokens, cache_read_input_tokens,
cache_creation_input_tokens) × 아래 가격표 × 환율로 호출마다 원화 비용을 계산해 오늘(KST) 누적에 더한다.
누적이 `NCHALO_AI_DAILY_BUDGET_WON`(기본 3,000원)에 닿으면 AiService 가 규칙 기반 대체로 돌린다
(`fallback_reason: "budget_exhausted"`).

누적을 어디에 두는가 (선택: 수집기 공유 카운터 + 머신별 보수적 대체)
- 공유(권장): `NCHALO_AI_LEDGER_URL`(예: http://nchalo-collector.internal:8080)이 있으면 수집기의 카운터에 더하고
  읽는다. 수집기는 볼륨이 있는 머신 1대라 재시작·웹 머신 여러 대에서도 하루 합계가 하나로 유지된다.
  계약(수집기 쪽 구현 필요, JSON):
    GET  {url}/internal/counters/{name}                 → {"name": str, "values": {"won": float, "calls": int, ...}}
    POST {url}/internal/counters/{name}  {"add": {...}}  → 같은 형식(더한 뒤 합계). 원자적 덧셈.
  name = "ai-budget-YYYY-MM-DD"(KST). `NCHALO_INTERNAL_TOKEN` 이 있으면 `X-Internal-Token` 헤더로 보낸다.
- 대체(로컬): URL 이 없거나 수집기가 응답하지 않으면 프로세스마다 예산 ÷ (`FLY_MACHINE_COUNT` × `WEB_CONCURRENCY`)
  까지만 쓴다(Fly 에서 FLY_MACHINE_COUNT 가 없으면 2 — fly deploy 기본 머신 수, 로컬은 1. 워커 기본 1).
  머신·워커가 여러 개여도 합계는 예산을 넘지 않는다.
  메모리 누적은 머신 재시작 때 0 이 된다. `NCHALO_AI_LEDGER_PATH` 에 쓰기 가능한 경로(로컬 PC, 볼륨)를 주면
  JSON 파일로 남겨 프로세스 재시작에도 이어 간다(Fly 루트 파일 시스템은 재시작 때 초기화되므로 볼륨이 필요하다).
- 동시에 진행 중인 요청은 시작 시점에 검사하므로 예산을 진행 중 요청 몇 개만큼 넘을 수 있다(컨시어지 1건 ≈ 100원 안팎).

비밀 값(키·토큰·URL)은 status() 에 넣지 않는다(설정 여부만).
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote

import httpx

from .schemas import now_kst

log = logging.getLogger("nchalo.server")

# =========================================================================== 가격표 (한 곳)
# 미화 / 100만 토큰. 출처: claude-api 스킬 모델표(2026-10-06 캐시) + 캐시 쓰기 배수(5분 1.25×, 1시간 2×).
# TODO(가격 확인): 배포 전·가격 공지 때마다 https://platform.claude.com/docs/en/about-claude/pricing 와 대조한다.
# Haiku 5.5 캐시 읽기 값은 표에 없어 기본 배수(입력의 0.1×)로 넣었다. 프롬프트 10만 토큰 초과 시 5배(0.50/2.50).
PRICE_SOURCE = "claude-api skill model table (cached 2026-10-06); verify at https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_USD_PER_MTOK: dict[str, dict[str, float]] = {
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_write_5m": 2.50, "cache_write_1h": 4.00, "cache_read": 0.20},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write_5m": 0.125, "cache_write_1h": 0.20, "cache_read": 0.01,
                         "long_prompt_over": 100_000, "long_prompt_factor": 5.0},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write_5m": 5.00, "cache_write_1h": 8.00, "cache_read": 0.20},
}
# 표에 없는 모델(서버 측 거절 대체로 다른 모델이 답한 경우 등)은 가장 비싼 등급(Fable 5.1)으로 보수적으로 센다.
UNKNOWN_MODEL_PRICE = {"input": 10.00, "output": 50.00, "cache_write_5m": 12.50, "cache_write_1h": 20.00, "cache_read": 1.00}
DEFAULT_USD_KRW = 1500.0       # 보수적으로 높게 둔 환율. NCHALO_USD_KRW 로 바꾼다.
DEFAULT_BUDGET_WON = 3000.0

TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
REMOTE_TIMEOUT_SEC = 1.5       # 수집기 호출 타임아웃(요청 경로에서 부르므로 짧게)
REMOTE_REFRESH_SEC = 30.0      # 공유 합계를 다시 읽는 주기
REMOTE_STALE_SEC = 120.0       # 이보다 오래된 공유 합계는 믿지 않고 로컬 몫으로 판단
REMOTE_BACKOFF_SEC = 30.0      # 수집기 실패 뒤 다시 시도하기까지


def _u(usage: Any, name: str) -> int:
    v = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, 0)
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def price_for(model: str | None) -> dict[str, float]:
    m = str(model or "")
    if m in PRICES_USD_PER_MTOK:
        return PRICES_USD_PER_MTOK[m]
    for k, v in PRICES_USD_PER_MTOK.items():  # 날짜·지역 접미사가 붙은 id
        if m.startswith(k):
            return v
    return UNKNOWN_MODEL_PRICE


WEB_SEARCH_USD = 0.01


def cost_usd(model: str | None, usage: Any) -> float:
    """응답 usage → 미화. cache_creation 의 TTL 구분(ephemeral_5m/1h)이 있으면 따로 센다."""
    p = price_for(model)
    inp, out = _u(usage, "input_tokens"), _u(usage, "output_tokens")
    read, write = _u(usage, "cache_read_input_tokens"), _u(usage, "cache_creation_input_tokens")
    cc = usage.get("cache_creation") if isinstance(usage, dict) else getattr(usage, "cache_creation", None)
    w1h = _u(cc, "ephemeral_1h_input_tokens") if cc is not None else 0
    w1h = min(w1h, write)
    factor = 1.0
    if p.get("long_prompt_over") and inp + read + write > p["long_prompt_over"]:
        factor = p.get("long_prompt_factor", 1.0)
    usd = (inp * p["input"] + out * p["output"] + read * p["cache_read"]
           + (write - w1h) * p["cache_write_5m"] + w1h * p["cache_write_1h"]) / 1_000_000
    # 서버 측 웹 검색은 토큰과 별도로 1회 $0.01(1,000회 $10)
    stu = usage.get("server_tool_use") if isinstance(usage, dict) else getattr(usage, "server_tool_use", None)
    searches = _u(stu, "web_search_requests") if stu is not None else 0
    return usd * factor + searches * WEB_SEARCH_USD


def _zero() -> dict[str, float]:
    return {"won": 0.0, "calls": 0, **{k: 0 for k in TOKEN_FIELDS}}


def _add(a: dict, b: dict) -> None:
    for k, v in b.items():
        a[k] = a.get(k, 0) + v


def _env_num(env: Mapping[str, str], name: str, default: float) -> float:
    try:
        v = float(env.get(name, default))
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def machine_count(env: Mapping[str, str]) -> int:
    raw = (env.get("FLY_MACHINE_COUNT") or "").strip()
    if raw:
        try:
            return max(1, int(float(raw)))
        except ValueError:
            pass
    return 2 if env.get("FLY_APP_NAME") else 1


def workers_per_machine(env: Mapping[str, str]) -> int:
    """uvicorn 워커 수(WEB_CONCURRENCY). 워커 프로세스마다 메모리 누적이 따로라 로컬 몫을 그만큼 더 나눈다."""
    try:
        return max(1, int(float(env.get("WEB_CONCURRENCY") or 1)))
    except ValueError:
        return 1


class AiBudget:
    """원화 일일 예산. 테스트는 env·transport(httpx.MockTransport)·today 를 주입한다."""

    def __init__(self, env: Mapping[str, str] | None = None, clock: Callable[[], float] = time.monotonic,
                 transport: httpx.BaseTransport | None = None, today: Callable[[], str] | None = None):
        e = env if env is not None else os.environ
        self.budget_won = max(0.0, _env_num(e, "NCHALO_AI_DAILY_BUDGET_WON", DEFAULT_BUDGET_WON))
        self.usd_krw = max(1.0, _env_num(e, "NCHALO_USD_KRW", DEFAULT_USD_KRW))
        self.machines = machine_count(e)
        self.workers = workers_per_machine(e)
        self.machine_id = (e.get("FLY_MACHINE_ID") or "local").strip()[:40]
        self.path = Path(e["NCHALO_AI_LEDGER_PATH"]) if (e.get("NCHALO_AI_LEDGER_PATH") or "").strip() else None
        self.url = (e.get("NCHALO_AI_LEDGER_URL") or "").strip().rstrip("/") or None
        self._token = (e.get("NCHALO_INTERNAL_TOKEN") or "").strip() or None
        self._transport = transport
        self.clock = clock
        self._today = today or (lambda: now_kst().date().isoformat())
        self._lock = threading.Lock()
        self._day = self._today()
        self._local = _zero()       # 이 프로세스(머신)의 오늘 누적
        self._pending = _zero()     # 수집기에 아직 못 보낸 몫
        self._remote: dict | None = None
        self._remote_at = -math.inf
        self._down_until = -math.inf
        self._last_error: str | None = None
        self._file_error = False
        self._last_sync: str | None = None
        self._sync_lock = threading.Lock()   # 같은 밀린 몫을 두 번 보내지 않게 한 번에 하나만
        self._load()

    # ------------------------------------------------------------------ 판정
    @property
    def local_limit_won(self) -> float:
        return self.budget_won / (self.machines * self.workers)

    def _roll(self) -> None:
        day = self._today()
        if day != self._day:
            self._day, self._local, self._pending, self._remote = day, _zero(), _zero(), None

    def _shared_ok(self) -> bool:
        return self._remote is not None and self.clock() - self._remote_at <= REMOTE_STALE_SEC

    def _view(self) -> tuple[str, float, float]:
        """(mode, 오늘 쓴 원화, 한도). lock 안에서 부른다."""
        if self.url and self._shared_ok():
            return "shared", float(self._remote.get("won", 0)) + self._pending["won"], self.budget_won
        mode = "local-fallback" if self.url else "local"
        return mode, self._local["won"], self.local_limit_won

    def allow(self) -> bool:
        """새 AI 요청을 시작해도 되는가(시작 시점 검사)."""
        with self._lock:
            self._roll()
        if self.url and self.clock() - self._remote_at > REMOTE_REFRESH_SEC:
            self._sync()
        with self._lock:
            _, spent, limit = self._view()
            return limit > 0 and spent < limit

    def charge(self, model: str | None, usage: Any) -> float:
        """Claude 호출 1회 비용을 누적하고 원화를 돌려준다."""
        won = cost_usd(model, usage) * self.usd_krw
        add = {"won": won, "calls": 1, **{k: _u(usage, k) for k in TOKEN_FIELDS}}
        with self._lock:
            self._roll()
            _add(self._local, add)
            if self.url:
                _add(self._pending, add)
            self._save()
        if self.url:
            self._sync()
        return won

    # ------------------------------------------------------------------ 수집기 공유 카운터
    def _name(self) -> str:
        return f"ai-budget-{self._day}"

    def _sync(self) -> None:
        """밀린 몫이 있으면 POST(더하기), 없으면 GET(읽기). 실패하면 30초 동안 다시 부르지 않는다."""
        if not self.url or self.clock() < self._down_until:
            return
        if not self._sync_lock.acquire(blocking=False):
            return
        try:
            self._sync_locked()
        finally:
            self._sync_lock.release()

    def _sync_locked(self) -> None:
        with self._lock:
            day, pending = self._day, dict(self._pending)
        url = f"{self.url}/internal/counters/{quote(f'ai-budget-{day}', safe='')}"
        headers = {"X-Internal-Token": self._token} if self._token else {}
        try:
            with httpx.Client(timeout=REMOTE_TIMEOUT_SEC, transport=self._transport, follow_redirects=False) as c:
                if pending["calls"] or pending["won"]:
                    r = c.post(url, json={"add": pending, "machine": self.machine_id}, headers=headers)
                else:
                    r = c.get(url, headers=headers)
            if r.status_code >= 400:
                raise ValueError(f"http_{r.status_code}")
            j = r.json()
            values = j.get("values") if isinstance(j, dict) else None
            if not isinstance(values, dict):
                raise ValueError("bad_format")
        except (httpx.HTTPError, ValueError, TypeError) as e:
            reason = "timeout" if isinstance(e, httpx.TimeoutException) else (
                "network" if isinstance(e, httpx.HTTPError) else str(e) or type(e).__name__)
            if reason != self._last_error:
                log.warning("AI 예산 공유 카운터 실패(%s): 머신별 몫(%.0f원)으로 판단", reason, self.local_limit_won)
            self._last_error, self._down_until = reason, self.clock() + REMOTE_BACKOFF_SEC
            return
        with self._lock:
            if day != self._day:
                return
            if pending["calls"] or pending["won"]:
                for k, v in pending.items():  # 보내는 동안 더해진 몫은 남긴다
                    self._pending[k] = self._pending.get(k, 0) - v
            self._remote, self._remote_at = values, self.clock()
            self._last_error, self._last_sync = None, now_kst().isoformat(timespec="seconds")

    # ------------------------------------------------------------------ 로컬 파일
    def _load(self) -> None:
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.warning("AI 예산 파일을 읽지 못했습니다(%s): 0원부터 셉니다", type(e).__name__)
            return
        if isinstance(data, dict) and data.get("day") == self._day:
            for k in self._local:
                if isinstance(data.get(k), (int, float)):
                    self._local[k] = data[k]
            for k in self._pending:
                v = (data.get("pending") or {}).get(k) if isinstance(data.get("pending"), dict) else None
                if isinstance(v, (int, float)):
                    self._pending[k] = v

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps({"day": self._day, **self._local, "pending": self._pending,
                                       "machine": self.machine_id}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            if not self._file_error:
                log.warning("AI 예산 파일 저장 실패(%s): 메모리로만 셉니다", type(e).__name__)
            self._file_error = True

    # ------------------------------------------------------------------ 상태
    def status(self) -> dict:
        with self._lock:
            self._roll()
            mode, spent, limit = self._view()
            local = dict(self._local)
        return {
            "daily_budget_won": round(self.budget_won),
            "spent_today_won": round(spent, 1),
            "remaining_won": round(max(0.0, limit - spent), 1),
            "exhausted": not (limit > 0 and spent < limit),
            "mode": mode,
            "limit_won": round(limit, 1),
            "machines": self.machines,
            "workers_per_machine": self.workers,
            "this_machine": {"spent_won": round(local["won"], 1), "calls": int(local["calls"]),
                             "tokens": {k: int(local[k]) for k in TOKEN_FIELDS}},
            "day": self._day,
            "usd_krw": self.usd_krw,
            "prices_usd_per_mtok": PRICES_USD_PER_MTOK,
            "price_source": PRICE_SOURCE,
            "ledger": {"shared_url_set": bool(self.url), "file_set": bool(self.path), "file_ok": not self._file_error,
                       "last_error": self._last_error, "last_sync": self._last_sync},
        }
