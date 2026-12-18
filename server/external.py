"""O9 외부 데이터 어댑터 (SPEC-v2 §2 O9).

각 어댑터는 환경변수 키가 있을 때만 외부 API 를 부르고, 없거나 실패하면 저장 데이터·샘플로 대체하며
응답에 `"fallback": true` 와 이유를 넣는다. 공통 규칙:
- 타임아웃 5초(EXTERNAL_TIMEOUT_SEC), 성공 응답은 10분 메모리 캐시(EXTERNAL_CACHE_TTL_SEC), 실패는 60초 캐시
- 키 값은 응답·로그에 절대 넣지 않는다(`/api/external/status` 는 설정 여부만 true/false)
- 응답 형식이 문서와 다를 수 있는 호출은 함수 하나(`_kopis_list`, `_kopis_detail`, `_kopis_facility`, `_kopis_boxoffice`, `_kma_items`,
  `_kto_items`, `_subway_items`)에 가둬 두었다. 형식이 바뀌면 그 함수만 고친다.

어댑터
① 공연 목록 서울시 문화행사 정보(server/culture.py) SEOUL_API_KEY → /api/external/events (KOPIS 는 사업자등록이 필요해 `KOPIS_LIVE=1` 일 때만)
② 기상청 단기예보(공공데이터포털 15084084)          DATA_GO_KR_KEY       → /api/external/weather
③ 한국관광공사 관광지 집중률 예측                   DATA_GO_KR_KEY       → /api/external/crowd
④ 서울시 지하철 실시간 도착정보                     SEOUL_SUBWAY_API_KEY → /api/external/subway (30초 캐시)
⑤ 서울특별시_버스도착정보조회 서비스(공공데이터포털 15000314) DATA_GO_KR_KEY → /api/bus/arrival (25초 캐시, #321)
그리고 키 없이 저장 데이터로 계산하는 야간 모멘텀 지수(OA-15572 전년 동분기 대비) → /api/external/buzz
(네이버 데이터랩은 키를 받을 수 없어 쓰지 않는다.)
"""
from __future__ import annotations

import datetime as dt
import json as json_mod
import logging
import math
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import quote, urlencode

import httpx
from fastapi import FastAPI, Query

from .errors import ApiError
from .jsonutil import ok
from .schemas import KST, now_kst

log = logging.getLogger("nchalo.server")

KEY_NAMES = ("ANTHROPIC_API_KEY", "KOPIS_API_KEY", "DATA_GO_KR_KEY", "SEOUL_SUBWAY_API_KEY", "SEOUL_API_KEY")

SUBWAY_URL = "http://swopenapi.seoul.go.kr/api/subway/{key}/json/realtimeStationArrival/0/10/{station}"
SUBWAY_TTL = 30.0
ATTR_SUBWAY = "출처: 서울 열린데이터광장 (서울시 지하철 실시간 도착정보)"
STATION_RE = re.compile(r"^[가-힣A-Za-z0-9·()]{1,20}$")
SUBWAY_LINES = {"1001": "1호선", "1002": "2호선", "1003": "3호선", "1004": "4호선", "1005": "5호선", "1006": "6호선",
                "1007": "7호선", "1008": "8호선", "1009": "9호선", "1061": "중앙선", "1063": "경의중앙선",
                "1065": "공항철도", "1067": "경춘선", "1075": "수인분당선", "1077": "신분당선", "1092": "우이신설선",
                "1093": "서해선", "1081": "경강선", "1032": "GTX-A", "1094": "신림선"}

BUS_URL = "http://ws.bus.go.kr/api/rest/arrive/getArrInfoByRouteAll"   # 노선 전체 정류소 도착정보(busRouteId)
BUS_TTL = 25.0
BUS_SERVICE = "서울특별시_버스도착정보조회 서비스"
BUS_DATASET = "공공데이터포털 15000314"
ATTR_BUS = f"출처: {BUS_SERVICE} ({BUS_DATASET})"
BUS_TRIP_AFTER = 3          # 시간초과·연결 실패가 연달아 이만큼이면 회로를 연다
BUS_OPEN_SEC = 120.0        # 연결 실패로 연 회로를 닫기까지
BUS_NOT_APPROVED_SEC = 600.0  # 키 미승인이면 10분 동안 다시 부르지 않는다
# 서비스 키가 이 서비스에 승인되지 않았을 때의 응답 표지(포털 게이트웨이 returnReasonCode 30·20, ws.bus.go.kr headerCd 7)
NOT_APPROVED_MARKS = ("SERVICE KEY IS NOT REGISTERED", "SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE ACCESS DENIED",
                      "SERVICE_ACCESS_DENIED", "등록되지 않은", "인증실패", "인증 실패")

KOPIS_BASE = "http://www.kopis.or.kr/openApi/restful"          # KOPIS 문서의 기본 주소(HTTP)
KMA_BASE = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"   # getVilageFcst(단기예보)·getUltraSrtNcst(초단기실황)
KTO_URL = "https://apis.data.go.kr/B551011/TatsCnctrRateService/tatsCnctrRatedList"

ATTR_KOPIS = "출처: (재)예술경영지원센터 공연예술통합전산망(KOPIS)"
ATTR_KMA = "출처: 기상청 단기예보 조회서비스 (공공데이터포털 15084084)"
ATTR_KTO = "출처: 한국관광공사 관광지 집중률 방문자 추이 예측 정보 (공공데이터포털)"

# 캐시 키 첫 요소 → 상태 화면의 어댑터 이름
ADAPTER_OF = {"kma": "kma", "kopis_list": "kopis", "kopis_box": "kopis", "kopis_detail": "kopis",
              "kopis_facility": "kopis", "kto": "kto", "subway": "subway", "bus": "bus"}

# 실패 이유 → 화면용 한국어 설명
REASON_KO = {
    "no_key": "키가 설정되지 않았어요.",
    "key_not_registered": "공공데이터포털 키가 아직 등록·활성화되지 않았어요. 새 키는 활용 승인 뒤 반영까지 시간이 걸릴 수 있어요"
                          "(서비스별로 활용신청도 따로 필요해요).",
    "not_approved": f"DATA_GO_KR_KEY 가 '{BUS_SERVICE}'({BUS_DATASET})에 활용 승인되지 않았어요. "
                    "공공데이터포털에서 이 서비스를 활용신청해 주세요.",
    "circuit_open": "최근 연달아 실패해 잠시 외부 호출을 쉬고 있어요.",
    "timeout": "외부 서버 응답이 늦어요.",
    "network": "외부 서버에 연결하지 못했어요.",
    "api_error": "외부 API 가 오류를 돌려줬어요.",
    "bad_request": "요청 값이 외부 API 규칙에 맞지 않아요(예: KOPIS 기간 31일·한 쪽 100행 이하).",
    "bad_format": "외부 API 응답 형식이 예상과 달라요.",
}

# 지역별 메타: 자치구(법정동 코드 앞 5자리), KOPIS 구군 코드(앞 4자리, 형식 불확실), 공연장 키워드 → 장소 코드
AREA_META: dict[str, dict[str, Any]] = {
    "jamsil": {
        "gu": [("송파구", "11710")],
        "kopis_gugun": ["1171"],
        "venues": [(("올림픽공원", "KSPO", "핸드볼경기장", "올림픽홀", "우리금융아트홀", "티켓링크 라이브"), "POI127"),
                   (("잠실종합운동장", "잠실실내", "잠실주경기장", "잠실학생", "잠실야구장", "잠실 실내"), "POI109"),
                   (("롯데콘서트홀", "샤롯데", "롯데월드", "롯데시네마 월드타워"), "POI120")],
        "tour_spots": ["롯데월드", "석촌호수", "올림픽공원", "롯데월드타워"],
    },
    "mapo": {
        "gu": [("마포구", "11440")],
        "kopis_gugun": ["1144"],
        "venues": [(("월드컵경기장", "상암", "난지"), "POI106"),
                   (("홍대", "홍익", "롤링홀", "상상마당", "웨스트브릿지", "프리즘홀", "벨로주", "구름아래", "무브홀",
                     "예스24 라이브홀", "웨스트브릿지"), "POI007"),
                   (("연남",), "POI073"), (("합정", "망원"), "POI053")],
        "tour_spots": ["홍대", "월드컵공원", "망원한강공원", "하늘공원"],
    },
    "yeouido": {
        "gu": [("영등포구", "11560")],
        "kopis_gugun": ["1156"],
        "venues": [(("KBS", "여의도", "한강공원"), "POI072"),
                   (("영등포아트홀", "타임스퀘어", "문래", "영등포"), "POI074")],
        "tour_spots": ["여의도한강공원", "63빌딩", "더현대서울", "타임스퀘어"],
    },
}


class ExternalError(Exception):
    """외부 API 호출 실패(키 없음·네트워크·형식 오류). 메시지에 키 값을 넣지 않는다."""

    def __init__(self, reason: str, detail: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


# =========================================================================== 기상청 격자 변환
def latlng_to_grid(lat: float, lng: float) -> tuple[int, int]:
    """위경도 → 기상청 동네예보 격자(nx, ny). 기상청 Lambert 정각원추도법 표준 변환(격자 5km)."""
    RE, GRID = 6371.00877, 5.0
    SLAT1, SLAT2, OLON, OLAT, XO, YO = 30.0, 60.0, 126.0, 38.0, 43, 136
    d = math.pi / 180.0
    re_ = RE / GRID
    slat1, slat2, olon, olat = SLAT1 * d, SLAT2 * d, OLON * d, OLAT * d
    sn = math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5)
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(slat1) / sn
    ro = math.tan(math.pi * 0.25 + olat * 0.5)
    ro = re_ * sf / math.pow(ro, sn)
    ra = math.tan(math.pi * 0.25 + lat * d * 0.5)
    ra = re_ * sf / math.pow(ra, sn)
    theta = lng * d - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn
    nx = int(math.floor(ra * math.sin(theta) + XO + 0.5))
    ny = int(math.floor(ro - ra * math.cos(theta) + YO + 0.5))
    return nx, ny


def kma_ncst_base(now: dt.datetime) -> tuple[str, str]:
    """초단기실황 기준 시각: 매시 정시 관측, 40분쯤 뒤부터 조회 가능 → (현재−40분)의 정시."""
    t = now.astimezone(KST) - dt.timedelta(minutes=40)
    return t.strftime("%Y%m%d"), f"{t.hour:02d}00"


def kma_base_time(now: dt.datetime) -> tuple[str, str]:
    """단기예보 발표 시각(02·05·08·11·14·17·20·23시, 발표 10분 뒤부터 조회 가능) 중 가장 최근 것."""
    t = now.astimezone(KST) - dt.timedelta(minutes=10)
    for h in (23, 20, 17, 14, 11, 8, 5, 2):
        if t.hour >= h:
            return t.strftime("%Y%m%d"), f"{h:02d}00"
    prev = t - dt.timedelta(days=1)
    return prev.strftime("%Y%m%d"), "2300"


def _pcp_mm(v: Any) -> float:
    """1시간 강수량 문자열: '강수없음' · '1mm 미만' · '1.0mm' · '30.0~50.0mm' · '50.0mm 이상' → mm."""
    s = str(v or "").strip()
    if not s or "없음" in s or s in ("-", "0"):
        return 0.0
    if "미만" in s:
        return 0.5
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else 0.0


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(str(v).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _kma_num(v: Any) -> float | None:
    """기상청 값. 결측 표시(+900 이상, −900 이하)는 None."""
    f = _num(v)
    return f if f is not None and abs(f) < 900 else None


def wind_chill(t_c: float, wsd_ms: float | None) -> float:
    """기상청 체감온도(겨울철, 기온 10℃ 이하·풍속 1.3m/s 이상에서 적용)."""
    if wsd_ms is None or t_c > 10 or wsd_ms < 1.3:
        return t_c
    v = (wsd_ms * 3.6) ** 0.16
    return round(13.12 + 0.6215 * t_c - 11.37 * v + 0.3965 * v * t_c, 1)


# =========================================================================== 야간 모멘텀 지수 (키 없음)
MOMENTUM_SOURCE = "OA-15572 전년 동분기 대비"
MIN_SALES_WON = 100_000_000      # 분기 매출 1억 원 미만 상권은 비중이 크게 흔들려 '다음에 뜰 골목' 판정에서 뺀다
HOT_MOMENTUM_PP = 1.0            # 전년 동분기 대비 +1.0%p 이상
HOT_MOMENTUM_PCT = 0.75          # 같은 유형 안 모멘텀 상위 25%
HOT_SHARE_PCT = 0.5              # 현재 야간 비중은 같은 유형 중앙값 아래


def pct_rank(values: list[float | None]) -> list[float | None]:
    """0~1 백분위 순위(동점은 평균 순위). None 은 None."""
    idx = [(v, i) for i, v in enumerate(values) if v is not None]
    out: list[float | None] = [None] * len(values)
    if not idx:
        return out
    if len(idx) == 1:
        out[idx[0][1]] = 0.5
        return out
    idx.sort()
    n = len(idx)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and idx[j + 1][0] == idx[i][0]:
            j += 1
        r = ((i + j) / 2) / (n - 1)
        for k in range(i, j + 1):
            out[idx[k][1]] = round(r, 3)
        i = j + 1
    return out


def _share(a: dict, key: str) -> float | None:
    v = _num(a.get(key))
    return v if v is not None and 0 <= v <= 1 else None


def _momentum_pp(a: dict) -> float | None:
    cur, prev = _share(a, "night_sales_share"), _share(a, "night_sales_share_prev_year")
    return None if cur is None or prev is None else round((cur - prev) * 100, 2)


def _percentile_in(sorted_vals: list[float], x: float) -> float:
    """정렬된 기준값 목록에서 x 의 백분위(0~1, 동점은 절반)."""
    import bisect
    if not sorted_vals:
        return 0.5
    lo, hi = bisect.bisect_left(sorted_vals, x), bisect.bisect_right(sorted_vals, x)
    return round((lo + (hi - lo) / 2) / len(sorted_vals), 3)


def _prev_quarter_label(q: str) -> str | None:
    return f"{int(q[:4]) - 1}{q[4:]}" if len(q) == 5 and q[:4].isdigit() else None


def night_momentum(area: str, alleys: list[dict], reference: list[dict] | None = None, limit: int = 30) -> dict:
    """야간 모멘텀 지수: 21~24시 매출 비중의 전년 동분기 대비 변화(%p) + 같은 유형 안 현재 비중 백분위.

    '다음에 뜰 골목' = 모멘텀이 높고(+1.0%p 이상, 같은 유형 상위 25%) 현재 야간 비중은 같은 유형 중앙값 아래,
    분기 매출 1억 원 이상. 기준 분포는 서울 전체 상권(alley_features_all.json), 없으면 주어진 골목 전체.
    """
    ref = [r for r in (reference or alleys) if isinstance(r, dict)]
    share_by_type: dict[str, list[float]] = {}
    mom_by_type: dict[str, list[float]] = {}
    for r in ref:
        if (_num(r.get("sales_total")) or 0) < MIN_SALES_WON:
            continue
        t = str(r.get("type") or "")
        s, m = _share(r, "night_sales_share"), _momentum_pp(r)
        if s is not None:
            share_by_type.setdefault(t, []).append(s)
        if m is not None:
            mom_by_type.setdefault(t, []).append(m)
    for d in (share_by_type, mom_by_type):
        for v in d.values():
            v.sort()
    rows = []
    quarter = None
    for a in alleys:
        if not isinstance(a, dict) or a.get("area") != area:
            continue
        t = str(a.get("type") or "")
        cur, prev, mom = _share(a, "night_sales_share"), _share(a, "night_sales_share_prev_year"), _momentum_pp(a)
        sales = _num(a.get("sales_total")) or 0
        prev_sales = _num(a.get("sales_total_prev_year"))
        low_volume = sales < MIN_SALES_WON or (prev_sales is not None and prev_sales < MIN_SALES_WON)
        tp = _percentile_in(share_by_type.get(t, []), cur) if cur is not None else None
        mp = _percentile_in(mom_by_type.get(t, []), mom) if mom is not None else None
        hot = bool(mom is not None and tp is not None and mp is not None and not low_volume
                   and mom >= HOT_MOMENTUM_PP and mp >= HOT_MOMENTUM_PCT and tp < HOT_SHARE_PCT)
        quarter = quarter or a.get("quarter")
        rows.append({
            "code": a.get("code"), "name": a.get("name"), "area": a.get("area"), "type": a.get("type"),
            "night_share": cur, "prev_year": prev, "momentum_pp": mom,
            "type_percentile": tp, "momentum_percentile": mp, "low_volume": low_volume,
            "next_hot": hot, "why": _momentum_why(t, cur, prev, mom, tp, mp, low_volume, hot),
        })
    rows.sort(key=lambda r: (r["momentum_pp"] is None, -(r["momentum_pp"] or 0)))
    q = str(quarter or "")
    return {
        "area": area, "source": MOMENTUM_SOURCE, "quarter": q or None, "compare_quarter": _prev_quarter_label(q),
        "definition": "momentum_pp = 21~24시 매출 비중(올해 분기) − 같은 분기 전년 값(%p). "
                      "type_percentile = 같은 유형 서울 상권 중 현재 야간 비중 백분위. "
                      "next_hot = +1.0%p 이상·같은 유형 모멘텀 상위 25%·현재 비중은 유형 중앙값 아래·분기 매출 1억 원 이상.",
        "reference": {"scope": "서울 전체 상권(같은 유형)" if reference else "이 목록의 상권(같은 유형)",
                      "n": sum(len(v) for v in share_by_type.values()), "min_sales_won": MIN_SALES_WON},
        "count": len(rows),
        "alleys": rows[:limit],
        "next_hot": [r["code"] for r in rows if r["next_hot"]],
        "attribution": "출처: 서울 열린데이터광장 (서울시 상권분석서비스)",
    }


def _momentum_why(typ: str, cur, prev, mom, tp, mp, low_volume: bool, hot: bool) -> str:
    if cur is None:
        return "야간 매출 비중 자료가 없어요"
    s = f"21~24시 매출 비중 {cur * 100:.1f}%"
    if mom is None:
        return s + " (전년 동분기 자료 없음)"
    s += f", 전년 동분기 {prev * 100:.1f}%에서 {mom:+.1f}%p"
    if tp is not None:
        s += f", 서울 {typ or '같은 유형'} 중 야간 비중 백분위 {tp * 100:.0f}"
    if mp is not None:
        s += f"·모멘텀 백분위 {mp * 100:.0f}"
    if low_volume:
        return s + " (매출 규모가 작아 비중 변화가 크게 흔들릴 수 있어 판정에서 뺌)"
    return s + (" → 밤 손님이 늘고 있지만 아직 덜 붐비는 '다음에 뜰 골목' 후보" if hot else "")


# =========================================================================== 캐시
class _TTL:
    def __init__(self, max_items: int = 256):
        self._d: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.max_items = max_items

    def get(self, key: Any, clock: Callable[[], float]) -> tuple[bool, Any]:
        with self._lock:
            hit = self._d.get(key)
            if hit and hit[0] > clock():
                return True, hit[1]
        return False, None

    def put(self, key: Any, value: Any, ttl: float, clock: Callable[[], float]) -> None:
        with self._lock:
            if len(self._d) >= self.max_items:
                now = clock()
                for k in [k for k, (exp, _) in self._d.items() if exp <= now] or list(self._d)[: self.max_items // 4]:
                    self._d.pop(k, None)
            self._d[key] = (clock() + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


# =========================================================================== 서비스
class ExternalService:
    """외부 API 어댑터 묶음. 테스트는 `transport=httpx.MockTransport(...)`, `env={...}` 를 주입한다."""

    def __init__(self, transport: httpx.BaseTransport | None = None, env: Mapping[str, str] | None = None,
                 timeout: float | None = None, ttl: float | None = None, clock: Callable[[], float] = time.monotonic):
        self._transport = transport
        self._env = env
        self.timeout = timeout if timeout is not None else _env_float("EXTERNAL_TIMEOUT_SEC", 5.0)
        self.ttl = ttl if ttl is not None else _env_float("EXTERNAL_CACHE_TTL_SEC", 600.0)
        self.fail_ttl = 60.0
        self.clock = clock
        self.cache = _TTL()
        self.calls: dict[str, int] = {}  # 어댑터별 실제 HTTP 호출 수(테스트·상태 확인용)
        self.last: dict[str, dict] = {}   # 어댑터별 마지막 실제 호출 결과(상태 화면에 이유 표시)
        self.kopis_detail_limit = int(_env_float("KOPIS_DETAIL_LIMIT", 20))  # events() 1회당 상세 조회 상한
        self.kopis_events: dict[str, dict] = {}  # 최근 만든 KOPIS 회차(id → 행사). 컨시어지 계획에 쓴다
        self.bus_breaker = {"fails": 0, "open_until": 0.0, "reason": None}  # 버스 도착 회로 차단기(#321)

    # ------------------------------------------------------------------ 키·상태
    def key(self, name: str) -> str | None:
        env = self._env if self._env is not None else os.environ
        v = (env.get(name) or "").strip()
        return v or None

    def status(self) -> dict:
        has = {k: self.key(k) is not None for k in KEY_NAMES}
        return {
            "keys": has,  # 값은 절대 넣지 않는다
            "adapters": {
                "kopis": {"enabled": self.kopis_live(), "key": "KOPIS_API_KEY", "used_by": "/api/external/events",
                          "notes": ["사업자등록이 있어야 키를 받아 기본 꺼짐(KOPIS_LIVE=1 일 때만 사용)",
                                    "공연목록(pblprfr) 형식·결과 코드는 공식 문서로 확인",
                                    KOPIS_UNCONFIRMED, KOPIS_FILL_NOTE]},
                "culture": {"enabled": has["SEOUL_API_KEY"], "key": "SEOUL_API_KEY", "used_by": "/api/external/events",
                            "dataset": "OA-15486 서울시 문화행사 정보(culturalEventInfo)", "cache_ttl_sec": 6 * 3600},
                "kma": {"enabled": has["DATA_GO_KR_KEY"], "key": "DATA_GO_KR_KEY", "used_by": "/api/external/weather",
                        "dataset": "공공데이터포털 15084084"},
                "kto": {"enabled": has["DATA_GO_KR_KEY"], "key": "DATA_GO_KR_KEY", "used_by": "/api/external/crowd"},
                "night_momentum": {"enabled": True, "key": None, "used_by": "/api/external/buzz",
                                   "source": "OA-15572 전년 동분기 대비 (키 불필요)"},
                "subway": {"enabled": has["SEOUL_SUBWAY_API_KEY"], "key": "SEOUL_SUBWAY_API_KEY",
                           "used_by": "/api/external/subway", "cache_ttl_sec": SUBWAY_TTL},
                "bus": self._bus_status(has["DATA_GO_KR_KEY"]),
                "citydata": {"enabled": has["SEOUL_API_KEY"], "key": "SEOUL_API_KEY", "used_by": "/api/realtime/{code}"},
                "odsay": {**_odsay_status(), "key": "ODSAY_API_KEY", "used_by": "/api/plan 귀가 경로"},
            },
            "cache_ttl_sec": self.ttl,
            "timeout_sec": self.timeout,
        } | {"last_calls": dict(self.last)}

    def _note(self, adapter: str, error: "ExternalError | None") -> None:
        self.last[adapter] = ({"ok": True, "at": now_kst().isoformat()} if error is None else
                              {"ok": False, "reason": error.reason, "message": _reason_ko(error.reason),
                               "at": now_kst().isoformat()})

    # ------------------------------------------------------------------ HTTP
    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout, transport=self._transport, follow_redirects=False,
                            headers={"User-Agent": "nchalo-seoul-night/0.1 (+hackathon prototype)"})

    def _request(self, name: str, method: str, url: str, check_status: bool = True, **kw) -> httpx.Response:
        self.calls[name] = self.calls.get(name, 0) + 1
        try:
            with self._client() as c:
                r = c.request(method, url, **kw)
        except httpx.TimeoutException:
            raise ExternalError("timeout", f"{name}: {self.timeout:.0f}초 안에 응답 없음") from None
        except httpx.HTTPError as e:
            raise ExternalError("network", f"{name}: {type(e).__name__}") from None
        if check_status and r.status_code >= 400:
            raise ExternalError(f"http_{r.status_code}", f"{name}: HTTP {r.status_code}")
        return r

    def _cached(self, key: tuple, fn: Callable[[], Any], ttl: float | None = None) -> Any:
        hit, value = self.cache.get(key, self.clock)
        if hit:
            if isinstance(value, ExternalError):
                raise value
            return value
        ttl = self.ttl if ttl is None else ttl
        adapter = ADAPTER_OF.get(str(key[0]), str(key[0]))
        try:
            value = fn()
        except ExternalError as e:
            self.cache.put(key, e, min(self.fail_ttl, ttl), self.clock)
            if e.reason != "no_key":
                self._note(adapter, e)
            raise
        self.cache.put(key, value, ttl, self.clock)
        self._note(adapter, None)
        return value

    @staticmethod
    def _data_go_kr_url(url: str, key: str, params: dict) -> str:
        """공공데이터포털 키는 '인코딩 키'(%2B 등 포함)와 '디코딩 키' 두 가지다. 인코딩 키를 다시 인코딩하지 않는다."""
        sk = key if "%" in key else urlencode({"serviceKey": key})[len("serviceKey="):]
        return f"{url}?serviceKey={sk}&{urlencode(params)}"

    # ------------------------------------------------------------------ ② 기상청 단기예보
    def _kma_items(self, nx: int, ny: int, base_date: str, base_time: str, op: str = "getVilageFcst",
                   rows: int = 400) -> list[dict]:
        """기상청 동네예보 호출 → item 목록. getVilageFcst: {category, fcstDate, fcstTime, fcstValue},
        getUltraSrtNcst: {category, obsrValue}. 오류(XML returnAuthMsg, JSON resultCode≠00)는 ExternalError."""
        key = self.key("DATA_GO_KR_KEY")
        if not key:
            raise ExternalError("no_key", "DATA_GO_KR_KEY 없음")
        params = {"pageNo": 1, "numOfRows": rows, "dataType": "JSON",
                  "base_date": base_date, "base_time": base_time, "nx": nx, "ny": ny}
        r = self._request("kma", "GET", self._data_go_kr_url(f"{KMA_BASE}/{op}", key, params), check_status=False)
        body = _json_or_portal_error(r, "kma")
        header = (body.get("response") or {}).get("header") or {}
        code = str(header.get("resultCode", ""))
        if code != "00":
            raise ExternalError("api_error", f"kma: resultCode={code} {header.get('resultMsg', '')}".strip())
        items = (((body.get("response") or {}).get("body") or {}).get("items") or {}).get("item") or []
        if not isinstance(items, list):
            raise ExternalError("bad_format", "kma: items.item 이 목록이 아님")
        return items

    def weather(self, area: str, center: dict | None, now: dt.datetime | None = None, hours: int = 6) -> dict:
        now = (now or now_kst()).astimezone(KST)
        base: dict[str, Any] = {"area": area, "source": "kma", "attribution": ATTR_KMA, "fallback": False}
        if not center:
            return {**base, "fallback": True, "fallback_reason": "no_center", "flags": _null_flags(), "hours": [],
                    "suggest_indoor": False, "suggest_reason": None}
        nx, ny = latlng_to_grid(center["lat"], center["lng"])
        bd, bt = kma_base_time(now)
        base.update({"grid": {"nx": nx, "ny": ny}, "base": {"date": bd, "time": bt}})
        nd, nt = kma_ncst_base(now)
        current, cur_err = None, None
        try:
            obs = self._cached(("kma", "ncst", nx, ny, nd, nt),
                               lambda: self._kma_items(nx, ny, nd, nt, op="getUltraSrtNcst", rows=20))
            current = _kma_current(obs, nd, nt)
        except ExternalError as e:
            cur_err = e
        try:
            items = self._cached(("kma", nx, ny, bd, bt), lambda: self._kma_items(nx, ny, bd, bt))
        except ExternalError as e:
            if current is None:
                return {**base, "source": "none", "fallback": True, "fallback_reason": e.reason,
                        "fallback_message": _reason_ko(e.reason), "flags": _null_flags(), "hours": [], "now": None,
                        "indoor_recommended": None, "suggest_indoor": False, "suggest_reason": None,
                        "note": "실제 예보를 받지 못했어요. 날씨 플래그는 비워 둡니다(추정하지 않음)."}
            items, base["partial"] = [], f"단기예보 실패({e.reason}), 현재 관측값만 사용"
        if cur_err is not None and current is None:
            base["partial"] = f"초단기실황 실패({cur_err.reason}), 예보만 사용"
        hours_rows = _kma_hours(items, now, hours)
        flags, reasons = _weather_flags(([current] if current else []) + hours_rows)
        base["now"] = current
        indoor = bool(flags["rain"] or flags["snow"] or flags["severe_cold"])
        from engine.weather_pref import indoor_hint  # 실내 제안 규칙(#231): 비·눈 60%·강수형태, 체감 -5℃↓, 33℃↑
        return {**base, "hours": hours_rows, "flags": flags, "reasons": reasons,
                **indoor_hint({"now": current, "hours": hours_rows}),
                "indoor_recommended": indoor,
                "suggest": ({"prefs": ["카페", "디저트", "맛집"], "avoid_modes": ["running"] if (flags["rain"] or flags["snow"]) else [],
                             "why": "비·눈·한파 예보: 실내 위주 패키지와 짧은 도보 구간을 권해요"} if indoor else None)}

    # ------------------------------------------------------------------ ① KOPIS
    # 공연목록(pblprfr)은 공식 문서로 확인(기간 31일·행 100개 상한, 결과 코드 00~06).
    # 공연상세(pblprfr/{mt20id})의 mt10id·prfruntime·dtguidance·prfage·pcseguidance 와
    # 공연시설상세(prfplc/{mt10id})의 seatscale·la·lo·adres·mt13s 는 문서로 확인하지 못한 필드라 방어적으로 읽는다.
    def _kopis_get(self, path: str, params: dict, tag: str) -> list[dict]:
        key = self.key("KOPIS_API_KEY")
        if not key:
            raise ExternalError("no_key", "KOPIS_API_KEY 없음")
        r = self._request("kopis", "GET", f"{_kopis_base()}/{path}", check_status=False,
                          params={"service": key, **params})
        if r.status_code >= 400 and b"<" not in r.content[:200]:
            raise ExternalError(f"http_{r.status_code}", f"kopis: HTTP {r.status_code}")
        return kopis_rows(r.content, tag)

    def _kopis_list(self, stdate: str, eddate: str, gugun: str | None, max_pages: int = 5) -> list[dict]:
        """공연목록. 기간은 31일 이하로 자르고 rows=100 으로 cpage 를 넘긴다(쪽이 100건이면 다음 쪽)."""
        st_d = dt.datetime.strptime(stdate, "%Y%m%d")
        ed_d = min(dt.datetime.strptime(eddate, "%Y%m%d"), st_d + dt.timedelta(days=KOPIS_MAX_DAYS - 1))
        params = {"stdate": stdate, "eddate": ed_d.strftime("%Y%m%d"), "rows": KOPIS_MAX_ROWS, "signgucode": "11"}
        if gugun:
            params["signgucodesub"] = gugun
        out: list[dict] = []
        for page in range(1, max_pages + 1):
            rows = self._kopis_get("pblprfr", {**params, "cpage": page}, "db")
            out += rows
            if len(rows) < KOPIS_MAX_ROWS:
                break
        return out

    def _kopis_detail(self, mt20id: str) -> dict:
        rows = self._kopis_get(f"pblprfr/{quote(mt20id, safe='')}", {}, "db")
        return rows[0] if rows else {}

    def _kopis_facility(self, mt10id: str) -> dict:
        key = self.key("KOPIS_API_KEY")
        if not key:
            raise ExternalError("no_key", "KOPIS_API_KEY 없음")
        r = self._request("kopis", "GET", f"{_kopis_base()}/prfplc/{quote(mt10id, safe='')}", check_status=False,
                          params={"service": key})
        root = kopis_root(r.content)
        db = root.find(".//db")
        if db is None:
            return {}
        fac = {c.tag: (c.text or "").strip() for c in db if len(c) == 0}
        fac["halls"] = [{c.tag: (c.text or "").strip() for c in h} for h in db.iter("mt13")]
        return fac

    def _kopis_boxoffice(self, date: str, ststype: str = "week") -> list[dict]:
        """예매상황판(boxoffice). XML <boxofs><boxof>…</boxof></boxofs>, area=11(서울). 필드 이름은 문서 미확인."""
        return self._kopis_get("boxoffice", {"ststype": ststype, "date": date, "area": "11"}, "boxof")

    def kopis_live(self) -> bool:
        """KOPIS 를 실시간 출처로 쓰는지. 키가 있어도 KOPIS_LIVE=1 이 아니면 서울시 문화행사 정보(culture.py)를 쓴다."""
        return (self.key("KOPIS_LIVE") or "").lower() in ("1", "true", "yes") and self.key("KOPIS_API_KEY") is not None

    def events(self, area: str | None, sample_events: list[dict], now: dt.datetime | None = None, days: int = 14,
               places: list[dict] | None = None) -> dict:
        now = (now or now_kst()).astimezone(KST)
        if not self.kopis_live():
            from . import culture  # culture 가 이 모듈을 import 하므로 여기서 늦게 부른다
            return culture.events(self, area, sample_events, now, places)
        if area in (None, "", "all"):   # KOPIS 경로: 핵심 3개 지역을 각각 받아 합친다(서울 전체 확장은 서울시 문화행사 경로만, #309)
            parts = [self.events(a, sample_events, now, days, places) for a in AREA_META]
            return {**parts[0], "area": "all", "events": sorted([e for p in parts for e in p["events"]], key=lambda e: str(e.get("start") or "")),
                    "kopis_events": [e for p in parts for e in p["kopis_events"]], "fallback": all(p["fallback"] for p in parts)}
        days = max(1, min(days, KOPIS_MAX_DAYS))
        sample = [e for e in sample_events if isinstance(e, dict) and e.get("area") == area]
        base = {"area": area, "events": sample, "sample_count": len(sample), "kopis": [], "kopis_events": [],
                "fallback": False, "sources": ["events.json(sample)"], "attribution": None}
        st_, ed_ = now.strftime("%Y%m%d"), (now + dt.timedelta(days=days - 1)).strftime("%Y%m%d")
        meta = AREA_META.get(area, {})
        try:
            rows: list[dict] = []
            for g in meta.get("kopis_gugun", []) or [None]:
                rows += self._cached(("kopis_list", st_, ed_, g), lambda g=g: self._kopis_list(st_, ed_, g))
        except ExternalError as e:
            return {**base, "fallback": True, "fallback_reason": e.reason, "fallback_message": _reason_ko(e.reason),
                    "note": "KOPIS 공연 정보를 받지 못해 저장된 행사를 돌려줍니다."}
        try:
            box = self._cached(("kopis_box", st_), lambda: self._kopis_boxoffice(st_))
        except ExternalError as e:
            log.info("KOPIS 예매상황판 실패: %s", e.reason)
            box = []
        rank = {str(b.get("mt20id")): _int(b.get("rnum")) for b in box if b.get("mt20id")}
        area_places = [p for p in (places or []) if isinstance(p, dict) and p.get("area") == area]
        perf, seen = [], set()
        for r in rows:
            pid = str(r.get("mt20id") or "")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            venue = str(r.get("fcltynm") or "")
            perf.append({
                "id": f"kopis-{pid}", "kopis_id": pid, "title": r.get("prfnm"), "kind": "performance",
                "genre": r.get("genrenm"), "venue_name": venue, "venue_code": _venue_code(area, venue), "area": area,
                "start": _kopis_date(r.get("prfpdfrom")), "end": _kopis_date(r.get("prfpdto")),
                "state": r.get("prfstate"), "poster": r.get("poster"), "boxoffice_rank": rank.get(pid),
                "times_known": False, "source": "kopis",
            })
        perf.sort(key=lambda p: (p["boxoffice_rank"] is None, p["boxoffice_rank"] or 0, p["venue_code"] is None))
        # 상세·시설 조회(각 24시간 캐시)로 회차 시각·좌석 수·좌표를 붙인다. 호출 수 상한: KOPIS_DETAIL_LIMIT
        shows: list[dict] = []
        detail_errors: dict[str, int] = {}
        for p in perf[:self.kopis_detail_limit]:
            try:
                det = self._cached(("kopis_detail", p["kopis_id"]),
                                   lambda pid=p["kopis_id"]: self._kopis_detail(pid), ttl=KOPIS_DETAIL_TTL)
            except ExternalError as e:
                detail_errors[e.reason] = detail_errors.get(e.reason, 0) + 1
                continue
            fac: dict = {}
            if det.get("mt10id"):
                try:
                    fac = self._cached(("kopis_facility", det["mt10id"]),
                                       lambda fid=det["mt10id"]: self._kopis_facility(fid), ttl=KOPIS_DETAIL_TTL)
                except ExternalError as e:
                    detail_errors[e.reason] = detail_errors.get(e.reason, 0) + 1
            ev_rows = kopis_events_for(area, p, det, fac, area_places, now, days)
            p.update({"times_known": bool(ev_rows), "runtime": det.get("prfruntime") or None,
                      "schedule": det.get("dtguidance") or None, "age": det.get("prfage") or None,
                      "price": det.get("pcseguidance") or None,
                      "venue_code": ev_rows[0]["venue_code"] if ev_rows else p["venue_code"]})
            shows += ev_rows
        shows.sort(key=lambda e: e["start"])
        shows = shows[:KOPIS_MAX_EVENTS]
        if len(self.kopis_events) > 2000:
            self.kopis_events.clear()
        self.kopis_events.update({e["id"]: e for e in shows})
        merged = sorted(sample + shows, key=lambda e: str(e.get("start") or ""))
        out = {**base, "events": merged, "kopis": perf, "kopis_count": len(perf), "kopis_events": shows,
               "kopis_event_count": len(shows), "sources": ["events.json(sample)", "KOPIS"], "attribution": ATTR_KOPIS,
               "assumptions": [KOPIS_FILL_NOTE, f"공연 시간 정보가 없으면 {KOPIS_DEFAULT_RUNTIME}분으로 가정",
                               "공휴일(HOL) 회차는 공휴일 달력이 없어 넣지 않음"],
               "note": "times_known=true 인 KOPIS 회차는 컨시어지에서 공연 종료 시각·장소 기준 데일리 패키지로 계획합니다."}
        if detail_errors:
            out["detail_errors"] = detail_errors
        return out

    # ------------------------------------------------------------------ ③ 관광공사 집중률
    def _kto_items(self, signgu_cd: str, name: str | None = None) -> list[dict]:
        """관광지 집중률 예측(tatsCnctrRatedList). 필드 이름(baseYmd, tAtsNm, cnctrRate)은 문서 기억에 의존(불확실)."""
        key = self.key("DATA_GO_KR_KEY")
        if not key:
            raise ExternalError("no_key", "DATA_GO_KR_KEY 없음")
        params = {"pageNo": 1, "numOfRows": 100, "MobileOS": "ETC", "MobileApp": "nchalo", "_type": "json",
                  "areaCd": "11", "signguCd": signgu_cd}
        if name:
            params["tAtsNm"] = name
        r = self._request("kto", "GET", self._data_go_kr_url(KTO_URL, key, params), check_status=False)
        body = _json_or_portal_error(r, "kto")
        header = (body.get("response") or {}).get("header") or {}
        code = str(header.get("resultCode", ""))
        if code not in ("0000", "00"):
            raise ExternalError("api_error", f"kto: resultCode={code} {header.get('resultMsg', '')}".strip())
        items = (((body.get("response") or {}).get("body") or {}).get("items") or {})
        items = items.get("item") if isinstance(items, dict) else items
        if isinstance(items, dict):
            items = [items]
        return [i for i in (items or []) if isinstance(i, dict)]

    def crowd(self, area: str, now: dt.datetime | None = None, days: int = 7) -> dict:
        now = (now or now_kst()).astimezone(KST)
        meta = AREA_META.get(area, {})
        base = {"area": area, "source": "kto", "attribution": ATTR_KTO, "fallback": False}
        try:
            items: list[dict] = []
            for _, cd in meta.get("gu", []):
                items += self._cached(("kto", cd), lambda cd=cd: self._kto_items(cd))
        except ExternalError as e:
            return {**base, "source": "none", "fallback": True, "fallback_reason": e.reason, "fallback_message": _reason_ko(e.reason), "spots": [],
                    "note": "관광공사 집중률을 받지 못했어요. 장소별 혼잡 예측은 /api/places 를 쓰세요(모델 예측값)."}
        today = now.strftime("%Y%m%d")
        last = (now + dt.timedelta(days=days)).strftime("%Y%m%d")
        spots: dict[str, list[dict]] = {}
        for it in items:
            ymd = re.sub(r"\D", "", str(it.get("baseYmd") or ""))
            rate = _num(next((v for k, v in it.items() if k.lower().endswith("rate")), None))
            name = str(it.get("tAtsNm") or "").strip()
            if not name or rate is None or not (today <= ymd <= last):
                continue
            spots.setdefault(name, []).append({"date": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}", "rate": rate})
        out = []
        for name, rows in spots.items():
            rows.sort(key=lambda r: r["date"])
            peak = max(rows, key=lambda r: r["rate"])
            out.append({"name": name, "days": rows, "peak": peak,
                        "focus": any(k in name for k in meta.get("tour_spots", []))})
        out.sort(key=lambda s: (not s["focus"], -s["peak"]["rate"]))
        return {**base, "spots": out[:20], "unit": "집중률(%) 예측, 관광공사 모델 값"}

    # ------------------------------------------------------------------ ⑤ 서울 지하철 실시간 도착정보
    def _subway_items(self, station: str) -> list[dict]:
        """realtimeStationArrival. 정상: errorMessage.code == INFO-000 + realtimeArrivalList.
        INFO-200(해당 데이터 없음)은 빈 목록. 키는 URL 경로에 들어가므로 URL 은 로그에 남기지 않는다."""
        key = self.key("SEOUL_SUBWAY_API_KEY")
        if not key:
            raise ExternalError("no_key", "SEOUL_SUBWAY_API_KEY 없음")
        url = SUBWAY_URL.format(key=quote(key, safe=""), station=quote(station, safe=""))
        r = self._request("subway", "GET", url)
        try:
            j = r.json()
        except ValueError:
            raise ExternalError("bad_format", "subway: JSON 아님") from None
        if not isinstance(j, dict):
            raise ExternalError("bad_format", "subway: JSON 객체 아님")
        em = j.get("errorMessage") if isinstance(j.get("errorMessage"), dict) else j
        code = str(em.get("code") or "")
        if code == "INFO-200":
            return []
        if code and code != "INFO-000":
            raise ExternalError("api_error", f"subway: {code} {str(em.get('message') or '')[:60]}".strip())
        rows = j.get("realtimeArrivalList")
        if not isinstance(rows, list):
            raise ExternalError("bad_format", "subway: realtimeArrivalList 없음")
        return [x for x in rows if isinstance(x, dict)]

    def subway(self, station: str, transit: Any = None) -> dict:
        """역 이름 → 다음 열차(최대 10건)·막차 여부. 실패하면 transit.json 의 막차 시각으로 대체."""
        name = normalize_station(station)
        tt = timetable_for(name, transit)
        base = {"station": name, "source": "seoul-subway", "attribution": ATTR_SUBWAY, "fallback": False,
                "timetable": tt}
        try:
            items = self._cached(("subway", name), lambda: self._subway_items(name), ttl=SUBWAY_TTL)
        except ExternalError as e:
            return {**base, "source": "transit.json" if tt else "none", "fallback": True, "fallback_reason": e.reason, "fallback_message": _reason_ko(e.reason),
                    "trains": [], "note": "실시간 도착정보를 받지 못했어요. 막차 시각은 저장된 시간표 값입니다."
                    if tt else "실시간 도착정보도, 저장된 시간표도 없는 역입니다."}
        trains = [compact_train(x) for x in items]
        out = {**base, "trains": trains, "count": len(trains),
               "last_train_now": any(t["is_last_train"] for t in trains)}
        if not trains:
            out["note"] = "지금 도착 예정 열차 정보가 없어요(운행 종료 또는 역 이름 확인 필요)."
        return out


    # ------------------------------------------------------------------ ⑥ 서울 버스 실시간 도착정보(#321)
    def _bus_status(self, has_key: bool) -> dict:
        """state: ok(마지막 호출 성공) · fail(실패) · not_approved(키가 이 서비스에 미승인) · unknown(아직 안 부름) · no_key."""
        last = self.last.get("bus")
        if not has_key:
            state = "no_key"
        elif not last:
            state = "unknown"
        elif last.get("ok"):
            state = "ok"
        else:
            state = "not_approved" if last.get("reason") == "not_approved" else "fail"
        out = {"enabled": has_key, "key": "DATA_GO_KR_KEY", "used_by": "/api/bus/arrival", "cache_ttl_sec": BUS_TTL,
               "dataset": f"{BUS_DATASET} {BUS_SERVICE}", "operation": "getArrInfoByRouteAll", "state": state,
               "breaker_open": self.bus_breaker["open_until"] > self.clock()}
        if last and not last.get("ok"):
            out["reason"] = last.get("reason")
            out["message"] = last.get("message")
        if state == "not_approved":
            out["action"] = f"공공데이터포털(data.go.kr)에서 '{BUS_SERVICE}'({BUS_DATASET}) 활용신청"
        return out

    def _bus_items(self, route_id: str) -> list[dict]:
        """getArrInfoByRouteAll(busRouteId) → 정류소별 itemList(dict). headerCd 0 정상, 4 결과 없음(빈 목록).
        키가 이 서비스에 승인되지 않았으면 not_approved. 키가 URL 에 들어가므로 URL 은 로그·오류에 넣지 않는다."""
        key = self.key("DATA_GO_KR_KEY")
        if not key:
            raise ExternalError("no_key", "DATA_GO_KR_KEY 없음")
        r = self._request("bus", "GET", self._data_go_kr_url(BUS_URL, key, {"busRouteId": route_id}),
                          check_status=False)
        return parse_bus_items(r.status_code, r.text)

    def bus_arrival(self, route_id: str, ars_id: str | None = None, station_id: str | None = None,
                    route_name: str | None = None) -> dict:
        """노선ID + 정류소(arsId 5자리 또는 stId) → 다음 버스 2대(분·몇 정류장 전·막차). 실패하면 fallback 과 이유만."""
        rid, ars, sid = _digits_only(route_id), _digits_only(ars_id), _digits_only(station_id)
        if not rid or len(rid) > 12 or not (ars or sid) or len(ars or "") > 8 or len(sid or "") > 12:
            raise ApiError(422, "노선ID(route)와 정류소 번호(ars_id 또는 station_id)가 필요해요.", {"field": "route"})
        name = (route_name or "").strip()[:16] or None
        base = {"route_id": rid, "ars_id": ars, "station_id": sid, "route_name": name,
                "night_bus": is_night_bus(name), "source": "seoul-bus", "attribution": ATTR_BUS, "fallback": False}
        br = self.bus_breaker
        try:
            if br["open_until"] > self.clock():
                raise ExternalError(br["reason"] or "circuit_open", "bus: 회로 열림")
            items = self._cached(("bus", rid), lambda: self._bus_items(rid), ttl=BUS_TTL)
        except ExternalError as e:
            self._bus_trip(e)
            return {**base, "fallback": True, "fallback_reason": e.reason, "fallback_message": _reason_ko(e.reason),
                    "found": False, "arrivals": []}
        br["fails"] = 0
        row = next((x for x in items if (ars and _digits_only(x.get("arsId")) == ars)
                    or (sid and _digits_only(x.get("stId")) == sid)), None)
        if row is None:
            return {**base, "found": False, "arrivals": [], "note": "이 노선에서 해당 정류소의 도착정보를 찾지 못했어요."}
        return {**base, **compact_bus(row, name)}

    def _bus_trip(self, e: ExternalError) -> None:
        br = self.bus_breaker
        if br["open_until"] > self.clock():
            return
        if e.reason == "not_approved":
            br.update(open_until=self.clock() + BUS_NOT_APPROVED_SEC, reason="not_approved", fails=0)
        elif e.reason in ("timeout", "network") or e.reason.startswith("http_5"):
            br["fails"] += 1
            if br["fails"] >= BUS_TRIP_AFTER:
                br.update(open_until=self.clock() + BUS_OPEN_SEC, reason="circuit_open", fails=0)


# =========================================================================== 버스 도우미
BUS_LEFT_RE = re.compile(r"\[\s*(\d+)\s*번째\s*전\s*\]")
BUS_MS_RE = re.compile(r"(?:(\d+)\s*분)?\s*(?:(\d+)\s*초)?\s*후")


def _digits_only(v: Any) -> str | None:
    s = re.sub(r"\D", "", str(v if v is not None else ""))
    return s or None


def is_night_bus(name: str | None) -> bool:
    """심야 N버스(N13, N26, 서울 N62 등)."""
    return bool(re.match(r"^\s*(서울\s*)?N\d", str(name or ""), re.I))


def _not_approved(text: str) -> bool:
    up = text.upper()
    return any(m.upper() in up for m in NOT_APPROVED_MARKS) or bool(re.search(r"returnReasonCode>\s*(30|20)\s*<", text))


def parse_bus_items(status: int, text: str) -> list[dict]:
    """ws.bus.go.kr 응답(XML, resultType=json 도 허용) → itemList. 키 미승인은 not_approved."""
    text = (text or "").strip()
    if _not_approved(text):
        raise ExternalError("not_approved", "bus: SERVICE KEY IS NOT REGISTERED")
    if status >= 400:
        raise ExternalError(f"http_{status}", f"bus: HTTP {status}")
    if text.startswith("{"):
        try:
            j = json_mod.loads(text)
        except ValueError:
            raise ExternalError("bad_format", "bus: JSON 아님") from None
        head = j.get("msgHeader") or {}
        code, msg = str(head.get("headerCd", "")), str(head.get("headerMsg") or "")
        rows = (j.get("msgBody") or {}).get("itemList") or []
        rows = rows if isinstance(rows, list) else [rows]
    else:
        try:
            root = ET.fromstring(text.encode("utf-8"))
        except ET.ParseError:
            raise ExternalError("bad_format", "bus: XML 아님") from None
        code = (root.findtext(".//msgHeader/headerCd") or root.findtext(".//headerCd") or "").strip()
        msg = (root.findtext(".//msgHeader/headerMsg") or root.findtext(".//headerMsg") or "").strip()
        rows = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("itemList")]
    if code in ("7", "30") or _not_approved(msg):
        raise ExternalError("not_approved", f"bus: headerCd={code}")
    if code == "4":
        return []
    if code != "0":
        raise ExternalError("api_error", f"bus: headerCd={code} {msg[:60]}".strip())
    return [x for x in rows if isinstance(x, dict)]


def bus_one(row: dict, i: int) -> dict | None:
    """arrmsg{i}('3분12초후[2번째 전]', '곧 도착', '출발대기', '운행종료')·exps{i}(초)·isLast{i}(1=막차) → 한 대."""
    msg = str(row.get(f"arrmsg{i}") or "").strip()
    if not msg or "운행종료" in msg or "운행 종료" in msg:
        return None
    left = BUS_LEFT_RE.search(msg)
    secs = _int(row.get(f"exps{i}"))
    if not secs or secs <= 0:
        m = BUS_MS_RE.search(msg)
        secs = (int(m.group(1) or 0) * 60 + int(m.group(2) or 0)) if m and (m.group(1) or m.group(2)) else None
    if "곧 도착" in msg:
        status, minutes = "arriving", 0
    elif "출발대기" in msg:
        status, minutes = "waiting", (round(secs / 60) if secs else None)
    else:
        status, minutes = "running", (max(1, round(secs / 60)) if secs else None)
    return {"minutes": minutes, "seconds": secs, "stops_away": int(left.group(1)) if left else None,
            "is_last": str(row.get(f"isLast{i}") or "").strip() == "1", "status": status, "message": msg}


def compact_bus(row: dict, route_name: str | None = None) -> dict:
    name = route_name or row.get("busRouteAbrv") or row.get("rtNm") or None
    arr = [a for a in (bus_one(row, 1), bus_one(row, 2)) if a]
    ended = "운행종료" in str(row.get("arrmsg1") or "")
    return {"found": True, "route_name": name, "night_bus": is_night_bus(name), "stop_name": row.get("stNm") or None,
            "arrivals": arr[:2], "last_bus": any(a["is_last"] for a in arr), "service_ended": ended and not arr,
            "route_type": row.get("routeType") or None}


# =========================================================================== KOPIS 도우미
KOPIS_MAX_DAYS = 31        # 공연목록 기간 상한(결과 코드 05)
KOPIS_MAX_ROWS = 100       # 쪽당 행 상한(결과 코드 06)
KOPIS_DETAIL_TTL = 86400.0  # 공연상세·시설상세 24시간 캐시
KOPIS_MAX_EVENTS = 60      # 지역당 돌려줄 회차 상한
KOPIS_DEFAULT_RUNTIME = 150
KOPIS_FILL_BASE, KOPIS_FILL_TOP10, KOPIS_FILL_TOP3 = 0.75, 0.9, 0.95
KOPIS_FILL_NOTE = ("예상 관객 = 좌석 수 × 가정 점유율(기본 75%, 예매상황판 10위 안 90%, 3위 안 95%). "
                   "KOPIS 는 회차별 관객 수를 주지 않으므로 가정치")
KOPIS_UNCONFIRMED = ("공연상세 mt10id·prfruntime·dtguidance·prfage·pcseguidance, 시설상세 seatscale·la·lo·adres·mt13, "
                     "예매상황판 rnum 필드는 공식 문서로 확인하지 못해 방어적으로 읽음")
KOPIS_CODES = {"01": "bad_request", "02": "key_not_registered", "03": "api_error", "05": "bad_request",
               "06": "bad_request"}
VENUE_MAX_M = 600.0
_DAY_IDX = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}


def kopis_root(content: bytes | str) -> ET.Element:
    """KOPIS XML 을 읽고 결과 코드를 검사한다. 00 정상, 04 NODATA(빈 결과)는 빈 <dbs/> 로 돌려준다."""
    raw = content.encode("utf-8") if isinstance(content, str) else content
    text = raw.decode("utf-8", errors="replace")
    up = text.upper()
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        if "NODATA" in up:
            return ET.Element("dbs")
        if "SERVICE KEY" in up and "NOT REGISTERED" in up:
            raise ExternalError("key_not_registered", "kopis: SERVICE KEY IS NOT REGISTERED") from None
        raise ExternalError("bad_format", "kopis: XML 아님") from None
    code = msg = None
    for el in root.iter():
        t = el.tag.lower()
        if code is None and t in ("returncode", "resultcode", "returnreasoncode"):
            code = (el.text or "").strip()
        if msg is None and t in ("errmsg", "resultmsg", "returnauthmsg", "message"):
            msg = (el.text or "").strip()
    if code is None and "SERVICE KEY" in up and "NOT REGISTERED" in up:
        code = "02"
    if code in (None, "", "00", "0"):
        return root
    if code == "04":
        return ET.Element("dbs")
    reason = KOPIS_CODES.get(code, "api_error")
    raise ExternalError(reason, f"kopis: 결과 코드 {code} {(msg or '')[:80]}".strip())


def kopis_rows(content: bytes | str, tag: str) -> list[dict]:
    root = kopis_root(content)
    rows = []
    for node in root.iter(tag):
        row = {c.tag: (c.text or "").strip() for c in node if len(c) == 0}
        if row and not any(k.lower() in ("returncode", "errmsg") for k in row):
            rows.append(row)
    return rows


def parse_runtime(s: Any) -> int | None:
    """'2시간 30분' · '150분' · '약 2시간' · '1시간' → 분."""
    txt = str(s or "")
    h = re.search(r"(\d+)\s*시간", txt)
    m = re.search(r"(\d+)\s*분", txt)
    total = (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)
    return total if 10 <= total <= 720 else None


def parse_dtguidance(s: Any) -> dict[int, list[str]]:
    """'화요일 ~ 금요일(20:00), 토요일(15:00,19:00), HOL(15:00)' → {요일(월=0): ['HH:MM', ...]}. HOL 은 건너뛴다."""
    out: dict[int, set[str]] = {}
    for spec, times in re.findall(r"([^()]+)\(([^)]*)\)", str(s or "")):
        spec = spec.strip(" ,")
        hhmm = sorted({f"{int(a):02d}:{b}" for a, b in re.findall(r"(\d{1,2}):(\d{2})", times) if int(a) < 24})
        if not hhmm or "HOL" in spec.upper():
            continue
        days = [_DAY_IDX[d] for d in re.findall(r"([월화수목금토일])요일", spec)]
        if not days:
            continue
        if "~" in spec and len(days) >= 2:
            a, b = days[0], days[-1]
            days = list(range(a, b + 1)) if a <= b else list(range(a, 7)) + list(range(0, b + 1))
        for d in days:
            out.setdefault(d, set()).update(hhmm)
    return {d: sorted(v) for d, v in sorted(out.items())}


def _hav_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def facility_latlng(fac: dict) -> tuple[float, float] | None:
    la, lo = _num(fac.get("la")), _num(fac.get("lo"))
    if la is None or lo is None:
        return None
    if la > 90 and lo < 90:  # 위도·경도가 바뀌어 온 경우
        la, lo = lo, la
    return (la, lo) if 33 <= la <= 39 and 124 <= lo <= 132 else None


def nearest_place(latlng: tuple[float, float] | None, places: list[dict], max_m: float = VENUE_MAX_M) -> tuple[str | None, float | None]:
    if not latlng:
        return None, None
    best, best_d = None, None
    for p in places:
        if not isinstance(p.get("lat"), (int, float)) or not isinstance(p.get("lng"), (int, float)):
            continue
        d = _hav_m(latlng[0], latlng[1], p["lat"], p["lng"])
        if best_d is None or d < best_d:
            best, best_d = p.get("code"), d
    return (best, round(best_d)) if best_d is not None and best_d <= max_m else (None, None)


def hall_seats(fac: dict, venue_name: str) -> int | None:
    """공연장 이름 괄호 안 홀(예: '올림픽공원 (KSPO DOME)')과 시설 홀 목록(mt13)이 맞으면 그 홀 좌석, 아니면 시설 전체."""
    hall = (re.findall(r"\(([^)]+)\)", venue_name) or [""])[-1].strip()
    for h in fac.get("halls") or []:
        name = str(h.get("prfplcnm") or "")
        if hall and name and (hall in name or name in hall):
            seats = _int(h.get("seatscale"))
            if seats:
                return seats
    return _int(fac.get("seatscale"))


def fill_rate(rank: int | None) -> float:
    if rank is not None and rank <= 3:
        return KOPIS_FILL_TOP3
    if rank is not None and rank <= 10:
        return KOPIS_FILL_TOP10
    return KOPIS_FILL_BASE


def kopis_events_for(area: str, perf: dict, det: dict, fac: dict, places: list[dict], now: dt.datetime,
                     days: int) -> list[dict]:
    """공연상세의 회차 안내(dtguidance)·공연 시간(prfruntime)으로 앞으로 days 일 안 회차를 events.json 형식으로 만든다."""
    sched = parse_dtguidance(det.get("dtguidance"))
    if not sched:
        return []
    runtime = parse_runtime(det.get("prfruntime"))
    run_min = runtime or KOPIS_DEFAULT_RUNTIME
    pfrom = _kopis_date(det.get("prfpdfrom") or perf.get("start"))
    pto = _kopis_date(det.get("prfpdto") or perf.get("end"))
    venue = str(det.get("fcltynm") or perf.get("venue_name") or "")
    ll = facility_latlng(fac)
    code, dist = nearest_place(ll, places)
    code = code or _venue_code(area, venue)
    seats = hall_seats(fac, venue)
    rate = fill_rate(perf.get("boxoffice_rank"))
    genre = str(det.get("genrenm") or perf.get("genre") or "")
    kind = "concert" if ("음악" in genre or "콘서트" in str(perf.get("title") or "")) else "performance"
    out = []
    for i in range(days):
        day = (now + dt.timedelta(days=i)).date()
        iso_day = day.isoformat()
        if (pfrom and iso_day < pfrom) or (pto and iso_day > pto):
            continue
        for hhmm in sched.get(day.weekday(), []):
            h, m = map(int, hhmm.split(":"))
            start = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=KST)
            end = start + dt.timedelta(minutes=run_min)
            if end <= now:
                continue
            out.append({
                "id": f"kopis-{perf['kopis_id']}-{start:%Y%m%d%H%M}", "title": perf.get("title"), "kind": kind,
                "venue_code": code, "venue_name": venue, "hall": venue,
                "lat": ll[0] if ll else None, "lng": ll[1] if ll else None, "area": area,
                "start": start.isoformat(), "end": end.isoformat(),
                "expected_attendance": int(seats * rate) if seats else None,
                "source": "kopis", "times_known": True,
                "kopis_id": perf["kopis_id"], "genre": genre or None, "poster": perf.get("poster"),
                "runtime_min": run_min, "runtime_assumed": runtime is None, "seat_scale": seats,
                "fill_rate_assumed": rate, "boxoffice_rank": perf.get("boxoffice_rank"),
                "venue_match": ({"method": "coords", "distance_m": dist} if dist is not None else
                                {"method": "keyword"} if code else None),
                "address": fac.get("adres") or None,
                "note": "KOPIS 회차 안내로 계산한 시각. 예상 관객은 좌석 수 × 점유율",
            })
    return out


# =========================================================================== 지하철 도우미
def normalize_station(station: str) -> str:
    """'잠실새내역' → '잠실새내'. 역 이름 형식이 아니면 422."""
    s = re.sub(r"\s+", "", str(station or ""))
    if len(s) > 2 and s.endswith("역"):
        s = s[:-1]
    if not STATION_RE.match(s):
        raise ApiError(422, "역 이름 형식이 올바르지 않습니다 (예: 잠실새내).", {"field": "station"})
    return s


def timetable_for(name: str, transit: Any) -> dict | None:
    """transit.json 의 막차 정보(평일·주말, 방면별)."""
    rows = transit.get("subway") if isinstance(transit, dict) else None
    for s in rows or []:
        if isinstance(s, dict) and str(s.get("name")) == name:
            return {"lines": s.get("lines"), "last_train": s.get("last_train"),
                    "last_train_weekend": s.get("last_train_weekend"), "last_trains": s.get("last_trains"),
                    "area": s.get("area"), "source": "transit.json(시간표 기반)"}
    return None


def compact_train(x: dict) -> dict:
    secs = _int(x.get("barvlDt"))
    return {
        "line": SUBWAY_LINES.get(str(x.get("subwayId") or ""), str(x.get("subwayId") or "") or None),
        "direction": x.get("trainLineNm"),
        "updn": x.get("updnLine"),
        "destination": x.get("bstatnNm"),
        "train_type": x.get("btrainSttus"),
        "message": x.get("arvlMsg2"),
        "location": x.get("arvlMsg3"),
        "seconds": secs if secs and secs > 0 else None,  # 0 은 '진입·도착' 등 초 정보가 없는 경우
        "is_last_train": str(x.get("lstcarAt") or "") == "1",
        "received_at": x.get("recptnDt"),
    }


# =========================================================================== 파서 도우미
def _reason_ko(reason: str) -> str:
    if reason.startswith("http_"):
        return f"외부 서버가 HTTP {reason[5:]} 오류를 돌려줬어요."
    return REASON_KO.get(reason, "외부 데이터를 받지 못했어요.")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _kopis_base() -> str:
    return os.environ.get("KOPIS_BASE_URL", KOPIS_BASE).rstrip("/")


def _int(v: Any) -> int | None:
    f = _num(v)
    return int(f) if f is not None else None


def _kma_int(v: Any) -> int | None:
    f = _kma_num(v)
    return int(f) if f is not None else None


def _kopis_date(v: Any) -> str | None:
    s = re.sub(r"\D", "", str(v or ""))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else None


def _venue_code(area: str, venue: str) -> str | None:
    for words, code in AREA_META.get(area, {}).get("venues", []):
        if any(w in venue for w in words):
            return code
    return None


def _json_or_portal_error(r: httpx.Response, name: str) -> dict:
    """공공데이터포털은 키 오류 등에서 dataType=JSON 이어도 XML(OpenAPI_ServiceResponse)이나 평문을 돌려준다.
    새로 받은 키는 활성화 전까지 SERVICE_KEY_IS_NOT_REGISTERED_ERROR(HTTP 200·401·500 모두 가능)를 준다."""
    text = r.text.strip()
    if "SERVICE_KEY_IS_NOT_REGISTERED" in text or "SERVICE_ACCESS_DENIED" in text:
        raise ExternalError("key_not_registered", f"{name}: SERVICE_KEY_IS_NOT_REGISTERED_ERROR")
    if r.status_code >= 400:
        raise ExternalError(f"http_{r.status_code}", f"{name}: HTTP {r.status_code}")
    if text.startswith("<"):
        try:
            root = ET.fromstring(text.encode("utf-8"))
            msg = root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg") or root.findtext(".//resultMsg") or "XML 오류 응답"
        except ET.ParseError:
            msg = "XML 오류 응답"
        raise ExternalError("api_error", f"{name}: {msg.strip()[:80]}")
    try:
        j = r.json()
    except ValueError:
        raise ExternalError("bad_format", f"{name}: JSON 아님") from None
    if not isinstance(j, dict):
        raise ExternalError("bad_format", f"{name}: JSON 객체 아님")
    return j


def _null_flags() -> dict:
    return {"rain": None, "snow": None, "cold": None, "severe_cold": None, "wind": None}


def _kma_current(items: list[dict], base_date: str, base_time: str) -> dict | None:
    """초단기실황(T1H 기온, PTY 강수형태, RN1 1시간 강수량, WSD 풍속, REH 습도) → 현재 행."""
    v = {str(i.get("category")): i.get("obsrValue") for i in items if isinstance(i, dict)}
    tmp, wsd = _kma_num(v.get("T1H")), _kma_num(v.get("WSD"))
    if tmp is None and v.get("PTY") is None:
        return None
    t = dt.datetime.strptime(base_date + base_time, "%Y%m%d%H%M").replace(tzinfo=KST)
    return {"t": t.isoformat(), "observed": True, "tmp": tmp, "feels": wind_chill(tmp, wsd) if tmp is not None else None,
            "pop": None, "pty": _kma_int(v.get("PTY")), "pcp_mm": _pcp_mm(v.get("RN1")), "sky": None, "wsd": wsd,
            "reh": _kma_int(v.get("REH"))}


def _kma_hours(items: list[dict], now: dt.datetime, hours: int) -> list[dict]:
    by_t: dict[str, dict] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        d, t, cat = str(it.get("fcstDate", "")), str(it.get("fcstTime", "")), str(it.get("category", ""))
        if len(d) != 8 or len(t) != 4:
            continue
        by_t.setdefault(d + t, {})[cat] = it.get("fcstValue")
    start = now.replace(minute=0, second=0, microsecond=0)
    out = []
    for k in sorted(by_t):
        t = dt.datetime.strptime(k, "%Y%m%d%H%M").replace(tzinfo=KST)
        if t < start or t > start + dt.timedelta(hours=hours):
            continue
        v = by_t[k]
        tmp, wsd = _kma_num(v.get("TMP")), _kma_num(v.get("WSD"))
        out.append({"t": t.isoformat(), "tmp": tmp, "feels": wind_chill(tmp, wsd) if tmp is not None else None,
                    "pop": _kma_int(v.get("POP")), "pty": _kma_int(v.get("PTY")), "pcp_mm": _pcp_mm(v.get("PCP")),
                    "sky": _kma_int(v.get("SKY")), "wsd": wsd})
    return out


def _weather_flags(rows: list[dict]) -> tuple[dict, list[str]]:
    if not rows:
        return _null_flags(), ["예보 시간대 자료가 없어요"]
    pty = [r["pty"] or 0 for r in rows]
    pop = [r["pop"] or 0 for r in rows]
    tmps = [r["tmp"] for r in rows if r["tmp"] is not None]
    feels = [r["feels"] for r in rows if r["feels"] is not None]
    winds = [r["wsd"] for r in rows if r["wsd"] is not None]
    # PTY: 단기예보 0 없음·1 비·2 비/눈·3 눈·4 소나기, 초단기실황은 5 빗방울·6 빗방울눈날림·7 눈날림 추가
    rain = any(p in (1, 2, 4, 5, 6) for p in pty) or max(pop) >= 60 or any(r["pcp_mm"] >= 1 for r in rows)
    snow = any(p in (2, 3, 6, 7) for p in pty)
    tmin = min(tmps) if tmps else None
    fmin = min(feels) if feels else tmin
    cold = tmin is not None and tmin <= 0
    severe = fmin is not None and fmin <= -10
    wind = bool(winds) and max(winds) >= 9
    reasons = []
    if rain:
        reasons.append(f"강수 가능성 최대 {max(pop)}%")
    if snow:
        reasons.append("눈 예보")
    if tmin is not None:
        reasons.append(f"최저 {tmin:.0f}℃, 체감 {fmin:.0f}℃")
    if wind:
        reasons.append(f"바람 최대 {max(winds):.0f}m/s")
    return {"rain": rain, "snow": snow, "cold": cold, "severe_cold": severe, "wind": wind}, reasons


# =========================================================================== 서버 연결
@dataclass
class ServerDeps:
    """main.py 의 상태·도우미를 O8·O9 라우트에 넘긴다(순환 import 없이)."""

    st: Any                                   # main.AppState (engine, store, cache)
    area_ids: Callable[[], list[str]]
    area_center: Callable[[str], dict | None]
    ensure_area: Callable[[str | None], None]
    scored_alleys: Callable[[], list[dict]]
    sniff_image: Callable[[bytes], str | None]
    check_image_pixels: Callable[[bytes], tuple[int, int] | None]
    allowed_image_types: set[str]
    round_up_10min: Callable[[dt.datetime], dt.datetime]
    booking_store: Any = None                 # 예약 저장소(시연 행사 규칙 #62·#83). register_booking_routes 뒤에 채운다
    preference: Any = None                    # 취향 모델(preference.PreferenceService). 컨시어지도 같은 순서를 쓴다(#127)


def register_external_routes(app: FastAPI, deps: ServerDeps, service: ExternalService | None = None) -> None:
    """`/api/external/*` 등록. 서비스는 app.state.external 에 두어 테스트가 바꿔 끼울 수 있다."""
    app.state.external = service or ExternalService()
    st = deps.st

    def svc() -> ExternalService:
        return app.state.external

    def need_area(area: str) -> str:
        deps.ensure_area(area)
        return area

    @app.get("/api/external/status")
    def external_status():
        body = svc().status()
        ai = getattr(app.state, "ai", None)
        if ai is not None and hasattr(ai, "status"):
            body["ai"] = ai.status()
        return ok(body)

    @app.get("/api/external/weather")
    def external_weather(area: str = Query("jamsil", max_length=32)):
        need_area(area)
        return ok(svc().weather(area, deps.area_center(area)))

    @app.get("/api/external/events")
    def external_events(area: str | None = Query(None, max_length=32)):
        """공연 목록. area 가 없거나 all 이면 서울 전체(핵심 3개 지역 밖은 area="auto" + lat/lng, #309)."""
        if area in (None, "", "all"):
            area = None
        else:
            need_area(area)
        return ok(svc().events(area, st.store.get("events", []) or [], places=st.store.get("places", None) or []))

    @app.get("/api/external/crowd")
    def external_crowd(area: str = Query("jamsil", max_length=32)):
        need_area(area)
        return ok(svc().crowd(area))

    @app.get("/api/external/subway")
    def external_subway(station: str = Query(..., min_length=1, max_length=24)):
        return ok(svc().subway(station, st.store.get("transit", None)))

    @app.get("/api/bus/arrival")
    def bus_arrival(route: str = Query(..., min_length=1, max_length=12, description="서울 노선ID(busRouteId, ODsay busLocalBlID)"),
                    ars_id: str | None = Query(None, max_length=8, description="정류소 번호 5자리(ODsay startArsID)"),
                    station_id: str | None = Query(None, max_length=12, description="정류소 고유ID(stId)"),
                    name: str | None = Query(None, max_length=16, description="노선 이름(예: N13, 3216)")):
        """귀가 경로 버스 구간의 다음 버스 2대(#321). 25초 캐시. 실패하면 fallback: true 와 이유만 준다."""
        return ok(svc().bus_arrival(route, ars_id, station_id, name))

    @app.get("/api/external/buzz")
    def external_buzz(area: str = Query("jamsil", max_length=32), limit: int = Query(30, ge=1, le=100)):
        """야간 모멘텀 지수(키 불필요, 저장 데이터). 기준 분포는 서울 전체 상권."""
        need_area(area)
        key = ("night_momentum", area, limit)
        hit = st.cache.get(key)
        if hit is None:
            alleys = st.store.get("alleys", []) or []
            reference = st.store.get("alley_features_all", None)
            hit = night_momentum(area, alleys, reference if isinstance(reference, list) else None, limit=limit)
            st.cache.put(key, hit, ttl=3600)
        return ok(hit)


def _odsay_status() -> dict:
    from . import transit_route
    return transit_route.status()
