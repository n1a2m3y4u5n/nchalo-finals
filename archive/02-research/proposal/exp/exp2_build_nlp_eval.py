"""exp2 평가셋 생성기: app/engine/tests/data/nlp_eval.jsonl 을 만든다.

라벨 원칙(파서 출력이 아니라 '사람이 읽었을 때 기대하는 값'):
- 기준 시각 now = 2026-11-25T15:00:00+09:00 (수). 내일=11-26, 모레=11-27, 이번 주 토요일=11-28, 다음 주 토요일=12-05.
- 핵심 슬롯 9개(area, mode, date, venue, party_size, budget_per_person, home_name, duration_min, lang)는 모든 항목에
  라벨한다. null = 문장에 없음. 리스트 = 여러 답 모두 허용(any-of, 예: '이번 주말' -> [11-28, 11-29]).
- mode 우선순위: 행사 관람(event) > 러닝(running) > 외국인 동행/영어 요청(foreign) > 그 외(daily).
  행사가 앵커이면 외국인 동행이어도 event. 행사 없는 영어 요청은 이용자가 외국인이라고 보고 foreign.
- venue: 시설·공원·랜드마크를 직접 말한 경우에만 POI 코드(동네 이름 '홍대','여의도','잠실'은 venue 아님).
  POI109 잠실종합운동장(야구장·주경기장·종운), POI127 올림픽공원(KSPO돔·체조경기장·핸드볼경기장·올림픽홀·올팍),
  POI120 석촌호수·롯데월드타워·롯데콘서트홀, POI121 송리단길, POI106 상암 월드컵경기장·월드컵공원,
  POI105 여의도한강공원, POI074 영등포 타임스퀘어, POI094 망원한강공원.
- party_size: 말한 사람 수 전체. '친구 3명이랑' = 본인 포함 4, '친구 셋이서' = 3, '친구랑' = 2.
- budget_per_person: 1인 기준 원. '총/합쳐서/N만원으로 둘이' 는 총액으로 보고 인원으로 나눈다.
- home_name: 귀가지(사는 곳·숙소). 정답 판정은 좌표 3 km 이내(평가 스크립트에서 처리).
- lang: 요청을 쓴 언어. 한국어로 '외국인 친구랑' 이라고 쓴 경우와 한·영 혼용은 [ko, en] 모두 허용.
- prefs(선택): 요청에 드러난 취향 범주. prefs_may 는 있어도 틀리지 않는 범주(예: 치맥 -> 술 필수, 맛집 허용).
  '저녁 7시' 처럼 시간대로 쓴 '저녁'은 맛집이 아니다.
- 데이터 의존: event 항목의 날짜·장소 조합은 2026-11-25 시점 app/data/events.json 에 실제로 있는 행사로 골랐다
  (야구 2건은 시즌이 끝나 행사 데이터가 없음 -> 태그 data_gap).

split: (mode, style) 층별로 id 순서대로 dev/test 를 번갈아 배정(층마다 시작을 바꿔 균형). 파서 실행 전에 고정.
실행: python -P exp2_build_nlp_eval.py
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "app" / "engine" / "tests" / "data" / "nlp_eval.jsonl"

T0, T1, T2 = "2026-11-25", "2026-11-26", "2026-11-27"
SAT, SUN = "2026-11-28", "2026-11-29"
KOEN = ["ko", "en"]

ITEMS: list[dict] = []


def I(text, mode, area=None, date=None, venue=None, party=None, budget=None, home=None, dur=None, lang="ko",
      prefs=(), may=(), gender=None, km="_", start=None, late=False, style="std", tags=()):
    exp = {"area": area, "mode": mode, "date": date, "venue": venue, "party_size": party,
           "budget_per_person": budget, "home_name": home, "duration_min": dur, "lang": lang,
           "prefs": sorted(prefs), "prefs_may": sorted(may), "gender": gender, "late_ok": late}
    if mode == "running":
        exp["distance_km"] = None if km == "_" else km
        if start:
            exp["start_poi"] = start
    t = [mode, style] + list(tags)
    if date is not None:
        t.append("date_stated")
    if venue is not None:
        t.append("venue_stated")
    if home is not None:
        t.append("home_stated")
    if budget is not None:
        t.append("budget_stated")
    if dur is not None:
        t.append("duration_stated")
    if party is not None:
        t.append("party_stated")
    ITEMS.append({"text": text, "tags": t, "expect": exp})


# ------------------------------------------------------------------ event (행사 관람 후 동선)
I("12월 12일 잠실종합운동장 콘서트 끝나고 둘이서 1인 3만원, 마곡 귀가", "event", "jamsil", "2026-12-12", "POI109", 2, 30000, "마곡")
I("12/13 주경기장 콘서트 보고 친구 셋이서 한잔하고 노원으로 귀가", "event", "jamsil", "2026-12-13", "POI109", 3, home="노원", prefs=["술"])
I("다음 주 토요일 올림픽공원 KSPO돔 콘서트 끝나고 4명, 인당 5만, 집은 성수", "event", "jamsil", "2026-12-05", "POI127", 4, 50000, "성수", tags=["date_relative"])
I("이번 주 토요일 잠실 공연 끝나고 둘이 디저트 카페", "event", "jamsil", SAT, None, 2, prefs=["디저트", "카페"], tags=["date_relative"])
I("내일 롯데콘서트홀 공연 끝나고 혼자 조용한 데서 와인 한잔, 강남 귀가", "event", "jamsil", T1, "POI120", 1, home="강남", prefs=["조용", "술"], tags=["date_relative"])
I("금요일 밤 송리단길 근처 공연 끝나고 셋이 맥주", "event", "jamsil", T2, "POI121", 3, prefs=["술"], tags=["date_relative"])
I("12월 5일 올림픽공원 콘서트 끝나고 여자 둘이 야식 먹고 일산까지 가야 돼요", "event", "jamsil", "2026-12-05", "POI127", 2, home="일산", prefs=["맛집"], gender="F")
I("12월 5일 상암 월드컵경기장 콘서트 6명 단체, 1인당 2만원, 끝나고 합정 쪽에서 한잔", "event", "mapo", "2026-12-05", "POI106", 6, 20000, prefs=["술"])
I("상암 콘서트 끝나고 둘이 연남동 노포에서 소주, 집은 화곡", "event", "mapo", None, "POI106", 2, home="화곡", prefs=["노포", "술"])
I("12월 12일 여의도 한강공원 겨울 축제 보고 3시간 정도 놀다가 영등포 귀가", "event", "yeouido", "2026-12-12", "POI105", home="영등포", dur=180)
I("12/25 여의도한강공원 성탄 공연 끝나고 커플 2명 야경 데이트, 인당 7만", "event", "yeouido", "2026-12-25", "POI105", 2, 70000, prefs=["야경"])
I("12/19 홍대 거리공연 페스티벌 보고 친구 4명이서 술, 각자 3만원", "event", "mapo", "2026-12-19", None, 4, 30000, prefs=["술"])
I("12월 19일 잠실 e스포츠 결승 끝나고 남자 넷이서 고기에 소주, 1인 4만원", "event", "jamsil", "2026-12-19", None, 4, 40000, prefs=["술"], may=["맛집"], gender="M")
I("12/24 석촌호수 크리스마스 빛축제 보고 연인이랑 디저트, 하남으로 귀가", "event", "jamsil", "2026-12-24", "POI120", 2, home="하남", prefs=["디저트"])
I("12월 31일 롯데월드타워 새해 카운트다운 끝나고 친구들 5명이서 첫차까지 놀 거예요", "event", "jamsil", "2026-12-31", "POI120", 5, late=True)
I("잠실야구끝나구 4명이서 치맥 ㄱㄱ", "event", "jamsil", None, "POI109", 4, prefs=["술"], may=["맛집"], style="noisy", tags=["data_gap"])
I("잠실 야구장 경기 끝나고 혼자 혼술할 곳", "event", "jamsil", None, "POI109", 1, prefs=["술"], tags=["data_gap"])
I("콘써트 끝나고 둘이 마곡까지 귀가 올팍임", "event", "jamsil", None, "POI127", 2, home="마곡", style="noisy")
I("12월12일 종운 콘서트 끝나고 셋이 한잔", "event", "jamsil", "2026-12-12", "POI109", 3, prefs=["술"], style="noisy")
I("KSPO돔 콘서트 끝나고 2명, 성수로 귀가", "event", "jamsil", None, "POI127", 2, home="성수")
I("체조경기장 공연 끝나고 넷이 술 먹고 택시 타고 갈 거라 막차 상관없어요", "event", "jamsil", None, "POI127", 4, prefs=["술"], late=True)
I("핸드볼경기장 팬미팅 끝나고 혼자 분당까지 귀가", "event", "jamsil", None, "POI127", 1, home="분당")
I("올림픽홀 공연 보고 둘이 방이동 먹자골목", "event", "jamsil", None, "POI127", 2, prefs=["맛집"], may=["술"])
I("12월 15일 올림픽공원 메시아 연주회 끝나고 부모님이랑 셋이 조용한 카페", "event", "jamsil", "2026-12-15", "POI127", 3, prefs=["조용", "카페"])
I("12월 22일 타임스퀘어 재즈 공연 끝나고 둘이 하이볼, 신도림으로 귀가", "event", "yeouido", "2026-12-22", "POI074", 2, home="신도림", prefs=["술"])
I("12/20인데 여의도 크리스마스 마켓 들렀다가 셋이 저녁 먹을 곳", "event", "yeouido", "2026-12-20", None, 3, prefs=["맛집"])
I("12월 24일 연남동 크리스마스 마켓 구경하고 둘이 와인", "event", "mapo", "2026-12-24", None, 2, prefs=["술"])
I("12월 26일 망원한강공원 불빛 산책 행사 끝나고 혼자 마포구 집으로", "event", "mapo", "2026-12-26", "POI094", 1, home="마포구", may=["산책"])
I("11월 30일 여의도 오페라 공연 끝나고 둘이 늦게까지, 막차 끊겨도 돼", "event", "yeouido", "2026-11-30", None, 2, late=True)
I("오늘 홍대 공연 끝나고 혼자 조용히 한잔", "event", "mapo", T0, None, 1, prefs=["조용", "술"])
I("모레 송리단길 공연 보고 친구랑 둘이 카페", "event", "jamsil", T2, "POI121", 2, prefs=["카페"], tags=["date_relative"])
I("이번 주 금요일 석촌호수 쪽 서울시향 공연 끝나고 셋이 맛집, 1인당 3만5천원", "event", "jamsil", T2, "POI120", 3, 35000, prefs=["맛집"], tags=["date_relative"])
I("토요일에 잠실 공연 보고 둘이 다섯 시간 정도 놀 거야", "event", "jamsil", SAT, None, 2, dur=300, tags=["date_relative"])
I("12월 13일 잠실종합운동장 콘서트, 끝나고 6인 뒤풀이 총 24만원", "event", "jamsil", "2026-12-13", "POI109", 6, 40000, may=["술", "맛집"], tags=["budget_total"])
I("12월 5일 상암 스타디움 콘서트 끝나고 혼자 일산 귀가인데 막차 걱정돼요", "event", "mapo", "2026-12-05", "POI106", 1, home="일산")
I("콘서트 끝나고 인당 오만원으로 둘이 놀기, 12월 12일 잠실", "event", "jamsil", "2026-12-12", None, 2, 50000)
I("잠실 콘서트 끝나고 4명이서 2시간만 놀다가 각자 집", "event", "jamsil", None, None, 4, dur=120)
I("Concert at KSPO Dome on Dec 5, 2 people, going home to Magok", "event", "jamsil", "2026-12-05", "POI127", 2, home="마곡", lang="en", style="en")
I("After the concert at Jamsil Sports Complex on 12/12, 4 of us want drinks, 30,000 won per person", "event", "jamsil", "2026-12-12", "POI109", 4, 30000, lang="en", prefs=["술"], style="en")
I("Winter festival at Yeouido Hangang Park on 12/12, me and my friend, then going back to Hongdae", "event", "yeouido", "2026-12-12", "POI105", 2, home="홍대", lang="en", style="en")
I("KSPO돔 concert 끝나고 2명, 성수 귀가", "event", "jamsil", None, "POI127", 2, home="성수", lang=KOEN, style="mixed")
I("Christmas lights festival at Seokchon Lake on Dec 24, couple, budget 60,000 KRW per person", "event", "jamsil", "2026-12-24", "POI120", 2, 60000, lang="en", style="en")
I("Going to a show at Olympic Park on Dec 15, solo, then dinner. I live in Gangnam", "event", "jamsil", "2026-12-15", "POI127", 1, home="강남", lang="en", prefs=["맛집"], style="en")
I("잠실 concert after, 3명 drinks, 마곡 귀가 plz", "event", "jamsil", None, None, 3, home="마곡", lang=KOEN, prefs=["술"], style="mixed")
I("12월 12일 여의도 겨울 축제 끝나고 넷이 치킨에 맥주, 총 16만원", "event", "yeouido", "2026-12-12", None, 4, 40000, prefs=["술"], may=["맛집"], tags=["budget_total"])
I("이번주 토욜 송리단길 연극 보고 혼자 카페", "event", "jamsil", SAT, "POI121", 1, prefs=["카페"], style="noisy", tags=["date_relative"])
I("12월 5일 잠실 콘서트 끝나고 둘이, 집은 하남 미사", "event", "jamsil", "2026-12-05", None, 2, home=["미사", "하남"])
I("공연 끝나고 둘이 술 한잔, 마곡 귀가", "event", None, None, None, 2, home="마곡", prefs=["술"])
I("축제 보고 여의도에서 셋이 야경", "event", "yeouido", None, None, 3, prefs=["야경"])
I("11월 26일 롯데타워 쪽 클래식 공연 끝나고 둘이 조용한 와인바", "event", "jamsil", T1, "POI120", 2, prefs=["조용", "술"])
I("12.13 종합운동장 콘서트 5인 1인당 4만", "event", "jamsil", "2026-12-13", "POI109", 5, 40000)
I("12월 19일 홍대 페스티벌 끝나고 일산 귀가, 혼자", "event", "mapo", "2026-12-19", None, 1, home="일산")
I("잠실종합운동장콘서트끝나고둘이성수귀가", "event", "jamsil", None, "POI109", 2, home="성수", style="noisy")
I("올림픽공원 콘서트 끝나구 마곡 귀가 혼자임", "event", "jamsil", None, "POI127", 1, home="마곡", style="noisy")

# ------------------------------------------------------------------ daily (일상 밤 외출)
I("그냥 홍대에서 한잔", "daily", "mapo", prefs=["술"])
I("금요일 밤 연남동 조용한 와인바 둘이", "daily", "mapo", T2, party=2, prefs=["조용", "술"], tags=["date_relative"])
I("오늘 퇴근하고 여의도에서 동기들이랑 4명이서 소주, 인당 3만원", "daily", "yeouido", T0, party=4, budget=30000, prefs=["술"])
I("성수에서 저녁 먹고 석촌호수 야경 산책 2시간", "daily", "jamsil", dur=120, prefs=["맛집", "야경", "산책"])
I("내일 밤 망원동에서 둘이 맥주 한잔하고 일산으로 귀가", "daily", "mapo", T1, party=2, home="일산", prefs=["술"], tags=["date_relative"])
I("이번 주 토요일 홍대 4명 인당 5만 술집, 끝나면 각자 귀가", "daily", "mapo", SAT, party=4, budget=50000, prefs=["술"], tags=["date_relative"])
I("여의도 야경 보면서 산책하고 싶어요, 혼자, 3시간", "daily", "yeouido", party=1, dur=180, prefs=["야경", "산책"])
I("합정에서 친구랑 둘이 디저트 카페 투어, 1인 2만원", "daily", "mapo", party=2, budget=20000, prefs=["디저트", "카페"])
I("잠실 방이동 먹자골목에서 6명 회식, 총 30만원", "daily", "jamsil", party=6, budget=50000, prefs=["맛집"], may=["술"], tags=["budget_total"])
I("영등포 타임스퀘어 근처 조용한 술집, 여자 둘이, 집은 신림", "daily", "yeouido", party=2, home="신림", prefs=["조용", "술"], gender="F")
I("12월 18일 금요일 밤 홍대에서 남자 셋이 포차, 1인 3만원 내외", "daily", "mapo", "2026-12-18", party=3, budget=30000, prefs=["술"], gender="M")
I("연남동에서 두 시간 반 정도 산책하고 빵집 투어", "daily", "mapo", dur=150, prefs=["산책", "디저트"])
I("여의도 더현대 구경하고 저녁 먹을 곳 셋이", "daily", "yeouido", party=3, prefs=["맛집"])
I("석촌호수 근처 카페에서 조용히 커피 한잔, 혼자", "daily", "jamsil", party=1, prefs=["조용", "카페"])
I("당산에서 친구 둘이랑 막걸리, 3시간, 인당 2만원", "daily", "yeouido", party=3, budget=20000, dur=180, prefs=["술"], tags=["party_plus_me"])
I("망원 한강 공원 에서 둘이 맥주 마시고 싶은데 2시간", "daily", "mapo", party=2, dur=120, prefs=["술"], style="noisy")
I("홍대 사는데 오늘 잠실에서 친구 만나서 저녁 7시부터 밥", "daily", "jamsil", T0, party=2, home="홍대", prefs=["맛집"])
I("잠실새내에서 한잔 하고 노원 귀가할게여", "daily", "jamsil", home="노원", prefs=["술"], style="noisy")
I("둘이서 10만원으로 여의도 야경 코스", "daily", "yeouido", party=2, budget=50000, prefs=["야경"], tags=["budget_total"])
I("4명이 합쳐서 12만원, 홍대 노래방이랑 술", "daily", "mapo", party=4, budget=30000, prefs=["술"], tags=["budget_total"])
I("내일 오후 6시부터 11시까지 잠실 롯데월드몰 근처에서 둘이 데이트", "daily", "jamsil", T1, party=2, dur=300, tags=["date_relative", "duration_range"])
I("노원 사는 여자 혼자 홍대에서 늦게까지 놀아도 안전한 코스", "daily", "mapo", party=1, home="노원", gender="F")
I("이번 주말에 합정 노포 투어 셋이서", "daily", "mapo", [SAT, SUN], party=3, prefs=["노포"], tags=["date_relative"])
I("다음 주 금요일 여의도에서 회사 동료 다섯이 회식, 인당 4만원", "daily", "yeouido", "2026-12-04", party=5, budget=40000, may=["술", "맛집"], tags=["date_relative"])
I("크리스마스 이브에 석촌호수 야경 보고 둘이 와인", "daily", "jamsil", "2026-12-24", party=2, prefs=["야경", "술"], tags=["date_relative"])
I("오늘 밤 9시 홍대입구 근처 여자 셋이 칵테일바, 인당 4만", "daily", "mapo", T0, party=3, budget=40000, prefs=["술"], gender="F")
I("강서구 사는데 여의도 한강에서 혼자 산책 한 시간", "daily", "yeouido", party=1, home="강서구", dur=60, prefs=["산책"])
I("판교 가는 막차 전까지 여의도에서 셋이 맛집", "daily", "yeouido", party=3, home="판교", prefs=["맛집"])
I("목요일 저녁 7시 잠실에서 둘이 고기 먹고 2차는 맥주", "daily", "jamsil", T1, party=2, prefs=["맛집", "술"], tags=["date_relative"])
I("1인 3만원 홍대 혼술 가능한 바", "daily", "mapo", party=1, budget=30000, prefs=["술"])
I("인천 사는데 상암에서 놀다가 막차 타야 해요 둘이", "daily", "mapo", party=2, home="인천")
I("청담에서 2차로 여의도 와인바, 둘, 1인 10만원", "daily", "yeouido", party=2, budget=100000, prefs=["술"])
I("의정부 가야 되는데 홍대에서 11시까지만 놀 수 있는 코스", "daily", "mapo", home="의정부", tags=["home_oov"])
I("망원에서 친구랑 노포 갔다가 한강 산책, 집은 동탄", "daily", "mapo", party=2, home="동탄", prefs=["노포", "산책"], tags=["home_oov"])
I("여의도 회식 끝나고 2차, 8명, 1인당 3만원", "daily", "yeouido", party=8, budget=30000, may=["술"])
I("잠실 석촌호수 둘레길 걷고 디저트, 여자친구랑", "daily", "jamsil", party=2, prefs=["산책", "디저트"])
I("상수동 조용한 바에서 혼자 책 읽으며 한잔", "daily", "mapo", party=1, prefs=["조용", "술"])
I("목동 집 가기 전에 여의도에서 2시간 둘이 커피", "daily", "yeouido", party=2, home="목동", dur=120, prefs=["카페"])
I("막차 놓칠까봐 뛰지 않게 여유있게 홍대에서 셋이 술 한잔 코스 짜줘, 집은 부천", "daily", "mapo", party=3, home="부천", prefs=["술"])
I("경기도 광명 사는데 여의도에서 둘이 저녁 먹고 산책", "daily", "yeouido", party=2, home="광명", prefs=["맛집", "산책"])
I("롯데타워 야경 보면서 둘이 디저트, 12월 20일", "daily", "jamsil", "2026-12-20", party=2, prefs=["야경", "디저트"])
I("홍대에서 술 마실꺼임 4명 인당3만", "daily", "mapo", party=4, budget=30000, prefs=["술"], style="noisy")
I("여의도 야경보구 둘이서 산책할래여", "daily", "yeouido", party=2, prefs=["야경", "산책"], style="noisy")
I("낼 홍대 혼술 ㄱㄴ? 만오천원 이내", "daily", "mapo", T1, party=1, budget=15000, prefs=["술"], style="noisy", tags=["date_relative"])
I("잠실에서 칭구들 다섯명 맥주 ㄱㄱ 1인2만", "daily", "jamsil", party=5, budget=20000, prefs=["술"], style="noisy")
I("연남 조용한데 업ㅅ나 둘이 카페", "daily", "mapo", party=2, prefs=["조용", "카페"], style="noisy")
I("합정 망원 쪽 3시간반 정도 걷고싶다 혼자", "daily", "mapo", party=1, dur=210, prefs=["산책"], style="noisy")
I("여의도 더현대 갓다가 영등포 타스에서 술 ㄱ 셋", "daily", "yeouido", party=3, prefs=["술"], style="noisy")
I("오늘 저녁 잠실에서 둘이 3시간, 1인 5만원", "daily", "jamsil", T0, party=2, budget=50000, dur=180)
I("홍대 혼자 2시간 코인노래방", "daily", "mapo", party=1, dur=120)
I("여의도 회사 앞에서 동료 6인 저녁 식사, 인당 3만원", "daily", "yeouido", party=6, budget=30000, prefs=["맛집"])
I("강남에서 넘어와서 홍대에서 둘이 노는데 집이 강남이라 막차 체크", "daily", "mapo", party=2, home="강남")
I("남자 둘이 망원 포차, 집은 은평구", "daily", "mapo", party=2, home="은평구", prefs=["술"], gender="M")
I("홍대 술집 추천좀 4명이서 인당 3마넌", "daily", "mapo", party=4, budget=30000, prefs=["술"], style="noisy")
I("여의도 야경 투어 2명 1인당 오만원", "daily", "yeouido", party=2, budget=50000, prefs=["야경"])

# ------------------------------------------------------------------ foreign (영어 요청 / 외국인 동행)
I("Looking for a quiet bar in Mangwon for 2 people tonight, under 40,000 won each", "foreign", "mapo", T0, party=2, budget=40000, lang="en", prefs=["조용", "술"], style="en")
I("Me and my friend want night views in Yeouido tomorrow, 3 hours, budget 30k per person", "foreign", "yeouido", T1, party=2, budget=30000, dur=180, lang="en", prefs=["야경"], style="en")
I("Where can I get good dessert near Hongdae? I'm alone, staying in Itaewon", "foreign", "mapo", party=1, home="이태원", lang="en", prefs=["디저트"], style="en")
I("Quiet cafe near Seokchon Lake for 3 people this Saturday, going back to Seongsu", "foreign", "jamsil", SAT, party=3, home="성수", lang="en", prefs=["조용", "카페"], style="en")
I("Girls night out in Hongdae, 4 of us, drinks and dessert, 50,000 KRW each", "foreign", "mapo", party=4, budget=50000, lang="en", prefs=["술", "디저트"], gender="F", style="en")
I("First time in Seoul, want to walk around Jamsil at night and see the Lotte Tower view, solo", "foreign", "jamsil", party=1, lang="en", prefs=["야경", "산책"], style="en")
I("Budget dinner in Mapo for 5 people, 20,000 won per person, 2 hours", "foreign", "mapo", party=5, budget=20000, dur=120, lang="en", prefs=["맛집"], style="en")
I("Need a late night bar near Yeouido, last train doesn't matter, we are 3", "foreign", "yeouido", party=3, lang="en", prefs=["술"], late=True, style="en")
I("외국인 친구랑 홍대에서 한잔하고 싶어요, 둘이서 인당 4만원", "foreign", "mapo", party=2, budget=40000, lang=KOEN, prefs=["술"])
I("외국인 친구 데리고 여의도 야경 보러 가요", "foreign", "yeouido", party=2, lang=KOEN, prefs=["야경"])
I("일본인 관광객 친구 3명이랑 망원 산책하고 맛집", "foreign", "mapo", party=4, lang=KOEN, prefs=["산책", "맛집"], tags=["party_plus_me"])
I("미국에서 온 친구랑 잠실 롯데타워 야경이랑 디저트, 내일 저녁", "foreign", "jamsil", T1, party=2, lang=KOEN, prefs=["야경", "디저트"], tags=["date_relative"])
I("영어 메뉴 있는 홍대 술집, 외국인 동료 셋이랑 넷이서", "foreign", "mapo", party=4, lang=KOEN, prefs=["술"])
I("외국인 친구한테 한국 노포 보여주고 싶어요 을지로 말고 여의도 쪽으로, 셋이", "foreign", "yeouido", party=3, lang=KOEN, prefs=["노포"])
I("Taking my foreign friends to Hongdae this Friday, 5 people, 30,000원씩", "foreign", "mapo", T2, party=5, budget=30000, lang="en", style="en", tags=["date_relative"])
I("Hongdae bar hopping tomorrow night, 6 people, 150,000 won total", "foreign", "mapo", T1, party=6, budget=25000, lang="en", prefs=["술"], style="en", tags=["budget_total", "date_relative"])
I("Quiet walk by the Han river in Mangwon, 1 hour, just me", "foreign", "mapo", party=1, dur=60, lang="en", prefs=["조용", "산책"], style="en")
I("Can you plan a night out in Jamsil this Friday for 2? Home is Pangyo", "foreign", "jamsil", T2, party=2, home="판교", lang="en", style="en", tags=["date_relative"])

# ------------------------------------------------------------------ running (야간 러닝·플로깅)
I("석촌호수 5km 러닝 코스 추천, 오늘 밤 9시", "running", "jamsil", T0, km=5, start="POI120")
I("내일 한강 따라 10키로 달리기, 잠실 쪽", "running", "jamsil", T1, km=10, start="POI110", tags=["date_relative"])
I("망원한강공원에서 플로깅 3km, 둘이", "running", "mapo", party=2, km=3, start="POI094")
I("여의도 한강 야간 러닝 7km 혼자 여자", "running", "yeouido", party=1, gender="F", km=7, start="POI105")
I("토요일 아침 올림픽공원 조깅 5킬로", "running", "jamsil", SAT, km=5, start="POI127", tags=["date_relative"])
I("night run along the Han river in Yeouido, 5k, 2 people", "running", "yeouido", party=2, lang="en", km=5, start="POI105", style="en")
I("잠실에서 런닝하고 맥주 한잔", "running", "jamsil", prefs=["술"], style="noisy")
I("뚝섬에서 줍깅 4명", "running", "jamsil", party=4, start="POI093")
I("퇴근 후 여의도 공원 한 바퀴 뛰고 싶어요 3킬로 정도", "running", "yeouido", km=3)
I("상암 월드컵공원 쪽 8km 달리기, 내일 저녁 7시", "running", "mapo", T1, km=8, start="POI106", tags=["date_relative"])
I("석촌호수 두 바퀴 뛰고 디저트, 여자 둘이", "running", "jamsil", party=2, gender="F", prefs=["디저트"], start="POI120")
I("잠실한강공원 러닝크루 6명 10km 금요일 밤", "running", "jamsil", T2, party=6, km=10, start="POI110", tags=["date_relative"])
I("망원 한강 따라 조깅 1시간, 집은 합정", "running", "mapo", home="합정", dur=60, start="POI094")
I("Plogging in Ttukseom tomorrow morning, 4 people", "running", "jamsil", T1, party=4, lang="en", start="POI093", style="en", tags=["date_relative"])
I("올팍 5키로 뛸 사람? 셋이서", "running", "jamsil", party=3, km=5, start="POI127", style="noisy")
I("여의도에서 마라톤 연습 15km, 끝나고 인당 2만원으로 국밥", "running", "yeouido", budget=20000, km=15, prefs=["맛집"])
I("석촌호수 줍깅 하고 싶은데 12월 5일 오전 10시", "running", "jamsil", "2026-12-05", start="POI120")
I("jog around Olympic Park 3km then coffee, alone", "running", "jamsil", party=1, lang="en", km=3, prefs=["카페"], start="POI127", style="en")
I("홍대에서 출발해서 망원까지 5km 러닝, 마곡으로 귀가", "running", "mapo", home="마곡", km=5)
I("여의도 런닝 5키로 하고 싶은데 집이 영등포", "running", "yeouido", home="영등포", km=5, style="noisy")
I("오늘 밤 석촌호수 3바퀴 러닝하고 혼자 귀가, 집은 가락", "running", "jamsil", T0, party=1, home="가락", start="POI120")
I("여의도한강공원 10km 러닝 후 둘이 맥주", "running", "yeouido", party=2, km=10, prefs=["술"], start="POI105")


def assign_split(items):
    strata = defaultdict(list)
    for it in items:
        strata[(it["tags"][0], it["tags"][1])].append(it)
    for k, key in enumerate(sorted(strata)):
        for i, it in enumerate(strata[key]):
            it["split"] = "dev" if (i + k) % 2 == 0 else "test"


def main():
    for n, it in enumerate(ITEMS, 1):
        it["id"] = f"n{n:03d}"
    assign_split(ITEMS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        for it in ITEMS:
            f.write(json.dumps({"id": it["id"], "split": it["split"], "text": it["text"], "tags": it["tags"],
                                "expect": it["expect"]}, ensure_ascii=False) + "\n")
    c = Counter((it["tags"][0], it["tags"][1], it["split"]) for it in ITEMS)
    print(f"wrote {len(ITEMS)} items -> {OUT}")
    print("split:", Counter(it["split"] for it in ITEMS))
    for k in sorted(c):
        print(k, c[k])


if __name__ == "__main__":
    main()
