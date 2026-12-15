"""엔진 결과를 안전한 JSON으로 바꾼다.

엔진은 numpy 스칼라, NaN, datetime 등을 돌려줄 수 있다. 브라우저의 JSON.parse 는 NaN 을
받지 못하므로 None 으로 바꾸고, numpy 값은 파이썬 기본형으로 바꾼다.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
from enum import Enum
from pathlib import PurePath
from typing import Any

from starlette.responses import JSONResponse


def to_jsonable(obj: Any, _depth: int = 0) -> Any:
    if _depth > 64:
        raise ValueError("JSON 변환 깊이 초과")
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, int):
        return int(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v, _depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [to_jsonable(v, _depth + 1) for v in obj]
    if isinstance(obj, (_dt.datetime, _dt.date, _dt.time)):
        return obj.isoformat()
    if isinstance(obj, Enum):
        return to_jsonable(obj.value, _depth + 1)
    if isinstance(obj, PurePath):
        return str(obj)
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="replace")
    model_dump = getattr(obj, "model_dump", None)
    if callable(model_dump):  # pydantic
        return to_jsonable(model_dump(), _depth + 1)
    tolist = getattr(obj, "tolist", None)  # numpy 배열·스칼라, pandas
    if callable(tolist):
        return to_jsonable(tolist(), _depth + 1)
    item = getattr(obj, "item", None)
    if callable(item):
        return to_jsonable(item(), _depth + 1)
    to_dict = getattr(obj, "to_dict", None)  # pandas DataFrame/Series
    if callable(to_dict):
        return to_jsonable(to_dict(), _depth + 1)
    return str(obj)


class KoreanJSONResponse(JSONResponse):
    """UTF-8 그대로(ensure_ascii=False) 내보내고 NaN 을 허용하지 않는 JSON 응답."""

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        return json.dumps(
            to_jsonable(content),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")


def ok(content: Any, status_code: int = 200, headers: dict[str, str] | None = None) -> KoreanJSONResponse:
    return KoreanJSONResponse(content, status_code=status_code, headers=headers)
