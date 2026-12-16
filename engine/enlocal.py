"""lang=en 패키지 후처리(#93): 엔진이 한국어로 만든 표시 문구를 영어로 바꾼다.

한국어 출력과 필드 이름은 바꾸지 않는다. 키 `name_ko`·`title_ko`(원문 보존용)는 건드리지 않고,
고정 어휘는 사전, 숫자가 낀 정형 문장은 정규식 틀, 나머지 지명은 textutil.to_english(사전 + 로마자)로 옮긴다.
"""
from __future__ import annotations

import copy
import re

from . import textutil

HANGUL = re.compile(r"[가-힣]")
_RUN = re.compile(r"[가-힣][가-힣0-9·]*")
KEEP_KEYS = {"name_ko", "title_ko"}

PHRASES = {
    "여유": "Relaxed", "보통": "Moderate", "약간 붐빔": "Fairly busy", "붐빔": "Crowded",
    "균형": "Balanced", "한적": "Quiet", "골목 깊이": "Deep alleys",
    "골목상권": "Alley district", "전통시장": "Traditional market", "발달상권": "Developed district",
    "관광특구": "Tourist zone", "중형": "Mid-size taxi", "대형": "Large van",
    "같은 성별 중형": "Same-gender mid-size taxi", "혼성·대형(6인승) — 요금 가정치": "Mixed-gender large van (6 seats), fare is an assumption",
    "북쪽": "North", "북동쪽": "Northeast", "동쪽": "East", "남동쪽": "Southeast", "남쪽": "South", "남서쪽": "Southwest",
    "서쪽": "West", "북서쪽": "Northwest", "주말·공휴일": "Weekends & holidays", "평일": "Weekdays",
    "제휴·정책 지원": "Partner / policy support", "제휴": "Partner", "포함": "Included", "ESG 스폰서": "ESG sponsor",
    "서비스 이용료": "Service fee", "따릉이 1시간권": "Ttareungyi 1-hour pass",
    "지하철 물품보관함": "Subway locker", "코스 설계·안전 안내": "Course design & safety guide",
    "플로깅 반납 보상": "Plogging return reward",
    "가격·할인율은 설명용 가정치": "Prices and discount rates are illustrative assumptions",
    "혼잡도는 예측 모델 값(실측 아님)": "Congestion is a model forecast (not measured)",
    "이동 시간은 직선거리×1.3 근사": "Travel time is estimated as straight-line distance x 1.3",
    "도보 구간은 OpenStreetMap 실제 보행 경로 기준(시속 4.5km), 그 밖의 이동은 직선거리×1.3 근사":
        "Walking legs follow real OpenStreetMap pedestrian routes (4.5 km/h); other travel is straight-line distance x 1.3",
    "출발": "Start",
}

_TEMPLATES = [
    (re.compile(r"^가게 (\d+)%$"), r"Shop-funded \1%"),
    (re.compile(r"^외식 10업종 21~24시 매출\(OA-15572\) 분기 ([\d.]+)백만 원 — 하한 (\d+)백만 원 미만\(밤에 문 연 가게 근거 없음\)$"),
     r"Dining sales 21-24h (OA-15572): \1 million KRW per quarter, below the \2 million KRW floor (no evidence of shops open at night)"),
    (re.compile(r"^전체 업종 21~24시 매출\(외식 자료 없음\) 분기 ([\d.]+)백만 원 — 하한 (\d+)백만 원 미만\(밤에 문 연 가게 근거 없음\)$"),
     r"All-sector sales 21-24h (no dining data): \1 million KRW per quarter, below the \2 million KRW floor (no evidence of shops open at night)"),
]

_KIND_EN = {"restaurant": "Restaurant", "bar": "Pub", "pub": "Pub", "cafe": "Cafe", "dessert": "Dessert shop",
            "bakery": "Bakery", "karaoke": "Karaoke", "game": "Arcade", "culture": "Culture space"}


def kind_en(kind) -> str:
    return _KIND_EN.get(str(kind or ""), "Shop")


def tr(s: str) -> str:
    """한국어 표시 문자열 하나를 영어로. 한글이 없으면 그대로."""
    if not isinstance(s, str) or not HANGUL.search(s):
        return s
    if s in PHRASES:
        return PHRASES[s]
    for pat, rep in _TEMPLATES:
        m = pat.match(s)
        if m and rep:
            return pat.sub(rep, s)
    m = re.match(r"^(.+?)역 \(짐 보관\)$", s)
    if m:
        return f"{textutil.romanize_word(m.group(1))} Stn. (lockers)"
    m = re.match(r"^([\d.]+)km (플로깅 )?러닝 코스$", s)
    if m:
        return f"{m.group(1)} km {'plogging ' if m.group(2) else ''}run"
    if "(가상)" in s:
        s = re.sub(r"(\S*)\(가상\)", lambda m: m.group(1) + " (virtual)", s).replace("  ", " ")
    if re.fullmatch(r"[가-힣0-9\s·()\-]+", s):   # 이름만 있는 문자열
        return textutil.to_english(s.replace(" (virtual)", "")) + (" (virtual)" if "(virtual)" in s else "")
    return _RUN.sub(lambda m: PHRASES.get(m.group(0)) or textutil.to_english(m.group(0)), s)


def _walk(o, key=None):
    if isinstance(o, dict):
        return {k: (v if k in KEEP_KEYS else _walk(v, k)) for k, v in o.items()}
    if isinstance(o, list):
        return [_walk(v, key) for v in o]
    if isinstance(o, str):
        return tr(o)
    return o


def localize_package(pkg: dict) -> dict:
    """lang=en 패키지의 남은 한글 표시값을 영어로 바꾼 사본. why 는 why_en 이 있으면 그것을 쓴다."""
    p = copy.deepcopy(pkg)
    disp = p.get("dispersion")
    if isinstance(disp, dict) and disp.get("why_en"):
        disp["why"] = disp["why_en"]
    return _walk(p)


def localize_packages(packages: list[dict]) -> list[dict]:
    return [localize_package(p) if isinstance(p, dict) else p for p in packages]
