import os

# 테스트는 디스크 DB를 건드리지 않는다: 앱마다 새 메모리 DB
os.environ.setdefault("NCHALO_DB_PATH", ":memory:")
os.environ.setdefault("NCHALO_ORG_CODE", "test-org")
os.environ.setdefault("NCHALO_LOCALWALK_DISABLE", "1")  # 임시 지역 보행망 자동 빌드도 테스트에서는 Overpass 를 부르지 않는다
os.environ.setdefault("NCHALO_EXTROUTE_DISABLE", "1")  # 외부 도보 라우터(engine/extroute.py)는 테스트에서 네트워크를 쓰지 않는다
os.environ.setdefault("NCHALO_BIKE_LIVE", "0")  # 따릉이 실시간 대수(engine/bike_live.py)는 테스트에서 네트워크를 쓰지 않는다
