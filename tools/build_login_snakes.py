#!/usr/bin/env python3
"""로그인 화면 왼쪽 잠실 지도용 도로 동선 데이터(web/assets/login-snakes.json)를 오프라인으로 생성한다.

외부 길찾기 API를 호출하지 않고 저장소의 OSM 보행 그래프(data/walknet_jamsil.json)와
실제 잠실 가게/놀거리 좌표(data/pois.json, data/activities.json)만 사용한다.

실행:
    python tools/build_login_snakes.py
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import walknet  # noqa: E402

# login-map-e.webp(1600x1800) / login-map-e-narrow.webp(920x1800)에 맞춘 Web Mercator 투영값
PROJ = {
    "wide": {"w": 1600, "h": 1800, "z": 15.4, "lat0": 37.510886, "lng0": 127.083495},
    "narrow": {"w": 920, "h": 1800, "z": 14.7, "lat0": 37.510712, "lng0": 127.083419},
}

# 기존 지도(login-map-e.webp)에 그려진 메인 동선의 주요 핀 좌표(지렁이가 핀 뒤로 지나가게 마스킹)
MAIN_PINS = [
    {"lat": 37.51412, "lng": 127.07470, "r": 40},  # 잠실종합운동장(음표)
    {"lat": 37.51073, "lng": 127.08294, "r": 34},  # 골목 2차(맥주)
    {"lat": 37.51257, "lng": 127.08515, "r": 34},  # 두 번째 정거장
    {"lat": 37.51120, "lng": 127.08661, "r": 34},  # 지하철역
    {"lat": 37.50742, "lng": 127.09227, "r": 36},  # 집
]

# 기존 지도(login-map-e.webp)에 구워진 메인 파란 선 + 회색 귀가 선의 픽셀 중심을 맞춘 좌표(마스킹용)
MAIN_MASK_LINE = [
    [37.51412, 127.07470],
    [37.51484, 127.07530],
    [37.51509, 127.07725],
    [37.51492, 127.07764],
    [37.51165, 127.07853],
    [37.51153, 127.07994],
    [37.51133, 127.08017],
    [37.51034, 127.08048],
    [37.51073, 127.08294],
    [37.51142, 127.08312],
    [37.51141, 127.08538],
    [37.51171, 127.08535],
    [37.51175, 127.08580],
    [37.51134, 127.08592],
    [37.51118, 127.08620],
    [37.51120, 127.08661],
    # 지하철 → 집 회색 곡선
    [37.51092, 127.08586],
    [37.50976, 127.08642],
    [37.50872, 127.08742],
    [37.50800, 127.08902],
    [37.50766, 127.09080],
    [37.50742, 127.09227],
]

# 가게 종류 → 기존 핀 아이콘(web/assets/icons/pin-<name>.svg)
KIND_TO_ICON = {
    "restaurant": "meat",
    "food": "meat",
    "bar": "bar",
    "pub": "bar",
    "izakaya": "izakaya",
    "cafe": "dessert",
    "dessert": "dessert",
    "bakery": "dessert",
    "karaoke": "mic",
    "boardgame": "dice",
    "escape": "key",
    "game": "joystick",
    "bowling": "bowling",
    "billiards": "bowling",
    "comic": "book",
    "photo": "camera",
    "cinema": "film",
    "walk": "walk",
    "exhibit": "frame",
    "popup": "bag",
}

# 잠실 보이는 범위(한강·탑승권 가림 영역을 피하고 골목·간선도로를 고르게 누비는 10개 경로)
ROUTE_SPECS = [
    # 1. 북쪽 잠실로·올림픽대로변 가로지르기 (서→동)
    ("north_riverside_east", [(37.5162, 127.0778), (37.5159, 127.0846), (37.5169, 127.0906), (37.5116, 127.0933)]),
    # 2. 잠실새내 먹자골목 서→동 횡단 (가게 밀집)
    ("saenae_alley_east", [(37.5114, 127.0725), (37.5101, 127.0789), (37.5096, 127.0845), (37.5116, 127.0938)]),
    # 3. 동쪽 잠실3동 → 먹자골목 북쪽 → 서쪽 (동→서)
    ("east_to_saenae_west", [(37.5138, 127.0942), (37.5116, 127.0892), (37.5104, 127.0835), (37.5095, 127.0790)]),
    # 4. 잠실종합운동장 동측 → 잠실동 단지 → 잠실3동 북동 (서→북동)
    ("complex_to_northeast", [(37.5135, 127.0778), (37.5142, 127.0824), (37.5125, 127.0865), (37.5158, 127.0912)]),
    # 5. 먹자골목 남쪽 골목길 → 백제고분로 → 아시아공원 (동→남서)
    ("alley_south_to_west", [(37.5098, 127.0862), (37.5090, 127.0818), (37.5096, 127.0785), (37.5062, 127.0736)]),
    # 6. 동쪽 잠실로 남하 (북동→남동, 탑승권 오른쪽 가게 밀집 통과)
    ("east_avenue_south", [(37.5165, 127.0908), (37.5118, 127.0928), (37.5082, 127.0936), (37.5038, 127.0946)]),
    # 7. 남동쪽 삼전동 → 잠실본동 → 잠실새내역 북상 (남동→북)
    ("samjeon_to_north", [(37.5032, 127.0944), (37.5074, 127.0932), (37.5114, 127.0870), (37.5160, 127.0852)]),
    # 8. 아시아공원 → 백제고분로 → 먹자골목 중심 → 동쪽 (남서→동)
    ("asia_park_to_east", [(37.5075, 127.0754), (37.5112, 127.0780), (37.5108, 127.0836), (37.5114, 127.0924)]),
    # 9. 북동쪽 잠실3동 → 중앙 가로길 → 서쪽 (북동→서)
    ("northeast_to_west", [(37.5156, 127.0935), (37.5148, 127.0890), (37.5156, 127.0846), (37.5140, 127.0782)]),
    # 10. 먹자골목 세로축 관통 (남→북→동)
    ("saenae_vertical_sweep", [(37.5084, 127.0816), (37.5115, 127.0820), (37.5116, 127.0864), (37.5118, 127.0936)]),
]


def latlng_to_merc(lat: float, lng: float) -> tuple[float, float]:
    x = (lng + 180.0) / 360.0
    s = math.sin(math.radians(lat))
    y = 0.5 - math.log((1.0 + s) / (1.0 - s)) / (4.0 * math.pi)
    return x, y


def ll_to_wide_px(lat: float, lng: float) -> tuple[float, float]:
    p = PROJ["wide"]
    mx0, my0 = latlng_to_merc(p["lat0"], p["lng0"])
    mx, my = latlng_to_merc(lat, lng)
    scale = 512.0 * (2.0 ** p["z"])
    return (mx - mx0) * scale + p["w"] * 0.5, (my - my0) * scale + p["h"] * 0.5


def point_seg_dist_px(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def prune_spurs(pts: list[list[float]]) -> list[list[float]]:
    """경유지 스냅 때문에 생기는 짧은 막다른 왕복(U턴 스퍼)을 제거한다."""
    out = list(pts)
    changed = True
    while changed and len(out) >= 4:
        changed = False
        px = [ll_to_wide_px(lat, lng) for lat, lng in out]
        for i in range(1, len(out) - 1):
            ax, ay = px[i][0] - px[i - 1][0], px[i][1] - px[i - 1][1]
            bx, by = px[i + 1][0] - px[i][0], px[i + 1][1] - px[i][1]
            la, lb = math.hypot(ax, ay), math.hypot(bx, by)
            if la < 1e-3 or lb < 1e-3:
                out.pop(i)
                changed = True
                break
            cos_a = (ax * bx + ay * by) / (la * lb)
            # 거의 180도 꺾여 되돌아가는 짧은 왕복 가지 제거
            if cos_a < -0.88 and min(la, lb) < 75.0:
                out.pop(i)
                changed = True
                break
    return out


def simplify_rdp(pts: list[list[float]], eps_px: float = 2.0) -> list[list[float]]:
    """와이드 픽셀 좌표 기준 Douglas-Peucker 단순화."""
    if len(pts) <= 2:
        return pts
    px = [ll_to_wide_px(lat, lng) for lat, lng in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi - lo <= 1:
            continue
        best_i, best_d = -1, -1.0
        a, b = px[lo], px[hi]
        for i in range(lo + 1, hi):
            d = point_seg_dist_px(px[i], a, b)
            if d > best_d:
                best_d, best_i = d, i
        if best_d > eps_px and best_i > 0:
            keep[best_i] = True
            stack.append((lo, best_i))
            stack.append((best_i, hi))
    return [[round(pts[i][0], 5), round(pts[i][1], 5)] for i, k in enumerate(keep) if k]


def chain_walknet(waypoints: list[tuple[float, float]]) -> list[list[float]]:
    full: list[list[float]] = []
    for a, b in zip(waypoints[:-1], waypoints[1:]):
        res = walknet.shortest_path("jamsil", {"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]}, mode="walk")
        seg = res.get("line") or []
        if len(seg) < 2:
            continue
        if full and math.hypot(full[-1][0] - seg[0][0], full[-1][1] - seg[0][1]) < 1e-5:
            seg = seg[1:]
        full.extend([[float(p[0]), float(p[1])] for p in seg])
    return simplify_rdp(prune_spurs(full), eps_px=2.2)


def load_visible_stops() -> list[dict]:
    """실제 잠실 가게(pois.json)와 놀거리(activities.json)에서 보이는 영역의 지점을 모은다."""
    out: list[dict] = []
    pois_raw = json.loads((ROOT / "data" / "pois.json").read_text(encoding="utf-8"))
    pois = pois_raw if isinstance(pois_raw, list) else pois_raw.get("pois", [])
    acts_raw = json.loads((ROOT / "data" / "activities.json").read_text(encoding="utf-8"))
    acts = acts_raw.get("places", []) if isinstance(acts_raw, dict) else acts_raw

    main_px = [ll_to_wide_px(mp["lat"], mp["lng"]) for mp in MAIN_PINS]
    for src, prio in ((acts, 0), (pois, 1)):
        for item in src:
            lat, lng = item.get("lat"), item.get("lng")
            kind = item.get("kind") or item.get("poi_kind")
            icon = KIND_TO_ICON.get(kind)
            if not (isinstance(lat, (int, float)) and isinstance(lng, (int, float)) and icon):
                continue
            px, py = ll_to_wide_px(lat, lng)
            # 지도 여백 안 & 한강 아래 & 탑승권 카드 영역 제외
            if not (90 <= px <= 1520 and 410 <= py <= 1620):
                continue
            if 240 <= px <= 1350 and 1070 <= py <= 1690:
                continue
            # 기존 메인 핀 바로 위는 피한다
            if any(math.hypot(px - mx, py - my) < 68 for mx, my in main_px):
                continue
            out.append({"lat": round(float(lat), 5), "lng": round(float(lng), 5), "icon": icon, "px": px, "py": py, "prio": prio})
    return out


def pick_stops_for_route(pts: list[list[float]], catalog: list[dict], used_icons: dict[str, int]) -> list[dict]:
    """경로에 가까운 실제 가게 1~3곳을 골라 경로 위 진행 비율(t)과 함께 반환한다."""
    pxs = [ll_to_wide_px(lat, lng) for lat, lng in pts]
    cum = [0.0]
    for a, b in zip(pxs[:-1], pxs[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = cum[-1]
    if total < 100:
        return []

    cands: list[tuple[float, float, dict]] = []
    for item in catalog:
        p = (item["px"], item["py"])
        best_d, best_s = 1e9, 0.0
        for i in range(len(pxs) - 1):
            a, b = pxs[i], pxs[i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            seg2 = dx * dx + dy * dy
            if seg2 <= 1e-6:
                continue
            u = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg2))
            qx, qy = a[0] + u * dx, a[1] + u * dy
            d = math.hypot(p[0] - qx, p[1] - qy)
            if d < best_d:
                best_d = d
                best_s = cum[i] + u * math.sqrt(seg2)
        t = best_s / total
        if best_d <= 56.0 and 0.12 <= t <= 0.88:
            score = best_d + item["prio"] * 10.0 + used_icons.get(item["icon"], 0) * 20.0
            cands.append((score, t, item))

    cands.sort(key=lambda x: x[0])
    chosen: list[dict] = []
    for _, t, item in cands:
        if any(abs(t - c["t"]) < 0.22 for c in chosen):
            continue
        if any(c["icon"] == item["icon"] for c in chosen):
            continue
        if any(math.hypot(item["px"] - ll_to_wide_px(c["lat"], c["lng"])[0], item["py"] - ll_to_wide_px(c["lat"], c["lng"])[1]) < 140 for c in chosen):
            continue
        chosen.append({"t": round(t, 4), "lat": item["lat"], "lng": item["lng"], "icon": item["icon"]})
        used_icons[item["icon"]] = used_icons.get(item["icon"], 0) + 1
        if len(chosen) >= 3:
            break
    chosen.sort(key=lambda c: c["t"])
    return chosen


def main() -> None:
    if not walknet.available("jamsil"):
        raise SystemExit("data/walknet_jamsil.json 이 필요합니다.")

    catalog = load_visible_stops()
    used_icons: dict[str, int] = {}
    routes: list[dict] = []

    for rid, wps in ROUTE_SPECS:
        pts = chain_walknet(wps)
        if len(pts) < 4:
            continue
        stops = pick_stops_for_route(pts, catalog, used_icons)
        routes.append({"id": rid, "pts": pts, "stops": stops})

    payload = {
        "version": 1,
        "source": "data/walknet_jamsil.json + data/pois.json + data/activities.json (© OpenStreetMap contributors)",
        "proj": PROJ,
        "main": {"pts": MAIN_MASK_LINE, "pins": MAIN_PINS},
        "routes": routes,
    }

    out_path = ROOT / "web" / "assets" / "login-snakes.json"
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    out_path.write_text(text + "\n", encoding="utf-8")
    size_kb = len(text.encode("utf-8")) / 1024.0
    print(f"wrote {out_path} ({len(routes)} routes, {sum(len(r['stops']) for r in routes)} stops, {size_kb:.1f} KB)")
    for r in routes:
        print(f"  {r['id']:24s} pts={len(r['pts']):3d} stops={[s['icon'] for s in r['stops']]}")


if __name__ == "__main__":
    main()
