#!/usr/bin/env python3
"""로그인 화면 왼쪽 지도용 패키지 경로(web/assets/login-routes.json)를 오프라인으로 만든다.

홍대·연남(마포 지역)에서 실제 엔진(router.plan_packages)으로 패키지를 여러 개 만들고, 도보·따릉이 구간은
저장소의 보행망(data/walknet_mapo.json, hooks_walknet)으로 그린 선을 그대로 쓴다.
외부 API(카카오·ODsay·서울시·공개 도보 라우터)는 부르지 않는다. 로그인 화면은 이 JSON만 읽는다.

실행:
    python tools/build_login_routes.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

# 외부 라우터·로컬 OSM 보충을 끄고 저장소 보행망만 쓴다(키가 있어도 쓰지 않게 비운다)
os.environ["NCHALO_EXTROUTE_DISABLE"] = "1"
os.environ["NCHALO_LOCALWALK_DISABLE"] = "1"
for _k in [k for k in os.environ if any(w in k.upper() for w in ("KAKAO", "ODSAY", "SEOUL_API", "SEOUL_KEY"))]:
    os.environ.pop(_k, None)

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import hooks_walknet, router  # noqa: E402

OUT = ROOT / "web" / "assets" / "login-routes.json"
AREA = "mapo"
NAME = "홍대·연남"
# 홍대입구역·연남동·서교동·합정을 담는 상자. 가게와 선이 모두 이 안에 있는 패키지만 쓴다.
BOX = (37.5465, 126.9100, 37.5680, 126.9360)
MAX_ROUTES = 14
ON_FOOT = {"walk", "bike"}

EVENTS = ["ev-102", "ev-103", "sc-3f202827-20261124", "sc-3f202827-20261125"]
TIMES = ["17:30", "18:00", "18:30", "19:00", "19:30", "20:00", "20:30", "21:00", "21:30", "22:00"]


def requests() -> list[dict]:
    out = []
    for ev in EVENTS:
        for party, budget in ((2, 50000), (4, 40000), (3, 70000)):
            out.append({"area": AREA, "mode": "event", "event_id": ev, "party_size": party, "budget_per_person": budget})
    for day in ("2026-12-19", "2026-12-20"):
        for hh in TIMES:
            out.append({"area": AREA, "mode": "daily", "start": f"{day}T{hh}:00+09:00", "party_size": 2})
    return out


def inside(lat: float, lng: float) -> bool:
    return BOX[0] <= lat <= BOX[2] and BOX[1] <= lng <= BOX[3]


def r5(v: float) -> float:
    return round(float(v), 5)


def to_route(pkg: dict) -> dict | None:
    """패키지 하나 -> {lines, pins, start}. 근사(직선) 조각이 하나라도 있거나 상자 밖으로 나가면 버린다."""
    stops = [s for s in pkg.get("stops") or [] if s.get("kind") != "home" and isinstance(s.get("lat"), (int, float))]
    if len(stops) < 2:
        return None
    by = {s["order"]: s for s in stops}
    lines = []
    for leg in pkg.get("legs") or []:
        a, b = by.get(leg.get("from")), by.get(leg.get("to"))
        if not a or not b or leg.get("mode") not in ON_FOOT:
            continue
        line = leg.get("line") or []
        if len(line) < 5 or leg.get("line_approx") or leg.get("routed") is False:
            return None
        if any(p.get("approx") for p in leg.get("parts") or []):
            return None
        if not all(inside(p[0], p[1]) for p in line):
            return None
        lines.append([[r5(p[0]), r5(p[1])] for p in line])
    if not lines:
        return None
    pins = [{"lat": r5(s["lat"]), "lng": r5(s["lng"]), "kind": s.get("poi_kind") or s.get("kind") or ""} for s in stops[1:]]
    if not all(inside(p["lat"], p["lng"]) for p in pins):
        return None
    s0 = stops[0]
    return {"start": [r5(s0["lat"]), r5(s0["lng"])], "lines": lines, "pins": pins,
            "_len": sum(len(x) for x in lines), "_legs": len(lines), "_key": tuple(s.get("name") for s in stops)}


def main() -> int:
    hooks_walknet.install()
    seen: dict = {}
    for req in requests():
        try:
            pkgs = router.plan_packages(req, k=5)
        except Exception as e:  # noqa: BLE001 - 어떤 요청이 실패해도 나머지로 만든다
            print("skip", req.get("event_id") or req.get("start"), type(e).__name__, file=sys.stderr)
            continue
        for p in pkgs or []:
            r = to_route(p)
            if r and r["_key"] not in seen:
                seen[r["_key"]] = r
    cands = sorted(seen.values(), key=lambda r: (-r["_legs"], -r["_len"]))
    picked, starts = [], {}
    for r in cands:  # 같은 출발점은 3개까지만: 출발점이 고르게 섞이게
        k = tuple(r["start"])
        if starts.get(k, 0) >= 3:
            continue
        starts[k] = starts.get(k, 0) + 1
        picked.append(r)
        if len(picked) >= MAX_ROUTES:
            break
    if len(picked) < 10:
        print(f"too few routes: {len(picked)}", file=sys.stderr)
        return 1
    routes = [{k: v for k, v in r.items() if not k.startswith("_")} for r in picked]
    pts = [p for r in routes for ln in r["lines"] for p in ln] + [[p["lat"], p["lng"]] for r in routes for p in r["pins"]]
    bounds = [[min(p[0] for p in pts), min(p[1] for p in pts)], [max(p[0] for p in pts), max(p[1] for p in pts)]]
    out = {"area": AREA, "name": NAME, "bounds": bounds, "routes": routes}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(routes)} routes, {len(starts)} starts, {OUT.stat().st_size} bytes -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
