"""귀가 구간 카카오 길찾기 횟수(공급자별 예산·70% 가드)와 온디맨드 승급. 녹화한 응답 모양만 쓰고 실제 호출은 없다."""
import json

import pytest

from engine import alley_score, live_transit, router, transit_route
from engine import plan_extras
from engine.tests.test_live_transit import HOME, _event
from engine.tests.test_transit_route import bang_i_magok
from server import home_upgrade, kakao_transit as kt
from server.live_hooks import _chain


@pytest.fixture(scope="module")
def req():
    alley_score.scored_alleys("jamsil")
    ev = _event()
    return {"area": "jamsil", "mode": "event", "event_id": ev["id"], "start": ev["end"], "prefs": ["술"],
            "home": HOME, "party_size": 2}


@pytest.fixture(autouse=True)
def clean():
    live_transit.set_fetcher()
    transit_route.set_fetcher()
    transit_route.set_local(False)
    kt.reset()
    yield
    transit_route.set_fetcher()
    transit_route.set_local(False)
    kt.reset()
    home_upgrade._fail.clear()


def _provider(name, budget, calls, result=None):
    def f(o, d, dep):
        calls.append((name, o, d))
        return result
    f.budget = (lambda: budget)
    return f


def test_budget_is_per_provider(req):
    """카카오 4번 + ODsay 1번: 카카오가 못 주면(None) ODsay 는 plan 당 1번만 묻는다. 같은 구간은 한 번만."""
    calls = []
    transit_route.set_fetcher(_chain(_provider("kakao", 4, calls), _provider("odsay", 1, calls)))
    router.plan_packages(req, k=5)
    kakao = [c for c in calls if c[0] == "kakao"]
    odsay = [c for c in calls if c[0] == "odsay"]
    assert len(odsay) == 1
    assert 1 < len(kakao) <= 4
    assert len({(c[1], c[2]) for c in kakao}) == len(kakao)   # 서로 다른 구간만


def test_kakao_budget_gets_more_than_one_home_leg(req):
    calls = []
    transit_route.set_fetcher(_chain(_provider("kakao", 4, calls, bang_i_magok()), _provider("odsay", 1, calls)))
    pk = router.plan_packages(req, k=5)
    routed = [p for p in pk if p["legs"][-1].get("routed")]
    kakao = [c for c in calls if c[0] == "kakao"]
    assert len(kakao) == 4 and len(routed) == 4          # 예전에는 1개만 실제 경로였다
    assert len([c for c in calls if c[0] == "odsay"]) <= 1   # 5번째만 ODsay(1번 한도)로


def test_single_provider_keeps_old_budget(req):
    """공급자가 하나뿐이고 budget 표시가 없으면 예전 그대로 plan 당 1번."""
    calls = []

    def one(o, d, dep):
        calls.append(1)
    transit_route.set_fetcher(one)
    router.plan_packages(req, k=5)
    assert len(calls) <= transit_route.CALL_BUDGET


def test_cached_result_is_free(req):
    """peek 이 결과를 주면(카카오 캐시) 호출·횟수에 안 센다."""
    calls = []
    kakao = _provider("kakao", 1, calls)
    kakao.peek = lambda o, d, dep=None: bang_i_magok()
    transit_route.set_fetcher(_chain(kakao, _provider("odsay", 1, calls)))
    pk = router.plan_packages(req, k=5)
    assert calls == []
    assert sum(1 for p in pk if p["legs"][-1].get("routed")) >= 2


def test_daily_guard_70_percent():
    assert kt.request_budget(1000) == kt.PER_REQUEST == 4
    kt._state.update(day=kt.datetime.now(kt.KST).strftime("%Y-%m-%d"), calls=699)
    assert kt.request_budget(1000) == 4
    kt._state["calls"] = 700
    assert kt.request_budget(1000) == 1
    kt._state["day"] = "2000-01-01"                 # 날이 바뀌면 다시 4
    assert kt.request_budget(1000) == 4


def test_make_search_exposes_budget_and_peek():
    s = kt.make_search(get_json=lambda p: {"status": "OK", "routes": []}, limit=100)
    assert s.budget() == 4
    assert s.peek((37.5, 127.0), (37.6, 127.1)) is None


class FakeStore:
    def __init__(self, req, packages):
        self.row = {"id": "p_1", "request_json": json.dumps(req), "packages_json": json.dumps(packages, default=str)}

    def one(self, sql, args):
        return self.row if args[0] == "p_1" else None

    def x(self, sql, args):
        self.row["packages_json"] = args[0]


def _local_plan(req):
    transit_route.set_local(True)
    pk = router.plan_packages(req, k=1)
    transit_route.set_local(False)
    return pk


def test_on_demand_upgrade_once_then_no_repeat(req):
    pk = _local_plan(req)
    assert plan_extras.needs_home_upgrade(pk[0]) and pk[0]["legs"][-1]["source"] == "local"
    store = FakeStore(req, pk)
    calls = []

    def fetch(o, d, dep):
        calls.append((o, d))
        return bang_i_magok()
    got = home_upgrade.upgrade_package(store, "p_1", pk[0]["id"], fetch=fetch)
    assert len(calls) == 1
    assert got["legs"][-1]["source"] != "local" and not plan_extras.needs_home_upgrade(got)
    saved = json.loads(store.row["packages_json"])[0]            # 예약이 복사할 저장본에 반영
    assert saved["legs"][-1]["source"] == got["legs"][-1]["source"]
    sec = saved["home_plan"]["route"]["sections"]
    assert [s["line"] for s in sec if s["mode"] == "subway"][0].startswith("5호선")
    home_upgrade.upgrade_package(store, "p_1", pk[0]["id"], fetch=fetch)   # 다시 열어도 호출 없음
    assert len(calls) == 1


def test_failed_upgrade_is_not_retried(req):
    pk = _local_plan(req)
    store = FakeStore(req, pk)
    calls = []

    def fetch(o, d, dep):
        calls.append(1)
        return None
    for _ in range(3):
        got = home_upgrade.upgrade_package(store, "p_1", pk[0]["id"], fetch=fetch)
    assert len(calls) == 1
    assert got["legs"][-1]["source"] == "local"        # 못 올리면 있던 그대로


def test_upgrade_goes_through_kakao_cache(req):
    """실제 make_search(30분 캐시): 같은 구간을 두 번 올려도 HTTP 는 한 번."""
    pk = _local_plan(req)
    hits = []
    search = kt.make_search(get_json=lambda p: hits.append(p) or {"status": "OK", "routes": []}, limit=100)
    a, b = pk[0]["stops"][-2], pk[0]["stops"][-1]
    for _ in range(2):
        search((a["lat"], a["lng"]), (b["lat"], b["lng"]), a.get("depart"))
    assert len(hits) == 1
