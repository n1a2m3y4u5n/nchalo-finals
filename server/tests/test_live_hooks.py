"""server/live_hooks.py(#233): 지하철 키가 있을 때만 엔진에 도착정보 함수를 꽂는다."""
import types
import unittest

from engine import carplan, live_transit
from server import live_hooks


class FakeExternal:
    def __init__(self, key):
        self._key = key
        self.calls = []

    def key(self, name):
        return self._key if name == "SEOUL_SUBWAY_API_KEY" else None

    def subway(self, station, transit=None):
        self.calls.append((station, transit))
        return {"fallback": False, "trains": []}


class Install(unittest.TestCase):
    def tearDown(self):
        live_transit.set_fetcher()
        carplan.set_fetchers()

    def app(self, key):
        return types.SimpleNamespace(state=types.SimpleNamespace(external=FakeExternal(key)))

    def test_no_key_no_live(self):
        live_hooks.install(self.app(None))
        self.assertIsNone(live_transit._fetch)
        self.assertIsNotNone(carplan._directions)

    def test_key_wires_subway(self):
        app = self.app("fake-subway")
        st = types.SimpleNamespace(store={"transit": {"subway": []}})
        live_hooks.install(app, st)
        self.assertEqual(live_transit._fetch("잠실"), {"fallback": False, "trains": []})
        self.assertEqual(app.state.external.calls, [("잠실", {"subway": []})])

    def test_odsay_wired_only_with_key(self):
        import os
        from unittest import mock

        from engine import transit_route as eng
        from server import transit_route
        try:
            with mock.patch.dict(os.environ, {"ODSAY_API_KEY": ""}):
                live_hooks.install(self.app(None))
                self.assertIsNone(eng._fetch)
            with mock.patch.dict(os.environ, {"ODSAY_API_KEY": "k+1"}):
                live_hooks.install(self.app(None))
                self.assertIs(eng._fetch, transit_route.search)
        finally:
            eng.set_fetcher()

    def test_kakao_before_odsay(self):
        """#565: 카카오가 길을 내면 ODsay 는 부르지 않고, 카카오가 못 내면 ODsay 로 넘어간다."""
        import os
        from unittest import mock

        from engine import transit_route as eng
        from server import kakao_transit, transit_route
        calls = []
        kakao = {"paths": [{"source": "kakao"}]}
        odsay = {"paths": [{"source": "odsay"}]}
        try:
            for kakao_res, want in ((kakao, ["kakao"]), (None, ["kakao", "odsay"])):
                calls.clear()
                fake_k = lambda *a, r=kakao_res: (calls.append("kakao"), r)[1]
                fake_o = lambda *a: (calls.append("odsay"), odsay)[1]
                with mock.patch.dict(os.environ, {"ODSAY_API_KEY": "k+1", "KAKAO_REST_API_KEY": "kk", "KAKAO_TRANSIT": "1"}), \
                        mock.patch.object(kakao_transit, "make_search", lambda *a, **k: fake_k), \
                        mock.patch.object(transit_route, "search", fake_o):
                    live_hooks.install(self.app(None))
                    got = eng._fetch((37.51, 127.07), (37.56, 126.83), None)
                self.assertEqual(calls, want)
                self.assertEqual(got["paths"][0]["source"], want[-1])
        finally:
            eng.set_fetcher()


if __name__ == "__main__":
    unittest.main()


# ODsay 는 운영에서 끔(12-19, server/transit_route.enabled). 이 파일은 클라이언트 자체를 시험하므로 켜고 돈다.
_ODSAY_OLD = None


def setUpModule():
    global _ODSAY_OLD
    import os
    _ODSAY_OLD = os.environ.get("NCHALO_ODSAY")
    os.environ["NCHALO_ODSAY"] = "1"


def tearDownModule():
    import os
    if _ODSAY_OLD is None:
        os.environ.pop("NCHALO_ODSAY", None)
    else:
        os.environ["NCHALO_ODSAY"] = _ODSAY_OLD
