"""플로깅 봉투 사진 인증(휴리스틱 v0)과 야간 쓰레기 위험 지도 (concept §5).

verify: Pillow 로
  ① 크기(짧은 변 ≥ 160px) ② 채움 정도 fill_ratio = 가운데 60% 영역에서 배경(가장자리 색 중앙값)과 색이 다른 화소 비율
  ③ 지각 해시(dHash 64bit) 중복 확인(메모리, 해밍 거리 ≤ 6이면 같은 사진) ④ QR 봉투 1회용
  ⑤ 촬영 시각 ≤ 2시간 ⑥ 코스(course_id) 300m 안. 모두 통과하면 3,000원 보상.
trash_hotspots: 100m 격자 위험 = 야간 활동(21~24시 유동·야간 업종 점포 밀도·주점 비중) × 가장 가까운 휴지통 거리 계수.
"""
from __future__ import annotations

import io
import math
import threading
from datetime import timedelta

from . import data, geo

REWARD_WON = 3000
MIN_SIDE = 160
FILL_MIN = 0.35
MAX_AGE_H = 2.0
MAX_COURSE_M = 300
HASH_DIST = 6
MODEL = "heuristic-v0"

_lock = threading.Lock()
_seen_hashes: list[tuple[int, str]] = []
_seen_qr: set[str] = set()


def reset_cache() -> None:
    with _lock:
        _seen_hashes.clear()
        _seen_qr.clear()


def _dhash(img) -> int:
    g = img.convert("L").resize((9, 8))
    px = list(g.get_flattened_data()) if hasattr(g, "get_flattened_data") else list(g.getdata())
    h = 0
    for r in range(8):
        for c in range(8):
            h = (h << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
    return h


def _fill_ratio(img) -> float:
    im = img.convert("RGB")
    im.thumbnail((256, 256))
    w, h = im.size
    px = im.load()
    border = []
    bw = max(1, int(min(w, h) * 0.06))
    for x in range(0, w, 2):
        for y in list(range(bw)) + list(range(h - bw, h)):
            border.append(px[x, y])
    for y in range(0, h, 2):
        for x in list(range(bw)) + list(range(w - bw, w)):
            border.append(px[x, y])
    if not border:
        return 0.0
    bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    x0, x1, y0, y1 = int(w * 0.2), int(w * 0.8), int(h * 0.2), int(h * 0.8)
    tot = fg = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = px[x, y]
            tot += 1
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 60:
                fg += 1
    return fg / tot if tot else 0.0


def verify(image_bytes: bytes, meta: dict) -> dict:
    """meta: {"lat","lng","ts","bag_qr","course_id"} (+선택 "now")
    -> {"accepted","fill_ratio","reward_won","reasons":[str],"model":"heuristic-v0", "checks":{...}}"""
    from PIL import Image, UnidentifiedImageError

    meta = meta or {}
    reasons: list[str] = []
    checks: dict = {}
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError):
        return {"accepted": False, "fill_ratio": 0.0, "reward_won": 0, "reasons": ["이미지를 읽을 수 없습니다"],
                "model": MODEL, "checks": {"image": False}}
    w, h = img.size
    checks["size_ok"] = min(w, h) >= MIN_SIDE
    if not checks["size_ok"]:
        reasons.append(f"해상도가 낮아요({w}×{h}). 짧은 변 {MIN_SIDE}px 이상으로 찍어 주세요")
    fill = round(_fill_ratio(img), 3)
    checks["fill_ok"] = fill >= FILL_MIN
    reasons.append(f"봉투 채움 정도 {fill*100:.0f}% " + ("(기준 35% 이상 통과)" if checks["fill_ok"] else "(35% 미만: 더 채워 주세요)"))
    hsh = _dhash(img)
    dup = None
    with _lock:
        for (prev, tag) in _seen_hashes:
            if bin(prev ^ hsh).count("1") <= HASH_DIST:
                dup = tag
                break
    checks["unique_photo"] = dup is None
    if dup:
        reasons.append("이미 인증에 쓴 사진과 같아요(지각 해시 중복)")
    qr = str(meta.get("bag_qr") or "").strip()
    checks["qr_unused"] = bool(qr) and qr not in _seen_qr if qr else None
    if qr and qr in _seen_qr:
        reasons.append("이미 반납 처리된 1회용 QR 봉투예요")
    elif not qr:
        reasons.append("QR 봉투 번호가 없어 봉투 확인은 건너뜀(데모)")
    now = geo.parse_iso(meta["now"]) if meta.get("now") else geo.now_kst()
    if meta.get("ts"):
        try:
            ts = geo.parse_iso(meta["ts"])
            age_h = (now - ts).total_seconds() / 3600.0
            checks["time_ok"] = -0.2 <= age_h <= MAX_AGE_H
            if not checks["time_ok"]:
                reasons.append(f"촬영 시각이 {MAX_AGE_H:.0f}시간 범위를 벗어났어요({age_h:.1f}시간)")
        except (ValueError, TypeError):
            checks["time_ok"] = False
            reasons.append("촬영 시각 형식이 올바르지 않아요")
    else:
        checks["time_ok"] = True
    cid = meta.get("course_id")
    if cid and meta.get("lat") is not None and meta.get("lng") is not None:
        from .running import COURSES
        course = COURSES.get(str(cid))
        if course:
            d_m = geo.point_line_km((float(meta["lat"]), float(meta["lng"])), course["line"]) * 1000
            checks["location_ok"] = d_m <= MAX_COURSE_M
            reasons.append(f"코스에서 {d_m:.0f}m " + ("(300m 이내 통과)" if checks["location_ok"] else "(300m 초과)"))
        else:
            checks["location_ok"] = None
            reasons.append("코스 정보를 찾지 못해 위치 검증은 건너뜀")
    else:
        checks["location_ok"] = None
    hard = [checks["size_ok"], checks["fill_ok"], checks["unique_photo"], checks["time_ok"]]
    if checks.get("qr_unused") is False:
        hard.append(False)
    if checks.get("location_ok") is False:
        hard.append(False)
    accepted = all(hard)
    if accepted:
        with _lock:
            _seen_hashes.append((hsh, str(meta.get("course_id") or "")))
            if qr:
                _seen_qr.add(qr)
        reasons.append(f"인증 완료: 반납 가게에서 {REWARD_WON:,}원 할인")
    return {"accepted": accepted, "fill_ratio": fill, "reward_won": REWARD_WON if accepted else 0,
            "reasons": reasons, "model": MODEL, "checks": checks, "phash": format(hsh, "016x")}


# ---------------------------------------------------------------- 쓰레기 위험 지도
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
