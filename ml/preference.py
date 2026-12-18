"""학습형 취향 모델 (기획안 4-5 마, 식 3, 이슈 #106). 표준 라이브러리만 쓴다.

    P(관객 u 가 거점 i 를 좋아함) = σ(β_i + (w + φ_u)·z_i)

- z_i: 거점 특징. 서버가 이미 가진 패키지 필드(poi_kind, list_price, potential, alley_type)로 만든다(features()).
- w: 공통 선호. 학습할 자료가 없어 0으로 고정한다.
- φ_u ~ N(μ, diag(1/q)): 개인 취향. 등록 취향(술·카페·조용 등)에서 사전평균을 정하고, 선택과 후기로 갱신한다.
- β_i ~ N(m, 1/q): 거점 효과. 사전 N(0, 1). 후기가 적으면 0(평균) 근처에 머문다(베이지안 축소).

갱신은 정규 근사 대각 뉴턴 한 번이다(정식 사후분포가 아니다).
- 후기(모델 B): 방문한 거점에 "좋았어요/별로예요". 로지스틱 우도. φ_u 와 β_i 를 함께 갱신.
- 코스 선택(모델 A): 노출된 코스들과 "고르지 않음"(효용 0) 중 하나를 고른 다항 로짓. φ_u 만 갱신.
  코스 특징은 그 코스 거점 특징의 평균이다. 코스를 골랐다고 그 안의 거점을 모두 좋아했다고 보지 않는다.

순위(rank): 앞 두 자리는 평균 점수에서 앞서 고른 코스와 닮은 만큼 뺀 값(MMR, #328). 세 번째 자리만 탐색한다.
- 다양성: 점수 − λ × (이미 고른 코스와의 최대 유사도). 유사도 = 거점 겹침과 업종 겹침(자카드)의 평균.
  λ 기본 DIVERSITY=0.1(점수는 거점 '좋아할 확률' 평균이라 0~1). λ=0 이면 pref-0.2 와 같은 순서(대조군).
  Airbnb 검색 다양화의 저비용 근사(그쪽은 보조 신경망). 효과는 선택 기록이 생긴 뒤 λ=0 과 비교해야 한다.
- 업종 인기 사전(#353): 로짓에 g(n)·lift_i 를 더한다. lift_i = 그 거점 골목의 업종 매출 점유 / 보통 골목(ml.kind_prior,
  공개 상권 매출 OA-15572, 골목→구 계층 축소). g(n) = POP_WEIGHT·POP_HALF/(POP_HALF+선택+후기 수) 라 기록이 쌓이면 준다.
  DoorDash 요리 필터가 신규 고객에 지역 인기도를 사전으로 쓴 방식. 거점에 alley_code·좌표가 없으면 0(예전과 같음).
  코스 선택 갱신(모델 A)에는 넣지 않았다(코스 평균 특징만 쓴다).
- 세션 재정렬(#353): recent = 같은 세션에서 최근 본 코스들. 후보 평균을 뺀 특징 코사인 × SESSION_WEIGHT 를 점수에 더한다.
  배민 검색 홈이 최근 1시간 행동으로 추천 목록을 다시 정렬한 방식의 축소판. 무게는 자료가 없어 조정하지 못했다.
- "thompson": φ_u·β 를 한 번 뽑아 남은 후보 중 최고. 시연용. 노출 확률은 기록하지 않는다(propensity=None).
- "uniform": 남은 적격 후보 m 개 중 균등 추첨. 시범 로그용. propensity=1/m 을 돌려준다.

할 수 없는 것: 선택 자료가 0건이라 추천 정확도 향상은 주장할 수 없다. 보여 줄 수 있는 것은
"선택·후기가 다음 추천을 바꾼다"는 학습 절차의 작동까지다.
"""
from __future__ import annotations

import copy
import math
import random

from . import kind_prior

MODEL_VERSION = "pref-0.4"
KINDS = ("restaurant", "bar", "cafe", "dessert", "spot")
FEATURES = KINDS + ("price", "hidden", "market")
# 조용함은 실측이 없어 특징에서 뺐다. 업종의 결정적 함수라 업종 원핫과 겹쳐 대각 갱신이 이중 반영된다(#107 검토).
DIVERSITY = 0.1
# 업종 인기 사전(#353, ml.kind_prior): 로그 lift(±1) × 무게. 기록이 없을 때 POP_WEIGHT, 선택+후기 POP_HALF 건이면 절반.
POP_WEIGHT = 0.0   # 기본 끔(12-18 결정: 검증 전까지). 켜려면 0.3
POP_HALF = 3.0
# 같은 세션 최근 본 코스(#353, 배민 검색 홈 실시간 재정렬과 같은 발상): 점수(0~1)에 무게 × 중심화 코사인을 더한다.
SESSION_WEIGHT = 0.0   # 기본 끔(12-18 결정: 검증 전까지). 켜려면 0.08
SESSION_TAU_MIN = 30.0  # 본 지 30분이면 무게 e^-1
SESSION_MAX = 5
PRICE_SCALE = 30000.0  # 1인 정가 3만 원을 1로
# 등록 취향 → 개인 취향 사전평균. engine/router.py PREF_KINDS 와 같은 어휘(술·디저트·카페·맛집·노포·야경·산책·조용).
PREF_PRIOR = {
    "술": {"bar": 1.0},
    "디저트": {"dessert": 1.0},
    "카페": {"cafe": 1.0},
    "맛집": {"restaurant": 1.0},
    "노포": {"restaurant": 0.5, "market": 0.5},
    "야경": {"spot": 1.0},
    "산책": {"spot": 1.0},
    "조용": {"cafe": 0.5, "dessert": 0.5, "spot": 0.5, "bar": -0.5},  # 업종 사전평균에만 넣는다
}
PRIOR_PRECISION = 1.0       # 개인 취향 사전 정밀도(σ₀ = 1)
ITEM_PRIOR_PRECISION = 1.0  # 거점 효과 사전 정밀도


class PreferenceError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))


def features(item: dict) -> dict[str, float] | None:
    """거점 하나의 특징 z. poi_kind 가 없는 행(역·귀가 등)은 None."""
    kind = item.get("poi_kind")
    if kind not in KINDS:
        return None
    z = {k: (1.0 if k == kind else 0.0) for k in KINDS}
    z["price"] = min(1.0, max(0.0, float(item.get("list_price") or 0) / PRICE_SCALE))
    z["hidden"] = min(1.0, max(0.0, float(item.get("potential") or 0) / 100))
    z["market"] = 1.0 if item.get("alley_type") in ("전통시장", "골목상권") else 0.0
    return z


def new_user(prefs: list[str] | None = None) -> dict:
    """등록 취향으로 시작하는 개인 상태. 모르는 취향 단어는 무시한다."""
    mu = {f: 0.0 for f in FEATURES}
    for p in prefs or []:
        for f, v in PREF_PRIOR.get(p, {}).items():
            mu[f] += v
    return {"model_version": MODEL_VERSION, "prefs": list(prefs or []), "mu": mu,
            "q": {f: PRIOR_PRECISION for f in FEATURES}, "n_choices": 0, "n_reviews": 0}


def _prior_mu(prefs: list[str] | None) -> dict:
    mu = {f: 0.0 for f in FEATURES}
    for p in prefs or []:
        for f, v in PREF_PRIOR.get(p, {}).items():
            mu[f] += v
    return mu


def reseed(user: dict | None, prefs: list[str] | None) -> dict:
    """취향 설문을 다시 했다: 사전평균만 새 취향으로 바꾸고, 선택·후기로 배운 만큼(μ − 옛 사전평균)과 정밀도 q 는 그대로 둔다.
    상태가 없으면 new_user 와 같다. 모르는 취향 단어는 무시한다."""
    if not isinstance(user, dict) or not isinstance(user.get("mu"), dict):
        return new_user(prefs)
    u = copy.deepcopy(user)
    old, new = _prior_mu(u.get("prefs")), _prior_mu(prefs)
    for f in FEATURES:
        u["mu"][f] = u["mu"].get(f, 0.0) + new[f] - old[f]
    u["prefs"] = list(prefs or [])
    return u


def new_item() -> dict:
    return {"m": 0.0, "q": ITEM_PRIOR_PRECISION, "n": 0}


def _key(item: dict) -> str:
    return str(item.get("id") or item.get("ref") or item.get("poi_id") or item.get("name") or "")  # 패키지 stop 은 ref


def _beta(items_state: dict | None, item: dict, draw: tuple[random.Random, dict] | None = None) -> float:
    """평균 β, 또는 draw=(난수, 표본표)면 거점별 표본. 한 번의 rank 안에서 같은 거점은 같은 표본을 쓴다."""
    st = (items_state or {}).get(_key(item)) or new_item()
    if not draw:
        return st["m"]
    R, cache = draw
    if _key(item) not in cache:
        cache[_key(item)] = R.gauss(st["m"], 1 / math.sqrt(st["q"]))
    return cache[_key(item)]


def _dot(phi: dict, z: dict) -> float:
    return sum(phi[f] * z[f] for f in FEATURES)


def pop_weight(user: dict) -> float:
    n = float(user.get("n_choices", 0) + user.get("n_reviews", 0))
    return POP_WEIGHT * POP_HALF / (POP_HALF + n)


def _pop(user: dict, item: dict) -> float:
    """업종 인기 사전 항(로짓 단위). 위치·업종을 모르면 0 → 예전과 같은 점수."""
    lf = kind_prior.lift(item)
    return 0.0 if lf is None else pop_weight(user) * lf


def item_prob(user: dict, item: dict, items_state: dict | None = None) -> float | None:
    """평균 계수로 본 '좋아할 확률' σ(β_i + φ·z_i)."""
    z = features(item)
    return None if z is None else _sig(_beta(items_state, item) + _dot(user["mu"], z) + _pop(user, item))


def _course_parts(course: dict) -> list[tuple[dict, dict]]:
    return [(it, z) for it in course.get("items") or [] if (z := features(it)) is not None]


def _course_score(course: dict, phi: dict, items_state: dict | None, draw: tuple | None = None,
                  pop: dict | None = None) -> float:
    parts = _course_parts(course)
    if not parts:
        return 0.0
    pop = pop or {}
    return sum(_sig(_beta(items_state, it, draw) + _dot(phi, z) + pop.get(_key(it), 0.0)) for it, z in parts) / len(parts)


def _course_vec(course: dict) -> dict:
    parts = _course_parts(course)
    return {f: (sum(z[f] for _, z in parts) / len(parts) if parts else 0.0) for f in FEATURES}


def session_sims(courses: list[dict], recent: list | None) -> list[float] | None:
    """최근 본 코스들(새것부터, age_min 이 있으면 e^-age/τ 무게)의 평균 특징과 후보 특징의 코사인.
    둘 다 후보 평균을 빼고 잰다(특징이 모두 0 이상이라 빼지 않으면 모든 후보가 비슷해진다). 쓸 기록이 없으면 None."""
    if not isinstance(recent, list):
        return None
    vs, ws = [], []
    for r in recent[:SESSION_MAX]:
        if not isinstance(r, dict) or not _course_parts(r):
            continue
        age = r.get("age_min")
        ws.append(math.exp(-max(0.0, float(age)) / SESSION_TAU_MIN) if isinstance(age, (int, float)) else 1.0)
        vs.append(_course_vec(r))
    if not vs:
        return None
    X = [_course_vec(c) for c in courses]
    mid = {f: sum(x[f] for x in X) / len(X) for f in FEATURES}
    v = {f: sum(w * x[f] for w, x in zip(ws, vs)) / sum(ws) - mid[f] for f in FEATURES}
    nv = math.sqrt(sum(t * t for t in v.values()))
    out = []
    for x in X:
        d = {f: x[f] - mid[f] for f in FEATURES}
        nd = math.sqrt(sum(t * t for t in d.values()))
        out.append(sum(d[f] * v[f] for f in FEATURES) / (nd * nv) if nd > 1e-9 and nv > 1e-9 else 0.0)
    return out


def _jac(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def similarity(c1: dict, c2: dict) -> float:
    """두 코스의 닮은 정도 0~1: 거점(id) 겹침과 업종 겹침의 자카드 평균."""
    p1, p2 = _course_parts(c1), _course_parts(c2)
    ids = _jac({_key(it) for it, _ in p1}, {_key(it) for it, _ in p2})
    kinds = _jac({it.get("poi_kind") for it, _ in p1}, {it.get("poi_kind") for it, _ in p2})
    return (ids + kinds) / 2


def _mmr(courses: list[dict], score: list[float], n: int, lam: float) -> tuple[list[int], list[float]]:
    """점수 − λ·(고른 것과 최대 유사도) 로 n 개를 차례로 고른다. 동점은 점수 순."""
    chosen, sims = [], []
    left = sorted(range(len(courses)), key=lambda i: -score[i])
    while left and len(chosen) < n:
        def gain(i):
            m = max((similarity(courses[i], courses[j]) for j in chosen), default=0.0)
            return score[i] - lam * m, m
        best = max(left, key=lambda i: gain(i)[0])
        sims.append(round(gain(best)[1], 3))
        chosen.append(best)
        left.remove(best)
    return chosen, sims


def rank(user: dict, courses: list[dict], items_state: dict | None = None, *, k: int = 3,
         explore: str | None = "thompson", seed: int | None = None, diversity: float = DIVERSITY,
         recent: list | None = None) -> dict:
    """코스 순위. 앞 k−1 자리는 평균 점수 + 다양성(MMR), 마지막 자리는 탐색(explore=None 이면 앞과 같은 규칙)."""
    if not courses:
        raise PreferenceError("bad_request", "courses 가 비었다")
    if not isinstance(k, int) or k < 1:
        raise PreferenceError("bad_request", "k 는 1 이상 정수")
    if not isinstance(diversity, (int, float)) or not 0 <= diversity <= 1:
        raise PreferenceError("bad_request", "diversity 는 0~1")
    pop = {_key(it): _pop(user, it) for c in courses for it, _ in _course_parts(c)}
    mean = [_course_score(c, user["mu"], items_state, pop=pop) for c in courses]
    sims_s = session_sims(courses, recent)
    if sims_s:
        mean = [m + SESSION_WEIGHT * s for m, s in zip(mean, sims_s)]
    by_mean = sorted(range(len(courses)), key=lambda i: -mean[i])
    k = min(k, len(courses))
    order, sims = _mmr(courses, mean, k - 1 if explore else k, float(diversity))
    out = {"model_version": MODEL_VERSION, "scores": [round(s, 4) for s in mean], "explore": None,
           "diversity": {"lambda": float(diversity), "max_sim_to_earlier": sims},
           "popularity": {"model": kind_prior.MODEL_ID, "weight": round(pop_weight(user), 4),
                          "items_with_prior": sum(1 for v in pop.values() if v)},
           "session": ({"n_recent": len([r for r in recent[:SESSION_MAX] if isinstance(r, dict) and _course_parts(r)]),
                        "weight": SESSION_WEIGHT, "sim": [round(x, 3) for x in sims_s]} if sims_s else None)}
    if explore:
        rest = [i for i in by_mean if i not in order]
        if rest:
            R = random.Random(seed)
            if explore == "uniform":
                pick, prop = R.choice(rest), 1 / len(rest)
            elif explore == "thompson":
                phi = {f: R.gauss(user["mu"][f], 1 / math.sqrt(user["q"][f])) for f in FEATURES}
                draw = (R, {})
                sampled = {i: _course_score(courses[i], phi, items_state, draw, pop=pop) for i in rest}
                pick, prop = max(rest, key=lambda i: sampled[i]), None
            else:
                raise PreferenceError("bad_request", f"모르는 explore: {explore}")
            order.append(pick)
            out["explore"] = {"slot": len(order) - 1, "method": explore, "course": pick,
                              "eligible": len(rest), "propensity": prop}
    out["order"] = order
    out["ids"] = [courses[i].get("id", i) for i in order]
    return out


def _step(user: dict, g: dict, h: dict) -> dict:
    """대각 뉴턴 한 번: q ← q + h, μ ← μ + g / q."""
    u = copy.deepcopy(user)
    for f in FEATURES:
        u["q"][f] += h[f]
        u["mu"][f] += g[f] / u["q"][f]
    return u


def update_choice(user: dict, courses: list[dict], chosen: int | None) -> dict:
    """노출된 코스들 중 chosen 번을 골랐다(None = 고르지 않음). 다항 로짓 한 번 갱신한 새 상태."""
    if chosen is not None and not 0 <= chosen < len(courses):
        raise PreferenceError("bad_request", "chosen 이 노출된 코스 범위 밖이다")
    X = []
    for c in courses:
        parts = _course_parts(c)
        X.append({f: (sum(z[f] for _, z in parts) / len(parts) if parts else 0.0) for f in FEATURES})
    util = [0.0] + [_dot(user["mu"], x) for x in X]      # 0번 = 고르지 않음(효용 0, 특징 0)
    top = max(util)
    w = [math.exp(v - top) for v in util]
    p = [v / sum(w) for v in w]
    ex = {f: sum(p[j + 1] * X[j][f] for j in range(len(X))) for f in FEATURES}
    ex2 = {f: sum(p[j + 1] * X[j][f] ** 2 for j in range(len(X))) for f in FEATURES}
    xy = X[chosen] if chosen is not None else {f: 0.0 for f in FEATURES}
    g = {f: xy[f] - ex[f] for f in FEATURES}
    h = {f: max(0.0, ex2[f] - ex[f] ** 2) for f in FEATURES}
    u = _step(user, g, h)
    u["n_choices"] += 1
    return u


def update_review(user: dict, items_state: dict | None, item: dict, liked: bool) -> tuple[dict, dict]:
    """방문한 거점 후기 하나로 개인 취향과 거점 효과를 갱신한 (새 개인 상태, 새 거점 상태표)."""
    z = features(item)
    if z is None:
        raise PreferenceError("bad_request", "poi_kind 가 없는 행에는 후기를 붙이지 않는다")
    states = copy.deepcopy(items_state or {})
    st = states.get(_key(item)) or new_item()
    p = _sig(st["m"] + _dot(user["mu"], z) + _pop(user, item))
    r = (1.0 if liked else 0.0) - p
    u = _step(user, {f: r * z[f] for f in FEATURES}, {f: p * (1 - p) * z[f] ** 2 for f in FEATURES})
    u["n_reviews"] += 1
    q_new = st["q"] + p * (1 - p)
    states[_key(item)] = {"m": st["m"] + r / q_new, "q": q_new, "n": st["n"] + 1}
    return u, states


def prefer(request: dict) -> dict:
    """서버용 단일 진입점. op: new_user | reseed | rank | choice | review. 예외 대신 {"error": {...}}."""
    try:
        op = request.get("op")
        if op == "new_user":
            return {"user": new_user(request.get("prefs"))}
        if op == "reseed":
            return {"user": reseed(request.get("user"), request.get("prefs"))}
        user = request.get("user") or new_user(request.get("prefs"))
        if op == "rank":
            return rank(user, request["courses"], request.get("items_state"), k=request.get("k", 3),
                        explore=request.get("explore", "thompson"), seed=request.get("seed"),
                        diversity=request.get("diversity", DIVERSITY), recent=request.get("recent"))
        if op == "choice":
            return {"user": update_choice(user, request["courses"], request.get("chosen"))}
        if op == "review":
            if not isinstance(request.get("liked"), bool):
                raise PreferenceError("bad_request", "liked 는 true/false")
            u, states = update_review(user, request.get("items_state"), request["item"], request["liked"])
            return {"user": u, "items_state": states}
        raise PreferenceError("bad_request", f"모르는 op: {op}")
    except PreferenceError as e:
        return {"error": {"code": e.code, "message": str(e)}}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return {"error": {"code": "bad_request", "message": f"요청 형식 오류: {e}"}}
    except Exception as e:  # 호출한 쪽은 error 키만 본다
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
