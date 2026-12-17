"""실측 귀가 라벨: 행사 밤의 피크·T50·T90 (실시간 도시데이터 수집기 /history, #253).

행사장 옆 도시데이터 장소(OA-21285)의 10분 인구 범위로 '행사 밤'을 찾고, 행사 뒤 인파가 평소 수준으로
돌아가는 시간을 잰다. 엔진의 개찰 분포(engine/simulate.py EXIT_FIT, EXIT_FIT_CONCERT) T90 과 견주는 라벨이다.

방법
  - 값 = (ppltn_min + ppltn_max) / 2, 같은 ppltn_time 은 하나만(dedupe). 밤 = 그날 12:00 ~ 다음 날 03:00.
  - 저녁 피크 = 그날 14:00~23:59 최대. 장소 기준 = 모든 날 저녁 피크의 중앙값(행사 밤도 섞여 있어 보수적).
  - 평소 수준(baseline band) = 행사 밤이 아닌 날, 같은 시각(10분 칸)의 중앙값. 초과 인원 = 값 − 평소 수준.
  - 행사 밤 = 저녁 피크 ≥ 1.6 × 장소 기준, 그리고 기준보다 3,000명 이상 많음.
  - 종료 시각 근사 = 감소 시작: 피크 뒤 '피크의 80% 이상'인 마지막 관측(공연 중 출렁임은 넘김). 실제 종료 시각은 모른다.
  - T50·T90 = 감소 시작 뒤 초과 인원이 감소 시작 때 초과의 50%·10% 이하로 처음 떨어진 시각까지(분).
  - quality: 피크 앞뒤에 한 관측만 크게 튀었다 돌아오는 '깜빡임'이 있으면 noisy(비교 요약에서 뺀다).
  - 지하철 승차 피크 = 감소 시작 −30분 ~ T90 +30분 사이 sub_10_on(10분 승차, 범위 중간값) 최대.

한계(숫자를 읽을 때 꼭 같이 볼 것)
  - 표본이 작다: 11-24 이후 몇 주라 행사 밤은 장소별 1~6회, 전부 8~10밤 안팎이다. 분포 적합이 아니라 점검용이다.
  - 해상도 10분(수집 간격·도시데이터 갱신 간격). 고척돔(POI086)처럼 30분 장소도 있다. T50·T90 은 ±10분 이상 흔들린다.
  - 인구 범위는 구간 값(예: 19,000~19,500)이라 상한에 걸려 평평한 피크가 생긴다(감소 시작이 늦게 잡힘).
  - 장소 면적 인구라 관객만이 아니다. 엔진 T90 은 '역 개찰' 시각이고 여기는 '지역 인구 초과분 소멸'이라 정의가 다르다.
  - 11~12월은 야구 비시즌이라 종합운동장 밤도 공연·기타 행사다(스포츠 라벨은 아직 없다).

실행: python -P pipeline/build_dispersal_labels.py [--from 2026-11-24] [--to 2026-12-17] [--cache DIR] [--offline]
출력: pipeline/work/dispersal_labels.json (data/ 에는 쓰지 않는다). 원자료 캐시: pipeline/work/history/ (커밋 안 함).
출처: 서울 열린데이터광장 서울시 실시간 도시데이터(OA-21285), 자체 수집기(nchalo-collector) 재배포.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PIPE = Path(__file__).resolve().parent
OUT = PIPE / "work" / "dispersal_labels.json"
CACHE = PIPE / "work" / "history"
URL = "https://nchalo-collector.fly.dev/history"
KST = timezone(timedelta(hours=9))

# 행사장 옆 도시데이터 장소. kind 는 이 기간(11~12월) 그 장소 행사의 종류다(야구 비시즌).
PLACES = {
    "POI109": {"venue": "잠실종합운동장", "station": "종합운동장", "kind": "concert"},
    "POI118": {"venue": "잠실새내역(종합운동장 0.9km)", "station": "잠실새내", "kind": "concert"},
    "POI127": {"venue": "올림픽공원(KSPO DOME 등)", "station": "올림픽공원", "kind": "concert"},
    "POI086": {"venue": "고척돔", "station": "구일", "kind": "concert"},
}
EVENT_RATIO = 1.6
PEAK_FROM, PEAK_TO = "14:00", "23:59"
PLATEAU = 0.80               # 감소 시작 = 피크 뒤 '피크의 80% 이상'인 마지막 관측(공연 중 작은 출렁임은 넘긴다)
FLICKER = 0.3                # 한 관측만 피크의 30% 넘게 튀었다 돌아오면 '깜빡임'(도시데이터 값 뒤집힘) → quality=noisy
MIN_EXCESS = 3000            # 저녁 피크가 장소 기준보다 이만큼은 커야 행사 밤(작은 행사·잡음 제외)
FIELDS = "ppltn_min,ppltn_max,sub_10_on,sub_10_off,n_events"


def fetch(code: str, t_from: str, t_to: str, cache: Path, offline: bool = False, tries: int = 4) -> dict:
    """/history 를 받아 cache/h_{code}.json 에 둔다. offline 이거나 실패하면 캐시를 쓴다."""
    p = cache / f"h_{code}.json"
    if not offline:
        import httpx
        for i in range(tries):
            try:
                r = httpx.get(URL, params={"code": code, "from": t_from, "to": t_to, "fields": FIELDS,
                                           "dedupe": 1, "limit": 20000}, timeout=120)
                r.raise_for_status()
                doc = r.json()
                cache.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                return doc
            except Exception as e:  # noqa: BLE001 — 수집기가 바쁘면(503) 잠시 쉬고 다시
                print(f"  {code} 받기 실패 {i + 1}/{tries}: {e}", file=sys.stderr)
                time.sleep(5 * (i + 1))
    if p.is_file():
        print(f"  {code}: 캐시 사용 {p}", file=sys.stderr)
        return json.loads(p.read_text(encoding="utf-8"))
    raise RuntimeError(f"{code}: 받지 못했고 캐시도 없음")


def _mid(v):
    if isinstance(v, (list, tuple)):
        v = [x for x in v if x is not None]
        return sum(v) / len(v) if v else None
    return v


def series(rows: list[dict]) -> dict[str, dict]:
    """ppltn_time → {"pop", "sub_on"} (같은 시각은 처음 것)."""
    out: dict = {}
    for r in rows:
        t = r.get("ppltn_time")
        if not t or t in out or r.get("ppltn_min") is None or r.get("ppltn_max") is None:
            continue
        out[t] = {"pop": (float(r["ppltn_min"]) + float(r["ppltn_max"])) / 2, "sub_on": _mid(r.get("sub_10_on")),
                  "n_events": r.get("n_events")}
    return out


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


def _night_of(t: datetime) -> str:
    return (t - timedelta(hours=12)).date().isoformat() if t.hour < 12 else t.date().isoformat()


def _slot(t: datetime) -> str:
    return f"{t.hour:02d}:{t.minute // 10 * 10:02d}"


def detect(code: str, ser: dict) -> dict:
    """장소 하나: 행사 밤 목록과 밤별 라벨."""
    pts = sorted((_dt(k), v) for k, v in ser.items())
    nights: dict = {}
    for t, v in pts:
        if t.hour < 12 and t.hour >= 3:
            continue
        nights.setdefault(_night_of(t), []).append((t, v))
    peaks = {}
    for d, arr in nights.items():
        ev = [(t, v) for t, v in arr if t.date().isoformat() == d and PEAK_FROM <= t.strftime("%H:%M") <= PEAK_TO]
        if ev:
            peaks[d] = max(ev, key=lambda x: x[1]["pop"])
    if not peaks:
        return {"median_evening_peak": None, "nights": []}
    med = statistics.median(v["pop"] for _, v in peaks.values())
    event_days = {d for d, (_, v) in peaks.items() if v["pop"] >= EVENT_RATIO * med and v["pop"] - med >= MIN_EXCESS}
    band: dict = {}
    for d, arr in nights.items():
        if d in event_days:
            continue
        for t, v in arr:
            band.setdefault(_slot(t), []).append(v["pop"])
    base = {k: statistics.median(v) for k, v in band.items()}
    out = []
    for d in sorted(event_days):
        arr = nights[d]
        t_pk, v_pk = peaks[d]
        i = next(j for j, (t, _) in enumerate(arr) if t == t_pk)
        j = max(k for k in range(i, len(arr)) if arr[k][1]["pop"] >= PLATEAU * v_pk["pop"])
        t_end = arr[j][0]
        b0 = base.get(_slot(t_end), med)
        exc0 = max(1.0, arr[j][1]["pop"] - b0)     # 감소 시작 시점의 초과 인원
        t50 = t90 = None
        for t, v in arr[j + 1:]:
            exc = v["pop"] - base.get(_slot(t), med)
            m = (t - t_end).total_seconds() / 60
            if t50 is None and exc <= 0.5 * exc0:
                t50 = m
            if exc <= 0.1 * exc0:
                t90 = m
                break
        lo = t_end - timedelta(minutes=30)
        hi = t_end + timedelta(minutes=(t90 if t90 is not None else 180) + 30)
        subs = [(t, v["sub_on"]) for t, v in arr if lo <= t <= hi and v["sub_on"] is not None]
        sp = max(subs, key=lambda x: x[1]) if subs else (None, None)
        win = [v["pop"] for t, v in arr if t_pk - timedelta(minutes=60) <= t <= hi]
        flick = sum(1 for a, b, c in zip(win, win[1:], win[2:])
                    if abs(b - a) > FLICKER * v_pk["pop"] and abs(c - a) < 0.1 * v_pk["pop"])
        step = statistics.median([(b[0] - a[0]).total_seconds() / 60 for a, b in zip(arr, arr[1:])]) if len(arr) > 1 else None
        out.append({"date": d, "peak_time": t_pk.strftime("%H:%M"), "peak_pop": int(v_pk["pop"]),
                    "peak_ratio": round(v_pk["pop"] / med, 2), "decline_start": t_end.strftime("%H:%M"),
                    "baseline_at_end": int(b0), "T50_min": t50, "T90_min": t90,
                    "subway_on_peak_10min": sp[1], "subway_on_peak_time": sp[0].strftime("%H:%M") if sp[0] else None,
                    "resolution_min": step, "n_events_field": v_pk.get("n_events"),
                    "quality": "noisy" if flick else "ok", "flicker_count": flick})
    return {"median_evening_peak": med, "n_days": len(peaks), "nights": out}


def build(t_from: str, t_to: str, cache: Path, offline: bool) -> dict:
    places = {}
    for code, meta in PLACES.items():
        doc = fetch(code, t_from, t_to, cache, offline)
        res = detect(code, series(doc.get("rows") or []))
        places[code] = {**meta, "rows": doc.get("count"), "truncated": doc.get("truncated"),
                        "from": doc.get("from"), "to": doc.get("to"), **res}
    n = sum(len(p["nights"]) for p in places.values())
    return {"built_at": datetime.now(KST).isoformat(timespec="seconds"), "source": URL + " (OA-21285 재배포)",
            "method": {"event_ratio": EVENT_RATIO, "peak_window": [PEAK_FROM, PEAK_TO], "plateau": PLATEAU,
                       "T50": "초과 인원 ≤ 50%", "T90": "초과 인원 ≤ 10%",
                       "min_excess": MIN_EXCESS,
                       "end_time": "감소 시작(피크 뒤 피크의 80% 이상인 마지막 관측)으로 근사 — 실제 종료 시각 아님",
                       "baseline_band": "행사 밤이 아닌 날 같은 10분 칸 중앙값"},
            "n_event_nights": n,
            "caveats": [f"표본이 작다: 행사 밤 {n}회(장소 {len(places)}곳, 겹치는 장소 포함). 분포 적합이 아니라 점검용",
                        "해상도 10분(일부 장소 30분): T50·T90 은 ±10분 이상 흔들린다",
                        "종료 시각은 감소 시작으로 근사했다. 인구는 범위 값이라 상한에서 평평해질 수 있다",
                        "지역 인구 초과분이지 관객 수가 아니다. 엔진 T90(역 개찰)과 정의가 다르다",
                        "11~12월은 야구 비시즌이라 모든 라벨이 공연·기타 행사 밤이다",
                        "행사장과 먼 장소(잠실역·잠실관광특구)도 같은 시각 함께 튀면 값 이상일 수 있다"
                        "(12-09 15~17시 잠실 일대가 그랬다: 올림픽공원 12-09 는 quality=noisy)"],
            "places": places}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="t_from", default="2026-11-24")
    ap.add_argument("--to", dest="t_to", default=datetime.now(KST).date().isoformat() + "T23:59")
    ap.add_argument("--cache", default=str(CACHE))
    ap.add_argument("--offline", action="store_true", help="수집기를 부르지 않고 캐시만 쓴다")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    doc = build(a.t_from, a.t_to, Path(a.cache), a.offline)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for code, p in doc["places"].items():
        for r in p["nights"]:
            print(f"{p['venue']}\t{r['date']}\tpeak {r['peak_time']} ({r['peak_pop']:,}) 감소 {r['decline_start']}\t"
                  f"T50 {r['T50_min']}\tT90 {r['T90_min']}\tsub_on {r['subway_on_peak_10min']}")
    print(f"→ {a.out} (행사 밤 {doc['n_event_nights']}회)")


if __name__ == "__main__":
    main()
