"""역 앞 대기 인원 예측 베이스라인 (이슈 #4, #45).

입출력은 contracts/predict.schema.json을 따른다. 표준 라이브러리만 쓴다.

모델: 1분 단위 유체 대기열.
  대기(t+1) = max(0, 대기(t) + 도착(t) - 처리용량(t))
  도착 = 평소 승차 인원 + 행사 관객 × 역 개찰 시각 분포(행사 종료 기준)
  개찰 시각 분포는 engine/simulate.py 와 같은 실측 적합 모수를 옮겨 쓴다(engine 코드는 import 하지 않는다):
    F(t) = p + (1 − p)·Γ(t − 5; k, θ), 종료 전 퇴장 p 는 종료 전 60분에 고르게.
    스포츠·모름: 종합운동장역 2023~25 화~금 행사 밤 249회 적합. 공연·축제: 비야구 행사 밤 163회 적합.
  주의: 이 분포는 이미 개찰구를 지난 흐름이다. 역 앞 줄에 합류한 시각이 아니므로 '대리 도착'으로만 쓴다.
    두 분포 모두 잠실에서 맞춘 값이라 다른 지역 역에서는 빌려 쓴 가정이다.
  처리용량, 평소 승차 = data/station_capacity.json의 시간대별 값(18:00~25:00). 막차 뒤에는 0.
  그 파일에 없는 역·시간대는 data/transit.json의 평소 이용객으로 대신한다.

대기 인원 실측은 없다. queue_people 의 실제 오차는 모른다.
p10/p90 은 실측으로 보정한 예측 구간이 아니라, 역으로 오는 인원을 ±30% 바꾼 민감도다.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

MODEL_VERSION = "baseline-0.3"
MODEL_VERSION_OBS = "baseline-0.3-obs"  # Params(observed_totals=True) 로 총량을 실측 역별 초과 승차에서 잡은 응답
_ROOT = Path(__file__).resolve().parent.parent
_FIXTURES = Path(__file__).resolve().parent / "fixtures"


@dataclass(frozen=True)
class Params:
    transit_share: float = 1.0   # 행사장 역이 아닐 때만: 관객 중 이 역으로 오는 비율. 가정(전원)이고 실측 근거 없음
    observed_totals: bool = False  # True: 행사장 역이면 data/linger.json 의 실측 밤별 역 초과 승차 분포로 총량을 잡는다(#108)
    big_night_share: float = 0.1  # 실측 총량: 밤별 초과 승차 중 상위 이 비율(최소 5밤)을 '관객이 가득 찬 큰 밤'으로 본다
    min_window_share: float = 0.3  # 21~23시 창이 개찰 분포를 이보다 적게 덮으면 이 값으로 나눈다(늦게 끝난 행사 과대 환산 방지)
    arrival: str = "gamma"       # "gamma": 실측 개찰 분포(기본) | "triangle": 이전 손 모양(비교용)
    egress_min: int = 20         # triangle 전용: 귀가 인파가 이어지는 시간(분)
    egress_peak_min: int = 10    # triangle 전용: 인파가 가장 몰리는 시점(분)
    share_spread: float = 0.3    # p10/p90용 민감도: 역으로 오는 인원을 ±30% 흔든다
    warmup_min: int = 180        # start 이전부터 미리 돌려 쌓인 줄을 반영
    fallback_capacity_factor: float = 3.0  # 처리용량 파일에 없을 때: 평소 최대 시간대 이용객 x 이 값


# 행사 종료 기준 역 개찰 시각 분포. engine/simulate.py EXIT_FIT, EXIT_FIT_CONCERT 와 같은 값.
EXIT_CURVES = {
    "sports": {"p_early": 0.0915, "early_min": 60.0, "d0_min": 5.0, "k": 1.663, "theta_min": 15.41,
               "source": "OA-12921 종합운동장(2) 2023~2025 4~9월 화~금 행사 밤 249회 적합"},
    "concert": {"p_early": 0.0433, "early_min": 60.0, "d0_min": 5.0, "k": 0.989, "theta_min": 29.4,
                "source": "비야구 행사 밤 163회(KSPO 등) 적합"},
}
CONCERT_KINDS = ("concert", "performance", "festival", "show")
CONCERT_WORDS = ("콘서트", "공연", "축제", "클래식", "무용", "연극", "국악", "뮤지컬", "오페라", "페스티벌")


def curve_kind(event: dict | None) -> str:
    """행사 종류로 개찰 분포를 고른다. engine/simulate.py default_calibration 과 같은 규칙(모르면 스포츠)."""
    e = event or {}
    kind = str(e.get("kind") or "").lower()
    cat = str(e.get("category") or "")
    return "concert" if kind in CONCERT_KINDS or any(w in cat for w in CONCERT_WORDS) else "sports"


def _gammainc(a: float, x: float) -> float:
    """정규화 하한 불완전 감마 함수 P(a, x) = 감마(a, 1) 누적분포. 급수/연분수(표준 라이브러리만)."""
    if x <= 0:
        return 0.0
    lead = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1.0 / a
        n = a
        for _ in range(1000):
            n += 1
            term *= x / n
            total += term
            if abs(term) < abs(total) * 1e-14:
                break
        return min(1.0, total * lead)
    tiny = 1e-300
    b = x + 1 - a
    c, d = 1 / tiny, 1 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        step = d * c
        h *= step
        if abs(step - 1) < 1e-14:
            break
    return max(0.0, 1 - lead * h)


def exit_cdf(t: float, curve: dict) -> float:
    """종료 후 t분까지 개찰한 관객 비율 F(t). t < 0 은 종료 전 퇴장(앞 60분에 고르게)."""
    p, early = curve["p_early"], curve["early_min"]
    if t <= -early:
        return 0.0
    if t < 0:
        return p * (t + early) / early
    return p + (1 - p) * _gammainc(curve["k"], max(0.0, t - curve["d0_min"]) / curve["theta_min"])


class PredictError(ValueError):
    """code: bad_request | unknown_station | unknown_event | out_of_range | internal"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _norm_id(station_id: str) -> str:
    return str(station_id).lstrip("0") or "0"


def _pick(name: str) -> Path:
    real = _ROOT / "data" / name
    return real if real.exists() else _FIXTURES / name.replace(".json", ".sample.json")


@lru_cache(maxsize=None)
def load_stations(path: str | None = None) -> dict:
    """transit.json 형식({"subway": [...]})을 읽어 역 이름·역 코드 -> 역 정보로 만든다."""
    raw = json.loads(Path(path or _pick("transit.json")).read_text(encoding="utf-8"))
    out = {}
    for s in raw["subway"]:
        out[s["name"]] = s
        for sid in s.get("station_ids", []):
            out[_norm_id(sid)] = s
    return out


@lru_cache(maxsize=None)
def load_events(path: str | None = None) -> dict:
    """events.json 형식(행사 목록)을 읽어 행사 ID -> 행사로 만든다."""
    raw = json.loads(Path(path or _pick("events.json")).read_text(encoding="utf-8"))
    return {e["id"]: e for e in raw}


def _service_minute(t: datetime) -> int:
    """하루를 05:00에 끊은 분. 00:30은 전날 영업의 24:30으로 센다."""
    return t.hour * 60 + t.minute + (1440 if t.hour < 5 else 0)


@lru_cache(maxsize=None)
def load_capacity(path: str | None = None) -> dict:
    """station_capacity.json을 읽어 역 이름 -> [(분, 처리용량/분, 평소 승차/분)] (분 오름차순)으로 만든다."""
    raw = json.loads(Path(path or _pick("station_capacity.json")).read_text(encoding="utf-8"))
    out = {}
    for s in raw["stations"]:
        rows = [(_service_minute(datetime.fromisoformat(p["t"])), p["capacity_per_min"] * p.get("availability", 1.0),
                 p["background_per_min"]) for p in s["profile"]]
        out[s["name"]] = sorted(rows)
    return out


def _station_name(label: str) -> str:
    """'올림픽공원(9)' → '올림픽공원'."""
    return label.split("(")[0].strip()


@lru_cache(maxsize=None)
def load_linger(path: str | None = None) -> dict:
    """linger.json 을 읽어 역 이름 -> {venue, share, sports:[...], concert:[...]} (밤별 그 역의 21~23시 초과 승차).

    share 는 행사장 권역 초과 승차 중 이 역(호선 합산) 몫. 종합운동장(POI109)은 4~9월 밤을 스포츠,
    그 밖의 밤을 공연으로 나누고, 다른 행사장은 밤 종류를 모르므로 두 목록이 같다.
    파일이 없으면(표본 fixture 도 없다) 빈 dict: 호출한 쪽이 가정 경로로 간다.
    """
    src = Path(path) if path else _ROOT / "data" / "linger.json"
    if not src.exists():
        return {}
    raw = json.loads(src.read_text(encoding="utf-8"))
    out: dict = {}
    for code, v in raw.get("venues", {}).items():
        nights = v.get("nights") or []
        per: dict[str, list] = {}
        for nt in nights:
            by = nt.get("venue_excess_by_station") or {_station_name(v["venue_stations"][0]): nt.get("venue_excess", 0)}
            month = int(str(nt["date"])[5:7])
            agg: dict[str, float] = {}
            for label, x in by.items():
                agg[_station_name(label)] = agg.get(_station_name(label), 0.0) + float(x)
            for name, x in agg.items():
                per.setdefault(name, []).append((month, x))
        total = sum(x for rows in per.values() for _, x in rows) or 1.0
        for name, rows in per.items():
            share = sum(x for _, x in rows) / total
            if name in out and out[name]["share"] >= share:
                continue
            all_x = [x for _, x in rows]
            if code == "POI109":
                sports = [x for m, x in rows if 4 <= m <= 9]
                concert = [x for m, x in rows if not 4 <= m <= 9]
            else:
                sports = concert = all_x
            out[name] = {"venue": code, "share": round(share, 4), "n_nights": len(rows),
                         "sports": sorted(sports), "concert": sorted(concert)}
    return out


def _quantile(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    i = q * (len(xs) - 1)
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def venue_reference_attendance(venue_code: str, events: dict | None) -> float:
    """그 행사장에서 알려진 가장 큰 행사 규모(events 의 좌석 수·예상 관객 수 최댓값). 없으면 0."""
    best = 0.0
    for e in (events or {}).values():
        if e.get("venue_code") != venue_code:
            continue
        seats = (e.get("attendance_basis") or {}).get("seats")
        best = max(best, float(seats or 0), float(e.get("expected_attendance") or 0))
    return best


def observed_totals(station_name: str, event: dict, linger: dict, p: "Params",
                    ref_attendance: float = 0.0) -> tuple[float, float, float] | None:
    """행사장 역이면 (p10, 중앙값, p90) 행사 관련 총 개찰 인원. 아니면 None.

    linger 의 밤별 값에는 그날 관객 수가 없다. 그래서 행사 규모로 밤을 고른다.
      1. 그 역의 밤별 초과 승차 중 상위 big_night_share(최소 5밤)를 '관객이 가득 찬 큰 밤'으로 본다.
      2. 이 행사의 규모비 f = min(1, 관객 수 / ref_attendance) (ref = 그 행사장의 알려진 가장 큰 행사 규모).
      3. 총량 = f x 큰 밤 초과 승차의 p10·중앙값·p90. 규모가 가장 크면 큰 밤 분포의 위쪽, 절반이면 절반.
    ref 를 모르면(행사 목록에 그 행사장이 없으면) None 이라 가정 경로로 간다.
    큰 밤을 '가득 찬 밤'으로 본 것과 ref 가 정확한 정원이라는 것은 가정이다. 밤별 관객 수 실측은 없다.
    21~23시 값은 이 행사의 종료 시각 기준으로 그 창이 덮는 개찰 분포 비율로 나눠 전체 인원으로 환산하고,
    관객 수가 있으면 그것을 넘지 않게 자른다.
    """
    row = linger.get(station_name)
    attendance = float((event or {}).get("expected_attendance") or 0)
    if not row or not event or ref_attendance <= 0 or attendance <= 0:
        return None
    kind = curve_kind(event)
    xs = row[kind] if len(row[kind]) >= 10 else sorted(row["sports"] + row["concert"])
    if not xs:
        return None
    big = xs[-max(5, math.ceil(len(xs) * p.big_night_share)):]
    f = min(1.0, attendance / ref_attendance)
    end = datetime.fromisoformat(event["end"])
    curve = EXIT_CURVES[kind]
    day = end - timedelta(hours=5)  # 영업일(05시 기준)의 21~23시
    w0 = datetime(day.year, day.month, day.day, 21, tzinfo=end.tzinfo)
    cover = exit_cdf((w0 + timedelta(hours=2) - end).total_seconds() / 60, curve) - exit_cdf((w0 - end).total_seconds() / 60, curve)
    cover = max(cover, p.min_window_share)
    return tuple(min(attendance, f * max(0.0, _quantile(big, q)) / cover) for q in (0.1, 0.5, 0.9))


def _flow(station: dict, profile: list | None, t: datetime, p: Params) -> tuple[float, float]:
    """시각 t의 (평소 승차/분, 처리용량/분)."""
    m = _service_minute(t)
    if profile and m >= profile[0][0]:
        row = next((r for r in reversed(profile) if r[0] <= m), profile[0])  # 마지막 값(막차 뒤 0)이 그 뒤로 이어진다
        return row[2], row[1]
    hourly = station["hourly"]
    cap = p.fallback_capacity_factor * max(max(hourly["weekday"]), max(hourly["weekend"])) / 60
    return hourly["weekend" if t.weekday() >= 5 else "weekday"][t.hour] / 60, cap


def _wave(minute: datetime, end: datetime | None, people: float, p: Params, curve: dict | None = None) -> float:
    """행사 관객의 분당 도착 인원. gamma: 구간 [x, x+1)의 개찰 비율, triangle: 이전 손 모양."""
    if end is None:
        return 0.0
    x = (minute - end).total_seconds() / 60
    if p.arrival == "gamma":
        c = curve or EXIT_CURVES["sports"]
        return people * (exit_cdf(x + 1, c) - exit_cdf(x, c))
    if not 0 <= x < p.egress_min:
        return 0.0
    if x < p.egress_peak_min:
        h = x / p.egress_peak_min
    else:
        h = (p.egress_min - x) / (p.egress_min - p.egress_peak_min)
    return people * h * 2 / p.egress_min  # 삼각형 넓이가 people이 되게


def _simulate(station: dict, profile: list | None, event: dict | None, start: datetime, n: int, step: int,
              p: Params, people: float | None = None) -> list[float]:
    end = datetime.fromisoformat(event["end"]) if event else None  # 행사 ID는 회차마다 따로다
    if people is None:
        people = float((event or {}).get("expected_attendance") or 0) * p.transit_share
    curve = EXIT_CURVES[curve_kind(event)]
    queue, sums = 0.0, [0.0] * n
    for m in range(-p.warmup_min, n * step):
        t = start + timedelta(minutes=m)
        base, capacity = _flow(station, profile, t, p)
        queue = max(0.0, queue + base + _wave(t, end, people, p, curve) - capacity)
        if m >= 0:
            sums[m // step] += queue
    return [round(s / step, 1) for s in sums]  # 구간 [t, t+step) 평균


def _predict(request: dict, params: Params, stations: dict | None, events: dict | None, capacity: dict | None,
             linger: dict | None = None) -> dict:
    try:
        start = datetime.fromisoformat(request["start"])
        horizon = int(request["horizon_min"])
        step = int(request.get("step_min") or 5)
        station_id = request["station_id"]
        inline = request.get("event")
        if inline is not None:  # 요청에 실려 온 행사 정보(#46). data/events.json에 없는 시연 행사용
            inline = {"end": datetime.fromisoformat(inline["end"]).isoformat(),
                      "expected_attendance": float(inline["expected_attendance"]),
                      # 규격 밖 선택 값: 있으면 개찰 분포 선택에만 쓴다(없으면 스포츠)
                      "kind": inline.get("kind"), "category": inline.get("category")}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise PredictError("bad_request", f"요청 형식 오류: {e}") from e
    if start.tzinfo is None:
        raise PredictError("bad_request", "start에 시간대 오프셋이 없다 (예: +09:00)")
    if not 5 <= horizon <= 240 or step not in (5, 10, 15) or horizon % step:
        raise PredictError("bad_request", "horizon_min은 5~240이고 step_min(5/10/15)의 배수여야 한다")

    table = load_stations() if stations is None else stations
    station = table.get(station_id) or table.get(_norm_id(station_id))  # 역 이름. 역 코드도 받는다
    if station is None:
        raise PredictError("unknown_station", f"모르는 역 이름: {station_id}")
    event = inline
    if event is None and request.get("event_id") is not None:
        event = (load_events() if events is None else events).get(request["event_id"])
        if event is None:
            raise PredictError("unknown_event", f"모르는 행사 ID: {request['event_id']}")

    profile = (load_capacity() if capacity is None else capacity).get(station["name"])
    n = horizon // step
    obs = None
    if params.observed_totals and event:
        lg = load_linger() if linger is None else linger
        row = lg.get(station["name"])
        ref = venue_reference_attendance(row["venue"], load_events() if events is None else events) if row else 0.0
        obs = observed_totals(station["name"], event, lg, params, ref)
    if obs:  # 실측 밤별 역 초과 승차의 p10·중앙값·p90 (#108)
        p10, mid, p90 = (_simulate(station, profile, event, start, n, step, params, people=x) for x in obs)
    else:    # 행사장 역이 아니면 관객 수 × 가정 비율, ±share_spread 민감도
        lo = replace(params, transit_share=params.transit_share * (1 - params.share_spread))
        hi = replace(params, transit_share=params.transit_share * (1 + params.share_spread))
        mid, p10, p90 = (_simulate(station, profile, event, start, n, step, q) for q in (params, lo, hi))
    return {
        "station_id": station_id,
        "model_version": MODEL_VERSION_OBS if obs else MODEL_VERSION,
        "points": [
            {"t": (start + timedelta(minutes=i * step)).isoformat(),
             "queue_people": mid[i], "p10": p10[i], "p90": p90[i]}
            for i in range(n)
        ],
    }


def predict(request: dict, *, params: Params = Params(), stations: dict | None = None,
            events: dict | None = None, capacity: dict | None = None, linger: dict | None = None) -> dict:
    """contracts/predict.schema.json의 request를 받아 response 또는 error를 돌려준다. 예외를 던지지 않는다."""
    try:
        return _predict(request if isinstance(request, dict) else {}, params, stations, events, capacity, linger)
    except PredictError as e:
        return {"error": {"code": e.code, "message": str(e)}}
    except Exception as e:  # 규격상 호출한 쪽은 error 키만 본다
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}
