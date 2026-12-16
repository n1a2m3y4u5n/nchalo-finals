"""서울시 인구 예측-실측 짝 학습표 빌더 (#133 인구 예측 보정 모델 입력).

자체 수집한 서울시 실시간 도시데이터(OA-21285)에서 "서울시가 낸 1~12시간 예측"과
"그 목표 시각에 실제로 관측된 값"을 짝지어 `ml/data/fcst_pairs.csv.gz` 로 쓴다.
원본(수백 MB)은 저장소에 넣지 않는다.

짝 규칙은 `collector/collector.py` 의 `score_forecasts` 와 같다(그 모듈의 함수를 그대로 쓴다).
- 발행(issue) = (장소, PPLTN_TIME). 같은 PPLTN_TIME 이 여러 번 수집되면 처음 값만 쓴다.
- h = FCST_PPLTN 목록의 순번 1~12, target_t = 그 항목의 FCST_TIME.
- 관측 = 같은 장소의 PPLTN_TIME 중 target_t ±15분 안에서 가장 가까운 것. 없으면 그 쌍은 버린다.
- 인구 값 = (min+max)/2. 한쪽만 있으면 있는 값.
- obs_at_issue_mid = 발행 시각(PPLTN_TIME)과 정확히 같은 관측의 중간값(지속성 기준선).

입력은 로컬 수집기 요약 JSONL(`collect/citydata/*.jsonl`)과 Fly 수집기 `/export?kind=raw` 의
raw JSONL(.gz 가능)을 둘 다 받는다(형식은 줄마다 자동 판별). 공개 GET 이라 비밀값이 필요 없다.
  curl -o raw-2026-12-07.jsonl.gz "https://nchalo-collector.fly.dev/export?kind=raw&date=2026-12-07"

실행(저장소 루트):
  python pipeline/build_fcst_pairs.py D:/.../collect/citydata/*.jsonl raw-2026-12-*.jsonl.gz
  옵션: --out ml/data/fcst_pairs.csv.gz  --max-mb 5  --issue-step-min 0
용량이 --max-mb 를 넘으면 발행 시각 간격을 늘려(--issue-step-min 자동 상승) 솎아 낸다.

열
  place_code, issued, target_t (모두 KST 'YYYY-MM-DD HH:MM'), h,
  seoul_min, seoul_max, seoul_mid, seoul_lvl(1여유 2보통 3약간붐빔 4붐빔),
  obs_mid, obs_lvl, obs_at_issue_mid (없으면 빈 칸),
  hour(target 시), dow(target 요일 0=월), weekend(0/1),
  temp(발행 시점 기온 °C), precip(발행 시점 강수 있음 1/없음 0), n_events(발행 시점 행사 수)
없는 값: 요약에는 mm 단위 강수량이 없어 precip 은 강수 형태(PRECPT_TYPE) 유무 0/1 이다.
개인정보: 도시데이터는 장소 단위 집계(인구 범위·등급)이며 개인 식별 정보가 없다. 이 표에는 장소 코드와
집계 수치만 있다. 출처: 서울 열린데이터광장 서울시 실시간 도시데이터(OA-21285), 재이용 시 출처 표시.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["place_code", "issued", "target_t", "h", "seoul_min", "seoul_max", "seoul_mid", "seoul_lvl",
           "obs_mid", "obs_lvl", "obs_at_issue_mid", "hour", "dow", "weekend", "temp", "precip", "n_events"]


def _load_collector():
    spec = importlib.util.spec_from_file_location("_collector_for_pairs", ROOT / "collector" / "collector.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load_collector()


def normalize(rec: dict) -> dict | None:
    """수집기 요약 줄 또는 raw 줄 -> {code, pt, lvl, pmin, pmax, fcst[(t,lvl,min,max)], temp, pty, n_events}."""
    code = rec.get("code")
    if "fcst" in rec and "ppltn_time" in rec:  # 요약 형식
        fc = [(f.get("t"), f.get("lvl"), f.get("min"), f.get("max")) for f in rec.get("fcst") or []]
        return {"code": code, "pt": rec.get("ppltn_time"), "lvl": rec.get("congest"), "pmin": rec.get("ppltn_min"),
                "pmax": rec.get("ppltn_max"), "fcst": fc, "temp": rec.get("temp"), "pty": rec.get("pty"),
                "n_events": rec.get("n_events")}
    p = rec.get("ppltn")
    if isinstance(p, dict):  # raw 형식(/export?kind=raw)
        w = rec.get("weather") if isinstance(rec.get("weather"), dict) else {}
        fc = [(f.get("FCST_TIME"), f.get("FCST_CONGEST_LVL"), C._f(f.get("FCST_PPLTN_MIN")),
               C._f(f.get("FCST_PPLTN_MAX"))) for f in p.get("FCST_PPLTN") or [] if isinstance(f, dict)]
        ev = rec.get("events")
        return {"code": code or p.get("AREA_CD"), "pt": p.get("PPLTN_TIME"), "lvl": p.get("AREA_CONGEST_LVL"),
                "pmin": C._f(p.get("AREA_PPLTN_MIN")), "pmax": C._f(p.get("AREA_PPLTN_MAX")), "fcst": fc,
                "temp": C._f(w.get("TEMP")), "pty": w.get("PRECPT_TYPE"),
                "n_events": len(ev) if isinstance(ev, list) else None}
    return None


def read_records(paths):
    for path in paths:
        path = Path(path)
        op = gzip.open if path.suffix == ".gz" else open
        with op(path, "rt", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = normalize(json.loads(line))
                except ValueError:
                    continue
                if r and r["code"] and r["pt"]:
                    yield r


def build_pairs(records, tol_min: int = 15, max_h: int = 12, issue_step_min: int = 0) -> list[dict]:
    """records: normalize() 결과 반복자. 짝 행(dict) 목록을 반환한다."""
    obs_rows, issues = [], {}
    for r in records:
        obs_rows.append((r["code"], r["pt"], r["lvl"], r["pmin"], r["pmax"]))
        issues.setdefault((r["code"], r["pt"][:16]), r)  # 같은 발행은 처음 값
    idx = C.build_obs_index(obs_rows)
    out = []
    for (code, pt), r in sorted(issues.items()):
        im = C.ppl_minutes(pt)
        if im is None or (issue_step_min and im % issue_step_min >= 10):
            continue
        base = idx.get(code)
        at_issue = C._nearest(base, im, 0) or (None, None)
        precip = None if r["pty"] is None else int(r["pty"] not in ("없음", "-", ""))
        for h, (t, lvl, pmin, pmax) in enumerate(r["fcst"][:max_h], start=1):
            tm = C.ppl_minutes(t)
            if tm is None:
                continue
            o = C._nearest(base, tm, tol_min)
            mid = C._mid(pmin, pmax)
            if o is None or o[1] is None or mid is None:
                continue
            tt = dt.datetime.strptime(t[:16], "%Y-%m-%d %H:%M")
            out.append({
                "place_code": code, "issued": pt[:16], "target_t": t[:16], "h": h,
                "seoul_min": pmin, "seoul_max": pmax, "seoul_mid": mid, "seoul_lvl": C.LEVELS.get(lvl),
                "obs_mid": o[1], "obs_lvl": o[0], "obs_at_issue_mid": at_issue[1],
                "hour": tt.hour, "dow": tt.weekday(), "weekend": int(tt.weekday() >= 5),
                "temp": r["temp"], "precip": precip, "n_events": r["n_events"],
            })
    return out


def _cell(c, v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer() and c != "temp":
        return int(v)
    return v


def write_csv_gz(rows, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([_cell(c, r[c]) for c in COLUMNS])
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(buf.getvalue().encode("utf-8"))  # mtime=0: 같은 입력이면 같은 바이트
    return path.stat().st_size


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("inputs", nargs="+", help="citydata 요약 jsonl 또는 /export raw jsonl(.gz)")
    ap.add_argument("--out", default=str(ROOT / "ml" / "data" / "fcst_pairs.csv.gz"))
    ap.add_argument("--max-mb", type=float, default=5.0)
    ap.add_argument("--issue-step-min", type=int, default=0, help="발행 분이 N의 배수~+9분인 것만 남김(0=전부)")
    a = ap.parse_args(argv)
    paths = sorted({Path(p) for p in a.inputs}, key=lambda p: p.name)
    recs = list(read_records(paths))
    step, limit = a.issue_step_min, int(a.max_mb * 1024 * 1024)
    while True:
        rows = build_pairs(recs, issue_step_min=step)
        size = write_csv_gz(rows, Path(a.out))
        if size <= limit or step >= 240:
            break
        step = 20 if step == 0 else step * 2 if step < 60 else step + 60
    places = {r["place_code"] for r in rows}
    days = sorted({r["issued"][:10] for r in rows})
    print(f"rows={len(rows)} places={len(places)} issued={days[0] if days else '-'}~{days[-1] if days else '-'} "
          f"issue_step_min={step} size={size / 1e6:.2f}MB -> {a.out}")
    return 0 if size <= limit else 1


if __name__ == "__main__":
    raise SystemExit(main())
