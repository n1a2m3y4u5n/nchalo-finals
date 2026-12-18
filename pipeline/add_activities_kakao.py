"""data/activities.json 에 카카오 로컬 키워드 검색으로 놀거리를 더한다(새 종류 7가지 + 얇은 동네 보강).

build_activities.py 와 같은 모양(id kakao:<id>, name, lat, lng, area, near, category_name, biz, address, phone, place_url, source)으로 만든다.
키는 환경변수 KAKAO_REST_API_KEY 에서만 읽고 어디에도 쓰지 않는다. 원응답은 --cache 폴더에 저장해 두 번 부르지 않는다.
카카오 로컬은 영업시간·가격을 주지 않으므로 시각·가격은 engine/activities.py KINDS 기본값(hours_source=kind_default)이다.

Run: python -P pipeline/add_activities_kakao.py --cache <폴더> [--max-calls 400] [--dry]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_activities as ba  # noqa: E402

API = "https://dapi.kakao.com/v2/local/search/keyword.json"
RADIUS_KM = 1.2
# 찾은 동네 이름 -> 중심(대표 역·거리 좌표). 기존 near 값과 같은 이름을 쓴다.
CENTERS = {
    "성수": (37.5446, 127.0560), "신촌": (37.5551, 126.9368), "강남역": (37.4979, 127.0276), "합정·망원": (37.5496, 126.9139),
    "건대입구": (37.5404, 127.0692), "잠실새내": (37.5115, 127.0861), "홍대": (37.5572, 126.9245), "광화문": (37.5712, 126.9769),
    "대학로": (37.5822, 127.0019), "잠실": (37.5133, 127.1001), "삼성·코엑스": (37.5115, 127.0600), "영등포": (37.5159, 126.9075),
    "방이·올림픽공원": (37.5130, 127.1250), "예술의전당·교대": (37.4880, 127.0140), "장충·충무로": (37.5612, 126.9943),
    "고척·구로": (37.4990, 126.8670), "한남·이태원": (37.5345, 126.9946), "상암": (37.5768, 126.8976), "여의도": (37.5216, 126.9243),
}
THIN = ("대학로", "잠실", "삼성·코엑스", "영등포", "방이·올림픽공원", "예술의전당·교대", "장충·충무로", "고척·구로", "한남·이태원", "상암", "여의도")

# 종류 -> (검색어들, 이름 정규식, 카카오 분류 정규식, 한 동네 상한)
RULES = {
    "climbing": (("클라이밍",), r"클라이밍|볼더|클라임|암벽|climb|등반", r"클라이밍|암벽|볼더", 3),
    "vr": (("VR존",), r"VR|브이알|가상현실", r"VR|가상현실", 3),
    "screen_baseball": (("스크린야구",), r"스크린\s*야구|스크린\s*베이스볼|배팅|야구\s*연습", r"스크린야구|야구연습", 2),
    "crane": (("인형뽑기",), r"인형\s*뽑기|크레인|뽑기", r"뽑기|인형", 3),
    "craft": (("원데이클래스", "공방"), r"공방|원데이|클래스", r"공방|원데이|체험|클래스", 3),
    "pingpong": (("탁구장",), r"탁구", r"탁구", 2),
    "rooftop": (("루프탑", "루프탑바"), r"루프탑|옥상|rooftop|roof|스카이", r"$^", 3),
    # 얇은 동네 보강(기존 종류)
    "escape": (("방탈출카페",), r"셜록홈즈|비밀의화원|룸즈에이|비트포비아|상상의문|제로월드|탈출|이스케이프|escape", r"방탈출", 8),
    "boardgame": (("보드게임카페",), r"", r"보드카페|보드게임", 8),
    "comic": (("만화카페",), r"", r"만화", 8),
    "karaoke": (("코인노래방",), r"", r"노래방|노래연습", 8),
    "game": (("오락실",), r"", r"오락실|뽑기방", 8),
    "photo": (("인생네컷",), r"", r"즉석사진", 8),
}
NEW_KINDS = ("climbing", "vr", "screen_baseball", "crane", "craft", "pingpong", "rooftop")
FILL_KINDS = ("escape", "boardgame", "comic", "karaoke", "game", "photo")
BAD_TEXT = re.compile(r"폐업|폐점|휴업|철거|영업\s*종료|임시\s*휴")
BAD_CAT = re.compile(r"용품|판매|쇼핑|학원|교습|도매|부동산|대여|인쇄|꽃집|꽃배달|문구|제작소|랜덤캡슐|목욕|사우나|패션|(?<!만)화방|산업디자인|사진관,포토스튜디오$")
BAD_NAME = {"climbing": r"협회|체육공원|야외", "pingpong": r"협회|교실|아카데미|레슨", "crane": r"가챠|가샤|캡슐|블라인드박스"}
CRAFT_FIRST = re.compile(r"원데이|클래스|체험")


def km(a, b) -> float:
    dy = (a[0] - b[0]) * 111.0
    dx = (a[1] - b[1]) * 111.0 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


class Kakao:
    def __init__(self, cache: Path, max_calls: int):
        self.cache, self.max_calls, self.calls = cache, max_calls, 0
        self.key = (os.environ.get("KAKAO_REST_API_KEY") or "").strip()
        cache.mkdir(parents=True, exist_ok=True)

    def search(self, query: str, center, page: int = 1) -> list[dict]:
        params = {"query": query, "x": f"{center[1]:.6f}", "y": f"{center[0]:.6f}", "radius": int(RADIUS_KM * 1000),
                  "sort": "distance", "size": 15, "page": page}
        tag = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
        f = self.cache / f"{tag}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8")).get("documents", [])
        if self.calls >= self.max_calls:
            raise SystemExit(f"호출 상한 {self.max_calls} 도달")
        if not self.key:
            raise SystemExit("KAKAO_REST_API_KEY 없음")
        req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"Authorization": f"KakaoAK {self.key}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read().decode("utf-8"))
        self.calls += 1
        f.write_text(json.dumps({"params": params, **body}, ensure_ascii=False), encoding="utf-8")
        time.sleep(0.2)
        return body.get("documents", [])


def accept(kind: str, doc: dict, center) -> bool:
    name, cat = str(doc.get("place_name") or ""), str(doc.get("category_name") or "")
    if BAD_TEXT.search(name) or BAD_TEXT.search(cat) or BAD_CAT.search(cat):
        return False
    if km((float(doc["y"]), float(doc["x"])), center) > RADIUS_KM:
        return False
    _q, name_re, cat_re, _cap = RULES[kind]
    if kind in BAD_NAME and re.search(BAD_NAME[kind], name):
        return False
    if kind == "rooftop":     # 술집만(카페·식당 루프탑은 제외). 이름에 루프탑 계열 말이 있어야 한다
        return cat.startswith("음식점 > 술집") and bool(re.search(name_re, name, re.I))
    if kind == "escape":      # 카카오가 테마카페로만 분류한 방탈출은 이름이 알려진 방탈출 상호일 때만
        return bool(re.search(cat_re, cat) or (cat.endswith("테마카페") and re.search(name_re, name, re.I)))
    if kind in FILL_KINDS:
        return bool(re.search(cat_re, cat))
    if kind == "craft":
        return bool(re.search(cat_re, cat) or re.search(name_re, name)) and cat.startswith(("문화,예술", "가정,생활", "서비스"))
    return bool(re.search(name_re, name, re.I) or re.search(cat_re, cat))


def to_row(kind: str, doc: dict, near: str) -> dict:
    if kind == "rooftop":
        row = ba.from_kakao({**doc, "_center": near, "_kind": "music_bar"})   # 술집(bar)에 꼬리표만 다는 같은 경로
        row.update(tags=["rooftop"], biz="루프탑")
        return row
    return ba.from_kakao({**doc, "_center": near, "_kind": kind})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--max-calls", type=int, default=400)
    ap.add_argument("--dry", action="store_true", help="파일을 쓰지 않고 개수만 본다")
    a = ap.parse_args()
    kk = Kakao(Path(a.cache), a.max_calls)
    path = ROOT / "data" / "activities.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    rows = doc["places"]
    have = {r["id"] for r in rows}
    have_pts = [(r["name"], r["lat"], r["lng"]) for r in rows]
    have_count = Counter((r.get("near"), r["kind"]) for r in rows)
    added = []

    def dup(name, lat, lng) -> bool:
        return any(n == name and km((lat, lng), (la, ln)) < 0.15 for n, la, ln in have_pts)

    jobs = [(k, near) for near in CENTERS for k in NEW_KINDS] + [(k, near) for near in THIN for k in FILL_KINDS]
    for kind, near in jobs:
        center = CENTERS[near]
        queries, _n, _c, cap = RULES[kind]
        room = cap if kind in NEW_KINDS else max(0, cap - have_count[(near, kind)])
        if room <= 0:
            continue
        got: list[dict] = []
        for q in queries:
            pages = 2 if (kind in FILL_KINDS and room >= 3) else 1
            for pg in range(1, pages + 1):
                docs = kk.search(q, center, pg)
                got += [d for d in docs if accept(kind, d, center)]
                if len(docs) < 15 or len(got) >= room + 2:
                    break
        # 공방은 원데이·클래스·체험을 내건 곳을 먼저(저녁 예약 수업이 있을 만한 곳), 그다음 가까운 순
        got.sort(key=lambda d: (not (kind == "craft" and CRAFT_FIRST.search(d["place_name"])), float(d.get("distance") or 0)))
        n = 0
        for d in got:
            rid = f"kakao:{d['id']}"
            lat, lng = round(float(d["y"]), 6), round(float(d["x"]), 6)
            if n >= room or rid in have or dup(d["place_name"], lat, lng):
                continue
            row = to_row(kind, d, near)
            have.add(rid)
            have_pts.append((row["name"], lat, lng))
            rows.append(row)
            added.append(row)
            n += 1
    print("호출", kk.calls, "추가", len(added), dict(Counter(r["kind"] + ("/루프탑" if r.get("biz") == "루프탑" else "") for r in added)))
    if a.dry:
        return
    rows.sort(key=lambda r: (r["kind"], r["id"]))
    doc["_meta"]["sources"]["kakao_local"] = (
        "카카오 로컬 키워드 검색(dapi.kakao.com/v2/local/search/keyword). 영업시간·가격 없음 → 종류별 기본값(hours_source=kind_default). "
        "2026-12-18 확장: 클라이밍·VR방·스크린야구·인형뽑기·공방·탁구장·루프탑 + 얇은 동네 보강")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:   # 저장소는 LF
        fh.write(json.dumps(doc, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
