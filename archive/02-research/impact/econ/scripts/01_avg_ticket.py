"""E1-01. 확산 거점 골목의 야간(21~24시) 외식업 건당 결제액(객단가) 도출.

자료: OA-15572 서울시 상권분석서비스(추정매출-상권), app/pipeline/raw/OA-15572/sheet.csv (2025Q1~2026Q2, cp949). 읽기 전용.
방법: 상권 × 분기별로 외식업 10개 업종(CS100001~CS100010) 21~24시 매출 금액 합 ÷ 21~24시 매출 건수 합.
  (원자료 열 이름 '시간대_건수~24_매출_건수'가 21~24시 건수다. 금액 열 '시간대_21~24_매출_금액'과 짝.)
출력: out/avg_ticket.json, out/avg_ticket_alleys.csv
실행: python -P scripts/01_avg_ticket.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]           # research/impact/econ
PROJ = ROOT.parents[2]                                # dopamine-seoul-24
SRC = PROJ / "app" / "pipeline" / "raw" / "OA-15572" / "sheet.csv"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

FOOD = {f"CS1000{i:02d}" for i in range(1, 11)}
BAR, KOREAN, CAFE = "CS100009", "CS100001", "CS100010"
TARGETS = {  # 확산 거점(사업계획서 6-1) + 앵커 참고
    "3111004": ("삼전역 1번", "확산"), "3111062": ("둔촌동역 3번(성내3동주민센터)", "확산"),
    "3111053": ("성내천어린이공원(하니사랑길)", "확산"), "3120228": ("석촌역(석촌호수)", "확산"),
    "3120225": ("잠실새내역(신천)", "앵커"), "3111013": ("송파나루역 1번(송리단길)", "앵커"),
    "3120229": ("방이동먹자골목", "앵커"),
}
AMT, CNT = "시간대_21~24_매출_금액", "시간대_건수~24_매출_건수"
AMT17, CNT17 = "시간대_17~21_매출_금액", "시간대_건수~21_매출_건수"


def main():
    usecols = ["기준_년분기_코드", "상권_구분_코드_명", "상권_코드", "상권_코드_명", "서비스_업종_코드",
               "서비스_업종_코드_명", AMT, CNT, AMT17, CNT17, "당월_매출_금액", "당월_매출_건수"]
    df = pd.read_csv(SRC, encoding="cp949", usecols=usecols, dtype={"상권_코드": str, "기준_년분기_코드": str})
    df = df[df["서비스_업종_코드"].isin(FOOD)].copy()
    quarters = sorted(df["기준_년분기_코드"].unique())

    g = df.groupby(["기준_년분기_코드", "상권_코드", "상권_코드_명", "상권_구분_코드_명"])[[AMT, CNT, AMT17, CNT17]].sum()
    g = g.reset_index()
    g["ticket_21_24"] = g[AMT] / g[CNT].replace(0, np.nan)
    g["ticket_17_21"] = g[AMT17] / g[CNT17].replace(0, np.nan)

    # 서울 골목상권 분포 (건수 100건 이상 분기만)
    res = {"source": "OA-15572 추정매출-상권 sheet.csv (app/pipeline/raw, 읽기 전용)", "quarters": quarters,
           "definition": "외식업 10개 업종 21~24시 매출금액 합 ÷ 21~24시 매출건수 합 (카드 결제 1건 = 일행 결제일 수 있음)"}
    dist = {}
    for q in quarters:
        s = g[(g["기준_년분기_코드"] == q) & (g["상권_구분_코드_명"] == "골목상권") & (g[CNT] >= 100)]["ticket_21_24"]
        dist[q] = {"n": int(s.size), "p10": float(s.quantile(.1)), "p25": float(s.quantile(.25)),
                   "median": float(s.median()), "p75": float(s.quantile(.75)), "p90": float(s.quantile(.9))}
    res["seoul_alley_ticket_21_24_by_quarter"] = dist

    # 업종별(주점·한식·카페) 서울 골목상권 중앙값, 최근 4개 분기
    last4 = quarters[-4:]
    sub = df[df["기준_년분기_코드"].isin(last4) & (df["상권_구분_코드_명"] == "골목상권")]
    by = {}
    for code in (BAR, KOREAN, CAFE):
        x = sub[sub["서비스_업종_코드"] == code].groupby("상권_코드")[[AMT, CNT]].sum()
        x = x[x[CNT] >= 100]
        t = x[AMT] / x[CNT]
        name = sub[sub["서비스_업종_코드"] == code]["서비스_업종_코드_명"].iloc[0]
        by[name] = {"n_alleys": int(t.size), "median": float(t.median()), "p25": float(t.quantile(.25)),
                    "p75": float(t.quantile(.75)), "pooled": float(x[AMT].sum() / x[CNT].sum())}
    res["seoul_alley_ticket_21_24_by_category_last4q"] = by

    # 대상 골목: 최근 4개 분기 합산 객단가, 하루 평균 21~24시 외식 결제 건수
    rows = []
    for code, (nm, role) in TARGETS.items():
        x = g[(g["상권_코드"] == code) & g["기준_년분기_코드"].isin(last4)]
        if x.empty:
            continue
        amt, cnt = float(x[AMT].sum()), float(x[CNT].sum())
        days = 365.0
        per_cat = {}
        for ccode in (BAR, KOREAN, CAFE):
            y = df[(df["상권_코드"] == code) & df["기준_년분기_코드"].isin(last4) & (df["서비스_업종_코드"] == ccode)]
            if len(y) and y[CNT].sum() > 0:
                per_cat[ccode] = round(float(y[AMT].sum() / y[CNT].sum()))
        rows.append({"code": code, "name": nm, "role": role, "ticket_21_24": round(amt / cnt) if cnt else None,
                     "ticket_17_21": round(float(x[AMT17].sum() / x[CNT17].sum())) if x[CNT17].sum() else None,
                     "tx_21_24_per_day": round(cnt / days, 1), "sales_21_24_per_day_won": round(amt / days),
                     "ticket_bar": per_cat.get(BAR), "ticket_korean": per_cat.get(KOREAN), "ticket_cafe": per_cat.get(CAFE),
                     "quarters": last4})
    res["target_alleys_last4q"] = rows
    diff = [r for r in rows if r["role"] == "확산"]
    tot_amt = sum(r["sales_21_24_per_day_won"] for r in diff)
    tot_cnt = sum(r["tx_21_24_per_day"] for r in diff)
    res["diffusion_pooled"] = {"ticket_21_24": round(tot_amt / tot_cnt), "tx_21_24_per_day": round(tot_cnt, 1),
                               "sales_21_24_per_day_won": round(tot_amt), "alleys": [r["name"] for r in diff]}
    # 엔진이 실제로 패키지를 보내는 골목(02_engine_runs.py 결과, 늘어난 방문 > 0)의 객단가·매출
    eng = OUT / "engine_runs.json"
    if eng.exists():
        E = json.loads(eng.read_text(encoding="utf-8"))
        routed = {}
        for r in E["runs_5000"]:
            if "error" in r:
                continue
            src = r.get("adopter_alley_visits")          # 엔진이 주는 구매자 골목 방문(있으면 우선)
            items = (src.items() if src else
                     ((c, v - r["alley_visits_baseline"].get(c, 0)) for c, v in r["alley_visits_nchalo"].items()))
            for c, inc in items:
                if inc > 0:
                    routed.setdefault(r["event_id"], {}).setdefault(c, 0)
                    routed[r["event_id"]][c] += inc
        names = dict(zip(g["상권_코드"], g["상권_코드_명"]))
        res["engine_routed"] = {}
        for ev, cw in routed.items():
            al = []
            for code, w in sorted(cw.items(), key=lambda kv: -kv[1]):
                x = g[(g["상권_코드"] == code) & g["기준_년분기_코드"].isin(last4)]
                if x.empty or x[CNT].sum() == 0:
                    continue
                al.append({"code": code, "name": names.get(code), "visit_weight": w,
                           "ticket_21_24": round(float(x[AMT].sum() / x[CNT].sum())),
                           "sales_21_24_per_day_won": round(float(x[AMT].sum()) / 365.0),
                           "tx_21_24_per_day": round(float(x[CNT].sum()) / 365.0, 1)})
            W = sum(a["visit_weight"] for a in al)
            res["engine_routed"][ev] = {"alleys": al, "engine_runs_window": [E["started"], E["finished"]],
                                        "ticket_weighted": round(sum(a["ticket_21_24"] * a["visit_weight"] for a in al) / W),
                                        "sales_21_24_per_day_won": round(sum(a["sales_21_24_per_day_won"] for a in al))}
    pd.DataFrame(rows).to_csv(OUT / "avg_ticket_alleys.csv", index=False, encoding="utf-8-sig")
    (OUT / "avg_ticket.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
