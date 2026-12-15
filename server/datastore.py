"""data/*.json 을 메모리에 캐시한다.

우선 engine.data.load(name) 을 쓰고(SPEC §4: app/data → engine/fixtures 순서), engine.data 가
없으면 같은 순서로 직접 읽는다.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from .engine_bridge import EngineBridge
from .errors import ApiError, DataUnavailable, EngineUnavailable

log = logging.getLogger("nchalo.server")

_MISSING = object()


class DataStore:
    def __init__(self, engine: EngineBridge, data_dir: Path, fixtures_dir: Path | None = None):
        self.engine = engine
        self.data_dir = Path(data_dir)
        self.fixtures_dir = Path(fixtures_dir) if fixtures_dir else None
        self._cache: dict[str, Any] = {}
        self._lock = threading.Lock()

    def get(self, name: str, default: Any = _MISSING) -> Any:
        if name in self._cache:
            return self._cache[name]
        with self._lock:
            if name in self._cache:
                return self._cache[name]
            try:
                value = self._load(name)
            except DataUnavailable:
                if default is not _MISSING:
                    return default
                raise
            self._cache[name] = value
            return value

    def _load(self, name: str) -> Any:
        if self.engine.has("data", "load"):
            try:
                value = self.engine.func("data", "load")(name)
                if value is not None:
                    return value
            except (FileNotFoundError, KeyError, OSError) as e:
                log.info("engine.data.load(%s) 실패, 직접 읽기 시도: %r", name, e)
            except (EngineUnavailable, ApiError):
                pass
            except Exception as e:  # 엔진 로더 오류는 직접 읽기로 우회
                log.warning("engine.data.load(%s) 오류: %r", name, e)
        for base in (self.data_dir, self.fixtures_dir):
            if base is None:
                continue
            path = base / f"{name}.json"
            if path.is_file():
                try:
                    with path.open(encoding="utf-8") as f:
                        return json.load(f)
                except (OSError, ValueError) as e:
                    raise DataUnavailable(name, f"{type(e).__name__}: {e}") from None
        raise DataUnavailable(name, "파일 없음")

    def read_optional(self, relpath: str) -> Any | None:
        """data/ 아래 임의 경로의 JSON(예: scores/alley_scores.json). 없으면 None."""
        key = f"@{relpath}"
        if key in self._cache:
            return self._cache[key]
        path = self.data_dir / relpath
        if not path.is_file():
            return None
        try:
            with path.open(encoding="utf-8") as f:
                value = json.load(f)
        except (OSError, ValueError) as e:
            log.warning("%s 읽기 실패: %r", path, e)
            return None
        self._cache[key] = value
        return value

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
