"""모든 오류를 {"error": "한국어 메시지", "detail": ...} 형식으로 맞춘다."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .jsonutil import KoreanJSONResponse

log = logging.getLogger("nchalo.server")

STATUS_MESSAGES = {
    400: "잘못된 요청입니다.",
    401: "인증이 필요합니다.",
    403: "접근이 허용되지 않습니다.",
    404: "요청한 자원을 찾을 수 없습니다.",
    405: "허용되지 않는 HTTP 메서드입니다.",
    413: "요청 본문이 너무 큽니다.",
    415: "지원하지 않는 파일 형식입니다.",
    422: "요청 값이 올바르지 않습니다.",
    429: "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
    500: "서버 내부 오류가 발생했습니다.",
    502: "외부 데이터 서버 응답이 올바르지 않습니다.",
    503: "서비스를 일시적으로 사용할 수 없습니다.",
    504: "외부 데이터 서버 응답이 늦습니다.",
}


class ApiError(StarletteHTTPException):
    """한국어 메시지와 상세 정보를 함께 담는 HTTP 오류.

    starlette HTTPException 을 상속하므로 FastAPI 가 본문을 읽는 도중 발생해도
    400 으로 덮어쓰지 않고 그대로 다시 던진다.
    """

    def __init__(self, status_code: int, error: str | None = None, detail: Any = None,
                 headers: dict[str, str] | None = None):
        self.error = error or STATUS_MESSAGES.get(status_code, "오류가 발생했습니다.")
        self.extra = detail
        super().__init__(status_code=status_code, detail=self.error, headers=headers)


class EngineUnavailable(ApiError):
    """engine 모듈 또는 함수가 아직 없을 때 503."""

    def __init__(self, module: str, func: str, reason: str):
        self.module = module
        self.func = func
        self.reason = reason
        super().__init__(
            503,
            f"분석 엔진 기능이 아직 준비되지 않았습니다: engine.{module}.{func}",
            {"module": f"engine.{module}", "function": func, "reason": reason},
        )


class DataUnavailable(ApiError):
    def __init__(self, name: str, reason: str):
        super().__init__(
            503,
            f"데이터 파일이 아직 준비되지 않았습니다: {name}.json",
            {"file": f"{name}.json", "reason": reason},
        )


def error_body(error: str, detail: Any = None) -> dict:
    return {"error": error, "detail": detail}


def error_response(status_code: int, error: str | None = None, detail: Any = None,
                   headers: dict[str, str] | None = None) -> KoreanJSONResponse:
    msg = error or STATUS_MESSAGES.get(status_code, "오류가 발생했습니다.")
    return KoreanJSONResponse(error_body(msg, detail), status_code=status_code, headers=headers)


def _validation_detail(exc: RequestValidationError) -> list[dict]:
    out = []
    for e in exc.errors():
        loc = [str(p) for p in e.get("loc", ())]
        out.append({
            "field": ".".join(p for p in loc if p not in ("body", "query", "path")) or ".".join(loc),
            "loc": loc,
            "msg": str(e.get("msg", "")),
            "type": str(e.get("type", "")),
        })
    return out


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        if exc.status_code >= 500:
            log.warning("%s %s -> %s %s %s", request.method, request.url.path,
                        exc.status_code, exc.error, exc.extra)
        return error_response(exc.status_code, exc.error, exc.extra, getattr(exc, "headers", None))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        msg = STATUS_MESSAGES.get(exc.status_code, "오류가 발생했습니다.")
        detail = exc.detail if isinstance(exc.detail, (dict, list)) else (
            None if exc.detail in (None, "", msg) else str(exc.detail))
        return error_response(exc.status_code, msg, detail, getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return error_response(422, STATUS_MESSAGES[422], _validation_detail(exc))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("처리되지 않은 오류: %s %s", request.method, request.url.path)
        return error_response(500, STATUS_MESSAGES[500], {"type": type(exc).__name__})
