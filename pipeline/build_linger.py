"""O1·O2 데이터 생성 (에이전트 G): data/linger.json

체류 전환 지수 ELI, 무일정 행사 감지, 행사 예측 모형(2024 학습 → 2025 검증)을 만든다.
알고리즘 본체는 engine/linger.py (numpy만 사용, 서버·테스트와 같은 코드). 여기서는 읽기·집계·학습·저장.

원본(신뢰할 수 없는 다운로드로 취급, 읽기만 한다):
  OA-12921 서울교통공사 역별 일별 시간대별 승하차 (1~8호선)
    2023: app/pipeline/raw/OA-12921/OA-12921_seq45_2023.csv   (없으면 --download 로 받는다)
    2024: research/evidence/raw/OA-12921_seq44.csv            (F가 받은 파일 재사용)
    2025: app/pipeline/raw/OA-12921/*20251231*.csv 또는 research/evidence/raw/OA-12921_seq46.csv
  OA-22441 서울교통공사 9호선 2·3단계 역별 일별 시간대별 승하차 (v2): app/pipeline/raw/OA-22441/*_{year}1231.csv
    (python -P app/pipeline/download.py get OA-22441 "승하차인원_2025") 열 "00시-01시" … "23시-24시", 순승차/순하차.
    "00시-01시"는 같은 영업일의 자정 이후다(금요일 행 평균 33명 vs 토·일 0.2명: 토·일은 자정 전 막차) → 23~01시 = 23시 + 00시.
  OA-12252 지하철 호선별 역별 시간대별 승하차 (월별, 9호선 포함) → 9호선 1단계(여의도·샛강) 누락 보정 계수
ELI v2 = v1과 같은 행사 밤(대표 역 감지) × 9호선을 더한 역 집합. v1(9호선 없음)·민감도(9호선 인근 역 추가)도 같이 계산.
실행: python -P app/pipeline/build_linger.py [--B 1000] [--download]
"""
from __future__ import annotations

import argparse
import io
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PIPE = Path(__file__).resolve().parent
APP = PIPE.parent
PROJECT = APP.parent
RAW = PIPE / "raw"
DATA = APP / "data"
sys.path.insert(0, str(APP))  # -P 는 스크립트 경로를 빼므로 engine 을 직접 찾게 한다

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from engine import linger as L  # noqa: E402

KST = timezone(timedelta(hours=9))
YEARS = [2023, 2024, 2025]
TRAIN_YEAR, VALID_YEAR = 2024, 2025
HB = ["<06"] + [f"{h:02d}" for h in range(6, 24)] + ["24+"]
SEQ = {2023: "45", 2024: "44", 2025: "46"}
CANDIDATES = {
    2023: [RAW / "OA-12921" / "OA-12921_seq45_2023.csv"],
    2024: [RAW / "OA-12921" / "OA-12921_seq44_2024.csv", PROJECT / "research/evidence/raw/OA-12921_seq44.csv"],
    2025: [*sorted((RAW / "OA-12921").glob("*20251231*.csv")), RAW / "OA-12921" / "OA-12921_seq46_2025.csv",
           PROJECT / "research/evidence/raw/OA-12921_seq46.csv"],
}
F_OUT = PROJECT / "research/evidence/out"
F_LABEL = {"POI109": "종합운동장(2)·비시즌기준", "POI106": "월드컵경기장(6)", "POI127": "올림픽공원(5)",
           "POI105": "여의나루(5)"}
URL = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false"
CONTROL = True  # 인근 역 기준선 = 같은 밤 19~21시 승차 대조 비율 모형 (--no-control 로 끈다: 민감도)


# ------------------------------------------------------------------ 원본
def download(year: int) -> Path:
    dest = RAW / "OA-12921" / f"OA-12921_seq{SEQ[year]}_{year}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    body = urllib.parse.urlencode({"infId": "OA-12921", "seqNo": "", "seq": SEQ[year], "infSeq": "1"}).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "User-Agent": "Mozilla/5.0", "Referer": "https://data.seoul.go.kr/dataList/OA-12921/F/1/datasetView.do"})
    with urllib.request.urlopen(req, timeout=300) as r:
        dest.write_bytes(r.read())
    print("downloaded", dest.relative_to(APP), dest.stat().st_size)
    return dest


def raw_path(year: int, allow_download: bool) -> Path:
    for p in CANDIDATES[year]:
        if p.is_file() and p.stat().st_size > 1_000_000:
            return p
    if allow_download:
        return download(year)
    raise FileNotFoundError(f"OA-12921 {year} 원본 없음. --download 로 받으세요.")


def target_pairs():
    pairs = set()
    for v in L.VENUES:
        pairs.update(v["venue_stations"])
        pairs.update(v["v1_venue_stations"])
        pairs.update(v["neighbours"])
        pairs.update(v.get("line9_neighbours") or [])
        pairs.update(v.get("ext_neighbours") or [])
    for info in dest_sets().values():
        pairs.update(info["stations"])
    return pairs


# ------------------------------------------------------------------ 9호선 2·3단계 (OA-22441)
LINE9 = RAW / "OA-22441"


def line9_path(year: int) -> Path | None:
    c = sorted(LINE9.glob(f"*_{year}1231.csv"))
    return c[-1] if c and c[-1].stat().st_size > 100_000 else None


def load_line9(path: Path, year: int) -> dict:
    """OA-22441 한 해 → load_year 와 같은 모양 {label: DataFrame(b2123,b2301,b1921,a1720,bday)}."""
    df = pd.read_csv(path, encoding="cp949", thousands=",", low_memory=False)
    cols = list(df.columns)
    hcols = {int(c[:2]): c for c in cols if re.match(r"^\d{2}시-\d{2}시$", str(c))}
    if len(hcols) != 24:
        raise ValueError(f"{path.name}: 시간대 열 {len(hcols)}개")
    df = df.rename(columns={cols[1]: "date", cols[4]: "name", cols[5]: "kind"})
    want = {name for line, name in target_pairs() if line == "9호선"}
    df = df[df["name"].astype(str).str.strip().isin(want)].copy()
    df["name"] = df["name"].astype(str).str.strip()
    df["date"] = pd.to_datetime(df["date"])
    hc = list(hcols.values())
    for c in hc:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    full = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    out = {}
    for name, s in df.groupby("name"):
        b = s[s["kind"].str.contains("승차")].groupby("date")[hc].sum().reindex(full)
        a = s[s["kind"].str.contains("하차")].groupby("date")[hc].sum().reindex(full)
        miss = int(b[hcols[21]].isna().sum())
        b, a = b.fillna(b.median()), a.fillna(a.median())
        h = lambda frame, k: frame[hcols[k]]  # noqa: E731
        out[L.station_label("9호선", name)] = pd.DataFrame({
            "b2123": h(b, 21) + h(b, 22), "b2301": h(b, 23) + h(b, 0) + h(b, 1), "b1921": h(b, 19) + h(b, 20),
            "a1720": h(a, 17) + h(a, 18) + h(a, 19), "bday": sum(h(b, k) for k in range(7, 18)),
            "b1825": sum(h(b, k) for k in range(18, 24)) + h(b, 0) + h(b, 1),
            "a1521": sum(h(a, k) for k in range(15, 21)),
        }, index=full)
        if miss:
            print(f"  {year} 9호선 {name}: 빠진 날 {miss}일(중앙값으로 채움)")
    return out


def load_year(path: Path, year: int) -> dict:
    """{label: DataFrame(index=date, columns=b2123,b2301,a1720,bday)} 한 해."""
    df = pd.read_csv(path, encoding="cp949", low_memory=False)
    cols = list(df.columns)
    df = df.dropna(subset=[cols[1]])
    ren = {cols[1]: "date", cols[2]: "line", cols[4]: "name", cols[5]: "kind"}
    for i, h in enumerate(HB):
        ren[cols[6 + i]] = h
    df = df.rename(columns=ren)
    pairs = target_pairs()
    df = df[[(a, b) in pairs for a, b in zip(df["line"], df["name"])]].copy()
    df["date"] = pd.to_datetime(df["date"])
    for h in HB:
        df[h] = pd.to_numeric(df[h], errors="coerce").fillna(0)
    full = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    out = {}
    for (line, name), s in df.groupby(["line", "name"]):
        b = s[s["kind"] == "승차"].groupby("date")[HB].sum().reindex(full)
        a = s[s["kind"] == "하차"].groupby("date")[HB].sum().reindex(full)
        miss = int(b["21"].isna().sum())
        b, a = b.fillna(b.median()), a.fillna(a.median())
        out[L.station_label(line, name)] = pd.DataFrame({
            "b2123": b["21"] + b["22"], "b2301": b["23"] + b["24+"], "b1921": b["19"] + b["20"],
            "a1720": a["17"] + a["18"] + a["19"], "bday": b[[f"{h:02d}" for h in range(7, 18)]].sum(axis=1),
            "b1825": b[[f"{h:02d}" for h in range(18, 24)]].sum(axis=1) + b["24+"],
            "a1521": a[[f"{h:02d}" for h in range(15, 21)]].sum(axis=1),
        }, index=full)
        if miss:
            print(f"  {year} {line} {name}: 빠진 날 {miss}일(중앙값으로 채움)")
    return out


# ------------------------------------------------------------------ 9호선 보정 (OA-12252)
def coverage_factors() -> dict:
    """누락 노선(9호선·신림선) 보정 계수. ELI_adj = ELI × (1 + r_nb) / (1 + r_venue).

    r_venue: 행사장 역의 누락 노선 '초과' 승차 비율 ≈ 월별 21~23시 승차에서 (누락 노선) ~ (관측 노선)의
             Theil–Sen 기울기(행사 많은 달에 같이 느는 몫). 0 ~ 단순 비율 사이로 자른다.
    r_nb: 인근 누락 역(샛강)의 23~01시 승차 ÷ 관측 인근 역 23~01시 승차(같은 비율로 체류한다고 가정).
    """
    from scipy.stats import theilslopes
    p = RAW / "OA-12252" / "sheet.csv"
    if not p.is_file():
        return {}
    b = p.read_bytes()
    try:
        t = b.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = b.decode("cp949", errors="replace")
    df = pd.read_csv(io.StringIO(t))
    c = list(df.columns)
    df = df[(df[c[0]] >= 202401) & (df[c[0]] <= 202512)].copy()

    def col(h):
        return next(x for x in c if x.startswith(h) and "승차" in x)

    df["b2123"] = df[col("21시")] + df[col("22시")]
    df["b2301"] = df[col("23시")] + df[col("00시")]
    df["st"] = df[c[2]].astype(str)
    df["ln"] = df[c[1]].astype(str)
    missing_lines = lambda ln: ln.startswith("9호선") or ln == "신림선"  # noqa: E731

    def monthly(st_prefixes, want_missing, field):
        sel = df[df["st"].apply(lambda s: any(s.startswith(x) for x in st_prefixes))]
        sel = sel[sel["ln"].apply(missing_lines) == want_missing]
        return sel.groupby(c[0])[field].sum()

    spec = {  # 행사장: (행사장 역 접두어, 인근 누락 역 접두어, 인근 관측 역 접두어)
        "POI109": (["종합운동장"], [], ["잠실새내", "잠실"]),
        "POI106": (["월드컵경기장"], [], ["합정", "마포구청", "망원"]),
        "POI127": (["올림픽공원", "한성백제", "몽촌토성"], [], ["방이", "오금"]),
        "POI105": (["여의나루", "여의도"], ["샛강"], ["영등포구청"]),
    }
    out = {}
    for code, (vp, nb_miss, nb_obs) in spec.items():
        obs, mis = monthly(vp, False, "b2123"), monthly(vp, True, "b2123")
        r_v, slope, plain = 0.0, None, 0.0
        if len(mis) and mis.sum() > 0:
            j = pd.concat([obs, mis], axis=1, keys=["o", "m"]).dropna()
            plain = float(j["m"].sum() / j["o"].sum())
            slope = float(theilslopes(j["m"].values, j["o"].values)[0])
            r_v = float(np.clip(slope, 0.0, plain))
        r_n = 0.0
        if nb_miss:
            mo, oo = monthly(nb_miss, True, "b2301").sum(), monthly(nb_obs, False, "b2301").sum()
            r_n = float(mo / oo) if oo else 0.0
        factor = (1 + r_n) / (1 + r_v)
        out[code] = {"factor": round(factor, 4), "r_venue_marginal": round(r_v, 4),
                     "r_venue_slope_raw": None if slope is None else round(slope, 4),
                     "r_venue_plain_share_ratio": round(plain, 4), "r_neighbour": round(r_n, 4),
                     "method": ("OA-12252 2024~2025 월별: 행사장 누락 노선 초과 비율 = 월별 21~23시 승차 Theil–Sen 기울기"
                                "(누락~관측, 0~단순비율로 자름), 인근 누락 역은 23~01시 승차 비율만큼 같이 남는다고 가정")}
    return out


# ------------------------------------------------------------------ 분석
def run_venue(v: dict, vi: int, years: dict, vlabs: list[str], nlabs: list[str], B: int, full: bool) -> dict:
    """한 행사장 × 역 집합의 연도별 venue_night_analysis. full=True 면 도착·민감도·밤 기록용 값도 만든다."""
    prim = L.station_label(*v["primary"])
    per_year = {}
    for y, st in years.items():
        dates = [d.date() for d in st[prim].index]
        t0 = time.time()
        res = L.venue_night_analysis(
            dates, {lab: st[lab]["b2123"].values for lab in vlabs},
            {lab: st[lab]["b2301"].values for lab in nlabs}, prim,
            nb_control={lab: st[lab]["b1921"].values for lab in nlabs} if CONTROL else None,
            season_exclude=v["season_exclude"], B=B, seed=1000 * vi + y)
        if full:
            # 도착 검증: 17~20시 하차 배수(행사 밤 vs 기준선)
            a = L.fit_baseline(st[prim]["a1720"].values, dates, base_ref=~res["flag"])
            res["arrival_mult"] = ((st[prim]["a1720"].values + 1) / (a["baseline"] + 1))[res["idx"]]
            lv = L.fit_baseline(st[prim]["b2301"].values, dates, base_ref=~res["flag"])
            res["late_venue_excess"] = (st[prim]["b2301"].values - lv["baseline"])[res["idx"]]
            nc = L.venue_night_analysis(  # 민감도: 대조 창 없이 요일×월만
                dates, {lab: st[lab]["b2123"].values for lab in vlabs},
                {lab: st[lab]["b2301"].values for lab in nlabs}, prim, season_exclude=v["season_exclude"], B=0)
            res["sens_nocontrol"] = (float(nc["nb_excess"].sum()), float(nc["venue_excess"].sum()),
                                     float(np.mean(nc["placebo_nb_excess"])) if len(nc["placebo_nb_excess"]) else None)
            res["board"] = {lab: st[lab]["b2123"].values[res["idx"]] for lab in vlabs}
            res["board_late"] = {lab: st[lab]["b2301"].values[res["idx"]] for lab in nlabs}
        per_year[y] = res
        if full:
            print(f"  {v['name']} {y}: 행사 밤 {len(res['idx'])}일, ELI(점) "
                  f"{L.ratio(res['nb_excess'], res['venue_excess'])}, {time.time() - t0:.1f}s")
    return per_year


def analyse(B: int, allow_download: bool):
    years = {}
    for y in YEARS:
        p = raw_path(y, allow_download)
        print(f"load {y}: {p.relative_to(PROJECT)}")
        years[y] = load_year(p, y)
        p9 = line9_path(y)
        if p9 is None:
            raise FileNotFoundError(f"OA-22441 {y} 원본 없음: python -P app/pipeline/download.py get OA-22441 "
                                    f"'승하차인원_{y}1231'")
        print(f"load {y} 9호선: {p9.relative_to(PROJECT)}")
        years[y].update(load_line9(p9, y))

    # 1) 역·밤 감지 (모든 대상 역, 21~23시 승차)
    station_det = {}
    station_summary = []
    season_of = {}
    for v in L.VENUES:
        for s in v["venue_stations"]:
            season_of[L.station_label(*s)] = v["season_exclude"] if s == v["primary"] else None
    for y, st in years.items():
        for lab, df in st.items():
            dates = [d.date() for d in df.index]
            det = L.detect(df["b2123"].values, dates, season_exclude=season_of.get(lab))
            station_det[(lab, y)] = det
            station_summary.append({
                "station": lab, "year": y, "nights_flagged": int(det["flag"].sum()),
                "nights_z3": int((det["z"] >= 3).sum()),
                "median_lift_flagged": round(float(np.median(det["lift"][det["flag"]])), 2) if det["flag"].any() else None,
                "mixture": det["mixture"], "season_excluded_from_baseline": bool(season_of.get(lab))})

    # 2) 행사장 분석 (+ 부트스트랩): v2(헤드라인) · v1(9호선 없는 역 집합, 비교) · 민감도(9호선 인근 역 추가, B=0)
    venues_out, v1_out, sens_out = {}, {}, {}
    for vi, v in enumerate(L.VENUES):
        code = v["code"]
        lab = lambda xs: [L.station_label(*s) for s in xs]  # noqa: E731
        v2v, v2n = L.station_sets(v, 2)
        venues_out[code] = run_venue(v, vi, years, lab(v2v), lab(v2n), B, full=True)
        v1v, v1n = L.station_sets(v, 1)
        if v1v == v2v and v1n == v2n:
            v1_out[code] = venues_out[code]
        else:
            t0 = time.time()
            v1_out[code] = run_venue(v, vi, years, lab(v1v), lab(v1n), B, full=False)
            print(f"  {v['name']} v1 역 집합 재계산 {time.time() - t0:.1f}s")
        if v.get("line9_neighbours"):
            sv, sn = L.station_sets(v, 2, line9_neighbours=True)
            sens_out[code] = run_venue(v, vi, years, lab(sv), lab(sn), 0, full=False)
        if v.get("ext_neighbours"):        # eli_ext: 같은 방법(기준선 재적합 부트스트랩·무행사 보정), 인근 역만 추가
            t0 = time.time()
            ev, en = L.station_sets(v, 2, ext=True)
            sens_out[code + ":ext"] = run_venue(v, vi, years, lab(ev), lab(en), B, full=False)
            print(f"  {v['name']} eli_ext 역 집합 {time.time() - t0:.1f}s")
        dinfo = dest_sets().get(code)
        if dinfo:                          # eli_dest: 인근 역 = 엔진 확산 골목이 귀가 승차를 안내하는 역(derive_dest_stations.py)
            t0 = time.time()
            sens_out[code + ":dest"] = run_venue(v, vi, years, lab(v2v), lab(dinfo["stations"]), B, full=False)
            print(f"  {v['name']} eli_dest 역 집합 {lab(dinfo['stations'])} {time.time() - t0:.1f}s")
    return years, station_det, station_summary, venues_out, v1_out, sens_out


def _stack(per_year: dict):
    dates, nb, ve, rv, rn = [], [], [], [], []
    for y in YEARS:
        r = per_year[y]
        dates += [r["dates"][i] for i in r["idx"]]
        nb.append(r["nb_excess"])
        ve.append(r["venue_excess"])
        if "rep_venue" in r:
            rv.append(r["rep_venue"])
            rn.append(r["rep_nb"])
    nb, ve = np.concatenate(nb), np.concatenate(ve)
    if rv:
        return dates, nb, ve, np.concatenate(rv, axis=1), np.concatenate(rn, axis=1)
    return dates, nb, ve, None, None


def night_weights(per_year: dict, B: int, seed: int) -> np.ndarray:
    """행사 밤 Poisson(1) 가중(B × 밤). v1·v2·민감도가 같은 가중을 써서 차이의 구간이 짝지어진다."""
    n = sum(len(per_year[y]["idx"]) for y in YEARS)
    return np.random.default_rng(seed).poisson(1.0, size=(B, n)).astype(float)


def replicate_ratios(per_year: dict, W: np.ndarray, mask=None) -> np.ndarray:
    """부트스트랩 복제별 ELI (Σ가중 인근 초과 ÷ Σ가중 행사장 초과). 기준선 복제가 없으면 점추정 초과만 재표집."""
    _d, nb, ve, rv, rn = _stack(per_year)
    m = np.ones(len(nb), bool) if mask is None else mask
    RV = rv if rv is not None else np.broadcast_to(ve, W.shape)
    RN = rn if rn is not None else np.broadcast_to(nb, W.shape)
    den = (W[:, m] * RV[:, m]).sum(axis=1)
    num = (W[:, m] * RN[:, m]).sum(axis=1)
    ok = np.abs(den) > 1e-9
    return np.where(ok, num / np.where(ok, den, 1.0), np.nan)


def eli_rows(v: dict, per_year: dict, B: int, seed: int, vlabs=None, nlabs=None, W=None,
             with_nights: bool = True) -> tuple[list[dict], list[dict]]:
    """행사장 하나의 기간별 ELI 행 + 밤 기록. vlabs/nlabs 기본 = v2 역 집합."""
    dates, nb, ve, rv, rn = _stack(per_year)
    if W is None:
        W = night_weights(per_year, rv.shape[0] if rv is not None else B, seed)
    yr = np.array([d.year for d in dates])
    mo = np.array([d.month for d in dates])
    wd = np.array([d.weekday() for d in dates])
    subsets = [("all", "all", np.ones(len(nb), bool))]
    subsets += [("year", str(y), yr == y) for y in YEARS]
    subsets += [("season", "season", (mo >= 4) & (mo <= 10)), ("season", "offseason", (mo < 4) | (mo > 10))]
    subsets += [("month", f"{m:02d}", mo == m) for m in range(1, 13)]
    subsets += [("weekday", L.WD_EN[k], wd == k) for k in range(7)]
    subsets += [("year_month", f"{y}-{m:02d}", (yr == y) & (mo == m)) for y in YEARS for m in range(1, 13)]
    rows = []
    v2v, v2n = L.station_sets(v, 2)
    vlabs = vlabs or [L.station_label(*s) for s in v2v]
    nlabs = nlabs or [L.station_label(*s) for s in v2n]
    by_st = {lab: np.concatenate([per_year[y]["by_station"][lab] for y in YEARS]) for lab in vlabs + nlabs}
    for ptype, key, mask in subsets:
        if not mask.any():
            continue
        res = L.pooled_eli(nb, ve, rep_nb=rn, rep_venue=rv, mask=mask, weights=W)
        row = {"period_type": ptype, "period": key, "n_nights": res["n_nights"],
               "eli": _r(res["eli"], 5), "ci": [_r(c, 5) for c in res["ci"]],
               "venue_excess": round(res["venue_excess"]), "neighbour_excess": round(res["neighbour_excess"]),
               "per_night_median": _r(res.get("per_night_median"), 5), "low_n": res["n_nights"] < 8}
        if rv is None:
            row["ci_method"] = "행사 밤만 재표집(기준선 불확실성 제외)"
        if ptype in ("all", "year"):
            den = ve[mask].sum()
            row["by_station"] = {lab: {"excess": round(float(by_st[lab][mask].sum())),
                                       "share_of_venue_excess": _r(float(by_st[lab][mask].sum() / den), 5)}
                                 for lab in nlabs} if den else {}
            row["venue_by_station"] = {lab: {"excess": round(float(by_st[lab][mask].sum())),
                                             "share": _r(float(by_st[lab][mask].sum() / den), 4)}
                                       for lab in vlabs} if den else {}
        rows.append(row)
    if not with_nights:
        return rows, []
    prim = L.station_label(*v["primary"])
    nights = []
    for y in YEARS:
        r = per_year[y]
        det = r["det"]
        for j, i in enumerate(r["idx"]):
            d = r["dates"][i]
            night = {
                "date": d.isoformat(), "weekday": L.WD_KO[d.weekday()], "holiday": L.is_holiday(d),
                "z": _r(det["z"][i], 2), "p_event": _r(det["p"][i], 3),
                "board_21_23": int(r["board"][prim][j]),
                "baseline_21_23": int(round(det["baseline"][i])), "lift": _r(det["lift"][i], 2),
                "venue_excess": int(round(r["venue_excess"][j])), "neighbour_excess": int(round(r["nb_excess"][j])),
                "neighbour_excess_raw": int(round(r["nb_excess_raw"][j])), "neighbour_null": _r(r["nb_null"][j], 1),
                "eli_night": _r(r["nb_excess"][j] / r["venue_excess"][j], 4) if abs(r["venue_excess"][j]) > 1 else None,
                "venue_late_excess_23_01": int(round(r["late_venue_excess"][j])),
                "arrival_mult_17_20": _r(r["arrival_mult"][j], 2),
                "neighbours_23_01": {lab: int(r["board_late"][lab][j]) for lab in nlabs},
            }
            if len(vlabs) > 1:
                night["venue_board_21_23"] = {lab: int(r["board"][lab][j]) for lab in vlabs}
                night["venue_excess_by_station"] = {lab: int(round(r["by_station"][lab][j])) for lab in vlabs}
            nights.append(night)
    return rows, nights


def _r(x, n):
    if x is None:
        return None
    try:
        if not np.isfinite(x):
            return None
    except TypeError:
        return None
    return round(float(x), n)


def placebo(per_year: dict, B: int = 1000, seed: int = 5) -> dict:
    """행사 아닌 밤의 인근 역 23~01시 '초과'(보정 전)를 행사 밤 평균 행사장 초과로 나눈 가짜 ELI.

    이 값이 ELI 에서 빠지는 무행사 기대분(이중차분)의 크기다. 보정 후 플라시보는 정의상 0.
    """
    pn = np.concatenate([per_year[y]["placebo_nb_excess"] for y in YEARS])
    ve = np.concatenate([per_year[y]["venue_excess"] for y in YEARS])
    if len(pn) < 10 or len(ve) == 0:
        return {"n_nights": int(len(pn)), "placebo_eli": None}
    rng = np.random.default_rng(seed)
    mv = ve.mean()
    vals = [rng.choice(pn, len(pn)).mean() / mv for _ in range(B)]
    return {"n_nights": int(len(pn)), "mean_neighbour_excess_per_night": round(float(pn.mean()), 1),
            "placebo_eli": round(float(pn.mean() / mv), 5),
            "ci": [round(float(np.percentile(vals, 2.5)), 5), round(float(np.percentile(vals, 97.5)), 5)]}


def f_style_check(years: dict, per_year: dict) -> dict:
    """F(03_linger_signal.py) 방식 재현: 4~9월 공휴일 제외 화~금, 경기 밤 vs 비경기 밤 중앙값 차이."""
    out = {}
    for y in (2024, 2025):
        st = years[y]
        flag = per_year[y]["flag"]
        idx = st["종합운동장(2)"].index
        ok = np.array([(d.month in range(4, 10)) and d.weekday() in (1, 2, 3, 4) and not L.is_holiday(d.date())
                       for d in idx])
        g, n = ok & flag, ok & ~flag

        def dmed(lab, col):
            v = st[lab][col].values
            return float(np.median(v[g]) - np.median(v[n]))
        ven = dmed("종합운동장(2)", "b2123")
        nb = dmed("잠실새내(2)", "b2301") + dmed("잠실(2)", "b2301") + dmed("잠실(8)", "b2301")
        out[str(y)] = {"n_game": int(g.sum()), "n_nongame": int(n.sum()),
                       "venue_excess_21_23": round(ven), "jamsilsaenae_excess_23_01": round(dmed("잠실새내(2)", "b2301")),
                       "neighbours_excess_23_01": round(nb), "eli_jamsilsaenae_only": round(dmed("잠실새내(2)", "b2301") / ven, 4),
                       "eli_all_neighbours": round(nb / ven, 4)}
    try:
        out["F_reported"] = json.loads((F_OUT / "linger_summary.json").read_text(encoding="utf-8"))
    except Exception:
        out["F_reported"] = None
    return out


def f_agreement(venues_out: dict) -> dict:
    out = {}
    for code, per_year in venues_out.items():
        for y in (2024, 2025):
            p = F_OUT / f"subway_event_days_{y}.csv"
            if not p.is_file():
                continue
            ev = pd.read_csv(p, encoding="utf-8-sig")
            fset = set(pd.to_datetime(ev.loc[ev["station"] == F_LABEL[code], "date"]).dt.date)
            r = per_year[y]
            ours = {r["dates"][i] for i in r["idx"]}
            inter = len(fset & ours)
            uni = len(fset | ours)
            out[f"{code}:{y}"] = {"ours": len(ours), "F": len(fset), "both": inter,
                                  "jaccard": round(inter / uni, 3) if uni else None}
    return out


# ------------------------------------------------------------------ 예측 모형
def build_matrix(flags: dict, codes: list[str], year: int, horizon: str):
    names = L.feature_names(codes, horizon)
    X, y, meta = [], [], []
    for code in codes:
        # annual: 이전 해 감지만(미래 누수 방지). short: 같은 해 감지도 주지만 features_for 가 d−7 이전만 본다.
        fb = {yy: s for yy, s in flags[code].items() if (yy < year if horizon == "annual" else yy <= year)}
        d = date(year, 1, 1)
        while d.year == year:
            f, _ = L.features_for(code, d, fb, codes, horizon=horizon)
            X.append([f[n] for n in names])
            y.append(int(d in flags[code].get(year, set())))
            meta.append((code, d))
            d += timedelta(days=1)
    return np.array(X, float), np.array(y, int), meta, names


def metrics(y, p, thr=0.5) -> dict:
    from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
    pred = p >= thr
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    ok = len(set(y)) > 1
    return {"n": int(len(y)), "positives": int(y.sum()), "base_rate": round(float(y.mean()), 4),
            "auc": round(float(roc_auc_score(y, p)), 4) if ok else None,
            "average_precision": round(float(average_precision_score(y, p)), 4) if ok else None,
            "precision": _r(prec, 4), "recall": _r(rec, 4), "f1": _r(f1, 4),
            "brier": round(float(brier_score_loss(y, p)), 4), "threshold": thr}


def train_forecaster(flags: dict) -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import log_loss
    from sklearn.preprocessing import StandardScaler
    codes = [v["code"] for v in L.VENUES]
    result = {"venue_codes": codes, "models": {}, "validation": {}, "selection": {}}
    for horizon in ("annual", "short"):
        Xtr, ytr, mtr, names = build_matrix(flags, codes, TRAIN_YEAR, horizon)
        Xva, yva, mva, _ = build_matrix(flags, codes, VALID_YEAR, horizon)
        quarter = np.array([(d.month - 1) // 3 for _, d in mtr])

        def logit(C):
            return LogisticRegression(C=C, max_iter=5000)

        def cv_loss(make, scale=True):
            losses = []
            for q in range(4):
                tr, te = quarter != q, quarter == q
                sc = StandardScaler().fit(Xtr[tr]) if scale else None
                m = make().fit(sc.transform(Xtr[tr]) if scale else Xtr[tr], ytr[tr])
                pp = m.predict_proba(sc.transform(Xtr[te]) if scale else Xtr[te])[:, 1]
                losses.append(log_loss(ytr[te], np.clip(pp, 1e-4, 1 - 1e-4), labels=[0, 1]))
            return float(np.mean(losses))

        cands = {}
        for C in (0.01, 0.03, 0.1, 0.3, 1.0):
            cands[f"logit_C{C}"] = (lambda C=C: logit(C), True, cv_loss(lambda C=C: logit(C)))
        try:
            import lightgbm as lgb

            def gbm():
                return lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=7, min_child_samples=20,
                                          subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                                          random_state=7, verbose=-1)
            cands["lightgbm"] = (gbm, False, cv_loss(gbm, scale=False))
        except Exception as e:  # pragma: no cover
            print("lightgbm 없음:", e)
        best_logit = min((k for k in cands if k.startswith("logit")), key=lambda k: cands[k][2])
        best = min(cands, key=lambda k: cands[k][2])
        val = {}
        preds = {}
        thr_f1 = {}
        for k in [best_logit] + (["lightgbm"] if "lightgbm" in cands else []):
            make, scale, _ = cands[k]
            # 임계값: 2024 분기 블록 OOF 예측에서 F1 최대(검증 연도는 보지 않는다)
            oof = np.zeros(len(ytr))
            for q in range(4):
                tr, te = quarter != q, quarter == q
                sc_q = StandardScaler().fit(Xtr[tr]) if scale else None
                mq = make().fit(sc_q.transform(Xtr[tr]) if scale else Xtr[tr], ytr[tr])
                oof[te] = mq.predict_proba(sc_q.transform(Xtr[te]) if scale else Xtr[te])[:, 1]
            grid = np.round(np.arange(0.1, 0.81, 0.02), 2)
            f1s = [metrics(ytr, oof, t)["f1"] or 0 for t in grid]
            thr_f1[k] = float(grid[int(np.argmax(f1s))])
            sc = StandardScaler().fit(Xtr) if scale else None
            m = make().fit(sc.transform(Xtr) if scale else Xtr, ytr)
            pv = m.predict_proba(sc.transform(Xva) if scale else Xva)[:, 1]
            preds[k] = pv
            mm = metrics(yva, pv)
            mm["at_f1_threshold"] = metrics(yva, pv, thr_f1[k])
            mm["per_venue"] = {}
            for c in codes:
                sel = np.array([cc == c for cc, _ in mva])
                mm["per_venue"][c] = metrics(yva[sel], pv[sel])
            val[k] = mm
        # 비교 기준선: 작년 같은 달·요일 감지율만 / 2024 요일×시즌 빈도
        ly_idx = names.index("ly_mw")
        val["baseline_last_year_rate"] = metrics(yva, 1 / (1 + np.exp(-Xva[:, ly_idx])))
        freq = {}
        for (c, d), t in zip(mtr, ytr):
            freq.setdefault((c, d.weekday(), 4 <= d.month <= 10), []).append(t)
        pf = np.array([np.mean(freq.get((c, d.weekday(), 4 <= d.month <= 10), [0])) for c, d in mva])
        val["baseline_weekday_season_freq_2024"] = metrics(yva, pf)
        val["baseline_weekday_season_freq_2024"]["per_venue"] = {
            c: metrics(yva[np.array([cc == c for cc, _ in mva])], pf[np.array([cc == c for cc, _ in mva])])
            for c in codes}
        result["validation"][horizon] = val
        result["selection"][horizon] = {"cv": "2024 분기 블록 4겹 교차검증 로그손실",
                                        "cv_logloss": {k: round(c[2], 4) for k, c in cands.items()},
                                        "best_overall": best, "best_logistic": best_logit,
                                        "threshold_f1_oof_2024": thr_f1}
        # 배포 모형: 로지스틱(서버에서 순수 파이썬 계산). 2024+2025로 다시 적합.
        Xall = np.vstack([Xtr, Xva])
        yall = np.concatenate([ytr, yva])
        sc = StandardScaler().fit(Xall)
        C = float(best_logit.split("C")[1])
        m = LogisticRegression(C=C, max_iter=5000).fit(sc.transform(Xall), yall)
        result["models"][horizon] = {
            "id": f"linger-logit-{horizon}-v1", "type": "logistic_regression", "C": C,
            "trained_on": [TRAIN_YEAR, VALID_YEAR], "validated": f"{TRAIN_YEAR}→{VALID_YEAR}",
            "features": names, "mean": [round(float(x), 6) for x in sc.mean_],
            "scale": [round(float(x), 6) for x in sc.scale_], "coef": [round(float(x), 6) for x in m.coef_[0]],
            "intercept": round(float(m.intercept_[0]), 6), "threshold_f1": thr_f1[best_logit]}
        if horizon == "annual" and best == "lightgbm":
            result["gbm_selected_annual"] = True
    return result


def forecast_table(flags: dict, train: dict) -> dict:
    """CV로 GBM이 선택되면 2026~2027 날짜별 확률을 미리 계산해 둔다(서버는 lightgbm 없이 조회)."""
    if not train.get("gbm_selected_annual"):
        return {}
    import lightgbm as lgb
    codes = train["venue_codes"]
    Xtr, ytr, _, names = build_matrix(flags, codes, TRAIN_YEAR, "annual")
    Xva, yva, _, _ = build_matrix(flags, codes, VALID_YEAR, "annual")
    m = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=7, min_child_samples=20, subsample=0.8,
                           subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=7, verbose=-1)
    m.fit(np.vstack([Xtr, Xva]), np.concatenate([ytr, yva]))
    out = {}
    for c in codes:
        ps = []
        d = date(2026, 1, 1)
        while d <= date(2027, 12, 31):
            f, _ = L.features_for(c, d, flags[c], codes, "annual")
            ps.append(round(float(m.predict_proba(np.array([[f[n] for n in names]]))[0, 1]), 4))
            d += timedelta(days=1)
        out[c] = {"start": "2026-01-01", "p": ps, "model_id": "linger-lgbm-annual-v1"}
    return out


# ------------------------------------------------------------------ v1 ↔ v2 비교, 실제 일정 대조
def _pct(a: np.ndarray, n: int = 5) -> list:
    a = a[np.isfinite(a)]
    if len(a) < 20:
        return [None, None]
    return [_r(float(np.percentile(a, 2.5)), n), _r(float(np.percentile(a, 97.5)), n)]


def compare_versions(v: dict, pv2: dict, pv1: dict, psens: dict | None, W: np.ndarray, rows: list, rows_v1: list,
                     cov: dict, cov_v2: dict | None) -> dict:
    """ELI v1(9호선 없음) → v2(9호선 2·3단계 포함) 변화. 같은 밤·같은 Poisson 가중이라 차이의 구간이 짝지어진다."""
    code = v["code"]
    a2 = next(r for r in rows if r["period_type"] == "all")
    a1 = next(r for r in rows_v1 if r["period_type"] == "all")
    y2 = next((r for r in rows if r["period_type"] == "year" and r["period"] == "2025"), {})
    y1 = next((r for r in rows_v1 if r["period_type"] == "year" and r["period"] == "2025"), {})
    dates = _stack(pv2)[0]
    m25 = np.array([d.year == 2025 for d in dates])
    d_all = replicate_ratios(pv2, W) - replicate_ratios(pv1, W)
    d_25 = replicate_ratios(pv2, W, m25) - replicate_ratios(pv1, W, m25)
    vb = a2.get("venue_by_station") or {}
    line9 = [lab for lab in vb if lab.endswith("(9)")]
    f1 = (cov.get(code) or {}).get("factor")
    out = {
        "venue_code": code, "venue": v["name"], "n_nights": a2["n_nights"],
        "v1": {"eli": a1["eli"], "ci": a1["ci"], "venue_excess": a1["venue_excess"],
               "neighbour_excess": a1["neighbour_excess"], "eli_2025": y1.get("eli"), "ci_2025": y1.get("ci"),
               "coverage_adjusted": _r(a1["eli"] * f1, 5) if f1 and a1["eli"] is not None else None,
               "venue_stations": [L.station_label(*s) for s in v["v1_venue_stations"]]},
        "v2": {"eli": a2["eli"], "ci": a2["ci"], "venue_excess": a2["venue_excess"],
               "neighbour_excess": a2["neighbour_excess"], "eli_2025": y2.get("eli"), "ci_2025": y2.get("ci"),
               "coverage_adjusted": _r(a2["eli"] * cov_v2["factor"], 5) if cov_v2 and a2["eli"] is not None else None,
               "venue_stations": [L.station_label(*s) for s in v["venue_stations"]]},
        "delta": {"eli": _r(a2["eli"] - a1["eli"], 5) if None not in (a1["eli"], a2["eli"]) else None,
                  "ci": _pct(d_all)},
        "delta_2025": {"eli": _r(y2["eli"] - y1["eli"], 5) if y1.get("eli") is not None and y2.get("eli") is not None
                       else None, "ci": _pct(d_25)},
        "ratio_v2_v1": _r(a2["eli"] / a1["eli"], 3) if a1["eli"] else None,
        "venue_excess_ratio_v2_v1": _r(a2["venue_excess"] / a1["venue_excess"], 3) if a1["venue_excess"] else None,
        "line9_share_of_venue_excess": _r(sum(vb[lab]["share"] for lab in line9), 4) if line9 else 0.0,
        "v1_monthly_correction_check": (
            {"v1_coverage_adjusted": _r(a1["eli"] * f1, 5), "v2_direct": a2["eli"],
             "note": "v1의 OA-12252 월별 보정(9호선 몫 추정)과 v2의 일별 직접 계산 비교"}
            if f1 is not None and f1 != 1.0 and not v["missing"] and a1["eli"] is not None else None),
    }
    if psens is not None:
        v2v, v2n = L.station_sets(v, 2, line9_neighbours=True)
        lab = [L.station_label(*s) for s in v2v]
        nlab = [L.station_label(*s) for s in v2n]
        rs, _ = eli_rows(v, psens, W.shape[0], 0, vlabs=lab, nlabs=nlab, W=W, with_nights=False)
        s_all = next(r for r in rs if r["period_type"] == "all")
        extra = [L.station_label(*s) for s in v.get("line9_neighbours") or []]
        out["line9_neighbours"] = {"stations": extra, "eli": s_all["eli"], "ci": s_all["ci"],
                                   "ci_method": s_all.get("ci_method"),
                                   "by_station": {k: s_all["by_station"][k] for k in extra if k in s_all["by_station"]},
                                   "note": "민감도: 9호선 인근 역(송리단길·석촌호수·둔촌 쪽)도 체류로 셀 때. 헤드라인 아님"}
    return out


def stadium_calendar_check(per_year: dict) -> dict:
    """잠실종합운동장 감지 밤 ↔ 서울시 체육시설 공연행사 일정(OA-15497) 대조 (2023~2025, 16시 이후 시작 공연·프로경기).

    재현율 = 일정에 있는 밤 중 감지된 비율. 정밀도 = 감지 밤 중 일정에 있는 비율(일정 자료가 빠짐없다는 보장이 없어 하한 쪽).
    """
    cal, fname = stadium_calendar()
    if cal is None:
        return {"available": False, "reason": fname}
    out, tot = {}, {"cal": 0, "det": 0, "both": 0}
    by_type: dict = {}
    for y in YEARS:
        r = per_year[y]
        det = {r["dates"][i] for i in np.where(r["flag"])[0]}
        c = {d for d in cal if d.year == y}
        both = det & c
        out[str(y)] = {"calendar_nights": len(c), "detected_nights": len(det), "both": len(both),
                       "recall": _r(len(both) / len(c), 3) if c else None,
                       "precision_lower_bound": _r(len(both) / len(det), 3) if det else None}
        tot["cal"] += len(c)
        tot["det"] += len(det)
        tot["both"] += len(both)
        for d in c:
            for t in cal[d]:
                n, k = by_type.get(t, (0, 0))
                by_type[t] = (n + 1, k + (d in det))
    summary = {"calendar_nights": tot["cal"], "detected_nights": tot["det"], "both": tot["both"],
               "recall": _r(tot["both"] / tot["cal"], 3) if tot["cal"] else None,
               "precision_lower_bound": _r(tot["both"] / tot["det"], 3) if tot["det"] else None}
    return {"available": True, "dataset": "OA-15497", "file": fname, "by_year": out, "summary": summary,
            "recall_by_type": {t: {"nights": n, "detected": k, "recall": _r(k / n, 3)} for t, (n, k) in
                               sorted(by_type.items(), key=lambda kv: -kv[1][0])},
            "rule": "16시 이후 시작(시각 문구가 없으면 포함)인 공연·이벤트와 프로경기(사회인·생활체육·훈련 제외)",
            "note": "OA-15497 은 매월 등록되는 일정이라 빠진 달·행사가 있을 수 있다 → 정밀도는 하한"}


# ------------------------------------------------------------------ eli_ext · 귀가 승차 비율 RR (E2 시범 지표)
def per_night_eli_sd(per_year: dict, min_venue_excess: float = 1000.0) -> dict:
    """밤별 ELI(인근 초과 ÷ 행사장 초과)의 밤 사이 표준편차. 행사장 초과가 작은 밤은 비율이 폭주해 뺀다."""
    _d, nb, ve, _rv, _rn = _stack(per_year)
    m = ve >= min_venue_excess
    x = nb[m] / ve[m]
    if len(x) < 3:
        return {"n": int(len(x)), "sd": None}
    return {"n": int(len(x)), "sd": _r(float(np.std(x, ddof=1)), 5),
            "sd_robust": _r(float(1.4826 * np.median(np.abs(x - np.median(x)))), 5),
            "min_venue_excess": min_venue_excess}


def ext_summary(v: dict, pv2: dict, pext: dict, W: np.ndarray, rows_v2: list, rows_ext: list) -> dict:
    a2 = next(r for r in rows_v2 if r["period_type"] == "all")
    ax = next(r for r in rows_ext if r["period_type"] == "all")
    y2 = next((r for r in rows_v2 if r["period_type"] == "year" and r["period"] == "2025"), {})
    yx = next((r for r in rows_ext if r["period_type"] == "year" and r["period"] == "2025"), {})
    dates = _stack(pv2)[0]
    m25 = np.array([d.year == 2025 for d in dates])
    d_all = replicate_ratios(pext, W) - replicate_ratios(pv2, W)
    d_25 = replicate_ratios(pext, W, m25) - replicate_ratios(pv2, W, m25)
    _vv, en = L.station_sets(v, 2, ext=True)
    added = [L.station_label(*s) for s in v["ext_neighbours"]]
    return {
        "neighbour_stations": [L.station_label(*s) for s in en], "added_stations": added,
        "eli": ax["eli"], "ci": ax["ci"], "eli_2025": yx.get("eli"), "ci_2025": yx.get("ci"),
        "v2_eli": a2["eli"], "v2_ci": a2["ci"],
        "delta_vs_v2": {"eli": _r(ax["eli"] - a2["eli"], 5) if None not in (ax["eli"], a2["eli"]) else None,
                        "ci": _pct(d_all),
                        "eli_2025": _r(yx["eli"] - y2["eli"], 5) if yx.get("eli") is not None and y2.get("eli") is not None
                        else None, "ci_2025": _pct(d_25)},
        "by_station": {k: ax["by_station"][k] for k in added if k in ax.get("by_station", {})},
        "placebo": placebo(pext),
        "per_night_sd": {"v2": per_night_eli_sd(pv2), "ext": per_night_eli_sd(pext)},
        "why": ("엔진(router)이 잠실 구매자를 보내는 확산 골목(삼성역·봉은사역·포스코사거리)은 v2 인근 역(잠실새내·잠실) 밖이라, "
                "시범이 성공해도 v2 ELI에는 안 보인다(E2_problem_effect.md §2-3). 시범 평가용 보조 지표. 헤드라인은 v2"),
        "definition": ("eli_ext = v2와 같은 방법(같은 행사 밤, 행사장 역 21~23시 초과, 인근 역 23~01시 초과의 대조 창 기준선 + "
                       "무행사 밤 평균 초과 차감, 기준선 재적합 부트스트랩) + 인근 역에 " + "·".join(added) + " 추가"),
    }


def stadium_calendar() -> tuple[dict | None, str]:
    """OA-15497 잠실 시설 일정 → {date: {"잠실야구장·프로경기", …}} (16시 이후 시작 공연·프로경기, 2023~2025)."""
    sys.path.insert(0, str(PIPE))
    try:
        import build_events as BE
    except Exception as e:  # pragma: no cover
        return None, f"build_events import 실패: {e}"
    files = sorted((RAW / "OA-15497").glob("stadiumScheduleInfo_*.json"))
    if not files:
        return None, "OA-15497 원본 없음 (python -P app/pipeline/build_events.py --fetch-only)"
    rows = json.loads(files[-1].read_text(encoding="utf-8"))
    lo, hi = date(YEARS[0], 1, 1), date(YEARS[-1], 12, 31)
    cal: dict = {}
    for r in rows:
        fac = str(r.get("CODE_TITLE_B") or "").strip()
        if fac not in BE.STADIUM_FACILITY:
            continue
        cat, title = str(r.get("CODE_TITLE_A") or ""), str(r.get("TITLE") or "")
        if cat == "공연":
            kind, typ = "concert", "공연"
        elif cat == "스포츠경기" and BE.PRO_SPORT.search(title):
            kind, typ = "baseball", "프로경기"
        elif cat in ("이벤트", "기타") and re.search(r"공연|콘서트|페스티벌|축제|팬미팅", title):
            kind, typ = "festival", "공연"
        else:
            continue
        a, b = BE._date8(r.get("SDATE")), BE._date8(r.get("EDATE"))
        if not a or not b or b < lo or a > hi:
            continue
        segs = BE.parse_schedule(r.get("USE_TIME"))
        for d in BE.nights(segs, a, b, lo, hi):
            st, _en, known, _ea = BE.night_times(segs, d, kind)
            if known and st.hour < 16:
                continue
            cal.setdefault(d, set()).add(f"{fac}·{typ}")
    return cal, files[-1].name


def return_boarding_block(v: dict, years: dict, per_year: dict, cal: dict | None) -> tuple[dict, dict]:
    """귀가 승차 비율 RR 요약(층별 밤 사이 변동·필요 밤 수) + {date: {"primary", "venue"}} (행사 밤 기록용)."""
    prim = L.station_label(*v["primary"])
    vlabs = [L.station_label(*s) for s in L.station_sets(v, 2)[0]]
    D, RP, RA, FL, Z, SP = [], [], [], [], [], []
    for y in YEARS:
        st = years[y]
        idx = st[prim].index
        rp = L.return_boarding_ratio(st[prim]["b1825"].values, st[prim]["a1521"].values)
        ra = L.return_boarding_ratio(sum(st[lab]["b1825"].values for lab in vlabs),
                                     sum(st[lab]["a1521"].values for lab in vlabs))
        r = per_year[y]
        D += [d.date() for d in idx]
        RP.append(rp)
        RA.append(ra)
        FL.append(np.asarray(r["flag"], bool))
        Z.append(np.asarray(r["det"]["z"], float))
        SP.append(np.array([L.is_special_night(d.date()) for d in idx]))
    RP, RA, FL, Z, SP = (np.concatenate(x) for x in (RP, RA, FL, Z, SP))
    wd = np.array([d.weekday() for d in D])
    mo = np.array([d.month for d in D])
    hol = np.array([L.is_holiday(d) for d in D])
    ev = FL & ~SP
    tue_fri = np.isin(wd, [1, 2, 3, 4]) & ~hol
    season = (mo >= 4) & (mo <= 9)
    strata = {
        "event_all": ev,
        "event_tue_fri_apr_sep": ev & tue_fri & season,
        "event_weekend_holiday": ev & ((wd >= 5) | hol),
        "event_offseason_nov_feb": ev & ((mo >= 11) | (mo <= 2)),
        "non_event_control": ~FL & ~SP & (Z < 2),
    }
    if cal is not None and v["code"] == "POI109":
        calset = {d for d, t in cal.items() if "잠실야구장·프로경기" in t}
        incal = np.array([d in calset for d in D])
        strata["calendar_kbo_tue_fri_apr_sep"] = incal & tue_fri & season & ~SP
        conc = {d for d, t in cal.items() if any(x.endswith("공연") for x in t)}
        strata["calendar_concert"] = np.array([d in conc for d in D]) & ~SP
    out = {"definition": f"RR = 행사장 역 {L.RR_BOARD_HOURS} ÷ 같은 역 {L.RR_ALIGHT_HOURS}, 같은 영업일",
           "stations": {"primary": prim, "venue_all": vlabs},
           "source": "OA-12921" + (" + OA-22441" if any(lab.endswith("(9)") for lab in vlabs) else ""),
           "strata": {}, "by_year_event_median": {},
           "power_note": ("nights_per_arm = 처치·대조(판매 켬/끔) 각 군에 필요한 밤 수, log RR 표준편차 σ로 "
                          "−5% 검출(양측 α 0.05, 검정력 80%). 공변량 보정 전 원 변동이라 보수적")}
    for k, m in strata.items():
        out["strata"][k] = {"primary": L.rr_stats(RP, m), "venue_all": L.rr_stats(RA, m)}
    yr = np.array([d.year for d in D])
    for y in YEARS:
        m = ev & (yr == y)
        out["by_year_event_median"][str(y)] = {
            "primary": _r(float(np.nanmedian(RP[m])), 4) if m.any() else None,
            "venue_all": _r(float(np.nanmedian(RA[m])), 4) if m.any() else None}
    c = out["strata"]["event_all"]["primary"].get("median")
    n = out["strata"]["non_event_control"]["primary"].get("median")
    out["event_vs_control_median"] = {"event": c, "control": n}
    if cal is not None and v["code"] == "POI109":
        out["calendar"] = "OA-15497 잠실 시설 공연행사 일정(16시 이후 시작)"
    night_rr = {D[i]: {"primary": _r(RP[i], 4), "venue": _r(RA[i], 4)} for i in np.where(FL)[0]}
    return out, night_rr


# ------------------------------------------------------------------ eli_dest (N차로 확산 골목이 실제로 보내는 역)
DEST_FILE = PIPE / "work" / "dest_stations.json"
DEST_EFFECTS = (0.01, 0.02, 0.03)


def dest_sets() -> dict:
    """derive_dest_stations.py 결과: {venue_code: {"stations": [(호선, 역명)], …}}. 없으면 {}."""
    if not DEST_FILE.is_file():
        return {}
    doc = json.loads(DEST_FILE.read_text(encoding="utf-8"))
    out = {}
    for code, r in (doc.get("venues") or {}).items():
        st = [tuple(x) for x in r.get("stations") or []]
        if st:
            out[code] = {**r, "stations": st, "built_at": doc.get("built_at"), "method": doc.get("method")}
    return out


def nights_per_arm(sd: float | None, effects=DEST_EFFECTS) -> dict:
    """밤별 ELI 표준편차 sd 로 +δ(비율) 검출에 필요한 군당 밤 수(양측 α 0.05, 검정력 80%)."""
    if not sd:
        return {f"+{round(e * 100)}pp": None for e in effects}
    return {f"+{round(e * 100)}pp": int(math.ceil(2 * L.Z_POWER ** 2 * sd * sd / (e * e))) for e in effects}


def dest_summary(v: dict, pv2: dict, pdest: dict, W: np.ndarray, rows_v2: list, rows_dest: list, info: dict) -> dict:
    a2 = next(r for r in rows_v2 if r["period_type"] == "all")
    ad = next(r for r in rows_dest if r["period_type"] == "all")
    yd = next((r for r in rows_dest if r["period_type"] == "year" and r["period"] == "2025"), {})
    d_all = replicate_ratios(pdest, W) - replicate_ratios(pv2, W)
    labels = [L.station_label(*s) for s in info["stations"]]
    sd = per_night_eli_sd(pdest)
    share = {r["label"]: r["share"] for r in info.get("stations_all") or []}
    return {
        "neighbour_stations": labels, "station_weights": {lab: share.get(lab) for lab in labels},
        "share_covered": info.get("share_covered"), "dropped": info.get("dropped"),
        "period": f"{YEARS[0]}-01-01..{YEARS[-1]}-12-31", "n_nights": ad["n_nights"],
        "eli": ad["eli"], "ci": ad["ci"], "eli_2025": yd.get("eli"), "ci_2025": yd.get("ci"),
        "v2_eli": a2["eli"], "v2_ci": a2["ci"],
        "delta_vs_v2": {"eli": _r(ad["eli"] - a2["eli"], 5) if None not in (ad["eli"], a2["eli"]) else None,
                        "ci": _pct(d_all)},
        "by_station": ad.get("by_station"),
        "placebo": placebo(pdest),
        "per_night_sd": sd,
        "nights_per_arm": {"sd": nights_per_arm(sd.get("sd")), "sd_robust": nights_per_arm(sd.get("sd_robust"))},
        "power_note": ("군당 밤 수 = 2·(1.96+0.84)²·σ²/δ², σ = 밤별 ELI(인근 초과 ÷ 행사장 초과)의 밤 사이 표준편차"
                       "(행사장 초과 1,000명 이상인 밤), δ = +1·2·3%p. 공변량 보정 전이라 보수적"),
        "derivation": {"method": info.get("method"), "built_at": info.get("built_at"), "events": info.get("events"),
                       "n_requests": info.get("n_requests"), "n_packages": info.get("n_packages"),
                       "home_plan_modes": info.get("home_plan_modes"), "homes": info.get("homes")},
        "why": ("시범의 목적지 지표: N차로 패키지(엔진 router, district_scope 기본)가 마지막 골목에서 귀가 승차를 안내하는 "
                "역(home_plan.station)을 빈도 가중으로 골라 인근 역으로 둔다. 시범이 성공하면 이 역들의 23~01시 초과 승차가 "
                "늘어야 한다. 헤드라인은 v2"),
        "definition": ("eli_dest = v2와 같은 방법(같은 행사 밤, 행사장 역 21~23시 초과, 인근 역 23~01시 초과의 대조 창 기준선 + "
                       "무행사 밤 평균 초과 차감, 기준선 재적합 부트스트랩), 인근 역만 " + "·".join(labels) + " 로 바꾼다"),
    }


# ------------------------------------------------------------------ 저장
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--B", type=int, default=1000, help="부트스트랩 반복 수")
    ap.add_argument("--download", action="store_true", help="빠진 OA-12921 원본을 받는다")
    ap.add_argument("--no-control", action="store_true", help="인근 역 대조 창(19~21시) 비율 모형을 끈다")
    args = ap.parse_args()
    global CONTROL
    CONTROL = not args.no_control
    t0 = time.time()
    years, station_det, station_summary, venues_out, v1_out, sens_out = analyse(args.B, args.download)
    cov = coverage_factors()          # OA-12252 월별 누락 보정(v1 정의). v2 는 아직 누락 역이 있는 행사장(여의도)에만 쓴다
    comparison = []
    cal, _cal_file = stadium_calendar()
    ext_all, rr_all, dest_all = {}, {}, {}

    venues_json, flags = {}, {}
    headline = []
    for vi, v in enumerate(L.VENUES):
        code = v["code"]
        per_year = venues_out[code]
        W = night_weights(per_year, args.B, seed=77 + vi)
        rows, nights = eli_rows(v, per_year, args.B, seed=77 + vi, W=W)
        v1v, v1n = L.station_sets(v, 1)
        lab = lambda xs: [L.station_label(*s) for s in xs]  # noqa: E731
        assert all(np.array_equal(v1_out[code][y]["idx"], per_year[y]["idx"]) for y in YEARS), "v1·v2 행사 밤이 다르다"
        rows_v1, _ = eli_rows(v, v1_out[code], args.B, seed=77 + vi, vlabs=lab(v1v), nlabs=lab(v1n), W=W,
                              with_nights=False)
        cov_v2 = cov.get(code) if v["missing"] else None
        cmp_row = compare_versions(v, per_year, v1_out[code], sens_out.get(code), W, rows, rows_v1, cov, cov_v2)
        comparison.append(cmp_row)
        rows_ext, ext_meta = None, None
        if code + ":ext" in sens_out:
            pext = sens_out[code + ":ext"]
            assert all(np.array_equal(pext[y]["idx"], per_year[y]["idx"]) for y in YEARS), "ext 행사 밤이 다르다"
            ev_, en_ = L.station_sets(v, 2, ext=True)
            rows_ext, _ = eli_rows(v, pext, args.B, seed=77 + vi, vlabs=lab(ev_), nlabs=lab(en_), W=W,
                                   with_nights=False)
            ext_meta = ext_summary(v, per_year, pext, W, rows, rows_ext)
            ext_all[code] = ext_meta
        rows_dest, dest_meta = None, None
        if code + ":dest" in sens_out:
            pdest = sens_out[code + ":dest"]
            assert all(np.array_equal(pdest[y]["idx"], per_year[y]["idx"]) for y in YEARS), "dest 행사 밤이 다르다"
            dinfo = dest_sets()[code]
            rows_dest, _ = eli_rows(v, pdest, args.B, seed=77 + vi, vlabs=lab(L.station_sets(v, 2)[0]),
                                    nlabs=lab(dinfo["stations"]), W=W, with_nights=False)
            dest_meta = dest_summary(v, per_year, pdest, W, rows, rows_dest, dinfo)
            dest_all[code] = dest_meta
        rb, night_rr = return_boarding_block(v, years, per_year, cal)
        rr_all[code] = rb
        for n_ in nights:
            n_["rr"] = night_rr.get(date.fromisoformat(n_["date"]))
        flags[code] = {y: {per_year[y]["dates"][i] for i in per_year[y]["idx"]} for y in YEARS}
        daily = {}
        for y in YEARS:
            det = per_year[y]["det"]
            daily[str(y)] = {"start": f"{y}-01-01", "p": [round(float(x), 3) for x in det["p"]],
                             "z": [round(float(x), 2) for x in det["z"]]}
        vlabs = [L.station_label(*s) for s in v["venue_stations"]]
        nlabs = [L.station_label(*s) for s in v["neighbours"]]
        arrival = np.concatenate([per_year[y]["arrival_mult"] for y in YEARS])
        snb = sum(per_year[y]["sens_nocontrol"][0] for y in YEARS)
        sve = sum(per_year[y]["sens_nocontrol"][1] for y in YEARS)
        rnb = sum(float(per_year[y]["nb_excess_raw"].sum()) for y in YEARS)
        rve = sum(float(per_year[y]["venue_excess"].sum()) for y in YEARS)
        sensitivity = {"no_control_window": {"eli": _r(snb / sve, 5) if sve else None,
                                             "placebo_mean_neighbour_excess_raw": _r(np.nanmean(
                                                 [per_year[y]["sens_nocontrol"][2] or np.nan for y in YEARS]), 1),
                                             "note": "인근 역 기준선을 같은 밤 19~21시 대조 없이 요일×월로만 만든 값(무행사 보정은 적용)"},
                       "no_null_correction": {"eli": _r(rnb / rve, 5) if rve else None,
                                              "note": "대조 창은 쓰고 무행사 밤 평균 초과를 빼지 않은 값(상한 쪽)"},
                       "special_nights_dropped": sum(per_year[y]["special_dropped"] for y in YEARS)}
        venues_json[code] = {
            "name": v["name"], "area": v["area"], "primary_station": L.station_label(*v["primary"]),
            "venue_stations": vlabs, "neighbour_stations": nlabs, "missing_stations": v["missing"],
            "missing_note": v.get("missing_note"),
            "v1_venue_stations": lab(v1v), "v1_missing_stations": v["v1_missing"],
            "baseline": ("비시즌(11~2월) 전 요일 + 시즌(3~10월) 월요일로 적합(시즌 화~일 제외)"
                         if v["season_exclude"] else "행사 감지 밤을 뺀 같은 요일×월"),
            "coverage": cov_v2, "coverage_v1": cov.get(code), "eli": rows, "eli_v1": rows_v1,
            "comparison": cmp_row, "nights": nights, "daily": daily,
            "eli_ext": rows_ext, "eli_ext_meta": ext_meta, "return_boarding": rb,
            "eli_dest": rows_dest, "eli_dest_meta": dest_meta,
            "placebo": placebo(per_year), "sensitivity": sensitivity,
            "neighbour_baseline": ("같은 밤 같은 역 19~21시 승차 × (23~01시/19~21시) 비율의 요일×월 기준선"
                                   if CONTROL else "요일×월"),
            "arrival_check": {"median_alight_17_20_mult": _r(float(np.median(arrival)), 2) if len(arrival) else None,
                              "share_nights_mult_gt_1_2": _r(float((arrival > 1.2).mean()), 3) if len(arrival) else None},
            "counts": {str(y): int(len(per_year[y]["idx"])) for y in YEARS},
        }
        allrow = next(r for r in rows if r["period_type"] == "all")
        y25 = next((r for r in rows if r["period_type"] == "year" and r["period"] == "2025"), None)
        headline.append({"venue_code": code, "venue": v["name"], "eli": allrow["eli"], "ci": allrow["ci"],
                         "n_nights": allrow["n_nights"], "eli_2025": y25 and y25["eli"], "ci_2025": y25 and y25["ci"],
                         "coverage_adjusted": round(allrow["eli"] * cov_v2["factor"], 5) if cov_v2 and allrow["eli"] is not None else None,
                         "venue_stations": vlabs,
                         "v1": {k: cmp_row["v1"][k] for k in ("eli", "ci", "coverage_adjusted")},
                         "delta_vs_v1": cmp_row["delta"]})
    print("train forecaster ...")
    train = train_forecaster(flags)
    table = forecast_table(flags, train)
    va = train["validation"]["annual"]
    sel = train["selection"]["annual"]["best_logistic"]
    vsum = {"train": TRAIN_YEAR, "valid": VALID_YEAR, "model": sel, "auc": va[sel]["auc"],
            "precision": va[sel]["precision"], "recall": va[sel]["recall"],
            "average_precision": va[sel]["average_precision"],
            "threshold_f1": va[sel]["at_f1_threshold"]["threshold"],
            "precision_at_f1": va[sel]["at_f1_threshold"]["precision"],
            "recall_at_f1": va[sel]["at_f1_threshold"]["recall"]}
    forecast = {"venue_codes": train["venue_codes"], "models": train["models"], "validation_summary": vsum}
    if table:
        forecast["table"] = table
    observed_from = date(YEARS[0], 1, 1).isoformat()
    observed_until = date(YEARS[-1], 12, 31).isoformat()

    card = {
        "id": L.MODEL_ID, "name": "체류 전환 지수(ELI) + 무일정 행사 감지·예측", "owner": "agent G",
        "purpose": "행사 인파 중 근처에 남아 2차를 하는 비율을 역 승차로 재고, 행사 밤을 일정 없이 감지·예측",
        "status": "implemented",
        "eli": {"definition": L.ELI_DEFINITION,
                "windows": {"venue": "21:00~23:00 승차(21·22시대)", "neighbours": "23:00~01:00 승차(23시대·24시 이후)"},
                "why_23_01": "21~23시 인근 역 승차는 붐비는 행사장 역을 피해 걸어간 귀가객이 섞이므로, 체류는 23시 이후 승차로 본다",
                "baseline": ("log1p 승차의 요일(공휴일=일요일)×월 Tukey median polish, 행사 감지 밤(z≥3, z≤−4 반복 제외)을 빼고 연도별 적합. "
                             "잠실종합운동장역은 3~10월 화~일(야구 시즌) 밤을 빼고 비시즌+시즌 월요일로 적합(F의 비시즌 기준선 일반화). "
                             "첫 기준 밤은 요일별 하위 10% 분위수로 골라 행사가 잦은 요일(KSPO돔 주말)에서도 행사가 기준선에 흡수되지 않게 한다"),
                "neighbour_baseline": ("인근 역 23~01시 기준선 = 같은 밤 같은 역 19~21시 승차 × 요일×월 log 비율 기준선"
                                       "(행사 밤 제외 적합). 19~21시 인근 승차는 행사 밤에도 0.99~1.05배라 그 밤의 회식철·날씨·"
                                       "요일×월 상호작용을 흡수하는 대조 창으로 쓴다" if CONTROL else "요일×월"),
                "special_nights": "12-24, 12-31 은 도시 전체 심야 인파라 ELI 밤에서 뺀다(감지 목록에는 남는다)",
                "null_correction": ("인근 역 초과에서 같은 해·같은 요일 무행사 밤(감지 안 됨, z<2)의 평균 초과를 뺀다(이중차분). "
                                    "기준선 왜도(평균>중앙값)와 인근 역 자체 행사(홍대·석촌호수 등)가 행사 밤에도 같은 비율로 "
                                    "생긴다고 보고 제거. 부트스트랩 복제마다 무행사 밤도 Poisson 재표집"),
                "sensitivity": {c: venues_json[c]["sensitivity"] for c in venues_json},
                "estimator": "Σ인근 초과 ÷ Σ행사장 초과 (ratio of sums)",
                "ci": f"95% 백분위 부트스트랩 B={args.B}: 행사 밤 Poisson(1) 가중 × 기준선 밤 요일 내 복원추출 후 기준선 재적합",
                "headline": headline,
                "placebo": {c: venues_json[c]["placebo"] for c in venues_json},
                "f_style_check_jamsil": f_style_check(years, venues_out["POI109"]),
                "coverage": {c: venues_json[c]["coverage"] for c in venues_json}, "coverage_v1": cov,
                "version": 2, "v1_vs_v2": comparison, "eli_ext": ext_all, "eli_dest": dest_all,
                "return_boarding": {c: {"definition": x["definition"], "stations": x["stations"],
                                        "event_all": x["strata"]["event_all"],
                                        "event_tue_fri_apr_sep": x["strata"]["event_tue_fri_apr_sep"],
                                        **({"calendar_kbo_tue_fri_apr_sep": x["strata"]["calendar_kbo_tue_fri_apr_sep"]}
                                           if "calendar_kbo_tue_fri_apr_sep" in x["strata"] else {}),
                                        "non_event_control": x["strata"]["non_event_control"]}
                                    for c, x in rr_all.items()},
                "v2_change": ("v1(OA-12921 1~8호선만) 대비 행사장 역에 9호선 2·3단계(OA-22441)를 더했다: 종합운동장(9), "
                              "올림픽공원(9)·한성백제(9). 행사 밤(대표 역 감지)·인근 역·기준선 방법은 같다. "
                              "delta = v2 − v1, 같은 밤 Poisson 가중으로 짝지은 부트스트랩 구간. line9_neighbours = 9호선 인근 역"
                              "(석촌·송파나루·둔촌오륜)까지 넣은 민감도(밤 재표집 구간)")},
        "detector": {"method": ("역·밤별 21~23시 승차 log1p → 요일×월 기준선 → 강건 z = 잔차/max(1.4826·MAD_요일, 0.10) → "
                                "2성분 혼합(N(0,1) 평상 + 로그정규 행사) EM 사후확률 p_event"),
                     "flag": f"p_event ≥ {L.P_FLAG}", "calendar_free": True,
                     "venue_rule": "행사장 행사 밤 = 대표 역(primary) 판정",
                     "stations": station_summary,
                     "agreement_with_F": f_agreement(venues_out),
                     "stadium_calendar_check": stadium_calendar_check(venues_out["POI109"]),
                     "arrival_check": {c: venues_json[c]["arrival_check"] for c in venues_json},
                     "counts": {c: venues_json[c]["counts"] for c in venues_json}},
        "forecaster": {"target": "행사장 대표 역 감지 행사 밤(p_event ≥ 0.5)",
                       "train": TRAIN_YEAR, "valid": VALID_YEAR,
                       "features_annual": train["models"]["annual"]["features"],
                       "features_short": train["models"]["short"]["features"],
                       "lags": "작년 특징은 364일×연차 정렬(같은 요일), 2024 학습에는 2023 감지, 2025 검증에는 2024 감지만 사용",
                       "selection": train["selection"], "validation": train["validation"],
                       "deployed": {"annual": train["models"]["annual"]["id"], "short": train["models"]["short"]["id"],
                                    "refit_on": [TRAIN_YEAR, VALID_YEAR],
                                    "gbm_table": bool(table)},
                       "holidays_assumed_years": L.HOLIDAYS_ASSUMED_YEARS},
        "data_sources": [{"id": "OA-12921", "name": "서울교통공사 역별 일별 시간대별 승하차인원", "years": YEARS,
                          "attribution": "출처: 서울교통공사, 서울 열린데이터광장"},
                         {"id": "OA-22441", "name": "서울교통공사 9호선 2·3단계 역별일별시간대별승하차인원", "years": YEARS,
                          "use": "ELI v2: 종합운동장·올림픽공원·한성백제 9호선 승차(+민감도용 석촌·송파나루·둔촌오륜)",
                          "attribution": "출처: 서울교통공사, 서울 열린데이터광장"},
                         {"id": "OA-12252", "name": "서울시 지하철 호선별 역별 시간대별 승하차 인원 정보(월별)",
                          "use": "9호선 1단계(여의도·샛강)·신림선 누락 보정 계수", "attribution": "출처: 서울 열린데이터광장"}],
        "limitations": [
            "9호선 1단계(여의도·샛강)와 신림선은 일별 시간대 자료가 없다(OA-22441은 2·3단계만): 여의도한강공원은 OA-12252 "
            "월별 보정(coverage_adjusted)만. 종합운동장·올림픽공원·한성백제 9호선은 v2에서 직접 센다",
            "9호선 2·3단계 승차는 '순승차'(게이트 기준, 환승 제외). 같은 역 다른 호선과 게이트를 나눠 쓰는 몫은 운영기관 배분을 따른다",
            "행사 밤은 승차 급증으로 추정했다. 행사명·관객 수는 없다(KOPIS 등으로 따로 확인)",
            "인근 역 23~01시 초과 승차는 체류(2차) 외에 늦은 귀가·도보 분산도 섞인다. 버스·택시·도보 귀가는 안 보인다",
            "승차 = 개찰 기준. 환승객은 빠진다",
            "2026·2027 공휴일표는 규칙으로 넣은 가정치",
            "잠실종합운동장 기준선은 '시즌 화~일 = 경기'라는 요일·월 규칙에 기댄다(개별 날짜 일정은 쓰지 않음)",
        ],
        "built_at": datetime.now(KST).isoformat(timespec="seconds"),
        "build_seconds": None,
    }
    store = {"version": 2, "built_at": card["built_at"], "p_flag": L.P_FLAG, "observed_from": observed_from,
             "observed_until": observed_until, "years": YEARS, "venues": venues_json, "forecast": forecast,
             "model_card": card}
    card["build_seconds"] = round(time.time() - t0, 1)
    DATA.mkdir(exist_ok=True)
    path = DATA / "linger.json"
    path.write_text(json.dumps(store, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {path.relative_to(APP)} ({path.stat().st_size / 1024:.1f} KB) in {card['build_seconds']}s")
    for h in headline:
        print(f"  ELI v2 {h['venue']}: {h['eli']} CI {h['ci']} n={h['n_nights']} (2025 {h['eli_2025']} {h['ci_2025']}) "
              f"cov-adj {h['coverage_adjusted']} | v1 {h['v1']} | delta {h['delta_vs_v1']}")
    for c in comparison:
        print(f"  {c['venue']}: line9 share of venue excess {c['line9_share_of_venue_excess']}, "
              f"line9 neighbours {c.get('line9_neighbours')}")
    print("  stadium calendar check:", card["detector"]["stadium_calendar_check"].get("summary"))
    for c, x in ext_all.items():
        print(f"  eli_ext {c}: {x['eli']} CI {x['ci']} (v2 {x['v2_eli']}) delta {x['delta_vs_v2']} "
              f"placebo {x['placebo'].get('placebo_eli')} per-night sd {x['per_night_sd']} by_station {x['by_station']}")
    for c, x in dest_all.items():
        print(f"  eli_dest {c} {x['neighbour_stations']}: {x['eli']} CI {x['ci']} (v2 {x['v2_eli']}) delta "
              f"{x['delta_vs_v2']} placebo {x['placebo'].get('placebo_eli')} sd {x['per_night_sd']} "
              f"nights/arm {x['nights_per_arm']}")
    for c, x in rr_all.items():
        for k, st_ in x["strata"].items():
            print(f"  RR {c} {k}: primary {st_['primary']} | venue_all {st_['venue_all']}")
    for hz in ("annual", "short"):
        for k, mm in train["validation"][hz].items():
            f1t = mm.get("at_f1_threshold") or {}
            pv = {c: x["auc"] for c, x in (mm.get("per_venue") or {}).items()}
            print(f"  [{hz}] {k}: AUC {mm['auc']} AP {mm['average_precision']} P {mm['precision']} R {mm['recall']}"
                  f" | thr {f1t.get('threshold')} P {f1t.get('precision')} R {f1t.get('recall')} | venue AUC {pv}")
        print(f"  [{hz}] selection {train['selection'][hz]}")


if __name__ == "__main__":
    main()
