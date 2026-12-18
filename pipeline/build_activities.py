"""data/activities.json: 밤에 들를 수 있는 놀거리·문화 장소(실제 상호·좌표만).

입력(키가 든 요청은 이 스크립트 밖에서 하고, 응답만 캐시로 넘긴다. 키·환경값은 여기에 없다):
  --kakao  카카오 로컬 키워드 검색 응답 문서 목록(JSON). 각 문서에 _kind(종류), _center(찾은 동네 이름)를 붙여 둔 것.
  --walk   [[찾은 말, [카카오 문서...]], ...]  야경 산책 장소. WALK 표의 카카오 id 만 쓴다.
  --culture 서울 열린데이터 culturalEventInfo 응답 파일들(전시·팝업). CULTURE 표의 제목만, 기간·운영 시각을 그대로 옮긴다.

카카오 로컬은 영업시간을 주지 않는다. 시간은 종류별 보수적 기본값(engine/activities.py KINDS)이며 hours_source="kind_default".
Run: python -P pipeline/build_activities.py --kakao raw_acts.json --walk raw_walk.json --culture a.json b.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import activities as act  # noqa: E402

# 야경 산책: 카카오 장소 id -> (보일 이름, 한마디). 한강공원·서울숲·낙산공원·서울로·청계천은 밤에도 열려 있다(24시간 개방).
WALK = {
    "10952965": ("잠실한강공원", "강변 산책"), "27212955": ("석촌호수 동호", "호숫가 한 바퀴"), "8126939": ("망원한강공원", "강변 산책"),
    "1158487374": ("경의선숲길", "숲길 산책"), "10952963": ("여의도한강공원", "강변 산책"), "8253524": ("낙산공원", "성곽길 야경"),
    "11331488": ("서울숲", "숲 산책"), "27327842": ("서울로7017", "고가 공원 야경"), "11512319": ("청계광장", "청계천 산책"),
    "8053611": ("장충단공원", "공원 산책"), "8136085": ("뚝섬한강공원", "강변 산책"), "7813554": ("반포한강공원 달빛광장", "강변 야경"),
    "25728050": ("안양천", "하천 산책"),
}
# 선유도공원은 자정에 문을 닫아(06~24시) 23:30 을 마감으로 둔다
WALK_HOURS = {"17163566": {"close": "23:30", "last_entry": "23:00"}}
# 서울 열린데이터 문화행사 중 2026-12-18 이후 밤 21:30 넘어 여는 것(제목 앞부분 -> 종류). 운영 시각은 PRO_TIME 그대로.
CULTURE = {
    "2026 서울빛초롱축제": "exhibit", "[서울시] 2026 서울라이트 광화문": "exhibit", "2026 아뜰리에 광화 네 번째 전시": "exhibit",
    "2026 서울로미디어캔버스 네 번째 전시": "exhibit", "[서울디자인재단] 서울라이트 DDP 2026 겨울": "exhibit",
    "2026 광화문마켓": "popup",
}
AREAS = json.loads((ROOT / "data" / "areas.json").read_text(encoding="utf-8"))


def area_of(lat: float, lng: float) -> str | None:
    for a in AREAS:
        b = a["bbox"]
        if b[0] <= lat <= b[1] and b[2] <= lng <= b[3]:
            return a["id"]
    return None


def _url(u) -> str | None:
    u = str(u or "")
    return u if u.startswith(("https://", "http://")) else None


def from_kakao(doc: dict) -> dict:
    lat, lng = round(float(doc["y"]), 6), round(float(doc["x"]), 6)
    kind = doc["_kind"]
    cat = str(doc.get("category_name") or "")
    row = {"id": f"kakao:{doc['id']}", "name": doc["place_name"], "lat": lat, "lng": lng, "area": area_of(lat, lng),
           "near": doc.get("_center"), "category_name": cat, "biz": cat.split(">")[-1].strip() or None,
           "address": doc.get("road_address_name") or doc.get("address_name") or None, "phone": doc.get("phone") or None,
           "place_url": _url(doc.get("place_url")), "source": "kakao_local"}
    if kind == "music_bar":        # LP바·재즈바: 술집(bar)으로 두고 꼬리표만(술집을 피하거나 미성년 동행이면 똑같이 빠진다)
        row.update(kind="bar", tags=["music"], biz="LP·재즈바")
        return row
    d = act.KINDS[kind]
    row.update(kind=kind, hours={"close": d["close"], "last_entry": d["last"]}, hours_source="kind_default",
               price_pp=d["pp"], price_unit=d["unit"], stay_min=d["stay"])
    row["list_price"] = act.list_price(row)
    return row


def from_walk(groups: list) -> list[dict]:
    out = []
    for _q, docs in groups:
        for doc in docs:
            pid = str(doc.get("id"))
            if pid not in WALK and pid not in WALK_HOURS:
                continue
            lat, lng = round(float(doc["y"]), 6), round(float(doc["x"]), 6)
            name, note = WALK.get(pid, (doc["place_name"], "공원 산책"))
            h = WALK_HOURS.get(pid)
            out.append({"id": f"kakao:{pid}", "name": name, "kind": "walk", "lat": lat, "lng": lng, "area": area_of(lat, lng),
                        "category_name": doc.get("category_name"), "biz": note, "address": doc.get("road_address_name") or doc.get("address_name"),
                        "place_url": _url(doc.get("place_url")), "source": "kakao_local",
                        "hours": h or {}, "hours_source": "official" if h else "open_24h", "price_pp": 0, "list_price": 0, "stay_min": 25})
            break
    return out


def _pro_hours(text: str) -> dict:
    """'18:00~23:00', '(일-목) 17:30~22:00 / (금-토) 17:30~22:30' -> 가장 이른 마감(보수적)."""
    spans = re.findall(r"(\d{1,2}):(\d{2})\s*~\s*(\d{1,2}):(\d{2})", text or "")
    if not spans:
        return {}
    opens = min(int(a) * 60 + int(b) for a, b, _c, _d in spans)
    closes = min(int(c) * 60 + int(d) for _a, _b, c, d in spans)
    f = lambda m: f"{m // 60:02d}:{m % 60:02d}"  # noqa: E731
    return {"open": f(opens), "close": f(closes), "last_entry": f(max(opens, closes - 30))}


def from_culture(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        title = str(r.get("TITLE") or "")
        kind = next((k for t, k in CULTURE.items() if title.startswith(t)), None)
        if not kind or title in seen:
            continue
        seen.add(title)
        lat, lng = round(float(r["LAT"]), 6), round(float(r["LOT"]), 6)
        h = _pro_hours(r.get("PRO_TIME") or "")
        out.append({"id": "seoul-culture:" + re.sub(r"\W+", "-", title).strip("-")[:40],
                    "name": re.sub(r"^\[[^\]]*\]\s*", "", title), "title": title, "kind": kind, "lat": lat, "lng": lng,
                    "area": area_of(lat, lng), "biz": r.get("CODENAME"), "address": r.get("PLACE"), "gu": r.get("GUNAME"),
                    "start_date": str(r.get("STRTDATE") or "")[:10], "end_date": str(r.get("END_DATE") or "")[:10],
                    "hours": h, "hours_text": r.get("PRO_TIME"), "hours_source": "official",
                    "price_pp": 0, "list_price": 0, "stay_min": 30, "free": r.get("IS_FREE") == "무료",
                    "source": "seoul_open_data:culturalEventInfo", "source_url": _url(r.get("ORG_LINK"))})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kakao", required=True)
    ap.add_argument("--walk", required=True)
    ap.add_argument("--culture", nargs="*", default=[])
    a = ap.parse_args()
    rows = [from_kakao(d) for d in json.loads(Path(a.kakao).read_text(encoding="utf-8"))]
    rows += from_walk(json.loads(Path(a.walk).read_text(encoding="utf-8")))
    crow = []
    for p in a.culture:
        crow += (json.loads(Path(p).read_text(encoding="utf-8")).get("culturalEventInfo") or {}).get("row") or []
    rows += from_culture(crow)
    uniq = {r["id"]: r for r in rows}
    out = sorted(uniq.values(), key=lambda r: (r["kind"], r["id"]))
    doc = {"_meta": {"generated": "2026-12-18", "sources": {
        "kakao_local": "카카오 로컬 키워드 검색(dapi.kakao.com/v2/local/search/keyword). 영업시간 없음 → 종류별 기본값(hours_source=kind_default)",
        "seoul_open_data:culturalEventInfo": "서울 열린데이터광장 문화행사 정보(OA-15486). 기간·운영 시각은 PRO_TIME 그대로, 마감은 가장 이른 요일 기준"},
        "popup_feed": "kind=popup 은 같은 모양(start_date·end_date·hours·source_url)으로 더하면 엔진이 기간·시각을 보고 쓴다"},
        "places": out}
    (ROOT / "data" / "activities.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print(len(out), dict(Counter(r["kind"] for r in out)))


if __name__ == "__main__":
    main()
