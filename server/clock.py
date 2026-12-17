"""앱 공용 '지금'. 예약·체크인·주최사 콘솔·시연 초기화/시간 당기기가 쓰는 server.booking.now() 하나로 모은다.

시연 시각은 booking.now 를 바꿔 끼우는 것으로 정해지므로(시연 행사의 종료 시각·출발 배정도 이 시계에 맞춰 옮겨진다),
여행 중 도움(trip)·컨시어지 컨텍스트·오늘 밤 행사 목록도 같은 함수를 불러야 화면과 숫자가 어긋나지 않는다.
없으면 실제 KST. booking 을 호출 시점에 찾으므로 테스트에서 booking.now 를 바꿔 끼우면 모두 따라온다.
"""
from __future__ import annotations

import datetime as dt


def app_now() -> dt.datetime:
    from . import booking
    return booking.now()


def app_now_iso() -> str:
    return app_now().isoformat()
