"""코스 고치기 말 -> ops 규칙 해석 (이슈 #641). AI 가 느리거나 예산이 다 찼을 때 쓰는 작은 키워드 해석기.

parse(message, stops, last_order=None, last_refs=None) -> {"ops": [...], "ask": 되묻는 말 또는 None}
  stops: 지금 코스의 정거장 [{order, name, poi_kind, ref}] (집 제외, 출발 포함)
  last_order: 직전에 고친 정거장 번호('그거 말고' 같은 말이 가리키는 곳)
ops 모양은 engine.revise 의 docstring 과 같다. 가게 이름은 코스에 있는 가게 이름이 말에 그대로 있을 때만 쓴다(지어내지 않는다).
"""
from __future__ import annotations

import re

KIND_WORDS = [
    ("karaoke", ("노래방", "코인노래", "코노", "노래 부르")),
    ("boardgame", ("보드게임",)),
    ("escape", ("방탈출",)),
    ("bowling", ("볼링",)),
    ("billiards", ("당구",)),
    ("comic", ("만화카페",)),
    ("game", ("오락실",)),
    ("photo", ("인생네컷", "사진관", "포토부스", "셀프 사진", "사진")),
    ("cinema", ("영화관", "영화")),
    ("exhibit", ("전시",)),
    ("popup", ("팝업",)),
    ("walk", ("산책",)),
    ("dessert", ("디저트", "케이크", "빵집", "아이스크림")),
    ("cafe", ("카페", "커피")),
    ("bar", ("술집", "주점", "이자카야", "호프", "포차", "와인바", "칵테일", "맥주", "펍", "바 ", "술")),
    ("restaurant", ("식당", "고깃집", "맛집", "밥집", "저녁", "식사", "밥", "음식점")),
]
NUM_WORDS = {"첫": 2, "첫째": 2, "두번째": 3, "두 번째": 3, "둘째": 3, "세번째": 4, "세 번째": 4, "셋째": 4}
ORDER_RE = re.compile(r"([1-9])\s*차")
CLOCK_RE = re.compile(r"(\d{1,2})\s*시\s*(?:(\d{1,2})\s*분|(반))?")
MONEY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(만\s*원|만원|만|천\s*원|천원|원)")
LESS_WALK = ("걷는 거", "걷는거", "덜 걷", "걷기 싫", "걸어 다니", "걷는 것", "안 걷", "가까운 데", "가까운 곳", "가깝게", "이동 줄", "멀리 가기 싫")
CHEAP = ("싸게", "저렴", "싼 ", "싼데", "아끼", "덜 쓰", "예산 줄", "비싸", "가격 낮", "돈 아", "부담")
HOME_WORDS = [("taxi", ("택시",)), ("car", ("자차", "내 차", "차 가져", "운전")), ("subway", ("지하철", "막차", "대중교통"))]
KEEP_WORDS = ("그대로", "유지", "바꾸지 말", "건드리지", "냅두", "놔두", "두고")
PRON_WORDS = ("그거", "그건", "그곳", "그 가게", "거기", "다른 데", "다른 곳", "딴 데", "딴 곳", "다른 걸", "다른 거")
QUIET_WORDS = ("조용", "한적", "사람 적", "덜 붐", "안 붐", "붐비지", "한가")


def _kinds_in(text: str) -> list[tuple[str, int, str]]:
    """말 속 종류 낱말 [(kind, 위치, 낱말)] — 위치순. 겹치면 긴 낱말 하나만."""
    hits = []
    for kind, words in KIND_WORDS:
        for w in words:
            for m in re.finditer(re.escape(w), text):
                hits.append((kind, m.start(), w, m.end()))
    hits.sort(key=lambda h: (h[1], -(h[3] - h[1])))
    out, end = [], -1
    for kind, st, w, en in hits:
        if st < end:
            continue
        out.append((kind, st, w))
        end = en
    return out


def _order_of(text: str, stops: list[dict]) -> int | None:
    m = ORDER_RE.search(text)
    if m:
        return int(m.group(1))
    for w, o in sorted(NUM_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(re.escape(w) + r"\s*(?:번째\s*)?(?:가게|곳|집|차)?", text) and (w + "") in text:
            shops = [s for s in stops if s.get("order", 0) >= 2]
            return o if any(s["order"] == o for s in shops) else None
    if re.search(r"마지막\s*(?:가게|곳|집|차)?", text):
        shops = [s for s in stops if s.get("order", 0) >= 2]
        return shops[-1]["order"] if shops else None
    return None


def _named_stop(text: str, stops: list[dict]) -> dict | None:
    t = re.sub(r"\s+", "", text)
    best = None
    for s in stops:
        if s.get("order", 0) < 2:
            continue
        nm = re.sub(r"\s+", "", str(s.get("name") or ""))
        base = re.sub(r"(?:[가-힣A-Za-z0-9]+)?(?:점|지점)$", "", nm) or nm
        for cand in (nm, base):
            if len(cand) >= 2 and cand in t and (best is None or len(cand) > best[0]):
                best = (len(cand), s)
    return best[1] if best else None


def _money(text: str) -> int | None:
    m = MONEY_RE.search(text)
    if not m:
        return None
    v = float(m.group(1))
    u = m.group(2).replace(" ", "")
    return int(v * (10000 if u.startswith("만") else 1000 if u.startswith("천") else 1))


def parse(message: str, stops: list[dict], last_order: int | None = None) -> dict:
    text = (message or "").strip()
    if not text:
        return {"ops": [], "ask": "어디를 바꿀까요? 예를 들어 '2차는 카페로 바꿔 줘'처럼 말해 주세요."}
    shops = [s for s in stops if s.get("order", 0) >= 2]
    ops: list[dict] = []
    order = _order_of(text, shops)
    named = _named_stop(text, shops)
    kinds = _kinds_in(text)
    pron = any(w in text for w in PRON_WORDS)
    not_that = pron and any(w in text for w in ("말고", "싫", "다른", "딴"))
    quiet = any(w in text for w in QUIET_WORDS)

    # 귀가 방법
    for mode, words in HOME_WORDS:
        if any(w in text for w in words) and re.search(r"(로|으로|타고|갈래|가고 싶|바꿔|할래|탈래|이용|운전|가져)", text):
            if mode == "subway" and any(w in text for w in ("막차 전", "막차 놓")):
                continue
            ops.append({"op": "home_mode", "mode": mode})
            break

    # 끝 시각
    if re.search(r"(집|귀가|들어가|끝나|도착|돌아가)", text) and re.search(r"(전에|까지|안에|이전|전엔|까진)", text) and not MONEY_RE.search(text):
        m = CLOCK_RE.search(text)
        if m:
            h = int(m.group(1))
            mm = int(m.group(2) or (30 if m.group(3) else 0))
            if h == 12:
                h = 24                      # 밤 12시 = 자정
            elif 6 <= h <= 11:
                h += 12                     # 11시 -> 23시. 1~5시는 새벽 그대로
            if 0 <= h <= 29:
                ops.append({"op": "end_by", "time": f"{h % 24:02d}:{mm:02d}"})

    # 예산
    money = _money(text)
    if money and re.search(r"(이하|이내|까지|안으로|넘지|아래|밑|미만|정도로|으로 맞|로 맞)", text):
        ops.append({"op": "budget", "max": money})
    elif money and re.search(r"(줄여|덜|깎|아껴|낮춰)", text):
        ops.append({"op": "budget", "delta": -money})
    elif any(w in text for w in CHEAP) and not named:
        ops.append({"op": "budget", "delta": 0})

    if any(w in text for w in LESS_WALK):
        ops.append({"op": "less_walking"})

    # 그대로 두기
    if any(w in text for w in KEEP_WORDS):
        k = order or (named["order"] if named else None)
        if k is None and re.search(r"첫\s*(?:번째\s*)?(?:가게|곳|집)", text) and shops:
            k = shops[0]["order"]
        if k:
            ops.append({"op": "keep", "order": k})

    keep_orders = {o["order"] for o in ops if o["op"] == "keep"}
    target_order = order if order not in keep_orders else None
    if named and named["order"] not in keep_orders:
        target_order = target_order or named["order"]

    has_edit_verb = bool(re.search(r"(바꿔|바꾸|바꿀|교체|대신|말고|로 가|으로 가|로 해|으로 해|로 갈|으로 갈|넣어|추가|빼|없애|지워|하나 더|가고 싶|하고 싶|가자|갈래)", text))
    want_add = bool(re.search(r"(넣어|추가|하나 더|들르고|들러|더 가|가고 싶|하고 싶|넣고|넣자|갈래)", text)) and not re.search(r"(바꿔|바꾸|말고|대신)", text)
    want_remove = bool(re.search(r"(빼 ?줘|빼고|빼자|뺄래|없애|지워|필요 ?없|생략|건너뛰)", text)) and not re.search(r"(말고|대신|바꿔)", text)

    # 종류: '술집 말고 카페로' -> avoid=술집, kind=카페. '카페로' 하나면 kind.
    kind = avoid = None
    if kinds:
        m = re.search(r"(말고|대신|빼고|싫어|아니고)", text)
        if m:
            before = [k for k in kinds if k[1] < m.start()]
            after = [k for k in kinds if k[1] >= m.start()]
            if before:
                avoid = before[-1][0]
            if after:
                kind = after[0][0]
            elif not before:
                kind = kinds[-1][0]
        else:
            kind = kinds[-1][0] if len(kinds) == 1 or want_add else kinds[-1][0]

    if want_remove and (target_order or kind):
        o = target_order
        if o is None and kind:
            o = next((s["order"] for s in shops if s.get("poi_kind") == kind), None)
        if o:
            ops.append({"op": "remove_stop", "order": o})
    elif want_add and kind and not target_order:
        ops.append({"op": "add_stop", "kind": kind})
    elif kind or avoid or quiet or not_that:
        o = target_order
        if o is None and avoid:
            o = next((s["order"] for s in shops if s.get("poi_kind") == avoid), None)
        if o is None and kind and not avoid and not want_add:
            same = [s for s in shops if s.get("poi_kind") == kind]
            if same and not any(w in text for w in ("하나 더", "또")):
                o = None
        if o is None and (pron or quiet) and last_order:
            o = last_order
        if o is None and kind and not avoid and has_edit_verb and len(shops) == 1:
            o = shops[0]["order"]
        if o:
            op = {"op": "replace_stop", "order": o}
            if kind:
                op["kind"] = kind
            if avoid:
                op["avoid_kind"] = avoid
            if quiet:
                op["prefer"] = "quiet"
            if not_that:
                op["exclude_last"] = True
            ops.append(op)
        elif kind and not any(x["op"] in ("home_mode", "budget", "end_by", "less_walking") for x in ops):
            return {"ops": [], "ask": f"몇 차를 {_josa(_kname(kind), '으로')} 바꿀까요? '2차'처럼 번호로 말해 주세요."}
    elif named and has_edit_verb and not ops:
        return {"ops": [], "ask": f"{_josa(named['name'])} 어떻게 바꿀까요? 예를 들어 '카페로 바꿔 줘'처럼 말해 주세요."}

    if not ops:
        return {"ops": [], "ask": "어떻게 바꿀지 알아듣지 못했어요. '2차는 카페로', '좀 더 싸게', '11시 전에 집에 가고 싶어'처럼 말해 주세요."}
    return {"ops": ops, "ask": None}


_K = {"restaurant": "식당", "bar": "술집", "cafe": "카페", "dessert": "디저트 가게", "karaoke": "노래방", "boardgame": "보드게임카페",
      "escape": "방탈출", "game": "오락실", "bowling": "볼링장", "billiards": "당구장", "comic": "만화카페", "photo": "셀프 사진관",
      "cinema": "영화관", "walk": "산책", "exhibit": "전시", "popup": "팝업"}


def _josa(w: str, pair: str = "을를") -> str:
    from .revise import josa
    return josa(w, pair)


def _kname(kind: str) -> str:
    return _K.get(kind, "다른 곳")
