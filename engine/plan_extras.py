"""plan_packages 선택 기능의 한곳 모음 (계약 #230). router 는 이 모듈의 두 함수만 부른다.

route_ok(q, route, legs): 동선 후보 거르기(실내 선호 등). False 면 그 동선을 버린다.
apply(packages, q): 완성된 패키지에 선택 기능 결과를 붙인다. 요청 필드가 기본값이면 패키지를 바꾸지 않는다.
"""
from __future__ import annotations

from . import weather_pref


def route_ok(q: dict, route: list[dict], legs: list[dict]) -> bool:
    return weather_pref.route_ok(q, route, legs)


def apply(packages: list[dict], q: dict) -> list[dict]:
    if weather_pref.enabled(q):
        for p in packages:
            p.setdefault("meta", {}).update({"indoor": True, "walk_cap_m": weather_pref.WALK_CAP_M})
            weather_pref.ride_short_hops(p)
    return packages
