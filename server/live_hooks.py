"""엔진 선택 기능에 실제 외부 조회를 꽂는다 (계약 #230). main.create_app 이 한 번 부른다.

엔진은 네트워크를 모르고 주입된 함수만 쓴다. 키가 없으면 각 함수가 None·빈 목록을 돌려주고 엔진이 근사로 계산한다.
- engine.carplan: 카카오모빌리티 길찾기, 서울시 공영주차장 (server/mobility.py) — 자차·택시 요청에서만 호출
- engine.transit_route: 카카오맵 대중교통(server/kakao_transit.py, KAKAO_REST_API_KEY, 하루 1,000회, #483) 먼저(#565).
  없거나 막히면 ODsay(server/transit_route.py, ODSAY_API_KEY, 요청당 1회까지) → 서울시 환승경로(server/seoul_path.py,
  DATA_GO_KR_KEY, #450) → 자체 지하철 라우터(engine/subway_router, source=local).
  ODsay 가 1순위였을 때는 하루 10회 안팎에서 한도 초과로 막혀, 오전엔 ODsay·오후엔 카카오로 같은 길의 출처·시간이 바뀌었다.
- engine.live_transit: 서울 지하철 실시간 도착(ExternalService.subway, 30초 캐시) — 탑승이 20분 안인 지하철 귀가만
"""
from __future__ import annotations

from typing import Any

from . import kakao_transit, mobility, transit_route


def _seoul_fetcher(app: Any):
    """서울시 환승경로(#450): DATA_GO_KR_KEY 가 있을 때만. ODsay 가 None(막힘·경로 없음)일 때 부른다."""
    import json
    import os
    from . import seoul_path
    ext = getattr(app.state, "external", None)
    if ext is None or not ext.key("DATA_GO_KR_KEY") or os.environ.get("SEOUL_PATH", "1") in ("0", "off"):
        return None

    def get_json(params: dict) -> dict:
        svc = app.state.external
        r = svc._request("seoul_path", "GET", svc._data_go_kr_url(seoul_path.URL, svc.key("DATA_GO_KR_KEY"), params),
                         check_status=False)
        if r.status_code in (401, 403) or "등록되지 않은" in r.text[:300] or "NOT_REGISTERED" in r.text[:300].upper():
            raise PermissionError("not_approved")
        return json.loads(r.text)
    return seoul_path.make_search(get_json, int(os.environ.get("SEOUL_PATH_DAILY_LIMIT", "900")))


def _chain(*fns):
    """앞에서부터 첫 결과를 쓰는 길찾기 묶음. 공급자마다 plan 당 횟수가 다르다(engine/transit_route.apply 가 .providers 를 읽는다):
    카카오 4번(오늘 한도의 70%를 넘으면 1번), 그 밖(ODsay 등)은 1번."""
    fns = [f for f in fns if f]
    if len(fns) <= 1:
        return fns[0] if fns else None     # 하나뿐이면 그대로(ODsay 만 있을 때 예전과 같은 함수)

    def search(origin, dest, depart=None):
        for f in fns:
            res = f(origin, dest, depart)
            if res:
                return res
        return None
    search.providers = fns
    return search


def install(app: Any, st: Any = None) -> None:
    from engine import carplan, live_transit
    from engine import transit_route as engine_route
    carplan.set_fetchers(directions=mobility.directions, parking=mobility.parking)
    engine_route.set_fetcher(_chain(kakao_transit.make_search() if kakao_transit.enabled() else None,
                                    transit_route.search if transit_route._key() else None,
                                    _seoul_fetcher(app)))
    engine_route.set_local(True)          # ODsay 가 없거나 막혀도 귀가 지하철 경로는 자체 라우터로(#324)
    ext = getattr(app.state, "external", None)
    if ext is None or not ext.key("SEOUL_SUBWAY_API_KEY"):
        live_transit.set_fetcher(None)       # 키가 없으면 시간표 그대로(live 필드도 붙이지 않음)
        return

    def arrivals(station: str) -> dict:
        svc = app.state.external              # 테스트가 바꿔 끼울 수 있게 매번 읽는다
        return svc.subway(station, st.store.get("transit", None) if st is not None else None)
    live_transit.set_fetcher(arrivals)
