import os

# 테스트는 디스크 DB를 건드리지 않는다: 앱마다 새 메모리 DB
os.environ.setdefault("NCHALO_DB_PATH", ":memory:")
os.environ.setdefault("NCHALO_ORG_CODE", "test-org")
os.environ.setdefault("NCHALO_LOCALWALK_DISABLE", "1")  # 임시 지역 보행망 자동 빌드도 테스트에서는 Overpass 를 부르지 않는다
os.environ.setdefault("NCHALO_EXTROUTE_DISABLE", "1")  # 외부 도보 라우터(engine/extroute.py)는 테스트에서 네트워크를 쓰지 않는다
os.environ.setdefault("NCHALO_BIKE_LIVE", "0")  # 따릉이 실시간 대수(engine/bike_live.py)는 테스트에서 네트워크를 쓰지 않는다
# 등급별 요청 제한(server/security.py, #667)은 한 앱으로 같은 요청을 수십 번 보내는 시험에서는 넉넉하게 둔다.
# 제한 동작 자체는 server/tests/test_security.py 가 따로 시험한다.
for _cls in ("AI", "HEAVY", "SEARCH", "LOOKUP", "AUTH", "READ"):
    os.environ.setdefault(f"RATE_{_cls}_PER_MIN", "100000")
    os.environ.setdefault(f"RATE_{_cls}_BURST", "100000")
    os.environ.setdefault(f"RATE_{_cls}_IP_PER_MIN", "100000")
    os.environ.setdefault(f"RATE_{_cls}_IP_BURST", "100000")
