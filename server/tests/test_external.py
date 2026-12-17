"""O9 외부 데이터 어댑터: 네트워크 없이 httpx.MockTransport 로 검사한다.

실행(app/ 에서): python -m unittest discover -s server/tests -t . -v
"""
from __future__ import annotations

import datetime as dt
import json
import unittest

import httpx

from server.ai import AiService
from server.external import (KST, ExternalError, ExternalService, _pcp_mm, kma_base_time, kopis_rows,
                             latlng_to_grid, nearest_place, night_momentum, normalize_station,
                             parse_dtguidance, parse_runtime)
from server.tests.helpers import Env

NOW = dt.datetime(2026, 12, 12, 20, 30, tzinfo=KST)
JAMSIL = {"lat": 37.5125, "lng": 127.095}
SECRETS = {"ANTHROPIC_API_KEY": "sk-ant-SECRET-A1", "KOPIS_API_KEY": "SECRET-KOPIS-B2",
           "DATA_GO_KR_KEY": "SECRET-PORTAL-C3", "SEOUL_SUBWAY_API_KEY": "SECRET-SUBWAY-D4",
           "SEOUL_API_KEY": "SECRET-CITY-E5"}


class Recorder:
    """httpx.MockTransport 핸들러. 경로별 응답 함수와 받은 요청 기록."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        for frag, fn in self.routes.items():
            if frag in str(request.url):
                return fn(request)
        return httpx.Response(404, text="no route")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def kma_json(items: list[dict], code: str = "00") -> dict:
    return {"response": {"header": {"resultCode": code, "resultMsg": "NORMAL_SERVICE"},
                         "body": {"dataType": "JSON", "items": {"item": items}, "pageNo": 1, "numOfRows": 400,
                                  "totalCount": len(items)}}}


def kma_items(start: dt.datetime, hours: int, rain_at: int | None = 2, tmp: float = -2.0, wsd: float = 5.0) -> list[dict]:
    out = []
    for h in range(hours):
        t = start + dt.timedelta(hours=h)
        d, tt = t.strftime("%Y%m%d"), t.strftime("%H00")
        vals = {"TMP": str(tmp), "WSD": str(wsd), "POP": "70" if h == rain_at else "10",
                "PTY": "1" if h == rain_at else "0", "PCP": "1.0mm" if h == rain_at else "강수없음", "SKY": "4"}
        for cat, v in vals.items():
            out.append({"baseDate": "20261212", "baseTime": "1700", "category": cat, "fcstDate": d, "fcstTime": tt,
                        "fcstValue": v, "nx": 62, "ny": 126})
    return out


KOPIS_LIST = """<?xml version="1.0" encoding="UTF-8"?>
<dbs>
  <db><mt20id>PF100001</mt20id><prfnm>연말 갈라 콘서트</prfnm><prfpdfrom>2026.12.10</prfpdfrom><prfpdto>2026.12.14</prfpdto>
      <fcltynm>올림픽공원 (KSPO DOME)</fcltynm><poster>http://example/p1.jpg</poster><area>서울특별시</area>
      <genrenm>대중음악</genrenm><openrun>N</openrun><prfstate>공연중</prfstate></db>
  <db><mt20id>PF100002</mt20id><prfnm>소극장 연극</prfnm><prfpdfrom>2026.12.01</prfpdfrom><prfpdto>2026.12.31</prfpdto>
      <fcltynm>송파 어느 소극장</fcltynm><poster></poster><area>서울특별시</area>
      <genrenm>연극</genrenm><openrun>N</openrun><prfstate>공연중</prfstate></db>
</dbs>"""
KOPIS_BOX = """<?xml version="1.0" encoding="UTF-8"?>
<boxofs><boxof><prfplcnm>올림픽공원</prfplcnm><seatcnt>15000</seatcnt><rnum>2</rnum><poster>x</poster>
<prfpd>2026.12.10~2026.12.14</prfpd><mt20id>PF100001</mt20id><prfnm>연말 갈라 콘서트</prfnm><cate>대중음악</cate>
<prfdtcnt>5</prfdtcnt><area>서울</area></boxof></boxofs>"""
PORTAL_NOT_REGISTERED = """<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>
<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg><returnReasonCode>30</returnReasonCode>
</cmmMsgHeader></OpenAPI_ServiceResponse>"""
SUBWAY_OK = {
    "errorMessage": {"status": 200, "code": "INFO-000", "message": "정상 처리되었습니다.", "total": 2},
    "realtimeArrivalList": [
        {"subwayId": "1002", "updnLine": "내선", "trainLineNm": "성수행 - 잠실방면", "statnNm": "잠실새내",
         "btrainSttus": "일반", "barvlDt": "350", "bstatnNm": "성수", "recptnDt": "2026-12-12 23:40:01",
         "arvlMsg2": "5분 50초 후", "arvlMsg3": "삼성", "arvlCd": "99", "lstcarAt": "0"},
        {"subwayId": "1002", "updnLine": "외선", "trainLineNm": "삼성행 - 종합운동장방면", "statnNm": "잠실새내",
         "btrainSttus": "일반", "barvlDt": "0", "bstatnNm": "삼성", "recptnDt": "2026-12-12 23:40:01",
         "arvlMsg2": "전역 진입", "arvlMsg3": "잠실", "arvlCd": "4", "lstcarAt": "1"},
    ]}
TRANSIT = {"subway": [{"name": "잠실새내", "lines": ["2"], "area": "jamsil", "last_train": "00:56",
                       "last_train_weekend": "23:56", "last_trains": [{"to": "성수", "time": "00:48"}]}]}


class PureHelperTests(unittest.TestCase):
    def test_grid_matches_kma(self):
        self.assertEqual(latlng_to_grid(37.5665, 126.9780), (60, 127))  # 서울시청
        self.assertEqual(latlng_to_grid(JAMSIL["lat"], JAMSIL["lng"]), (62, 126))  # 송파구

    def test_base_time(self):
        self.assertEqual(kma_base_time(dt.datetime(2026, 11, 24, 1, 0, tzinfo=KST)), ("20261123", "2300"))
        self.assertEqual(kma_base_time(dt.datetime(2026, 11, 24, 20, 9, tzinfo=KST)), ("20261124", "1700"))
        self.assertEqual(kma_base_time(dt.datetime(2026, 11, 24, 20, 11, tzinfo=KST)), ("20261124", "2000"))

    def test_pcp(self):
        self.assertEqual([_pcp_mm(v) for v in ("강수없음", "1mm 미만", "1.0mm", "30.0~50.0mm", "50.0mm 이상")],
                         [0.0, 0.5, 1.0, 30.0, 50.0])

    def test_station_normalize(self):
        self.assertEqual(normalize_station("잠실새내역"), "잠실새내")
        self.assertEqual(normalize_station(" 홍대입구 "), "홍대입구")
        with self.assertRaises(Exception):
            normalize_station("../etc")


def ncst_json(t1h="1.9", pty="0", wsd="3.9", rn1="0") -> dict:
    items = [{"baseDate": "20261212", "baseTime": "1900", "category": c, "nx": 62, "ny": 126, "obsrValue": v}
             for c, v in (("PTY", pty), ("REH", "60"), ("RN1", rn1), ("T1H", t1h), ("UUU", "1"), ("VEC", "200"),
                          ("VVV", "1"), ("WSD", wsd))]
    return kma_json(items)


class WeatherTests(unittest.TestCase):
    def make(self, handler, env=None, ncst=None, **kw):
        ncst = ncst or (lambda r: httpx.Response(200, json=ncst_json()))
        rec = Recorder({"getVilageFcst": handler, "getUltraSrtNcst": ncst})
        return ExternalService(transport=rec.transport(), env=env or {"DATA_GO_KR_KEY": "raw+key=="}, **kw), rec

    def test_parse_flags_and_cache(self):
        items = kma_items(NOW.replace(minute=0), 8, rain_at=2, tmp=-2.0, wsd=5.0)
        svc, rec = self.make(lambda r: httpx.Response(200, json=kma_json(items)))
        w = svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertFalse(w["fallback"])
        self.assertEqual(w["grid"], {"nx": 62, "ny": 126})
        self.assertEqual(w["base"], {"date": "20261212", "time": "2000"})
        self.assertTrue(w["flags"]["rain"])
        self.assertTrue(w["flags"]["cold"])
        self.assertFalse(w["flags"]["snow"])
        self.assertTrue(w["indoor_recommended"])
        self.assertIn("running", w["suggest"]["avoid_modes"])
        self.assertLess(w["hours"][0]["feels"], -2.0)  # 체감온도
        self.assertEqual((w["now"]["tmp"], w["now"]["pty"], w["now"]["wsd"], w["now"]["observed"]), (1.9, 0, 3.9, True))
        self.assertNotIn("partial", w)
        svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertEqual(svc.calls["kma"], 2)  # 실황 1 + 예보 1, 두 번째는 10분 캐시
        ncst_url = next(str(r.url) for r in rec.requests if "getUltraSrtNcst" in str(r.url))
        self.assertIn("base_time=1900", ncst_url)  # 20:30 → 19:00 관측(40분 뒤 공개)
        url = next(str(r.url) for r in rec.requests if "getVilageFcst" in str(r.url))
        self.assertIn("serviceKey=raw%2Bkey%3D%3D", url)  # 디코딩 키는 서버가 인코딩
        self.assertIn("nx=62", url)
        self.assertIn("dataType=JSON", url)

    def test_encoded_key_not_double_encoded(self):
        svc, rec = self.make(lambda r: httpx.Response(200, json=kma_json([])), env={"DATA_GO_KR_KEY": "abc%2Bdef%3D%3D"})
        svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertIn("serviceKey=abc%2Bdef%3D%3D", str(rec.requests[0].url))
        self.assertNotIn("%252B", str(rec.requests[0].url))

    def test_hex_key_passed_as_is(self):
        svc, rec = self.make(lambda r: httpx.Response(200, json=kma_json([])), env={"DATA_GO_KR_KEY": "0123abcdef9876"})
        svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertIn("serviceKey=0123abcdef9876&", str(rec.requests[0].url))

    def test_nowcast_only_is_partial(self):
        svc, _ = self.make(lambda r: httpx.Response(500, text="err"), ncst=lambda r: httpx.Response(
            200, json=ncst_json(t1h="-11", pty="7", wsd="6")))
        w = svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertFalse(w["fallback"])
        self.assertIn("단기예보 실패", w["partial"])
        self.assertTrue(w["flags"]["snow"])          # PTY 7 눈날림(초단기실황 코드)
        self.assertTrue(w["flags"]["severe_cold"])   # 체감 −10℃ 이하
        self.assertTrue(w["indoor_recommended"])

    def test_key_not_registered_is_clear_fallback(self):
        for status in (200, 401, 500):
            with self.subTest(status=status):
                bad = lambda r, s=status: httpx.Response(s, text=PORTAL_NOT_REGISTERED)  # noqa: E731
                svc, _ = self.make(bad, ncst=bad)
                w = svc.weather("jamsil", JAMSIL, now=NOW)
                self.assertTrue(w["fallback"])
                self.assertEqual(w["fallback_reason"], "key_not_registered")
                self.assertIn("활성화", w["fallback_message"])
                self.assertIsNone(w["flags"]["rain"])  # 추정하지 않는다
                last = svc.status()["last_calls"]["kma"]  # 상태 화면에 이유가 보인다
                self.assertEqual((last["ok"], last["reason"]), (False, "key_not_registered"))

    def test_result_code_error(self):
        err = lambda r: httpx.Response(200, json=kma_json([], code="03"))  # noqa: E731
        svc, _ = self.make(err, ncst=err)
        self.assertEqual(svc.weather("jamsil", JAMSIL, now=NOW)["fallback_reason"], "api_error")

    def test_timeout_and_failure_cache(self):
        def boom(r):
            raise httpx.ConnectTimeout("slow", request=r)
        t = [0.0]
        svc, _ = self.make(boom, ncst=boom, clock=lambda: t[0])
        w = svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertEqual((w["fallback"], w["fallback_reason"]), (True, "timeout"))
        svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertEqual(svc.calls["kma"], 2)  # 실패도 잠깐 캐시(실황·예보 각 1회)
        t[0] = 61.0
        svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertEqual(svc.calls["kma"], 4)

    def test_no_key(self):
        svc = ExternalService(env={})
        w = svc.weather("jamsil", JAMSIL, now=NOW)
        self.assertEqual((w["fallback"], w["fallback_reason"]), (True, "no_key"))
        self.assertEqual(svc.calls, {})


KOPIS_DETAIL = {
    "PF100001": """<?xml version="1.0" encoding="UTF-8"?>
<dbs><db><mt20id>PF100001</mt20id><prfnm>연말 갈라 콘서트</prfnm><prfpdfrom>2026.12.10</prfpdfrom>
<prfpdto>2026.12.14</prfpdto><fcltynm>올림픽공원 (KSPO DOME)</fcltynm><prfcast>가수 A</prfcast>
<prfruntime>2시간 30분</prfruntime><prfage>만 7세 이상</prfage><pcseguidance>R석 150,000원</pcseguidance>
<poster>http://example/p1.jpg</poster><genrenm>대중음악</genrenm><prfstate>공연중</prfstate><mt10id>FC000001</mt10id>
<dtguidance>화요일 ~ 금요일(20:00), 토요일(15:00,19:00), 일요일(14:00), HOL(15:00)</dtguidance></db></dbs>""",
    "PF100002": """<?xml version="1.0" encoding="UTF-8"?>
<dbs><db><mt20id>PF100002</mt20id><prfnm>소극장 연극</prfnm><prfruntime></prfruntime><dtguidance></dtguidance>
<genrenm>연극</genrenm></db></dbs>""",
}
KOPIS_FACILITY = """<?xml version="1.0" encoding="UTF-8"?>
<dbs><db><fcltynm>올림픽공원</fcltynm><mt10id>FC000001</mt10id><mt13cnt>2</mt13cnt><seatscale>32000</seatscale>
<adres>서울특별시 송파구 올림픽로 424</adres><la>37.5194</la><lo>127.1235</lo>
<mt13s><mt13><prfplcnm>KSPO DOME</prfplcnm><mt13id>FC000001-01</mt13id><seatscale>15000</seatscale></mt13>
<mt13><prfplcnm>핸드볼경기장</prfplcnm><mt13id>FC000001-02</mt13id><seatscale>5000</seatscale></mt13></mt13s>
</db></dbs>"""
PLACES = [{"code": "POI127", "name": "올림픽공원", "area": "jamsil", "lat": 37.519408, "lng": 127.122411},
          {"code": "POI109", "name": "잠실종합운동장", "area": "jamsil", "lat": 37.514522, "lng": 127.073648}]


def kopis_error(code: str, msg: str) -> str:
    return (f"<dbs><db><returncode>{code}</returncode><errmsg>{msg}</errmsg>"
            "<responsetime>2026-12-12</responsetime></db></dbs>")


class KopisHandler:
    """경로별 KOPIS 응답: 목록(pblprfr) · 상세(pblprfr/{id}) · 시설(prfplc/{id}) · 예매상황판(boxoffice)."""

    def __init__(self, list_xml=KOPIS_LIST, pages=None):
        self.list_xml, self.pages, self.requests = list_xml, pages, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/pblprfr"):
            if self.pages is not None:
                return httpx.Response(200, text=self.pages[int(request.url.params["cpage"]) - 1])
            return httpx.Response(200, text=self.list_xml)
        if "/pblprfr/" in path:
            return httpx.Response(200, text=KOPIS_DETAIL.get(path.rsplit("/", 1)[1], kopis_error("04", "NODATA")))
        if "/prfplc/" in path:
            return httpx.Response(200, text=KOPIS_FACILITY)
        if path.endswith("/boxoffice"):
            return httpx.Response(200, text=KOPIS_BOX)
        return httpx.Response(404, text="no route")

    def paths(self, frag):
        return [r for r in self.requests if frag in r.url.path]


class KopisHelperTests(unittest.TestCase):
    def test_dtguidance(self):
        self.assertEqual(parse_dtguidance("화요일 ~ 금요일(20:00), 토요일(15:00,19:00), 일요일(14:00), HOL(15:00)"),
                         {1: ["20:00"], 2: ["20:00"], 3: ["20:00"], 4: ["20:00"], 5: ["15:00", "19:00"], 6: ["14:00"]})
        self.assertEqual(parse_dtguidance("월요일 ~ 일요일(19:30)"), {d: ["19:30"] for d in range(7)})
        self.assertEqual(parse_dtguidance("금요일 ~ 월요일(20:00)"),
                         {0: ["20:00"], 4: ["20:00"], 5: ["20:00"], 6: ["20:00"]})
        self.assertEqual(parse_dtguidance(""), {})
        self.assertEqual(parse_dtguidance("HOL(15:00)"), {})

    def test_runtime(self):
        self.assertEqual([parse_runtime(x) for x in ("2시간 30분", "150분", "약 2시간", "", "0분")],
                         [150, 150, 120, None, None])

    def test_result_codes(self):
        self.assertEqual(kopis_rows(kopis_error("04", "NODATA"), "db"), [])
        self.assertEqual(kopis_rows("<dbs></dbs>", "db"), [])
        for code, reason in (("02", "key_not_registered"), ("01", "bad_request"), ("05", "bad_request"),
                             ("06", "bad_request"), ("03", "api_error"), ("99", "api_error")):
            with self.subTest(code=code):
                with self.assertRaises(ExternalError) as cm:
                    kopis_rows(kopis_error(code, f"message {code}"), "db")
                self.assertEqual(cm.exception.reason, reason)
                self.assertIn(code, cm.exception.detail)
        with self.assertRaises(ExternalError) as cm:
            kopis_rows("SERVICE KEY IS NOT REGISTERED ERROR.", "db")  # XML 이 아닌 평문 오류
        self.assertEqual(cm.exception.reason, "key_not_registered")

    def test_nearest_place(self):
        self.assertEqual(nearest_place((37.5194, 127.1235), PLACES)[0], "POI127")
        self.assertEqual(nearest_place((37.5300, 127.1500), PLACES), (None, None))  # 600m 밖


class KopisTests(unittest.TestCase):
    def make(self, handler=None, clock=None):
        handler = handler or KopisHandler()
        kw = {"clock": clock} if clock else {}
        return ExternalService(transport=httpx.MockTransport(handler), env={"KOPIS_API_KEY": "k", "KOPIS_LIVE": "1"}, **kw), handler

    def test_events_with_showtimes(self):
        svc, h = self.make()
        sample = [{"id": "ev-001", "area": "jamsil", "source": "sample", "start": "2026-12-05T18:00:00+09:00"},
                  {"id": "ev-101", "area": "mapo"}]
        out = svc.events("jamsil", sample, now=NOW, places=PLACES)
        self.assertFalse(out["fallback"])
        shows = out["kopis_events"]
        # 토 20:30 기준: 토 15:00 은 끝났고 토 19:00(진행 중)·일 14:00 만, 월요일은 회차 없음
        self.assertEqual([e["start"] for e in shows], ["2026-12-12T19:00:00+09:00", "2026-12-13T14:00:00+09:00"])
        e = shows[0]
        self.assertEqual(e["end"], "2026-12-12T21:30:00+09:00")  # 2시간 30분
        self.assertEqual((e["venue_code"], e["venue_match"]["method"]), ("POI127", "coords"))
        self.assertLess(e["venue_match"]["distance_m"], 600)
        self.assertEqual((e["seat_scale"], e["fill_rate_assumed"], e["expected_attendance"]), (15000, 0.95, 14250))
        self.assertEqual((e["source"], e["times_known"], e["kind"], e["boxoffice_rank"]), ("kopis", True, "concert", 2))
        for k in ("id", "title", "kind", "venue_code", "venue_name", "area", "start", "end", "expected_attendance"):
            self.assertIn(k, e)  # events.json 과 같은 필드
        self.assertEqual(svc.kopis_events[e["id"]]["title"], "연말 갈라 콘서트")
        self.assertEqual([x["id"] for x in out["events"]][0], "ev-001")  # 샘플 + KOPIS 를 시각순으로 합침
        self.assertEqual(len(out["events"]), 3)
        perf = {p["kopis_id"]: p for p in out["kopis"]}
        self.assertTrue(perf["PF100001"]["times_known"])
        self.assertFalse(perf["PF100002"]["times_known"])  # 회차 안내가 없는 공연
        self.assertIn("가정", out["assumptions"][0])
        lst = h.paths("/pblprfr")[0].url.params
        self.assertEqual((lst["signgucode"], lst["signgucodesub"], lst["stdate"], lst["eddate"], lst["rows"],
                          lst["cpage"]), ("11", "1171", "20261212", "20261225", "100", "1"))

    def test_detail_cache_24h(self):
        t = [0.0]
        svc, h = self.make(clock=lambda: t[0])
        svc.events("jamsil", [], now=NOW, places=PLACES)
        n_detail = len(h.paths("/pblprfr/"))
        self.assertEqual(n_detail, 2)
        self.assertEqual(len(h.paths("/prfplc/")), 1)
        t[0] = 700.0  # 목록 캐시(10분)는 끝났고 상세(24시간)는 남아 있다
        svc.events("jamsil", [], now=NOW, places=PLACES)
        self.assertEqual(len([r for r in h.requests if r.url.path.endswith("/pblprfr")]), 2)
        self.assertEqual(len(h.paths("/pblprfr/")), n_detail)
        self.assertEqual(len(h.paths("/prfplc/")), 1)

    def test_window_clamped_and_paginated(self):
        rows = "".join(f"<db><mt20id>PF2{i:05d}</mt20id><prfnm>공연 {i}</prfnm><fcltynm>어딘가</fcltynm></db>"
                       for i in range(100))
        h = KopisHandler(pages=[f"<dbs>{rows}</dbs>", "<dbs><db><mt20id>PF300000</mt20id><prfnm>끝</prfnm></db></dbs>"])
        svc, _ = self.make(h)
        svc.kopis_detail_limit = 0
        out = svc.events("jamsil", [], now=NOW, days=60, places=PLACES)
        lists = [r for r in h.requests if r.url.path.endswith("/pblprfr")]
        self.assertEqual([r.url.params["cpage"] for r in lists], ["1", "2"])  # 100건이면 다음 쪽
        self.assertEqual(lists[0].url.params["eddate"], "20270111")  # 31일 이하(12-12 ~ 01-11)
        self.assertEqual(out["kopis_count"], 101)

    def test_list_result_codes(self):
        cases = [("04", False, None), ("02", True, "key_not_registered"), ("05", True, "bad_request"),
                 ("06", True, "bad_request"), ("01", True, "bad_request")]
        for code, fb, reason in cases:
            with self.subTest(code=code):
                svc, _ = self.make(KopisHandler(list_xml=kopis_error(code, "msg")))
                out = svc.events("jamsil", [{"id": "ev-001", "area": "jamsil"}], now=NOW, places=PLACES)
                self.assertEqual(out["fallback"], fb)
                self.assertEqual(out.get("fallback_reason"), reason)
                self.assertEqual([e["id"] for e in out["events"]], ["ev-001"])
                if code == "02":
                    self.assertEqual(svc.status()["last_calls"]["kopis"]["reason"], "key_not_registered")

    def test_no_key_returns_samples(self):
        out = ExternalService(env={}).events("jamsil", [{"id": "ev-001", "area": "jamsil"}], now=NOW)
        self.assertTrue(out["fallback"])
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(out["kopis"], [])

    def test_bad_xml(self):
        out = self.make(KopisHandler(list_xml="not xml"))[0].events("jamsil", [], now=NOW)
        self.assertEqual(out["fallback_reason"], "bad_format")

    def test_status_notes_unconfirmed_fields(self):
        notes = " ".join(ExternalService(env={}).status()["adapters"]["kopis"]["notes"])
        self.assertIn("dtguidance", notes)
        self.assertIn("seatscale", notes)


class CrowdTests(unittest.TestCase):
    def test_parse(self):
        verified = {"baseYmd": "20261213", "areaCd": "11", "areaNm": "서울특별시", "signguCd": "11710",
                    "signguNm": "송파구", "tAtsNm": "가락농수산물종합도매시장", "cnctrRate": "77.36"}  # 실제 응답 행 형식
        items = [verified,
                 {"baseYmd": "20261213", "areaCd": "11", "signguCd": "11710", "tAtsNm": "롯데월드", "cnctrRate": "71.5"},
                 {"baseYmd": "20261214", "areaCd": "11", "signguCd": "11710", "tAtsNm": "롯데월드", "cnctrRate": "40.1"},
                 {"baseYmd": "20270301", "areaCd": "11", "signguCd": "11710", "tAtsNm": "먼 미래", "cnctrRate": "5"}]
        body = {"response": {"header": {"resultCode": "0000", "resultMsg": "OK"}, "body": {"items": {"item": items}}}}
        rec = Recorder({"tatsCnctrRatedList": lambda r: httpx.Response(200, json=body)})
        out = ExternalService(transport=rec.transport(), env={"DATA_GO_KR_KEY": "k"}).crowd("jamsil", now=NOW)
        self.assertFalse(out["fallback"])
        names = [s["name"] for s in out["spots"]]
        self.assertEqual(names, ["롯데월드", "가락농수산물종합도매시장"])  # 지역 대표 관광지 먼저, 범위 밖 날짜 제외
        self.assertEqual(out["spots"][0]["peak"], {"date": "2026-12-13", "rate": 71.5})
        self.assertEqual(out["spots"][1]["peak"], {"date": "2026-12-13", "rate": 77.36})
        params = rec.requests[0].url.params
        self.assertEqual((params["signguCd"], params["areaCd"], params["MobileOS"], params["MobileApp"], params["_type"]),
                         ("11710", "11", "ETC", "nchalo", "json"))


class SubwayTests(unittest.TestCase):
    def make(self, handler, clock=None):
        rec = Recorder({"realtimeStationArrival": handler})
        kw = {"clock": clock} if clock else {}
        return ExternalService(transport=rec.transport(), env={"SEOUL_SUBWAY_API_KEY": "SUBKEY"}, **kw), rec

    def test_compact_rows_and_30s_cache(self):
        t = [0.0]
        svc, rec = self.make(lambda r: httpx.Response(200, json=SUBWAY_OK), clock=lambda: t[0])
        out = svc.subway("잠실새내역", TRANSIT)
        self.assertFalse(out["fallback"])
        self.assertEqual(out["station"], "잠실새내")
        a, b = out["trains"]
        self.assertEqual((a["line"], a["direction"], a["message"], a["seconds"], a["is_last_train"]),
                         ("2호선", "성수행 - 잠실방면", "5분 50초 후", 350, False))
        self.assertEqual((b["seconds"], b["is_last_train"], b["received_at"]), (None, True, "2026-12-12 23:40:01"))
        self.assertTrue(out["last_train_now"])
        self.assertEqual(out["timetable"]["last_train"], "00:56")
        self.assertIn("/realtimeStationArrival/0/10/%EC%9E%A0%EC%8B%A4%EC%83%88%EB%82%B4", str(rec.requests[0].url))
        svc.subway("잠실새내", TRANSIT)
        self.assertEqual(svc.calls["subway"], 1)
        t[0] = 31.0
        svc.subway("잠실새내", TRANSIT)
        self.assertEqual(svc.calls["subway"], 2)

    def test_no_data_code_is_empty_not_fallback(self):
        svc, _ = self.make(lambda r: httpx.Response(200, json={"status": 500, "code": "INFO-200",
                                                                "message": "해당하는 데이터가 없습니다."}))
        out = svc.subway("잠실새내", TRANSIT)
        self.assertEqual((out["fallback"], out["trains"]), (False, []))

    def test_error_falls_back_to_timetable(self):
        svc, _ = self.make(lambda r: httpx.Response(200, json={"errorMessage": {"code": "ERROR-337", "message": "x"}}))
        out = svc.subway("잠실새내", TRANSIT)
        self.assertEqual((out["fallback"], out["source"], out["fallback_reason"]), (True, "transit.json", "api_error"))
        self.assertEqual(out["timetable"]["last_trains"][0]["to"], "성수")

    def test_no_key(self):
        out = ExternalService(env={}).subway("잠실새내", TRANSIT)
        self.assertEqual((out["fallback"], out["fallback_reason"]), (True, "no_key"))


def _alley(code, typ, cur, prev, sales=5e8, area="jamsil", name=None):
    return {"code": code, "name": name or code, "type": typ, "area": area, "quarter": "20262",
            "night_sales_share": cur, "night_sales_share_prev_year": prev,
            "sales_total": sales, "sales_total_prev_year": sales}


class NightMomentumTests(unittest.TestCase):
    def test_next_hot_rule(self):
        ref = [_alley(f"r{i}", "골목상권", 0.05 + i * 0.01, 0.05 + i * 0.01) for i in range(20)]  # 변화 0
        hot = _alley("hot", "골목상권", 0.08, 0.05)          # +3%p, 비중은 기준 중앙값 아래
        busy = _alley("busy", "골목상권", 0.40, 0.36)        # +4%p 지만 이미 야간 비중이 높음
        tiny = _alley("tiny", "골목상권", 0.30, 0.01, sales=2e7)  # 매출이 작아 흔들림
        down = _alley("down", "골목상권", 0.05, 0.09)
        other = _alley("other", "골목상권", 0.08, 0.05, area="mapo")
        out = night_momentum("jamsil", [hot, busy, tiny, down, other], ref + [hot, busy, tiny, down])
        self.assertEqual(out["source"], "OA-15572 전년 동분기 대비")
        self.assertNotIn("fallback", out)
        self.assertEqual((out["quarter"], out["compare_quarter"]), ("20262", "20252"))
        rows = {r["code"]: r for r in out["alleys"]}
        self.assertNotIn("other", rows)  # 지역 필터
        self.assertEqual([r["code"] for r in out["alleys"]], ["tiny", "busy", "hot", "down"])  # 모멘텀 순
        self.assertTrue(rows["hot"]["next_hot"])
        self.assertFalse(rows["busy"]["next_hot"])
        self.assertFalse(rows["tiny"]["next_hot"])
        self.assertTrue(rows["tiny"]["low_volume"])
        self.assertEqual(rows["hot"]["momentum_pp"], 3.0)
        self.assertLess(rows["hot"]["type_percentile"], 0.5)
        self.assertIn("다음에 뜰 골목", rows["hot"]["why"])
        self.assertEqual(out["next_hot"], ["hot"])
        for k in ("code", "name", "area", "night_share", "prev_year", "momentum_pp", "type_percentile", "next_hot", "why"):
            self.assertIn(k, rows["hot"])

    def test_missing_prev_year(self):
        out = night_momentum("jamsil", [_alley("a", "발달상권", 0.1, None)])
        self.assertIsNone(out["alleys"][0]["momentum_pp"])
        self.assertFalse(out["alleys"][0]["next_hot"])


class StatusTests(unittest.TestCase):
    def test_status_never_leaks_values(self):
        svc = ExternalService(env=SECRETS)
        s = json.dumps(svc.status(), ensure_ascii=False)
        for v in SECRETS.values():
            self.assertNotIn(v, s)
        self.assertTrue(all(svc.status()["keys"].values()))
        self.assertNotIn("NAVER", s)
        empty = ExternalService(env={}).status()
        self.assertFalse(any(empty["keys"].values()))


class ExternalEndpointTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_status_endpoint_no_secrets(self):
        self.env.app.state.external = ExternalService(env=SECRETS)
        self.env.app.state.ai = AiService(env=SECRETS)
        r = self.c.get("/api/external/status")
        self.assertEqual(r.status_code, 200)
        for v in SECRETS.values():
            self.assertNotIn(v, r.text)
        body = r.json()
        self.assertTrue(body["keys"]["SEOUL_SUBWAY_API_KEY"])
        self.assertTrue(body["ai"]["enabled"])
        self.assertEqual(r.headers["cache-control"], "no-store")

    def test_weather_events_crowd_subway_fallbacks(self):
        self.env.app.state.external = ExternalService(env={})
        for path in ("/api/external/weather?area=jamsil", "/api/external/events?area=mapo",
                     "/api/external/crowd?area=yeouido", "/api/external/subway?station=잠실새내"):
            with self.subTest(path=path):
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertTrue(r.json()["fallback"])
        self.assertEqual([e["id"] for e in self.c.get("/api/external/events?area=mapo").json()["events"]], ["ev-101"])

    def test_validation(self):
        self.assertEqual(self.c.get("/api/external/weather?area=busan").status_code, 422)
        self.assertEqual(self.c.get("/api/external/subway?station=../x").status_code, 422)
        self.assertEqual(self.c.get("/api/external/subway").status_code, 422)

    def test_buzz_endpoint_uses_stored_data(self):
        store = self.env.app.state.nchalo.store
        store._cache["alleys"] = [_alley("a1", "골목상권", 0.08, 0.05), _alley("a2", "골목상권", 0.05, 0.06)]
        store._cache["alley_features_all"] = [_alley(f"r{i}", "골목상권", 0.05 + i * 0.01, 0.05 + i * 0.01)
                                              for i in range(20)]
        r = self.c.get("/api/external/buzz?area=jamsil")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual([x["code"] for x in body["alleys"]], ["a1", "a2"])
        self.assertTrue(body["alleys"][0]["next_hot"])
        self.assertNotIn("fallback", body)

    def test_openapi_lists_external_paths(self):
        paths = set(self.c.get("/openapi.json").json()["paths"])
        for p in ("/api/external/status", "/api/external/weather", "/api/external/events", "/api/external/crowd",
                  "/api/external/subway", "/api/external/buzz"):
            self.assertIn(p, paths)


if __name__ == "__main__":
    unittest.main()
