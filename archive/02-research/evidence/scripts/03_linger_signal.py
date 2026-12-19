"""Analysis 1b: do fans stay for a second round? (OA-12921)

Game nights = 종합운동장(2) event nights from 01_subway_event_surge.py (off-season baseline variant).
Comparison = in-season (Apr-Sep) Tue-Fri non-holiday nights: game night vs non-game night, per hour,
at 종합운동장 and the neighbouring stations (잠실새내 1 stop east, 잠실 2 stops east).
A later-hour (22h~01h) rise at a neighbour = people who stayed in that area after the game.

Run after 01:  python -P scripts/03_linger_signal.py
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -P drops the script dir

import pandas as pd

from common import OUT, HOLIDAYS

_spec = importlib.util.spec_from_file_location("s1", Path(__file__).resolve().parent / "01_subway_event_surge.py")
s1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s1)

TARGETS = [("2호선", "종합운동장"), ("2호선", "잠실새내"), ("2호선", "잠실(송파구청)"), ("8호선", "잠실(송파구청)")]
HOURS = ["20", "21", "22", "23", "24+"]


def main():
    out = {}
    pd.set_option("display.width", 200)
    for year in (2025, 2024):
        ev = pd.read_csv(OUT / f"subway_event_days_{year}.csv", parse_dates=["date"])
        games = set(ev.loc[ev["station"] == "종합운동장(2)" + s1.OFF_TAG, "date"])
        df = s1.load(year)
        hol = set(pd.to_datetime(HOLIDAYS[year]))
        rows = []
        for line, name in TARGETS:
            s = df[(df["line"] == line) & (df["name"] == name) & (df["kind"] == "승차")].set_index("date")[s1.HB]
            ok = (~s.index.isin(hol)) & s.index.dayofweek.isin([1, 2, 3, 4]) & s.index.month.isin([4, 5, 6, 7, 8, 9])
            g, n = s[ok & s.index.isin(games)], s[ok & ~s.index.isin(games)]
            gm, nm = g[HOURS].median(), n[HOURS].median()
            row = {"station": f"{name}({line[0]})", "n_game": len(g), "n_nongame": len(n)}
            for h in HOURS:
                row[f"game_{h}"] = gm[h]
                row[f"non_{h}"] = nm[h]
                row[f"ratio_{h}"] = gm[h] / nm[h]
            row["excess_21_23"] = (gm["21"] + gm["22"]) - (nm["21"] + nm["22"])
            row["excess_22_01"] = (gm["22"] + gm["23"] + gm["24+"]) - (nm["22"] + nm["23"] + nm["24+"])
            row["excess_23_01"] = (gm["23"] + gm["24+"]) - (nm["23"] + nm["24+"])
            rows.append(row)
        t = pd.DataFrame(rows)
        t.to_csv(OUT / f"linger_gamenight_{year}.csv", index=False, encoding="utf-8-sig")
        print(f"== {year}")
        print(t.round(2).to_string())
        j = t.set_index("station")
        out[year] = {
            "jonghap_excess_21_23": float(j.loc["종합운동장(2)", "excess_21_23"]),
            "jamsilsaenae_ratio_23": float(j.loc["잠실새내(2)", "ratio_23"]),
            "jamsilsaenae_ratio_24p": float(j.loc["잠실새내(2)", "ratio_24+"]),
            "jamsilsaenae_excess_23_01": float(j.loc["잠실새내(2)", "excess_23_01"]),
            "jamsilsaenae_excess_22_01": float(j.loc["잠실새내(2)", "excess_22_01"]),
            "linger_ratio_22_01": float(j.loc["잠실새내(2)", "excess_22_01"] / j.loc["종합운동장(2)", "excess_21_23"]),
            "n_game": int(j.loc["잠실새내(2)", "n_game"]), "n_nongame": int(j.loc["잠실새내(2)", "n_nongame"]),
        }
    (OUT / "linger_summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
