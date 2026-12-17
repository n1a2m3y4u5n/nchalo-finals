"""영어 지명: 따릉이 대여소 '310동 옆' 같은 이름이 로마자 덩어리가 되지 않게(#270)."""
from engine import textutil as t


def test_bike_station_names():
    assert t.to_english("잠실트리지움310동 옆") == "Jamsilteurijium Bldg 310 (near)"
    assert t.to_english("잠실역 8번 출구 앞") == "Jamsil Station Exit 8 (front)"
    assert t.to_english("롯데월드타워 앞") == "Lotte World Tower (front)"
    assert t.to_english("잠실역 3번") == "Jamsil Station Exit 3"
