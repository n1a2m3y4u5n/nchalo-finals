"""놀거리·문화(#activities): 노래방·보드게임·방탈출·오락실·인형뽑기·볼링·당구·만화카페·셀프 사진관·영화관·클라이밍·VR방·스크린야구·공방·탁구장·산책·전시·팝업.

자료는 data/activities.json(pipeline/build_activities.py 가 카카오 로컬·서울 열린데이터 문화행사에서 만든 실제 장소)이다.
카카오 로컬은 영업시간을 주지 않으므로 종류별 보수적 기본값(hours_source="kind_default")을 쓰고, 그 시각을 넘겨 일정을 잡지 않는다.
전시·팝업처럼 기간이 있는 곳은 출처(source_url)·기간(start_date~end_date)·운영 시각이 확인된 것만 둔다.

- 돈 내는 놀거리(노래방 등)는 가게와 똑같이 골목(alley)에 붙어 정가(list)·할인가(package)가 매겨진다.
- 산책·무료 전시·팝업은 골목 밖 정거장(role "spot")이다. 정가 0, 할인 없음.
"""
from __future__ import annotations

from datetime import timedelta

# kind -> 기본값. close/last 는 "HH:MM"(자정 넘김은 다음 날로 본다). unit = 1인 가격의 기준("1시간 기준"). stay = 보통 머무는 분.
# list_units = 머무는 동안의 정가가 1인 가격의 몇 배인지(보드게임 90분 = 1.5시간).
KINDS: dict[str, dict] = {
    "karaoke": {"ko": "노래방", "en": "Karaoke", "close": "02:00", "last": "01:00", "pp": 6000, "unit": "1시간", "unit_en": "per hour",
                "stay": 60, "list_units": 1.0, "minor_close": "22:00"},
    "boardgame": {"ko": "보드게임카페", "en": "Board game cafe", "close": "01:00", "last": "23:30", "pp": 5000, "unit": "1시간",
                  "unit_en": "per hour", "stay": 90, "list_units": 1.5},
    "escape": {"ko": "방탈출", "en": "Escape room", "close": "23:45", "last": "22:30", "pp": 25000, "unit": "1게임", "unit_en": "per game",
               "stay": 70, "list_units": 1.0},
    "game": {"ko": "오락실", "en": "Arcade", "close": "01:00", "last": "00:30", "pp": 5000, "unit": None, "unit_en": None,
             "stay": 30, "list_units": 1.0, "minor_close": "22:00"},
    "bowling": {"ko": "볼링장", "en": "Bowling", "close": "24:00", "last": "23:00", "pp": 7500, "unit": "1게임", "unit_en": "per game",
                "stay": 60, "list_units": 2.0},
    "billiards": {"ko": "당구장", "en": "Billiards", "close": "02:00", "last": "01:00", "pp": 5000, "unit": "1시간", "unit_en": "per hour",
                  "stay": 60, "list_units": 1.0, "minor_close": "22:00"},
    "comic": {"ko": "만화카페", "en": "Comic cafe", "close": "02:00", "last": "01:00", "pp": 4000, "unit": "1시간", "unit_en": "per hour",
              "stay": 60, "list_units": 1.0, "minor_close": "22:00"},
    "photo": {"ko": "셀프 사진관", "en": "Photo booth", "close": "02:00", "last": "01:45", "pp": 3000, "unit": "1회", "unit_en": "per shoot",
              "stay": 15, "list_units": 1.0},
    "cinema": {"ko": "영화관", "en": "Cinema", "close": "02:00", "last": "23:00", "pp": 14000, "unit": "1편", "unit_en": "per film",
               "stay": 130, "list_units": 1.0},
    "climbing": {"ko": "클라이밍", "en": "Climbing", "close": "23:00", "last": "21:30", "pp": 18000, "unit": "1회", "unit_en": "per visit",
                 "stay": 90, "list_units": 1.0},
    "vr": {"ko": "VR방", "en": "VR arcade", "close": "22:00", "last": "21:00", "pp": 10000, "unit": "1회", "unit_en": "per session",
           "stay": 45, "list_units": 1.0},
    "screen_baseball": {"ko": "스크린야구", "en": "Screen baseball", "close": "01:00", "last": "00:00", "pp": 10000, "unit": "1시간",
                        "unit_en": "per hour", "stay": 60, "list_units": 1.0},
    "crane": {"ko": "인형뽑기", "en": "Claw machines", "close": "02:00", "last": "01:30", "pp": 5000, "unit": None, "unit_en": None,
              "stay": 25, "list_units": 1.0},
    "craft": {"ko": "공방 체험", "en": "Craft workshop", "close": "21:30", "last": "19:30", "pp": 30000, "unit": "1회", "unit_en": "per class",
              "stay": 90, "list_units": 1.0},
    "pingpong": {"ko": "탁구장", "en": "Table tennis", "close": "23:00", "last": "22:00", "pp": 8000, "unit": "1시간", "unit_en": "per hour",
                 "stay": 60, "list_units": 1.0},
    "walk": {"ko": "산책", "en": "Night walk", "close": None, "last": None, "pp": 0, "unit": None, "unit_en": None, "stay": 25,
             "list_units": 0.0},
    "exhibit": {"ko": "전시", "en": "Exhibition", "close": None, "last": None, "pp": 0, "unit": None, "unit_en": None, "stay": 30,
                "list_units": 0.0},
    "popup": {"ko": "팝업", "en": "Pop-up", "close": None, "last": None, "pp": 0, "unit": None, "unit_en": None, "stay": 30,
              "list_units": 0.0},
}
PAID = {k for k, v in KINDS.items() if v["pp"] > 0}
FREE_SPOTS = {"walk", "exhibit", "popup"}
ALL = set(KINDS)
DISCOUNT_CAP = 0.2       # 놀거리 할인 상한(가게 0.3보다 낮게, 1시간 이용권이라 폭을 작게)

# 취향 설문 "하고 싶은 것"(play) 키 -> 종류
PLAY_KINDS: dict[str, tuple[str, ...]] = {
    "karaoke": ("karaoke",), "boardgame": ("boardgame",), "escape": ("escape",), "game": ("game", "crane"), "bowling": ("bowling", "billiards"),
    "photo": ("photo",), "cinema": ("cinema",), "walk": ("walk",), "exhibit": ("exhibit", "popup"),
    "climbing": ("climbing",), "vr": ("vr",), "screen_baseball": ("screen_baseball",), "craft": ("craft",), "pingpong": ("pingpong",),
}
PLAY_KEYS = tuple(PLAY_KINDS)


def is_activity(kind) -> bool:
    return kind in ALL


def defaults(kind: str) -> dict:
    return KINDS.get(kind) or {}


def stay(poi: dict) -> int:
    k = poi.get("kind")
    return int(poi.get("stay_min") or defaults(k).get("stay") or 45)


def list_price(poi: dict) -> int:
    """머무는 동안의 1인 정가(원, 500원 단위). 무료면 0."""
    if poi.get("list_price") is not None:
        return int(poi["list_price"])
    d = defaults(poi.get("kind"))
    pp = int(poi.get("price_pp") or d.get("pp") or 0)
    return int(round(pp * float(d.get("list_units") or 1.0) / 500.0)) * 500


def _clock(t0, hhmm: str | None):
    """t0 이 속한 밤의 HH:MM 시각(12시 전이면 다음 날)."""
    if not hhmm:
        return None
    h, m = (int(x) for x in hhmm.split(":")[:2])
    night = t0 if t0.hour >= 12 else t0 - timedelta(days=1)
    c = night.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=h, minutes=m)
    return c + timedelta(days=1) if h < 12 else c


def window(poi: dict, t0, minor: bool = False) -> tuple:
    """(opens, last_entry, close) 그 밤의 시각. 없으면 None."""
    k = poi.get("kind")
    d = defaults(k)
    h = poi.get("hours") or {}
    close = h.get("close") or d.get("close")
    last = h.get("last_entry") or d.get("last")
    if minor and d.get("minor_close"):
        close = last = d["minor_close"]   # 청소년 출입 22시까지(노래연습장·게임제공업 등). 기본 마감보다 늘 이르다
    return _clock(t0, h.get("open")), _clock(t0, last), _clock(t0, close)


def open_on(poi: dict, t0) -> bool:
    """기간이 있는 곳(전시·팝업)은 그 밤이 기간 안이어야 한다. 요일 휴무(closed_dow, 0=월)도 본다."""
    night = (t0 if t0.hour >= 12 else t0 - timedelta(days=1)).date()
    s, e = poi.get("start_date"), poi.get("end_date")
    if s and night.isoformat() < s:
        return False
    if e and night.isoformat() > e:
        return False
    return night.weekday() not in (poi.get("closed_dow") or ())


def label(poi_or_stop: dict, minutes: float | None = None, lang: str = "ko") -> str | None:
    """타임라인 말: '코인노래방 1시간', '볼링장 1시간', '산책 25분'. 놀거리가 아니면 None."""
    k = poi_or_stop.get("poi_kind") or poi_or_stop.get("kind")
    d = KINDS.get(k)
    if not d:
        return None
    word = d["en"] if lang == "en" else d["ko"]
    text = f"{poi_or_stop.get('name') or ''} {poi_or_stop.get('biz') or ''} {poi_or_stop.get('category_name') or ''}"
    if k == "karaoke" and "코인" in text and lang != "en":
        word = "코인노래방"
    m = int(round(minutes if minutes is not None else stay(poi_or_stop)))
    if m <= 0:
        return word
    if lang == "en":
        return f"{word} {m} min" if m < 60 else f"{word} {m // 60} h" + (f" {m % 60} min" if m % 60 else "")
    if m < 60:
        return f"{word} {m}분"
    return f"{word} {m // 60}시간" + (f" {m % 60}분" if m % 60 else "")


def item_name(stop: dict, lang: str = "ko") -> str:
    """결제 항목 이름: '코인노래방 1시간', '볼링 2게임', '셀프 사진관 1회'."""
    k = stop.get("poi_kind")
    d = KINDS.get(k) or {}
    if k == "bowling":
        return "Bowling, 2 games" if lang == "en" else "볼링 2게임"
    if k in ("escape", "cinema", "photo", "game", "crane", "climbing", "vr", "craft"):
        if lang == "en":
            return {"escape": "Escape room, 1 game", "cinema": "Late film, 1 ticket", "photo": "Photo booth, 1 shoot",
                    "game": "Arcade credits", "crane": "Claw machine credits", "climbing": "Climbing, 1 visit",
                    "vr": "VR arcade, 1 session", "craft": "Craft class, 1 session"}[k]
        return {"escape": "방탈출 1게임", "cinema": "심야 영화 1편", "photo": "셀프 사진 1회", "game": "오락실 이용권",
                "crane": "인형뽑기 이용권", "climbing": "클라이밍 1회", "vr": "VR방 1회", "craft": "공방 체험 1회"}[k]
    return label(stop, d.get("stay") if k != "boardgame" else 90, lang) or (d.get("ko") or "이용권")


def unit_note(kind: str, lang: str = "ko") -> str | None:
    """가격 기준 한마디: '1시간 기준'. 없으면 None."""
    d = KINDS.get(kind) or {}
    if lang == "en":
        return d.get("unit_en")
    return f"{d['unit']} 기준" if d.get("unit") else None
