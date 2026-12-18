"""서울 버스 실시간 도착(#321): 네트워크 없이 httpx.MockTransport 로 검사한다."""
from __future__ import annotations

import unittest

import httpx

from server.external import ExternalService, bus_one, is_night_bus, parse_bus_items
from server.transit_route import _section

KEY = "SECRET-PORTAL+KEY/=="

OK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<ServiceResult><comMsgHeader/><msgHeader><headerCd>0</headerCd><headerMsg>정상적으로 처리되었습니다.</headerMsg>
<itemCount>0</itemCount></msgHeader><msgBody>
<itemList><arrmsg1>운행종료</arrmsg1><arrmsg2>운행종료</arrmsg2><arsId>24001</arsId><stId>123000001</stId>
<stNm>앞 정류소</stNm><rtNm>N13</rtNm><busRouteAbrv>N13</busRouteAbrv></itemList>
<itemList><arrmsg1>3분12초후[2번째 전]</arrmsg1><arrmsg2>12분4초후 [7번째 전]</arrmsg2><exps1>192</exps1><exps2>724</exps2>
<isLast1>0</isLast1><isLast2>1</isLast2><arsId>24123</arsId><stId>123000123</stId><stNm>잠실역</stNm>
<rtNm>N13</rtNm><busRouteAbrv>N13</busRouteAbrv><busRouteId>100900013</busRouteId><routeType>3</routeType></itemList>
</msgBody></ServiceResult>"""

NOT_APPROVED_XML = """<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>
<returnAuthMsg>SERVICE KEY IS NOT REGISTERED ERROR.</returnAuthMsg><returnReasonCode>30</returnReasonCode>
</cmmMsgHeader></OpenAPI_ServiceResponse>"""

EMPTY_XML = """<ServiceResult><msgHeader><headerCd>4</headerCd><headerMsg>결과가 없습니다.</headerMsg>
<itemCount>0</itemCount></msgHeader><msgBody/></ServiceResult>"""


class Rec:
    def __init__(self, fn):
        self.fn = fn
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        return self.fn(request)


def make(fn, clock=None, env=None):
    rec = Rec(fn)
    kw = {"clock": clock} if clock else {}
    svc = ExternalService(transport=httpx.MockTransport(rec), env={"DATA_GO_KR_KEY": KEY} if env is None else env, **kw)
    return svc, rec


class BusArrivalTests(unittest.TestCase):
    def test_success_two_arrivals_last_bus_night_and_cache(self):
        t = [0.0]
        svc, rec = make(lambda r: httpx.Response(200, text=OK_XML), clock=lambda: t[0])
        out = svc.bus_arrival("100900013", ars_id="24-123", route_name="N13")
        self.assertFalse(out["fallback"])
        self.assertTrue(out["found"])
        self.assertTrue(out["night_bus"])
        self.assertEqual(out["stop_name"], "잠실역")
        a, b = out["arrivals"]
        self.assertEqual((a["minutes"], a["stops_away"], a["is_last"]), (3, 2, False))
        self.assertEqual((b["minutes"], b["stops_away"], b["is_last"]), (12, 7, True))
        self.assertTrue(out["last_bus"])
        url = rec.urls[0]
        self.assertIn("ws.bus.go.kr/api/rest/arrive/getArrInfoByRouteAll", url)
        self.assertIn("busRouteId=100900013", url)
        self.assertIn("serviceKey=SECRET-PORTAL%2BKEY%2F%3D%3D", url)   # 디코딩 키는 한 번만 인코딩
        svc.bus_arrival("100900013", station_id="123000123")
        self.assertEqual(svc.calls["bus"], 1)                            # 같은 노선은 25초 캐시
        t[0] = 26.0
        svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual(svc.calls["bus"], 2)
        st = svc.status()["adapters"]["bus"]
        self.assertEqual((st["state"], st["used_by"]), ("ok", "/api/bus/arrival"))

    def test_not_approved_reported_in_status_and_breaker(self):
        t = [0.0]
        svc, rec = make(lambda r: httpx.Response(200, text=NOT_APPROVED_XML), clock=lambda: t[0])
        out = svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual((out["fallback"], out["fallback_reason"], out["arrivals"]), (True, "not_approved", []))
        st = svc.status()["adapters"]["bus"]
        self.assertEqual((st["state"], st["reason"]), ("not_approved", "not_approved"))
        self.assertIn("서울특별시_버스도착정보조회 서비스", st["action"])
        self.assertNotIn(KEY, str(st) + str(out))
        t[0] = 100.0                                                      # 캐시는 지났지만 회로가 열려 있다
        svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual(svc.calls["bus"], 1)
        # ws.bus.go.kr 자체 응답(headerCd 7)도 미승인으로 본다
        with self.assertRaises(Exception) as cm:
            parse_bus_items(200, "<ServiceResult><msgHeader><headerCd>7</headerCd><headerMsg>인증실패</headerMsg></msgHeader></ServiceResult>")
        self.assertEqual(cm.exception.reason, "not_approved")

    def test_empty_result(self):
        svc, _ = make(lambda r: httpx.Response(200, text=EMPTY_XML))
        out = svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual((out["fallback"], out["found"], out["arrivals"]), (False, False, []))
        self.assertEqual(svc.status()["adapters"]["bus"]["state"], "ok")

    def test_timeout_falls_back_and_opens_breaker(self):
        t = [0.0]

        def boom(r):
            raise httpx.ReadTimeout("slow", request=r)
        svc, _ = make(boom, clock=lambda: t[0])
        for k in range(3):
            t[0] = k * 30.0                                               # 실패 캐시(25초)를 넘겨 다시 부른다
            out = svc.bus_arrival("100900013", ars_id="24123")
            self.assertEqual((out["fallback"], out["fallback_reason"]), (True, "timeout"))
        self.assertEqual(svc.calls["bus"], 3)
        self.assertEqual(svc.status()["adapters"]["bus"]["state"], "fail")
        t[0] = 100.0
        out = svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual((out["fallback_reason"], svc.calls["bus"]), ("circuit_open", 3))

    def test_no_key_no_call(self):
        svc, rec = make(lambda r: httpx.Response(200, text=OK_XML), env={})
        out = svc.bus_arrival("100900013", ars_id="24123")
        self.assertEqual((out["fallback"], out["fallback_reason"]), (True, "no_key"))
        self.assertEqual(rec.urls, [])
        self.assertEqual(svc.status()["adapters"]["bus"]["state"], "no_key")

    def test_messages(self):
        self.assertEqual(bus_one({"arrmsg1": "곧 도착", "isLast1": "1"}, 1)["minutes"], 0)
        self.assertEqual(bus_one({"arrmsg1": "5분후[3번째 전]"}, 1)["minutes"], 5)
        self.assertIsNone(bus_one({"arrmsg1": "운행종료"}, 1))
        self.assertTrue(is_night_bus("N26") and is_night_bus("서울N62") and not is_night_bus("3216"))

    def test_odsay_ids_kept(self):
        sec = _section({"trafficType": 2, "sectionTime": 20, "distance": 5000, "startName": "잠실역", "endName": "집앞",
                        "stationCount": 9, "startArsID": "24-123", "startLocalStationID": "123000123",
                        "lane": [{"busNo": "N13", "type": 11, "busLocalBlID": "100900013", "busCityCode": 1000}]})
        self.assertEqual((sec["bus_route_id"], sec["ars_id"], sec["station_id"], sec["bus_city"]),
                         ("100900013", "24123", "123000123", "1000"))


class BusRouteTests(unittest.TestCase):
    def test_endpoint(self):
        from fastapi.testclient import TestClient
        from server.main import app
        svc, _ = make(lambda r: httpx.Response(200, text=OK_XML))
        old = app.state.external
        app.state.external = svc
        try:
            c = TestClient(app)
            j = c.get("/api/bus/arrival", params={"route": "100900013", "ars_id": "24123", "name": "N13"}).json()
            body = j.get("data", j)
            self.assertEqual([a["minutes"] for a in body["arrivals"]], [3, 12])
            self.assertEqual(c.get("/api/bus/arrival", params={"route": "100900013"}).status_code, 422)
            st = c.get("/api/external/status").json()
            self.assertIn("bus", st.get("data", st)["adapters"])
        finally:
            app.state.external = old


if __name__ == "__main__":
    unittest.main()
