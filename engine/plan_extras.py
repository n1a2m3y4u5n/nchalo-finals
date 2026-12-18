"""plan_packages 선택 기능의 한곳 모음 (계약 #230). router 는 이 모듈의 두 함수만 부른다.

route_ok(q, route, legs): 동선 후보 거르기(실내 선호, 자차·술 안 마심이면 주점 제외). False 면 그 동선을 버린다.
no_guard(q): 자차·택시 귀가면 막차 가드레일을 두지 않는다.
apply(packages, q): 완성된 패키지에 선택 기능 결과(실내 택시 구간, 자차·대리·택시 귀가, ODsay 대중교통 경로, 실시간 지하철 대기)를 붙이고,
  서울 밖 집이면 귀가 계획에 택시 대안·지역·intercity(지방 집)를 붙이고(farhome, #318),
  마지막에 구간 좌표를 길 따라 채운다(leg_geometry, #302). 요청 필드가 기본값이면 패키지를 바꾸지 않는다.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from . import carplan, extroute, farhome, home_options, homecar, lastmile, leg_geometry, live_transit, party, transit_route, weather_pref


def route_ok(q: dict, route: list[dict], legs: list[dict]) -> bool:
    return weather_pref.route_ok(q, route, legs) and carplan.route_ok(q, route, legs) and party.route_ok(q, route, legs)


def no_guard(q: dict) -> bool:
    return carplan.no_guard(q)


def apply(packages: list[dict], q: dict) -> list[dict]:
    if weather_pref.enabled(q):
        for p in packages:
            p.setdefault("meta", {}).update({"indoor": True, "walk_cap_m": weather_pref.WALK_CAP_M})
            weather_pref.ride_short_hops(p)
    packages = transit_route.apply([carplan.apply(p, q) for p in packages], q)   # ODsay 실제 경로(#258)
    packages = [lastmile.apply(p, q) for p in packages]   # 내린 역 → 집 문 앞(도보·택시, #375)
    packages = [farhome.finalize(live_transit.apply(p, q), q) for p in packages]   # 서울 밖 집(#318)
    packages = [homecar.apply(p, q) for p in packages]   # 자차 귀가 비교(#406)
    packages = [home_options.finish(p, q) for p in packages]   # 귀가 선택지에 택시(home_plan.home_options)
    packages = party.apply(packages, q)   # 청소년·어린이 동행 설명(#379)
    # 지도 선을 길 따라(walknet·ODsay), 그래프 밖은 외부 도보 라우터(#377), 없으면 approx(#302).
    # 외부 호출이 끼면 패키지마다 기다리지 않도록 나란히 돌린다(패키지끼리 공유하는 값은 락 있는 캐시뿐).
    if len(packages) > 1 and not extroute.disabled():
        with ThreadPoolExecutor(max_workers=min(5, len(packages))) as pool:
            return list(pool.map(leg_geometry.apply, packages))
    return [leg_geometry.apply(p) for p in packages]


def needs_home_upgrade(pkg: dict) -> bool:
    """귀가 지하철 구간이 실제 길찾기(카카오·ODsay 등)가 아니라 자체 라우터(local)·근사(approx)로 그려진 패키지인가."""
    hp = pkg.get("home_plan") or {}
    if hp.get("mode") != "subway":
        return False
    lg = transit_route.home_leg(pkg)
    if lg is None:
        return False
    route = hp.get("route") or {}
    return lg.get("source") in (None, "local") or bool(route.get("approx")) or not route.get("sections")


def upgrade_home(pkg: dict, q: dict, fetch) -> bool:
    """이미 만들어진 패키지의 귀가 구간을 fetch(origin, dest, depart)가 주는 실제 경로로 바꾼다(제자리, 성공하면 True).
    plan 때 횟수 한도로 자체 라우터에 떨어진 패키지를 상세·예약 때 한 번 더 올린다. 가격·택시 선택지는 그대로 두고
    대중교통 선택지·구간(sections)·선·막차 가드레일만 새 경로로 바꾼다."""
    if not q.get("home") or not needs_home_upgrade(pkg):
        return False
    lg, a, b = transit_route.home_legs(pkg)
    res = fetch((float(a["lat"]), float(a["lng"])), (float(b["lat"]), float(b["lng"])), a.get("depart"))
    if not res:
        return False
    hp = pkg.get("home_plan") or {}
    taxis = [o for o in hp.get("home_options") or [] if o.get("kind") == "taxi"]
    before = dict(lg)
    if not transit_route._route_home(pkg, q, lg, a, b, res):
        lg.clear(); lg.update(before)
        return False
    hp = pkg.get("home_plan") or {}
    if taxis:
        hp["home_options"] = ([o for o in hp.get("home_options") or [] if o.get("kind") != "taxi"] + taxis)[:home_options.MAX_OPTIONS]
    lastmile.apply(pkg, q)
    leg_geometry.apply(pkg)
    return True
