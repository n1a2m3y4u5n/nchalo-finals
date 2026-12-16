"""동승 성사 확률 (이슈 #134). 실행 시에는 표준 라이브러리만 쓰고 engine 을 import 하지 않는다.

    "이 귀가지·성별·일행 수·구매자 수·종료 창 폭이면, 같은 밤 모의 구매자 가운데 같이 탈 조가 생길 확률"

- 확률의 근거는 모의 구매자다(basis="simulation"). 실제 구매자 관측이 아니고 성사율 실측도 아니다.
  라벨은 오프라인에서 engine.router.synth_buyers 와 engine.grouping.form_groups 로 만들었다(ml/train_ride_match.py).
- 모델: 로지스틱 회귀 + isotonic 보정. 계수·보정표·지역별 수요 요약은 ml/models/ride_match.json 한 파일에 있다.
  지역 수요(od_demand)는 학습 때 방위·거리·비중으로 줄여 이 파일에 넣었으므로 실행 시 data/ 를 읽지 않는다.
- p_low 는 보정 하한이다. 같은 예측값 구간에서 모의 구매자 풀(시드) 단위 관측 성사율이 10% 확률로 이보다 낮았던 정도를 뺐다.
- 특징: 귀가지 거리, 귀가 방위 ±35° 안 수요 비중, 성별, 일행 수, 구매자 수(출석률 반영), 종료 창 폭.

입력 범위 밖은 학습 격자 가장자리로 잘라 계산하고 assumptions.clamped 에 적는다
(구매자 200명 초과·창 70분 초과·거리 초과는 낮은 쪽으로 자르므로 보수적이다. 구매자 10명 미만은 10명 값에 n/10 을 곱한다).
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path

MODEL_ID = "ride-match-0.1"
MODEL_PATH = Path(__file__).resolve().parent / "models" / "ride_match.json"
PRIOR_P = 0.65          # 기획안 사전 Beta(13, 7)의 평균. 비교 기준이지 근거가 아니다.
CONE_DEG = 35.0         # grouping.ANGLE_WINDOW 와 같은 값
MEAN_PARTY = 1.45       # synth_buyers: 45%가 2인 일행(관측 일행당 평균 인원)
FEATURES = ("ln_n", "width", "ln_dist", "cone", "ln_lam", "g_F", "g_U", "ps2", "ps3", "ps4", "gU_ln_n", "ps4_ln_n")
MAX_PARTY = 4
SIMULATION_NOTE = ("모의 구매자(synth_buyers)를 같은 밤에 뽑아 귀가 그룹(form_groups)이 내 일행을 묶는 비율이다. "
                   "실제 구매자 관측이 아니고 실측 성사율이 아니다. 해외 실증은 9.8~20.8%.")


class RideMatchError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@lru_cache(maxsize=None)
def load_model(path: str | None = None) -> dict | None:
    p = Path(path) if path else MODEL_PATH
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ---------------------------------------------------------------- 기하(engine.geo 와 같은 식, 복사)
def _dist_km(a: tuple, b: tuple) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def _bearing(a: tuple, b: tuple) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _angle_gap(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def norm_gender(g) -> str:
    """engine.grouping.norm_gender 와 같은 규칙(F, M, 그 밖은 U)."""
    s = str(g or "").strip().lower()
    if s in ("f", "female", "w", "woman", "여", "여자", "여성"):
        return "F"
    if s in ("m", "male", "man", "남", "남자", "남성"):
        return "M"
    return "U"


# ---------------------------------------------------------------- 특징
def cone_share(area: dict, home: tuple) -> tuple[float, float]:
    """(귀가 방위 ±35° 안 수요 비중, 중심에서 귀가지까지 km). area: {"center", "demand": [[방위, 거리, 비중], ...]}"""
    c = tuple(area["center"])
    bh = _bearing(c, home)
    tot = sum(s for _, _, s in area["demand"]) or 1.0
    near = sum(s for b, _, s in area["demand"] if _angle_gap(b, bh) <= CONE_DEG)
    return near / tot, _dist_km(c, home)


def lam(n_eff: float, cone: float, gender: str, party: int, pc: dict) -> float:
    """포아송 해석식의 기대 동승 후보 일행 수. 내 방향 부채꼴 안에 떨어지는 다른 일행 수에 가중을 곱한다."""
    g = pc["gU"] if gender == "U" else 1.0
    return pc["c"][party - 1] * (n_eff / MEAN_PARTY) * cone * g


def poisson_p(n_eff: float, cone: float, gender: str, party: int, pc: dict) -> float:
    return 1.0 - math.exp(-lam(n_eff, cone, gender, party, pc))


def feature_vector(model_or_pc: dict, cone: float, dist_km: float, gender: str, party: int, n_eff: float,
                   width_min: float) -> list[float]:
    """FEATURES 순서의 특징. n_eff 는 출석률을 곱한 구매자 수, width_min 은 종료 창 폭(분)."""
    ln_n = math.log(max(1.0, n_eff))
    lm = lam(n_eff, cone, gender, party, model_or_pc)
    return [ln_n, width_min / 60.0, math.log1p(dist_km), cone, math.log1p(lm),
            1.0 if gender == "F" else 0.0, 1.0 if gender == "U" else 0.0,
            1.0 if party == 2 else 0.0, 1.0 if party == 3 else 0.0, 1.0 if party == 4 else 0.0,
            ln_n if gender == "U" else 0.0, ln_n if party == 4 else 0.0]


# ---------------------------------------------------------------- 모델
def _iso_apply(xs: list, ys: list, x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    if xs[hi] == xs[lo]:
        return ys[hi]
    return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo])


def raw_logit_p(model: dict, vec: list[float]) -> float:
    z = model["intercept"] + sum(c * (v - m) / s for c, v, m, s in zip(model["coef"], vec, model["mean"], model["scale"]))
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def calibrated(model: dict, raw: float) -> float:
    return min(1.0, max(0.0, _iso_apply(model["iso_x"], model["iso_y"], raw)))


def lower_band(model: dict, p: float) -> float:
    edges, delta = model["band_edges"], model["band_delta"]
    k = 0
    while k < len(delta) - 1 and p >= edges[k + 1]:
        k += 1
    return max(0.0, p - delta[k])


def _width_minutes(w) -> float:
    """종료 창 폭(분). 숫자(분) 또는 [시작, 끝] ISO 문자열 두 개."""
    if isinstance(w, bool):
        raise RideMatchError("bad_request", "end_window 는 분(숫자) 또는 [시작, 끝] ISO 시각이다")
    if isinstance(w, (int, float)):
        v = float(w)
    elif isinstance(w, (list, tuple)) and len(w) == 2:
        try:
            a, z = datetime.fromisoformat(str(w[0])), datetime.fromisoformat(str(w[1]))
            v = abs((z - a).total_seconds()) / 60.0
        except (TypeError, ValueError) as e:
            raise RideMatchError("bad_request", f"end_window 시각 오류: {e}") from e
    else:
        raise RideMatchError("bad_request", "end_window 는 분(숫자) 또는 [시작, 끝] ISO 시각이다")
    if not math.isfinite(v) or v <= 0:
        raise RideMatchError("bad_request", "end_window 폭은 0보다 커야 한다")
    return v


def _num(v, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise RideMatchError("bad_request", f"{name} 는 유한한 숫자여야 한다")
    return float(v)


def _ride_match(req: dict, model: dict | None) -> dict:
    if model is None:
        raise RuntimeError("모델 파일 없음: ml/models/ride_match.json")
    if not isinstance(req, dict):
        raise RideMatchError("bad_request", "요청은 객체여야 한다")
    area_id = req.get("area")
    if not isinstance(area_id, str) or not area_id:
        raise RideMatchError("bad_request", "area 가 필요하다")
    area = model["areas"].get(area_id)
    if area is None:
        raise RideMatchError("unknown_area", f"모르는 지역: {area_id} (지원: {', '.join(sorted(model['areas']))})")
    home = req.get("home")
    if not isinstance(home, dict) or "lat" not in home or "lng" not in home:
        raise RideMatchError("bad_request", "home 은 {lat, lng} 여야 한다")
    lat, lng = _num(home["lat"], "home.lat"), _num(home["lng"], "home.lng")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise RideMatchError("bad_request", "home 좌표가 범위 밖이다")
    gender_in = req.get("gender")
    if gender_in is not None and not isinstance(gender_in, str):
        raise RideMatchError("bad_request", "gender 는 문자열(F, M, U)이어야 한다")
    gender = norm_gender(gender_in)
    party = req.get("party_size", 1)
    if isinstance(party, bool) or not isinstance(party, int) or not 1 <= party <= MAX_PARTY:
        raise RideMatchError("bad_request", f"party_size 는 1~{MAX_PARTY} 정수여야 한다")
    n_buy = req.get("n_buyers", model["defaults"]["n_buyers"])
    if isinstance(n_buy, bool) or not isinstance(n_buy, int) or not 1 <= n_buy <= 100000:
        raise RideMatchError("bad_request", "n_buyers 는 1 이상의 정수여야 한다")
    att = req.get("attendance", 1.0)
    att = _num(att, "attendance")
    if not 0.05 <= att <= 1.0:
        raise RideMatchError("bad_request", "attendance 는 0.05~1.0 이어야 한다")
    width = _width_minutes(req["end_window"]) if req.get("end_window") is not None else float(model["defaults"]["width_min"])

    g = model["grid"]
    cone, dist = cone_share(area, (lat, lng))
    n_eff = n_buy * att
    clamped = {}
    lo_n, hi_n = g["n_eff"]
    n_use = min(max(n_eff, lo_n), hi_n)
    if n_eff > hi_n:
        clamped["n_buyers"] = f"{hi_n:g}명으로 잘라 계산(더 큰 값은 확률이 더 높을 수 있어 보수적)"
    elif n_eff < lo_n:
        clamped["n_buyers"] = f"{lo_n:g}명 값에 n/{lo_n:g} 를 곱함(학습 격자 아래)"
    w_use = min(max(width, g["width_min"][0]), g["width_min"][1])
    if w_use != width:
        clamped["end_window_min"] = f"{w_use:g}분으로 잘라 계산"
    d_use = min(dist, g["dist_km"][1])
    if d_use != dist:
        clamped["home_dist_km"] = f"{d_use:g}km로 잘라 계산"
    vec = feature_vector(model["poisson"], cone, d_use, gender, party, n_use, w_use)
    p = calibrated(model, raw_logit_p(model, vec))
    if n_eff < lo_n:
        p *= n_eff / lo_n
    p_low = lower_band(model, p)
    notes = []  # 해당할 때만 붙는 추가 주의
    if gender == "U":
        notes.append("성별 미상은 모의에서 같은 일행끼리만 타거나 4팀 이상 대형 조에서만 묶여 성사가 거의 0이다(엔진 규칙). 성별을 알려 주면 확률이 올라간다.")
    if party == MAX_PARTY:
        notes.append("4인 일행은 중형 택시가 가득 차 모의에서 거의 묶이지 않는다(6인 대형 조만 가능).")
    return {
        "p_match": round(p, 3), "p_low": round(min(p_low, p), 3), "basis": "simulation",
        "assumptions": {
            "simulated_buyers": True, "label": "같은 밤 모의 구매자 풀에서 내 일행이 2팀 이상 조(절감 20% 이상)로 묶임",
            "area": area_id, "party_size": party, "gender": gender, "n_buyers": n_buy, "attendance": att,
            "n_effective": round(n_eff, 1), "end_window_min": round(width, 1), "home_dist_km": round(dist, 1),
            "demand_in_cone_share": round(cone, 3), "p_low_meaning": "모의 구매자 풀 10% 확률로 이보다 낮은 관측 성사율(보정 하한)",
            "vs_prior": PRIOR_P, "pilot_range": "해외 실증 9.8~20.8%(분모가 달라 직접 비교하지 않음)",
            "note": SIMULATION_NOTE, "notes": notes, "clamped": clamped},
        "model": MODEL_ID}


def ride_match(req: dict, *, model: dict | None = None) -> dict:
    """동승 성사 확률. 예외를 던지지 않고, 실패하면 {"error": {"code", "message"}}.

    req: {"area": "jamsil", "home": {"lat", "lng"}, "gender": "F|M|U", "party_size": 1~4, "n_buyers": 36,
          "end_window": 분(숫자) 또는 [시작, 끝] ISO, "attendance": 1.0(선택)}
    오류 코드: bad_request, unknown_area, internal.
    """
    m = load_model() if model is None else model
    try:
        return _ride_match(req, m)
    except RideMatchError as e:
        return {"error": {"code": e.code, "message": str(e)}}
    except Exception as e:  # 호출한 쪽은 error 키만 본다
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
