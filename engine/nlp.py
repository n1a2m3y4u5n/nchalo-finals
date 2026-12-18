"""자연어 요청 → router req (규칙 기반 한국어 파서, concept §3 ①).

예: "잠실 콘서트 끝나고 둘이서 3시간 1인 5만원 마곡 귀가"
 → {"area":"jamsil","mode":"event","event_id":..., "duration_min":180, "party_size":2,
    "budget_per_person":50000, "home":{"lat":37.56,"lng":126.825,"name":"마곡"}, ...}
LLM 보강 훅: 환경변수 ANTHROPIC_API_KEY 가 있을 때만 규칙이 못 채운 필드를 Claude 로 보강한다(기본은 꺼짐,
네트워크 오류·형식 오류면 조용히 규칙 결과를 쓴다). 테스트·기본 실행에서는 네트워크를 쓰지 않는다.
"""
from __future__ import annotations

import json
import os
import re
from datetime import timedelta

from . import data, geo

# ---------------------------------------------------------------- 지명 사전 (25개 구 중심 + 자주 쓰는 동·지명)
GU = {
    "강남구": (37.5172, 127.0473), "강동구": (37.5301, 127.1238), "강북구": (37.6396, 127.0257),
    "강서구": (37.5509, 126.8495), "관악구": (37.4784, 126.9516), "광진구": (37.5385, 127.0823),
    "구로구": (37.4954, 126.8874), "금천구": (37.4569, 126.8955), "노원구": (37.6542, 127.0568),
    "도봉구": (37.6688, 127.0471), "동대문구": (37.5744, 127.0396), "동작구": (37.5124, 126.9393),
    "마포구": (37.5663, 126.9019), "서대문구": (37.5791, 126.9368), "서초구": (37.4837, 127.0324),
    "성동구": (37.5634, 127.0369), "성북구": (37.5894, 127.0167), "송파구": (37.5145, 127.1059),
    "양천구": (37.5170, 126.8665), "영등포구": (37.5264, 126.8962), "용산구": (37.5324, 126.9900),
    "은평구": (37.6027, 126.9291), "종로구": (37.5735, 126.9790), "중구": (37.5641, 126.9979),
    "중랑구": (37.6063, 127.0925),
}
PLACES = {
    "마곡": (37.5600, 126.8250), "발산": (37.5585, 126.8376), "화곡": (37.5415, 126.8402), "상암": (37.5790, 126.8890),
    "홍대": (37.5563, 126.9236), "신촌": (37.5551, 126.9369), "연남": (37.5660, 126.9250), "망원": (37.5560, 126.9100),
    "합정": (37.5496, 126.9139), "여의도": (37.5219, 126.9245), "영등포": (37.5157, 126.9076),
    "문래": (37.5178, 126.8950), "목동": (37.5265, 126.8750), "강남역": (37.4979, 127.0276), "역삼": (37.5006, 127.0364),
    "삼성동": (37.5088, 127.0631), "잠실": (37.5133, 127.1001), "석촌": (37.5055, 127.1069), "방이": (37.5085, 127.1262),
    "가락": (37.4962, 127.1185), "문정": (37.4859, 127.1225), "위례": (37.4800, 127.1440), "천호": (37.5386, 127.1236),
    "성수": (37.5446, 127.0557), "건대": (37.5404, 127.0692), "왕십리": (37.5612, 127.0371), "이태원": (37.5345, 126.9946),
    "신림": (37.4842, 126.9297), "사당": (37.4765, 126.9816), "노원": (37.6551, 127.0613), "수유": (37.6380, 127.0257),
    "판교": (37.3947, 127.1112), "분당": (37.3827, 127.1189), "일산": (37.6584, 126.7700), "하남": (37.5393, 127.2149),
    "미사": (37.5630, 127.1930), "수원": (37.2636, 127.0286), "인천": (37.4563, 126.7052), "구리": (37.5943, 127.1296),
    "대치": (37.4946, 127.0627), "압구정": (37.5270, 127.0286), "청담": (37.5193, 127.0470), "광화문": (37.5759, 126.9768),
    "명동": (37.5636, 126.9827), "을지로": (37.5660, 126.9910), "김포": (37.6152, 126.7156), "부천": (37.5034, 126.7660),
    "고양": (37.6584, 126.8320), "용인": (37.2410, 127.1776), "성남": (37.4200, 127.1265), "안양": (37.3943, 126.9568),
    "광명": (37.4786, 126.8646), "과천": (37.4292, 126.9876), "길동": (37.5378, 127.1400), "둔촌": (37.5276, 127.1362),
    "오금": (37.5021, 127.1281), "신길": (37.5170, 126.9177), "당산": (37.5343, 126.9024), "노량진": (37.5131, 126.9425),
    "봉천": (37.4822, 126.9417), "신도림": (37.5088, 126.8912), "왕십리역": (37.5612, 127.0371),
    # 다른 지명을 품은 역·동네 이름(#649): 긴 이름이 먼저 잡혀 '건대입구로'의 '구로'가 귀가지로 읽히지 않는다
    "건대입구": (37.5404, 127.0692), "홍대입구": (37.5572, 126.9245), "서울대입구": (37.4812, 126.9527),
    "강남구청": (37.5171, 127.0412), "잠실새내": (37.5116, 127.0864), "잠실나루": (37.5207, 127.1037),
    "구로디지털단지": (37.4853, 126.9015), "마포구청": (37.5638, 126.9033), "성수역": (37.5446, 127.0557),
    "여의나루": (37.5270, 126.9328), "신촌역": (37.5551, 126.9369),
}
GAZ = dict(GU)
GAZ.update({k[:-1]: v for k, v in GU.items() if len(k) >= 3})      # '강서' 처럼 '구' 생략
GAZ.update(PLACES)
GAZ_EN = {"gangnam": "강남구", "hongdae": "홍대", "yeouido": "여의도", "jamsil": "잠실", "magok": "마곡",
          "itaewon": "이태원", "sinchon": "신촌", "seongsu": "성수", "myeongdong": "명동", "pangyo": "판교"}

AREA_WORDS = {
    "jamsil": ["잠실", "송파", "석촌", "방이동", "방이역", "올림픽공원", "올림픽홀", "체조경기장", "종운", "종합운동장", "롯데타워", "롯데월드", "송리단", "KSPO",
               "kspo", "주경기장", "삼전", "jamsil", "songpa", "olympic park"],
    "mapo": ["홍대", "상암", "망원", "연남", "마포", "합정", "월드컵", "연희", "상수", "hongdae", "mapo", "mangwon"],
    "yeouido": ["여의도", "영등포", "문래", "타임스퀘어", "노량진", "신길", "당산", "선유도", "yeouido", "yeongdeungpo"],
}
VENUE_WORDS = {"종합운동장": "POI109", "주경기장": "POI109", "잠실실내": "POI109", "야구장": "POI109",
               "올림픽공원": "POI127", "kspo": "POI127", "체조경기장": "POI127", "석촌호수": "POI120",
               "롯데타워": "POI120", "월드컵경기장": "POI106", "상암": "POI106", "여의도한강": "POI105",
               "불꽃": "POI105", "타임스퀘어": "POI074", "홍대": "POI007"}
EVENT_KIND = [("concert", ["콘서트", "공연", "팬미팅", "뮤지컬", "concert", "show"]),
              ("baseball", ["야구", "경기", "축구", "농구", "game", "match"]),
              ("festival", ["축제", "페스티벌", "불꽃", "크리스마스 마켓", "festival", "fireworks", "christmas market"])]
FOREIGN_WORDS = ["외국인", "외국", "관광객", "english", "영어", "foreigner", "tourist"]
PREF_WORDS = {
    "야경": ["야경", "night view", "view"], "조용": ["조용", "한적", "quiet"],
    "술": ["술", "한잔", "한 잔", "맥주", "소주", "와인", "주점", "이자카야", "포차", "하이볼", "막걸리", "치맥", "칵테일", "혼술", "drink", "beer", "bar"],
    "디저트": ["디저트", "빵", "케이크", "빙수", "dessert"], "카페": ["카페", "커피", "cafe", "coffee"],
    "맛집": ["맛집", "밥", "식사", "저녁 먹", "저녁먹", "야식", "먹자골목", "고기", "삼겹", "갈비", "한식", "식당", "한정식", "백반", "국밥",
           "korean food", "restaurant", "food", "dinner"], "노포": ["노포"],
    "산책": ["산책", "걷기", "걷고", "둘레길", "walk"],
}
KNUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "하나": 1, "둘": 2, "셋": 3, "넷": 4}
KDIGIT = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9, "십": 10}
HOME_AFTER = re.compile(r"^\s*(?:으로|로|쪽|방향|까지|에)?\s*(?:귀가|집|가요|간다|가야|가는|갈래|갈게|갈 거|갈거|갈 건|갈건|갈까|가고|가려|가자|가면|가는데|"
                        r"사는|살아|살고|돌아|막차|타고|택시)")
HOME_BEFORE = re.compile(r"(?:집은|집이|집|사는\s*곳은?|귀가는?)\s*$")


def _amount(s: str) -> int | None:
    """'5만', '5만 원', '3.5만', '5만5천', '50,000원', '3천원', '오만원' → 원."""
    s = s.replace(" ", "")
    m = re.match(r"(\d+(?:\.\d+)?)만(?:(\d+)천)?", s)
    if m:
        return int(round(float(m.group(1)) * 10000 + (int(m.group(2)) * 1000 if m.group(2) else 0)))
    m = re.match(r"([일이삼사오육칠팔구십]*)만([일이삼사오육칠팔구]?)천", s)   # '만오천원'·'삼만오천' (#97)
    if m and (m.group(1) or m.group(2) or s.startswith("만")):
        v = 0
        for ch in m.group(1):
            v = v * 10 + KDIGIT[ch] if ch != "십" else (v or 1) * 10
        return (v or 1) * 10000 + (KDIGIT[m.group(2)] if m.group(2) else 1) * 1000
    m = re.match(r"([일이삼사오육칠팔구십]+)만", s)
    if m:
        v = 0
        for ch in m.group(1):
            v = v * 10 + KDIGIT[ch] if ch != "십" else (v or 1) * 10
        return v * 10000
    m = re.match(r"(\d{1,3}(?:,\d{3})+|\d{4,})원?", s)
    if m:
        return int(m.group(1).replace(",", ""))
    m = re.match(r"(\d+)천원?", s)
    if m:
        return int(m.group(1)) * 1000
    return None


AMOUNT_RE = r"((?:\d+(?:\.\d+)?\s*만\s*(?:\d+\s*천)?|[일이삼사오육칠팔구십]*만\s*[일이삼사오육칠팔구]천|[일이삼사오육칠팔구십]+만|\d{1,3}(?:,\d{3})+|\d{4,}|\d+\s*천)\s*원?)"


def _find_places(text: str) -> list[tuple[int, int, str]]:
    out = []
    low = text.lower()
    for name in sorted(GAZ, key=len, reverse=True):
        for m in re.finditer(re.escape(name), text):
            if any(a <= m.start() < b for a, b, _ in out):
                continue
            out.append((m.start(), m.end(), name))
    for en, ko in GAZ_EN.items():
        for m in re.finditer(r"\b" + en + r"\b", low):
            out.append((m.start(), m.end(), ko))
    return sorted(out)


# ---------------------------------------------------------------- 부정 표현(#649): '술집은 빼고', '술 없는 간식'은 술을 원하는 게 아니다
NEG_TAIL = re.compile(r"^[가-힣]{0,2}\s*(?:은|는|이|가|도|만)?\s*(?:(?:빼|제외|말고|없|금지|질색|사절|생략|싫)|안\s*(?:마시|마셔|먹|땡|좋|드)|"
                      r"못\s*(?:마시|마셔|먹)|(?:마시|먹)기\s*싫)")
NEG_HEAD = re.compile(r"(?:\bno|\bwithout|\bnon|\bnot|\bzero)[\s-]*(?:any\s+)?$")
NO_ALCOHOL_RE = re.compile(r"금주|무알콜|무알코올|논알콜|논알코올|술\s*(?:은|도)?\s*(?:안|못)\s*(?:마|먹)|술\s*끊|알코올\s*(?:은|도)?\s*(?:없|빼|제외|싫)|"
                           r"no alcohol|non-?alcoholic|without alcohol|alcohol[- ]free|don'?t drink|do not drink|no drinks?\b|no drinking|not drinking|teetotal")


def _pref_hits(low: str, words: list[str]) -> tuple[bool, bool]:
    """취향 낱말이 문장에 (원한다는 뜻으로, 빼 달라는 뜻으로) 나왔는지."""
    pos = neg = False
    for w in words:
        for m in re.finditer(re.escape(w), low):
            if NEG_TAIL.match(low[m.end():m.end() + 10]) or NEG_HEAD.search(low[max(0, m.start() - 8):m.start()]):
                neg = True
            else:
                pos = True
    return pos, neg


# ---------------------------------------------------------------- 일행 연령(#649): '아이 둘 포함 네 명' → 성인 2 · 어린이 2
_NUM = r"(\d+|한|두|세|네|다섯|여섯|하나|둘|셋|넷)"
_AFTER_NUM = r"(?=\s|명|분|$|[,.!?]|이랑|이서|이|랑|과|와|포함)(?!\s*(?:살|세(?![가-힣])|개월|학년))"
_CHILD_RE = re.compile(r"(?<![가-힣A-Za-z])(아이들?|애들|아기|아가|어린이|꼬마|유아|초등학생|초딩)(?=\s|$|[,.!?]|[랑와과는도를이가만]|한테)(?:\s*" + _NUM + _AFTER_NUM + r"(?:\s*명|\s*분)?)?")
_TEEN_RE = re.compile(r"(?<![가-힣A-Za-z])(청소년|중학생|고등학생|중딩|고딩|10대)(?=\s|$|[,.!?]|[랑와과는도를이가만]|한테)(?:\s*" + _NUM + _AFTER_NUM + r"(?:\s*명|\s*분)?)?")
_ADULT_RE = re.compile(r"(?:성인|어른)\s*" + _NUM + r"\s*명?")


def _kn(tok: str | None, plural: bool) -> int:
    if tok is None:
        return 2 if plural else 1
    return int(tok) if tok.isdigit() else KNUM.get(tok, 1)


def _minors(t: str) -> dict | None:
    """문장 속 아이·청소년·성인 수. 없으면 None. {"child","teen","adult"(없으면 None),"rest"(수 낱말을 뺀 문장)}"""
    child = teen = 0
    adult = None
    rest = t
    for m in _CHILD_RE.finditer(t):
        child += _kn(m.group(2), m.group(1).endswith("들"))
    for m in _TEEN_RE.finditer(t):
        teen += _kn(m.group(2), False)
    if not (child or teen):
        return None
    m = _ADULT_RE.search(t)
    if m:
        adult = _kn(m.group(1), False)
    for rx in (_CHILD_RE, _TEEN_RE, _ADULT_RE):
        rest = rx.sub(" ", rest)
    return {"child": child, "teen": teen, "adult": adult, "rest": rest}


def _party_ages(t: str, party: int | None, kids: dict | None) -> dict | None:
    if not kids:
        return None
    c, tn = kids["child"], kids["teen"]
    if kids["adult"] is not None:
        a = kids["adult"]
    elif party is not None:
        a = party - c - tn if (party > c + tn or re.search(r"포함|합쳐|합해|포함해", t)) else party   # '아이 둘 포함 네 명' / '아이 둘이랑 어른 둘'
    else:
        a = 2 if re.search(r"부부|부모|엄마|아빠|남편|아내|와이프|가족|양가", t) else 1
    a = max(1, a)
    while a + c + tn > 12:
        if a > 1:
            a -= 1
        elif c > 0:
            c -= 1
        else:
            tn -= 1
    return {"adult": a, "teen": tn, "child": c}


# ---------------------------------------------------------------- 시각(#649): 시작 시각과 귀가 마감을 따로 읽는다
_TIME_RE = re.compile(r"(새벽|아침|오전|낮|오후|저녁|밤)?\s*(?:(\d{1,2})\s*시\s*(반|(\d{1,2})\s*분)?(?!\s*간)|(\d{1,2}):(\d{2})(?!\d)|(자정)|(정오))")
_HOME_CUE = re.compile(r"^\s*(?:전에|전까지|이전에?|안에|내에|까지는?\s*(?:집|귀가|도착|들어|돌아|가는|가야|가고|가려|가면|가는데|가야지|가고 싶|나와야|끝)|"
                       r"까지\s*(?:집|귀가)|쯤\s*(?:집|귀가|도착)|(?:집|귀가|도착|들어가|돌아가)[가-힣]*\s*(?:전|해야|하고 싶|하고싶|했으면))")
_END_CUE = re.compile(r"^\s*(?:까지(?:만|는)?|이전에?|전에)")


def _times(t: str) -> list[dict]:
    out = []
    for m in _TIME_RE.finditer(t):
        if m.group(7):
            h, mm, tag = 0, 0, "자정"
        elif m.group(8):
            h, mm, tag = 12, 0, "정오"
        elif m.group(5):
            h, mm, tag = int(m.group(5)), int(m.group(6)), m.group(1)
            if h > 24 or mm > 59:
                continue
        else:
            h = int(m.group(2))
            mm = 30 if m.group(3) == "반" else int(m.group(4) or 0)
            tag = m.group(1)
            if h > 24 or mm > 59:
                continue
        if re.match(r"\s*월", t[m.end():m.end() + 2]):
            continue
        after = t[m.end():m.end() + 14]
        if tag in ("오후", "저녁", "밤") and h < 12:
            h += 12
        elif tag is None and 5 <= h <= 11 and not m.group(5):
            h += 12                      # 밤 서비스: 맨 숫자 5~11시는 저녁
        elif tag is None and h == 12 and not m.group(5):
            h = 24                       # 12시는 자정
        elif tag in ("밤", "새벽") and h == 12:
            h = 24 if tag == "밤" else 24
        kind = "home" if _HOME_CUE.match(after) else ("end" if _END_CUE.match(after) else "start")
        out.append({"h": h % 24, "m": mm, "kind": kind, "next_day": (h >= 24 or h < 5), "span": (m.start(), m.end())})
    return out


def _event_for(area: str | None, kind: str | None, venue: str | None, day, now):
    evs = data.events(area) if area else data.events()
    # 지난 행사는 고르지 않는다(#245): 오늘(KST, now 기준) 이후에 시작하는 행사만 후보. 오늘 것이 없으면 가장 가까운
    # 앞으로의 행사(아래 날짜순 정렬), 그것도 없으면 None → 호출부가 행사 없이(daily) 처리한다
    today = now.astimezone(geo.KST).date()
    evs = [e for e in evs if geo.parse_iso(e["start"]).astimezone(geo.KST).date() >= today]
    if venue:
        evs = [e for e in evs if e.get("venue_code") == venue] or evs
    if kind:
        evs = [e for e in evs if e.get("kind") == kind] or evs
    if day is not None:
        same = [e for e in evs if geo.parse_iso(e["start"]).date() == day]
        evs = same or evs
    if not evs:
        return None
    # 밤 동선 서비스: 저녁에 끝나는 행사(19시 이후 종료)를 낮 행사보다 먼저, 같은 날이면 관객이 많은 쪽
    night = [e for e in evs if geo.parse_iso(e["end"]).hour >= 19 or geo.parse_iso(e["end"]).hour < 4]
    evs = night or evs
    up = [e for e in evs if geo.parse_iso(e["end"]) >= now]
    return sorted(up or evs, key=lambda e: (e["start"][:10], -(e.get("expected_attendance") or 0), e["start"]))[0]


# 공연·경기를 보지 않는다는 말(#756). web/js/conditions.js NO_SHOW_RE 와 같은 뜻
NO_SHOW_RE = re.compile(r"(공연|콘서트|경기|행사|팬미팅)\s*(은|는|을|를)?\s*(안\s*봐|안\s*보|않|없|말고)|(공연|콘서트|경기|행사)\s*없이|no\s+(show|event|concert|game)", re.I)


_KANA = re.compile(r"[\u3040-\u30ff]")
_HAN = re.compile(r"[\u4e00-\u9fff]")
_ZH_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_CJK_PLACES = [("弘大入口", "홍대입구"), ("弘大", "홍대"), ("ホンデ", "홍대"), ("江南", "강남"), ("カンナム", "강남"), ("蚕室", "잠실"), ("蠶室", "잠실"),
               ("チャムシル", "잠실"), ("汝矣岛", "여의도"), ("汝矣島", "여의도"), ("ヨイド", "여의도"), ("明洞", "명동"), ("ミョンドン", "명동"),
               ("圣水", "성수"), ("聖水", "성수"), ("ソンス", "성수"), ("合井", "합정"), ("望远", "망원"), ("延南", "연남"), ("梨泰院", "이태원"),
               ("イテウォン", "이태원"), ("钟路", "종로"), ("鍾路", "종로"), ("首尔站", "서울역"), ("ソウル駅", "서울역"), ("奥林匹克公园", "올림픽공원"),
               ("オリンピック公園", "올림픽공원"), ("乐天世界", "롯데월드"), ("ロッテワールド", "롯데월드")]


def _cjk_lang(t: str) -> str | None:
    """일본어(가나가 있음) → 'ja', 한글 없이 한자 위주 → 'zh', 아니면 None."""
    if _KANA.search(t):
        return "ja"
    han = len(_HAN.findall(t))
    if han >= 2 and not re.search(r"[가-힣]", t):
        return "zh"
    return None


def _cjk_to_ko(t: str) -> str:
    """중국어·일본어의 인원·예산·시간·지명 표현을 한국어로 바꾼다. 모르는 말은 그대로 둔다(규칙이 읽지 못하면 다시 묻는다)."""
    def n(x: str) -> str:
        return str(_ZH_NUM.get(x, x))
    for a, b in _CJK_PLACES:
        t = t.replace(a, f" {b} ")
    t = re.sub(r"(?:万|萬)\s*(?:韩元|韓元|韩币|ウォン|won)", "만원", t, flags=re.I)
    t = re.sub(r"(?:韩元|韓元|韩币|ウォン)", "원", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:万|萬)", r"\1만", t)
    t = re.sub(r"每人|人均|每个人|一人あたり|1人あたり|一人当たり|ひとり(?:あたり)?|一人(?=\s*\d)", " 1인당 ", t)
    t = re.sub(r"一共|总共|總共|合计|合計|全部で|総額|总预算|总共预算|全部", " 총 ", t)
    t = re.sub(r"([一两二三四五六七八九十]|\d+)\s*(?:个人|個人|位|名|人)(?!民)", lambda m: f" {n(m.group(1))}명 ", t)
    t = re.sub(r"(一|二|三|四|五|\d+)\s*(?:个|個)?\s*(?:小时|小時|時間)", lambda m: f" {n(m.group(1))}시간 ", t)
    t = re.sub(r"(\d{1,2})\s*(?:点|點|時)(?:半)?", lambda m: f" {m.group(1)}시 ", t)
    t = re.sub(r"预算|預算|予算", " 예산 ", t)
    t = re.sub(r"不喝酒|お酒は飲まない|お酒なし", " 술 안 마셔요 ", t)
    return re.sub(r"\s+", " ", t).strip()


def parse_request(text: str, defaults: dict | None = None) -> dict:
    """규칙 기반 파서. defaults 의 값은 문장에서 못 찾은 필드에 쓴다(예: {"area":"jamsil","now":iso})."""
    d = dict(defaults or {})
    raw = str(text or "").strip()
    cjk = _cjk_lang(raw)              # 중국어·일본어 문장(사용성 시험 N15): 인원·예산·시간·지명을 한국어 표현으로 옮겨 같은 규칙으로 읽는다
    t = _cjk_to_ko(raw) if cjk else raw
    low = t.lower()
    matched: dict = {}
    now = geo.parse_iso(d["now"]) if d.get("now") else geo.now_kst()
    ascii_ratio = sum(1 for ch in t if ord(ch) < 128 and ch.isalpha()) / max(1, sum(1 for ch in t if ch.isalpha()))

    # ---- 귀가지
    home, home_name = None, None
    places = _find_places(t)
    for (a, b, name) in places:
        if HOME_AFTER.match(t[b:b + 8]) or HOME_BEFORE.search(t[max(0, a - 8):a]):
            home_name = name
            la, ln = GAZ[name]
            home = {"lat": la, "lng": ln, "name": name}
            matched["home"] = name
            break
    en_home = re.search(r"\b(?:home|going back|go back|heading) (?:to|in)\s+(\w+)|"
                        r"\b(?:i live in|i'm staying in|staying in|home is|based in)\s+(\w+)", low)
    if home is None and en_home:
        w = en_home.group(1) or en_home.group(2)
        if w in GAZ_EN:
            home_name = GAZ_EN[w]
            la, ln = GAZ[home_name]
            home = {"lat": la, "lng": ln, "name": home_name}
            matched["home"] = home_name

    # ---- 지역
    area = None
    scores = {}
    for aid, words in AREA_WORDS.items():
        for w in words:
            for m in re.finditer(re.escape(w.lower()), low):
                if home_name and any(a <= m.start() < b for (a, b, nm) in places if nm == home_name):
                    continue
                scores[aid] = scores.get(aid, 0) + 1
    if scores:
        area = max(sorted(scores), key=lambda k: scores[k])
        matched["area"] = area
    # 3개 지역 밖 지명(광화문·성수·종로구 …, #575): 그 자리를 중심으로 '서울 어디서나' 동선(area=auto + center, #226).
    # 귀가지로 읽은 지명은 빼고, 공연을 고르면 공연 지역이 우선이다(아래).
    center = None
    if area is None:
        for (_a, _b, name) in places:
            if name != home_name and name in GAZ:
                la, ln = GAZ[name]
                center = {"lat": la, "lng": ln, "name": name}
                matched["place"] = name
                break

    # ---- 모드
    mode = None
    low_ev = low.replace("경기도", "")   # '경기도 광명'의 '경기'는 경기(시합)가 아니다(#97)
    kind = next((k for k, ws in EVENT_KIND for w in ws if w in low_ev), None)
    if kind and NO_SHOW_RE.search(t):   # '공연 없이'·'공연은 안 봐요'는 행사 모드가 아니다(#756)
        kind = None
    if kind:
        mode = "event"
    elif any(w in low for w in FOREIGN_WORDS) or ascii_ratio > 0.8 or cjk:
        mode = "foreign"
    if mode:
        matched["mode"] = mode
    lang = cjk or ("en" if (ascii_ratio > 0.8 or "english" in low or "영어" in t) else d.get("lang", "ko"))
    if mode == "foreign" and "외국인" in t and ascii_ratio <= 0.8:
        lang = d.get("lang") or "en"

    # ---- 인원
    kids = _minors(t)
    tp = kids["rest"] if kids else t       # '아이 둘'의 '둘'을 일행 수로 읽지 않게 아이 수 낱말을 뺀다(#649)
    lowp = tp.lower()
    party = None
    # "5인 1인당 4만"(#97): 뒤에 'N인당'이 오면 인원. "1인 3만원"(뒤에 금액)은 1인당 예산이라 인원이 아니다
    m = re.search(r"(\d+)\s*명", tp) or re.search(r"(\d+)\s*인(?!\s*당)(?!\s*\d+\s*(?:만|천|,\d|\d{3}))(?!\s*[일이삼사오육칠팔구십]+만)(?!\s*(?:예산|가격|비용|금액|기준|씩|이상|이하|정도))", tp)
    if m and not re.match(r"\s*당", tp[m.end():m.end() + 2]):
        party = int(m.group(1))
    if party is None:
        for pat, n in [(r"혼자|혼밥|혼술|나 혼자|alone|solo|just me|by myself", 1), (r"둘이|두\s*명|커플|연인|데이트|for two|couple", 2),
                       (r"셋이|세\s*명", 3), (r"넷이|네\s*명", 4), (r"다섯\s*명|다섯이", 5), (r"여섯\s*명|여섯이", 6),
                       (r"회식|동아리|단체", 6)]:
            if re.search(pat, lowp):
                party = n
                break
    if party is None:
        m = re.search(r"\b(\d+)\s*(?:people|persons|pax|of us)\b", low)
        if m:
            party = int(m.group(1))
        else:   # 'two of us'·'three people'(N15)
            w = re.search(r"\b(two|three|four|five|six)\s+(?:of us|people|persons|friends)\b", low)
            if w:
                party = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}[w.group(1)]
    if party is None:   # 쉼표·끝에 홀로 쓴 "둘", "셋"(#97). '둘레길' 같은 낱말 속은 빼려고 앞뒤 구분자를 본다
        m = re.search(r"(?:^|[\s,])(둘|셋|넷|다섯)(?=$|[\s,.!?~])", tp)
        if m:
            party = {"둘": 2, "셋": 3, "넷": 4, "다섯": 5}[m.group(1)]
    if party is None and (re.search(r"(?<!들)친구\s*(?:랑|와|하고|만나|데리고|한테)|여자\s*친구|남자\s*친구|여친|남친", tp)
                          or re.search(r"\bme and (?:my|a) \w+|\bmy \w+ and i\b", low)):
        party = 2   # 나 + 친구 한 명(#97). '친구들'은 수를 모르니 넣지 않는다
    ages = _party_ages(t, party, kids)
    if ages:
        party = sum(ages.values())
        matched["party_ages"] = ages
    if party:
        matched["party_size"] = party
    party = int(max(1, min(12, party or d.get("party_size") or 2)))

    # ---- 예산
    budget = None
    m = re.search(r"(?:1\s*인\s*당?|인당|각자|1인당|per person|pp)\s*(?:예산|가격|비용|금액|기준)?\s*(?:은|는|이|가|으로)?\s*(?:약|대략)?\s*" + AMOUNT_RE, t)
    if m:
        budget = _amount(m.group(1))
    else:
        m = re.search(AMOUNT_RE, t)
        if m and ("원" in m.group(1) or "만" in m.group(1)):
            v = _amount(m.group(1))
            if v:
                total = re.search(r"총|합쳐|전체|다\s*해서|합계|in total|total|altogether|combined|for all of us", t[max(0, m.start() - 20):m.end() + 12], re.I)
                # '둘이 6만원'·'세 명이서 9만원'처럼 일행을 주어로 금액을 말하면 일행 전체 금액이다(#758, 사용성 시험 N05).
                # '1인·인당·각자'가 붙은 금액은 위에서 이미 1인 금액으로 읽었다
                group = re.search(r"(?:둘|셋|넷|다섯|두\s*명|세\s*명|네\s*명|\d+\s*명|우리|일행)\s*(?:이서|이서는|이|에서|이랑|끼리|가|은|는)?\s*(?:합쳐서?|같이|함께)?\s*(?:약|대략|한)?\s*$",
                                  t[max(0, m.start() - 12):m.start()])
                if (total or group) and party > 1:
                    budget = int(v / party)
                    matched["budget_total"] = v
                else:
                    budget = v
        m2 = re.search(r"(\d[\d,]*)\s*(?:krw|won)", low)
        if budget is None and m2:
            budget = int(m2.group(1).replace(",", ""))
            # 'budget of 100,000 won total'·'200,000 won for all of us'(N15): 일행 전체 금액
            if party > 1 and re.search(r"in total|total|altogether|combined|for all of us|for the group", low[max(0, m2.start() - 30):m2.end() + 20]) \
                    and not re.search(r"each|per person|a head|pp\b", low[max(0, m2.start() - 20):m2.end() + 20]):
                matched["budget_total"] = budget
                budget = int(budget / party)
    if budget:
        matched["budget_per_person"] = budget

    # ---- 시간(길이)
    dur = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*시간\s*(반)?", t)
    if m:
        dur = int(float(m.group(1)) * 60 + (30 if m.group(2) else 0))
    else:
        m = re.search(r"(한|두|세|네|다섯|여섯)\s*시간\s*(반)?", t)
        if m:
            dur = KNUM[m.group(1)] * 60 + (30 if m.group(2) else 0)
        else:
            m = re.search(r"(\d+)\s*분\s*(?:동안|정도)", t) or re.search(r"(\d+(?:\.\d+)?)\s*(?:hours|hrs|hour|h)\b", low)
            if m:
                v = float(m.group(1))
                dur = int(v if "분" in m.group(0) else v * 60)
    if "밤새" in t:
        dur = 360
    if dur:
        matched["duration_min"] = dur

    # ---- 성별
    gender = None
    if not re.search(r"여자\s*친구|남자\s*친구|여친|남친|커플|연인", t):
        if re.search(r"여자|여성|여자끼리|female|women|girls", low):
            gender = "F"
        elif re.search(r"남자|남성|male|men\b|guys", low):
            gender = "M"
    if gender:
        matched["gender"] = gender

    # ---- 취향
    prefs = []
    low_p = re.sub(r"(커피|차|티)\s*한\s*잔", r"\1", low)   # '커피 한잔'은 술이 아니다(#97)
    negated: set[str] = set()
    for p, ws in PREF_WORDS.items():
        pos, neg = _pref_hits(low_p, ws)
        if neg:
            negated.add(p)      # '술집은 빼고', '술 없는 간식'은 취향이 아니라 제외다(#649)
        elif pos:
            prefs.append(p)
    no_alcohol = "술" in negated or bool(NO_ALCOHOL_RE.search(low_p))
    if no_alcohol:
        prefs = [p for p in prefs if p != "술"]
        matched["no_alcohol"] = True
    if prefs:
        matched["prefs"] = prefs
    # ---- 하고 싶은 것(놀거리, #activities): 취향 설문 play 키로 넘긴다
    play = [k for k, pat in PLAY_WORDS if re.search(pat, low)]
    # '놀거리'·'즐길 거리'처럼 종류를 말하지 않으면 걷기 빼고 놀거리 전부(#575): 코스마다 놀거리 하나가 들어가게 한다
    if not play and re.search(r"놀\s*거리|놀\s*만한|놀\s*곳|즐길\s*거리|things to do", low):
        play = [k for k, _ in PLAY_WORDS if k != "walk"]
    if play:
        matched["play"] = play

    # ---- 날짜·시각
    day = None
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", t) or re.search(r"\b(\d{1,2})[/.](\d{1,2})\b", t)
    if m:
        try:
            day = now.replace(month=int(m.group(1)), day=int(m.group(2))).date()
            if day < now.date() - timedelta(days=60):
                day = day.replace(year=day.year + 1)
        except ValueError:
            day = None
    elif "내일" in t:
        day = (now + timedelta(days=1)).date()
    elif "오늘" in t:
        day = now.date()
    else:
        wd = {"월요일": 0, "화요일": 1, "수요일": 2, "목요일": 3, "금요일": 4, "토요일": 5, "일요일": 6}
        for w, i in wd.items():
            if w in t:
                day = (now + timedelta(days=(i - now.weekday()) % 7)).date()
                break
    hour = hb = None              # 시작 시각 / 귀가(·종료) 마감(#649)
    hb_kind = None
    tm = _times(t)
    starts = [x for x in tm if x["kind"] == "start"]
    ends = [x for x in tm if x["kind"] != "start"]
    if starts:
        hour = (starts[0]["h"], starts[0]["m"])
        matched["time"] = f"{hour[0]:02d}:{hour[1]:02d}"
    if ends:
        hb = ends[0]
        hb_kind = hb["kind"]
        matched["home_by" if hb_kind == "home" else "end_time"] = f"{hb['h']:02d}:{hb['m']:02d}"

    # ---- 행사
    event_id = None
    venue = next((v for w, v in VENUE_WORDS.items() if w in low), None) if mode == "event" else None
    if mode == "event":
        ev = _event_for(area or d.get("area"), kind, venue, day, now)
        if ev:
            event_id = ev["id"]
            area = area or ev.get("area")
            matched["event_id"] = event_id
        else:
            mode = "daily"
    if area is None and center is not None and not event_id:
        area = "auto"
    else:
        center = None
        area = area or d.get("area") or "jamsil"
        try:
            data.area(area)
        except KeyError:
            area = "jamsil"
    mode = mode or d.get("mode") or "daily"

    if mode == "event" and event_id:
        start = data.event(event_id)["end"]
        st = geo.parse_iso(start)
    else:
        base_day = day or now.date()
        h, mi = hour if hour else (21, 0)
        st = now.replace(year=base_day.year, month=base_day.month, day=base_day.day, hour=h, minute=mi, second=0,
                         microsecond=0)
        if hour and hour[0] < 5:
            st += timedelta(days=1)
        start = geo.iso(st)
    home_by_iso = None
    if hb:
        base_day = st.date() if hour or (mode == "event" and event_id) else (day or now.date())
        hb_dt = st.replace(year=base_day.year, month=base_day.month, day=base_day.day, hour=hb["h"], minute=hb["m"])
        if hb["h"] < 5:
            hb_dt += timedelta(days=1)
        if hb_dt <= st:
            hb_dt += timedelta(days=1)
        travel = 30 if hb_kind == "home" else 0     # 귀가 마감이면 집까지 이동 30분(가정)은 코스에서 뺀다
        if hb_kind == "home":
            home_by_iso = geo.iso(hb_dt)
        if not dur:
            avail = int((hb_dt - st).total_seconds() // 60)
            if avail < 60 + travel + 30 and not hour and not (mode == "event" and event_id):
                st = max(now.replace(second=0, microsecond=0), hb_dt - timedelta(minutes=150 + travel))   # 시작을 안 말했고 마감이 코앞이면 일찍 시작
                start = geo.iso(st)
                avail = int((hb_dt - st).total_seconds() // 60)
            dur = max(60, min(480, avail - travel))
            matched["duration_min"] = dur
            matched["time"] = matched.get("time") or f"{st.hour:02d}:{st.minute:02d}"

    req = {"area": area, "mode": mode, "event_id": event_id, "start": start,
           "duration_min": int(dur or d.get("duration_min") or 180),
           "party_size": party, "budget_per_person": int(budget or d.get("budget_per_person") or 50000),
           "prefs": prefs or list(d.get("prefs") or []), "home": home or d.get("home"),
           "gender": gender or d.get("gender"), "lang": lang}
    if play:
        req["taste"] = {"play": play}
    if ages:
        req["party_ages"] = ages
    if no_alcohol:
        req["no_alcohol"] = True      # 엔진이 술 중심 가게(kind=bar)를 후보에서 뺀다(engine.party)
    if home_by_iso:
        req["home_by"] = home_by_iso  # 귀가 마감. 시작 시각(start)과 따로 둔다
    if center:
        req["center"] = center
    # 늦은 귀가를 직접 고른 경우만 막차 가드레일을 끈다
    if re.search(r"막차\s*(?:상관\s*없|신경\s*안|놓쳐도|끊겨도|무시)|첫차|밤새|택시\s*타고\s*갈|late is ok|after the last train", low):
        req["late_ok"] = True
        matched["late_ok"] = True
    elif d.get("late_ok"):
        req["late_ok"] = True
    matched_area_src = "text" if ("area" in matched or "place" in matched) else ("event" if event_id else ("default" if d.get("area") else "fallback"))
    req["home_name"] = home_name or (req["home"] or {}).get("name")
    req["parsed"] = {"matched": matched, "confidence": round(min(1.0, 0.2 + 0.1 * len(matched)), 2),
                     "parser": "rule-ko-v1", "llm": False, "area_source": matched_area_src}
    # 비용·지연 때문에 키가 있어도 기본은 끈다. NCHALO_NLP_LLM=1 일 때만 보강(대화형 컨시어지는 server/ai.py 가 따로 처리).
    if (os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("NCHALO_NLP_LLM") == "1"
            and d.get("use_llm", True)):
        req = _llm_refine(t, req)
    return req


# ---------------------------------------------------------------- LLM 보강 훅 (기본 꺼짐)
LLM_MODEL = os.environ.get("NCHALO_NLP_MODEL", "claude-haiku-5-5")
PLAY_WORDS = [("karaoke", r"노래방|코노|코인\s*노래|karaoke"), ("boardgame", r"보드\s*게임|board\s*game"), ("escape", r"방탈출|escape\s*room"),
              ("game", r"오락실|인형\s*뽑기|arcade"), ("bowling", r"볼링|당구|포켓볼|bowling|billiard"),
              ("photo", r"인생\s*네\s*컷|포토\s*부스|셀프\s*사진|photo\s*booth"), ("cinema", r"영화|movie|cinema"),
              ("exhibit", r"전시|팝업|exhibition|pop-?up"), ("walk", r"야경\s*산책|한강\s*산책|night\s*walk"),
              ("climbing", r"클라이밍|볼더링|암벽|climbing"), ("vr", r"(?<![a-z])vr(?![a-z])|브이알|가상\s*현실"), ("screen_baseball", r"스크린\s*야구|배팅\s*연습"),
              ("craft", r"공방|원데이\s*클래스|도예|craft\s*class"), ("pingpong", r"탁구|ping\s*pong|table\s*tennis")]
_LLM_FIELDS = ("area", "mode", "duration_min", "party_size", "budget_per_person", "prefs", "gender", "home_name")


def _llm_refine(text: str, req: dict) -> dict:
    """규칙이 못 채운 필드만 Claude 로 보강. 실패하면 req 그대로."""
    missing = [f for f in _LLM_FIELDS if f not in req["parsed"]["matched"] and f != "home_name"]
    if "home" not in req["parsed"]["matched"]:
        missing.append("home_name")
    if not missing:
        return req
    prompt = (
        "다음 한국어 야간 외출 요청에서 값을 뽑아 JSON 객체 하나만 답하세요. 확실하지 않은 키는 빼세요.\n"
        f"키: {', '.join(missing)}\n"
        "area 는 jamsil|mapo|yeouido, mode 는 event|daily|foreign, gender 는 F|M, prefs 는 "
        "[야경,조용,술,디저트,카페,맛집,노포,산책] 중에서, home_name 은 귀가 동네(동·구 이름).\n"
        f"요청: {text}")
    body = {"model": LLM_MODEL, "max_tokens": 1024, "output_config": {"effort": "low"},
            "messages": [{"role": "user", "content": prompt}]}
    try:
        try:
            import anthropic  # 공식 SDK 가 있으면 사용
            client = anthropic.Anthropic(timeout=8.0, max_retries=1)
            msg = client.messages.create(**body)
            if getattr(msg, "stop_reason", None) == "refusal":
                return req
            out = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        except ImportError:
            import httpx  # SDK 가 없을 때만 HTTP 로 직접 호출
            r = httpx.post("https://api.anthropic.com/v1/messages", json=body, timeout=8.0,
                           headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                                    "anthropic-version": "2023-06-01", "content-type": "application/json"})
            r.raise_for_status()
            j = r.json()
            if j.get("stop_reason") == "refusal":
                return req
            out = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        m = re.search(r"\{.*\}", out, re.S)
        got = json.loads(m.group(0)) if m else {}
    except Exception:
        return req
    if not isinstance(got, dict):
        return req
    req = dict(req)
    if got.get("area") in ("jamsil", "mapo", "yeouido") and "area" in missing:
        req["area"] = got["area"]
    if got.get("mode") in ("event", "daily", "foreign") and "mode" in missing:
        req["mode"] = got["mode"] if got["mode"] != "event" or req.get("event_id") else req["mode"]
    for f in ("duration_min", "party_size", "budget_per_person"):
        if f in missing and isinstance(got.get(f), (int, float)) and got[f] > 0:
            req[f] = int(got[f])
    if "prefs" in missing and isinstance(got.get("prefs"), list):
        req["prefs"] = [p for p in got["prefs"] if p in PREF_WORDS]
    if "gender" in missing and got.get("gender") in ("F", "M"):
        req["gender"] = got["gender"]
    hn = got.get("home_name")
    if "home_name" in missing and isinstance(hn, str):
        key = hn if hn in GAZ else (hn[:-1] if hn[:-1] in GAZ else None)
        if key:
            req["home"] = {"lat": GAZ[key][0], "lng": GAZ[key][1], "name": key}
            req["home_name"] = key
    req["parsed"] = dict(req["parsed"], llm=True, llm_model=LLM_MODEL)
    return req
