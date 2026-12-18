"""고속철도 귀가(#628): 시간표 파싱, 막차 고르기, 여유(BUFFER), 출발역 고르기, 운임. 녹화한 조각(fixture)만 쓰고 외부 호출은 없다."""
import datetime as dt
import json
from pathlib import Path

import pytest

from engine import geo, hsr, homeplan
from pipeline import build_hsr

FIX = Path(__file__).resolve().parent.parent / "engine" / "tests" / "fixtures" / "hsr_sample.json"
SAT = "2026-12-19T20:30:00+09:00"      # 토요일 밤
WED = "2026-12-16T20:30:00+09:00"
JAMSIL = (37.5145, 127.0736)
SEOUL_STN = (37.556, 126.972)
BUSAN = (35.1151, 129.0415)
GANGNEUNG = (37.7519, 128.8761)


@pytest.fixture(autouse=True)
def fixture_doc(monkeypatch):
    doc = json.loads(FIX.read_text(encoding="utf-8"))
    monkeypatch.setattr(hsr, "_doc", lambda: doc)


# ------------------------------------------------------------------ 파싱
def _xlsx(tmp_path, rows):
    openpyxl = pytest.importorskip("openpyxl")     # 시간표 줄이기(pipeline) 전용 의존성. 없으면 건너뛴다
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "경부선"
    for r in rows:
        ws.append(r)
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return str(p)


def T(h, m):
    return dt.time(h, m)


def test_parse_midnight_rollover_and_no_stop(tmp_path):
    head = [None, "열차번호", "편성", "서울", "대전", "부산", "비고"]
    rows = [[None] * 7, head,
            [None, 159, "KTX", T(22, 49), T(23, 50), T(1, 12), "금토일"],
            [None, 7, "KTX-산천", T(21, 0), T(0, 0), T(23, 40), "매일"],        # 00:00:00 = 서지 않음
            [None, "비고", "x", None, None, None, None]]
    got = {t["no"]: t for t in build_hsr.parse_timetable(_xlsx(tmp_path, rows))}
    assert got["159"]["stops"] == [["서울", 22 * 60 + 49], ["대전", 23 * 60 + 50], ["부산", 24 * 60 + 72]]   # 01:12 → 다음날
    assert got["159"]["days"] == list("금토일")
    assert [s for s, _ in got["7"]["stops"]] == ["서울", "부산"]                     # 대전은 정차 없음
    assert got["7"]["days"] == list("월화수목금토일")


def test_parse_days_note():
    assert build_hsr._days("월화수목") == list("월화수목")
    assert build_hsr._days("매일") == list("월화수목금토일")
    assert build_hsr._days("알 수 없음") is None


# ------------------------------------------------------------------ 운행일
def test_service_day_and_weekday_letter():
    sd, mins, letter = hsr.service_dt("2026-12-20T00:30:00+09:00")        # 일요일 새벽 = 토요일 밤
    assert (sd, mins, letter) == (dt.date(2026, 12, 19), 24 * 60 + 30, "토")
    assert hsr.service_dt("2026-12-25T21:00:00+09:00")[2] == "일"          # 공휴일은 일요일 시간표로 본다


# ------------------------------------------------------------------ 막차 고르기
def test_last_train_depends_on_weekday():
    sat = hsr.last_train("서울", "부산", "토")
    wed = hsr.last_train("서울", "부산", "수")
    assert (sat["no"], hsr.hm(sat["dep"]), hsr.hm(sat["arr"])) == ("159", "22:49", "01:12")   # 금토일 열차
    assert (wed["no"], hsr.hm(wed["dep"])) == ("83", "22:28")                                   # 평일엔 159가 없다
    assert hsr.last_train("수서", "부산", "수")["no"] == "367"
    assert hsr.last_train("용산", "부산", "수") is None                                         # 용산 출발 부산행은 없다


def test_direction_only_downbound():
    assert hsr.trains_between("부산", "서울") == []


# ------------------------------------------------------------------ 여유(막차 30분 전 도착)
def test_buffer_matches_subway_guard():
    assert hsr.BUFFER_MIN == homeplan.BUFFER_MIN == 30


def test_catchable_and_missed_by_buffer():
    ref = SAT
    ok = hsr.summarize(None, "수서", "부산", geo.parse_iso("2026-12-19T22:10:00+09:00"), ref)       # 막차 22:40 − 30분 = 22:10
    late = hsr.summarize(None, "수서", "부산", geo.parse_iso("2026-12-19T22:11:00+09:00"), ref)
    assert ok["catchable"] and ok["options"][0]["slack_min"] == 0
    assert not late["catchable"] and late["missed_by_min"] == 1 and late["options"][0]["slack_min"] == -1


def test_summary_lists_other_origins_without_catch_check():
    s = hsr.summarize(None, "수서", "부산", geo.parse_iso("2026-12-19T21:00:00+09:00"), SAT)
    assert [o["origin"] for o in s["options"]] == ["수서", "서울"]
    assert "catchable" not in s["options"][1]


def test_after_midnight_arrival_uses_previous_service_day():
    s = hsr.summarize(None, "서울", "대전", geo.parse_iso("2026-12-20T00:10:00+09:00"), SAT)      # 토요일 밤 막차 23:28 은 이미 떠남
    assert s["service_date"] == "2026-12-19" and not s["catchable"]


# ------------------------------------------------------------------ 출발역 고르기
def test_station_choice_by_start_and_destination():
    assert hsr.pick(BUSAN, JAMSIL, SAT)["origin"] == "수서"        # 잠실에서는 가까운 수서의 막차가 더 늦게까지 탄다
    assert hsr.pick(BUSAN, SEOUL_STN, SAT)["origin"] == "서울"     # 서울역 근처에서는 서울역
    g = hsr.pick(GANGNEUNG, JAMSIL, SAT)
    assert (g["origin"], g["dest"]) == ("청량리", "강릉")           # 강릉은 청량리


def test_no_service_far_from_any_station():
    assert hsr.pick((37.88, 127.73), JAMSIL, SAT) is None          # 춘천: 이 자료에 고속철도가 없다


# ------------------------------------------------------------------ 운임 / 표시
def test_fare_from_sheet_and_unknown_is_none():
    assert hsr.fare_won("서울", "부산", ["서울", "광명", "대전", "동대구", "부산"]) == 49300       # 구포 경유 시트
    assert hsr.fare_won("청량리", "강릉", ["청량리", "만종", "진부(오대산)", "강릉"]) == 26000      # 표에 없는 간이 정차역은 무시
    assert hsr.fare_won("서울", "마산", ["서울", "마산"]) is None                                 # 운임표에 없는 구간은 지어내지 않는다


def test_line_text_format():
    o = hsr.option("서울", "부산", hsr.last_train("서울", "부산", "토"), dt.date(2026, 12, 19), None)
    assert o["text"] == "서울역 KTX 22:49 → 부산 01:12 · 49,300원 · 막차"
    assert o["next_day"] is True and o["minutes"] == 143
    g = hsr.option("청량리", "강릉", hsr.last_train("청량리", "강릉", "수"), dt.date(2026, 12, 16), None)
    assert g["text"].startswith("청량리역 KTX-이음 22:34 → 강릉 00:05")
