"""요청 검증용 pydantic 모델 (SPEC §4·§5 를 그대로 따른다).

엔진 함수 입력을 바꾸지 않도록 알 수 없는 필드는 대체로 통과시킨다(extra="allow").
"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal, TypedDict

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

KST = dt.timezone(dt.timedelta(hours=9))


def now_kst() -> dt.datetime:
    return dt.datetime.now(KST).replace(microsecond=0)


def now_iso() -> str:
    return now_kst().isoformat()


def normalize_iso(value: str) -> str:
    """ISO 8601 문자열을 검사하고 시간대가 없으면 +09:00 을 붙인다."""
    if not isinstance(value, str):
        raise ValueError("ISO 8601 문자열이어야 합니다")
    s = value.strip()
    if not s or len(s) > 40:
        raise ValueError("ISO 8601 시각 형식이 아닙니다")
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("ISO 8601 시각 형식이 아닙니다 (예: 2026-12-12T21:30:00+09:00)") from None
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return t.isoformat()


IsoTime = Annotated[str, AfterValidator(normalize_iso)]
AreaId = Annotated[str, Field(min_length=2, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")]
ShortText = Annotated[str, Field(max_length=100)]


class LatLng(BaseModel):
    model_config = ConfigDict(extra="allow")
    lat: float = Field(ge=33.0, le=39.0, description="위도(WGS84)")
    lng: float = Field(ge=124.0, le=132.0, description="경도(WGS84)")


class ParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    defaults: dict[str, Any] | None = None


class PartyAges(BaseModel):
    """일행 연령 구성(#379). 성인=만 19세 이상, 청소년=만 13~18세, 어린이=만 12세 이하. party_size 는 이 합계다.

    어린이는 보호자(성인 또는 청소년) 없이 밤 일정을 짤 수 없다. 청소년만의 일행은 허용한다."""
    adult: int = Field(0, ge=0, le=12)
    teen: int = Field(0, ge=0, le=12)
    child: int = Field(0, ge=0, le=12)

    @model_validator(mode="after")
    def _shape(self):
        total = self.adult + self.teen + self.child
        if not 1 <= total <= 12:
            raise ValueError("인원 합계는 1~12명이어야 합니다")
        if self.child and not (self.adult or self.teen):
            raise ValueError("어린이는 보호자(성인 또는 청소년)와 함께여야 합니다")
        return self

    @property
    def total(self) -> int:
        return self.adult + self.teen + self.child


class PlanRequest(BaseModel):
    """router.plan_packages 의 req (SPEC §4)."""

    model_config = ConfigDict(extra="allow")
    area: AreaId = "jamsil"
    mode: Literal["event", "daily", "foreign"] = "daily"
    event_id: ShortText | None = None
    start: IsoTime | None = None
    date: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = Field(
        None, description="코스 날짜(KST, YYYY-MM-DD). start 가 없을 때 그 날짜의 행사 끝(행사) 또는 21:00(공연 없이)로 시작을 정한다(#633)")
    duration_min: int = Field(180, ge=30, le=720)
    party_size: int = Field(2, ge=1, le=12)
    party_ages: PartyAges | None = Field(None, description="연령 구성 {adult, teen, child}. 있으면 합계가 party_size 가 된다(#379)")
    budget_per_person: int = Field(50000, ge=0, le=2_000_000)
    prefs: list[ShortText] = Field(default_factory=list, max_length=20)
    home: LatLng | None = None
    gender: ShortText | None = None
    lang: Literal["ko", "en"] = "ko"
    district_scope: Literal["same_gu", "any"] | None = Field(
        None, description="골목 범위: same_gu(행사 기본, 행사장과 같은 자치구) | any(구 경계 무시). 없으면 엔진 기본값")
    center: LatLng | None = Field(None, description="area='auto' 일 때 동선 중심. 3개 지역 밖이면 기본 모드(#226)")
    place_query: Annotated[str, Field(min_length=1, max_length=60)] | None = Field(
        None, description="area='auto' 이고 center 가 없을 때 장소 이름(서버가 카카오 키워드 검색으로 좌표화)")
    # 계약 #230: 기본값이면 지금 결과와 같다
    indoor: bool = Field(False, description="실내 위주(바깥 장소 제외, 가게 사이 도보 600m 이하)")
    home_mode: Literal["transit", "car", "taxi"] = Field("transit", description="귀가 수단. car·taxi면 막차 가드 없음")
    drink: bool = Field(True, description="자차일 때 술을 마시면 대리운전, false면 주점 제외")
    no_alcohol: bool = Field(False, description="술을 빼 달라는 요청(#649). true면 이동 수단과 상관없이 술 중심 가게를 후보에서 뺀다")
    home_by: IsoTime | None = Field(None, description="귀가 마감 시각(집 도착). 시작 시각(start)과 따로 받는다(#649). 코스 길이는 duration_min 으로 정해진다")
    car_from: LatLng | None = Field(None, description="차가 있는 곳. 없으면 출발점")

    @model_validator(mode="after")
    def _party_total(self):
        if self.party_ages is not None:
            self.party_size = self.party_ages.total
        return self


class SimulateRequest(BaseModel):
    area: AreaId = "jamsil"
    event_id: ShortText | None = None
    n_users: int = Field(500, ge=10, le=5000)
    seed: int = Field(7, ge=0, le=1_000_000)
    adoption: float | None = Field(None, ge=0.005, le=1.0, description="패키지 구매 비율. 없으면 엔진 기본값(0.3)")
    compliance: float | None = Field(None, ge=0.0, le=1.0,
                                     description="구매 일행 중 배정을 따르는 비율(가정). 없으면 엔진 기본값(0.75)")
    calibration: Literal["fitted-2023-25", "fitted-concert", "legacy"] | None = Field(
        None, description="퇴장 분포: 없으면 행사 종류로(공연·축제 fitted-concert, 스포츠·모름 fitted-2023-25) | "
                          "legacy(이전 엔진, 비교용)")
    district_scope: Literal["same_gu", "any"] | None = Field(
        None, description="패키지 골목 범위: same_gu(기본) | any. 없으면 엔진 기본값")


class Buyer(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: ShortText
    gender: ShortText | None = None
    home: LatLng
    end_window: list[IsoTime] = Field(min_length=2, max_length=2)
    area: AreaId


class GroupsRequest(BaseModel):
    buyers: list[Buyer] = Field(min_length=1, max_length=2000)
    max_size: int = Field(4, ge=2, le=8)

    @field_validator("buyers")
    @classmethod
    def _unique_ids(cls, v: list[Buyer]) -> list[Buyer]:
        ids = [b.id for b in v]
        if len(set(ids)) != len(ids):
            raise ValueError("buyers 의 id 가 중복되었습니다")
        return v


# --------------------------------------------------------------------------- O8 (SPEC-v2): AI 기능
Lang = Literal["ko", "en", "ja", "zh"]
CONCIERGE_MAX_CHARS = 8000


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ConciergeRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=20)
    area: AreaId | None = None
    lang: Lang = "ko"
    event_id: str | None = Field(None, max_length=100)  # 관객이 '내 공연'으로 고른 행사(없으면 #62 규칙: 시연 행사 우선)
    mode: Literal["event", "daily", "foreign"] | None = None  # 앱이 이미 아는 이용 방식(있으면 공연 여부를 묻지 않는다, #224)
    # 여행 중 도움(#276): 내 예약 id(이 세션의 예약만)와 현재 위치. 있으면 일정 설명·남은 일정 제안·이동 수단 비교 도구가 켜진다
    booking_id: str | None = Field(None, max_length=100)
    position: LatLng | None = None
    # 홈 탑승권에서 이미 아는 값(선택, #275). 있으면 귀가지를 다시 묻지 않고, 첫 턴에 "오늘 밤" 카드가 막차를 계산한다.
    home: LatLng | None = None
    home_name: str | None = Field(None, max_length=40)
    # area="auto"(핵심 3개 지역 밖 공연, #309)일 때 공연장 좌표. 없으면 event_id 로 찾은 공연의 좌표를 쓴다
    center: LatLng | None = None
    arrive_by: str | None = Field(None, max_length=40, description="귀가 도착 희망 시각(HH:MM 또는 ISO 8601)")
    # 앱(홈 탑승권)에서 고른 날짜·시작 시각(공연 없이 이용, ISO 8601, #756). 있으면 시작 시각을 다시 묻지 않고,
    # 대화에서 '10시부터'처럼 시각만 말하면 이 날짜의 그 시각으로 읽는다
    start: str | None = Field(None, max_length=40, description="앱이 고른 시작 시각(ISO 8601)")
    # 앱이 이미 아는 일행 연령 구성(#379). 있으면 인원을 다시 묻지 않고, 청소년·어린이 규칙을 컨텍스트로 모델에 알린다
    party_ages: PartyAges | None = None
    # 확인 15: AI가 25초 안에 답하지 못했을 때 화면이 같은 말을 규칙으로만 다시 계산하게 한다(Claude 를 부르지 않는다)
    rule_only: bool = False

    @field_validator("messages")
    @classmethod
    def _shape(cls, v: list[ChatMessage]) -> list[ChatMessage]:
        if v[-1].role != "user":
            raise ValueError("마지막 메시지는 user 여야 합니다")
        if sum(len(m.content) for m in v) > CONCIERGE_MAX_CHARS:
            raise ValueError(f"대화 전체 길이는 {CONCIERGE_MAX_CHARS}자 이하여야 합니다")
        return v


# 응답 `cards`(선택, 없으면 []): 화면이 도구 결과를 UI 로 그리기 위한 작은 JSON. 응답 본문은 타입을 강제하지 않고
# 아래 TypedDict 는 server/cards.py 가 만드는 모양을 적어 둔 문서다. 모르는 type 은 화면이 무시한다.
class CardStop(TypedDict):
    name: str | None
    kind: str | None
    lat: float | None
    lng: float | None
    time: str | None  # "HH:MM"
    # + review_url(선택): 카카오맵 장소 링크(real_place.place_url). 있을 때만 키가 있다 → "카카오맵 리뷰 보기"


class PlanCard(TypedDict):  # type="plan": 패키지마다 하나(최대 3), 화면에 나가는 최종 packages 기준
    type: Literal["plan"]
    package_id: str | None
    index: int
    title: str | None
    stops: list[CardStop]
    home: dict | None  # {name, lat, lng} | None
    price: dict        # {package_total, list_total, saving} 1인당 원


class LastTrainCard(TypedDict, total=False):  # type="last_train": 시간표면 방면마다, 실시간 막차면 time=None + seconds
    type: Literal["last_train"]
    station: str | None
    line: str | None
    direction: str | None
    time: str | None  # "HH:MM"
    live: bool
    seconds: int | None


class WeatherCard(TypedDict):  # type="weather": 예보를 못 받았으면 카드 없음
    type: Literal["weather"]
    area: str | None
    temp_c: float | None
    feels_c: float | None
    flags: dict  # rain·snow·cold·severe_cold·wind (bool | None)
    reasons: list[str]
    indoor_recommended: bool | None


class TonightCard(TypedDict):  # type="tonight": 첫 턴(조건을 아직 묻는 중)에 한 번. 아는 것이 하나도 없으면 카드 없음(#275)
    type: Literal["tonight"]
    event: dict | None       # {name, end(ISO)} | None
    weather: dict | None     # {kind: rain|snow|cold|heat, label, t(ISO), temp_c, feels_c} | None (경보가 있을 때만)
    last_train: dict | None  # {station, line, direction, time("HH:MM")} | None (귀가지를 알 때만)
    crowd: dict | None       # {level: low|normal|busy|crowded, label} | None (행사장 주변, 행사 종료 무렵 예측)


class PlacesCard(TypedDict):  # type="places": list_alleys 결과(최대 5곳). distance_m·url 은 아직 없다
    type: Literal["places"]
    area: str | None
    items: list[dict]  # {name, category, lat, lng, code} (+ review_url: 카카오맵 장소 링크, 있을 때만)


class SourcesCard(TypedDict):  # type="sources": 웹 검색 출처(제목·주소만, 최대 5건)
    type: Literal["sources"]
    items: list[dict]  # {title, url}


class ReplanOption(TypedDict, total=False):  # replan 카드의 안 하나. 적용되지 않는 제안이다(#276)
    label: str
    changes: list[dict]              # [{from: 원래 가게 | None(추가), to: 새 가게}]
    stops: list[CardStop]            # 남은 일정 전체(새 시각)
    arrive_home: str | None          # "HH:MM"
    last_train_margin_min: int | None  # 역 도착 뒤 막차까지 남는 분(택시 귀가면 None)
    approx: bool
    last_train: str | None
    station: str | None
    leave_by: str | None             # 막차를 타려면 마지막 가게를 나서야 하는 시각
    buffer_ok: bool | None           # 막차 30분 전 도착 규칙을 지키는지
    home_mode: str                   # subway | taxi
    home_fare_won: int | None


class ReplanCard(TypedDict):  # type="replan": 남은 일정 대안 최대 2개
    type: Literal["replan"]
    advisory: bool                   # 항상 true: 서버는 일정을 바꾸지 않는다
    options: list[ReplanOption]
    current: dict                    # 원래 남은 일정의 arrive_home·last_train_margin_min·last_train·station
    notes: list[str]


class ModeItem(TypedDict, total=False):
    mode: str                        # walk | bike | subway | bus | taxi
    minutes: int
    approx: bool
    fare_won: int
    arrive: str                      # "HH:MM"
    last_train_margin_min: int
    last_train: str
    last_train_ok: bool
    note: str


class ModesCard(TypedDict):  # type="modes": 지금 위치 → 다음 곳(또는 집) 이동 수단별 소요 시간
    type: Literal["modes"]
    to: str | None
    items: list[ModeItem]


class DescribeAlleyRequest(BaseModel):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[0-9A-Za-z_-]+$")
    lang: Lang = "ko"
