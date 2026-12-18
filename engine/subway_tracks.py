"""정적 OSM 지하철 선로 데이터(data/subway_lines.json)에서 승차역~하차역 구간을 잘라 경로 선을 채운다.

카카오 대중교통 경로처럼 이미 촘촘한 선로 좌표가 있으면 그대로 두고, 자체 지하철 라우터(local)·ODsay·서울시 환승경로처럼
역 좌표만 직선으로 이어진 지하철 구간은 해당 노선의 선로 polyline에서 승차역~하차역 사이를 잘라 넣는다.
노선 이름이 안 맞거나 선로 데이터가 없으면 원래 좌표를 그대로 둔다.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "subway_lines.json"
M_PER_DEG = math.pi / 180.0 * 6371008.8
MAX_SNAP_M = 650.0         # 역 중심 좌표와 실제 지하 선로 사이 허용 거리
LOOP_CLOSE_M = 600.0       # 양 끝점이 이 거리 안이면 순환선(2호선 본선 등)으로 본다
ROUND = 5

_CACHE: dict[str, Any] = {"mtime": None, "lines": {}}


def _dist_m(a: list[float] | tuple[float, float], b: list[float] | tuple[float, float]) -> float:
    k = math.cos(math.radians((a[0] + b[0]) * 0.5))
    return math.hypot((a[0] - b[0]) * M_PER_DEG, (a[1] - b[1]) * M_PER_DEG * k)


def _line_len_m(pts: list[list[float]]) -> float:
    return sum(_dist_m(a, b) for a, b in zip(pts, pts[1:]))


def _pt(p: list[float] | tuple[float, float]) -> list[float]:
    return [round(float(p[0]), ROUND), round(float(p[1]), ROUND)]


def load_lines(path: Path = DATA_PATH) -> dict[str, list[list[list[float]]]]:
    """data/subway_lines.json 을 읽어 캐시한다. 파일이 없으면 빈 dict."""
    try:
        st = path.stat()
    except OSError:
        return {}
    if _CACHE.get("path") == path and _CACHE.get("mtime") == st.st_mtime_ns:
        return _CACHE["lines"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        lines = doc.get("lines") if isinstance(doc, dict) else {}
        if not isinstance(lines, dict):
            lines = {}
    except Exception:  # noqa: BLE001
        lines = {}
    _CACHE.update(path=path, mtime=st.st_mtime_ns, lines=lines)
    return lines


def candidate_keys(line_name: str | None) -> list[str]:
    """노선 표시 이름('수도권 4호선', '9호선(급행)', '수인·분당선' 등) → subway_lines.json 키 후보 목록."""
    raw = str(line_name or "").strip()
    if not raw:
        return []
    # 지선 표기 우선
    if "성수지선" in raw:
        return ["2호선(성수지선)", "2호선"]
    if "신정지선" in raw:
        return ["2호선(신정지선)", "2호선"]
    s = re.sub(r"\(.*?\)|^(수도권\s*전철|수도권|서울|지하철)\s*|급행|일반|직행|\s+", "", raw)
    if not s:
        return []
    if "인천1" in s or ("인천" in s and "1호선" in s):
        return ["인천1호선"]
    if "인천2" in s or ("인천" in s and "2호선" in s):
        return ["인천2호선"]
    m = re.match(r"^([1-9])호선?$", s)
    if m:
        k = f"{m.group(1)}호선"
        if k == "2호선":
            return ["2호선", "2호선(성수지선)", "2호선(신정지선)"]
        return [k]
    if "신분당" in s:
        return ["신분당선"]
    if "수인" in s or "분당" in s:
        return ["수인분당선"]
    if "경의" in s or "중앙" in s:
        return ["경의중앙선"]
    if "공항" in s or "AREX" in s.upper():
        return ["공항철도"]
    if "경춘" in s:
        return ["경춘선"]
    if "우이" in s or "신설" in s:
        return ["우이신설선"]
    if "신림" in s:
        return ["신림선"]
    if "서해" in s:
        return ["서해선"]
    if "김포" in s:
        return ["김포골드라인"]
    if "의정부" in s:
        return ["의정부경전철"]
    if "용인" in s or "에버라인" in s:
        return ["용인에버라인"]
    if "GTX-A" in s.upper() or "GTXA" in s.upper():
        return ["GTX-A"]
    return [s]


def _cum_dists(track: list[list[float]]) -> list[float]:
    cum = [0.0]
    for a, b in zip(track, track[1:]):
        cum.append(cum[-1] + _dist_m(a, b))
    return cum


def _project(track: list[list[float]], cum: list[float], pt: list[float]) -> tuple[float, int, float, list[float], float]:
    """점 pt를 polyline track에 수직 투영 → (거리m, 선분인덱스, t, 투영점, 누적거리m)."""
    lat0 = math.radians(pt[0])
    kx = M_PER_DEG * math.cos(lat0)
    ky = M_PER_DEG
    px, py = pt[1] * kx, pt[0] * ky
    best_d = math.inf
    best = (math.inf, 0, 0.0, track[0], 0.0)
    for i in range(len(track) - 1):
        a, b = track[i], track[i + 1]
        ax, ay = a[1] * kx, a[0] * ky
        bx, by = b[1] * kx, b[0] * ky
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 == 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
        qx, qy = ax + t * dx, ay + t * dy
        d = math.hypot(px - qx, py - qy)
        if d < best_d:
            best_d = d
            proj = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
            seg_len = cum[i + 1] - cum[i]
            best = (d, i, t, proj, cum[i] + seg_len * t)
    return best


def _extract_forward(track: list[list[float]], i_a: int, p_a: list[float], i_b: int, p_b: list[float]) -> list[list[float]]:
    """track 상에서 앞→뒤(s_a <= s_b) 구간 좌표 추출."""
    pts = [_pt(p_a)]
    for k in range(i_a + 1, i_b + 1):
        q = _pt(track[k])
        if q != pts[-1]:
            pts.append(q)
    end = _pt(p_b)
    if end != pts[-1]:
        pts.append(end)
    return pts


def _extract_open(track: list[list[float]], pa: tuple, pb: tuple) -> list[list[float]]:
    _, ia, _, qa, sa = pa
    _, ib, _, qb, sb = pb
    if sa <= sb:
        return _extract_forward(track, ia, qa, ib, qb)
    pts = _extract_forward(track, ib, qb, ia, qa)
    pts.reverse()
    return pts


def _extract_wrap(track: list[list[float]], pa: tuple, pb: tuple) -> list[list[float]]:
    """순환선에서 끝점(track[-1]↔track[0])을 가로질러 잇는 반대쪽 호."""
    _, ia, _, qa, sa = pa
    _, ib, _, qb, sb = pb
    if sa <= sb:
        # sa → 0 → end → sb (역방향으로 한 바퀴)
        part1 = _extract_forward(track, 0, track[0], ia, qa)
        part1.reverse()
        part2 = _extract_forward(track, ib, qb, len(track) - 2, track[-1])
        part2.reverse()
    else:
        # sa → end → 0 → sb (정방향으로 한 바퀴)
        part1 = _extract_forward(track, ia, qa, len(track) - 2, track[-1])
        part2 = _extract_forward(track, 0, track[0], ib, qb)
    if part1 and part2 and part1[-1] == part2[0]:
        part2 = part2[1:]
    return part1 + part2


def _via_error(arc: list[list[float]], via: list[list[float]]) -> float:
    """중간 경유 역 좌표들이 잘라낸 호 arc에서 평균 얼마나 떨어졌는지(m)."""
    if not via or len(arc) < 2:
        return 0.0
    cum = _cum_dists(arc)
    return sum(_project(arc, cum, p)[0] for p in via) / len(via)


def slice_track(line_name: str | None, start_pt: list[float] | tuple[float, float],
                end_pt: list[float] | tuple[float, float],
                via_pts: list[list[float]] | None = None,
                lines_data: dict | None = None) -> list[list[float]] | None:
    """노선 이름과 승차·하차 좌표(및 선택 경유 역 좌표)로 선로 구간을 잘라 반환한다. 못 찾으면 None."""
    lines = lines_data if lines_data is not None else load_lines()
    if not lines:
        return None
    keys = candidate_keys(line_name)
    if not keys:
        return None
    sp = [float(start_pt[0]), float(start_pt[1])]
    ep = [float(end_pt[0]), float(end_pt[1])]
    direct_m = _dist_m(sp, ep)
    if direct_m < 30.0:
        return None
    mid_via = [[float(p[0]), float(p[1])] for p in (via_pts or [])[1:-1]]
    ref_len_m = _line_len_m([[float(p[0]), float(p[1])] for p in via_pts]) if via_pts and len(via_pts) >= 2 else direct_m

    best_score = math.inf
    best_arc: list[list[float]] | None = None

    for key in keys:
        for track in lines.get(key) or []:
            if len(track) < 2:
                continue
            cum = _cum_dists(track)
            pa = _project(track, cum, sp)
            pb = _project(track, cum, ep)
            if pa[0] > MAX_SNAP_M or pb[0] > MAX_SNAP_M:
                continue
            is_loop = _dist_m(track[0], track[-1]) <= LOOP_CLOSE_M and cum[-1] > 5000.0
            arcs = [_extract_open(track, pa, pb)]
            if is_loop:
                arcs.append(_extract_wrap(track, pa, pb))
            for arc in arcs:
                if len(arc) < 2:
                    continue
                alen = _line_len_m(arc)
                # 잘라낸 선로 길이가 직선보다 터무니없이 짧거나 원래 역 시퀀스보다 과도하게 길면 제외
                if alen < direct_m * 0.65:
                    continue
                max_len = max(ref_len_m * 2.4, ref_len_m + 3500.0) if mid_via else max(direct_m * 2.8, direct_m + 4000.0)
                if alen > max_len:
                    continue
                verr = _via_error(arc, mid_via)
                if mid_via and verr > MAX_SNAP_M:
                    continue
                # 점수가 낮을수록 좋다: 경유역 일치(있을 때) + 양 끝 스냅 오차 + 길이(짧은 호 선호)
                score = verr * 3.0 + (pa[0] + pb[0]) + (0.0 if mid_via else alen * 0.05)
                if score < best_score:
                    best_score = score
                    best_arc = arc

    return best_arc


def _has_track_geometry(sec: dict, source: str | None = None) -> bool:
    """이미 실제 선로 모양 좌표(카카오 경로 등)가 들어 있는지 판단한다."""
    pts = sec.get("path") or []
    if len(pts) < 4:
        return False
    stations = int(sec.get("stations") or 0)
    # 역 수 + 1 이하면 역 좌표만 직선으로 이은 것(자체 라우터·ODsay·서울시)
    if stations > 0 and len(pts) <= stations + 2:
        return False
    if source == "kakao" and len(pts) >= max(4, stations * 2):
        return True
    # 평균 점 간격이 350m 이하이고 역당 2.5점 이상이면 이미 선로 좌표로 본다
    if stations > 0 and len(pts) >= stations * 2.5:
        avg_step = _line_len_m(pts) / max(1, len(pts) - 1)
        if avg_step <= 350.0:
            return True
    return False


def enrich_section(sec: dict, source: str | None = None, lines_data: dict | None = None) -> dict:
    """지하철 구간 하나에 선로 좌표가 없으면 정적 선로 데이터로 채운다(제자리 수정 후 반환)."""
    if not isinstance(sec, dict) or sec.get("mode") != "subway":
        return sec
    pts = sec.get("path") or []
    if len(pts) < 2 or _has_track_geometry(sec, source=source):
        return sec
    line = sec.get("line") or ((sec.get("lines") or [None])[0])
    if not line:
        return sec
    sliced = slice_track(line, pts[0], pts[-1], via_pts=pts, lines_data=lines_data)
    if sliced and len(sliced) > 2:
        sec["path"] = sliced
    return sec


def enrich_path(path_obj: dict, lines_data: dict | None = None) -> dict:
    """경로 하나({"source", "sections": [...]})의 모든 지하철 구간(환승 포함)에 선로 좌표를 채운다."""
    if not isinstance(path_obj, dict):
        return path_obj
    src = path_obj.get("source")
    for sec in path_obj.get("sections") or []:
        enrich_section(sec, source=src, lines_data=lines_data)
    return path_obj


def enrich_result(res: dict | None, lines_data: dict | None = None) -> dict | None:
    """길찾기 응답({"paths": [...]}) 전체의 지하철 구간에 선로 좌표를 채운다."""
    if not isinstance(res, dict):
        return res
    for p in res.get("paths") or []:
        enrich_path(p, lines_data=lines_data)
    return res
