"""Shared paths, chart style and helpers for the evidence scripts.

Run every script from research/evidence with `python -P scripts/<name>.py`.
"""
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

EVID = Path(__file__).resolve().parents[1]
RAW = EVID / "raw"
OUT = EVID / "out"
FIG = EVID / "figures"
OUT.mkdir(exist_ok=True)
FIG.mkdir(exist_ok=True)

# Palette (dataviz reference palette, light mode)
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT2 = "#52514e"
MUTED = "#9a9893"
GRID = "#e6e5e1"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
AQUA = "#1baf7a"
GRAY_MARK = "#c9c8c3"


def style():
    plt.rcParams.update({
        "font.family": "Malgun Gothic",
        "axes.unicode_minus": False,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID,
        "axes.labelcolor": TEXT2,
        "axes.titlecolor": TEXT,
        "xtick.color": TEXT2,
        "ytick.color": TEXT2,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 1,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 10,
        "axes.titlesize": 12,
        "legend.frameon": False,
    })


# Korean public holidays (grouped with Sunday when building same-weekday baselines)
HOLIDAYS = {
    2024: ["2024-01-01", "2024-02-09", "2024-02-10", "2024-02-11", "2024-02-12",
           "2024-03-01", "2024-04-10", "2024-05-05", "2024-05-06", "2024-05-15",
           "2024-06-06", "2024-08-15", "2024-09-16", "2024-09-17", "2024-09-18",
           "2024-10-01", "2024-10-03", "2024-10-09", "2024-12-25"],
    2025: ["2025-01-01", "2025-01-27", "2025-01-28", "2025-01-29", "2025-01-30",
           "2025-03-01", "2025-03-03", "2025-05-05", "2025-05-06", "2025-06-03",
           "2025-06-06", "2025-08-15", "2025-10-03", "2025-10-05", "2025-10-06",
           "2025-10-07", "2025-10-08", "2025-10-09", "2025-12-25"],
}

WD_KO = ["월", "화", "수", "목", "금", "토", "일"]
