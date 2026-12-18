"""ODsay 영속 캐시·호출 수·차단 상태(#324): 재시작(메모리 비움)해도 볼륨 SQLite 에서 되살아난다. 네트워크 없음."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from server import transit_route as tr
from server.tests.test_transit_route import KEY, RESP

A, B = (37.5089, 127.1261), (37.5602, 126.8254)
DEP = "2026-12-18T23:47:00+09:00"


class Persist(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = {"ODSAY_API_KEY": KEY, "ODSAY_CACHE_PATH": os.path.join(self.dir, "odsay.db")}
        tr.clear_cache()

    def tearDown(self):
        tr.clear_cache()
        shutil.rmtree(self.dir, ignore_errors=True)

    def search(self, resp, origin=A, dest=B, dep=DEP):
        seen = []

        def fake(url, headers=None, timeout=None):
            seen.append(url)
            if isinstance(resp, Exception):
                raise resp
            return resp
        with mock.patch.dict(os.environ, self.env, clear=False), mock.patch.object(tr, "_http_get", fake), \
                mock.patch.object(tr, "_sleep", lambda s: None):
            return tr.search(origin, dest, dep), seen

    def restart(self):
        with tr._lock:                                   # 배포 = 프로세스 메모리만 사라진다
            tr._cache.clear()
            tr._state.update(day=None, calls=0, streak=0, until=0.0, reason=None, rate_trips=0, last_call=0.0)
            tr._db["loaded"] = False

    def test_response_cached_across_restart_on_150m_grid(self):
        out, seen = self.search(RESP)
        self.assertEqual(len(seen), 1)
        self.restart()
        out2, seen2 = self.search({"error": {"code": "-8"}}, origin=(A[0] + 0.0001, A[1] + 0.0001))   # 약 15m 옆(같은 칸)
        self.assertEqual(seen2, [])
        self.assertEqual(out2, out)
        _, seen3 = self.search(RESP, dep="2026-12-19T23:47:00+09:00")                     # 토요일: 다른 키
        self.assertEqual(len(seen3), 1)

    def test_calls_and_block_survive_restart(self):
        with mock.patch.dict(os.environ, self.env, clear=False):
            st = tr.status()
        self.assertTrue(st["persistent"])
        out, seen = self.search(tr.urllib.error.HTTPError("u", 429, "m", {}, None))
        self.assertIsNone(out)
        self.assertEqual(len(seen), 2)                   # 한 번 + 1.2초 뒤 한 번
        self.restart()
        with mock.patch.dict(os.environ, self.env, clear=False):
            st = tr.status()
        self.assertEqual(st["calls_today"], 2)
        self.assertTrue(st["blocked"])
        out, seen = self.search(RESP, dest=(37.49, 126.72))
        self.assertIsNone(out)                           # 막힌 동안은 묻지 않는다(기다리지도 않음)
        self.assertEqual(seen, [])

    def test_expired_cache_ignored(self):
        self.search(RESP)
        self.restart()
        with mock.patch.dict(os.environ, self.env, clear=False):
            c = tr._conn()
            with c:
                c.execute("UPDATE odsay_cache SET exp = 0")
            c.close()
            self.assertIsNone(tr._persist_get(tr.persist_key(A, B, DEP)))

    def test_no_path_means_memory_only(self):
        with mock.patch.dict(os.environ, {"ODSAY_CACHE_PATH": ""}, clear=False):
            self.assertIsNone(tr._store_path())
            self.assertIsNone(tr._conn())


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
