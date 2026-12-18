"""자체 지하철 길찾기 (#324): ODsay 가 막혀도(하루 한도 429·키 없음) 귀가 지하철 경로를 낸다.

출력은 server/transit_route.parse 와 같은 모양({"paths":[{total_min, fare_won, sections:[...]}]})이라
engine/transit_route.apply → home_plan.route.sections · farhome.chain_binding · leg_geometry 가 그대로 쓴다.
경로마다 source="local" 이 붙는다.

그래프 만드는 법
- 역 좌표: data/stations_seoul.json(서울 전 역 374곳, 일부 경기 역 포함) → data/transit.json(시연 지역 역) 순서로
  이름(괄호·'역' 뺀 것)으로 찾는다. 자료에 없는 수도권 바깥 몇 역(경인선 송내~인천, 7호선 상동~부평구청)은
  EXTRA_COORDS 에 대략 좌표(±200m)를 둔다.
- 노선 순서: 자료의 station_ids 는 노선마다 번호 체계가 달라(코레일 1xxx 는 순서가 아니고 1호선 이름에 경의중앙
  역이 섞여 있다) 순서로 쓸 수 없다. 그래서 LINES 에 공개 노선도의 역 순서를 이름으로 적었다(지선은 별도 구간).
  좌표를 못 찾는 역은 구간에서 빠지고 앞뒤 역이 바로 이어진다.
- 시간: 역 사이 = 정차 1.3분 + 직선거리 km × 0.8분, 최소 1.5분. 카카오 대중교통 응답의 일반열차 구간 62개(2026-12-18)에
  맞췄다(평균 오차 2.9분 → 1.5분, 전에는 10~20% 짧게 냈다).
  환승 = 같은 이름 역의 다른 노선(이수=총신대입구 포함)으로 TRANSFER_WALK_MIN 걷기 + TRANSFER_WAIT_MIN 대기
  (고를 때만 TRANSFER_PENALTY_MIN 을 더해 환승 많은 경로를 덜 고른다).
  처음·끝 도보 = 출발지에서 가까운 역 ORIGIN_K 곳·집에서 가까운 역 DEST_K 곳까지 직선 × 1.3, 4.8km/h(geo.walk_minutes).
- 요금: 교통카드 기본 1,550원(10km까지) + 50km까지 5km마다 100원 + 그 뒤 8km마다 100원.
남는 근사: 도보는 직선 보정, 역 사이 시간은 거리 공식(시간표가 아님), 급행은 없다.
"""
from __future__ import annotations

import heapq
import math
import re
from typing import Iterable

from . import data, geo, subway_tracks

ORIGIN_K = 3
DEST_K = 3
WALK_MAX_KM = 2.0          # 이보다 먼 역은 첫·끝 도보 후보로 보지 않는다
HOME_MAX_KM = 3.0          # 집에서 가장 가까운 역이 이보다 멀면 경로를 내지 않는다(근사로)
TRANSFER_WALK_MIN = 3.0
TRANSFER_WAIT_MIN = 2.0
TRANSFER_PENALTY_MIN = 2.5   # 길찾기에서만 더하는 환승 기피 가중치(소요 시간에는 넣지 않는다)
HOP_DWELL_MIN = 1.3         # 카카오 대중교통 일반열차 62구간에 맞춘 값(#495): 분 = 1.31 × 정거장 + 0.78 × 직선 km
HOP_MIN_PER_KM = 0.8
HOP_FLOOR_MIN = 1.5
MAX_PATHS = 3
ALT_MAX_RATIO = 1.3        # 대안은 가장 빠른 길의 1.3배 + 10분 안, 처음·마지막 도보가 15분(또는 가장 빠른 길 + 5분) 안, 환승은 1번 더까지
ALT_SLACK_MIN = 10
ALT_END_WALK_MIN = 15
BASE_FARE = 1550

# 노선 표시 이름(ODsay lane.name 꼴) → 구간 목록(역 이름 순서)
LINES: dict[str, list[list[str]]] = {
    "수도권 1호선": [
        ["망월사", "도봉산", "도봉", "방학", "창동", "녹천", "월계", "광운대", "석계", "신이문", "외대앞", "회기", "청량리",
         "제기동", "신설동", "동묘앞", "동대문", "종로5가", "종로3가", "종각", "시청", "서울", "남영", "용산", "노량진",
         "대방", "신길", "영등포", "신도림", "구로"],
        ["구로", "구일", "개봉", "오류동", "온수", "역곡", "소사", "부천", "중동", "송내", "부개", "부평", "백운", "동암",
         "간석", "주안", "도화", "제물포", "도원", "동인천", "인천"],
        ["구로", "가산디지털단지", "독산", "금천구청", "석수", "관악", "안양", "명학", "금정", "군포", "당정", "의왕",
         "성균관대", "화서", "수원", "세류", "병점"],
        ["금천구청", "광명"],
    ],
    "수도권 2호선": [
        ["시청", "을지로입구", "을지로3가", "을지로4가", "동대문역사문화공원", "신당", "상왕십리", "왕십리", "한양대", "뚝섬",
         "성수", "건대입구", "구의", "강변", "잠실나루", "잠실", "잠실새내", "종합운동장", "삼성", "선릉", "역삼", "강남",
         "교대", "서초", "방배", "사당", "낙성대", "서울대입구", "봉천", "신림", "신대방", "구로디지털단지", "대림", "신도림",
         "문래", "영등포구청", "당산", "합정", "홍대입구", "신촌", "이대", "아현", "충정로", "시청"],
    ],
    # 2호선 지선은 본선과 따로 다니는 열차라(성수·신도림에서 갈아탄다, #495) 다른 노선으로 둔다. 이름의 "2호선"으로 색은 같다.
    "수도권 2호선(성수지선)": [["성수", "용답", "신답", "용두", "신설동"]],
    "수도권 2호선(신정지선)": [["신도림", "도림천", "양천구청", "신정네거리", "까치산"]],
    "수도권 3호선": [
        ["대화", "주엽", "정발산", "마두", "백석", "대곡", "화정", "원당", "원흥", "삼송", "지축", "구파발", "연신내", "불광",
         "녹번", "홍제", "무악재", "독립문", "경복궁", "안국", "종로3가", "을지로3가", "충무로", "동대입구", "약수", "금호",
         "옥수", "압구정", "신사", "잠원", "고속터미널", "교대", "남부터미널", "양재", "매봉", "도곡", "대치", "학여울",
         "대청", "일원", "수서", "가락시장", "경찰병원", "오금"],
    ],
    "수도권 4호선": [
        ["별내별가람", "불암산", "상계", "노원", "창동", "쌍문", "수유", "미아", "미아사거리", "길음", "성신여대입구",
         "한성대입구", "혜화", "동대문", "동대문역사문화공원", "충무로", "명동", "회현", "서울", "숙대입구", "삼각지", "신용산",
         "이촌", "동작", "총신대입구", "사당", "남태령", "선바위", "경마공원", "대공원", "과천", "정부과천청사"],
    ],
    "수도권 5호선": [
        ["방화", "개화산", "김포공항", "송정", "마곡", "발산", "우장산", "화곡", "까치산", "신정", "목동", "오목교", "양평",
         "영등포구청", "영등포시장", "신길", "여의도", "여의나루", "마포", "공덕", "애오개", "충정로", "서대문", "광화문",
         "종로3가", "을지로4가", "동대문역사문화공원", "청구", "신금호", "행당", "왕십리", "마장", "답십리", "장한평", "군자",
         "아차산", "광나루", "천호", "강동", "길동", "굽은다리", "명일", "고덕", "상일동", "강일"],
        ["강동", "둔촌동", "올림픽공원", "방이", "오금", "개롱", "거여", "마천"],
    ],
    "수도권 6호선": [
        ["응암", "역촌", "불광", "독바위", "연신내", "구산", "응암"],
        ["응암", "새절", "증산", "디지털미디어시티", "월드컵경기장", "마포구청", "망원", "합정", "상수", "광흥창", "대흥",
         "공덕", "효창공원앞", "삼각지", "녹사평", "이태원", "한강진", "버티고개", "약수", "청구", "신당", "동묘앞", "창신",
         "보문", "안암", "고려대", "월곡", "상월곡", "돌곶이", "석계", "태릉입구", "화랑대", "봉화산", "신내"],
    ],
    "수도권 7호선": [
        ["장암", "도봉산", "수락산", "마들", "노원", "중계", "하계", "공릉", "태릉입구", "먹골", "중화", "상봉", "면목",
         "사가정", "용마산", "중곡", "군자", "어린이대공원", "건대입구", "자양", "청담", "강남구청", "학동", "논현",
         "반포", "고속터미널", "내방", "이수", "남성", "숭실대입구", "상도", "장승배기", "신대방삼거리", "보라매", "신풍",
         "대림", "남구로", "가산디지털단지", "철산", "광명사거리", "천왕", "온수", "까치울", "부천종합운동장", "춘의",
         "신중동", "부천시청", "상동", "삼산체육관", "굴포천", "부평구청", "산곡", "석남"],
    ],
    "수도권 8호선": [
        ["별내", "다산", "동구릉", "구리", "장자호수공원", "암사역사공원", "암사", "천호", "강동구청", "몽촌토성", "잠실",
         "석촌", "송파", "가락시장", "문정", "장지", "복정", "남위례", "산성", "남한산성입구", "단대오거리", "신흥", "수진",
         "모란"],
    ],
    "수도권 9호선": [
        ["개화", "김포공항", "공항시장", "신방화", "마곡나루", "양천향교", "가양", "증미", "등촌", "염창", "신목동", "선유도",
         "당산", "국회의사당", "여의도", "샛강", "노량진", "노들", "흑석", "동작", "구반포", "신반포", "고속터미널", "사평",
         "신논현", "언주", "선정릉", "삼성중앙", "봉은사", "종합운동장", "삼전", "석촌고분", "석촌", "송파나루", "한성백제",
         "올림픽공원", "둔촌오륜", "중앙보훈병원"],
    ],
    "경의중앙선": [
        ["야당", "탄현", "일산", "풍산", "백마", "곡산", "대곡", "능곡", "행신", "강매", "화전", "수색", "디지털미디어시티",
         "가좌", "홍대입구", "서강대", "공덕", "효창공원앞", "용산", "이촌", "서빙고", "한남", "옥수", "응봉", "왕십리",
         "청량리", "회기", "중랑", "상봉", "망우", "양원", "구리", "도농"],
        ["가좌", "서울"],          # 경의선 신촌역은 2호선 신촌역과 다른 역(환승 아님)이라 뺀다
    ],
    "공항철도": [["서울", "공덕", "홍대입구", "디지털미디어시티", "마곡나루", "김포공항"]],
    "수인분당선": [
        ["청량리", "왕십리", "서울숲", "압구정로데오", "강남구청", "선정릉", "선릉", "한티", "도곡", "구룡", "개포동",
         "대모산입구", "수서", "복정", "가천대", "태평", "모란", "야탑", "이매", "서현", "수내", "정자", "미금", "오리",
         "죽전", "보정", "구성", "신갈", "기흥", "상갈", "청명", "영통", "망포", "매탄권선", "수원시청", "매교", "수원"],
    ],
    "신분당선": [["신사", "논현", "신논현", "강남", "양재", "양재시민의숲", "청계산입구", "판교", "정자", "미금", "동천", "수지구청", "성복", "상현", "광교중앙", "광교"]],
    "우이신설선": [
        ["북한산우이", "솔밭공원", "4.19민주묘지", "가오리", "화계", "삼양", "삼양사거리", "솔샘", "북한산보국문", "정릉",
         "성신여대입구", "보문", "신설동"],
    ],
    "신림선": [
        ["샛강", "대방", "서울지방병무청", "보라매", "보라매공원", "보라매병원", "당곡", "신림", "서원", "서울대벤처타운",
         "관악산"],
    ],
    "서해선": [["김포공항", "원종", "부천종합운동장", "소사", "소새울", "시흥대야", "신천"]],
    "경춘선": [["상봉", "망우", "신내", "갈매", "별내", "퇴계원", "사릉"]],
    "김포골드라인": [["김포공항", "고촌"]],
}
SUBWAY_CODE = {f"수도권 {n}호선": n for n in range(1, 10)}
SUBWAY_CODE.update({"수도권 2호선(성수지선)": 2, "수도권 2호선(신정지선)": 2})
SUBWAY_CODE.update({"공항철도": 101, "경의중앙선": 104, "경춘선": 108, "신분당선": 109, "우이신설선": 113,
                    "서해선": 114, "김포골드라인": 115, "수인분당선": 116, "신림선": 117})
ALIASES = [("이수", "총신대입구")]
# 각 분기역에서 서로 직통 운행하지 않는 두 지선의 첫 역. 공통 구간과 각 지선 사이는 직통이다.
BRANCHES = {
    ("구로", "수도권 1호선"): {"구일", "가산디지털단지"},
    ("금천구청", "수도권 1호선"): {"석수", "광명"},
    ("강동", "수도권 5호선"): {"길동", "둔촌동"},
    ("가좌", "경의중앙선"): {"홍대입구", "서울"},
}
RENAMED = {"자양": "뚝섬유원지"}      # 새 역 이름 → 자료(stations_seoul)에 남은 옛 이름(2025 7호선 뚝섬유원지 → 자양)
# 방면(#495): 구간 [뒤 끝 방면, 앞 끝 방면]. 없으면 그 구간 양 끝 역. 고리(2호선 본선·6호선 응암)는 다음 역 이름.
# 자료가 수도권 일부까지만 있어 끝 역이 실제 종착과 다른 구간은 실제 종착(열차 행선지)으로 적는다.
TERMINALS: dict[tuple[str, int], tuple[str, str]] = {
    ("수도권 1호선", 0): ("소요산", "인천·신창"), ("수도권 1호선", 1): ("소요산", "인천"),
    ("수도권 1호선", 2): ("소요산", "신창"), ("수도권 1호선", 3): ("금천구청", "광명"),
    ("수도권 4호선", 0): ("진접", "오이도"), ("수도권 5호선", 0): ("방화", "하남검단산"), ("수도권 5호선", 1): ("방화", "마천"),
    ("수도권 7호선", 0): ("장암", "석남"), ("경의중앙선", 0): ("문산", "용문"), ("경의중앙선", 1): ("문산", "서울"),
    ("공항철도", 0): ("서울", "인천공항2터미널"), ("수인분당선", 0): ("청량리", "인천"), ("서해선", 0): ("일산", "원시"),
    ("경춘선", 0): ("청량리", "춘천"), ("김포골드라인", 0): ("김포공항", "양촌"),
}     # 같은 역, 노선마다 다른 이름 → 환승으로 잇는다
# 자료(stations_seoul·transit)에 없는 수도권 바깥 역의 대략 좌표
EXTRA_COORDS = {
    "송내": (37.4876, 126.7535), "부개": (37.4888, 126.7406), "부평": (37.4895, 126.7245), "백운": (37.4835, 126.7076),
    "동암": (37.4711, 126.7026), "간석": (37.4649, 126.6934), "주안": (37.4649, 126.6802), "도화": (37.4661, 126.6684),
    "제물포": (37.4667, 126.6567), "도원": (37.4688, 126.6428), "동인천": (37.4753, 126.6328),
    "인천": (37.4762, 126.6168), "상동": (37.5057, 126.7531), "삼산체육관": (37.5065, 126.7420),
    "굴포천": (37.5068, 126.7317), "부평구청": (37.5081, 126.7206),
    "산곡": (37.5084, 126.7030), "석남": (37.5064, 126.6763), "대화": (37.6762, 126.7474),
    # 수원·분당 방면(1호선 안양~병점, 수인분당선 이매~수원, 신분당선 판교~광교, #433)
    "안양": (37.4016, 126.9227), "명학": (37.3846, 126.9355), "금정": (37.3722, 126.9435), "군포": (37.3536, 126.9487),
    "당정": (37.3446, 126.9482), "의왕": (37.3207, 126.9482), "성균관대": (37.3003, 126.9708),
    "화서": (37.2845, 126.9896), "수원": (37.2661, 127.0001), "세류": (37.2504, 127.0145), "병점": (37.2067, 127.0332),
    "매교": (37.2658, 127.0148), "수원시청": (37.2623, 127.0307), "매탄권선": (37.2535, 127.0407),
    "망포": (37.2458, 127.0577), "영통": (37.2511, 127.0711), "청명": (37.2595, 127.0791), "상갈": (37.2619, 127.1086),
    "기흥": (37.2757, 127.1157), "신갈": (37.2852, 127.1115), "구성": (37.2995, 127.1056), "보정": (37.3128, 127.1087),
    "죽전": (37.3253, 127.1075), "오리": (37.3396, 127.1087), "미금": (37.3503, 127.1090), "정자": (37.3669, 127.1081),
    "수내": (37.3783, 127.1142), "서현": (37.3846, 127.1238), "이매": (37.3957, 127.1280),
    "판교": (37.3948, 127.1112), "동천": (37.3377, 127.1160), "수지구청": (37.3217, 127.0950),
    "성복": (37.3125, 127.0802), "상현": (37.2975, 127.0690), "광교중앙": (37.2889, 127.0449), "광교": (37.3022, 127.0447),
}


def _key(name) -> str:
    return re.sub(r"\(.*?\)|역$", "", str(name or "")).strip()


_G: dict = {}


def _coords() -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for s in list(data.seoul_stations() or []) + list((data.transit() or {}).get("subway") or []):
        k = _key(s.get("name"))
        if k and k not in out and s.get("lat") is not None and s.get("lng") is not None:
            out[k] = (float(s["lat"]), float(s["lng"]))
    for k, v in EXTRA_COORDS.items():
        out.setdefault(k, v)
    for new, old in RENAMED.items():
        if old in out:
            out.setdefault(new, out[old])
    return out


def hop_minutes(km: float) -> float:
    return max(HOP_FLOOR_MIN, HOP_DWELL_MIN + km * HOP_MIN_PER_KM)


def _norm_line(name) -> str:
    n = re.sub(r"\(.*?\)|^(수도권|서울)|급행|일반|직행|\s+", "", str(name or ""))
    return re.sub(r"선$", "", n)


def lines_of(name) -> list[str]:
    """'9호선(급행)'·'우이신설'·'수도권 1호선' 같은 노선 이름 → LINES 의 키들(2호선은 본선·지선). 모르면 []."""
    n = _norm_line(name)
    return [k for k in LINES if _norm_line(k) == n] if n else []


def direction(line, stations: list) -> str | None:
    """이 노선을 stations(탄 역 → 내린 역, 중간 역은 있어도 없어도 된다) 순서로 탈 때의 방면(열차 행선지). 모르면 None.

    마지막 두 역이 놓인 구간과 방향으로 정한다(1호선 구일→창동처럼 구간을 넘어가도 내리는 쪽 기준). 급행처럼 중간 역이 빠져도
    같은 구간 안의 순서로 본다."""
    names = [_key(x) for x in stations or [] if _key(x)]
    lns = lines_of(line)
    if not lns or len(names) < 2:
        return None
    a, b = names[-2], names[-1]
    for ln in lns:
        for i, seg in enumerate(LINES[ln]):
            for j in range(len(seg) - 1):
                for x, y, fwd in ((seg[j], seg[j + 1], True), (seg[j + 1], seg[j], False)):
                    if (x, y) == (a, b):
                        if seg[0] == seg[-1]:
                            return _next_on_loop(seg, names, fwd)
                        return TERMINALS.get((ln, i), (seg[0], seg[-1]))[1 if fwd else 0]
    for ln in lns:                                      # 급행: 이웃하지 않은 두 역
        for i, seg in enumerate(LINES[ln]):
            if a in seg and b in seg and seg[0] != seg[-1]:
                fwd = seg.index(b) > seg.index(a)
                return TERMINALS.get((ln, i), (seg[0], seg[-1]))[1 if fwd else 0]
    return None


def _next_on_loop(seg: list, names: list, fwd: bool) -> str:
    """고리 노선은 행선지 대신 탄 역 다음 역을 방면으로 쓴다(2호선 역 안내판과 같은 꼴)."""
    ring = seg[:-1]
    if names[0] in ring:
        k = ring.index(names[0])
        return ring[(k + (1 if fwd else -1)) % len(ring)]
    return names[1]


def graph() -> dict:
    """{"coords": 역→좌표, "adj": (역,노선)→[(이웃,분,km)], "lines": 역→{노선}, "missing": [(노선, 역)]}."""
    fp = (data.fingerprint("transit"), data.fingerprint("stations_seoul"))
    if _G.get("fp") == fp:
        return _G
    co = _coords()
    adj: dict[tuple[str, str], list] = {}
    at: dict[str, set] = {}
    missing = []
    for line, segs in LINES.items():
        for seg in segs:
            seq = []
            for n in seg:
                if n in co:
                    seq.append(n)
                else:
                    missing.append((line, n))
            for a, b in zip(seq, seq[1:]):
                if a == b:
                    continue
                km = geo.dist_km(co[a], co[b])
                m = hop_minutes(km)
                adj.setdefault((a, line), []).append(((b, line), m, km))
                if not (line == "수도권 6호선" and seg[0] == seg[-1]):  # 응암순환은 역촌→불광→…→구산 단방향
                    adj.setdefault((b, line), []).append(((a, line), m, km))
            for n in seq:
                at.setdefault(n, set()).add(line)
    for a, b in ALIASES:
        if a in at and b in at:
            for la in at[a]:
                for lb in at[b]:
                    adj.setdefault((a, la), []).append(((b, lb), None, 0.0))
                    adj.setdefault((b, lb), []).append(((a, la), None, 0.0))
    _G.clear()
    _G.update(fp=fp, coords=co, adj=adj, lines=at, missing=missing)
    return _G


def coverage() -> dict:
    g = graph()
    per = {ln: len({n for (n, l2) in g["adj"] if l2 == ln}) for ln in LINES}
    return {"stations": len(g["lines"]), "lines": per, "missing": g["missing"]}


def _near(p, k: int, max_km: float) -> list[tuple[str, float]]:
    g = graph()
    ds = sorted((geo.dist_km(p, g["coords"][n]), n) for n in g["lines"])
    return [(n, d) for d, n in ds[:k] if d <= max_km]


def _branch_transfer(node: tuple, incoming: str, outgoing: str) -> bool:
    arms = BRANCHES.get(node, ())
    return incoming in arms and outgoing in arms and incoming != outgoing


def _dijkstra(starts: Iterable[tuple[tuple, float]], ban: frozenset = frozenset()) -> tuple[dict, dict]:
    """ban: 쓰지 않을 노선(대안 경로를 찾을 때 가장 빠른 길의 노선을 하나씩 뺀다)."""
    g = graph()
    dist: dict = {}
    prev: dict = {}
    pq = []
    transfer = TRANSFER_WALK_MIN + TRANSFER_WAIT_MIN + TRANSFER_PENALTY_MIN
    for node, c in starts:
        if node[1] in ban:
            continue
        state = (node, "")
        if c < dist.get(state, math.inf):
            dist[state] = c
            prev[state] = None
            heapq.heappush(pq, (c, state))
    while pq:
        c, state = heapq.heappop(pq)
        if c > dist.get(state, math.inf):
            continue
        u, incoming = state
        nbrs = list(g["adj"].get(u, []))
        for l2 in g["lines"].get(u[0], ()):          # 같은 역 다른 노선으로 환승
            if l2 != u[1]:
                nbrs.append(((u[0], l2), None, 0.0))
        for v, m, _ in nbrs:
            if v[1] in ban or v[0] == incoming:
                continue
            # 분기역 진입 방향별로 비용이 다르다. 이웃 역에서도 직전 역을 기억해 한 정거장 왕복으로 환승을 피하지 못하게 한다.
            via = u[0] if m is not None and (u in BRANCHES or v in BRANCHES) else ""
            nxt = (v, via)
            w = transfer if m is None else m
            if incoming and _branch_transfer(u, incoming, v[0]):
                w += transfer
            if c + w < dist.get(nxt, math.inf):
                dist[nxt] = c + w
                prev[nxt] = state
                heapq.heappush(pq, (c + w, nxt))
    return dist, prev


def fare(km: float) -> int:
    extra = 0
    if km > 10:
        extra += math.ceil((min(km, 50) - 10) / 5)
    if km > 50:
        extra += math.ceil((km - 50) / 8)
    return BASE_FARE + 100 * extra


def _walk(a, b) -> dict:
    km = geo.walk_km(a, b)
    return {"mode": "walk", "minutes": round(geo.walk_minutes(a, b), 1), "distance_m": round(km * 1000)}


def _build(nodes: list[tuple], origin, home, co) -> dict:
    g = graph()
    secs = [_walk(origin, co[nodes[0][0]])]
    rides: list[list[tuple]] = [[nodes[0]]]
    for u, v in zip(nodes, nodes[1:]):
        if v[1] == u[1] and v[0] != u[0]:
            if len(rides[-1]) >= 2 and _branch_transfer(u, rides[-1][-2][0], v[0]):
                rides.append([u])
            rides[-1].append(v)
        else:
            rides.append([v])                          # 환승(같은 역 또는 이수↔총신대입구)
    rides = [r for r in rides if len(r) >= 2]
    ride_km = 0.0
    for i, r in enumerate(rides):
        if i:
            secs.append({"mode": "walk", "minutes": TRANSFER_WALK_MIN, "distance_m": 150.0})
        line = r[0][1]
        km = sum(geo.dist_km(co[a[0]], co[b[0]]) for a, b in zip(r, r[1:]))
        mins = sum(hop_minutes(geo.dist_km(co[a[0]], co[b[0]])) for a, b in zip(r, r[1:]))
        ride_km += km
        sec = {"mode": "subway", "minutes": round(mins, 1), "distance_m": round(km * 1000),
               "lines": [line], "start": r[0][0], "end": r[-1][0], "stations": len(r) - 1,
               "subway_code": SUBWAY_CODE.get(line), "direction": direction(line, [n for n, _ in r]),
               "path": [[co[n][0], co[n][1]] for n, _ in r]}
        subway_tracks.enrich_section(sec, source="local")
        secs.append(sec)
    if not rides:
        return {}
    secs.append(_walk(co[rides[-1][-1][0]], home))
    waits = TRANSFER_WAIT_MIN * (len(rides) - 1)
    total = round(sum(float(s["minutes"]) for s in secs) + waits)
    del g
    return {"total_min": float(total), "fare_won": fare(ride_km), "bus_transfers": 0,
            "subway_transfers": len(rides) - 1, "first": rides[0][0][0], "last": rides[-1][-1][0],
            "sections": secs, "source": "local"}


def route(origin, home, depart=None) -> dict | None:
    """origin/home=(lat,lng) → {"paths":[...]} (server.transit_route.parse 모양, source=local) 또는 None.

    집 근처 HOME_MAX_KM 안에 역이 없거나 출발지 근처 WALK_MAX_KM 안에 역이 없으면 None(근사로)."""
    g = graph()
    co = g["coords"]
    o = (float(origin[0]), float(origin[1]))
    h = (float(home[0]), float(home[1]))
    src = _near(o, ORIGIN_K, WALK_MAX_KM) or _near(o, 1, HOME_MAX_KM)
    dst = _near(h, DEST_K, WALK_MAX_KM) or _near(h, 1, HOME_MAX_KM)
    if not src or not dst:
        return None
    if geo.dist_km(o, h) < 1.0:
        return None                                    # 걸어갈 거리: 지하철 경로를 지어내지 않는다
    starts = [((n, ln), geo.walk_minutes(o, co[n])) for n, _ in src for ln in g["lines"][n]]
    out, seen = [], set()

    def collect(ban: frozenset) -> list[dict]:
        dist, prev = _dijkstra(starts, ban)
        cands = []
        for n, _ in dst:
            best = min(((c, state) for state, c in dist.items() if state[0][0] == n), default=None)
            if best is not None:
                cands.append((best[0] + geo.walk_minutes(co[n], h), best[1]))
        got = []
        for _, end in sorted(cands):
            nodes, u = [], end
            while u is not None:
                nodes.append(u[0])
                u = prev[u]
            nodes.reverse()
            p = _build(nodes, o, h, co)
            if not p:
                continue
            sig = tuple((s.get("lines") or [None])[0] for s in p["sections"] if s["mode"] == "subway") + (p["last"],)
            if sig in seen:
                continue
            seen.add(sig)
            got.append(p)
        return got

    out = collect(frozenset())
    if not out:
        return None
    best = min(out, key=lambda p: p["total_min"])
    used = []                                           # 대안(#495): 가장 빠른 길의 노선을 하나씩 빼고 다시 찾는다
    for s in best["sections"]:
        if s["mode"] == "subway" and s["lines"][0] not in used:
            used.append(s["lines"][0])
    for ln in used:
        out += collect(frozenset([ln]))
    def ok(p) -> bool:
        if p is best:
            return True
        walks = [float(p["sections"][i]["minutes"]) for i in (0, -1)]
        lim = [max(ALT_END_WALK_MIN, float(best["sections"][i]["minutes"]) + 5) for i in (0, -1)]
        return (p["total_min"] <= best["total_min"] * ALT_MAX_RATIO + ALT_SLACK_MIN and walks[0] <= lim[0]
                and walks[1] <= lim[1] and p["subway_transfers"] <= best["subway_transfers"] + 1)
    keep = [p for p in out if ok(p)]
    keep.sort(key=lambda p: (p["total_min"], sum(float(x["minutes"]) for x in p["sections"] if x["mode"] == "walk")))
    return {"paths": keep[:MAX_PATHS], "source": "local"}
