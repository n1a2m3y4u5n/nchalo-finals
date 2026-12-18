"""보이는 코스 다양성: 한 번의 추천(1안~5안) 안에서 같은 뼈대·같은 첫 종류가 되풀이되지 않게 하고 놀거리를 고루 섞는다.

router.plan_packages·basicplan.plan 이 안을 하나씩 만들 때마다 begin → (orienteer 가 score 를 _evaluate 점수에 더함) → note 순서로 부른다.
가격은 건드리지 않는다. 영업시간·미성년 22시·막차 여유·예산은 _evaluate 가 그대로 거른다(여기 점수는 거른 뒤에만 더해진다).

- 뼈대(정거장 종류 순서)가 앞 안과 같으면 감점, 첫 정거장 종류가 앞 안들과 같으면 감점(모든 안이 식당으로 시작하지 않게).
- 덜 흔한 놀거리(방탈출·전시·보드게임·LP바 등)에 작은 가산, 앞 안에서 쓴 놀거리 종류는 감점.
- 최근 본 코스(recent_views, 세션 60분)의 가게는 감점.
- 보장: 놀거리를 고르지 않았으면 상위 3안 중 1안 이상, 5안이면 2안 이상에 놀거리. "하고 싶은 것"을 골랐으면 상위 3안 중 2안 이상에
  그 종류. 근처에 열려 있는 곳이 없거나 막차·영업 조건에 안 맞으면 억지로 넣지 않는다(큰 가산일 뿐 제약을 풀지 않는다).
"""
from __future__ import annotations

from collections import Counter

from . import activities, tastefit, textutil

SKEL_REPEAT = 1.5
FIRST_REPEAT = 0.35
KIND_REPEAT = 0.3
RECENT = 0.4
FORCE = 3.0
NOVELTY = {"escape": 0.3, "exhibit": 0.3, "popup": 0.3, "music": 0.25, "boardgame": 0.25, "bowling": 0.2, "game": 0.2,
           "comic": 0.15, "walk": 0.15, "photo": 0.1, "cinema": 0.1, "karaoke": 0.1, "billiards": 0.1,
           "climbing": 0.25, "vr": 0.2, "screen_baseball": 0.2, "crane": 0.1, "craft": 0.25, "pingpong": 0.15}
MUSIC_BIZ = "LP·재즈바"


def kind_of(n: dict) -> str:
    k = n.get("poi_kind") or n.get("role") or "?"
    return "music" if k == "bar" and n.get("biz") == MUSIC_BIZ else k


def _stops(route: list[dict]) -> list[dict]:
    return [n for n in route[1:] if n.get("role") in ("poi", "spot", "popular")]


def init(ctx, req: dict) -> None:
    rec = set()
    for r in (req.get("recent_views") or [])[:5]:
        for it in (r.get("items") or []) if isinstance(r, dict) else []:
            if isinstance(it, dict) and it.get("id"):
                rec.add(str(it["id"]))
    q = ctx.q
    ctx.div = {"skels": Counter(), "first": Counter(), "kinds": Counter(), "acts": 0, "wants": 0,
               "need_act": False, "need_want": False, "recent": rec,
               "want": set(tastefit.play_kinds(q)), "none": bool(tastefit.no_activity(q))}


def begin(ctx, i: int, k: int) -> None:
    d = getattr(ctx, "div", None)
    if not d:
        return
    d["need_act"] = d["need_want"] = False
    if d["none"]:
        return
    top = min(k, 3)
    if d["want"]:
        goal = min(2, top)
        d["need_want"] = i < top and d["wants"] < goal      # 채워질 때까지 앞 안부터(근처에 없으면 큰 가산이 그냥 안 쓰일 뿐)
    elif i < top:
        d["need_act"] = d["acts"] < 1 and i == top - 1
    else:
        d["need_act"] = 2 - d["acts"] >= k - i


def note(ctx, route: list[dict]) -> None:
    d = getattr(ctx, "div", None)
    st = _stops(route)
    if not d or not st:
        return
    ks = tuple(kind_of(n) for n in st)
    d["skels"][tuple(sorted(ks))] += 1     # 순서 무관(분산 배정이 가게 순서를 바꿀 수 있다)
    d["first"][ks[0]] += 1
    for n, k in zip(st, ks):
        if n.get("act") or k == "music":
            d["kinds"][k] += 1
    d["acts"] += any(n.get("act") for n in st)
    d["wants"] += any(n.get("poi_kind") in d["want"] for n in st)


def score(ctx, route: list[dict]) -> float:
    d = getattr(ctx, "div", None)
    st = _stops(route)
    if not d or not st:
        return 0.0
    ks = tuple(kind_of(n) for n in st)
    v = -SKEL_REPEAT * d["skels"][tuple(sorted(ks))] - FIRST_REPEAT * d["first"][ks[0]]
    for n, k in zip(st, ks):
        if (n.get("act") or k == "music") and not d["none"]:
            v += NOVELTY.get(k, 0.0) - KIND_REPEAT * d["kinds"][k]
        if str(n.get("ref")) in d["recent"]:
            v -= RECENT
    if d["need_act"] and any(n.get("act") for n in st):
        v += FORCE
    if d["need_want"] and any(n.get("poi_kind") in d["want"] for n in st):
        v += FORCE
    return v


# 패키지 이름: 실제 정거장 종류에서만 만든다(없는 사실·인기·순위 말을 붙이지 않는다). 가장 눈에 띄는 놀거리가 이름을 정한다.
PLAY = ("karaoke", "escape", "boardgame", "game", "bowling", "billiards", "comic", "photo", "cinema",
        "climbing", "vr", "screen_baseball", "crane", "craft", "pingpong")
_PLAY_NAME = {"karaoke": ("노래방", "Karaoke"), "escape": ("방탈출", "Escape room"), "boardgame": ("보드게임", "Board game"),
              "game": ("오락실", "Arcade"), "bowling": ("볼링", "Bowling"), "billiards": ("당구", "Billiards"),
              "comic": ("만화카페", "Comic cafe"), "photo": ("셀프 사진", "Photo booth"), "cinema": ("심야 영화", "Late movie"),
              "climbing": ("클라이밍", "Climbing"), "vr": ("VR", "VR"), "screen_baseball": ("스크린야구", "Screen baseball"),
              "crane": ("인형뽑기", "Claw machines"), "craft": ("공방 체험", "Craft class"), "pingpong": ("탁구", "Table tennis")}
_BASE_EN = {"놀이공원형": "Arcade-hopping", "전시 감상": "Night exhibition", "밤 마켓 구경": "Night market", "음악 바": "Music bar",
            "야경 산책": "Night walk", "한잔": "Drinks", "디저트 투어": "Dessert tour", "저녁과 디저트": "Dinner & dessert",
            "든든한 저녁": "Hearty dinner", "밤 나들이": "Night out", "코인노래방": "Coin karaoke"}
_CUISINE = (("중식", ("중식", "중국", "짬뽕", "마라")), ("일식", ("일식", "초밥", "스시", "라멘", "돈까스", "일본", "이자카야")),
            ("양식", ("양식", "이탈리", "피자", "파스타", "햄버거", "스테이크")), ("고기", ("고기", "육류", "갈비", "삼겹", "곱창")),
            ("치킨", ("치킨", "닭")), ("분식", ("분식", "떡볶이")), ("한식", ("한식", "국밥", "찌개", "해장", "냉면", "국수", "칼국수")))
_QUAL = {"dessert": ("디저트", "dessert"), "cafe": ("카페", "café"), "bar": ("한잔", "drinks"), "walk": ("산책", "a walk"),
         "spot": ("야경", "night views"), "music": ("음악 바", "a music bar"), "exhibit": ("전시", "an exhibition"),
         "popup": ("마켓 구경", "a market")}


def _cuisine(n: dict) -> str:
    text = f"{n.get('biz') or ''} {n.get('category_name') or ''} {n.get('name') or ''}"
    return next((w for w, keys in _CUISINE if any(k in text for k in keys)), "식사")


def _base(st: list[dict], ks: list[str]) -> tuple[str, set]:
    """(이름 바탕, 이름이 이미 말한 종류)."""
    plays = [k for k in ks if k in PLAY]
    if len(set(plays)) >= 2:
        return "놀이공원형", set(plays)
    if plays:
        k = plays[0]
        coin = k == "karaoke" and any("코인" in f"{n.get('name') or ''} {n.get('category_name') or ''}"
                                      for n in st if n.get("poi_kind") == "karaoke")
        return ("코인노래방" if coin else _PLAY_NAME[k][0]), {k}
    for k, b in (("exhibit", "전시 감상"), ("popup", "밤 마켓 구경"), ("music", "음악 바"), ("walk", "야경 산책"), ("spot", "야경 산책")):
        if k in ks:
            return b, {k, "walk", "spot"} if b == "야경 산책" else {k}
    sweet = sum(k in ("cafe", "dessert") for k in ks)
    if "bar" in ks:
        return "한잔", {"bar"}
    if sweet and (sweet >= 2 or "restaurant" not in ks):
        return "디저트 투어", {"cafe", "dessert"}
    if sweet:
        return "저녁과 디저트", {"restaurant", "cafe", "dessert"}
    if "restaurant" in ks:
        return "든든한 저녁", {"restaurant"}
    return "밤 나들이", set()


def package_names(route: list[dict]) -> list[tuple[str, str]]:
    """[(한국어, 영어), ...] 첫 값이 기본 이름, 뒤는 같은 이름이 겹칠 때 쓸 이름(다른 정거장으로 한마디 덧붙임)."""
    st = _stops(route)
    ks = [kind_of(n) for n in st]
    base, said = _base(st, ks)
    en = _BASE_EN.get(base) or next((v[1] for v in _PLAY_NAME.values() if v[0] == base), base)
    out = [(f"{base} 패키지", f"{en} package")]
    for n, k in zip(st, ks):
        if k in said:
            continue
        if k == "restaurant":
            c = _cuisine(n)
            out.append((f"{c} 곁들인 {base} 패키지", f"{en} package with dinner"))
        elif k in _QUAL:
            out.append((f"{_QUAL[k][0]} 곁들인 {base} 패키지", f"{en} package with {_QUAL[k][1]}"))
        elif k in _PLAY_NAME:
            out.append((f"{_PLAY_NAME[k][0]} 곁들인 {base} 패키지", f"{en} package with {_PLAY_NAME[k][1].lower()}"))
    if base == "든든한 저녁":
        out += [(f"든든한 {_cuisine(n)} 저녁 패키지", "Hearty dinner package") for n, k in zip(st, ks) if k == "restaurant"]
    place = next((str(n.get("alley_name") or "").split()[0] for n in st if n.get("alley_name")), "")
    if place:
        out.append((f"{place} {base} 패키지", f"{en} package near {textutil.to_english(place)}"))
    seen, uniq = set(), []
    for o in out:
        if o[0] not in seen:
            seen.add(o[0])
            uniq.append(o)
    return uniq


HIDDEN_NAME = ("숨은 핫플 찾기 패키지", "Hidden gems package")


def pick_name(ctx, route: list[dict]) -> dict:
    """보이는 안들(이번 추천) 안에서 겹치지 않는 이름을 고른다. 다 겹치면 기본 이름."""
    names = package_names(route)
    if sum(1 for n in route if n.get("tier") == "hidden" and n.get("list")) >= 2:
        names = [HIDDEN_NAME] + names    # 숨은 핫플이 둘 이상일 때만, 이번 추천에서 한 안에만(#651)
    d = getattr(ctx, "div", None)
    used = d.setdefault("names", set()) if d is not None else set()
    ko, en = next((o for o in names if o[0] not in used), names[0])
    used.add(ko)
    return {"package_name_ko": ko, "package_name_en": en, "package_name_alts": [o[0] for o in names],
            "package_name_alts_en": [o[1] for o in names]}


