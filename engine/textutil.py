"""외국인 모드용 영문 표기 도우미: 자주 쓰는 지명 사전 + 국어의 로마자 표기법(간이) 음절 변환."""
from __future__ import annotations

_CHO = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_JUNG = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi",
         "yu", "eu", "ui", "i"]
_JONG = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t",
         "ng", "t", "t", "k", "t", "p", "t"]

WORDS = {
    "롯데월드타워": "Lotte World Tower", "롯데월드": "Lotte World",
    "먹자골목": "Food Alley", "골목": "Alley", "전통시장": "Traditional Market", "시장": "Market",
    "관광특구": "Special Tourist Zone", "카페거리": "Cafe Street", "역": "Station", "호수": "Lake",
    "롯데월드몰": "Lotte World Mall", "송리단길": "Songridan-gil", "호수단길": "Hosudan-gil", "석촌호수": "Seokchon Lake",
    "잠실새내": "Jamsilsaenae", "종합운동장": "Sports Complex", "올림픽공원": "Olympic Park", "남문": "South Gate",
    "동호길": "East Lake Road", "이자카야": "Izakaya", "포차": "Pocha (street pub)", "와인바": "Wine Bar",
    "하이볼바": "Highball Bar", "수제맥주": "Craft Beer", "막걸리집": "Makgeolli Pub", "LP바": "LP Bar",
    "통닭호프": "Fried Chicken & Beer", "고깃집": "Korean BBQ", "국밥": "Gukbap (rice soup)", "닭갈비": "Dakgalbi",
    "파스타": "Pasta", "스시": "Sushi", "쌀국수": "Pho", "보쌈": "Bossam", "칼국수": "Kalguksu", "곱창": "Gopchang",
    "돈카츠": "Tonkatsu", "마라탕": "Malatang", "떡볶이": "Tteokbokki", "노포": "Old-school", "순대국": "Sundae-guk",
    "생선구이": "Grilled Fish", "로스터리": "Roastery", "커피": "Coffee", "티하우스": "Tea House", "북카페": "Book Cafe",
    "베이커리": "Bakery", "케이크": "Cake", "젤라또": "Gelato", "크로플": "Croffle", "빙수": "Bingsu",
}


_NEAR = {"옆": "(near)", "앞": "(front)", "건너편": "(opposite)", "맞은편": "(opposite)", "뒤": "(behind)"}


def romanize_word(s: str) -> str:
    out = []
    for ch in s:
        c = ord(ch)
        if 0xAC00 <= c <= 0xD7A3:
            c -= 0xAC00
            cho, jung, jong = c // 588, (c % 588) // 28, c % 28
            out.append(_CHO[cho] + _JUNG[jung] + _JONG[jong])
        else:
            out.append(ch)
    w = "".join(out)
    return w[:1].upper() + w[1:] if w else w


def to_english(name: str) -> str:
    """'송리단길 달빛 이자카야' → 'Songridan-gil Dalbit Izakaya' (사전 우선, 나머지는 로마자)."""
    import re
    if not name:
        return name
    m = re.match(r"^(.+?)역\s*(\d+)번\s*(?:출구)?(.*)$", str(name))
    if m:
        return f"{to_english(m.group(1))} Station Exit {m.group(2)}" + (f" {to_english(m.group(3).strip())}"
                                                                          if m.group(3).strip() else "")
    parts = []
    for tok in str(name).replace("·", " · ").split():
        if tok in _NEAR:   # 따릉이 대여소 이름의 '옆·앞·건너편' (#bug: "310dong Yeop")
            parts.append(_NEAR[tok])
            continue
        b = re.match(r"^(.*?)(\d+)동$", tok)   # 아파트 '310동' → 'Bldg 310'
        if b:
            parts.append(((to_english(b.group(1)) + " ") if b.group(1) else "") + f"Bldg {b.group(2)}")
            continue
        if tok in WORDS:
            parts.append(WORDS[tok])
            continue
        hit = None
        for k in sorted(WORDS, key=len, reverse=True):
            if tok.endswith(k) and len(tok) > len(k):
                hit = romanize_word(tok[: -len(k)]) + " " + WORDS[k]
                break
        parts.append(hit or romanize_word(tok))
    return " ".join(parts).replace(" · ", " · ")


def fmt_dur(minutes) -> str:
    """분 -> 길이 표기(사용자에게 보이는 글). 59 -> '59분', 64 -> '1시간 4분', 120 -> '2시간'. 시각에는 쓰지 않는다."""
    t = int(round(float(minutes)))
    sign, a = ("-", -t) if t < 0 else ("", t)
    h, m = divmod(a, 60)
    if not h:
        return f"{sign}{m}분"
    return f"{sign}{h}시간" + (f" {m}분" if m else "")
