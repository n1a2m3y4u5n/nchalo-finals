"""서울시 실시간 도시데이터(citydata) 호출과 요약.

http://openapi.seoul.go.kr:8088/{key}/json/citydata/1/5/{code}
- SEOUL_API_KEY 환경변수가 있으면 그 키로 121곳 모두 호출
- 없으면 샘플 키(`sample`)로 POI009(광화문·덕수궁)만 호출, 나머지는 engine.congestion 예측
- 5초 타임아웃, 60초 메모리 캐시, 실패하면 예측값으로 대체
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any, Awaitable, Callable

import httpx

log = logging.getLogger("nchalo.server")

CITYDATA_URL = "http://openapi.seoul.go.kr:8088/{key}/json/citydata/1/5/{code}"
SAMPLE_KEY = "sample"
SAMPLE_CODES = {"POI009"}
CODE_RE = re.compile(r"^POI\d{3}$")
ATTRIBUTION = "출처: 서울 열린데이터광장 (서울시 실시간 도시데이터, OA-21285)"


class RealtimeError(Exception):
    pass


# --------------------------------------------------------------------------- 값 변환
def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "null", "None"):
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return f


def _int(v: Any) -> int | None:
    f = _num(v)
    return int(round(f)) if f is not None else None


def _str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _str_na(v: Any) -> str | None:
    """'-' 같은 '값 없음' 표시를 None 으로."""
    s = _str(v)
    return None if s in (None, "-", "null", "None") else s


def _time(v: Any) -> str | None:
    """'2026-11-24 09:55' · '20261124 1010' · '202611241100' · '20261124' → ISO(+09:00)."""
    s = _str(v)
    if not s:
        return None
    digits = re.sub(r"\D", "", s)
    try:
        if len(digits) >= 12:
            return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}T{digits[8:10]}:{digits[10:12]}:00+09:00"
        if len(digits) == 8:
            return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}"
    except IndexError:
        pass
    return s


def _first(v: Any) -> dict:
    if isinstance(v, list):
        return v[0] if v and isinstance(v[0], dict) else {}
    return v if isinstance(v, dict) else {}


def _range(d: dict, prefix: str) -> dict:
    return {"min": _int(d.get(f"{prefix}_MIN")), "max": _int(d.get(f"{prefix}_MAX"))}


def _boardings(d: dict, kind: str) -> dict | None:
    """kind: SUB | BUS. 5·10·30분 이내와 당일 누적 승차(GTON)·하차(GTOFF)."""
    if not d:
        return None
    out: dict[str, Any] = {"stations": _int(d.get(f"{kind}_STN_CNT")), "date": _time(d.get(f"{kind}_STN_TIME"))}
    for label, key in (("5min", "5WTHN"), ("10min", "10WTHN"), ("30min", "30WTHN"), ("today", "ACML")):
        out[label] = {
            "board": _range(d, f"{kind}_{key}_GTON_PPLTN"),
            "alight": _range(d, f"{kind}_{key}_GTOFF_PPLTN"),
        }
    return out


# --------------------------------------------------------------------------- 파서
def result_code(raw: dict) -> tuple[str | None, str | None]:
    r = raw.get("RESULT") if isinstance(raw, dict) else None
    if not isinstance(r, dict):
        return None, None
    code = r.get("RESULT.CODE", r.get("CODE"))
    msg = r.get("RESULT.MESSAGE", r.get("MESSAGE"))
    return _str(code), _str(msg)


def parse_citydata(raw: dict) -> dict:
    """실시간 도시데이터 응답을 프런트엔드용 요약으로 줄인다. 형식이 틀리면 RealtimeError."""
    if not isinstance(raw, dict):
        raise RealtimeError("응답이 JSON 객체가 아닙니다")
    city = raw.get("CITYDATA")
    if isinstance(city, list):
        city = city[0] if city else None
    if not isinstance(city, dict):
        code, msg = result_code(raw)
        raise RealtimeError(f"CITYDATA 없음 ({code}: {msg})")

    live = _first(city.get("LIVE_PPLTN_STTS"))
    if not live:
        raise RealtimeError("LIVE_PPLTN_STTS 없음")

    ages = {}
    for a in ("0", "10", "20", "30", "40", "50", "60", "70"):
        ages[a] = _num(live.get(f"PPLTN_RATE_{a}"))

    forecast = []
    for f in (live.get("FCST_PPLTN") or [])[:12]:
        if not isinstance(f, dict):
            continue
        forecast.append({
            "time": _time(f.get("FCST_TIME")),
            "level": _str(f.get("FCST_CONGEST_LVL")),
            "people_min": _int(f.get("FCST_PPLTN_MIN")),
            "people_max": _int(f.get("FCST_PPLTN_MAX")),
        })

    w = _first(city.get("WEATHER_STTS"))
    weather = None
    if w:
        weather = {
            "time": _time(w.get("WEATHER_TIME")),
            "temp_c": _num(w.get("TEMP")),
            "max_temp_c": _num(w.get("MAX_TEMP")),
            "min_temp_c": _num(w.get("MIN_TEMP")),
            "humidity": _num(w.get("HUMIDITY")),
            "wind_ms": _num(w.get("WIND_SPD")),
            "precipitation": _str_na(w.get("PRECIPITATION")),
            "precip_type": _str(w.get("PRECPT_TYPE")),
            "precip_message": _str(w.get("PCP_MSG")),
            "sunset": _str(w.get("SUNSET")),
            "air": {
                "level": _str(w.get("AIR_IDX")),
                "value": _num(w.get("AIR_IDX_MVL")),
                "message": _str(w.get("AIR_MSG")),
                "pm10": _num(w.get("PM10")),
                "pm10_level": _str(w.get("PM10_INDEX")),
                "pm25": _num(w.get("PM25")),
                "pm25_level": _str(w.get("PM25_INDEX")),
            },
            "next_hours": [
                {"time": _time(h.get("FCST_DT")), "temp_c": _num(h.get("TEMP")),
                 "rain_chance": _num(h.get("RAIN_CHANCE")), "sky": _str(h.get("SKY_STTS")),
                 "precip_type": _str(h.get("PRECPT_TYPE"))}
                for h in (w.get("FCST24HOURS") or [])[:12] if isinstance(h, dict)
            ],
        }

    events = []
    for e in (city.get("EVENT_STTS") or [])[:10]:
        if not isinstance(e, dict):
            continue
        events.append({
            "name": _str(e.get("EVENT_NM")),
            "period": _str(e.get("EVENT_PERIOD")),
            "place": _str(e.get("EVENT_PLACE")),
            "lat": _num(e.get("EVENT_Y")),
            "lng": _num(e.get("EVENT_X")),
            "url": _str(e.get("URL")),
            "thumbnail": _str(e.get("THUMBNAIL")),
        })

    c = city.get("LIVE_CMRCL_STTS") if isinstance(city.get("LIVE_CMRCL_STTS"), dict) else {}
    commerce = None
    if c:
        commerce = {
            "level": _str(c.get("AREA_CMRCL_LVL")),
            "payment_count": _int(c.get("AREA_SH_PAYMENT_CNT")),
            "payment_amount": {"min": _int(c.get("AREA_SH_PAYMENT_AMT_MIN")),
                               "max": _int(c.get("AREA_SH_PAYMENT_AMT_MAX"))},
            "time": _time(c.get("CMRCL_TIME")),
            "categories": [
                {"large": _str(r.get("RSB_LRG_CTGR")), "mid": _str(r.get("RSB_MID_CTGR")),
                 "level": _str(r.get("RSB_PAYMENT_LVL")), "payment_count": _int(r.get("RSB_SH_PAYMENT_CNT")),
                 "merchants": _int(r.get("RSB_MCT_CNT"))}
                for r in (c.get("CMRCL_RSB") or []) if isinstance(r, dict)
            ],
        }

    road = (city.get("ROAD_TRAFFIC_STTS") or {}).get("AVG_ROAD_DATA") if isinstance(
        city.get("ROAD_TRAFFIC_STTS"), dict) else None
    road_out = None
    if isinstance(road, dict) and road:
        road_out = {"level": _str(road.get("ROAD_TRAFFIC_IDX")), "speed_kmh": _num(road.get("ROAD_TRAFFIC_SPD")),
                    "message": _str(road.get("ROAD_MSG"))}

    stations = []
    for s in (city.get("SUB_STTS") or [])[:10]:
        if isinstance(s, dict):
            stations.append({"name": _str(s.get("SUB_STN_NM")), "line": _str(s.get("SUB_STN_LINE")),
                             "lat": _num(s.get("SUB_STN_Y")), "lng": _num(s.get("SUB_STN_X"))})

    sub = _boardings(city.get("LIVE_SUB_PPLTN") if isinstance(city.get("LIVE_SUB_PPLTN"), dict) else {}, "SUB")
    if sub is not None:
        sub["nearby"] = stations
    bus = _boardings(city.get("LIVE_BUS_PPLTN") if isinstance(city.get("LIVE_BUS_PPLTN"), dict) else {}, "BUS")

    pmin, pmax = _int(live.get("AREA_PPLTN_MIN")), _int(live.get("AREA_PPLTN_MAX"))
    return {
        "code": _str(city.get("AREA_CD")) or _str(live.get("AREA_CD")),
        "name": _str(city.get("AREA_NM")) or _str(live.get("AREA_NM")),
        "simulated": False,
        "congestion": {
            "level": _str(live.get("AREA_CONGEST_LVL")),
            "message": _str(live.get("AREA_CONGEST_MSG")),
            "time": _time(live.get("PPLTN_TIME")),
        },
        "population": {
            "min": pmin,
            "max": pmax,
            "male_rate": _num(live.get("MALE_PPLTN_RATE")),
            "female_rate": _num(live.get("FEMALE_PPLTN_RATE")),
            "resident_rate": _num(live.get("RESNT_PPLTN_RATE")),
            "non_resident_rate": _num(live.get("NON_RESNT_PPLTN_RATE")),
            "age_rates": ages,
            "replaced": _str(live.get("REPLACE_YN")) == "Y",
        },
        "forecast": forecast,
        "transit": {"subway": sub, "bus": bus},
        "road": road_out,
        "weather": weather,
        "events": events,
        "commerce": commerce,
    }


# --------------------------------------------------------------------------- 서비스
class RealtimeService:
    def __init__(self, ttl: float = 60.0, timeout: float = 5.0, transport: httpx.AsyncBaseTransport | None = None,
                 url_template: str = CITYDATA_URL, clock: Callable[[], float] = time.monotonic):
        self.ttl = ttl
        self.timeout = timeout
        self.transport = transport  # 테스트용 httpx.MockTransport
        self.url_template = url_template
        self.clock = clock
        self._cache: dict[str, tuple[float, dict]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.calls = 0  # 외부 호출 횟수(테스트·모니터링)

    @staticmethod
    def env_key() -> str | None:
        k = os.environ.get("SEOUL_API_KEY", "").strip()
        return k or None

    def key_for(self, code: str) -> tuple[str | None, str]:
        """(사용할 키, 키 종류). 키가 None 이면 예측값을 쓴다."""
        k = self.env_key()
        if k:
            return k, "env"
        if code in SAMPLE_CODES:
            return SAMPLE_KEY, "sample"
        return None, "none"

    def cached(self, code: str) -> dict | None:
        hit = self._cache.get(code)
        if hit and hit[0] > self.clock():
            return hit[1]
        return None

    def store(self, code: str, value: dict) -> None:
        self._cache[code] = (self.clock() + self.ttl, value)
        if len(self._cache) > 500:
            now = self.clock()
            for k in [k for k, (exp, _) in self._cache.items() if exp <= now]:
                self._cache.pop(k, None)

    async def fetch_raw(self, code: str, key: str) -> dict:
        url = self.url_template.format(key=key, code=code)
        self.calls += 1
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport,
                                     headers={"User-Agent": "nchalo-seoul-night/0.1"}) as client:
            r = await client.get(url)
        if r.status_code != 200:
            raise RealtimeError(f"HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise RealtimeError("JSON 이 아닌 응답") from None

    async def get(self, code: str, simulate: Callable[[str], Awaitable[dict]]) -> dict:
        hit = self.cached(code)
        if hit is not None:
            return {**hit, "cache": "hit"}
        lock = self._locks.setdefault(code, asyncio.Lock())
        async with lock:
            hit = self.cached(code)
            if hit is not None:
                return {**hit, "cache": "hit"}
            value = await self._build(code, simulate)
            self.store(code, value)
            return {**value, "cache": "miss"}

    async def _build(self, code: str, simulate: Callable[[str], Awaitable[dict]]) -> dict:
        key, kind = self.key_for(code)
        fetched_at = time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(time.time() + 9 * 3600))
        if key is None:
            out = await simulate(code)
            out.update({"fallback_reason": "SEOUL_API_KEY 미설정: 샘플 키는 POI009(광화문·덕수궁)만 지원합니다.",
                        "key": "none", "fetched_at": fetched_at})
            return out
        try:
            raw = await self.fetch_raw(code, key)
            summary = parse_citydata(raw)
            summary.update({"source": "seoul_citydata", "key": kind, "fetched_at": fetched_at,
                            "attribution": ATTRIBUTION})
            return summary
        except (httpx.HTTPError, RealtimeError) as e:
            reason = f"{type(e).__name__}: {e}".replace(key, "***")
            log.warning("실시간 도시데이터 %s 호출 실패, 예측값 사용: %s", code, reason)
            out = await simulate(code)
            out.update({"fallback_reason": f"실시간 도시데이터 호출 실패: {reason}", "key": kind,
                        "fetched_at": fetched_at})
            return out
