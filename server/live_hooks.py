"""엔진 선택 기능에 실제 외부 조회를 꽂는다 (계약 #230). main.create_app 이 한 번 부른다.

엔진은 네트워크를 모르고 주입된 함수만 쓴다. 키가 없으면 각 함수가 None·빈 목록을 돌려주고 엔진이 근사로 계산한다.
- engine.carplan: 카카오모빌리티 길찾기, 서울시 공영주차장 (server/mobility.py) — 자차·택시 요청에서만 호출
- engine.transit_route: ODsay 대중교통 길찾기(server/transit_route.py) — ODSAY_API_KEY 가 있을 때만, 요청당 1회까지.
  없거나 막히면 자체 지하철 라우터(engine/subway_router, source=local)
- engine.live_transit: 서울 지하철 실시간 도착(ExternalService.subway, 30초 캐시) — 탑승이 20분 안인 지하철 귀가만
"""
from __future__ import annotations

from typing import Any

from . import mobility, transit_route


def install(app: Any, st: Any = None) -> None:
    from engine import carplan, live_transit
    from engine import transit_route as engine_route
    carplan.set_fetchers(directions=mobility.directions, parking=mobility.parking)
    engine_route.set_fetcher(transit_route.search if transit_route._key() else None)
    engine_route.set_local(True)          # ODsay 가 없거나 막혀도 귀가 지하철 경로는 자체 라우터로(#324)
    ext = getattr(app.state, "external", None)
    if ext is None or not ext.key("SEOUL_SUBWAY_API_KEY"):
        live_transit.set_fetcher(None)       # 키가 없으면 시간표 그대로(live 필드도 붙이지 않음)
        return

    def arrivals(station: str) -> dict:
        svc = app.state.external              # 테스트가 바꿔 끼울 수 있게 매번 읽는다
        return svc.subway(station, st.store.get("transit", None) if st is not None else None)
    live_transit.set_fetcher(arrivals)
