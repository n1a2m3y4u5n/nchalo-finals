"""engine 패키지를 방어적으로 불러오는 다리.

engine 은 다른 에이전트가 만들고 있으므로 모듈이나 함수가 없을 수 있다. 없으면 엔드포인트가
503 과 한국어 메시지를 돌려주도록 EngineUnavailable 을 던진다. engine/ 안에 스텁을 만들지 않는다.

테스트에서는 `EngineBridge(modules={...})` 로 가짜 모듈(네임스페이스)을 주입한다.
"""
from __future__ import annotations

import importlib
import logging
import threading
from typing import Any, Callable

from .errors import ApiError, EngineUnavailable

log = logging.getLogger("nchalo.server")

# SPEC §4 의 함수 목록. /api/health 에서 준비 상태를 보여 준다.
SPEC_FUNCTIONS: dict[str, list[str]] = {
    "data": ["load", "data_dir"],
    "alley_score": ["train", "score_alleys"],
    "congestion": ["forecast", "timeline"],
    "pricing": ["taxi_fare", "price_package", "dynamic_discount"],
    "grouping": ["form_groups"],
    "router": ["plan_packages", "assign_dispersion"],
    "simulate": ["simulate"],
    "running": ["run_course"],
    "plogging": ["verify", "trash_hotspots"],
    "nlp": ["parse_request"],
    "registry": ["models"],
}


class EngineBridge:
    def __init__(self, package: str = "engine", modules: dict[str, Any] | None = None):
        self.package = package
        self._modules = modules  # 주입된 가짜 모듈. None 이면 실제 import
        self._warned: set[str] = set()
        self._lock = threading.Lock()

    # -- 조회 ---------------------------------------------------------------
    def _module(self, module: str) -> Any:
        if self._modules is not None:
            if module not in self._modules:
                raise EngineUnavailable(module, "*", "모듈 없음(주입된 엔진)")
            return self._modules[module]
        name = f"{self.package}.{module}"
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError as e:
            reason = f"ModuleNotFoundError: {e}"
        except Exception as e:  # 엔진 import 중 오류
            reason = f"{type(e).__name__}: {e}"
        self._warn_once(name, reason)
        raise EngineUnavailable(module, "*", reason)

    def func(self, module: str, name: str) -> Callable[..., Any]:
        try:
            mod = self._module(module)
        except EngineUnavailable as e:
            raise EngineUnavailable(module, name, e.reason) from None
        fn = getattr(mod, name, None)
        if not callable(fn):
            reason = "함수 없음"
            self._warn_once(f"{self.package}.{module}.{name}", reason)
            raise EngineUnavailable(module, name, reason)
        return fn

    def has(self, module: str, name: str) -> bool:
        try:
            self.func(module, name)
            return True
        except EngineUnavailable:
            return False

    def call(self, module: str, name: str, *args: Any, **kwargs: Any) -> Any:
        fn = self.func(module, name)
        try:
            return fn(*args, **kwargs)
        except NotImplementedError as e:
            raise EngineUnavailable(module, name, f"NotImplementedError: {e}") from None
        except ApiError:
            raise
        except (ValueError, KeyError, LookupError) as e:
            code, msg = getattr(e, "code", None), getattr(e, "message", None)
            if isinstance(code, str) and isinstance(msg, str):
                # 엔진이 이유를 정해 거절한 경우(예: anywhere.PlanUnavailable): 그 문구와 code 를 그대로 422 로
                log.info("engine.%s.%s 거절(%s)", module, name, code)
                raise ApiError(422, msg, {"code": code, "engine": f"engine.{module}.{name}"}) from None
            # 엔진이 입력을 거부한 경우(없는 행사 id 등)는 400 으로 돌려준다.
            log.info("engine.%s.%s 입력 거부: %r", module, name, e)
            raise ApiError(400, "요청을 처리할 수 없습니다. 입력 값을 확인해 주세요.",
                           {"engine": f"engine.{module}.{name}", "reason": f"{type(e).__name__}: {e}"}) from None
        except Exception as e:
            log.exception("engine.%s.%s 실행 오류", module, name)
            raise ApiError(500, "분석 엔진 처리 중 오류가 발생했습니다.",
                           {"engine": f"engine.{module}.{name}", "reason": f"{type(e).__name__}: {e}"}) from None

    def status(self) -> dict[str, Any]:
        ready, missing = [], []
        for module, funcs in SPEC_FUNCTIONS.items():
            for f in funcs:
                (ready if self.has(module, f) else missing).append(f"{module}.{f}")
        return {"ready": len(ready), "total": len(ready) + len(missing), "missing": missing}

    def _warn_once(self, key: str, reason: str) -> None:
        with self._lock:
            if key in self._warned:
                return
            self._warned.add(key)
        log.warning("엔진 기능 없음: %s (%s)", key, reason)
