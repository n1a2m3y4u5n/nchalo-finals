"""엔진 선택 기능에 실제 외부 조회를 꽂는다 (계약 #230). main.create_app 이 한 번 부른다.

엔진은 네트워크를 모르고 주입된 함수만 쓴다. 키가 없으면 각 함수가 None·빈 목록을 돌려주고 엔진이 근사로 계산한다.
- engine.carplan: 카카오모빌리티 길찾기, 서울시 공영주차장 (server/mobility.py) — 자차·택시 요청에서만 호출
"""
from __future__ import annotations

from typing import Any

from . import mobility


def install(app: Any) -> None:
    from engine import carplan
    carplan.set_fetchers(directions=mobility.directions, parking=mobility.parking)
