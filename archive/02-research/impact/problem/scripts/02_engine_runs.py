"""과제 2-1: engine.simulate 를 읽기 전용으로 반복 실행해 에이전트 궤적을 저장한다(hooks_h.traced_simulate).

잠실 ev-002(샘플: 잠실실내체육관 종료 21:00), n_users = 5,000(엔진 상한), 채택률 9단계 × 시드 30개.
에이전트 궤적(행사 종료 기준 분)을 압축해 out/engine_runs.pkl 에 저장한다. 이 단계는 엔진 그대로(시뮬레이션).
"""
from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import common as C  # noqa: E402

C.engine()
from engine import alley_score, data, geo, hooks_h  # noqa: E402

ADOPTIONS = [float(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [0.01, 0.02, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20, 0.30]
COMPLIANCES = [float(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 else [1.0]
SEEDS = list(range(1, 1 + (int(sys.argv[2]) if len(sys.argv) > 2 else 30)))
N_USERS = 5000
EVENT = sys.argv[1] if len(sys.argv) > 1 else "ev-002"
ev = data.event(EVENT)
T_END = geo.parse_iso(ev["end"])
stations = {s["name"]: s for s in data.subway("jamsil", margin_km=2.0)}
st_names = sorted(stations)
st_idx = {n: i for i, n in enumerate(st_names)}
scored = {str(a["code"]): a for a in alley_score.scored_alleys("jamsil")}


def rel(t):
    return geo.minutes_between(T_END, t) if t is not None else np.nan


def last_train_min(name):
    s = stations.get(name) or {}
    lt = s.get("last_train_weekend") if geo.is_weekend(T_END) else s.get("last_train")
    lt = lt or s.get("last_train")
    if not lt:
        return np.nan
    return rel(geo.clock_on_night(T_END, lt))


alley_codes: dict[str, int] = {}


def acode(c):
    if c not in alley_codes:
        alley_codes[c] = len(alley_codes)
    return alley_codes[c]


def pack(agents, buyers_party, groups_of):
    n = len(agents)
    out = {"exit": np.full(n, np.nan), "plaza_end": np.full(n, np.nan), "st": np.full(n, -1, np.int16),
           "st_t": np.full(n, np.nan), "adopter": np.zeros(n, bool), "matched": np.zeros(n, bool),
           "party": np.zeros(n, np.int32), "k_other_parties": np.full(n, -1, np.int16),
           "group": np.full(n, -1, np.int32), "stay_agent": [], "stay_code": [], "stay_s": [], "stay_e": [],
           "follower": np.zeros(n, bool), "buyer_nc": np.zeros(n, bool), "turned": np.zeros(n, bool),
           "lost": np.zeros(n, bool), "retimed": np.zeros(n, bool), "after_lt": np.zeros(n, bool),
           "avoided": np.zeros(n, bool)}
    pid_map: dict = {}
    for i, a in enumerate(agents):
        out["exit"][i] = rel(a["anchor"][0])
        out["plaza_end"][i] = rel(a["anchor"][1])
        if a.get("station"):
            out["st"][i] = st_idx.get(a["station"], -1)
            out["st_t"][i] = rel(a["station_t"])
        out["adopter"][i] = bool(a.get("adopter") or a.get("buyer"))       # 구매자(따름 여부 무관)
        out["follower"][i] = bool(a.get("adopter") and a.get("complied", True))
        out["buyer_nc"][i] = bool(a.get("buyer") and not a.get("complied", True))
        out["turned"][i] = bool(a.get("turned_away"))
        out["lost"][i] = bool(a.get("lost_match"))
        out["retimed"][i] = bool(a.get("retimed"))
        out["after_lt"][i] = bool(a.get("after_last_train"))
        out["avoided"][i] = bool(a.get("avoided_station"))
        out["matched"][i] = bool(a.get("matched"))
        p = buyers_party[a["id"]]
        out["party"][i] = pid_map.setdefault(p, len(pid_map))
        g = groups_of.get(a["id"])
        if g is not None:
            out["group"][i] = g[0]
            out["k_other_parties"][i] = g[1]
        for (c, s0, s1) in a["alley_stays"]:
            out["stay_agent"].append(i)
            out["stay_code"].append(acode(c))
            out["stay_s"].append(rel(s0))
            out["stay_e"].append(rel(s1))
    for k in ("stay_agent", "stay_code"):
        out[k] = np.array(out[k], np.int32)
    for k in ("stay_s", "stay_e"):
        out[k] = np.array(out[k], float)
    return out


STATE_START = C.engine_state()
runs = []
t0 = time.perf_counter()
for a in ADOPTIONS:
  for cmp_ in COMPLIANCES:
    for s in SEEDS:
        tr = hooks_h.traced_simulate("jamsil", EVENT, n_users=N_USERS, seed=s, adoption=a, compliance=cmp_)
        party_of = {}
        groups_of = {}
        gi = 0
        for rec in tr["dispatch"]:
            for b in rec["buyers"]:
                party_of[b["id"]] = b["party_id"]
            for g in rec["D"]["groups"]:
                parties = {party_of.get(m, m) for m in g["members"]}
                for m in g["members"]:
                    groups_of[m] = (gi, len(parties) - 1)
                gi += 1
        for ag in tr["baseline_agents"]:
            party_of.setdefault(ag["id"], ag["id"])
        # simulate 의 synth_buyers 일행 id: 'a{i}-{j}' → 'a{i}' (일행), 'a{i}' → 단독
        def pid(x):
            return party_of.get(x) if x in party_of and party_of[x] != x else (x.rsplit("-", 1)[0] if "-" in x else x)
        bp = {ag["id"]: pid(ag["id"]) for ag in tr["baseline_agents"]}
        runs.append({"adoption": a, "compliance": cmp_, "seed": s, "base": pack(tr["baseline_agents"], bp, {}),
                     "nch": pack(tr["nchalo_agents"], bp, groups_of),
                     "metrics": {k: tr["result"]["delta"][k] for k in ("station_peak_15min_pct", "anchor_peak_pct",
                                                                         "alley_gini", "ride_match_rate")},
                     "base_metrics": {k: tr["result"]["baseline"][k] for k in ("station_peak_15min", "anchor_peak",
                                                                                "alley_gini")},
                     "nch_metrics": {k: tr["result"]["nchalo"].get(k) for k in (
                         "station_peak_15min", "anchor_peak", "alley_gini", "ride_match_rate", "n_adopters", "n_buyers",
                         "avg_saving_won", "after_last_train_share", "after_last_train_all_share", "n_turned_away",
                         "turned_away_share", "n_avoided_venue_station", "n_retimed_last_train",
                         "alley_visits_by_district")},
                     "params": {k: tr["result"]["params"].get(k) for k in ("calibration", "compliance_realized",
                                                                           "district", "venue_station",
                                                                           "scale_people_per_agent")},
                     "n_groups": gi})
  print(f"adoption {a:.3f} done, {time.perf_counter() - t0:.0f}s", flush=True)

meta = {"event": EVENT, "t_end": geo.iso(T_END), "n_users": N_USERS, "stations": st_names,
        "station_last_train_min": [last_train_min(n) for n in st_names],
        "station_latlng": [(stations[n]["lat"], stations[n]["lng"]) for n in st_names],
        "alley_codes": alley_codes,
        "alley_info": {c: {"name": (scored.get(c) or {}).get("name"), "night_stores": (scored.get(c) or {}).get("night_stores"),
                           "role": (scored.get(c) or {}).get("role"),
                           "dist_km": round(geo.dist_km((ev["lat"], ev["lng"]), scored[c]), 2) if c in scored else None}
                       for c in alley_codes},
        "venue_station": next(n for n in st_names if n == min(st_names, key=lambda m: geo.dist_km((ev["lat"], ev["lng"]), stations[m]))), "elapsed_s": time.perf_counter() - t0,
        "engine_state_start": STATE_START, "engine_state_end": C.engine_state(),
        "label": "시뮬레이션(engine.simulate 그대로, 읽기 전용 호출)"}
with (C.OUT / f"engine_runs_{EVENT}.pkl").open("wb") as f:
    pickle.dump({"meta": meta, "runs": runs}, f)
print("saved engine_runs.pkl", len(runs), "runs", f"{meta['elapsed_s']:.0f}s")
