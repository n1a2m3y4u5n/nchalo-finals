"""engine/fixtures/*.json 생성기 (합성 데이터, SPEC §3 스키마 그대로).

실행: app/ 에서 `python engine/fixtures/_build_fixtures.py`
모든 값은 **합성(synthetic)** 이다. 좌표는 잠실·송파 일대의 대략적인 실제 위치를 흉내 냈지만
상권 코드·점포명·매출·인구·가로등 개수는 실제 데이터가 아니다. A가 app/data/ 에 실제 데이터를
만들면 engine.data.load() 가 그 파일을 우선 사용한다.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from engine import geo  # noqa: E402

R = random.Random(2026)
BBOX = [37.495, 37.530, 127.055, 127.135]
NOTE = ("SYNTHETIC FIXTURE — 합성 데이터(실제 아님). 잠실 상권 이름·코드·좌표·야간 매출 비중만 "
        "research/evidence(OA-15572·OA-15560 2025Q4) 분석값을 옮겼고 나머지는 합성. engine/fixtures/README.md 참고")


def dump(name, obj):
    with (HERE / f"{name}.json").open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def ellipse(lat, lng, a_km, b_km, rot_deg=0.0, n=12):
    pts = []
    r = math.radians(rot_deg)
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = a_km * math.cos(t), b_km * math.sin(t)
        xe, yn = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
        la, ln = geo.offset(lat, lng, yn, xe)
        pts.append([round(la, 6), round(ln, 6)])
    return pts


def gauss_curve(peaks, floor=0.03):
    """peaks: [(hour, height, width)] -> 24개 0~1 값."""
    out = []
    for h in range(24):
        v = floor
        for (c, ht, w) in peaks:
            for shift in (-24, 0, 24):
                v += ht * math.exp(-((h - c - shift) ** 2) / (2 * w * w))
        out.append(round(min(1.0, v), 3))
    return out


# ---------------------------------------------------------------- areas
AREAS = [
    {"id": "jamsil", "name": "잠실·송파", "center": [37.511, 127.098], "bbox": [37.495, 37.530, 127.055, 127.135]},
    {"id": "mapo", "name": "마포·상암", "center": [37.563, 126.912], "bbox": [37.545, 37.585, 126.885, 126.935]},
    {"id": "yeouido", "name": "여의도·영등포", "center": [37.522, 126.920], "bbox": [37.505, 37.540, 126.885, 126.950]},
]

# ---------------------------------------------------------------- places (121곳 중 잠실 일대)
PLACES = [
    ("POI005", "잠실 관광특구", "Jamsil Special Tourist Zone", "관광특구", 37.5113, 127.0980, 0.55, 0.40),
    ("POI109", "잠실종합운동장", "Jamsil (Seoul) Sports Complex", "공원", 37.5152, 127.0727, 0.45, 0.35),
    ("POI110", "잠실한강공원", "Jamsil Hangang Park", "공원", 37.5180, 127.0840, 0.55, 0.12),
    ("POI118", "잠실새내역", "Jamsil Saenae Station", "인구밀집지역", 37.5116, 127.0863, 0.30, 0.25),
    ("POI119", "잠실역", "Jamsil Station", "인구밀집지역", 37.5133, 127.1001, 0.30, 0.25),
    ("POI120", "잠실롯데타워·석촌호수", "Jamsil Lotte Tower·Seokchonhosu Lake", "발달상권", 37.5098, 127.1022, 0.50, 0.25),
    ("POI121", "송리단길·호수단길", "Songridan-gil·Hosudan-gil", "발달상권", 37.5078, 127.1068, 0.35, 0.25),
    ("POI127", "올림픽공원", "Olympic Park", "공원", 37.5207, 127.1214, 0.70, 0.55),
    ("POI058", "가락시장", "Garak Market", "발달상권", 37.4927, 127.1180, 0.35, 0.30),
]

PROFILES = {
    "POI005": ([(13, 0.45, 2.5), (19, 0.55, 2.0)], [(15, 0.75, 3.0), (19, 0.6, 2.0)], 90000),
    "POI109": ([(8, 0.12, 1.5), (19, 0.30, 2.0)], [(15, 0.40, 3.0), (19, 0.35, 2.0)], 25000),
    "POI110": ([(19, 0.35, 2.0)], [(16, 0.45, 3.0), (20, 0.45, 2.0)], 20000),
    "POI118": ([(8, 0.45, 1.2), (19, 0.55, 2.0), (22, 0.25, 1.2)], [(14, 0.35, 3.0), (20, 0.60, 2.0)], 30000),
    "POI119": ([(8, 0.75, 1.2), (18.5, 0.80, 1.5)], [(15, 0.65, 3.0), (19, 0.60, 2.0)], 60000),
    "POI120": ([(13, 0.40, 2.0), (19.5, 0.55, 2.0)], [(15, 0.70, 3.0), (20, 0.65, 2.0)], 70000),
    "POI121": ([(12.5, 0.45, 1.5), (19.5, 0.60, 2.0)], [(14, 0.65, 2.5), (19.5, 0.75, 2.0)], 25000),
    "POI127": ([(12, 0.25, 3.0), (19, 0.20, 2.0)], [(14, 0.60, 3.0), (19, 0.25, 2.0)], 40000),
    "POI058": ([(4, 0.55, 2.0), (12, 0.30, 2.5)], [(5, 0.45, 2.0), (12, 0.30, 2.5)], 30000),
}

places = []
profiles = {}
for code, name, en, cat, lat, lng, a, b in PLACES:
    area = "jamsil" if geo.in_bbox(lat, lng, BBOX) else None
    places.append({"code": code, "name": name, "name_en": en, "category": cat, "area": area,
                   "lat": lat, "lng": lng, "polygon": ellipse(lat, lng, a, b, R.uniform(-20, 20))})
    wk, we, base = PROFILES[code]
    if area:
        profiles[code] = {"weekday": gauss_curve(wk), "weekend": gauss_curve(we), "base_people": base,
                          "method": "synthetic fixture: 가우시안 혼합 곡선(실제 아님)"}

# ---------------------------------------------------------------- alleys
# 이름·상권코드·중심좌표·야간 매출 비중(21~06시)·분기 매출은 research/evidence/out 의
# OA-15572/OA-15560 2025년 4분기 분석값을 옮겼다(코드가 3119xxx·3129xxx 인 4곳은 코드·좌표 미상이라 근사).
# 점포 수·업종 매출 구성·유동인구·주거 비율·소음은 **합성**이다.
# (code, name, type, lat, lng, night_share, late_share(21~24), total_sales, residential, bar_bias, noise)
ALLEYS = [
    ("3120221", "봉은사역", "발달상권", 37.51446, 127.06239, 0.0716, 0.0634, 21996992886, 0.30, 0.00, None),
    ("3110995", "봉은사역 4번", "골목상권", 37.51716, 127.06282, 0.3051, 0.2964, 1477369174, 0.40, 0.25, None),
    ("3120225", "잠실새내역(신천)", "발달상권", 37.51048, 127.08258, 0.1338, 0.0954, 153024598233, 0.35, 0.20, 61),
    ("3120222", "삼성역", "발달상권", 37.50867, 127.06316, 0.0572, 0.0501, 121106253132, 0.12, 0.00, None),
    ("3001496", "강남 마이스 관광특구", "관광특구", 37.51108, 127.05974, 0.0420, 0.0402, 111343238220, 0.08, 0.00, None),
    ("3130311", "새마을시장", "전통시장", 37.50894, 127.08521, 0.1468, 0.1255, 33406442352, 0.58, 0.05, None),
    ("3120218", "코엑스", "발달상권", 37.51217, 127.05911, 0.0536, 0.0469, 28032998790, 0.05, 0.00, None),
    ("3111004", "삼전역 1번", "골목상권", 37.50672, 127.08515, 0.1108, 0.0858, 26171167989, 0.55, 0.12, None),
    ("3111003", "삼전역 4번", "골목상권", 37.50428, 127.08248, 0.0757, 0.0582, 17884642912, 0.68, 0.06, 47),
    ("3111062", "둔촌동역 3번(성내3동주민센터)", "골목상권", 37.52440, 127.13163, 0.0792, 0.0613, 4531129525, 0.58, 0.12, None),
    ("3111053", "성내천어린이공원(하니사랑길)", "골목상권", 37.52619, 127.12534, 0.0322, 0.0305, 8384687785, 0.66, 0.10, 46),
    ("3130321", "장신구 특화거리 상점가", "전통시장", 37.52777, 127.12917, 0.3080, 0.1467, 232546830, 0.50, 0.20, None),
    ("3111021", "방이역 4번", "골목상권", 37.51122, 127.12280, 0.1719, 0.1391, 30150284710, 0.48, 0.12, None),
    ("3111064", "둔촌동역 4번", "골목상권", 37.52761, 127.13233, 0.1627, 0.1158, 1208886302, 0.62, 0.08, None),
    ("3120245", "둔촌역", "발달상권", 37.52634, 127.13492, 0.0854, 0.0713, 52806059526, 0.45, 0.03, None),
    ("3111019", "한성백제역 3번", "골목상권", 37.51356, 127.11768, 0.0730, 0.0572, 2649754822, 0.52, 0.10, None),
    ("3001495", "잠실 관광특구", "관광특구", 37.51643, 127.11524, 0.1138, 0.0894, 380932087468, 0.10, 0.05, None),
    ("3130323", "둔촌역전통시장", "전통시장", 37.52781, 127.13426, 0.0723, 0.0647, 14312819445, 0.60, 0.00, None),
    ("3120238", "방이역", "발달상권", 37.50924, 127.12540, 0.0680, 0.0498, 14636845803, 0.42, 0.02, None),
    ("3120242", "강동구청역", "발달상권", 37.52924, 127.12268, 0.0810, 0.0700, 18992724977, 0.40, 0.03, None),
    ("3111058", "성내중학교", "골목상권", 37.52985, 127.13022, 0.0895, 0.0734, 187613778, 0.74, 0.02, 45),
    ("3111032", "방이역 1번", "골목상권", 37.50879, 127.13022, 0.2461, 0.0637, 17792741048, 0.50, 0.25, 58),
    ("3120233", "몽촌토성역", "발달상권", 37.51596, 127.11345, 0.1944, 0.1204, 22521392110, 0.40, 0.15, None),
    ("3130313", "방이시장", "전통시장", 37.51106, 127.11553, 0.0774, 0.0618, 18309890927, 0.56, 0.02, None),
    ("3111030", "방이역 2번", "골목상권", 37.50633, 127.12948, 0.0768, 0.0709, 3283488439, 0.64, 0.06, None),
    ("3111020", "방이동고분군(방산고등학교)", "골목상권", 37.50698, 127.12061, 0.0780, 0.0572, 7947127065, 0.66, 0.05, None),
    # 아래 4곳: 야간 비중은 evidence 3-9 표 값, 코드·좌표·매출액은 근사(합성)
    ("3119901", "송파나루역 1번(송리단길)", "골목상권", 37.50780, 127.10920, 0.1992, 0.1700, 36000000000, 0.45, 0.22, 56),
    ("3129902", "방이동먹자골목", "발달상권", 37.51380, 127.11050, 0.4051, 0.3000, 61000000000, 0.38, 0.40, 60),
    ("3129903", "석촌역(석촌호수)", "발달상권", 37.50520, 127.10650, 0.0936, 0.0780, 40000000000, 0.35, 0.12, None),
    ("3129904", "잠실역", "발달상권", 37.51330, 127.10010, 0.0514, 0.0460, 210000000000, 0.10, 0.00, None),
]

# 자치구(실제 상권 코드의 소속 구, 아래 합성 4곳은 송파구) — router district_scope("same_gu")용
GU = "강남구 강남구 송파구 강남구 강남구 송파구 강남구 송파구 송파구 강동구 강동구 강동구 송파구 강동구 강동구 송파구 송파구 "      "강동구 송파구 강동구 강동구 송파구 송파구 송파구 송파구 송파구 송파구 송파구 송파구 송파구".split()
DISTRICT = {row[0]: gu for row, gu in zip(ALLEYS, GU)}
assert len(GU) == len(ALLEYS)

# 서울 상권 유형별 야간 매출 비중 분포 (research/evidence 3-4, 2025년 4분기): 0,10,25,50,75,90,100%
TYPE_Q = {
    "골목상권": [0.0, 0.0147, 0.0531, 0.1089, 0.1794, 0.2690, 0.6148],
    "발달상권": [0.0033, 0.0370, 0.0646, 0.0995, 0.1520, 0.2120, 0.4822],
    "전통시장": [0.0, 0.0036, 0.0221, 0.0532, 0.1293, 0.2349, 0.4794],
    "관광특구": [0.0420, 0.0584, 0.0821, 0.1088, 0.1886, 0.2714, 0.3292],
}
Q_AT = [0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0]


def q_map(u, typ):
    q = TYPE_Q.get(typ, TYPE_Q["골목상권"])
    u = min(1.0, max(0.0, u))
    for i in range(len(Q_AT) - 1):
        if u <= Q_AT[i + 1]:
            t = (u - Q_AT[i]) / (Q_AT[i + 1] - Q_AT[i])
            return q[i] + t * (q[i + 1] - q[i])
    return q[-1]


def structural_score(f):
    """합성 세계의 '구조 점수'(야간 매출 비중의 잠재 변수). 학습 데이터 생성 규칙."""
    cs = f["category_sales"]
    tot = max(1.0, sum(cs.values()))
    bar = cs.get("호프-간이주점", 0) / tot
    rest = sum(cs.get(k, 0) for k in ("한식음식점", "일식음식점", "중식음식점", "양식음식점", "치킨전문점")) / tot
    cafe = (cs.get("커피-음료", 0) + cs.get("제과점", 0)) / tot
    nss = f["night_stores"] / max(1, f["stores"])
    t = f["type"]
    s = (0.40 * bar + 0.09 * rest - 0.05 * cafe + 0.65 * (f["night_footfall_share"] - 0.10)
         + 0.10 * nss + 0.03 * (t == "관광특구") - 0.08 * ((f["residential_ratio"] or 0.5) - 0.5)
         + 0.02 * math.log(max(10, f["stores"]) / 100.0))
    s += 0.25 * max(0.0, bar - 0.25) * max(0.0, f["night_footfall_share"] - 0.12) * 10
    return s


def make_features(code, name, typ, lat, lng, stores, nss, res, rng, bar_bias=0.0, sales_total=None):
    night_stores = int(round(stores * nss))
    alpha = {"한식음식점": 4.0, "호프-간이주점": 1.6 + 8 * bar_bias, "커피-음료": 2.0, "일식음식점": 1.0,
             "양식음식점": 1.0, "중식음식점": 0.8, "치킨전문점": 1.0, "분식전문점": 0.8, "제과점": 0.7,
             "패스트푸드점": 0.6}
    if typ == "전통시장":
        alpha["한식음식점"] += 2.0
        alpha["호프-간이주점"] *= 0.6
    if typ == "관광특구":
        alpha["커피-음료"] += 1.5
        alpha["패스트푸드점"] += 1.0
    w = {k: rng.gammavariate(v, 1.0) for k, v in alpha.items()}
    sw = sum(w.values())
    if sales_total is None:
        sales_total = stores * rng.uniform(45e6, 85e6) * (1.3 if typ in ("발달상권", "관광특구") else 1.0)
    food_part = rng.uniform(0.45, 0.80)
    category_sales = {k: int(sales_total * food_part * v / sw) for k, v in w.items()}
    footfall_total = int(stores * rng.uniform(5000, 11000) * (1.6 if typ == "관광특구" else 1.0))
    bar_share = category_sales["호프-간이주점"] / max(1, sum(category_sales.values()))
    nfs = min(0.30, max(0.05, 0.08 + 0.25 * bar_share + rng.gauss(0, 0.02) - 0.03 * (res - 0.5)))
    return {"code": code, "name": name, "type": typ, "lat": round(lat, 6), "lng": round(lng, 6),
            "quarter": "20254", "stores": stores, "night_stores": night_stores,
            "category_sales": category_sales, "footfall_total": footfall_total,
            "footfall_21_24": int(footfall_total * nfs), "night_footfall_share": round(nfs, 4),
            "residential_ratio": round(res, 3), "noise_db_night": None, "sales_total": int(sales_total)}


def finish_sales(f, share, late=None):
    share = min(0.62, max(0.0, share))
    s21 = share * 0.82 if late is None else min(share, late)
    f["sales_21_24"] = int(f["sales_total"] * s21)
    f["sales_00_06"] = int(f["sales_total"] * (share - s21))
    f["night_sales_share"] = round((f["sales_21_24"] + f["sales_00_06"]) / max(1, f["sales_total"]), 4)
    return f


alleys = []
features_all = []
KEYS = ["code", "name", "type", "area", "district", "lat", "lng", "polygon", "quarter", "stores", "night_stores",
        "sales_total", "sales_21_24", "sales_00_06", "night_sales_share", "footfall_total",
        "footfall_21_24", "night_footfall_share", "category_sales", "residential_ratio", "noise_db_night"]
for (code, name, typ, lat, lng, share, late, total, res, bar_bias, noise) in ALLEYS:
    stores = int(min(420, max(25, total / 1.0e8)))
    nss = min(0.75, max(0.30, 0.38 + 0.6 * bar_bias + R.gauss(0, 0.04)))
    f = make_features(code, name, typ, lat, lng, stores, nss, res, R, bar_bias=bar_bias, sales_total=total)
    finish_sales(f, share, late)
    f["noise_db_night"] = noise
    feat = dict(f)
    feat["area"] = "jamsil"
    features_all.append(feat)
    a = dict(f)
    a["area"] = "jamsil"
    a["district"] = DISTRICT[code]
    rad = 0.10 + 0.10 * min(1.0, stores / 400)
    a["polygon"] = ellipse(lat, lng, rad * 1.3, rad, R.uniform(-40, 40), n=10)
    alleys.append({k: a[k] for k in KEYS})

# 서울 전체(합성) 상권 — 모델 학습용. 야간 비중 분포를 evidence 의 유형별 분위수에 맞춘다:
# 구조 점수(+잡음)의 유형 내 순위를 실제 분위수 곡선으로 옮긴다(학습 가능한 구조 + 현실적인 분포).
TYPES = [("골목상권", 0.62), ("발달상권", 0.16), ("전통시장", 0.18), ("관광특구", 0.04)]


def pick_type(rng):
    x = rng.random()
    acc = 0.0
    for t, p in TYPES:
        acc += p
        if x <= acc:
            return t
    return "골목상권"


synth = []
for i in range(700):
    typ = pick_type(R)
    stores = int(min(900, max(25, R.lognormvariate(4.6 + (0.5 if typ != "골목상권" else 0.0), 0.55))))
    nss = min(0.8, max(0.15, R.betavariate(5, 6)))
    res = min(0.95, max(0.03, R.betavariate(3, 2.6) - (0.3 if typ in ("발달상권", "관광특구") else 0)))
    lat, lng = R.uniform(37.43, 37.69), R.uniform(126.80, 127.18)
    prefix = {"골목상권": "311", "발달상권": "312", "전통시장": "313", "관광특구": "300"}[typ]
    f = make_features(f"{prefix}{5000 + i:04d}", f"합성상권{i:03d}", typ, lat, lng, stores, nss, res, R,
                      bar_bias=R.random() * 0.3)
    f["_z"] = structural_score(f) + R.gauss(0, 0.035)
    synth.append(f)
for typ, _ in TYPES:
    rows = sorted([f for f in synth if f["type"] == typ], key=lambda f: f["_z"])
    for r_, f in enumerate(rows):
        finish_sales(f, q_map((r_ + 0.5) / len(rows), typ))
for f in synth:
    f.pop("_z")
    f["area"] = None
    features_all.append(f)

# ---------------------------------------------------------------- POIs (~200)
NAMES = {
    "restaurant": [("고깃집", "한식"), ("국밥", "한식"), ("닭갈비", "한식"), ("파스타", "양식"), ("스시", "일식"),
                   ("쌀국수", "양식"), ("보쌈", "한식"), ("칼국수", "한식"), ("곱창", "한식"), ("돈카츠", "일식"),
                   ("마라탕", "중식"), ("떡볶이", "분식"), ("노포 순대국", "한식"), ("생선구이", "한식")],
    "bar": [("이자카야", "주점"), ("포차", "주점"), ("와인바", "주점"), ("하이볼바", "주점"), ("수제맥주", "호프"),
            ("막걸리집", "주점"), ("LP바", "주점"), ("통닭호프", "호프")],
    "cafe": [("로스터리", "카페"), ("커피", "카페"), ("티하우스", "카페"), ("북카페", "카페")],
    "dessert": [("베이커리", "디저트"), ("케이크", "디저트"), ("젤라또", "디저트"), ("크로플", "디저트"), ("빙수", "디저트")],
}
BRANDS = ["달빛", "골목", "호수", "별밤", "소담", "온기", "모퉁이", "한밤", "느린", "작은", "노을", "새벽", "은하",
          "단골", "오늘", "두번째", "서촌", "마중", "밤산책", "다정", "풍경", "여름", "겨울", "참"]

pois = []
tot_ns = sum(a["night_stores"] for a in alleys)
pid = 0
for a in alleys:
    n = max(3, int(round(200 * a["night_stores"] / tot_ns)))
    cs = a["category_sales"]
    tot = sum(cs.values())
    p_bar = 0.15 + 0.9 * cs["호프-간이주점"] / tot
    p_cafe = 0.10 + 0.6 * cs["커피-음료"] / tot
    p_des = 0.06 + 0.6 * cs["제과점"] / tot
    for j in range(n):
        x = R.random() * (1 + p_bar + p_cafe + p_des)
        kind = "restaurant" if x < 1 else "bar" if x < 1 + p_bar else "cafe" if x < 1 + p_bar + p_cafe else "dessert"
        label, biz = R.choice(NAMES[kind])
        brand = R.choice(BRANDS)
        pid += 1
        la, ln = geo.offset(a["lat"], a["lng"], R.gauss(0, 0.07), R.gauss(0, 0.09))
        pois.append({"id": f"OA16094-fx{pid:04d}", "name": f"{brand} {label}", "kind": kind,
                     "lat": round(la, 6), "lng": round(ln, 6), "alley_code": a["code"], "biz": biz})

# ---------------------------------------------------------------- transit
STATIONS = [   # 막차(평일/주말)는 app/data/transit.json(OA-15492) 실제 값을 옮겼다
    ("종합운동장", ["2", "9"], 37.5110, 127.0738, 5000, ("00:58", "23:58")),
    ("잠실새내", ["2"], 37.5116, 127.0863, 9000, ("00:56", "23:56")),
    ("잠실", ["2", "8"], 37.5133, 127.1001, 22000, ("00:54", "23:54")),
    ("석촌", ["8", "9"], 37.5055, 127.1069, 7000, ("00:58", "00:02")),
    ("송파나루", ["9"], 37.5103, 127.1123, 3500, ("00:54", "00:00")),
    ("한성백제", ["9"], 37.5163, 127.1162, 2500, ("00:55", "00:02")),
    ("몽촌토성", ["8"], 37.5175, 127.1123, 3000, ("00:52", "23:51")),
    ("잠실나루", ["2"], 37.5207, 127.1037, 4500, ("00:52", "23:52")),
    ("방이", ["5"], 37.5085, 127.1262, 4000, ("00:40", "23:55")),
    ("올림픽공원", ["5", "9"], 37.5162, 127.1309, 3500, ("00:58", "00:04")),
]
subway = []
for name, lines, lat, lng, peak, last in STATIONS:
    wk = gauss_curve([(8, 1.0, 1.0), (18.5, 0.95, 1.3), (22, 0.25, 1.5)], floor=0.02)
    we = gauss_curve([(14, 0.55, 3.0), (19, 0.60, 2.5), (22, 0.25, 1.5)], floor=0.02)
    if name in ("종합운동장", "올림픽공원"):
        we = gauss_curve([(15, 0.75, 3.0), (21.5, 0.55, 1.2)], floor=0.02)
    subway.append({"name": name, "lines": lines, "lat": lat, "lng": lng, "area": "jamsil",
                   "hourly": {"weekday": [int(peak * v) for v in wk], "weekend": [int(peak * v * 0.8) for v in we]},
                   "last_train": last[0], "last_train_weekend": last[1]})

bike = []
bid = 0
anchors_for_bike = [(s[2], s[3]) for s in STATIONS] + [(a["lat"], a["lng"]) for a in alleys] + \
                   [(37.5195, 127.0790), (37.5205, 127.0930), (37.5215, 127.1150), (37.5180, 127.1240)]
for (lat, lng) in anchors_for_bike:
    bid += 1
    la, ln = geo.offset(lat, lng, R.uniform(-0.12, 0.12), R.uniform(-0.12, 0.12))
    bike.append({"id": f"ST-fx{bid:03d}", "name": f"따릉이 합성대여소 {bid}", "lat": round(la, 6), "lng": round(ln, 6),
                 "area": "jamsil", "racks": R.randint(8, 20)})

# ---------------------------------------------------------------- safety
LAT_STEP = 100 / 111320.0
LNG_STEP = 100 / (111320.0 * math.cos(math.radians(37.51)))
cells: dict[tuple[int, int], int] = {}


def add_light(lat, lng, n):
    if not geo.in_bbox(lat, lng, BBOX):
        return
    if lat > 37.5245 and lng < 127.115:   # 한강 수면
        return
    k = (int((lat - BBOX[0]) / LAT_STEP), int((lng - BBOX[2]) / LNG_STEP))
    cells[k] = max(cells.get(k, 0), n)


def along(p, q, step_km=0.08):
    L = geo.dist_km(p, q)
    n = max(1, int(L / step_km))
    for i in range(n + 1):
        t = i / n
        yield p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t


MAJOR_EW = [37.5133, 37.5065, 37.5005]          # 올림픽로, 백제고분로·삼학사로 축, 가락로 축
MINOR_EW = [37.4975, 37.5030, 37.5100, 37.5165, 37.5205]
MAJOR_NS = [127.1050, 127.0860, 127.1180]       # 송파대로, 삼전·잠실새내 축, 오금로 축
MINOR_NS = [127.0620, 127.0700, 127.0780, 127.0950, 127.1120, 127.1260, 127.1320]
for la in MAJOR_EW:
    for (y, x) in along((la, BBOX[2]), (la, BBOX[3])):
        add_light(y, x, R.randint(9, 15))
for la in MINOR_EW:
    for (y, x) in along((la, BBOX[2]), (la, BBOX[3])):
        add_light(y, x, R.randint(3, 8))
for ln in MAJOR_NS:
    for (y, x) in along((BBOX[0], ln), (BBOX[1], ln)):
        add_light(y, x, R.randint(9, 15))
for ln in MINOR_NS:
    for (y, x) in along((BBOX[0], ln), (BBOX[1], ln)):
        add_light(y, x, R.randint(3, 8))
# 골목 안 어두운 길
for _ in range(500):
    add_light(R.uniform(BBOX[0], 37.523), R.uniform(BBOX[2], BBOX[3]), R.randint(1, 3))

# 산책로
lake_w = ellipse(37.5100, 127.0990, 0.30, 0.12, -20, n=28)
lake_e = ellipse(37.5084, 127.1062, 0.30, 0.12, -20, n=28)
han = [[37.5195, 127.0640], [37.5205, 127.0720], [37.5215, 127.0800], [37.5225, 127.0880], [37.5232, 127.0960],
       [37.5236, 127.1040], [37.5240, 127.1100], [37.5250, 127.1160], [37.5262, 127.1220]]
seongnae = [[37.4980, 127.1235], [37.5030, 127.1240], [37.5080, 127.1238], [37.5120, 127.1250],
            [37.5160, 127.1262], [37.5195, 127.1245], [37.5225, 127.1225], [37.5255, 127.1215]]
tancheon = [[37.4980, 127.0685], [37.5040, 127.0680], [37.5100, 127.0672], [37.5150, 127.0668], [37.5195, 127.0650]]
olympic = ellipse(37.5195, 127.1210, 0.45, 0.33, 10, n=24)
trails = [
    {"name": "석촌호수 서호 산책로", "line": lake_w + [lake_w[0]]},
    {"name": "석촌호수 동호 산책로", "line": lake_e + [lake_e[0]]},
    {"name": "한강 잠실 산책로", "line": han},
    {"name": "성내천 산책로", "line": seongnae},
    {"name": "탄천 산책로", "line": tancheon},
    {"name": "올림픽공원 둘레길", "line": olympic + [olympic[0]]},
]
for t, lo, hi in [(trails[0], 8, 13), (trails[1], 8, 13), (trails[2], 3, 7), (trails[3], 4, 8), (trails[4], 2, 5),
                  (trails[5], 4, 8)]:
    line = t["line"]
    for i in range(len(line) - 1):
        for (y, x) in along(line[i], line[i + 1]):
            add_light(y, x, R.randint(lo, hi))

streetlights = []
for (i, j), n in sorted(cells.items()):
    lat = BBOX[0] + (i + 0.5) * LAT_STEP
    lng = BBOX[2] + (j + 0.5) * LNG_STEP
    streetlights.append({"lat": round(lat, 6), "lng": round(lng, 6), "n": n})

safe_routes = [
    {"name": "석촌동 안심귀갓길", "line": [[37.5010, 127.0975], [37.5025, 127.1005], [37.5040, 127.1030], [37.5050, 127.1060]]},
    {"name": "삼전동 안심귀갓길", "line": [[37.5020, 127.0860], [37.5035, 127.0885], [37.5050, 127.0910], [37.5062, 127.0935]]},
    {"name": "송파1동 안심귀갓길", "line": [[37.5050, 127.1130], [37.5062, 127.1150], [37.5075, 127.1170], [37.5090, 127.1185]]},
    {"name": "방이2동 안심귀갓길", "line": [[37.5100, 127.1200], [37.5115, 127.1220], [37.5130, 127.1240]]},
]
toilets = [{"lat": s[2] + 0.0004, "lng": s[3] - 0.0003, "name": f"{s[0]}역 화장실"} for s in STATIONS[:6]] + [
    {"lat": 37.5108, "lng": 127.0960, "name": "석촌호수 서호 공중화장실"},
    {"lat": 37.5078, "lng": 127.1090, "name": "석촌호수 동호 공중화장실"},
    {"lat": 37.5185, "lng": 127.0820, "name": "잠실한강공원 화장실"},
    {"lat": 37.5215, "lng": 127.1180, "name": "올림픽공원 평화의문 화장실"},
    {"lat": 37.5170, "lng": 127.1250, "name": "올림픽공원 남2문 화장실"},
    {"lat": 37.5150, "lng": 127.0710, "name": "종합운동장 공중화장실"},
]
water = [{"lat": 37.5112, "lng": 127.0975}, {"lat": 37.5070, "lng": 127.1075}, {"lat": 37.5190, "lng": 127.0835},
         {"lat": 37.5200, "lng": 127.1190}, {"lat": 37.5160, "lng": 127.1240}, {"lat": 37.5225, "lng": 127.0900},
         {"lat": 37.5045, "lng": 127.1238}, {"lat": 37.5145, "lng": 127.0700}]
bins = []
for s in STATIONS:
    for _ in range(3):
        la, ln = geo.offset(s[2], s[3], R.uniform(-0.08, 0.08), R.uniform(-0.08, 0.08))
        bins.append({"lat": round(la, 6), "lng": round(ln, 6)})
for la in MAJOR_EW:
    for x in [127.065, 127.080, 127.095, 127.110, 127.125]:
        bins.append({"lat": la, "lng": round(x + R.uniform(-0.002, 0.002), 6)})
for (y, x) in lake_w[::7] + lake_e[::7]:
    bins.append({"lat": y, "lng": x})
lockers = [{"lat": s[2] + 0.0002, "lng": s[3] + 0.0002, "station": s[0]} for s in STATIONS if s[0] in
           ("종합운동장", "잠실새내", "잠실", "석촌", "몽촌토성")]

safety = {"streetlights": streetlights, "safe_routes": safe_routes, "toilets": toilets, "water": water,
          "bins": bins, "lockers": lockers, "trails": trails}

# ---------------------------------------------------------------- events (sample)
events = [
    {"id": "ev-001", "title": "[샘플] 잠실 주경기장 K-POP 콘서트", "kind": "concert", "venue_code": "POI109",
     "venue_name": "잠실종합운동장", "area": "jamsil", "start": "2026-12-12T18:00:00+09:00",
     "end": "2026-12-12T21:30:00+09:00", "expected_attendance": 45000, "source": "sample"},
    {"id": "ev-002", "title": "[샘플] KSPO DOME 연말 콘서트", "kind": "concert", "venue_code": "POI127",
     "venue_name": "올림픽공원", "area": "jamsil", "start": "2026-12-19T19:00:00+09:00",
     "end": "2026-12-19T21:40:00+09:00", "expected_attendance": 15000, "source": "sample"},
    {"id": "ev-003", "title": "[샘플] 석촌호수 크리스마스 빛 축제", "kind": "festival", "venue_code": "POI120",
     "venue_name": "잠실롯데타워·석촌호수", "area": "jamsil", "start": "2026-12-24T17:00:00+09:00",
     "end": "2026-12-24T22:00:00+09:00", "expected_attendance": 30000, "source": "sample"},
    {"id": "ev-004", "title": "[샘플] 잠실실내체육관 농구 올스타전", "kind": "baseball", "venue_code": "POI109",
     "venue_name": "잠실종합운동장", "area": "jamsil", "start": "2026-12-27T17:00:00+09:00",
     "end": "2026-12-27T19:30:00+09:00", "expected_attendance": 11000, "source": "sample"},
]

# ---------------------------------------------------------------- od_demand (22~02시 귀가 목적지, 추정)
OD = [
    ("송파구", 37.5048, 127.1144, 0.13), ("강동구", 37.5301, 127.1238, 0.08), ("강남구", 37.5172, 127.0473, 0.08),
    ("서초구", 37.4837, 127.0324, 0.05), ("광진구", 37.5385, 127.0823, 0.05), ("성동구", 37.5634, 127.0369, 0.03),
    ("강서구", 37.5600, 126.8250, 0.05), ("마포구", 37.5663, 126.9019, 0.04), ("관악구", 37.4784, 126.9516, 0.04),
    ("동작구", 37.5124, 126.9393, 0.03), ("노원구", 37.6542, 127.0568, 0.04), ("중랑구", 37.6063, 127.0925, 0.03),
    ("동대문구", 37.5744, 127.0396, 0.02), ("영등포구", 37.5264, 126.8962, 0.03), ("양천구", 37.5170, 126.8665, 0.02),
    ("구로구", 37.4954, 126.8874, 0.02), ("은평구", 37.6027, 126.9291, 0.02), ("하남시", 37.5393, 127.2149, 0.05),
    ("성남시 분당구", 37.3827, 127.1189, 0.07), ("용인시", 37.2410, 127.1776, 0.03), ("수원시", 37.2636, 127.0286, 0.02),
    ("구리시", 37.5943, 127.1296, 0.02), ("남양주시", 37.6360, 127.2165, 0.02), ("고양시", 37.6584, 126.8320, 0.02),
    ("인천광역시", 37.4563, 126.7052, 0.01),
]
s = sum(x[3] for x in OD)
od_demand = {"jamsil": [{"dest": d, "lat": la, "lng": ln, "share": round(sh / s, 4)} for d, la, ln, sh in OD]}

sources = [
    {"file": "*.json (engine/fixtures)", "datasets": [], "method": NOTE + ". 실제 데이터가 app/data/에 생기면 그것을 쓴다.",
     "built_at": "2026-11-24", "synthetic": True}
]

meta = {"synthetic": True, "note": NOTE, "seed": 2026, "area": "jamsil",
        "counts": {"places": len(places), "alleys": len(alleys), "alley_features_all": len(features_all),
                   "pois": len(pois), "subway": len(subway), "bike": len(bike),
                   "streetlight_cells": len(streetlights), "events": len(events)},
        "generator": "engine/fixtures/_build_fixtures.py"}

for name, obj in [("areas", AREAS), ("places", places), ("alleys", alleys), ("alley_features_all", features_all),
                  ("pois", pois), ("transit", {"subway": subway, "bike": bike}), ("safety", safety),
                  ("hourly_profiles", profiles), ("events", events), ("od_demand", od_demand),
                  ("sources", sources)]:
    dump(name, obj)
with (HERE / "_meta.json").open("w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=1)
print(json.dumps(meta["counts"], ensure_ascii=False))
