"""야간 쓰레기 위험 지도 (concept §5).

trash_hotspots: 100m 격자 위험 = 야간 활동(21~24시 유동·야간 업종 점포 밀도·주점 비중) × 가장 가까운 휴지통 거리 계수.
주최사 콘솔 '실시간 현황'의 야간 쓰레기 위험 지점(GET /api/trash-hotspots)에 쓴다.
"""
from __future__ import annotations

import math

from . import data, geo


def trash_hotspots(area: str, limit: int = 150) -> list[dict]:
    """[{"lat","lng","risk" 0~1,"why":[str]}] — 100m 격자, 위험 높은 순."""
    from . import alley_score
    b = data.area(area)["bbox"]
    lat_step = 0.1 / 111.32
    lng_step = 0.1 / (111.32 * math.cos(math.radians((b[0] + b[1]) / 2)))

    def cell(lat, lng):
        return int((lat - b[0]) / lat_step), int((lng - b[2]) / lng_step)

    pois = data.pois(area)
    cnt: dict = {}
    bars: dict = {}
    for p in pois:
        c = cell(float(p["lat"]), float(p["lng"]))
        cnt[c] = cnt.get(c, 0) + 1
        if p.get("kind") == "bar":
            bars[c] = bars.get(c, 0) + 1
    alleys = alley_score.scored_alleys(area)
    act: dict = {}
    src: dict = {}
    for a in alleys:
        ff = float(a.get("footfall_21_24") or 0.0)
        if ff <= 0:
            continue
        c0 = cell(float(a["lat"]), float(a["lng"]))
        for di in range(-2, 3):
            for dj in range(-2, 3):
                w = math.exp(-(di * di + dj * dj) / 3.0)
                c = (c0[0] + di, c0[1] + dj)
                act[c] = act.get(c, 0.0) + ff * w
                if w > 0.5:
                    src.setdefault(c, a)
    max_act = max(act.values()) if act else 1.0
    max_cnt = max(cnt.values()) if cnt else 1
    bins = [(float(x["lat"]), float(x["lng"])) for x in data.safety(area)["bins"]]
    out = []
    for c in set(cnt) | set(act):
        n = cnt.get(c, 0)
        if n == 0 and act.get(c, 0) < 0.2 * max_act:
            continue
        lat = b[0] + (c[0] + 0.5) * lat_step
        lng = b[2] + (c[1] + 0.5) * lng_step
        if not geo.in_bbox(lat, lng, b):
            continue
        a_n = (act.get(c, 0.0) / max_act) ** 0.5
        d_n = (n / max_cnt) ** 0.5
        bar_share = (bars.get(c, 0) / n) if n else 0.0
        activity = 0.45 * a_n + 0.40 * d_n + 0.15 * bar_share
        d_bin = min((geo.dist_km((lat, lng), q) for q in bins), default=1.0) * 1000
        far = geo.clamp(d_bin / 300.0)
        risk = round(geo.clamp(activity * (0.4 + 0.6 * far)), 3)
        if risk < 0.15:
            continue
        why = []
        if c in src:
            a = src[c]
            nfs = a.get("night_footfall_share")
            why.append(f"야간 유동인구 많음 ({a.get('name')} 21~24시 비중 {float(nfs or 0)*100:.0f}%)")
        if n:
            why.append(f"100m 안 음식·주점·카페 {n}곳" + (f", 주점 비중 {bar_share*100:.0f}%" if bars.get(c) else ""))
        why.append(f"가장 가까운 가로휴지통 {d_bin:.0f}m" + (" (멀다)" if d_bin > 200 else ""))
        out.append({"lat": round(lat, 6), "lng": round(lng, 6), "risk": risk, "why": why,
                    "bin_m": int(d_bin), "stores": n})
    out.sort(key=lambda x: (-x["risk"], x["lat"], x["lng"]))
    return out[:limit]
