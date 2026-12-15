"""Destination stations for ELI eli_dest: which subway stations N차로's dispersion alleys actually feed.

Derived from the engine, not by hand. For every ELI venue (engine.linger.VENUES) and every event at that venue in
events.json, engine.router.plan_packages is run (mode "event", district_scope default = "same_gu") for a grid of
representative requests:
  home      = the venue area's top night destinations in od_demand.json (OA-22300 수도권 생활이동, 22~02시) until
              85% of the share is covered (≤ 12), weight = OD share
  party     = 1, 2, 4 people (equal weight)
  prefs     = none, ["술"] (equal weight)
Each request returns k=3 packages (weight 1/k). The station of each package's home_plan (`home_plan.station`,
`detail.lines` = the line of the last train) gets the request weight. Events of a venue are weighted equally.
The station set for eli_dest = stations with ≥ 2% of the weight, minus the venue's own stations.

Output: app/pipeline/work/dest_stations.json (read by build_linger.py). Names are resolved to the OA-12921 / OA-22441
station names (e.g. 잠실 → 잠실(송파구청)).
Run: python -P app/pipeline/derive_dest_stations.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

PIPE = Path(__file__).resolve().parent
APP = PIPE.parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(PIPE))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

from engine import data, linger as L, router  # noqa: E402

WORK = PIPE / "work"
OUT = WORK / "dest_stations.json"
RAW = PIPE / "raw"
OD_COVER, OD_MAX = 0.85, 12
PARTIES = [1, 2, 4]
PREFS = [[], ["술"]]
K = 3
MIN_SHARE = 0.02


def oa_station_names() -> dict[str, set[str]]:
    """{"2호선": {"잠실(송파구청)", …}, "9호선": {…}} from the cached OA-12921 2025 file and OA-22441."""
    import pandas as pd
    out: dict[str, set[str]] = {}
    f = sorted((RAW / "OA-12921").glob("*20251231*.csv"))
    if f:
        df = pd.read_csv(f[-1], encoding="cp949", usecols=[2, 4], low_memory=False).dropna().drop_duplicates()
        for line, name in df.itertuples(index=False):
            out.setdefault(str(line), set()).add(str(name).strip())
    g = sorted((RAW / "OA-22441").glob("*20251231*.csv"))
    if g:
        df = pd.read_csv(g[-1], encoding="cp949", usecols=[4]).dropna().drop_duplicates()
        out.setdefault("9호선", set()).update(str(x).strip() for x in df.iloc[:, 0])
    return out


def resolve(line: str, short: str, names: dict) -> tuple[str, str] | None:
    """('9', '석촌') → ('9호선', '석촌'); ('2', '잠실') → ('2호선', '잠실(송파구청)'). 9호선 1단계·코레일 등 자료 없는 역은 None."""
    ln = f"{line}호선" if str(line).isdigit() else str(line)
    cands = names.get(ln) or set()
    if short in cands:
        return ln, short
    hit = sorted(n for n in cands if n.split("(")[0] == short)
    return (ln, hit[0]) if hit else None


def derive(venue: dict, names: dict) -> dict:
    code, area = venue["code"], venue["area"]
    events = [e for e in data.events(area) if e.get("venue_code") == code]
    od = sorted(data.load("od_demand").get(area) or [], key=lambda r: -(r.get("share") or 0))
    homes, cum = [], 0.0
    for r in od:
        if r.get("lat") is None or cum >= OD_COVER or len(homes) >= OD_MAX:
            continue
        homes.append(r)
        cum += r["share"]
    wsum = sum(h["share"] for h in homes)
    weights: dict = {}
    modes: dict = {}
    n_req = n_pkg = 0
    t0 = time.time()
    for ev in events:
        for h in homes:
            for party in PARTIES:
                for prefs in PREFS:
                    w_req = (1 / len(events)) * (h["share"] / wsum) / len(PARTIES) / len(PREFS)
                    req = {"area": area, "mode": "event", "event_id": ev["id"], "party_size": party, "prefs": prefs,
                           "home": {"lat": h["lat"], "lng": h["lng"], "name": h["dest"]}}
                    try:
                        pk = router.plan_packages(req, k=K)
                    except Exception as e:  # pragma: no cover
                        print(f"  !! {ev['id']} {h['dest']}: {e}")
                        continue
                    n_req += 1
                    for p in pk:
                        hp = p.get("home_plan") or {}
                        det = hp.get("detail") or {}
                        st, lines = hp.get("station"), det.get("lines") or []
                        if not st or not lines:
                            continue
                        n_pkg += 1
                        for ln in lines:
                            key = (str(ln), st)
                            weights[key] = weights.get(key, 0.0) + w_req / len(pk) / len(lines)
                        modes[hp.get("mode")] = modes.get(hp.get("mode"), 0.0) + w_req / len(pk)
    tot = sum(weights.values()) or 1.0
    own = {tuple(s) for s in venue["venue_stations"]}
    rows = []
    for (ln, st), w in sorted(weights.items(), key=lambda kv: -kv[1]):
        oa = resolve(ln, st, names)
        rows.append({"line": ln, "station": st, "share": round(w / tot, 4),
                     "oa": list(oa) if oa else None, "label": L.station_label(*oa) if oa else f"{st}({ln})",
                     "venue_station": bool(oa and tuple(oa) in own)})
    keep = [r for r in rows if r["share"] >= MIN_SHARE and r["oa"] and not r["venue_station"]]
    return {"venue_code": code, "venue": venue["name"], "area": area,
            "events": [e["id"] for e in events], "n_requests": n_req, "n_packages": n_pkg,
            "homes": [{"dest": h["dest"], "share": h["share"]} for h in homes], "od_share_covered": round(cum, 3),
            "home_plan_modes": {k: round(v / sum(modes.values()), 4) for k, v in modes.items()} if modes else {},
            "stations_all": rows,
            "stations": [r["oa"] for r in keep], "labels": [r["label"] for r in keep],
            "share_covered": round(sum(r["share"] for r in keep), 4),
            "dropped": [{"label": r["label"], "share": r["share"],
                         "why": "행사장 역" if r["venue_station"] else ("자료 없음(9호선 1단계·코레일 등)" if not r["oa"]
                                                                  else f"{MIN_SHARE:.0%} 미만")}
                        for r in rows if r not in keep],
            "seconds": round(time.time() - t0, 1)}


def main():
    names = oa_station_names()
    out = {"built_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
           "method": ("engine.router.plan_packages(mode=event, district_scope 기본 same_gu) × 행사장 행사 × 귀가지(od_demand "
                      f"상위 {OD_COVER:.0%}·최대 {OD_MAX}곳, OD 비중 가중) × 일행 {PARTIES} × 취향 {PREFS}, k={K}. "
                      f"home_plan.station(막차 노선) 빈도 가중, {MIN_SHARE:.0%} 이상·행사장 역 제외"),
           "events_fingerprint": data.fingerprint("events"), "alleys_fingerprint": data.fingerprint("alleys"),
           "venues": {}}
    for v in L.VENUES:
        r = derive(v, names)
        out["venues"][v["code"]] = r
        print(f"{v['name']}: events {r['events']} requests {r['n_requests']} packages {r['n_packages']} "
              f"({r['seconds']}s) modes {r['home_plan_modes']}")
        for s in r["stations_all"][:10]:
            print(f"   {s['label']:<16} {s['share']:.3f}{'  (venue)' if s['venue_station'] else ''}"
                  f"{'  (no data)' if not s['oa'] else ''}")
        print(f"   → eli_dest set {r['labels']} covers {r['share_covered']:.0%}")
    WORK.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT.relative_to(APP))


if __name__ == "__main__":
    main()
