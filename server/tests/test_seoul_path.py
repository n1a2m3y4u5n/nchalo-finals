"""#450 서울시 환승경로(ODsay 다음 길찾기). 실제 응답은 운영 키 승인 전이라 공공데이터포털 명세의 필드 이름으로 만든 응답으로 시험한다."""
from server import seoul_path as sp
from server.live_hooks import _chain

JAMSIL = (37.5150, 127.0719)
MAGOK = (37.5600, 126.8250)

OK = {"msgHeader": {"headerCd": "0", "headerMsg": "정상적으로 처리되었습니다."},
      "msgBody": {"itemList": [{"distance": "27500", "time": "62", "pathList": [
          {"fname": "잠실", "fx": "127.1002", "fy": "37.5133", "tname": "당산", "tx": "126.9025", "ty": "37.5340",
           "routeNm": "2호선", "railLinkId": "1234"},
          {"fname": "당산", "fx": "126.9025", "fy": "37.5340", "tname": "마곡나루", "tx": "126.8273", "ty": "37.5667",
           "routeNm": "9호선", "railLinkId": "5678"},
          {"fname": "마곡나루역", "fx": "126.8273", "fy": "37.5667", "tname": "마곡엠밸리", "tx": "126.8260", "ty": "37.5610",
           "routeNm": "6642", "railLinkId": ""}]}]}}


def setup_function(_):
    sp.reset()


def test_parse_sections_fare_and_time():
    p = sp.parse(OK, JAMSIL, MAGOK)["paths"][0]
    modes = [s["mode"] for s in p["sections"]]
    assert modes[0] == "walk" and modes.count("subway") == 2 and modes.count("bus") == 1
    rides = [s for s in p["sections"] if s["mode"] != "walk"]
    assert [s["lines"][0] for s in rides] == ["2호선", "9호선", "6642"]
    assert p["source"] == "seoul" and p["total_min"] == 62
    assert abs(sum(s["minutes"] for s in p["sections"]) - 62) < 1.0
    assert p["fare_won"] == 1550 + 100 * 4      # 27.5km → 10km 초과 17.5km → 5km 마다 100원 4번
    assert p["first"] == "잠실" and p["last"] == "마곡엠밸리"


def test_fare_steps():
    assert sp.fare_won(9.9) == 1550 and sp.fare_won(10.1) == 1650 and sp.fare_won(50) == 2350 and sp.fare_won(58) == 2450


def test_no_result_and_not_approved_backoff():
    calls = []

    def get(params):
        calls.append(params)
        return {"msgHeader": {"headerCd": "7"}}
    s = sp.make_search(get)
    assert s(JAMSIL, MAGOK) is None and s((37.5, 127.0), MAGOK) is None
    assert len(calls) == 1 and sp.status()["reason"] == "not_approved"
    sp.reset()
    assert sp.make_search(lambda _: {"msgHeader": {"headerCd": "4"}})(JAMSIL, MAGOK) is None


def test_params_are_lng_lat_and_cached():
    seen = []

    def get(params):
        seen.append(params)
        return OK
    s = sp.make_search(get)
    assert s(JAMSIL, MAGOK)["paths"] and s(JAMSIL, MAGOK)["paths"]
    assert len(seen) == 1 and seen[0]["startX"].startswith("127.07") and seen[0]["startY"].startswith("37.51")


def test_daily_limit_and_failures_break():
    n = []

    def boom(_):
        n.append(1)
        raise TimeoutError
    s = sp.make_search(boom, limit=2)
    for i in range(5):
        s((37.5 + i / 100, 127.0), MAGOK)
    assert len(n) == 2


def test_chain_falls_through_to_second():
    assert _chain(lambda *a: None, lambda *a: {"paths": [1]})(JAMSIL, MAGOK) == {"paths": [1]}
    assert _chain(lambda *a: {"paths": [0]}, lambda *a: 1 / 0)(JAMSIL, MAGOK) == {"paths": [0]}
    assert _chain(None, None) is None
