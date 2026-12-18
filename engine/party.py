"""일행 연령 구성(성인·청소년·어린이)이 계획에 미치는 규칙 (#379).

요청 필드 party_ages = {"adult","teen","child"}(없으면 전원 성인). party_size 는 늘 합계다(예약·ML·콘솔 호환).
  성인 = 만 19세 이상, 청소년 = 만 13~18세, 어린이 = 만 12세 이하.

규칙 셋(그 밖의 것은 건드리지 않는다):
  1. 청소년·어린이가 있으면 술 중심 가게(호프·주점·포차·와인바·칵테일바 등, kind=bar)를 후보에서 뺀다.
     근거: 청소년보호법의 청소년 출입·고용 제한 업소(주로 주류를 조리·판매하는 영업). 업종 구분을 가게 단위로
     알 수 없어 술 중심 업종 전체를 빼는 보수적 규칙이다.
  2. 어린이가 있으면 귀가 도착 목표를 22:30 으로 보고 일정이 끝나는 시각을 22:00 으로 당긴다. 이 숫자는
     서비스가 정한 가정치다(법 규정 아님, 이동 30분 가정). 시작이 늦으면 최소 90분은 남긴다.
  3. 귀가 지하철 요금은 연령별 교통카드 요금으로 낸다(서울 2025-06-28 인상 이후: 성인 1,550 · 청소년 1,000 · 어린이 600원).
     어린이는 만 6세 미만 무료를 구분하지 않고 어린이 요금으로 센다(보수적). 가격은 1인 기준이라 평균 요금을 넣고 합계를 지킨다.
택시·자차 비용은 연령과 무관하므로 건드리지 않는다.
"""
from __future__ import annotations

from datetime import timedelta

from . import geo

KEYS = ("adult", "teen", "child")
MAX_TOTAL = 12

# 규칙 2: 어린이 동행 시 귀가 도착 목표(가정). 이동 시간 30분을 가정해 일정 종료를 22:00 으로 당긴다.
CHILD_HOME_BY = (22, 30)
CHILD_END_BY = (22, 0)
CHILD_MIN_MIN = 90

# 규칙 3: 서울 교통카드 기본요금(원)
FARE = {"adult": 1550, "teen": 1000, "child": 600}

# 규칙 1: kind=bar 가 아니어도 이름·업종에 이런 말이 있으면 술 중심으로 본다
_ALCOHOL_WORDS = ("포차", "포장마차", "호프", "주점", "이자카야", "와인바", "칵테일바", "술집", "오뎅바", "막걸리", "펍")


def normalize(raw, party_size=None) -> dict:
    """party_ages 원본(없거나 틀려도 됨) → {"adult","teen","child"} 정수. 합이 0이면 party_size 명 전원 성인."""
    ages = {k: 0 for k in KEYS}
    if isinstance(raw, dict):
        for k in KEYS:
            try:
                ages[k] = max(0, int(raw.get(k) or 0))
            except (TypeError, ValueError):
                ages[k] = 0
    total = sum(ages.values())
    if total <= 0:
        try:
            n = int(party_size or 2)
        except (TypeError, ValueError):
            n = 2
        return {"adult": max(1, min(MAX_TOTAL, n)), "teen": 0, "child": 0}
    while sum(ages.values()) > MAX_TOTAL:       # 상한 초과분은 성인부터 덜어낸다
        for k in KEYS:
            if ages[k] > 0 and sum(ages.values()) > MAX_TOTAL:
                ages[k] -= 1
    return ages


def ages_of(q: dict) -> dict:
    return q.get("party_ages") or {"adult": q.get("party_size") or 1, "teen": 0, "child": 0}


def has_minor(q: dict) -> bool:
    a = ages_of(q)
    return (a.get("teen") or 0) + (a.get("child") or 0) > 0


def has_child(q: dict) -> bool:
    return (ages_of(q).get("child") or 0) > 0


def label(ages: dict, lang: str = "ko") -> str:
    """'성인 2 · 청소년 1' (0명인 연령은 뺀다)."""
    names = {"ko": ("성인", "청소년", "어린이"), "en": ("Adults", "Teens", "Children")}[lang if lang == "en" else "ko"]
    return " · ".join(f"{n} {ages[k]}" for k, n in zip(KEYS, names) if ages.get(k))


# ---------------------------------------------------------------- 규칙 1: 술 중심 가게
def is_alcohol_centred(poi: dict) -> bool:
    if (poi.get("kind") or poi.get("poi_kind")) == "bar":
        return True
    text = f"{poi.get('name') or ''} {poi.get('biz') or ''} {poi.get('category') or ''}"
    return any(w in text for w in _ALCOHOL_WORDS)


def no_alcohol(q: dict) -> bool:
    """술을 빼 달라는 요청(#649): no_alcohol=true 또는 drink=false. 자차가 아니어도 술 중심 가게를 뺀다."""
    raw = q.get("raw") or {}
    return bool(raw.get("no_alcohol")) or raw.get("drink") is False


def drop_bars(q: dict, pois: list[dict]) -> list[dict]:
    return [p for p in pois if not is_alcohol_centred(p)] if (has_minor(q) or no_alcohol(q)) else pois


def route_ok(q: dict, route: list[dict], legs: list[dict]) -> bool:
    if not (has_minor(q) or no_alcohol(q)):
        return True
    return not any(is_alcohol_centred(n) for n in route[1:] if n.get("role") in ("poi", "popular"))


# ---------------------------------------------------------------- 규칙 2: 어린이 동행 조기 종료
def limit_for(q_t0, t_limit, ages: dict):
    """어린이가 있으면 t_limit 을 22:00 로 당긴다(시작 후 90분은 남긴다). -> (새 t_limit, 당겼는지)."""
    if not (ages.get("child") or 0):
        return t_limit, False
    cap = q_t0.replace(hour=CHILD_END_BY[0], minute=CHILD_END_BY[1], second=0, microsecond=0)
    if q_t0.hour < 5:                      # 자정 넘어 시작이면 그 밤의 22시는 이미 지났다
        cap = q_t0
    cap = max(cap, q_t0 + timedelta(minutes=CHILD_MIN_MIN))
    return (cap, True) if cap < t_limit else (t_limit, False)


# ---------------------------------------------------------------- 규칙 3: 대중교통 요금
def fares(ages: dict, adult_won: int) -> dict:
    """성인 요금(adult_won, 교통카드)을 기준으로 연령별 요금과 1인 평균을 낸다. 평균은 10원 단위."""
    base = FARE["adult"]
    each = {k: int(round(adult_won * FARE[k] / base / 10.0)) * 10 for k in KEYS}
    each["adult"] = int(adult_won)
    n = sum(ages.get(k) or 0 for k in KEYS) or 1
    total = sum(each[k] * (ages.get(k) or 0) for k in KEYS)
    avg = int(round(total / n / 10.0)) * 10
    return {"adult": each["adult"], "teen": each["teen"], "child": each["child"], "avg_each": avg,
            "total": total, "party": {k: ages.get(k) or 0 for k in KEYS}}


def transit_each(meta: dict, adult_won: int) -> tuple[int, dict | None]:
    """귀가 지하철 1인 금액. 청소년·어린이가 없으면 성인 요금 그대로(요금 상세 없음)."""
    ages = meta.get("party_ages")
    if not ages or not ((ages.get("teen") or 0) + (ages.get("child") or 0)):
        return int(adult_won), None
    f = fares(ages, adult_won)
    return f["avg_each"], f


def transit_name(name: str, detail: dict | None, lang: str) -> str:
    if not detail:
        return name
    base = name.split(" (")[0]
    tag = label(detail["party"], lang)
    return f"{base} ({tag}, avg)" if lang == "en" else f"{base} ({tag} 요금 평균)"


# ---------------------------------------------------------------- 결과에 설명 붙이기
def _won(n) -> str:
    return f"{int(n):,}"


def _note(pkg: dict, line: str) -> None:
    ex = list(pkg.get("explain") or [])
    at = len(ex) - 1 if ex and str(ex[-1]).startswith(("단품 합계", "Separately")) else len(ex)
    pkg["explain"] = ex[:at] + [line] + ex[at:]


def _home_arrive(pkg: dict):
    for s in reversed(pkg.get("stops") or []):
        if s.get("kind") == "home" and s.get("arrive"):
            try:
                return geo.parse_iso(s["arrive"])
            except Exception:  # noqa: BLE001
                return None
    return None


def apply(packages: list[dict], q: dict) -> list[dict]:
    """청소년·어린이가 있을 때만 패키지에 meta·설명을 붙인다(요금은 router·transit_route 가 이미 반영)."""
    if not has_minor(q):
        return packages
    ages = ages_of(q)
    en = q.get("lang") == "en"
    for p in packages:
        meta = p.setdefault("meta", {})
        meta["party_ages"] = ages
        rules = ["no_bars"]
        lines = []
        if en:
            lines.append("With teens or children in the party, alcohol-centred places (pubs, bars, izakaya) are left out "
                         "(Korean Youth Protection Act restricts minors at such venues).")
        else:
            lines.append("청소년·어린이가 함께라서 술 중심 가게(호프·주점·포차·바 등)는 빼고 짰어요 "
                         "(청소년보호법의 청소년 출입·고용 제한 업소 기준).")
        if has_child(q):
            rules.append("child_early_end")
            arr = _home_arrive(p)
            by = f"{CHILD_HOME_BY[0]}:{CHILD_HOME_BY[1]:02d}"
            late = ""
            if arr is not None:
                eta = geo.hhmm(arr)
                if arr.hour < 5 or (arr.hour, arr.minute) > CHILD_HOME_BY:
                    late = (f" Still, the estimated arrival home is {eta}, later than that." if en
                            else f" 그래도 예상 귀가는 {eta}라 목표보다 늦어요.")
                else:
                    late = f" Estimated arrival home: {eta}." if en else f" 예상 귀가는 {eta}예요."
            if en:
                lines.append(f"With a child, the plan aims to end early so you reach home by about {by} "
                             f"(our assumption, not a rule; 30 min travel assumed).{late}")
            else:
                lines.append(f"어린이가 함께라서 {by}까지 귀가하는 것을 목표로 일정을 일찍 끝내도록 짰어요"
                             f"(서비스 가정치이고 이동 30분을 가정했어요).{late}")
        tf = meta.get("transit_fare")
        if tf:
            rules.append("transit_fare")
            if en:
                lines.append(f"Transit fare by age (card): adult {_won(tf['adult'])}, teen {_won(tf['teen'])}, "
                             f"child {_won(tf['child'])} KRW. Child fare is used for under-6s too (they actually ride free).")
            else:
                lines.append(f"대중교통 요금은 교통카드 기준 성인 {_won(tf['adult'])}원 · 청소년 {_won(tf['teen'])}원 · "
                             f"어린이 {_won(tf['child'])}원으로 셈했어요(만 6세 미만은 실제로 무료지만 어린이 요금으로 잡았어요).")
        meta["party_rules"] = rules
        for ln in lines:
            _note(p, ln)
        p.setdefault("assumptions", []).append(
            "어린이 동행 시 귀가 목표 22:30·일정 종료 22:00 은 서비스 가정치" if has_child(q)
            else "청소년 동행 시 술 중심 가게 제외는 청소년보호법 기준의 보수적 규칙")
    return packages
