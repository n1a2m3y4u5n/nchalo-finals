"""/api/external/weather 의 suggest_indoor·suggest_reason(#231). 네트워크 없이 MockTransport."""
import unittest

import httpx

from server.external import ExternalService
from server.tests.test_external import JAMSIL, NOW, Recorder, kma_items, kma_json, ncst_json


def _svc(items):
    rec = Recorder({"getVilageFcst": lambda r: httpx.Response(200, json=kma_json(items)),
                    "getUltraSrtNcst": lambda r: httpx.Response(200, json=ncst_json(t1h="10", wsd="1"))})
    return ExternalService(transport=rec.transport(), env={"DATA_GO_KR_KEY": "fake-key"})


class SuggestIndoor(unittest.TestCase):
    def test_rain_reason(self):
        w = _svc(kma_items(NOW.replace(minute=0), 6, rain_at=1, tmp=10.0, wsd=1.0)).weather("jamsil", JAMSIL, now=NOW)
        self.assertTrue(w["suggest_indoor"])
        self.assertEqual(w["suggest_reason"], "21시부터 비 70%")

    def test_clear(self):
        w = _svc(kma_items(NOW.replace(minute=0), 6, rain_at=None, tmp=10.0, wsd=1.0)).weather("jamsil", JAMSIL, now=NOW)
        self.assertFalse(w["suggest_indoor"])
        self.assertIsNone(w["suggest_reason"])

    def test_no_center(self):
        w = ExternalService(env={}).weather("jamsil", None, now=NOW)
        self.assertFalse(w["suggest_indoor"])


if __name__ == "__main__":
    unittest.main()
