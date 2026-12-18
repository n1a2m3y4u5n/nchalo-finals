"""O4 역(逆)혼잡통행료 할인: 한계 외부비용(MEC) 기반 '피구세형' 할인 (SPEC-v2 §2).

혼잡통행료(피구세)는 붐비는 시각에 남에게 끼치는 비용(한계 외부비용)만큼 요금을 매긴다. 우리는 반대로
**붐비는 시각·장소에서 빠져 주는 사람에게, 그가 덜어 준 외부비용의 일부를 돌려준다**(역혼잡통행료).

1) 흐름: engine.simulate 를 그대로 돌려(hooks_h.traced_simulate) 기존·N차로 에이전트의 동선을 받고
   에이전트 1명 = 관객 수 ÷ n_users 명으로 환산해 1분 단위 흐름을 만든다.
   - 행사장 역: 도착(승차하려는 사람) + 평소 승차(transit.json) → 유체 대기행렬, 처리용량은 exitwave 와 같은 식.
   - 출구 광장(앵커): 머무는 인원(존재형 혼잡). 쾌적 정원 = 관객 × 0.75 (가정).
   - 골목: 머무는 인원 + 평소 손님(congestion.forecast 지수 × 0.6 × 좌석). 좌석 = 야간 업종 점포 × 25석 (가정).
2) 한 사람을 더 넣었을 때 **다른 사람들**이 더 겪는 비용(원):
   - 역 줄: 비용률 = V_WAIT · Q·m(Q), m(Q) = 1 + 0.5·Q/3,000 (줄이 길수록 1분이 더 괴롭다).
     줄이 30분 처리량을 넘으면 새로 온 사람은 다른 수단으로 이탈(이탈 비용 = 30분 대기).
     t 분에 1명이 더 오면 줄이 빌 때 또는 누군가 이탈할 때(T_end)까지 모든 분의 Q 가 1 늘어난다(FIFO 유체 모형).
     MEC(t) = V_WAIT · [Σ_{τ∈[t,T_end)} (m + Q·m') − Σ_{τ∈[t,t+w)} m (+30 if T_end 가 이탈)],  w = 자기 대기.
   - 광장(존재형): 1인·분 혼잡 비용 c(P) = V_MIN · κ · (P/정원)², 남에게 끼치는 몫 = P·c'(P) = 2·V_MIN·κ·(P/정원)².
   - 골목(존재형): BPR 형 c(P) = V_MIN · κ · (P/좌석)⁴ (자리가 70% 찰 때까지는 거의 0, 꽉 차면 급증),
     남에게 끼치는 몫 = 4·V_MIN·κ·(P/좌석)⁴, 좌석이 넘치면 넘친 1인·분마다 V_WAIT 추가.
   - 시간가치(가정): V_MIN = 12,000원/시간 = 200원/인·분, 줄 대기 가중 2.0 → V_WAIT = 400원/인·분 (exitwave 와 공유).
3) 할인: relief = E_ref − E(이 거점·시각 + 이후 역 승차), E_ref = '기본 동선'(종료 직후 광장 → 행사장 역)을 따르는
   사람 1명이 끼치는 평균 외부비용. **할인 = min(환급률 × relief, 상한)**, 기본 환급률 0.5, 상한 5,000원(≈ 고베 500엔).
   가격 기준 상태는 N차로가 돌아가는 상태(scenario="nchalo", 기본) — 패키지 판매 후의 혼잡에서 한 명 더 빼 주는 값.
4) 예산 비교(budget_comparison): 같은 분산 효과(행사장 역 15분 최대 승차 인원)를 얻는 데 드는 할인 총액.
   - 모두가 패키지 동선(adoption=1)과 기본 동선을 가진다(공통 난수). 일행마다 '늦게·돌아서 가기' 수용 비용(WTA)을
     고베 설문을 참고한 가정 분포로 뽑고(보상 r 에 수용률 1 − 0.96·exp(−r/θ), 4,600원에서 65%), 보상 ≥ WTA 면 패키지 동선.
   - 휴리스틱: 보상 = α × Σ 가게 항목 정가 × pricing.dynamic_discount(도착 시각 혼잡, 골목 잠재력) (α=1 이 현행).
   - 피구: 보상 = min(ρ × max(0, E_기본 − E_패키지), 상한), MEC 는 흐름과 함께 고정점 반복(MSA)으로 맞춘다.
   - 정액(참고): 모두에게 같은 금액.
   목표 수준별로 각 방식의 최소 예산(격자 탐색)을 찾는다.
결과 캐시: data/scores/externality.json (`python -m engine.externality`). API 함수는 캐시 우선(< 0.1초).
"""
from __future__ import annotations

import json
import math
import threading
from datetime import timedelta

import numpy as np

from . import congestion, data, exitwave, geo, hooks_h, place_tier, pricing  # noqa: F401

# ---------------------------------------------------------------- 가정치
V_MIN = exitwave.VOT_WON_PER_H / 60.0          # 200 원/인·분
V_WAIT = exitwave.VOT_WAIT_PER_MIN             # 400 원/인·분
KAPPA_QUEUE, Q_DENSE = 0.5, 3000.0
W_BALK = 30.0                                   # 줄 대기 상한(분): 넘으면 버스·택시·다른 역으로 이탈
KAPPA_PLAZA, PLAZA_CAP_SHARE = 0.4, 0.75
KAPPA_ALLEY, ALLEY_POWER, SEATS_PER_NIGHT_STORE, ALLEY_BG_OCC, ALLEY_MIN_SEATS = 0.15, 4, 25, 0.6, 200
REFUND_RATE, CAP_WON = 0.5, 5000
SLOT_MIN, PRE_MIN, POST_MIN = 15, 15, 255
PLAZA_DWELL_PKG = 6.0
SCORES_FILE = "externality.json"
ASSUMPTIONS = [
    f"시간가치 {exitwave.VOT_WON_PER_H:,}원/인·시간({V_MIN:.0f}원/분), 줄 대기 가중 {exitwave.WAIT_WEIGHT:g} → "
    f"{V_WAIT:.0f}원/인·분 (가정: 최저임금·예타 비업무 통행 시간가치 수준)",
    f"역 줄 혼잡 가중 m(Q) = 1 + {KAPPA_QUEUE}·Q/{Q_DENSE:,.0f}, 처리용량은 exitwave(호선·배차·편성·승차 가능 비율 0.30)",
    f"줄이 {W_BALK:.0f}분을 넘으면 새로 온 사람은 버스·택시·다른 역으로 이탈, 이탈 비용 = {W_BALK:.0f}분 대기 "
    f"({W_BALK * V_WAIT:,.0f}원) — 1명 추가가 줄 끝의 1명을 이탈시키면 그 비용이 외부비용",
    f"출구 광장 쾌적 정원 = 관객 × {PLAZA_CAP_SHARE}, 혼잡 비용 {V_MIN:.0f}원 × {KAPPA_PLAZA} × (인원/정원)² /인·분",
    f"골목 좌석 = 야간 업종 점포 × {SEATS_PER_NIGHT_STORE}석(최소 {ALLEY_MIN_SEATS}), 평소 손님 = 혼잡 지수 × "
    f"{ALLEY_BG_OCC} × 좌석, 혼잡 비용 {V_MIN:.0f}원 × {KAPPA_ALLEY} × (인원/좌석)^{ALLEY_POWER}(BPR 형), "
    f"좌석 초과분은 대기 {V_WAIT:.0f}원/분",
    f"할인 = min(환급률 {REFUND_RATE} × 덜어 준 외부비용, 상한 {CAP_WON:,}원), 100원 단위",
    f"수용 비용(WTA) 분포: 보상 r 에 수용률 1 − {1-exitwave.NATURAL_LINGER:.2f}·exp(−r/{exitwave.THETA_WON:,.0f}원) "
    "(고베 설문 참고 가정: 500엔≈4,600원에 65%, 보상 없이 남는 4%)",
    "택시 귀가(동승 성사)는 도로 혼잡 외부비용을 0 으로 본다(심야 도로 여유 가정)",
]

_lock = threading.Lock()
_mem: dict = {}


def _r100(x: float) -> int:
    return int(round(max(0.0, x) / 100.0)) * 100


# ---------------------------------------------------------------- 시설·흐름 모형
class Model:
    """한 행사의 1분 격자 시설 모형. trajectories(기본·패키지) → 흐름 → MEC 배열."""

    def __init__(self, area: str, ev: dict, n_users: int):
        self.area = area
        self.ev = ev
        self.t_end = geo.parse_iso(ev["end"])
        self.t0 = self.t_end - timedelta(minutes=PRE_MIN)
        self.M = PRE_MIN + POST_MIN
        self.attendance = float(ev.get("expected_attendance") or n_users)
        self.scale = self.attendance / n_users
        self.events = data.events(area)
        self.plaza_cap = PLAZA_CAP_SHARE * self.attendance
        self.st_names: list[str] = []
        self.st_rows: dict = {}
        self.al_codes: list[str] = []
        self.al_cap: list[float] = []
        self.al_bg: list[np.ndarray] = []

    # -- 시설 등록
    def station_id(self, name: str) -> int:
        if name not in self.st_rows:
            st = next((s for s in data.subway() if s.get("name") == name), None)
            prof = exitwave.capacity_profile(st, self.t0, self.M) if st else {"gross": [1e9] * self.M,
                                                                              "background": [0.0] * self.M}
            self.st_rows[name] = {"station": st, "gross": np.array(prof["gross"]), "bg": np.array(prof["background"])}
            self.st_names.append(name)
        return self.st_names.index(name)

    def alley_id(self, code: str) -> int:
        code = str(code)
        if code in self.al_codes:
            return self.al_codes.index(code)
        a = data.alley(code) or {}
        seats = max(ALLEY_MIN_SEATS, float(a.get("night_stores") or 0) * SEATS_PER_NIGHT_STORE)
        bg = np.zeros(self.M + 1)
        for k in range(0, self.M + 1, SLOT_MIN):
            try:
                ci = congestion.forecast(code, geo.iso(self.t0 + timedelta(minutes=k + SLOT_MIN / 2)),
                                         self.events)["index"]
            except (KeyError, ValueError):
                ci = 0.4
            bg[k:k + SLOT_MIN] = ci * ALLEY_BG_OCC * seats
        self.al_codes.append(code)
        self.al_cap.append(seats)
        self.al_bg.append(bg[: self.M])
        return len(self.al_codes) - 1

    def nearest_station(self, p) -> str | None:
        sts = [s for s in data.subway(self.area, margin_km=0.5) if exitwave._lines(s)]
        if not sts:
            return None
        return min(sts, key=lambda s: geo.dist_km(p, s))["name"]

    # -- 동선 → 배열
    def _i(self, t) -> int:
        return int(min(self.M, max(0, math.floor(geo.minutes_between(self.t0, t)))))

    def encode(self, agents: list[dict]) -> dict:
        n = len(agents)
        ps, pe = np.zeros(n, dtype=int), np.zeros(n, dtype=int)
        sid, smin = np.full(n, -1), np.zeros(n, dtype=int)
        sa, sc, s0, s1 = [], [], [], []
        for i, a in enumerate(agents):
            ps[i], pe[i] = self._i(a["anchor"][0]), self._i(a["anchor"][1])
            for (code, x0, x1) in a.get("alley_stays") or []:
                sa.append(i)
                sc.append(self.alley_id(code))
                s0.append(self._i(x0))
                s1.append(self._i(x1))
            if a.get("station_t") is not None and a.get("station"):
                sid[i] = self.station_id(a["station"])
                smin[i] = min(self.M - 1, self._i(a["station_t"]))
        return {"n": n, "ps": ps, "pe": pe, "sid": sid, "smin": smin, "sa": np.array(sa, dtype=int),
                "sc": np.array(sc, dtype=int), "s0": np.array(s0, dtype=int), "s1": np.array(s1, dtype=int),
                "ids": [a["id"] for a in agents]}

    # -- 흐름
    def flows(self, parts: list[tuple[dict, np.ndarray]]) -> dict:
        """parts: [(encode 결과, 사람 가중치 배열)] → 시설별 1분 흐름."""
        M = self.M
        S, A = len(self.st_names), len(self.al_codes)
        st = np.zeros((max(1, S), M))
        pdiff = np.zeros(M + 1)
        adiff = np.zeros((max(1, A), M + 1))
        for enc, w in parts:
            np.add.at(pdiff, enc["ps"], w)
            np.add.at(pdiff, enc["pe"], -w)
            m = enc["sid"] >= 0
            if m.any():
                np.add.at(st, (enc["sid"][m], enc["smin"][m]), w[m])
            if len(enc["sa"]):
                ws = w[enc["sa"]]
                np.add.at(adiff, (enc["sc"], enc["s0"]), ws)
                np.add.at(adiff, (enc["sc"], enc["s1"]), -ws)
        return {"station_arr": st[:S], "plaza": np.cumsum(pdiff)[:M], "alley": np.cumsum(adiff, axis=1)[:A, :M]}

    # -- 외부비용
    def _station_mec(self, arr_agents: np.ndarray, j: int) -> dict:
        row = self.st_rows[self.st_names[j]]
        mu, bg = row["gross"], row["bg"]
        arr = arr_agents + bg
        M = self.M
        Q = np.zeros(M)
        served = np.zeros(M)
        div = np.zeros(M)
        q = 0.0
        for t in range(M):
            x = q + arr[t]
            s = min(x, mu[t])
            q = x - s
            d = max(0.0, q - mu[t] * W_BALK)          # 줄이 W_BALK 분을 넘으면 새로 온 사람은 다른 수단으로 이탈
            q -= d
            Q[t], served[t], div[t] = q, s, d
        m = 1.0 + KAPPA_QUEUE * Q / Q_DENSE
        g = 1.0 + 2.0 * KAPPA_QUEUE * Q / Q_DENSE
        Cg = np.concatenate([[0.0], np.cumsum(g)])
        Cm = np.concatenate([[0.0], np.cumsum(m)])
        # 1명이 더 오면 줄이 1 늘어난 상태가 '줄이 비는 분' 또는 '누군가 이탈하는 분'까지 이어진다
        nxt = np.empty(M, dtype=int)
        by_div = np.zeros(M, dtype=bool)
        e, ed = M, False
        spare = mu - served
        for t in range(M - 1, -1, -1):
            if spare[t] > 1e-9:                         # 남는 처리용량이 있는 분에 흡수된다
                e, ed = t, False
            elif div[t] > 1e-9:
                e, ed = t, True
            nxt[t], by_div[t] = e, ed
        cs = np.concatenate([[0.0], np.cumsum(served)])
        tt = np.arange(M)
        # 자기 대기: 앞에 선 Q_t 명이 다 처리될 때까지(FIFO)
        wait = np.clip(np.searchsorted(cs, cs[tt + 1] + Q - 1e-6, side="left") - 1 - tt, 0, M)
        own_end = np.minimum(tt + wait, nxt)
        ext = (Cg[nxt] - Cg[tt]) - (Cm[np.maximum(own_end, tt)] - Cm[tt]) + (by_div & (nxt > tt)) * W_BALK
        ext = np.where(div > 1e-9, 0.0, ext)           # 이미 넘친 분에 온 사람은 자기가 이탈(남에게 영향 없음)
        mec = V_WAIT * np.maximum(0.0, ext)
        cost = V_WAIT * float(np.sum(Q * m)) + V_WAIT * W_BALK * float(np.sum(div))
        return {"Q": Q, "wait": wait.astype(float), "mec": mec, "arr": arr, "mu": mu, "bg": bg, "cost": cost,
                "diverted": div}

    def mec(self, fl: dict) -> dict:
        st = [self._station_mec(fl["station_arr"][j], j) for j in range(len(self.st_names))]
        P = fl["plaza"]
        lp = P / max(1.0, self.plaza_cap)
        mc_p = 2.0 * V_MIN * KAPPA_PLAZA * lp ** 2
        cost_p = float(np.sum(P * V_MIN * KAPPA_PLAZA * lp ** 2))
        al = []
        cost_a = 0.0
        for k in range(len(self.al_codes)):
            occ = fl["alley"][k] + self.al_bg[k]
            la = occ / self.al_cap[k]
            mc = ALLEY_POWER * V_MIN * KAPPA_ALLEY * la ** ALLEY_POWER + V_WAIT * (occ > self.al_cap[k])
            cost_a += float(np.sum(occ * V_MIN * KAPPA_ALLEY * la ** ALLEY_POWER
                                   + V_WAIT * np.maximum(0.0, occ - self.al_cap[k])))
            al.append({"occ": occ, "mc": mc, "C": np.concatenate([[0.0], np.cumsum(mc)])})
        return {"station": st, "plaza": {"P": P, "mc": mc_p, "C": np.concatenate([[0.0], np.cumsum(mc_p)])},
                "alley": al, "cost": {"station": sum(s["cost"] for s in st), "plaza": cost_p, "alley": cost_a}}

    def agent_E(self, enc: dict, mc: dict) -> np.ndarray:
        C = mc["plaza"]["C"]
        E = C[enc["pe"]] - C[enc["ps"]]
        m = enc["sid"] >= 0
        if m.any() and mc["station"]:
            mec_st = np.vstack([s["mec"] for s in mc["station"]])
            E[m] += mec_st[enc["sid"][m], enc["smin"][m]]
        if len(enc["sa"]) and mc["alley"]:
            CA = np.vstack([a["C"] for a in mc["alley"]])
            np.add.at(E, enc["sa"], CA[enc["sc"], enc["s1"]] - CA[enc["sc"], enc["s0"]])
        return E

    def station_peak_15(self, fl: dict) -> tuple[float, str | None]:
        """simulate 와 같은 정의: 역·15분 구간 승차(에이전트, 평소 승차 제외) 최대, 사람 단위. t_start = 종료−10분."""
        best, where = 0.0, None
        off = PRE_MIN - 10
        for j, name in enumerate(self.st_names):
            a = fl["station_arr"][j][off:]
            n = len(a) // 15 * 15
            if n == 0:
                continue
            v = float(a[:n].reshape(-1, 15).sum(axis=1).max())
            if v > best:
                best, where = v, name
        return best, where


# ---------------------------------------------------------------- 상태 계산
def _event(area: str, event_id: str | None) -> dict:
    data.area(area)
    if event_id:
        return data.event(event_id)
    evs = sorted(data.events(area), key=lambda e: e.get("start", ""))
    if not evs:
        raise ValueError(f"{area} 지역에 행사가 없습니다")
    return evs[0]


def _state(area: str, event_id: str | None, n_users: int = 500, seed: int = 7, adoption: float = 0.3) -> dict:
    ev = _event(area, event_id)
    tr = hooks_h.traced_simulate(area, ev["id"], n_users=n_users, seed=seed, adoption=adoption)
    mdl = Model(area, ev, tr["result"]["params"]["n_users"])
    base = mdl.encode(tr["baseline_agents"])
    nch = mdl.encode(tr["nchalo_agents"])
    adopter = np.array([bool(a.get("adopter")) for a in tr["nchalo_agents"]])
    # 표에 쓸 역: 에이전트가 쓰는 역 + 골목·앵커 근처 역
    for code in list(mdl.al_codes):
        a = data.alley(code)
        if a:
            ns = mdl.nearest_station(a)
            if ns:
                mdl.station_id(ns)
    vp = data.place(ev["venue_code"]) or ev
    ns = mdl.nearest_station(vp)
    if ns:
        mdl.station_id(ns)
    w = np.full(base["n"], mdl.scale)
    fl_b = mdl.flows([(base, w)])
    fl_n = mdl.flows([(nch, w)])
    return {"ev": ev, "trace": tr, "model": mdl, "enc": {"baseline": base, "nchalo": nch}, "adopter": adopter,
            "mec": {"baseline": mdl.mec(fl_b), "nchalo": mdl.mec(fl_n)}, "flows": {"baseline": fl_b, "nchalo": fl_n}}


def _rows(S: dict, scenario: str) -> list[dict]:
    mdl: Model = S["model"]
    mc = S["mec"][scenario]
    fl = S["flows"][scenario]
    rows = []
    nslot = mdl.M // SLOT_MIN

    def sl(k):
        a = mdl.t0 + timedelta(minutes=k * SLOT_MIN)
        return geo.iso(a), geo.iso(a + timedelta(minutes=SLOT_MIN))

    enc = S["enc"][scenario]
    pd = enc["pe"] - enc["ps"]
    plaza_dwell = float(np.mean(pd[pd > 0])) if (pd > 0).any() else 10.0
    stay_len: dict = {}
    for c, x0, x1 in zip(enc["sc"], enc["s0"], enc["s1"]):
        stay_len.setdefault(int(c), []).append(int(x1 - x0))
    vname = S["ev"].get("venue_name")
    for k in range(nslot):
        a, b = k * SLOT_MIN, (k + 1) * SLOT_MIN
        s0, s1 = sl(k)
        D = int(round(plaza_dwell))
        rows.append({"stop_ref": S["ev"]["venue_code"], "kind": "anchor", "name": f"{vname} 출구 광장",
                     "slot_start": s0, "slot_end": s1, "present_avg": int(round(float(np.mean(mc["plaza"]["P"][a:b])))),
                     "capacity": int(round(mdl.plaza_cap)),
                     "load": round(float(np.mean(mc["plaza"]["P"][a:b])) / max(1.0, mdl.plaza_cap), 3),
                     "dwell_assumed_min": D,
                     "mec_won": _r100(float(mc["plaza"]["C"][min(mdl.M, a + D)] - mc["plaza"]["C"][a])),
                     "scenario": scenario})
        for j, name in enumerate(mdl.st_names):
            s = mc["station"][j]
            arr_agents = float(np.sum(fl["station_arr"][j][a:b]))
            rows.append({"stop_ref": f"station:{name}", "kind": "station", "name": f"{name}역",
                         "slot_start": s0, "slot_end": s1, "arrivals": int(round(arr_agents)),
                         "background": int(round(float(np.sum(s["bg"][a:b])))),
                         "capacity": int(round(float(np.sum(s["mu"][a:b])))),
                         "load": round(float(np.sum(s["arr"][a:b])) / max(1.0, float(np.sum(s["mu"][a:b]))), 3),
                         "queue_avg": int(round(float(np.mean(s["Q"][a:b])))),
                         "wait_min": round(float(np.mean(s["wait"][a:b])), 1),
                         "mec_won": _r100(float(np.mean(s["mec"][a:b]))), "scenario": scenario})
        for j, code in enumerate(mdl.al_codes):
            al = mc["alley"][j]
            L = stay_len.get(j)
            D = int(round(float(np.mean(L)))) if L else 60
            pres = float(np.mean(fl["alley"][j][a:b]))
            a_ = data.alley(code) or {}
            rows.append({"stop_ref": code, "kind": "alley", "name": a_.get("name") or code,
                         "slot_start": s0, "slot_end": s1, "present_avg": int(round(pres)),
                         "background_avg": int(round(float(np.mean(mdl.al_bg[j][a:b])))),
                         "capacity": int(round(mdl.al_cap[j])),
                         "load": round(float(np.mean(al["occ"][a:b])) / mdl.al_cap[j], 3),
                         "dwell_assumed_min": D,
                         "mec_won": _r100(float(al["C"][min(mdl.M, a + D)] - al["C"][a])), "scenario": scenario})
    return rows


def _reference(S: dict, scenario: str) -> dict:
    """기본 동선(종료 직후 광장 → 역)을 따르는 사람 1명이 끼치는 평균 외부비용."""
    mdl: Model = S["model"]
    mc = S["mec"][scenario]
    enc = S["enc"]["baseline"] if scenario == "baseline" else S["enc"]["nchalo"]
    E = mdl.agent_E(enc, mc)
    mask = np.ones(enc["n"], dtype=bool) if scenario == "baseline" else ~S["adopter"]
    mask &= enc["sid"] >= 0          # 근처 상권에 들르지 않고 곧장 역으로 가는 사람(기본 동선)
    mask &= np.array([True] * enc["n"])
    if not mask.any():
        mask = np.ones(enc["n"], dtype=bool)
    Cp = mc["plaza"]["C"]
    plaza_part = Cp[enc["pe"]] - Cp[enc["ps"]]
    return {"scenario": scenario, "E_ref_won": _r100(float(np.mean(E[mask]))),
            "plaza_part_won": _r100(float(np.mean(plaza_part[mask]))),
            "station_part_won": _r100(float(np.mean(E[mask] - plaza_part[mask]))),
            "n_agents": int(mask.sum()),
            "social_cost_won": {k: int(round(v)) for k, v in mc["cost"].items()},
            "social_cost_total_won": int(round(sum(mc["cost"].values())))}


def compute_event(area: str, event_id: str | None, n_users: int = 500, seed: int = 7) -> dict:
    S = _state(area, event_id, n_users=n_users, seed=seed)
    ev = S["ev"]
    sim = S["trace"]["result"]
    return {"area": area, "event_id": ev["id"], "event_title": ev.get("title"), "end": ev["end"],
            "attendance": int(S["model"].attendance), "scale_people_per_agent": round(S["model"].scale, 2),
            "reference": {"baseline": _reference(S, "baseline"), "nchalo": _reference(S, "nchalo")},
            "table": _rows(S, "baseline") + _rows(S, "nchalo"),
            "simulate_delta": {k: sim["delta"][k] for k in ("anchor_peak_pct", "station_peak_15min_pct",
                                                              "people_station_peak_15min")},
            "params": {"n_users": n_users, "seed": seed, "adoption": sim["params"]["adoption"],
                       "refund_rate": REFUND_RATE, "cap_won": CAP_WON, "slot_min": SLOT_MIN}}


# ---------------------------------------------------------------- 캐시·조회
def _cache_doc() -> dict:
    with _lock:
        d = _mem.get("doc")
    if d is not None:
        return d
    try:
        with (data.scores_dir() / SCORES_FILE).open(encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {"events": {}}
    with _lock:
        _mem["doc"] = d
    return d


def _event_doc(area: str, event_id: str | None) -> dict:
    ev = _event(area, event_id)
    d = _cache_doc()
    hit = (d.get("events") or {}).get(ev["id"])
    # 같은 id 라도 행사 내용(종료 시각·관객 수)이 지금 데이터와 다르면(예: fixture 모드) 캐시를 쓰지 않는다
    if hit and hit.get("area") == area and hit.get("end") == ev.get("end") \
            and hit.get("attendance") == ev.get("expected_attendance"):
        return hit
    key = ("live", area, ev["id"])
    with _lock:
        hit = _mem.get(key)
    if hit is None:
        hit = compute_event(area, ev["id"])
        with _lock:
            _mem[key] = hit
    return hit


def externality_table(area: str, event_id: str | None = None, scenario: str | None = None) -> list[dict]:
    """[{stop_ref, kind(anchor|station|alley), name, slot_start, slot_end, mec_won, load, ...,
    discount_won, scenario}] — 15분 슬롯 × 거점. discount_won = 이 거점·슬롯에 있는 대신 기본 동선을 안 탔을 때의
    피구 할인(환급률 0.5, 상한 5,000원). scenario: baseline|nchalo|None(둘 다)."""
    doc = _event_doc(area, event_id)
    out = []
    refs = doc["reference"]
    st_mec = {}
    for r in doc["table"]:
        if r["kind"] == "station":
            st_mec[(r["scenario"], r["stop_ref"], r["slot_start"])] = r["mec_won"]
    for r in doc["table"]:
        if scenario and r["scenario"] != scenario:
            continue
        r = dict(r)
        E_ref = refs[r["scenario"]]["E_ref_won"]
        r["discount_won"] = min(CAP_WON, _r100(REFUND_RATE * max(0.0, E_ref - r["mec_won"])))
        out.append(r)
    return out


def _slot_key(t, t0) -> str:
    k = int(math.floor(geo.minutes_between(t0, t) / SLOT_MIN))
    return geo.iso(t0 + timedelta(minutes=k * SLOT_MIN))


def _lookup(doc: dict, scenario: str, stop_ref: str, t) -> dict | None:
    t0 = geo.parse_iso(doc["end"]) - timedelta(minutes=PRE_MIN)
    key = _slot_key(t, t0)
    idx = doc.get("_idx")
    if idx is None:
        idx = {(r["scenario"], r["stop_ref"], r["slot_start"]): r for r in doc["table"]}
        doc["_idx"] = idx
    return idx.get((scenario, stop_ref, key))


def _resolve(area: str, stop_ref: str):
    """stop_ref → (표 키, 종류, 좌표). POI id 는 소속 골목으로, 'station:이름' 은 역, 121곳 코드는 앵커."""
    s = str(stop_ref)
    if s.startswith("station:"):
        st = next((x for x in data.subway() if x.get("name") == s[8:]), None)
        return s, "station", st
    if data.place(s):
        return s, "anchor", data.place(s)
    a = data.alley(s)
    if a:
        return s, "alley", a
    for p in data.pois(area):
        if str(p.get("id")) == s:
            ac = p.get("alley_code")
            if ac and data.alley(str(ac)):
                return str(ac), "alley", data.alley(str(ac))
            return s, "poi", p
    return s, "unknown", None


def _onward(doc: dict, scenario: str, area: str, pt, t) -> tuple[int, str | None]:
    if pt is None:
        return 0, None
    sts = [x for x in data.subway(area, margin_km=0.5) if exitwave._lines(x)]
    if not sts:
        return 0, None
    st = min(sts, key=lambda x: geo.dist_km(pt, x))
    t2 = t + timedelta(minutes=geo.walk_minutes(pt, st))
    r = _lookup(doc, scenario, f"station:{st['name']}", t2)
    return (int(r["mec_won"]) if r else 0), st["name"]


def pigouvian_discount(area: str, event_id: str | None, stop_ref: str, slot_start: str,
                       list_price: int | None = None, refund_rate: float | None = None, cap_won: int | None = None,
                       dwell_min: float | None = None, scenario: str = "nchalo") -> dict:
    """거점·시각 하나의 피구 할인 견적.

    relief = E_ref(기본 동선 1명의 외부비용) − MEC(이 거점·슬롯) − MEC(거점 근처 역, 머문 뒤 승차 시각)
    discount_won = min(환급률 × relief, 상한), discount_rate = discount_won / list_price (정가가 있으면)."""
    rr = REFUND_RATE if refund_rate is None else float(refund_rate)
    cap = CAP_WON if cap_won is None else int(cap_won)
    doc = _event_doc(area, event_id)
    t = geo.parse_iso(slot_start)
    key, kind, obj = _resolve(area, stop_ref)
    row = _lookup(doc, scenario, key, t)
    E_ref = doc["reference"][scenario]["E_ref_won"]
    mec = int(row["mec_won"]) if row else 0
    D = float(dwell_min if dwell_min is not None else (row or {}).get("dwell_assumed_min") or 60)
    if row and row.get("dwell_assumed_min") and dwell_min is not None:
        mec = _r100(mec * D / max(1.0, row["dwell_assumed_min"]))
    onward, on_name = (0, None)
    if kind != "station":
        onward, on_name = _onward(doc, scenario, area, obj, t + timedelta(minutes=D))
    relief = max(0.0, E_ref - mec - onward)
    disc = min(cap, _r100(rr * relief))
    return {"area": area, "event_id": doc["event_id"], "stop_ref": stop_ref, "table_key": key, "kind": kind,
            "slot_start": row["slot_start"] if row else slot_start, "scenario": scenario,
            "mec_won": mec, "onward_station": on_name, "onward_mec_won": onward, "reference_mec_won": E_ref,
            "relief_won": _r100(relief), "refund_rate": rr, "cap_won": cap, "discount_won": disc,
            "discount_rate": round(disc / list_price, 3) if list_price else None,
            "fallback": row is None, "assumptions": ASSUMPTIONS}


def itinerary_discount(area: str, event_id: str, stops: list[dict], refund_rate: float | None = None,
                       cap_won: int | None = None, scenario: str = "nchalo") -> dict:
    """패키지 동선(Package.stops) 전체의 피구 할인. hooks_h.apply_pigouvian 이 쓴다."""
    rr = REFUND_RATE if refund_rate is None else float(refund_rate)
    cap = CAP_WON if cap_won is None else int(cap_won)
    doc = _event_doc(area, event_id)
    E_ref = doc["reference"][scenario]["E_ref_won"]
    parts = []
    E = 0
    last = None
    for s in stops:
        if s.get("kind") == "home":
            continue
        dep = geo.parse_iso(s.get("depart") or s.get("arrive"))
        arr = geo.parse_iso(s.get("arrive") or s.get("depart"))
        if s.get("kind") == "anchor" and s.get("role") == "venue":
            row = _lookup(doc, scenario, str(s.get("ref")), dep)
            m = _r100((row or {}).get("mec_won", 0) * PLAZA_DWELL_PKG / max(1.0, (row or {}).get("dwell_assumed_min") or 10))
            parts.append({"stop": s.get("name"), "kind": "anchor", "slot": (row or {}).get("slot_start"), "mec_won": m})
            E += m
        elif s.get("alley_code"):
            row = _lookup(doc, scenario, str(s["alley_code"]), arr)
            dw = max(1.0, geo.minutes_between(arr, dep))
            m = _r100((row or {}).get("mec_won", 0) * dw / max(1.0, (row or {}).get("dwell_assumed_min") or 60))
            parts.append({"stop": s.get("name"), "kind": "alley", "slot": (row or {}).get("slot_start"), "mec_won": m})
            E += m
        last = s
    onward, on_name = 0, None
    if last is not None:
        onward, on_name = _onward(doc, scenario, area, last, geo.parse_iso(last.get("depart") or last.get("arrive")))
    relief = max(0.0, E_ref - E - onward)
    disc = min(cap, _r100(rr * relief))
    return {"reference_mec_won": E_ref, "itinerary_mec_won": int(E), "onward_station": on_name,
            "onward_mec_won": onward, "relief_won": _r100(relief), "refund_rate": rr, "cap_won": cap,
            "discount_won": disc, "parts": parts, "scenario": scenario}


# ---------------------------------------------------------------- 예산 비교
def _wta(parties: list[str], seed: int) -> dict:
    rs = np.random.RandomState(seed + 104729)
    u = rs.uniform(size=len(parties))
    p0, th = exitwave.NATURAL_LINGER, exitwave.THETA_WON
    w = np.where(u < p0, 0.0, th * np.log((1 - p0) / np.maximum(1e-12, 1 - u)))
    return dict(zip(parties, w))


def _heuristic_reward(S: dict) -> np.ndarray:
    """에이전트별 현행 할인 총액(원): 패키지 가게 항목마다 정가 × place_tier.item_discount(동적 할인 + 숨은 핫플·핫플 등급).
    가게 몫과 제휴·정책 지원 몫을 합친 총 할인이다(가격 화면과 같은 값)."""
    ids = S["enc"]["nchalo"]["ids"]
    pos = {b: i for i, b in enumerate(ids)}
    R = np.zeros(len(ids))
    cache: dict = {}
    evs = data.events(S["model"].area)
    for rec in S["trace"]["dispatch"]:
        D = rec["D"]
        for bid, a in D["res"]["by_buyer"].items():
            if bid not in pos:
                continue
            tot = 0
            for (k, arr, _dep) in a["times"]:
                s = D["by_key"].get(k) or {}
                lp = int(s.get("list_price") or 0)
                if lp <= 0:
                    continue
                code = s.get("cong_code") or s.get("alley_code")
                ck = (code, int(arr.timestamp() // 600))
                if ck not in cache:
                    try:
                        cache[ck] = congestion.forecast(code, geo.iso(arr), evs)["index"]
                    except (KeyError, ValueError):
                        cache[ck] = 0.4
                d, _shop = place_tier.item_discount(s, cache[ck], s.get("tier_mixed"))   # 가격(router._items)과 같은 규칙(#651)
                pk = int(round(lp * (1 - d) / 100.0)) * 100
                tot += lp - pk
            R[pos[bid]] = tot
    return R


def _policy_eval(S, acc_party: dict, party_of: list[str]) -> dict:
    mdl: Model = S["model"]
    acc = np.array([acc_party[p] for p in party_of], dtype=float)
    w = mdl.scale
    fl = mdl.flows([(S["enc"]["baseline"], w * (1 - acc)), (S["enc"]["nchalo"], w * acc)])
    return {"acc": acc, "flows": fl}


def _decide(R: np.ndarray, party_of: list[str], wta: dict) -> dict:
    sums: dict = {}
    for r, p in zip(R, party_of):
        a = sums.setdefault(p, [0.0, 0])
        a[0] += r
        a[1] += 1
    return {p: (v[0] / v[1]) >= wta[p] for p, v in sums.items()}


def _outcome(S, R: np.ndarray, acc_party: dict, party_of: list[str]) -> dict:
    ev = _policy_eval(S, acc_party, party_of)
    mdl: Model = S["model"]
    mc = mdl.mec(ev["flows"])
    peak, where = mdl.station_peak_15(ev["flows"])
    acc = ev["acc"]
    return {"station_peak_15min": int(round(peak)), "station_peak_where": where,
            "plaza_peak": int(round(float(ev["flows"]["plaza"].max()))),
            "shift_share": round(float(acc.mean()), 4),
            "budget_won": int(round(float(np.sum(R * acc)) * mdl.scale)),
            "budget_per_shifter_won": int(round(float(np.sum(R * acc)) / max(1.0, float(acc.sum())))),
            "social_cost_won": int(round(sum(mc["cost"].values()))),
            "station_queue_cost_won": int(round(mc["cost"]["station"])),
            "alley_crowding_cost_won": int(round(mc["cost"]["alley"]))}


def _pigouvian_run(S, rho: float, cap: float, party_of, wta, iters: int = 8) -> tuple[np.ndarray, dict]:
    mdl: Model = S["model"]
    enc_b, enc_p = S["enc"]["baseline"], S["enc"]["nchalo"]
    mc = S["mec"]["baseline"]
    Eb, Ep = mdl.agent_E(enc_b, mc), mdl.agent_E(enc_p, mc)
    Eb_avg, Ep_avg = Eb.copy(), Ep.copy()
    for it in range(iters):
        R = np.minimum(rho * np.maximum(0.0, Eb_avg - Ep_avg), cap)
        accp = _decide(R, party_of, wta)
        fl = _policy_eval(S, accp, party_of)["flows"]
        mcn = mdl.mec(fl)
        Eb_n, Ep_n = mdl.agent_E(enc_b, mcn), mdl.agent_E(enc_p, mcn)
        Eb_avg += (Eb_n - Eb_avg) / (it + 2)
        Ep_avg += (Ep_n - Ep_avg) / (it + 2)
    R = np.minimum(rho * np.maximum(0.0, Eb_avg - Ep_avg), cap)
    R = np.round(R / 100.0) * 100.0
    return R, _decide(R, party_of, wta)


ALPHAS = [round(0.02 * i, 2) for i in range(0, 51)] + [round(1.0 + 0.1 * i, 1) for i in range(1, 21)]
FLATS = list(range(0, 6001, 100)) + list(range(6500, 15001, 500))
RHOS = (0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0, 1.5)
CAPS = (500, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 8000, 10000)


def budget_comparison(area: str = "jamsil", event_id: str | None = "ev-002", n_users: int = 500, seed: int = 7,
                      targets_pct=(0.1, 0.2, 0.3, 0.4, 0.5)) -> dict:
    """같은 분산 효과(행사장 역 15분 최대 승차)에 드는 할인 총액: 피구 vs 현행 동적 할인(휴리스틱) vs 정액.

    기준 목표 = engine.simulate 의 N차로 결과(같은 seed, adoption 0.3)가 낸 역 15분 피크 감소율."""
    from . import simulate as _sim
    S = _state(area, event_id, n_users=n_users, seed=seed, adoption=1.0)
    pid = {}
    for rec in S["trace"]["dispatch"]:
        for b in rec["buyers"]:
            pid[b["id"]] = b["party_id"]
    party_of = [pid.get(i, i) for i in S["enc"]["nchalo"]["ids"]]
    parties = sorted(set(party_of))
    wta = _wta(parties, seed)
    n = len(party_of)
    zero = np.zeros(n)
    none = _outcome(S, zero, _decide(zero, party_of, wta), party_of)
    nobody = _outcome(S, zero, {p: False for p in parties}, party_of)   # 아무도 안 옮김 = simulate 기존
    base_peak = nobody["station_peak_15min"]
    RH = _heuristic_reward(S)
    curves = {"heuristic": [], "pigouvian": [], "flat": []}
    for alpha in ALPHAS:
        R = RH * alpha
        curves["heuristic"].append({"alpha": alpha, **_outcome(S, R, _decide(R, party_of, wta), party_of)})
    for r in FLATS:
        R = np.full(n, float(r))
        curves["flat"].append({"reward_won": r, **_outcome(S, R, _decide(R, party_of, wta), party_of)})
    for rho in RHOS:
        for cap in CAPS:
            R, accp = _pigouvian_run(S, rho, cap, party_of, wta)
            curves["pigouvian"].append({"refund_rate": rho, "cap_won": cap, **_outcome(S, R, accp, party_of)})

    def cheapest(name, target, cond=None):
        ok = [c for c in curves[name] if c["station_peak_15min"] <= target and (cond is None or cond(c))]
        return min(ok, key=lambda c: (c["budget_won"], c["station_peak_15min"])) if ok else None

    def brief(c):
        if not c:
            return None
        out = {k: c[k] for k in ("budget_won", "station_peak_15min", "shift_share", "budget_per_shifter_won",
                                 "social_cost_won", "alley_crowding_cost_won")}
        for k in ("alpha", "refund_rate", "cap_won", "reward_won"):
            if k in c:
                out[k] = c[k]
        return out

    def compare(T):
        row = {"target_station_peak_15min": int(T),
               "heuristic": brief(cheapest("heuristic", T)),
               "pigouvian": brief(cheapest("pigouvian", T)),
               "pigouvian_cap5000": brief(cheapest("pigouvian", T, lambda c: c["cap_won"] == CAP_WON)),
               "flat": brief(cheapest("flat", T))}
        h = row["heuristic"]
        for k in ("pigouvian", "pigouvian_cap5000", "flat"):
            if h and row[k] and h["budget_won"]:
                row[f"ratio_{k}_vs_heuristic"] = round(row[k]["budget_won"] / h["budget_won"], 3)
        return row

    sim = _sim.simulate(area, S["ev"]["id"], n_users=n_users, seed=seed)
    ref_pct = -float(sim["delta"]["station_peak_15min_pct"])
    primary = {"definition": f"engine.simulate N차로(adoption 0.3, seed {seed})와 같은 역 15분 피크 감소 "
                             f"{ref_pct * 100:.1f}%", "target_reduction_pct": round(ref_pct, 4),
               **compare(round(base_peak * (1 - ref_pct)))}
    tl = [{"target_reduction_pct": tp, **compare(round(base_peak * (1 - tp)))} for tp in targets_pct]
    h1 = next(c for c in curves["heuristic"] if c["alpha"] == 1.0)
    best_social = {k: min(v, key=lambda c: c["social_cost_won"]) for k, v in curves.items()}
    R, accp = _pigouvian_run(S, REFUND_RATE, CAP_WON, party_of, wta)
    default = _outcome(S, R, accp, party_of)
    # 같은 사회적 비용(기본 피구 설정이 낸 수준)에 드는 예산
    sc_T = default["social_cost_won"]

    def cheapest_sc(name):
        ok = [c for c in curves[name] if c["social_cost_won"] <= sc_T]
        return brief(min(ok, key=lambda c: c["budget_won"])) if ok else None

    same_sc = {"target_social_cost_won": sc_T, "pigouvian_default": brief({**default, "refund_rate": REFUND_RATE,
                                                                           "cap_won": CAP_WON}),
               "pigouvian": cheapest_sc("pigouvian"), "heuristic": cheapest_sc("heuristic"), "flat": cheapest_sc("flat")}
    keep = ("alpha", "refund_rate", "cap_won", "reward_won", "social_cost_won", "budget_won", "station_peak_15min",
            "shift_share")
    return {"area": area, "event_id": S["ev"]["id"], "n_users": n_users, "seed": seed,
            "attendance": int(S["model"].attendance), "baseline_no_shift": nobody, "no_incentive": none,
            "primary": primary, "targets": tl, "same_social_cost": same_sc,
            "heuristic_as_is": {"alpha": 1.0, **{k: h1[k] for k in h1 if k != "alpha"},
                                "note": "현행 동적 할인(1인 평균 약 7천원)을 그대로 주면 대부분이 골목으로 옮겨 역 피크는 크게 "
                                        "줄지만 골목 혼잡 비용이 커져 사회적 비용이 기존보다 늘어난다(과잉 분산)."},
            "pigouvian_default": {"refund_rate": REFUND_RATE, "cap_won": CAP_WON, **default},
            "min_social_cost": {k: {kk: v[kk] for kk in v if kk in keep} for k, v in best_social.items()},
            "heuristic_reward_per_person_won": {"mean": int(round(float(RH.mean()))),
                                                "p10": int(np.percentile(RH, 10)), "p90": int(np.percentile(RH, 90))},
            "curves": curves,
            "method": ("모두가 기본·패키지 동선을 가진 공통 난수 시뮬레이션(simulate adoption=1, 패키지 동선 = GFBR 배정). "
                       "일행별 WTA ~ 고베 설문 참고 가정 분포, 일행 평균 보상 ≥ WTA 면 패키지 동선. 지표 = 행사장 역 15분 최대 승차"
                       "(사람, simulate 정의). 피구는 MEC 고정점(MSA 8회), 격자 ρ 15 × 상한 11 중 목표를 맞추는 최소 예산"
                       "(pigouvian_cap5000 은 상한 5,000원 고정, 손잡이 1개). 휴리스틱 α 0~3, 정액 0~15,000원.")}


# ---------------------------------------------------------------- 빌드
def _default_budget_events() -> list[str]:
    """ev-002(콘솔 기본) + 지역별로 가장 큰 저녁 행사(19~22시 종료). 처리용량을 실측 최대 승차 이상으로 올리고
    퇴장 분포를 실측 보정하면 1.1만 명 밤(ev-002)에는 역 줄이 거의 없어 피구 할인도 거의 0 이 된다 → 줄이 서는 큰 밤을 같이 본다."""
    out = ["ev-002"] if any(e["id"] == "ev-002" for e in data.events()) else []
    best: dict = {}
    for e in data.events():
        h = geo.parse_iso(e["end"]).hour
        if 19 <= h <= 22 and e.get("area"):
            k = (e.get("expected_attendance") or 0, e["id"])
            if k > best.get(e["area"], ((0, ""), None))[0]:
                best[e["area"]] = (k, e["id"])
    out += [v[1] for _, v in sorted(best.items()) if v[1] not in out]
    return out


def build(budget_events=None) -> dict:
    budget_events = _default_budget_events() if budget_events is None else budget_events
    events = {}
    for e in data.events():
        try:
            events[e["id"]] = compute_event(e["area"], e["id"])
        except Exception as ex:      # 지역 데이터가 없는 행사 등
            events[e["id"]] = {"area": e.get("area"), "event_id": e["id"], "error": str(ex), "table": [],
                               "reference": {}}
    budgets = {}
    for eid in budget_events:
        ev = data.event(eid)
        b = budget_comparison(ev["area"], eid)
        budgets[eid] = b
        events[eid]["budget"] = {k: v for k, v in b.items() if k != "curves"}
    doc = {"built_at": geo.iso(geo.now_kst()), "assumptions": ASSUMPTIONS, "events": events,
           "budget_curves": {k: v["curves"] for k, v in budgets.items()}}
    d = data.scores_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / SCORES_FILE).open("w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    with _lock:
        _mem.clear()
    return {k: v.get("budget", {}).get("primary") for k, v in events.items() if v.get("budget")}


def api_payload(area: str, event_id: str | None = None) -> dict:
    """GET /api/externality?area=&event_id= 응답."""
    doc = _event_doc(area, event_id)
    return {"area": area, "event_id": doc["event_id"], "event_title": doc.get("event_title"),
            "reference": doc["reference"], "table": externality_table(area, doc["event_id"]),
            "budget": doc.get("budget"), "assumptions": ASSUMPTIONS, "simulated": True,
            "data_sources": ["OA-12921", "OA-21285", "OA-15572", "events: sample"], "fallback": False}


if __name__ == "__main__":
    import time
    t = time.time()
    res = build()
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str)[:6000])
    print("built in", round(time.time() - t, 1), "s")
