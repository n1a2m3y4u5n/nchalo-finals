"""E2 공통: 경로, 차트 스타일, OA-12921 로더, 엔진 import.

실행: research/impact/problem 에서 `python -P scripts/<name>.py`.
app/ 은 읽기 전용으로만 쓴다(엔진 함수 호출만, 파일 수정 없음).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

HERE = Path(__file__).resolve().parents[1]          # research/impact/problem
PROJECT = HERE.parents[2]                           # dopamine-seoul-24
APP = PROJECT / "app"
OUT = HERE / "out"
FIG = HERE / "figures"
RAWDIR = HERE / "raw"
for p in (OUT, FIG, RAWDIR):
    p.mkdir(exist_ok=True)

RAW_12921 = {
    2023: APP / "pipeline/raw/OA-12921/OA-12921_seq45_2023.csv",
    2024: PROJECT / "research/evidence/raw/OA-12921_seq44.csv",
    2025: PROJECT / "research/evidence/raw/OA-12921_seq46.csv",
}
HOURS = ["h05", *[f"h{h:02d}" for h in range(6, 24)], "h24"]   # h05 = 06시 이전, h24 = 24시 이후

# 2023~2025 공휴일(engine.linger.HOLIDAYS 와 같음)
def holidays() -> set:
    sys.path.insert(0, str(APP))
    from engine import linger
    s = set()
    for y in (2023, 2024, 2025):
        s |= {pd.Timestamp(d) for d in linger.HOLIDAYS[y]}
    return s


def engine():
    """app/engine 을 import 해서 돌려준다(읽기 전용)."""
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    import engine as E  # noqa: F401
    from engine import hooks_h, simulate, exitwave, data, geo, grouping, router  # noqa: F401
    return sys.modules["engine"]


# ------------------------------------------------------------------ 스타일
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT2 = "#52514e"
MUTED = "#9a9893"
GRID = "#e6e5e1"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
AQUA = "#1baf7a"
PURPLE = "#7c5cd6"
GRAY_MARK = "#c9c8c3"
RED = "#d64545"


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


def save(fig, name: str):
    p = FIG / name
    fig.savefig(p, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("saved", p.relative_to(PROJECT))


def dump(obj, name: str):
    p = OUT / name
    with p.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=_np_default)
    print("saved", p.relative_to(PROJECT))


def _np_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def load_json(name: str):
    with (OUT / name).open(encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ OA-12921
STATIONS = {  # (역명, 호선 문자열)
    "종합운동장(2)": ("종합운동장", "2호선"), "잠실새내(2)": ("잠실새내", "2호선"), "잠실(2)": ("잠실", "2호선"),
    "잠실(8)": ("잠실", "8호선"), "삼성(2)": ("삼성", "2호선"), "올림픽공원(5)": ("올림픽공원", "5호선"),
    "몽촌토성(8)": ("몽촌토성", "8호선"), "월드컵경기장(6)": ("월드컵경기장", "6호선"),
    "여의나루(5)": ("여의나루", "5호선"), "여의도(5)": ("여의도", "5호선"), "석촌(8)": ("석촌", "8호선"),
    "잠실나루(2)": ("잠실나루", "2호선"), "송파(8)": ("송파", "8호선"),
}


def tidy_path() -> Path:
    return OUT / "subway_hourly_selected.csv"


def load_tidy() -> pd.DataFrame:
    df = pd.read_csv(tidy_path(), parse_dates=["date"])
    return df


def engine_state() -> dict:
    """실행에 쓴 엔진·데이터 상태(파일 sha256 앞 12자리와 수정 시각) — 재현 기록용."""
    import datetime as _dt
    import hashlib
    files = sorted((APP / "engine").glob("*.py")) + [APP / "data" / f for f in (
        "events.json", "transit.json", "alleys.json", "od_demand.json", "pois.json", "places.json", "linger.json")]
    out = {}
    for p in files:
        if p.exists():
            out[str(p.relative_to(APP)).replace("\\", "/")] = {
                "sha256_12": hashlib.sha256(p.read_bytes()).hexdigest()[:12],
                "mtime": _dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
    return out
