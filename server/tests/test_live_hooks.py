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


if __name__ == "__main__":
    unittest.main()
