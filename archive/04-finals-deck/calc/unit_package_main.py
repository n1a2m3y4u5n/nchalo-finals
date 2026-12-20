"""본선(2026-12-18): origin/main 엔진 router.plan_packages 로 행사 밤 패키지 1건(2인 일행, 1인 예산 5만 원)의 가격 구조를 뽑는다.
항목별 정가(list)·결제가(package)·가게 할인 몫(split.shop)·제휴·정책 지원 몫(split.partner)·서비스 이용료를 합산한다.
외부 API 를 부르지 않도록 *KEY*·*TOKEN* 환경변수를 지우고 돈다. 환경변수 NCHALO_MAIN."""
import json, os, sys, statistics
for k in list(os.environ):
    if any(t in k.upper() for t in ("KEY", "TOKEN", "SECRET")):
        os.environ.pop(k)
from pathlib import Path
APP = Path(os.environ["NCHALO_MAIN"]); sys.path.insert(0, str(APP)); os.chdir(APP)
from engine import router
rows = []
for area, ev in (("jamsil", "ev-002"), ("jamsil", "ev-001"), ("jamsil", "ev-005")):
    req = {"area": area, "mode": "event", "event_id": ev, "start": None, "duration_min": 180, "party_size": 2,
           "budget_per_person": 50000, "prefs": [], "home": None}
    from engine import data
    e = next((x for x in data.events() if x["id"] == ev), None) if hasattr(data, "events") else None
    if e: req["start"] = e["end"]
    for p in router.plan_packages(req, k=3):
        pr = p.get("price") or {}; items = pr.get("breakdown") or []
        r = {"area": area, "event": ev, "pkg": p.get("id"), "tier_mix": p.get("tier_mix"), "n_items": len(items),
             "list": sum(i.get("list", 0) for i in items), "package": sum(i.get("package", 0) for i in items),
             "shop": sum((i.get("split") or {}).get("shop", 0) for i in items),
             "partner": sum((i.get("split") or {}).get("partner", 0) for i in items),
             "fee": sum(i.get("package", 0) for i in items if i.get("name") == "서비스 이용료"),
             "funded": sorted({i.get("funded_by") for i in items if i.get("funded_by")}),
             "items": [(i.get("name"), i.get("list"), i.get("package"), i.get("split")) for i in items],
             "list_total": pr.get("list_total"), "package_total": pr.get("package_total"), "per_person": pr.get("per_person"), "saving": pr.get("saving")}
        rows.append(r); print(json.dumps(r, ensure_ascii=False)[:900], flush=True)
OUT = Path(__file__).resolve().parent / "out"
(OUT / "unit_package_main.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
