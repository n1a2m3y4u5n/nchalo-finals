"""Analysis 2 (+3): night sales share of 상권 near venues (OA-15572 추정매출-상권, OA-15560 영역-상권).

night share    = (시간대_21~24 + 시간대_00~06 매출) / 당월_매출_금액 (all service types summed per 상권)
late share     = 시간대_21~24 / 당월_매출_금액
venue-adjacent = 상권 centroid within 1 km of a venue point (1.5 km as sensitivity)
Comparison set = all Seoul 상권 of the same type (골목상권 / 발달상권 / 전통시장) in the same quarter.

Optional (3):
  distance bands  : 골목상권 night share by distance to the nearest of the four venues
  season lift     : night sales (Q2+Q3) / (Q1+Q4) per 상권, ranked within the same type.
                    Q2-Q3 = KBO / K리그 / outdoor-concert season; the ranking removes the Seoul-wide season effect.

Outputs: out/sales_*.csv|json, figures/fig3_*.png, fig4_*.png, fig5_*.png
Run from research/evidence:  python -P scripts/02_night_sales_share.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -P drops the script dir

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats

from common import RAW, OUT, FIG, style, TEXT, TEXT2, MUTED, GRID, BLUE, GRAY_MARK
from geo import load_areas, MAIN_VENUES

SALES = [RAW / "OA-15572_2024" / "sales_2024.csv",  # 서울시 상권분석서비스(추정매출-상권)_2024년.csv
         RAW / "OA-15572_2025" / "sales_2025.csv"]  # 서울시 상권분석서비스(추정매출-상권)_2025년.csv
LATEST = 20254
RADIUS = 1000
RADIUS_ALT = 1500
TIME_COLS = ["시간대_00~06_매출_금액", "시간대_06~11_매출_금액", "시간대_11~14_매출_금액",
             "시간대_14~17_매출_금액", "시간대_17~21_매출_금액", "시간대_21~24_매출_금액"]
VENUE_SHORT = {"잠실종합운동장": "잠실", "올림픽공원(KSPO돔)": "KSPO돔", "서울월드컵경기장": "상암", "여의도한강공원": "여의도"}


def load_sales():
    parts = [pd.read_csv(f, encoding="cp949", dtype={"상권_코드": str, "서비스_업종_코드": str}) for f in SALES]
    s = pd.concat(parts, ignore_index=True)
    s["fnb"] = s["서비스_업종_코드"].str.startswith("CS1")  # 외식업 CS100001~CS100010
    return s


def aggregate(s, mask=None):
    x = s if mask is None else s[mask]
    g = x.groupby(["기준_년분기_코드", "상권_코드"])[["당월_매출_금액"] + TIME_COLS].sum().reset_index()
    g = g.rename(columns={"기준_년분기_코드": "q", "상권_코드": "code", "당월_매출_금액": "total"})
    g["night"] = g["시간대_21~24_매출_금액"] + g["시간대_00~06_매출_금액"]
    g["night_share"] = g["night"] / g["total"]
    g["late_share"] = g["시간대_21~24_매출_금액"] / g["total"]
    g["owl_share"] = g["시간대_00~06_매출_금액"] / g["total"]
    g["time_sum_check"] = g[TIME_COLS].sum(axis=1) / g["total"]
    return g


def pct_rank(ref, v):
    return stats.percentileofscore(ref.dropna(), v, kind="weak")


def adjacency_table(g, areas, q, radius, col="night_share"):
    x = g[g["q"] == q].merge(areas, on="code", how="left")
    rows = []
    for v in MAIN_VENUES:
        near = x[x[f"d_{v}"] <= radius]
        for _, r in near.sort_values(f"d_{v}").iterrows():
            ref = x[x["type"] == r["type"]][col]
            rows.append({"venue": v, "type": r["type"], "code": r["code"], "name": r["name"], "gu": r["gu"],
                         "dong": r["dong"], "dist_m": round(r[f"d_{v}"]), "lat": round(r["lat"], 5),
                         "lon": round(r["lon"], 5), "total_sales_krw": r["total"], "night_sales_krw": r["night"],
                         "night_share": r["night_share"], "late_share": r["late_share"], "owl_share": r["owl_share"],
                         "pct_rank_in_type": pct_rank(ref, r[col]), "type_median": ref.median(),
                         "n_type": int(ref.notna().sum())})
    return pd.DataFrame(rows)


def type_dist(g, areas, q, col="night_share"):
    x = g[g["q"] == q].merge(areas[["code", "type"]], on="code", how="left")
    return x.groupby("type")[col].describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9])


def season_lift(g, areas, year):
    """night sales (Q2+Q3)/(Q1+Q4) and night-share change, with percentile rank inside the same 상권 type."""
    y = g[g["q"].astype(str).str.startswith(str(year))].copy()
    y["season"] = np.where(y["q"] % 10 <= 1, "off", np.where(y["q"] % 10 >= 4, "off", "in"))
    p = y.pivot_table(index="code", columns="season", values=["night", "total"], aggfunc="sum")
    out = pd.DataFrame({
        "night_lift": p[("night", "in")] / p[("night", "off")],
        "total_lift": p[("total", "in")] / p[("total", "off")],
        "share_in": p[("night", "in")] / p[("total", "in")],
        "share_off": p[("night", "off")] / p[("total", "off")],
    }).reset_index()
    out["share_diff_pp"] = (out["share_in"] - out["share_off"]) * 100
    out = out.merge(areas, on="code", how="left")
    out = out[np.isfinite(out["night_lift"])]
    for c in ["night_lift", "share_diff_pp"]:
        out[f"{c}_pct"] = out.groupby("type")[c].rank(pct=True) * 100
    out["year"] = year
    return out


def fig_distribution(g, areas, adj, q, path):
    x = g[g["q"] == q].merge(areas, on="code", how="left")
    alley = x[x["type"] == "골목상권"]["night_share"] * 100
    a = adj.drop_duplicates("code")
    a = a[a["type"].isin(["골목상권", "발달상권"]) & (a["total_sales_krw"] >= 1e8)].sort_values("night_share")
    style()
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(9.5, 8.2), gridspec_kw={"height_ratios": [1, 1.25]})
    bins = np.arange(0, alley.max() + 1, 1)
    ax.hist(alley, bins=bins, color=GRAY_MARK, edgecolor="white", linewidth=1)
    med = alley.median()
    ax.axvline(med, color=TEXT2, lw=1.2)
    ax.text(med + 0.4, ax.get_ylim()[1] * 0.95, f"서울 골목상권 중앙값 {med:.1f}%", color=TEXT, fontsize=9, va="top")
    al = a[a["type"] == "골목상권"]
    ax.scatter(al["night_share"] * 100, np.full(len(al), -3), marker="|", s=220, color=BLUE, linewidth=2.5,
               label=f"행사장 1km 안 골목상권 (분기 매출 1억 원 이상 {len(al)}곳)", clip_on=False, zorder=5)
    ax.set_ylim(bottom=-6)
    ax.set_xlabel("야간 매출 비중 (21~24시 + 00~06시, %)")
    ax.set_ylabel("골목상권 수")
    ax.legend(loc="center right", fontsize=9)
    ax.set_title(f"A. 서울 골목상권 {len(alley):,}곳의 야간 매출 비중 분포 ({str(q)[:4]}년 {str(q)[4]}분기)", loc="left", fontsize=11)

    yy = np.arange(len(a))
    meds = a["type_median"] * 100
    bx.hlines(yy, 0, a["night_share"] * 100, color=GRID, lw=1)
    bx.scatter(meds, yy, marker="|", s=160, color=TEXT2, linewidth=1.6, label="같은 유형 서울 중앙값", zorder=3)
    bx.scatter(a["night_share"] * 100, yy, s=48, color=BLUE, edgecolor="white", linewidth=1.5, label="해당 상권", zorder=4)
    for i, (_, r) in enumerate(a.iterrows()):
        bx.text(max(r["night_share"], r["type_median"]) * 100 + 0.8, i,
                f"{r['night_share'] * 100:.1f}%  (같은 유형 백분위 {r['pct_rank_in_type']:.0f})", va="center", fontsize=8.5,
                color=TEXT)
    bx.set_yticks(yy)
    bx.set_yticklabels([f"{r['name']} [{r['type'][:2]}·{VENUE_SHORT[r['venue']]} {r['dist_m'] / 1000:.1f}km]"
                        for _, r in a.iterrows()], fontsize=8.5)
    bx.set_xlim(0, max(a["night_share"].max(), a["type_median"].max()) * 100 * 1.55)
    bx.set_xlabel("야간 매출 비중 (%)")
    bx.grid(axis="y", visible=False)
    bx.legend(loc="lower right", fontsize=8.5)
    bx.set_title("B. 행사장 1km 안 골목·발달상권 (분기 매출 1억 원 이상)", loc="left", fontsize=11)
    fig.text(0.01, 0.005, "자료: 서울시 상권분석서비스 추정매출-상권(OA-15572), 영역-상권(OA-15560). 거리 = 상권 중심점~행사장 중심 직선거리. "
                          "백분위 = 같은 유형 서울 상권 중 이 값 이하인 비율(%)",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_distance(dist_tab, rho, path):
    style()
    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    xs = np.arange(len(dist_tab))
    ax.bar(xs, dist_tab["50%"] * 100, width=0.5, color=BLUE)
    for i, (_, r) in enumerate(dist_tab.iterrows()):
        ax.text(i, r["50%"] * 100 + 0.2, f"{r['50%'] * 100:.1f}%\n({int(r['count'])}곳)", ha="center", va="bottom",
                fontsize=9, color=TEXT)
    ax.set_xticks(xs)
    ax.set_xticklabels(dist_tab.index.astype(str))
    ax.set_xlabel("가장 가까운 행사장까지 거리")
    ax.set_ylabel("야간 매출 비중 중앙값 (%)")
    ax.set_ylim(0, dist_tab["50%"].max() * 100 * 1.35)
    ax.grid(axis="x", visible=False)
    ax.set_title("행사장과의 거리별 골목상권 야간 매출 비중 중앙값", loc="left")
    fig.text(0.01, 0.01, "자료: OA-15572(2025년 4분기), OA-15560. 행사장 4곳(잠실종합운동장·KSPO돔·월드컵경기장·여의도한강공원).\n"
                         f"5km 안 골목상권에서 거리와 야간 비중의 순위상관 ρ = {rho:.2f} (유의하지 않음). 1km 안은 7곳뿐이라 차이로 보기 어려움",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_season(lift, focus, year, path):
    """Season lift of night sales, percentile within type, for venue-side 상권 (top) vs Seoul distribution."""
    f = lift[lift["code"].isin(focus["code"])].merge(focus[["code", "venue_short"]], on="code")
    f = f.sort_values("night_lift")
    style()
    fig, ax = plt.subplots(figsize=(9.2, 0.42 * len(f) + 1.6))
    yy = np.arange(len(f))
    ax.axvline(100, color=TEXT2, lw=1)
    for i, (_, r) in enumerate(f.iterrows()):
        med = lift.loc[lift["type"] == r["type"], "night_lift"].median()
        ax.scatter([med * 100], [i], marker="|", s=140, color=TEXT2, linewidth=1.6, zorder=3)
        ax.scatter([r["night_lift"] * 100], [i], s=48, color=BLUE, edgecolor="white", linewidth=1.5, zorder=4)
        ax.text(max(r["night_lift"], med) * 100 + 2, i,
                f"{r['night_lift'] * 100:.0f}  (같은 유형 백분위 {r['night_lift_pct']:.0f})", va="center", fontsize=8.5, color=TEXT)
    ax.scatter([], [], marker="|", s=140, color=TEXT2, linewidth=1.6, label="같은 유형 서울 중앙값")
    ax.scatter([], [], s=48, color=BLUE, label="해당 상권")
    ax.set_yticks(yy)
    ax.set_yticklabels([f"{r['name']} [{r['type'][:2]}·{r['venue_short']}]" for _, r in f.iterrows()], fontsize=8.5)
    ax.set_xlim(min(60, f["night_lift"].min() * 100 - 5), max(f["night_lift"].max() * 100, 130) * 1.25)
    ax.set_xlabel("야간 매출 시즌 지수: 2·3분기 합 ÷ 1·4분기 합 × 100")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -0.09), ncol=2, fontsize=8.5)
    ax.set_title(f"행사 시즌(2·3분기)에 행사장 옆 상권의 밤 매출이 더 늘었나? ({year}년)", loc="left")
    fig.text(0.01, 0.01, "자료: OA-15572, OA-15560. 행사장 1km 안 골목·발달상권(분기 매출 1억 원 이상) + 1.5km 안 몽촌토성역·방이역 1번·삼전역 1번. "
                         "백분위 = 같은 유형 서울 상권 중 이 값 이하인 비율",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    areas = load_areas()
    s = load_sales()
    g = aggregate(s)
    gf = aggregate(s, s["fnb"])
    print("quarters:", sorted(g["q"].unique()))
    print("time-sum / total check:", g["time_sum_check"].describe().round(4).to_dict())
    print("codes without area:", len(set(g.loc[g["q"] == LATEST, "code"]) - set(areas["code"])))
    res = {}

    # ---- 2. latest quarter
    dist = type_dist(g, areas, LATEST)
    print(dist.round(4))
    dist.to_csv(OUT / "sales_type_distribution_2025Q4.csv", encoding="utf-8-sig")
    type_dist(gf, areas, LATEST).to_csv(OUT / "sales_type_distribution_2025Q4_fnb.csv", encoding="utf-8-sig")
    adj = adjacency_table(g, areas, LATEST, RADIUS)
    adj_alt = adjacency_table(g, areas, LATEST, RADIUS_ALT)
    adj_f = adjacency_table(gf, areas, LATEST, RADIUS)
    adj.to_csv(OUT / "sales_venue_adjacent_1km_2025Q4.csv", index=False, encoding="utf-8-sig")
    adj_alt.to_csv(OUT / "sales_venue_adjacent_1500m_2025Q4.csv", index=False, encoding="utf-8-sig")
    adj_f.to_csv(OUT / "sales_venue_adjacent_1km_2025Q4_fnb.csv", index=False, encoding="utf-8-sig")
    print(adj[["venue", "type", "name", "dist_m", "night_share", "late_share", "owl_share", "pct_rank_in_type",
               "type_median", "total_sales_krw"]].round(3).to_string())
    print("-- F&B only")
    print(adj_f[["venue", "type", "name", "night_share", "pct_rank_in_type", "type_median"]].round(3).to_string())

    x = g[g["q"] == LATEST].merge(areas, on="code", how="left")
    xf = gf[gf["q"] == LATEST].merge(areas, on="code", how="left")
    for tag, tab, base in [("1km", adj, x), ("1500m", adj_alt, x), ("1km_fnb", adj_f, xf)]:
        for t in ["골목상권", "발달상권"]:
            a = tab[tab["type"] == t].drop_duplicates("code")
            ref = base[base["type"] == t]
            rest = ref[~ref["code"].isin(a["code"])]["night_share"]
            if len(a) == 0:
                continue
            u = stats.mannwhitneyu(a["night_share"], rest, alternative="two-sided") if len(a) >= 3 else None
            res[f"{tag}_{t}"] = {
                "n_adjacent": len(a), "adjacent_median": a["night_share"].median(),
                "adjacent_sales_weighted": a["night_sales_krw"].sum() / a["total_sales_krw"].sum(),
                "seoul_median": ref["night_share"].median(), "seoul_n": len(ref),
                "adjacent_median_pct_rank": pct_rank(ref["night_share"], a["night_share"].median()),
                "share_of_adjacent_above_seoul_median": float((a["night_share"] > ref["night_share"].median()).mean()),
                "mannwhitney_p": None if u is None else float(u.pvalue),
            }
    for t in ["골목상권", "발달상권", "전통시장", "관광특구"]:
        ref = x[x["type"] == t]
        res[f"seoul_{t}_weighted_night_share"] = ref["night"].sum() / ref["total"].sum()
    res["seoul_all_weighted_night_share"] = x["night"].sum() / x["total"].sum()

    # annual 2025 robustness (sum of four quarters)
    y = g[g["q"].astype(str).str.startswith("2025")].groupby("code")[["total", "night"]].sum().reset_index()
    y["night_share"] = y["night"] / y["total"]
    y = y.merge(areas, on="code", how="left")
    for t in ["골목상권", "발달상권"]:
        ref = y[y["type"] == t]
        a = ref[ref["dist_nearest_m"] <= RADIUS]
        res[f"annual2025_1km_{t}"] = {"n_adjacent": len(a), "adjacent_median": a["night_share"].median(),
                                      "seoul_median": ref["night_share"].median(),
                                      "adjacent_median_pct_rank": pct_rank(ref["night_share"], a["night_share"].median())}

    # ---- 3a. distance bands (골목상권, nearest of the four venues)
    al = x[x["type"] == "골목상권"].copy()
    al["band"] = pd.cut(al["dist_nearest_m"], [0, 1000, 2000, 3000, 5000, np.inf],
                        labels=["~1km", "1~2km", "2~3km", "3~5km", "5km~"])
    dist_tab = al.groupby("band", observed=False)["night_share"].describe()
    print(dist_tab.round(4))
    dist_tab.to_csv(OUT / "sales_alley_distance_bands_2025Q4.csv", encoding="utf-8-sig")
    w = al[al["dist_nearest_m"] <= 5000]
    rho = stats.spearmanr(w["dist_nearest_m"], w["night_share"])
    res["spearman_dist_vs_night_alley_within5km"] = {"rho": float(rho.statistic), "p": float(rho.pvalue), "n": len(w)}

    # ---- 3b. quarterly medians (1.5 km alleys) and season lift
    adj_codes = set(adj_alt.loc[adj_alt["type"] == "골목상권", "code"])
    gg = g.merge(areas[["code", "type"]], on="code", how="left")
    ga = gg[gg["type"] == "골목상권"]
    qt = pd.DataFrame({
        "seoul_alley_median": ga.groupby("q")["night_share"].median(),
        "adj_alley_median": ga[ga["code"].isin(adj_codes)].groupby("q")["night_share"].median(),
    })
    print(qt.round(4))
    qt.to_csv(OUT / "sales_quarterly_adjacent_vs_seoul.csv", encoding="utf-8-sig")

    focus = adj[adj["total_sales_krw"] >= 1e8].drop_duplicates("code")[["code", "venue"]]
    extra_names = ["방이역 1번", "방이역 4번", "몽촌토성역", "삼전역 1번", "잠실새내역(신천)"]  # 먹자골목 일대 1.5 km 안
    focus = pd.concat([focus, adj_alt[adj_alt["name"].isin(extra_names)].drop_duplicates("code")[["code", "venue"]]])
    focus = focus.drop_duplicates("code")
    focus = focus[focus["code"].isin(areas.loc[areas["type"].isin(["골목상권", "발달상권"]), "code"])]
    focus["venue_short"] = focus["venue"].map(VENUE_SHORT)
    lifts = []
    for yr in (2024, 2025):
        lift = season_lift(g, areas, yr)
        lifts.append(lift)
        f = lift[lift["code"].isin(focus["code"])]
        print(f"-- season lift {yr}")
        print(f[["name", "type", "night_lift", "night_lift_pct", "total_lift", "share_diff_pp", "share_diff_pp_pct"]]
              .sort_values("night_lift").round(3).to_string())
        med = lift.groupby("type")["night_lift"].median().to_dict()
        res[f"season_lift_{yr}_type_median"] = med
        res[f"season_lift_{yr}_focus_median_pct"] = float(f["night_lift_pct"].median())
        res[f"season_lift_{yr}_focus_share_above_type_median"] = float((f["night_lift_pct"] > 50).mean())
        res[f"season_lift_{yr}_focus_n"] = int(len(f))
        if yr == 2025:
            fig_season(lift, focus, yr, FIG / "fig5_season_lift_venue_side_2025.png")
    lift_all = pd.concat(lifts)
    lift_all.to_csv(OUT / "sales_season_lift_all.csv", index=False, encoding="utf-8-sig")

    # reference places named in the concept (2차 골목 후보) and big station 상권 nearby
    ref_names = ["송파나루역 1번(송리단길)", "방이동먹자골목", "잠실새내역(신천)", "월드컵경기장역(월드컵경기장)",
                 "석촌역(석촌호수)", "잠실역"]
    rrows = []
    for nm in ref_names:
        c = areas.loc[areas["name"] == nm, "code"].iat[0]
        t = areas.loc[areas["code"] == c, "type"].iat[0]
        row = {"name": nm, "type": t, "dist_잠실종합운동장_m": round(areas.loc[areas["code"] == c, "d_잠실종합운동장"].iat[0]),
               "dist_KSPO_m": round(areas.loc[areas["code"] == c, "d_올림픽공원(KSPO돔)"].iat[0])}
        for tag, base in [("all", x), ("fnb", xf)]:
            ref = base[base["type"] == t]["night_share"]
            v = base.loc[base["code"] == c, "night_share"].iat[0]
            row[f"night_share_{tag}"] = v
            row[f"pct_{tag}"] = pct_rank(ref, v)
        for yr in (2024, 2025):
            l = lift_all[(lift_all["code"] == c) & (lift_all["year"] == yr)]
            row[f"season_lift_{yr}"] = l["night_lift"].iat[0]
            row[f"season_lift_pct_{yr}"] = l["night_lift_pct"].iat[0]
        rrows.append(row)
    refp = pd.DataFrame(rrows)
    refp.to_csv(OUT / "sales_reference_places.csv", index=False, encoding="utf-8-sig")
    print(refp.round(3).to_string())

    (OUT / "sales_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    for k, v in res.items():
        print(k, v)

    fig_distribution(g, areas, adj, LATEST, FIG / "fig3_alley_night_share_distribution_2025Q4.png")
    fig_distance(dist_tab, rho.statistic, FIG / "fig4_alley_night_share_by_distance_2025Q4.png")


if __name__ == "__main__":
    main()
