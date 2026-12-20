"""Analysis 1: event-day surge at venue stations (OA-12921).

Event days are inferred from the data itself:
  metric      = boardings (승차) 21-22h + 22-23h for one station-line-day
  group       = day of week; public holidays are grouped with Sunday
  robust z    = (metric - group median) / (1.4826 * group MAD)   [full year]
  event day   = robust z >= 3
"Normal" for multiples = same-group median over the days that are NOT flagged.
종합운동장 also gets a sensitivity variant whose reference days are the KBO off-season
months only (1, 2, 11, 12), because in-season game nights are the majority on Tue-Fri.

Outputs: out/subway_*.csv|json, figures/fig1_*.png, figures/fig2_*.png
Run from research/evidence:  python -P scripts/01_subway_event_surge.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -P drops the script dir

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from common import (RAW, OUT, FIG, HOLIDAYS, WD_KO, style, TEXT, TEXT2, MUTED,
                    GRID, BLUE, ORANGE, GRAY_MARK)

FILES = {2025: RAW / "OA-12921_seq46.csv",  # 서울교통공사_역별 일별 시간대별 승하차인원_20251231.csv
         2024: RAW / "OA-12921_seq44.csv"}  # 서울교통공사_역별 시간대별 승하차인원(24.1~24.12).csv

HB = ["<06"] + [f"{h:02d}" for h in range(6, 24)] + ["24+"]  # 20 hourly bins
HB_LABEL = ["~06"] + [f"{h}" for h in range(6, 24)] + ["24~"]
EVENING = ["18", "19", "20", "21", "22", "23", "24+"]          # 18:00 ~ 01:00

STATIONS = [  # (line, station name in file, label, venue cluster)
    ("2호선", "종합운동장", "종합운동장(2)", "잠실종합운동장"),
    ("2호선", "잠실새내", "잠실새내(2)", "잠실종합운동장"),
    ("2호선", "잠실(송파구청)", "잠실(2)", "잠실종합운동장"),
    ("8호선", "잠실(송파구청)", "잠실(8)", "잠실종합운동장"),
    ("6호선", "월드컵경기장(성산)", "월드컵경기장(6)", "서울월드컵경기장"),
    ("2호선", "합정", "합정(2)", "서울월드컵경기장"),
    ("6호선", "합정", "합정(6)", "서울월드컵경기장"),
    ("5호선", "여의도", "여의도(5)", "여의도한강공원"),
    ("5호선", "여의나루", "여의나루(5)", "여의도한강공원"),
    ("5호선", "올림픽공원(한국체대)", "올림픽공원(5)", "올림픽공원"),
    ("8호선", "몽촌토성(평화의문)", "몽촌토성(8)", "올림픽공원"),
]
OFFSEASON_MONTHS = [1, 2, 11, 12]  # KBO off-season, used only for the 종합운동장 sensitivity variant
OFF_TAG = "·비시즌기준"
PRIMARY = ["종합운동장(2)" + OFF_TAG, "월드컵경기장(6)", "여의나루(5)", "여의도(5)", "올림픽공원(5)"]
STRIP_ORDER = ["종합운동장(2)" + OFF_TAG, "종합운동장(2)", "잠실새내(2)", "잠실(2)", "잠실(8)", "월드컵경기장(6)",
               "합정(2)", "합정(6)", "여의도(5)", "여의나루(5)", "올림픽공원(5)", "몽촌토성(8)"]


def load(year):
    df = pd.read_csv(FILES[year], encoding="cp949")
    df = df.dropna(subset=[df.columns[1]])
    cols = list(df.columns)
    ren = {cols[1]: "date", cols[2]: "line", cols[3]: "stno", cols[4]: "name", cols[5]: "kind"}
    for i, h in enumerate(HB):
        ren[cols[6 + i]] = h
    df = df.rename(columns=ren)
    df["date"] = pd.to_datetime(df["date"])
    for h in HB:
        df[h] = pd.to_numeric(df[h], errors="coerce").fillna(0)
    return df


def day_group(dates, year):
    hol = set(pd.to_datetime(HOLIDAYS[year]))
    g = dates.dt.dayofweek.copy()
    g[dates.isin(hol)] = 6
    return g


def robust_z(values, groups, ref_mask=None):
    """Robust z per group. ref_mask selects the reference days used for median/MAD."""
    ref = values if ref_mask is None else values[ref_mask]
    refg = groups if ref_mask is None else groups[ref_mask]
    med = ref.groupby(refg).median()
    mad = (ref - refg.map(med)).abs().groupby(refg).median() * 1.4826
    mad = mad.clip(lower=1.0)
    return (values - groups.map(med)) / groups.map(mad), groups.map(med)


def station_frame(b, a, grp, label, cluster, ref_mask=None):
    """Daily frame with z, multiples and concentration for one station-line."""
    m = b["21"] + b["22"]
    z, _ = robust_z(m, grp, ref_mask)
    flag = z >= 3
    # normal profile per day-group from non-event days
    nb = b[~flag].groupby(grp[~flag]).median()
    na = a[~flag].groupby(grp[~flag]).median()
    normb = nb.loc[grp.values].set_index(b.index)
    norma = na.loc[grp.values].set_index(b.index)
    norm_m = normb["21"] + normb["22"]
    ev_b = b[EVENING]
    exc_h = (b[EVENING] - normb[EVENING]).clip(lower=0)
    exc_tot = exc_h.sum(axis=1).replace(0, np.nan)
    arr = a["17"] + a["18"] + a["19"]
    d = pd.DataFrame({
        "station": label, "cluster": cluster, "date": b.index,
        "weekday": [WD_KO[w] for w in b.index.dayofweek],
        "holiday": grp.values != b.index.dayofweek, "z": z.values,
        "board_21_23": m.values, "normal_21_23": norm_m.values, "excess_21_23": (m - norm_m).values,
        "mult_21_23": (m / norm_m).values,
        "mult_21_22": (b["21"] / normb["21"]).values, "mult_22_23": (b["22"] / normb["22"]).values,
        "board_21": b["21"].values, "board_22": b["22"].values,
        "normal_21": normb["21"].values, "normal_22": normb["22"].values,
        "evening_total": ev_b.sum(axis=1).values,
        "evening_peak_hour": ev_b.idxmax(axis=1).values,
        "evening_peak_share": (ev_b.max(axis=1) / ev_b.sum(axis=1)).values,
        "excess_evening": exc_h.sum(axis=1).values,
        "excess_peak_hour": exc_h.idxmax(axis=1).values,
        "excess_peak_share": (exc_h.max(axis=1) / exc_tot).values,
        "excess_share_21_23": ((exc_h["21"] + exc_h["22"]) / exc_tot).values,
        "alight_17_20_mult": (arr / (norma["17"] + norma["18"] + norma["19"])).values,
    })
    return d, flag.values, normb


def summarise(d, flag, label, cluster, baseline):
    ev = d[flag]
    big = ev[ev["mult_21_23"] >= 1.5]
    return {
        "station": label, "cluster": cluster, "baseline": baseline, "days": len(d),
        "event_days_z3": len(ev), "event_days_z3_x1.5": len(big), "event_days_z3_x3": int((ev["mult_21_23"] >= 3).sum()),
        "normal_21_23_median_all": float(d["normal_21_23"].median()),
        "mult_21_22_median": ev["mult_21_22"].median(), "mult_21_22_max": ev["mult_21_22"].max(),
        "mult_22_23_median": ev["mult_22_23"].median(), "mult_22_23_max": ev["mult_22_23"].max(),
        "mult_21_23_median": ev["mult_21_23"].median(), "mult_21_23_max": ev["mult_21_23"].max(),
        "excess_21_23_median": ev["excess_21_23"].median(), "excess_21_23_max": ev["excess_21_23"].max(),
        "excess_21_23_sum": ev["excess_21_23"].sum(),
        "event_peak_share_median": ev["evening_peak_share"].median(),
        "normal_peak_share_median": d.loc[~flag, "evening_peak_share"].median(),
        "excess_peak_share_median": ev["excess_peak_share"].median(),
        "excess_share_21_23_median": ev["excess_share_21_23"].median(),
        "alight_17_20_mult_median": ev["alight_17_20_mult"].median(),
        "peak_hour_mode": ev["evening_peak_hour"].mode().iat[0] if len(ev) else None,
        "weekday_mix": " ".join(f"{k}{v}" for k, v in
                                ev["weekday"].value_counts().reindex(WD_KO).dropna().astype(int).items()),
    }


def analyse(year):
    df = load(year)
    rows, events, profiles, extra = [], [], {}, {}
    for line, name, label, cluster in STATIONS:
        s = df[(df["line"] == line) & (df["name"] == name)]
        b = s[s["kind"] == "승차"].set_index("date")[HB].sort_index()
        a = s[s["kind"] == "하차"].set_index("date")[HB].sort_index()
        dates = pd.Series(b.index, index=b.index)
        grp = day_group(dates, year)
        variants = [(label, None, "연중 같은 요일")]
        if name == "종합운동장":
            off = dates.dt.month.isin(OFFSEASON_MONTHS)
            variants.append((label + OFF_TAG, off, "비시즌(1·2·11·12월) 같은 요일"))
            m = b["21"] + b["22"]
            insea = dates.dt.month.isin([4, 5, 6, 7, 8, 9]) & grp.isin([1, 2, 3, 4])
            offs = off & grp.isin([1, 2, 3, 4])
            extra["jonghap_tue_fri_inseason_median"] = float(m[insea].median())
            extra["jonghap_tue_fri_offseason_median"] = float(m[offs].median())
            extra["jonghap_tue_fri_inseason_n"] = int(insea.sum())
            extra["jonghap_tue_fri_offseason_n"] = int(offs.sum())
        for lab, ref, base in variants:
            d, flag, normb = station_frame(b, a, grp, lab, cluster, ref)
            d["baseline"] = base
            events.append(d[flag].copy())
            rows.append(summarise(d, flag, lab, cluster, base))
            profiles[lab] = (b, normb, grp, pd.Series(flag, index=b.index), ref)
    summ = pd.DataFrame(rows)
    evs = pd.concat(events, ignore_index=True)
    # nights on which at least one primary venue station shows a >=1.5x event surge
    big = evs[evs["station"].isin(PRIMARY) & (evs["mult_21_23"] >= 1.5)]
    nights = big.drop_duplicates("date")
    extra["venue_event_nights_any"] = int(nights.shape[0])
    extra["venue_event_nights_by_cluster"] = big.groupby("cluster")["date"].nunique().to_dict()
    extra["venue_event_nights_weekday"] = nights["weekday"].value_counts().reindex(WD_KO).fillna(0).astype(int).to_dict()
    extra["venue_event_nights_by_month"] = nights["date"].dt.month.value_counts().sort_index().to_dict()
    extra["venue_event_nights_excess_sum"] = float(big["excess_21_23"].sum())
    return df, summ, evs, profiles, extra


def top_day(evs, label):
    """Largest 21-23h excess among non-holiday event days (holidays use the Sunday baseline)."""
    e = evs[(evs["station"] == label) & (~evs["holiday"])]
    return e.sort_values("excess_21_23", ascending=False).iloc[0]["date"]


def normal_days(profiles, label, day):
    b, normb, grp, flag, ref = profiles[label]
    g = grp.loc[day]
    sel = (grp == g) & ~flag
    if ref is not None:
        sel &= ref
    return b[sel], g


def fig_profile(profiles, evs, label, path, year, ref_note):
    b = profiles[label][0]
    day = top_day(evs, label)
    same, g = normal_days(profiles, label, day)
    q25, q50, q75 = same.quantile(0.25), same.median(), same.quantile(0.75)
    x = np.arange(len(HB))
    style()
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    ax.fill_between(x, q25, q75, color=GRAY_MARK, alpha=0.35, lw=0,
                    label=f"평소 {WD_KO[g]}요일 사분위 범위 ({len(same)}일)")
    flag, grp = profiles[label][3], profiles[label][2]
    ev_same = b[flag & (grp == g) & (grp == b.index.dayofweek)]  # detected, same weekday, not a holiday
    ev_med = ev_same.median()
    ax.plot(x, q50, color=MUTED, lw=2, label=f"평소 {WD_KO[g]}요일 중앙값")
    ax.plot(x, ev_med.values, color=ORANGE, lw=2, label=f"검출된 {WD_KO[g]}요일 행사일 중앙값 ({len(ev_same)}일)")
    ax.plot(x, b.loc[day].values, color=BLUE, lw=2, marker="o", ms=4,
            label=f"최대 행사일 {day:%Y-%m-%d}({WD_KO[day.dayofweek]})")
    i = HB.index("21")
    v, n, mm = b.loc[day, "21"], q50["21"], ev_med["21"]
    ax.annotate(f"21시대 {v:,.0f}명 = 평소 {n:,.0f}명의 {v / n:.1f}배", (i, v), xytext=(10, 0),
                textcoords="offset points", fontsize=9, color=TEXT, va="center")
    ax.annotate(f"21시대 중앙값 {mm:,.0f}명\n= 평소의 {mm / n:.1f}배", (i, mm), xytext=(12, 0),
                textcoords="offset points", fontsize=9, color=TEXT, va="center")
    ax.set_xticks(x)
    ax.set_xticklabels(HB_LABEL, fontsize=8)
    ax.set_xlabel("시간대(시작 시각)")
    ax.set_ylabel("승차 인원(명)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title(f"{label.split('·')[0]}역 시간대별 승차: 추정 행사일 vs 평소 같은 요일", loc="left")
    ax.legend(loc="upper left", fontsize=8.5)
    fig.text(0.01, 0.01, f"자료: 서울교통공사 역별 일별 시간대별 승하차(OA-12921), {year}년. 평소 = {ref_note}",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return day


def fig_profiles_grid(profiles, evs, labels, path, year):
    style()
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.4), sharex=True)
    x = np.arange(len(HB))
    for ax, label in zip(axes.flat, labels):
        b = profiles[label][0]
        day = top_day(evs, label)
        same, g = normal_days(profiles, label, day)
        q50 = same.median()
        ax.plot(x, q50, color=MUTED, lw=2, label=f"평소 {WD_KO[g]}요일 중앙값")
        ax.plot(x, b.loc[day].values, color=BLUE, lw=2, label=f"{day:%m-%d}({WD_KO[day.dayofweek]})")
        pk = int(np.argmax(b.loc[day].values))
        v = b.loc[day].iloc[pk]
        ax.annotate(f"{HB_LABEL[pk]}시대 {v:,.0f}명 (평소의 {v / max(q50.iloc[pk], 1):.0f}배)", (pk, v),
                    xytext=(-8, 0), textcoords="offset points", ha="right", va="center", fontsize=8.5, color=TEXT)
        zero = [h for h in ["17", "18", "19", "20"] if b.loc[day, h] <= 0.02 * q50[h] and q50[h] > 100]
        if zero:
            i0 = HB.index(zero[0])
            mx = int(b.loc[day, zero].max())
            ax.annotate(f"{zero[0]}~{int(zero[-1]) + 1}시 승차 시간당 {mx}명 이하\n(무정차 통과 추정)", (i0, 0),
                        xytext=(-10, 40),
                        textcoords="offset points", ha="right", fontsize=8.5, color=TEXT,
                        arrowprops=dict(arrowstyle="-", color=TEXT2, lw=0.8))
        ax.set_title(label.replace(OFF_TAG, " (평소=비시즌)"), loc="left", fontsize=11)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.legend(loc="upper left", fontsize=8)
    for ax in axes[1]:
        ax.set_xticks(x[::2])
        ax.set_xticklabels(HB_LABEL[::2], fontsize=8)
        ax.set_xlabel("시간대(시작 시각)")
    fig.suptitle("행사장 역별, 21~23시 초과 승차가 가장 컸던 날(공휴일 제외)의 시간대별 승차",
                 x=0.01, ha="left", fontsize=12, color=TEXT)
    fig.text(0.01, 0.005, f"자료: 서울교통공사 역별 일별 시간대별 승하차(OA-12921), {year}년. 평소 = 행사 미검출 같은 요일 중앙값",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_strip(evs, summ, path, year):
    style()
    labels = STRIP_ORDER
    fig, ax = plt.subplots(figsize=(11, 5.8))
    size = lambda mult: 10 + 18 * np.log2(np.clip(mult, 1, None)) ** 1.3  # noqa: E731
    for i, lab in enumerate(labels):
        ax.axhline(i, color=GRID, lw=1, zorder=0)
        e = evs[evs["station"] == lab]
        ax.scatter(e["date"], [i] * len(e), s=size(e["mult_21_23"]), color=BLUE, alpha=0.75,
                   edgecolor="white", linewidth=0.8, zorder=3)
        n = int(summ.loc[summ["station"] == lab, "event_days_z3"].iat[0])
        ax.text(1.005, i, f"{n}일", transform=ax.get_yaxis_transform(), va="center", fontsize=9, color=TEXT)
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels([lb.replace(OFF_TAG, "\n(평소=비시즌)") for lb in labels], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m월"))
    ax.grid(axis="y", visible=False)
    for m_, lab in [(1.5, "1.5배"), (3, "3배"), (10, "10배"), (50, "50배")]:
        ax.scatter([], [], s=size(m_), color=BLUE, alpha=0.75, label=lab)
    ax.legend(title="21~23시 승차 ÷ 평소", loc="upper left", bbox_to_anchor=(0, -0.07), ncol=4,
              fontsize=8.5, title_fontsize=8.5)
    ax.set_title(f"데이터로 검출한 행사일 ({year}년, 21~23시 승차 robust z ≥ 3)", loc="left")
    fig.text(0.01, 0.01, "자료: OA-12921. 같은 요일(공휴일은 일요일) 중앙값·MAD 기준. 점 크기 = 평소 대비 배수. "
                         "오른쪽 숫자 = 검출일 수. '평소=비시즌' 행은 1·2·11·12월만 기준으로 쓴 민감도 분석",
             fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 0.97, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    for year in (2025, 2024):
        df, summ, evs, profiles, extra = analyse(year)
        summ.to_csv(OUT / f"subway_station_summary_{year}.csv", index=False, encoding="utf-8-sig")
        evs.sort_values(["station", "date"]).to_csv(OUT / f"subway_event_days_{year}.csv", index=False,
                                                    encoding="utf-8-sig")
        top = evs[evs["baseline"] == "연중 같은 요일"].sort_values("excess_21_23", ascending=False).head(10)
        top.to_csv(OUT / f"subway_top10_{year}.csv", index=False, encoding="utf-8-sig")
        (OUT / f"subway_extra_{year}.json").write_text(json.dumps(extra, ensure_ascii=False, indent=1, default=str),
                                                       encoding="utf-8")
        print(f"===== {year} =====")
        print(summ.round(3).to_string())
        print(top[["date", "weekday", "station", "board_21_23", "normal_21_23", "mult_21_23", "mult_21_22",
                   "mult_22_23", "excess_peak_hour", "excess_peak_share", "alight_17_20_mult", "z"]].round(2).to_string())
        print(extra)
        if year == 2025:
            d = fig_profile(profiles, evs, "종합운동장(2)" + OFF_TAG, FIG / "fig1_profile_jonghap_2025.png", year,
                            "비시즌(1·2·11·12월) 행사 미검출 같은 요일")
            print("profile day", d)
            fig_profiles_grid(profiles, evs, ["종합운동장(2)" + OFF_TAG, "월드컵경기장(6)", "여의나루(5)", "올림픽공원(5)"],
                              FIG / "fig1b_profiles_4venues_2025.png", year)
            fig_strip(evs, summ, FIG / "fig2_event_days_strip_2025.png", year)


if __name__ == "__main__":
    main()
