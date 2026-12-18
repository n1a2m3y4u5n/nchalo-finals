"""시험(넣지 않음): 시간대 자료가 없는 노선을 하루 합계(OA-12914)로 채울 수 있나 (#360).

OA-12914(서울시 지하철 호선별 역별 승하차, 일별 하루 합계, 전 노선·2026-11 까지)로 행사 밤을 판정해, 같은 2025 년
OA-12921 21~23시 판정(venue_any 와 같은 detect)과 겹치는지 본다. 실행: 이 파일 위치에 m2025MM.csv 12개,
../oa12921/oa12921_2025.csv, mlx/(train_venue_any·event_forecast·recompute_10_6 사본)을 두고 python exp_daily_lines.py.
결과(2026-12-18): 겹침이 낮아 넣지 않음. README '시험했지만 넣지 않은 공개 데이터'.
"""
import csv, glob, io, sys, collections
import numpy as np
sys.path.insert(0, ".")


from mlx import tva
DAYS = tva.DAYS
idx = {d.isoformat(): i for i, d in enumerate(DAYS)}
# 1) 하루 합계(OA-12914)
daily = collections.defaultdict(lambda: np.full(len(DAYS), np.nan))
days_per_month = collections.Counter()
for f in sorted(glob.glob("m2025*.csv")):
    raw = open(f, "rb").read(); t = raw.decode("utf-8-sig") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("cp949")
    seen = set()
    for r in csv.reader(io.StringIO(t)):
        if not r or not r[0].isdigit(): continue
        d = f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:8]}"; seen.add(d)
        if d in idx:
            k = (tva.norm(r[2]), r[1]); a = daily[k]; a[idx[d]] = (0 if np.isnan(a[idx[d]]) else a[idx[d]]) + float(r[3])
    days_per_month[f[1:7]] = len(seen)
print("days per month", dict(days_per_month))
# 2) 21~23시(OA-12921)
hour = tva.boardings(open("../oa12921/oa12921_2025.csv", "rb").read())
lines_map = {f"{i}호선": f"{i}호선" for i in range(1, 9)}
pairs = []
for (n, l), x in hour.items():
    key = (n, l if l in lines_map else l)
    if key in daily and np.isfinite(daily[key]).sum() >= 360:
        pairs.append((n, l, x, daily[key]))
print("station-lines in both:", len(pairs), "of", len(hour))
J, R, P, ev_h, ev_d = [], [], [], 0, 0
rows = []
for n, l, xh, xd in pairs:
    fh, _, _ = tva.detect(xh); fd, _, _ = tva.detect(xd)
    a, b = fh.astype(bool), fd.astype(bool); ev_h += a.sum(); ev_d += b.sum()
    if a.sum() >= 10:
        inter = (a & b).sum(); J.append(inter / max(1, (a | b).sum())); R.append(inter / a.sum()); P.append(inter / max(1, b.sum()))
        rows.append((n, l, int(a.sum()), int(b.sum()), round(J[-1], 2), round(R[-1], 2), round(P[-1], 2)))
print(f"stations with >=10 hour-events: {len(J)}; median Jaccard {np.median(J):.2f}, recall {np.median(R):.2f}, precision {np.median(P):.2f}")
print("total events hour", int(ev_h), "daily", int(ev_d))
for name in ("종합운동장", "올림픽공원", "월드컵경기장", "여의나루", "잠실", "한강진", "광화문"):
    for r in rows:
        if r[0] == name: print(" ", r)
rows.sort(key=lambda r: -r[2]); print("top by hour-events:", rows[:8])
