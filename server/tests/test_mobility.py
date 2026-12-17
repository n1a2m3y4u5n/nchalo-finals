"""server/mobility.py(#232): 길찾기·주차장 응답 해석, 캐시, 키 없음. 네트워크 없이 _http_get 을 바꿔 끼운다."""
import os
import unittest
from unittest import mock

from server import mobility

DIR_OK = {"routes": [{"result_code": 0, "summary": {"distance": 12345, "duration": 1500,
                                                    "fare": {"taxi": 15800, "toll": 900}}}]}
INFO = {"GetParkInfo": {"list_total_count": 2, "row": [
    {"PKLT_CD": "171721", "PKLT_NM": "잠실 공영", "LAT": "37.5140", "LOT": "127.1010", "TPKCT": "120",
     "BSC_PRK_CRG": "300", "BSC_PRK_HR": "5", "ADD_PRK_CRG": "300", "ADD_PRK_HR": "5"},
    {"PKLT_CD": "999", "PKLT_NM": "좌표 없음", "LAT": "", "LOT": ""}]}}
LIVE = {"GetParkingInfo": {"list_total_count": 1, "row": [
    {"PKLT_CD": "171721", "PKLT_NM": "잠실 공영", "TPKCT": "120", "NOW_PRK_VHCL_CNT": "100"}]}}


class Directions(unittest.TestCase):
    def setUp(self):
        mobility.clear_cache()

    def test_parse_and_cache(self):
        calls = []

        def fake(url, headers=None, timeout=None):
            calls.append((url, headers))
            return DIR_OK
        with mock.patch.dict(os.environ, {"KAKAO_REST_API_KEY": "fake-kakao"}), \
                mock.patch.object(mobility, "_http_get", fake):
            a = mobility.directions((37.51, 127.10), (37.56, 126.82))
            b = mobility.directions((37.51, 127.10), (37.56, 126.82))
        self.assertEqual(a, {"distance_m": 12345.0, "duration_s": 1500.0, "taxi_won": 15800, "toll_won": 900})
        self.assertEqual(a, b)
        self.assertEqual(len(calls), 1)
        self.assertIn("origin=127.1%2C37.51", calls[0][0])
        self.assertEqual(calls[0][1]["Authorization"], "KakaoAK fake-kakao")

    def test_no_key_or_error(self):
        with mock.patch.dict(os.environ, {"KAKAO_REST_API_KEY": ""}):
            self.assertIsNone(mobility.directions((37.5, 127.0), (37.6, 127.0)))
        with mock.patch.dict(os.environ, {"KAKAO_REST_API_KEY": "fake"}), \
                mock.patch.object(mobility, "_http_get", side_effect=TimeoutError()), \
                self.assertLogs("nchalo.server", "WARNING") as logs:
            self.assertIsNone(mobility.directions((37.5, 127.0), (37.6, 127.0)))
        self.assertNotIn("fake", "".join(logs.output))
        self.assertIsNone(mobility.parse_directions({"routes": [{"result_code": 104, "summary": {}}]}))


class Parking(unittest.TestCase):
    def setUp(self):
        mobility.clear_cache()

    def test_merge(self):
        def fake(url, headers=None, timeout=None):
            return INFO if "/GetParkInfo/" in url else LIVE
        with mock.patch.dict(os.environ, {"SEOUL_API_KEY": "fake-seoul"}), \
                mock.patch.object(mobility, "_http_get", fake):
            rows = mobility.parking(37.514, 127.10)
        self.assertEqual(rows, [{"name": "잠실 공영", "lat": 37.514, "lng": 127.101, "capacity": 120,
                                 "available": 20, "fee_text": "5분 300원, 추가 5분당 300원"}])

    def test_no_key_no_call(self):
        with mock.patch.dict(os.environ, {"SEOUL_API_KEY": ""}), \
                mock.patch.object(mobility, "_http_get", side_effect=AssertionError("호출하면 안 됨")):
            self.assertEqual(mobility.parking(37.5, 127.0), [])


if __name__ == "__main__":
    unittest.main()
