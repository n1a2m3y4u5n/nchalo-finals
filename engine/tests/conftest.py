import pytest


@pytest.fixture(autouse=True, scope="module")
def _local_router_off():
    """서버 테스트(create_app → live_hooks.install)가 켠 자체 지하철 라우터(#324)가 엔진 테스트로 새지 않게 끈다."""
    from engine import transit_route
    transit_route.set_local(False)
    yield
    transit_route.set_local(False)
