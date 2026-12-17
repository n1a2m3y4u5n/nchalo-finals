"""서울시 문화행사(culturalEventInfo) 어댑터: 가짜 `_http_get` 으로 검사한다(네트워크·실제 키 없음). 이슈 #262."""
from __future__ import annotations

import datetime as dt
import json
import logging
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from server import culture
from server.culture import EVENING_FROM, estimate_end, merge_rank, row_events, show_starts
from server.external import KST, ExternalService

KEY = "SECRET-SEOUL-KEY-9Z"
NOW = dt.datetime(2026, 12, 17, 18, 0, tzinfo=KST)   # 목요일
THU, FRI, SAT, SUN, MON = (dt.date(2026, 12, d) for d in (17, 18, 19, 20, 21))


def row(genre="콘서트", place="롯데콘서트홀", gu="송파구", pro="19:30", title="신년음악회"):
    return {"CODENAME": genre, "GUNAME": gu, "PLACE": place, "TITLE": title, "PRO_TIME": pro, "IS_FREE": "유료",
            "STRTDATE": "2026-12-10 00:00:00.0", "END_DATE": "2026-12-31 00:00:00.0", "LAT": "37.5137", "LOT": "127.1044"}


class Fake:
    """`_http_get` 대체: 장르(URL 경로)별 행을 돌려주고, error 나 fail 장르면 예외를 던진다."""
    def __init__(self, by_genre=None, error=None, fail=()):
        self.by_genre, self.error, self.fail, self.urls = by_genre or {}, error, fail, []

    def __call__(self, url, timeout=5.0):
        self.urls.append(url)
        genre = urllib.parse.unquote(url.split("culturalEventInfo/")[1].split("/")[2])
        if self.error or genre in self.fail:
            raise self.error or TimeoutError()
        rows = self.by_genre.get(genre, [])
        return {"culturalEventInfo": {"list_total_count": len(rows), "RESULT": {"CODE": "INFO-000"}, "row": rows}}


class ProTimeTests(unittest.TestCase):
    def test_parsing_cases(self):
        wk, rng, fri = "평일 14:00 / 토요일 11:00,14:00,16:30 / 일요일 11:00, 14:00", "화~금 20:00 토 15:00,19:00 일 15:00", "금요일 19:30, 토·일요일 15:00"
        for text, day, shows, evening in [
            (wk, THU, ["14:00"], []), (wk, SAT, ["11:00", "14:00", "16:30"], []),                         # 평일 / 토요일 목록
            ("평일 20:00, 주말 15:00 18:00", SUN, ["15:00", "18:00"], ["18:00"]),                          # 주말
            (fri, FRI, ["19:30"], ["19:30"]), (fri, SUN, ["15:00"], []),                                   # 요일 목록(토·일)
            (rng, THU, ["20:00"], ["20:00"]), (rng, SAT, ["15:00", "19:00"], ["19:00"]), (rng, MON, [], []),   # 화~금 범위
            ("(목) 19:30", THU, ["19:30"], ["19:30"]), ("(목) 19:30", SAT, [], []),
            ("19:30", SAT, ["19:30"], ["19:30"]), ("14:00 / 19:00", THU, ["14:00", "19:00"], ["19:00"]),   # 시각만 있으면 매일
            ("20:00~22:00", THU, ["20:00"], ["20:00"]), ("2026.12.18 19:00", THU, [], []),                  # 범위의 뒤쪽은 종료 / 날짜
            ("17일(목) 15:00, 19:30 / 18일(금) 15:00", THU, ["15:00", "19:30"], ["19:30"]),                  # 날짜 목록
        ]:
            self.assertEqual((show_starts(text, day), show_starts(text, day, EVENING_FROM)), (shows, evening), (text, day))

    def test_unparseable_is_dropped_not_guessed(self):
        for text in ("홈페이지 참고", "", None, "7시", "오후 7시", "평일 19:30 / 월요일 공연없음", "화~일 19:30 월요일 휴관"):  # '7시' 같은 표기는 추측하지 않음
            self.assertIsNone(show_starts(text, THU), text)
            self.assertEqual(row_events(row(pro=text), THU, "jamsil", []), [])


class EstimateMergeTests(unittest.TestCase):
    def test_end_estimate_by_genre(self):
        start = dt.datetime(2026, 12, 17, 19, 0, tzinfo=KST)
        got = {g: (estimate_end(start, g) - start).seconds // 60 for g in ("콘서트", "뮤지컬/오페라", "연극", "클래식", "국악", "무용", "독주/독창회")}
        self.assertEqual(got, {"콘서트": 120, "뮤지컬/오페라": 160, "연극": 110, "클래식": 110, "국악": 100, "무용": 90, "독주/독창회": 120})
        e = row_events(row(genre="뮤지컬/오페라", pro="14:00 / 19:00"), THU, "jamsil", [])    # 14:00 은 저녁이 아님
        self.assertEqual([(x["start"], x["end"]) for x in e], [("2026-12-17T19:00:00+09:00", "2026-12-17T21:40:00+09:00")])
        self.assertTrue(e[0]["end_estimated"] and e[0]["live"] and e[0]["times_known"])
        self.assertEqual((e[0]["source"], e[0]["venue_code"], e[0]["seat_scale"], e[0]["expected_attendance"]), ("seoul-culture", "POI120", 2036, 1527))

    def test_merge_dedupes_keeps_curated_and_ranks_big_venue_first(self):
        kspo = {"id": "ev-001", "title": "[샘플] K-POP 콘서트", "venue_code": "POI127", "venue_name": "올림픽공원", "hall": "KSPO DOME(올림픽공원)",
                "area": "jamsil", "start": "2026-12-17T19:00:00+09:00", "end": "2026-12-17T21:30:00+09:00", "expected_attendance": 15000}
        mk = lambda **kw: row_events(row(**kw), THU, "jamsil", [])[0]  # noqa: E731
        dup, small, hall = mk(place="올림픽공원 KSPO DOME", pro="19:00"), mk(place="어떤 소극장", pro="19:00"), mk(pro="19:30")
        merged, dropped = merge_rank([kspo], [small, hall, dup])
        self.assertEqual((dropped, [e["id"] for e in merged]), (1, ["ev-001", hall["id"], small["id"]]))
        self.assertEqual(len(merge_rank([], [mk(pro="19:00"), mk(pro="21:00")])[0]), 2)          # 같은 장소, 다른 시각은 둘 다


class ServiceTests(unittest.TestCase):
    def setUp(self):
        culture._cache.clear()
        self.sample = [{"id": "ev-001", "area": "jamsil", "source": "sample", "start": "2026-12-05T18:00:00+09:00"}]

    def run_events(self, fake, env=None):
        s = ExternalService(env={"SEOUL_API_KEY": KEY} if env is None else env)
        with mock.patch.object(culture, "_http_get", fake):
            return s.events("jamsil", self.sample, now=NOW), s

    def test_live_events_cache_and_kopis_off(self):
        fake = Fake({"콘서트": [row()], "연극": [row("연극", "잠실 어딘가", pro="20:00", title="연극"), row("연극", gu="강남구")]})
        out, s = self.run_events(fake, {"SEOUL_API_KEY": KEY, "KOPIS_API_KEY": "k"})           # KOPIS 키가 있어도 KOPIS_LIVE 없으면 꺼짐
        self.assertEqual((out["fallback"], out["kopis"], [e["title"] for e in out["culture_events"]]), (False, [], ["신년음악회", "연극"]))
        self.assertEqual((out["events"][0]["id"], out["culture"]["running_rows"]), ("ev-001", 3))   # 기존 행사는 남는다(강남구 공연은 이 지역이 아님)
        n = len(fake.urls)
        self.assertEqual(n, len(culture.GENRES))
        self.assertTrue(all("/%20/%20" in u for u in fake.urls))                               # 빈 선택 인자는 %20
        with mock.patch.object(culture, "_http_get", fake):
            s.events("jamsil", [], now=NOW)
            self.assertEqual(len(fake.urls), n)                                                # 6시간 캐시
            with mock.patch.object(culture, "_clock", lambda: 1e9):                            # 6시간이 지난 뒤
                s.events("jamsil", [], now=NOW)
        self.assertEqual((len(fake.urls), s.kopis_live(), ExternalService(env={"KOPIS_API_KEY": "k", "KOPIS_LIVE": "1"}).kopis_live()), (2 * n, False, True))

    def test_fallback_on_no_key_or_failure(self):
        out, _ = self.run_events(Fake({"콘서트": [row()]}), {})
        self.assertEqual((out["fallback"], out["fallback_reason"], out["events"]), (True, "no_key", self.sample))
        for err, reason in ((TimeoutError(), "timeout"), (urllib.error.HTTPError("u", 500, "x", {}, None), "http_500"),
                            (ValueError("x"), "bad_format"), (urllib.error.URLError("down"), "network")):
            culture._cache.clear()
            out, _ = self.run_events(Fake(error=err))
            self.assertEqual((out["fallback"], out["fallback_reason"], out["events"]), (True, reason, self.sample))
        fake = Fake(error=TimeoutError())
        self.run_events(fake)
        n = len(fake.urls)
        self.run_events(fake)
        self.assertEqual(len(fake.urls), n)                                                    # 실패는 60초 기억
        culture._cache.clear()
        out, _ = self.run_events(Fake({"콘서트": [row()]}, fail=("연극",)))                     # 일부 장르만 실패하면 나머지는 쓴다
        self.assertEqual((out["fallback"], out["culture"]["failed_genres"], out["culture_count"]), (False, {"연극": "timeout"}, 1))

    def test_key_never_in_logs_errors_or_response(self):
        leaky = urllib.error.URLError(f"http://openapi.seoul.go.kr:8088/{KEY}/json/culturalEventInfo/1/1000/")   # 예외 문자열에 키가 든 최악의 경우
        with self.assertLogs("nchalo.server", level=logging.DEBUG) as cap:
            fail, s = self.run_events(Fake(error=leaky))
            culture._cache.clear()
            good, _ = self.run_events(Fake({"콘서트": [row()]}))
        blob = json.dumps([fail, good, s.status()], ensure_ascii=False, default=str) + "\n".join(cap.output)
        self.assertNotIn(KEY, blob)
        self.assertEqual(s.status()["keys"]["SEOUL_API_KEY"], True)                            # 설정 여부만 true/false

