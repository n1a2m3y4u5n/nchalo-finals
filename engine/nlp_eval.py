"""규칙 파서(engine/nlp.py) 평가 스크립트: `python -m engine.nlp_eval [--split dev|test] [--fails]`.

engine/tests/data/nlp_eval.jsonl 의 문장을 parse_request 에 넣고 기대값과 비교한다.
- 문항 정확도: 채점 필드가 전부 맞은 문항 비율(엄격).
- 필드 정확도: 필드별로 맞은 비율.
기대값이 null 인 필드는 "문장에서 안 나왔다"는 뜻이라 파서가 문장에서 채우지 못한 것(matched 에 없음)을 정답으로 본다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import nlp

FIXTURE = Path(__file__).parent / "tests" / "data" / "nlp_eval.jsonl"
NOW = {"now": "2026-12-01T12:00:00+09:00"}
FIELDS = ("area", "mode", "party_size", "budget_per_person", "home_name", "duration_min", "lang", "gender", "late_ok",
          "prefs")
# #649: 이 필드는 기대값에 적힌 문항에서만 채점한다(옛 문항의 필드 정확도 분모는 그대로)
EXTRA_FIELDS = ("no_alcohol", "party_ages", "start_time", "home_by")


def load(split: str | None = None) -> list[dict]:
    rows = [json.loads(ln) for ln in FIXTURE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [r for r in rows if split in (None, r.get("split"))]


def _got(req: dict) -> dict:
    m = req["parsed"]["matched"]
    return {
        "area": req["area"] if "area" in m else None,
        "mode": req["mode"],
        "party_size": m.get("party_size"),
        "budget_per_person": m.get("budget_per_person"),
        "home_name": m.get("home"),
        "duration_min": m.get("duration_min"),
        "lang": req["lang"],
        "gender": req.get("gender") if "gender" in m else None,
        "late_ok": bool(req.get("late_ok")),
        "prefs": sorted(req.get("prefs") or []),
        "date": req["start"][:10],
        "no_alcohol": bool(req.get("no_alcohol")),
        "party_ages": req.get("party_ages"),
        "start_time": req["start"][11:16],
        "home_by": (req.get("home_by") or "")[11:16] or None,
    }


def check(row: dict) -> dict[str, bool]:
    exp = row["expect"]
    got = _got(nlp.parse_request(row["text"], NOW))
    ok = {}
    for f in FIELDS:
        if f == "area":
            # 기대 area 가 있으면 일치해야 하고, 문장에 단서가 없으면(모드가 일상이고 단서 없음) 비어 있어도 된다.
            ok[f] = got[f] == exp.get(f) or (got[f] is None and not _has_area_hint(row))
        elif f == "prefs":
            want, may = set(exp.get("prefs") or []), set(exp.get("prefs_may") or [])
            have = set(got["prefs"])
            ok[f] = want <= have <= want | may
        elif f == "date":
            ok[f] = exp.get("date") is None or got["date"] == exp["date"]
        elif f == "late_ok":
            ok[f] = got[f] == bool(exp.get("late_ok"))
        else:   # 기대값이 목록이면 그중 하나면 정답(예: lang ["ko","en"], home_name ["미사","하남"]) — #97
            want = exp.get(f)
            ok[f] = got[f] in want if isinstance(want, list) else got[f] == want
    for f in EXTRA_FIELDS:
        if f in exp:
            ok[f] = got[f] == exp[f]
    return ok


def _has_area_hint(row: dict) -> bool:
    return "venue_stated" in row["tags"] or row["expect"].get("mode") == "event"


def run(split: str | None = None) -> dict:
    rows = load(split)
    per_field = {f: 0 for f in FIELDS}
    extra = {f: [0, 0] for f in EXTRA_FIELDS}
    full, fails = 0, []
    for r in rows:
        ok = check(r)
        for f, v in ok.items():
            if f in per_field:
                per_field[f] += v
            else:
                extra[f][0] += v
                extra[f][1] += 1
        if all(ok.values()):
            full += 1
        else:
            fails.append((r["id"], r["text"], [f for f, v in ok.items() if not v]))
    n = len(rows) or 1
    return {"n": len(rows), "case_accuracy": round(full / n, 4), "field_accuracy": round(sum(per_field.values()) / (n * len(FIELDS)), 4),
            "per_field": {f: round(v / n, 3) for f, v in per_field.items()}, "extra": {f: f"{a}/{b}" for f, (a, b) in extra.items() if b}, "fails": fails}


if __name__ == "__main__":
    sp = sys.argv[sys.argv.index("--split") + 1] if "--split" in sys.argv else None
    res = run(sp)
    print(f"n={res['n']} 문항 정확도={res['case_accuracy']:.1%} 필드 정확도={res['field_accuracy']:.1%}")
    print(json.dumps(res["per_field"], ensure_ascii=False))
    if res["extra"]:
        print("추가 필드(#649):", json.dumps(res["extra"], ensure_ascii=False))
    if "--fails" in sys.argv:
        for i, t, fs in res["fails"]:
            print(i, t, fs)
