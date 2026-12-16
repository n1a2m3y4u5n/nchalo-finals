"""설명 문장에 쓰는 근거 수치 (research/evidence/evidence.md, 에이전트 F가 공공데이터로 직접 계산).

행사장 '바로 옆 골목'이라는 표현은 쓰지 않는다(잠실종합운동장 1km 안 골목상권 1곳, 여의도한강공원 0곳).
"""
from __future__ import annotations

FACTS = {
    "linger": ("행사 밤 행사장 역에서 늘어난 승차 100건당, 근처 역의 23~01시 승차는 약 3.5건 늘었습니다 "
               "(체류 전환 지수 3.5%, OA-12921 2025). 같은 사람을 따라간 값이 아니라 두 역의 승차 증가량 비율입니다"),
    "exit_peak_POI109": "행사일 밤 종합운동장역 초과 승차의 77%가 가장 붐빈 1시간에 몰립니다 (OA-12921 2025)",
    "exit_peak_POI127": "행사일 밤 올림픽공원역 초과 승차의 77%가 가장 붐빈 1시간에 몰립니다 (OA-12921 2025)",
    "exit_peak_POI106": "행사일 밤 월드컵경기장역 초과 승차의 68%가 가장 붐빈 1시간에 몰립니다 (OA-12921 2025)",
    "exit_peak_POI105": "불꽃축제일 여의나루역은 19~21시 사실상 무정차 후 22시대에만 9,577명이 탔습니다 (OA-12921 2025)",
    "no_alley_nearby": ("행사장 1km 안 골목상권은 잠실종합운동장 1곳·여의도한강공원 0곳이라 2차는 1~3km 떨어진 골목으로 "
                        "따릉이·러닝으로 이동합니다 (OA-15572·OA-15560)"),
    "season_flat": ("행사장 근처 13개 상권 중 행사 시즌 밤 매출 증가가 서울 중앙값을 넘은 곳은 2곳뿐입니다 "
                    "(OA-15572 2025)"),
}

EN = {
    "linger": ("Per 100 extra boardings after a game, about 3.5 show up as extra 23-01h boardings at a nearby station "
               "(Seoul Metro ridership, OA-12921 2025). A ratio of two stations' excess boardings, not the same people tracked."),
    "no_alley_nearby": "Few neighbourhood alleys lie within 1 km of the venues, so the 2nd stop is 1-3 km away by Ttareungyi bike.",
}


def exit_peak(venue_code: str | None) -> str | None:
    return FACTS.get(f"exit_peak_{venue_code}") if venue_code else None
