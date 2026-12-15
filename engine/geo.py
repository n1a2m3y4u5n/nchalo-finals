"""좌표·시간·이동 시간 공통 도우미 (순수 파이썬)."""
from __future__ import annotations

import math
import zlib
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
EARTH_KM = 6371.0088

# 도로망 없이 직선거리에 곱하는 우회 계수와 이동 속도 (SPEC/과제 정의)
ROUTE_FACTOR = 1.3          # 보행·자전거·택시 공통 (haversine × 1.3)
WALK_KMH = 4.5
BIKE_KMH = 12.0
BIKE_DOCK_MIN = 4.0         # 대여·반납 시간
RUN_MIN_PER_KM = 6.5        # 6:30/km
TAXI_KMH_NIGHT = 34.0       # 심야 평균 주행 속도(가정)
TAXI_PICKUP_MIN = 2.0


def haversine_km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp = p2 - p1
    dl = math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def dist_km(a, b) -> float:
    """a, b: dict(lat,lng) 또는 [lat, lng]."""
    a_lat, a_lng = latlng(a)
    b_lat, b_lng = latlng(b)
    return haversine_km(a_lat, a_lng, b_lat, b_lng)


def latlng(p) -> tuple[float, float]:
    if isinstance(p, dict):
        return float(p["lat"]), float(p["lng"])
    return float(p[0]), float(p[1])


def bearing_deg(a, b) -> float:
    a_lat, a_lng = latlng(a)
    b_lat, b_lng = latlng(b)
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lng - a_lng)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def ang_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180 else d


def circular_mean(degs: list[float]) -> float:
    if not degs:
        return 0.0
    s = sum(math.sin(math.radians(d)) for d in degs)
    c = sum(math.cos(math.radians(d)) for d in degs)
    return (math.degrees(math.atan2(s, c)) + 360.0) % 360.0


def offset(lat: float, lng: float, north_km: float, east_km: float) -> tuple[float, float]:
    dlat = north_km / 111.32
    dlng = east_km / (111.32 * math.cos(math.radians(lat)))
    return lat + dlat, lng + dlng


def destination(lat: float, lng: float, bearing: float, km: float) -> tuple[float, float]:
    b = math.radians(bearing)
    return offset(lat, lng, km * math.cos(b), km * math.sin(b))


def point_seg_km(p, a, b) -> float:
    """점 p에서 선분 ab까지 거리(km). 작은 범위라 평면 근사."""
    p_lat, p_lng = latlng(p)
    a_lat, a_lng = latlng(a)
    b_lat, b_lng = latlng(b)
    k = math.cos(math.radians(p_lat))
    ax, ay = (a_lng - p_lng) * k * 111.32, (a_lat - p_lat) * 111.32
    bx, by = (b_lng - p_lng) * k * 111.32, (b_lat - p_lat) * 111.32
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(cx, cy)


def point_line_km(p, line: list) -> float:
    if not line:
        return float("inf")
    if len(line) == 1:
        return dist_km(p, line[0])
    return min(point_seg_km(p, line[i], line[i + 1]) for i in range(len(line) - 1))


def line_length_km(line: list) -> float:
    return sum(dist_km(line[i], line[i + 1]) for i in range(len(line) - 1))


def centroid(poly: list) -> tuple[float, float]:
    if not poly:
        return 0.0, 0.0
    return sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)


def in_bbox(lat: float, lng: float, bbox) -> bool:
    return bbox[0] <= lat <= bbox[1] and bbox[2] <= lng <= bbox[3]


def point_in_poly(lat: float, lng: float, poly: list) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        yi, xi = poly[i][0], poly[i][1]
        yj, xj = poly[j][0], poly[j][1]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            if lng < x_cross:
                inside = not inside
        j = i
    return inside


# ---- 이동 시간 -------------------------------------------------------------

def walk_km(a, b) -> float:
    return dist_km(a, b) * ROUTE_FACTOR


def walk_minutes(a, b) -> float:
    return walk_km(a, b) / WALK_KMH * 60.0


def bike_minutes(a, b) -> float:
    return walk_km(a, b) / BIKE_KMH * 60.0 + BIKE_DOCK_MIN


def run_minutes(km: float) -> float:
    return km * RUN_MIN_PER_KM


def taxi_km(a, b) -> float:
    return dist_km(a, b) * ROUTE_FACTOR


def taxi_minutes(road_km: float) -> float:
    return road_km / TAXI_KMH_NIGHT * 60.0 + TAXI_PICKUP_MIN


# ---- 시간 ------------------------------------------------------------------

def parse_iso(s) -> datetime:
    if isinstance(s, datetime):
        dt = s
    else:
        s = str(s).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).replace(microsecond=0).isoformat()


def now_kst() -> datetime:
    return datetime.now(KST)


def add_min(dt: datetime, minutes: float) -> datetime:
    return dt + timedelta(minutes=minutes)


def hhmm(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%H:%M")


def minutes_between(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60.0


def floor_to(dt: datetime, step_min: int) -> datetime:
    m = (dt.hour * 60 + dt.minute) // step_min * step_min
    return dt.replace(hour=m // 60, minute=m % 60, second=0, microsecond=0)


def is_weekend(dt: datetime) -> bool:
    return dt.weekday() >= 5


def clock_on_night(base: datetime, hhmm_str: str) -> datetime:
    """'00:30' 같은 막차 시각을 base 이후의 가장 가까운 실제 시각으로 바꾼다(밤 기준).

    base 가 저녁(>=12시)이고 시각이 새벽(<12시)이면 다음 날로 본다.
    """
    h, m = (int(x) for x in str(hhmm_str).split(":")[:2])
    day = base.replace(hour=0, minute=0, second=0, microsecond=0)
    if h >= 24:
        h -= 24
        day += timedelta(days=1)
    t = day.replace(hour=h, minute=m)
    if base.hour >= 12 and h < 12:
        t += timedelta(days=1)
    return t


def stable_seed(*parts) -> int:
    """파이썬 hash() 대신 쓰는 결정적 시드."""
    return zlib.crc32("|".join(str(p) for p in parts).encode("utf-8")) & 0x7FFFFFFF


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x
