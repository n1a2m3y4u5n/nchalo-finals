"""취향 설문(#471)이 고른 보기를 가게 자료에 맞추는 곳.

요청의 `taste` = {eat, drink, mood, avoid: [보기 키], walk: little|lots|taxi}. 키 목록은 server/taste.py 와 같고,
여기서는 가게의 업종(biz)·종류(kind)·상호(name)로 맞는지만 본다. 자료에 없는 보기를 만들지 않는다.

- 원하는 것(eat·drink·mood): 맞는 가게의 효용을 올리고, 한 상권에서 먼저 뽑는다.
- 피하는 것(avoid, 술 안 마셔요): 맞는 가게를 후보에서 뺀다(미성년 동행의 술집 제외와 같은 자리).
- 줄 서는 곳 피하기: 혼잡 감점을 키운다. 택시도 괜찮아요: 이동 시간 감점을 줄인다.
- 기존 어휘(술·디저트·카페·맛집·노포·야경·산책·조용)로 풀리는 보기는 engine_prefs 가 그 말을 돌려줘 PREF_KINDS 가 그대로 쓴다.
"""
from __future__ import annotations

import re

from . import activities

EAT, DRINK, MOOD, AVOID, PLAY = "eat", "drink", "mood", "avoid", "play"
WALKS = ("little", "lots", "taxi")

_MEAT = ("고기", "삼겹", "갈비", "구이", "곱창", "막창", "족발", "보쌈", "한우", "숯불", "불고기", "닭갈비", "돼지", "육전")
_SEA = ("횟", "회", "초밥", "스시", "해물", "낙지", "조개", "새우", "굴", "생선", "수산", "아구", "꽃게", "조개")
_RAW = ("횟", "회", "초밥", "스시", "육회", "사시미", "포케", "생선회")
_SPICY = ("마라", "불닭", "닭발", "떡볶이", "짬뽕", "낙지", "엽기", "매운", "불족", "쭈꾸미", "주꾸미", "신전", "청양")
_LOUD = ("호프", "포차", "대포", "소주방", "라이브")

# 키 -> (종류 kind, 업종 biz, 상호에 들어가는 말). 셋 중 하나라도 맞으면 맞는 가게.
GROUPS: dict[str, dict] = {
    # 먹고 싶은 것
    "korean": {"kind": (), "biz": ("한식", "탕류(보신용)", "일반조리판매"), "words": ()},
    "meat": {"kind": (), "biz": ("식육(숯불구이)",), "words": _MEAT},
    "seafood": {"kind": (), "biz": ("횟집", "복어취급"), "words": _SEA},
    "japanese": {"kind": (), "biz": ("일식",), "words": ("스시", "초밥", "우동", "라멘", "돈까스", "돈가스", "이자카야", "사케")},
    "chinese": {"kind": (), "biz": ("중국식",), "words": ("마라", "짬뽕", "짜장", "훠궈", "반점", "중화")},
    "western": {"kind": (), "biz": ("경양식",), "words": ("파스타", "스테이크", "이탈리", "비스트로", "브런치")},
    "bunsik": {"kind": (), "biz": ("분식", "김밥(도시락)"), "words": ("떡볶이", "김밥", "순대")},
    "chicken": {"kind": (), "biz": ("통닭(치킨)", "호프/통닭"), "words": ("치킨", "통닭", "호프")},
    "pizzaburger": {"kind": (), "biz": ("패스트푸드",), "words": ("피자", "버거", "pizza", "burger")},
    "asian": {"kind": (), "biz": ("외국음식전문점(인도,태국등)",), "words": ("쌀국수", "태국", "인도", "커리", "베트남", "마라", "훠궈")},
    "dessert": {"kind": ("dessert",), "biz": (), "words": ()},
    "cafe": {"kind": ("cafe",), "biz": (), "words": ()},
    "bakery": {"kind": (), "biz": ("과자점", "떡카페"), "words": ("베이커리", "빵", "제과", "bakery", "도넛", "케이크", "마카롱")},
    # 마실 것(술 안 마셔요·가볍게·제대로는 종류가 아니라 양이라 아래 따로)
    "wine": {"kind": (), "biz": (), "words": ("와인", "wine", "비스트로")},
    "cocktail": {"kind": (), "biz": (), "words": ("칵테일", "cocktail", "바(bar)", "펍")},
    "beer": {"kind": (), "biz": ("호프/통닭",), "words": ("맥주", "호프", "비어", "브루", "beer", "생맥")},
    "soju": {"kind": (), "biz": ("정종/대포집/소주방",), "words": ("소주", "포차", "대포", "주점", "이자카야")},
    "highball": {"kind": (), "biz": (), "words": ("하이볼", "위스키", "whisky", "싱글몰트", "사케")},
    "traditional": {"kind": (), "biz": ("전통찻집",), "words": ("막걸리", "전통주", "동동주", "주막", "정종")},
    # 분위기(조용·대화·노포·루프탑은 기존 말로도 풀린다)
    "lively": {"kind": (), "biz": ("호프/통닭", "정종/대포집/소주방", "라이브카페", "감성주점"), "words": _LOUD + ("파티",)},
    "emotional": {"kind": (), "biz": ("감성주점", "라이브카페", "전통찻집", "떡카페"), "words": ("감성", "무드", "레트로", "루프탑")},
    "oldschool": {"kind": (), "biz": (), "words": ("국밥", "순대", "노포", "칼국수", "곱창", "보쌈", "생선", "냉면", "설렁탕", "해장", "족발", "백반")},
    "rooftop": {"kind": (), "biz": (), "words": ("루프탑", "테라스", "가든", "옥상", "야외", "rooftop")},
    "solo": {"kind": (), "biz": ("분식", "김밥(도시락)", "패스트푸드", "커피숍", "다방"), "words": ("국밥", "우동", "라멘", "칼국수", "돈까스", "돈가스", "김밥")},
    # 피하고 싶은 것(술집·줄 서는 곳은 따로)
    "spicy": {"kind": (), "biz": (), "words": _SPICY},
    "raw": {"kind": (), "biz": ("횟집",), "words": _RAW},
}
# 보기 키 -> 위 GROUPS 키(피하는 쪽 이름이 같은 말을 쓴다)
AVOID_GROUP = {"spicy": "spicy", "seafood": "seafood", "raw": "raw", "meat": "meat"}
DRINK_TYPES = ("wine", "cocktail", "beer", "soju", "highball", "traditional")
ALL_KEYS = {
    EAT: ("korean", "meat", "seafood", "japanese", "chinese", "western", "bunsik", "chicken", "pizzaburger", "asian", "dessert", "cafe", "bakery"),
    DRINK: ("none", "light", "full") + DRINK_TYPES,
    MOOD: ("quiet", "talk", "lively", "emotional", "oldschool", "rooftop", "solo"),
    AVOID: ("spicy", "seafood", "raw", "meat", "pub", "queue", "karaoke", "activity"),
    # 하고 싶은 것(#activities): 노래방·보드게임·방탈출·오락실·볼링·사진·영화·야경 산책·전시·팝업
    PLAY: activities.PLAY_KEYS,
}
# 먹고 싶은 것 -> 기존 엔진 말(PREF_KINDS): 식당 종류는 맛집, 디저트·베이커리는 디저트, 카페는 카페
_EAT_PREF = {"korean": "맛집", "meat": "맛집", "seafood": "맛집", "japanese": "맛집", "chinese": "맛집", "western": "맛집", "bunsik": "맛집",
             "pizzaburger": "맛집", "asian": "맛집", "chicken": "술", "dessert": "디저트", "bakery": "디저트", "cafe": "카페"}
_MOOD_PREF = {"quiet": ("조용",), "talk": ("조용",), "oldschool": ("노포",), "rooftop": ("야경", "산책")}
BONUS = 0.9          # 원하는 보기에 맞는 가게
LEVEL_BONUS = 0.5    # 마실 것 종류(맞는 술집)
AVOID_PENALTY = 2.5  # 후보에서 빠지지 않은 경로에서도 피하는 가게는 크게 감점


def norm(raw) -> dict | None:
    """요청의 taste 를 알려진 키만 남긴 모양으로. 비었으면 None."""
    if not isinstance(raw, dict):
        return None
    out: dict = {}
    for grp, keys in ALL_KEYS.items():
        vals = raw.get(grp)
        if isinstance(vals, (list, tuple)):
            got = [k for k in dict.fromkeys(str(v) for v in vals) if k in keys]
            if got:
                out[grp] = got
    if raw.get("walk") in WALKS:
        out["walk"] = raw["walk"]
    # 마신다고 한 종류가 있는데 안 마신다고도 했으면 안 마신다가 이긴다(보기 쪽에서도 서로 지우지만 한 번 더)
    if "none" in out.get(DRINK, ()):
        out[DRINK] = ["none"]
    return out or None


def engine_prefs(taste: dict | None) -> list[str]:
    """taste 로 풀리는 기존 엔진 말(순서·중복 없이). q["prefs"] 에 더한다."""
    if not taste:
        return []
    out: list[str] = []
    avoid = set(taste.get(AVOID, ()))
    for k in taste.get(EAT, ()):
        if k in avoid and k in ("seafood", "meat"):
            continue
        if k in _EAT_PREF:
            out.append(_EAT_PREF[k])
    for k in taste.get(MOOD, ()):
        out.extend(_MOOD_PREF.get(k, ()))
    d = set(taste.get(DRINK, ()))
    if not d & {"none"} and (d & {"full", *DRINK_TYPES}):
        out.append("술")
    if taste.get("walk") == "lots":
        out.append("산책")
    if "pub" in avoid or "none" in d:
        out = [p for p in out if p != "술"]
    return list(dict.fromkeys(out))


_FOOD_ONLY = {"korean", "meat", "seafood", "japanese", "chinese", "western", "bunsik", "pizzaburger", "asian", "spicy", "raw"}


def _has(poi: dict, grp: str) -> bool:
    g = GROUPS[grp]
    kind = poi.get("poi_kind") or poi.get("kind")
    if kind in g["kind"]:
        return True
    biz = str(poi.get("biz") or "")
    if biz and biz in g["biz"]:
        return True
    if grp in _FOOD_ONLY and kind not in ("restaurant", "bar"):
        return False                       # 카페 상호에 '갈비'가 들어가도 고깃집이 아니다
    name = str(poi.get("name") or "").lower()
    return any(w.lower() in name for w in g["words"] if w) and not _ban(name, grp)


def _ban(name: str, grp: str) -> bool:
    """짧은 말('회')이 엉뚱한 이름('회관', '협회')에 걸리지 않게."""
    if grp in ("seafood", "raw"):
        return bool(re.search(r"회(관|사|의|원|장|계)|협회|사회|교회", name)) and not re.search(r"횟|초밥|스시|생선", name)
    return False


def _wanted_groups(taste: dict) -> list[str]:
    a = set(taste.get(AVOID, ()))
    out = [k for k in taste.get(EAT, ()) if not (k in a and k in AVOID_GROUP)]
    out += [k for k in taste.get(DRINK, ()) if k in DRINK_TYPES]
    out += [k for k in taste.get(MOOD, ()) if k in GROUPS]
    return out


def _avoided(poi: dict, taste: dict) -> bool:
    kind = poi.get("poi_kind") or poi.get("kind")
    a = set(taste.get(AVOID, ()))
    d = set(taste.get(DRINK, ()))
    if kind == "bar" and ("pub" in a or "none" in d):
        return True
    if kind == "karaoke" and "karaoke" in a:
        return True
    if activities.is_activity(kind) and "activity" in a and kind not in play_kinds_of(taste):
        return True                        # 놀거리는 빼 주세요(직접 고른 하고 싶은 것은 남긴다)
    return any(_has(poi, AVOID_GROUP[k]) for k in a if k in AVOID_GROUP)


def play_kinds_of(taste: dict | None) -> set[str]:
    if not taste:
        return set()
    out: set[str] = set()
    for k in taste.get(PLAY, ()):
        out.update(activities.PLAY_KINDS.get(k, ()))
    return out


def play_kinds(q: dict) -> set[str]:
    """하고 싶은 것으로 고른 놀거리 종류(karaoke, boardgame, ...)."""
    return play_kinds_of(q.get("taste"))


def no_activity(q: dict) -> bool:
    """놀거리를 섞지 말라고 했는지(피하고 싶은 것: 놀거리)."""
    t = q.get("taste")
    return bool(t) and "activity" in t.get(AVOID, ()) and not play_kinds(q)


def drop(q: dict, pois: list[dict]) -> list[dict]:
    """피하는 가게를 후보에서 뺀다. 피할 게 없으면 그대로."""
    t = q.get("taste")
    if not t or not (t.get(AVOID) or "none" in t.get(DRINK, ())):
        return pois
    return [p for p in pois if not _avoided(p, t)]


def matches_want(q: dict, poi: dict) -> bool:
    t = q.get("taste")
    if t and (poi.get("poi_kind") or poi.get("kind")) in play_kinds_of(t):
        return True
    return bool(t) and any(_has(poi, g) for g in _wanted_groups(t))


def want_kinds(q: dict) -> set[str]:
    """원하는 보기가 가리키는 가게 종류(상권에서 두 곳까지 뽑는 대상)."""
    t = q.get("taste")
    if not t:
        return set()
    kinds: set[str] = set(play_kinds_of(t))
    for g in _wanted_groups(t):
        kinds.update(GROUPS[g]["kind"])
        if g in _EAT_PREF and _EAT_PREF[g] == "맛집":
            kinds.add("restaurant")
    return kinds


def util_adjust(q: dict, node: dict) -> float:
    t = q.get("taste")
    if not t:
        return 0.0
    u = 0.0
    kind = node.get("poi_kind")
    if kind is None:
        return 0.0
    if any(_has(node, g) for g in _wanted_groups(t) if g not in DRINK_TYPES) or kind in play_kinds_of(t):
        u += BONUS
    if kind == "bar" and "none" not in t.get(DRINK, ()) and any(_has(node, g) for g in t.get(DRINK, ()) if g in DRINK_TYPES):
        u += LEVEL_BONUS
    if kind == "bar" and "light" in t.get(DRINK, ()) and "full" not in t.get(DRINK, ()):
        u -= 0.2          # 가볍게 한두 잔: 술집이 길어지지 않게 한 곳만 거치는 정도
    if "talk" in t.get(MOOD, ()):
        u += 0.2 if kind in ("restaurant", "cafe", "dessert") else (-0.2 if _has(node, "lively") else 0.0)
    if _avoided(node, t):
        u -= AVOID_PENALTY
    return u


def lam_factor(q: dict) -> float:
    """혼잡 감점(λ) 배율. 줄 서는 곳을 피하고 싶다면 붐비는 상권을 더 깎는다."""
    t = q.get("taste")
    return 1.6 if t and "queue" in t.get(AVOID, ()) else 1.0


def tau_factor(q: dict) -> float:
    """이동 시간 감점(τ) 배율. 택시도 괜찮다면 먼 곳도 덜 깎는다."""
    t = q.get("taste")
    return 0.5 if t and t.get("walk") == "taxi" else 1.0
