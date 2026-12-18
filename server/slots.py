"""AI 상담 조건 슬롯(#224): 동선 설계에 필요한 조건을 대화 전체에서 읽고, 아직 못 들은 것을 순서대로 묻는다.

슬롯 순서: indoor(날씨가 나쁠 때만: 실내 위주로 짤지) → show(공연 여부·어느 공연) → party(인원) → budget(1인 예산)
→ time(시작 시각·노는 시간) → home(귀가지와 귀가 수단 home_mode: transit 기본·car·taxi, 막차 계산)
→ drink(자차일 때만: 술 마실지, 마시면 대리운전 귀가) → prefs(취향: 먹고 싶은 것·분위기·못 먹는 것).
- 날씨: 앱이 기상청 예보(get_weather 와 같은 자료)에서 비·눈, 체감 -5도 이하, 33도 이상을 찾으면 weather_alert 로 넘기고,
  그때만 indoor 를 먼저 묻는다(빠른 답 "실내 위주로"·"상관없어요").
- 계획 요청에는 indoor·home_mode·drink 를 optional 필드로 싣는다(엔진이 아직 모르면 무시된다).
- 사용자 말은 턴마다 엔진 nlp.parse_request(규칙 파서)로 읽는다. 각 턴은 "그 턴 직전에 비어 있던 첫 슬롯"에 대한
  답으로 보고, 숫자만 말한 답("3", "5")·동네 이름만 말한 답("마곡")·자유 문장 취향도 그 슬롯으로 받는다.
- "알아서/상관없어/아무거나"는 그 슬롯을 기본값으로 정한다. "나머지 다 알아서"는 남은 슬롯을 모두 기본값으로 정한다.
- 앱이 이미 행사(event_id)나 모드를 보냈으면 show 는 묻지 않는다.
AI 경로(Claude)와 규칙 경로가 같은 함수를 쓴다: 빠진 슬롯이 있으면 계획하지 않고 다음 질문을 한다.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import taste as taste_mod
from .demo_event import prefer_demo_event

SLOTS = ("indoor", "show", "party", "budget", "time", "home", "drink", "prefs")
INDOOR_OPTIONS = {"ko": ["실내 위주로", "상관없어요"], "en": ["Mostly indoors", "Doesn't matter"],
                  "ja": ["屋内中心で", "気にしない"], "zh": ["以室内为主", "无所谓"]}

WAIVE_RE = re.compile(r"알아서|상관\s*(?:없|업)|아무거나|아무\s*(?:데나|때나|거나)|몰라|모르겠|추천해\s*줘|정해\s*줘|"
                      r"맘대로|마음대로|패스|whatever|up to you|don'?t care|no preference|anything is fine|you decide",
                      re.I)
WAIVE_ALL_RE = re.compile(r"(?:나머지|전부|모두|다른\s*건)\s*(?:다\s*)?(?:알아서|상관\s*없|아무거나)|다\s*알아서|"
                          r"(?:the rest|everything else)\b.*(?:up to you|whatever|don'?t care)", re.I)
# web/js/conditions.js 의 NO_SHOW_RE 와 같은 규칙(공연 없이 이용)
NO_SHOW_RE = re.compile(r"(공연|콘서트|경기|행사|팬미팅)\s*(은|는|을|를)?\s*(안|않|없|말고)|(공연|콘서트|경기)\s*없이|안\s*봐|"
                        r"안\s*보고|그냥\s*(놀러|나왔|왔|산책|한잔|술)|놀러\s*(왔|나왔)|퇴근\s*(하고|후|길)|"
                        r"no\s+(show|event|concert|game)|not\s+(at|from|going\s+to)\s+(a|the)?\s*(show|concert|game)|"
                        r"just\s+(hanging|visiting|out|here)", re.I)
NO_ANSWER_RE = re.compile(r"^\s*(?:아니|아뇨|아님|없어|없어요|없습니다|노|no\b|nope|nah)", re.I)
YES_ANSWER_RE = re.compile(r"^\s*(?:네|넵|예|응|어|맞아|봐요|봐|보고|봤|yes|yeah|yep|sure)", re.I)
NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")
CAR_RE = re.compile(r"자차|자가용|차\s*(?:를|을)?\s*(?:가져|끌고|몰고|타고\s*왔)|운전해|내\s*차|차로\s*(?:가|왔|돌아|와)|\bcar\b|\bdriv", re.I)
TAXI_RE = re.compile(r"택시|taxi|\bcab\b", re.I)
TRANSIT_RE = re.compile(r"대중교통|지하철|전철|버스|막차|subway|metro|\bbus\b|transit|\btrain", re.I)
TRANSPORT_WORDS_RE = re.compile(r"(?:" + CAR_RE.pattern + "|" + TAXI_RE.pattern + "|" + TRANSIT_RE.pattern +
                                r")(?:으로|로|를|을)?(?:\s*타고)?(?:\s*(?:가요|갈게요|이요|요))?|[,.]+", re.I)
INDOOR_YES_RE = re.compile(r"실내|안에서|indoor|inside", re.I)
INDOOR_NO_RE = re.compile(r"상관\s*(?:없|업)|괜찮|야외|밖|아니|아뇨|no\b|doesn'?t matter|outdoor|fine", re.I)
DRINK_NO_RE = re.compile(r"안\s*마|못\s*마|술\s*(?:은|는)?\s*(?:안|못|없|빼)|안\s*해|^\s*(?:아니|아뇨|노|no\b|nope)|don'?t drink|no drink",
                         re.I)
DRINK_YES_RE = re.compile(r"마실|마셔|마시|한잔|한\s*잔|술|대리|^\s*(?:네|넵|예|응|yes|yeah|sure)|drink", re.I)

# 시간 질문에 '지금 바로'·'공연 끝나고 바로'로 답하면 시작 시각을 들은 것으로 본다(#649)
NOW_START_RE = re.compile(r"지금|바로|곧바로|끝나고|이따|right\s*away|now|asap|after the (?:show|game|concert)", re.I)
NOW_EXPLICIT_RE = re.compile(r"지금\s*부터|지금\s*바로|바로\s*시작|from now|right now", re.I)
ASK_MAX_REPEAT = 2   # 같은 질문에 답이 두 번 안 맞으면 세 번째부터는 묻지 않고 기본값으로 정한다(#649)

DEFAULTS = {"party_size": 2, "budget_per_person": 50000, "duration_min": 180}

QUESTIONS = {
    "ko": {
        "show": "오늘 공연이나 경기를 보고 나서 노시나요, 아니면 공연 없이 노시나요? "
                "'잠실 콘서트 끝나고', '야구 보고 나서', '공연 없이 퇴근 후'처럼 말씀해 주세요.",
        "party": "몇 분이서 가시나요? '혼자', '둘이', '4명'처럼 알려 주세요.",
        "budget": "1인 예산은 어느 정도로 잡을까요? '3만 원', '5만 원', '10만 원'처럼 알려 주세요.",
        "time": "몇 시에 시작해서 얼마나 노실 건가요? '8시부터 3시간', '10시부터 2시간', '9시 반부터 4시간'처럼 알려 주세요.",
        "time_dur": "얼마나 노실 건가요? '2시간', '3시간', '4시간'처럼 알려 주세요.",
        "time_dur_event": "공연이 끝난 뒤 얼마나 노실 건가요? '2시간', '3시간', '4시간'처럼 알려 주세요.",
        "time_start": "몇 시에 시작할까요? '8시', '9시 반', '10시'처럼 알려 주세요.",
        "home": "끝나고 어디로, 어떻게 돌아가시나요? 막차 시간을 맞추는 데 필요해요. "
                "돌아가는 동네 이름과 대중교통, 택시, 자차 중 하나를 알려 주세요.",
        "home_place": "어느 동네로 돌아가시나요? 동네 이름이나 가까운 역 이름을 적어 주세요.",
        "drink": "자차로 오셨으면 술 드실 계획이 있나요? 드시면 대리운전 귀가로 짤게요. "
                 "'한잔할 거예요', '안 마셔요'처럼 알려 주세요.",
        "indoor": "{when} {what}. 실내 위주로 짤까요? '실내 위주로', '상관없어요'처럼 답해 주세요.",
        "wx": {"rain": "비 예보가 있어요", "snow": "눈 예보가 있어요", "cold": "체감 온도가 {feels}도까지 내려가요",
               "heat": "기온이 {tmp}도까지 올라가요"},
        "prefs": "마지막으로 취향을 알려 주세요. 먹고 싶은 것, 분위기, 못 먹는 것을 "
                 "'고기에 술 한잔', '조용한 카페', '매운 건 못 먹어요'처럼 말씀해 주세요.",
        "hint": " 정하기 어려우면 '알아서'라고 하셔도 돼요.",
        "waived": {"show": "공연은 없는 것으로", "party": "인원은 2명으로", "budget": "1인 예산은 5만 원으로",
                   "time": "시간은 지금부터 3시간으로", "home": "귀가지는 정하지 않고",
                   "drink": "술은 드시는 것으로 보고 대리운전 귀가로", "indoor": "실내·야외를 섞어서",
                   "prefs": "취향은 고루 섞어서"},
        "waived_tail": " 정할게요.",
        "join": ", ",
    },
    "en": {
        "show": "Are you going out after a show or game tonight, or with no show? "
                "For example 'after the concert in Jamsil', 'after the baseball game' or 'no show, after work'.",
        "party": "How many of you are going? For example 'just me', 'two of us' or '4 people'.",
        "budget": "What budget per person should I plan for? For example '30,000 won', '50,000 won' or '100,000 won'.",
        "time": "When do you want to start, and for how long? For example 'from 8 for 3 hours', "
                "'from 10 for 2 hours' or 'from 9:30 for 4 hours'.",
        "time_dur": "How long do you want to stay out? For example '2 hours', '3 hours' or '4 hours'.",
        "time_dur_event": "How long do you want to stay out after the show? For example '2 hours', '3 hours' or '4 hours'.",
        "time_start": "What time should we start? For example '8 pm', '9:30' or '10 pm'.",
        "home": "Where are you heading home afterwards, and how? I need it to time the last train. "
                "Tell me the neighborhood and whether it's subway or bus, taxi or your own car.",
        "home_place": "Which neighborhood are you heading home to? Type the area or the nearest station.",
        "drink": "Since you came by car, will you be drinking? If so I'll plan a designated-driver ride home. "
                 "For example 'yes, a drink or two' or 'no drinks'.",
        "indoor": "{what} {when}. Should I keep it mostly indoors? Answer 'mostly indoors' or 'doesn't matter'.",
        "wx": {"rain": "Rain is forecast", "snow": "Snow is forecast", "cold": "It will feel as cold as {feels}°C",
               "heat": "It will be as hot as {tmp}°C"},
        "prefs": "Last one: what are you in the mood for? Food, atmosphere or anything you can't eat, "
                 "for example 'barbecue and a drink', 'a quiet cafe' or 'nothing spicy'.",
        "hint": " If you're not sure, just say 'up to you'.",
        "waived": {"show": "no show", "party": "2 people", "budget": "50,000 won per person",
                   "time": "3 hours from now", "home": "no set place to head home",
                   "drink": "a designated-driver ride home in case you drink", "indoor": "a mix of indoor and outdoor",
                   "prefs": "a mix of everything"},
        "waived_tail": ".",
        "join": ", ",
        "waived_head": "I'll go with ",
    },
    "ja": {
        "show": "今夜は公演や試合の後ですか、それとも公演なしですか?「蚕室のコンサートの後」「野球の後」「公演なしで仕事帰り」のように教えてください。",
        "party": "何名で行かれますか?「ひとり」「ふたり」「4名」のように教えてください。",
        "budget": "1人あたりの予算はどのくらいにしますか?「3万ウォン」「5万ウォン」「10万ウォン」のように教えてください。",
        "time": "何時から何時間くらい遊びますか?「8時から3時間」「10時から2時間」「9時半から4時間」のように教えてください。",
        "time_dur": "何時間くらい遊びますか?「2時間」「3時間」「4時間」のように教えてください。",
        "time_dur_event": "公演の後、何時間くらい遊びますか?「2時間」「3時間」「4時間」のように教えてください。",
        "time_start": "何時に始めますか?「8時」「9時半」「10時」のように教えてください。",
        "home": "帰りはどちらへ、どうやって帰りますか?終電に合わせるのに必要です。帰る地域と、電車・バス、タクシー、自家用車のどれかを教えてください。",
        "home_place": "どちらの地域へ帰りますか?地名か最寄り駅を書いてください。",
        "drink": "車でいらしたならお酒は飲みますか?飲むなら運転代行で帰るプランにします。「一杯飲む」「飲まない」のように教えてください。",
        "indoor": "{when}{what}。屋内中心にしますか?「屋内中心で」「気にしない」のように答えてください。",
        "wx": {"rain": "雨の予報があります", "snow": "雪の予報があります", "cold": "体感温度が{feels}度まで下がります",
               "heat": "気温が{tmp}度まで上がります"},
        "prefs": "最後に好みを教えてください。食べたいもの、雰囲気、苦手なものを「焼肉と一杯」「静かなカフェ」「辛いものは苦手」のように。",
        "hint": " 決めにくければ「おまかせ」で大丈夫です。",
        "waived": {"show": "公演なし", "party": "2名", "budget": "1人5万ウォン", "time": "今から3時間",
                   "home": "帰り先なし", "drink": "運転代行での帰宅", "indoor": "屋内と屋外を半々",
                   "prefs": "好みはバランスよく"},
        "waived_tail": "で進めます。",
        "join": "、",
    },
    "zh": {
        "show": "今晚是看完演出或比赛之后玩，还是不看演出？比如“蚕室演唱会结束后”“看完棒球后”“不看演出，下班后”。",
        "party": "一共几位？比如“一个人”“两个人”“4个人”。",
        "budget": "每人预算大概多少？比如“3万韩元”“5万韩元”“10万韩元”。",
        "time": "几点开始，玩多久？比如“8点开始3小时”“10点开始2小时”“9点半开始4小时”。",
        "time_dur": "打算玩多久？比如“2小时”“3小时”“4小时”。",
        "time_dur_event": "演出结束后打算玩多久？比如“2小时”“3小时”“4小时”。",
        "time_start": "几点开始？比如“8点”“9点半”“10点”。",
        "home": "结束后回哪里、怎么回去？需要用来对末班车时间。请告诉我回去的地区，以及是坐地铁公交、打车还是自己开车。",
        "home_place": "回哪个地区？写地名或最近的地铁站就行。",
        "drink": "开车来的话会喝酒吗？喝的话就安排代驾回家。比如“会喝一杯”“不喝”。",
        "indoor": "{when}{what}。要以室内为主吗？可以回答“以室内为主”或“无所谓”。",
        "wx": {"rain": "有雨", "snow": "有雪", "cold": "体感温度低至{feels}度", "heat": "气温高达{tmp}度"},
        "prefs": "最后说说喜好：想吃什么、喜欢的氛围、不能吃的，比如“烤肉配一杯”“安静的咖啡馆”“不吃辣”。",
        "hint": " 不好决定的话，说“随便”也可以。",
        "waived": {"show": "不看演出", "party": "2人", "budget": "每人5万韩元", "time": "从现在起3小时",
                   "home": "不设回家地点", "drink": "代驾回家", "indoor": "室内室外搭配",
                   "prefs": "各种口味搭配"},
        "waived_tail": "。",
        "join": "，",
        "waived_head": "那就按",
    },
}


@dataclass
class SlotState:
    filled: dict = field(default_factory=dict)      # 슬롯 → 들은 값(요약)
    waived: list = field(default_factory=list)      # 기본값으로 정한 슬롯
    waived_now: list = field(default_factory=list)  # 마지막 사용자 말에서 기본값으로 정한 슬롯
    missing: list = field(default_factory=list)     # 아직 못 들은 슬롯(순서대로)
    req: dict = field(default_factory=dict)         # 지금까지 들은 값으로 만든 계획 요청(plan_packages 입력)
    time_parts: set = field(default_factory=set)    # time 슬롯에서 들은 부분: start, dur
    weather: dict | None = None                     # 날씨 경보(weather_alert). 있을 때만 indoor 를 묻는다
    home_mode_said: bool = False                    # 귀가 수단을 직접 말했나(그러면 동네만 다시 묻는다)

    @property
    def next_slot(self) -> str | None:
        return self.missing[0] if self.missing else None

    @property
    def complete(self) -> bool:
        return not self.missing


def _now_start(deps: Any) -> str:
    """'지금 바로' 시작 시각: 지금(10분 올림). deps 에 round_up_10min 이 있으면 그것을 쓴다."""
    from .clock import app_now
    now = app_now()
    fn = getattr(deps, "round_up_10min", None)
    if callable(fn):
        return fn(now).isoformat()
    now = now.replace(second=0, microsecond=0)
    return (now + dt.timedelta(minutes=(-now.minute) % 10)).isoformat()


def _iso(v: Any) -> dt.datetime | None:
    if not isinstance(v, str) or not v:
        return None
    try:
        return dt.datetime.fromisoformat(v)
    except ValueError:
        return None


def _tonight_at(hm: str) -> str:
    """'22:00' → 오늘 밤 그 시각(ISO). 새벽(0~5시)에 말하면 어젯밤 기준, 0~5시 시각은 그 밤의 다음 날."""
    from .clock import app_now
    now = app_now()
    h, mi = (int(x) for x in hm.split(":"))
    base = now - dt.timedelta(days=1) if now.hour < 6 else now
    out = base.replace(hour=h % 24, minute=mi, second=0, microsecond=0)
    if h < 6:
        out += dt.timedelta(days=1)
    return out.isoformat()


def _on_day(v: str, day0: dt.datetime | None) -> str:
    """대화에서 들은 시각을 앱이 고른 날짜로 옮긴다(#756). 새벽(0~5시)은 그 날 밤의 다음 날. 날짜가 없으면 그대로."""
    t = _iso(v)
    if t is None or day0 is None:
        return v
    out = day0.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    if t.hour < 6 <= day0.hour:
        out += dt.timedelta(days=1)
    return out.isoformat()


def alcohol_free(req: dict | None) -> bool:
    """술을 빼야 하는 대화인가(#649): 술을 빼 달라고 했거나, 마시지 않는다고 했거나, 청소년·어린이가 같이 간다."""
    r = req or {}
    ages = r.get("party_ages") or {}
    return bool(r.get("no_alcohol")) or r.get("drink") is False or (int(ages.get("teen") or 0) + int(ages.get("child") or 0)) > 0


def _text(m: Any) -> tuple[str, str]:
    if isinstance(m, dict):
        return str(m.get("role") or ""), str(m.get("content") or "")
    return str(getattr(m, "role", "")), str(getattr(m, "content", ""))


def _parse(deps: Any, text: str, area: str | None, chosen: str | None) -> dict:
    defaults: dict[str, Any] = {"use_llm": False}
    if area:
        defaults["area"] = area
    out = deps.st.engine.call("nlp", "parse_request", text[:1000], defaults)
    out = prefer_demo_event(deps.st, getattr(deps, "booking_store", None), out, text, chosen)
    return out if isinstance(out, dict) else {}


def _matched(p: dict) -> dict:
    return dict((p.get("parsed") or {}).get("matched") or {})


def _event_ready(fields: dict) -> bool:
    return fields.get("mode") == "event"


def _hour_of(t: Any) -> int | None:
    m = re.search(r"T(\d{2}):", str(t or ""))
    return int(m.group(1)) if m else None


def weather_alert(w: Any) -> dict | None:
    """ExternalService.weather 결과 → 묻기가 필요한 날씨면 {"kind", "t", "tmp", "feels"}, 괜찮으면 None.
    비·눈(PTY·강수확률 60% 이상·강수량 1mm 이상), 체감 -5도 이하, 기온 33도 이상. 예보를 못 받았으면 None."""
    if not isinstance(w, dict) or w.get("fallback"):
        return None
    rows = ([w["now"]] if isinstance(w.get("now"), dict) else []) + [r for r in (w.get("hours") or []) if isinstance(r, dict)]
    for r in rows:
        pty, pop, pcp = r.get("pty") or 0, r.get("pop") or 0, r.get("pcp_mm") or 0
        tmp, feels = r.get("tmp"), r.get("feels") if r.get("feels") is not None else r.get("tmp")
        kind = ("snow" if pty in (2, 3, 6, 7) else "rain" if (pty in (1, 4, 5) or pop >= 60 or pcp >= 1)
                else "cold" if feels is not None and feels <= -5 else "heat" if tmp is not None and tmp >= 33 else None)
        if kind:
            return {"kind": kind, "t": r.get("t"), "tmp": tmp, "feels": feels}
    return None


def slot_state(deps: Any, messages: Iterable[Any], *, area: str | None = None, event_id: str | None = None,
               mode: str | None = None, weather: dict | None = None, home: dict | None = None,
               home_name: str | None = None, party_ages: dict | None = None, app_start: str | None = None,
               taste: dict | None = None) -> SlotState:
    """대화 전체(사용자 말)를 읽어 슬롯 상태를 만든다. 엔진이 없으면 ApiError 를 그대로 올린다.
    home·home_name: 앱(홈 탑승권)이 이미 아는 귀가지(#275). 있으면 home 슬롯은 묻지 않는다(말로 바꾸면 그 말을 따른다)."""
    users: list[tuple[str, bool]] = []  # (사용자 말, 바로 앞에 AI 질문이 있었나)
    prev = ""
    for r, c in (_text(m) for m in messages):
        if r == "user" and c.strip():
            users.append((c, prev == "assistant"))
        prev = r
    fields: dict[str, Any] = {}
    filled: dict[str, Any] = {}
    waived: list[str] = []
    waived_now: list[str] = []
    tparts: set[str] = set()
    retries: dict[str, int] = {}
    mode_said = False
    foreign = False  # 외국인 요청(영어 문장 등): 공연 여부는 따로 묻고, 공연이 없으면 foreign 모드로 계획한다
    if mode in ("daily", "foreign"):
        filled["show"] = mode
        fields.update({"mode": mode, "event_id": None})
    elif event_id or mode == "event":
        filled["show"] = "event"
        fields.update({"mode": "event", "event_id": event_id})

    said_end: str | None = None   # 손님이 말한 공연 끝 시각(앱에서 공연을 고르지 않았을 때만)
    day0 = _iso(app_start)
    if day0 is not None:   # 앱에서 고른 날짜·시작 시각(#756, N01): 다시 묻지 않는다. 말로 바꾸면 그 말을 따른다
        fields["start"] = day0.isoformat()
        tparts.add("start")

    if party_ages and sum(int(party_ages.get(k) or 0) for k in ("adult", "teen", "child")) >= 1:
        # 앱이 이미 아는 일행 연령 구성(#379): 인원을 다시 묻지 않는다(말로 바꾸면 그 말을 따른다)
        ages = {k: int(party_ages.get(k) or 0) for k in ("adult", "teen", "child")}
        fields["party_size"], fields["party_ages"] = sum(ages.values()), ages
        filled["party"] = sum(ages.values())

    known = taste_mod.known_prefs(taste)
    if known:   # 설문에서 고른 취향: 취향을 다시 묻지 않는다(대화에서 말하면 그 말이 이어서 더해진다)
        filled["prefs"] = known

    if home or home_name:
        if home:
            fields["home"] = {"lat": home["lat"], "lng": home["lng"]}
        fields["home_name"] = home_name or (home or {}).get("name") or None
        fields["home_mode"] = "transit"
        filled["home"] = {"name": fields["home_name"], "mode": "transit"}

    def needed(s: str) -> bool:
        if s == "indoor":
            return bool(weather)
        if s == "drink":
            return fields.get("home_mode") == "car"
        return True

    def missing() -> list[str]:
        return [s for s in SLOTS if s not in filled and s not in waived and needed(s)]

    def time_done() -> bool:
        return "dur" in tparts and ("start" in tparts or _event_ready(fields))

    for i, (text, answered) in enumerate(users):
        last = i == len(users) - 1
        before = missing()
        expected = before[0] if before and answered else None  # 질문에 대한 답일 때만 짧은 답·'알아서'를 그 슬롯으로 받는다
        tparts_before = len(tparts)
        p = _parse(deps, text, area, event_id)
        m = _matched(p)
        if m.get("area") and expected != "home":
            fields["area"] = m["area"]
            fields.pop("center", None)
        elif m.get("place") and p.get("area") == "auto" and isinstance(p.get("center"), dict) and expected != "home":
            fields.update({"area": "auto", "center": p["center"]})   # 3개 지역 밖 지명(광화문 등, #575)
        if m.get("play") and expected not in ("drink", "indoor", "home"):   # 하고 싶은 것(놀거리, #575)
            fields["taste"] = {"play": list(dict.fromkeys(list((fields.get("taste") or {}).get("play") or []) + list(m["play"])))}

        # ---- indoor (날씨가 나쁠 때)
        if expected == "indoor" and (INDOOR_NO_RE.search(text) or WAIVE_RE.search(text)) and not re.search(r"실내\s*위주", text):
            filled["indoor"] = fields["indoor"] = False
        elif re.search(r"실내\s*(?:위주|로|에서|코스)|indoors|mostly inside", text, re.I) or (
                expected == "indoor" and (INDOOR_YES_RE.search(text) or YES_ANSWER_RE.match(text))):
            filled["indoor"] = fields["indoor"] = True

        # ---- show
        foreign = foreign or m.get("mode") == "foreign"
        if NO_SHOW_RE.search(text) or (expected == "show" and NO_ANSWER_RE.match(text)):
            filled["show"] = "foreign" if foreign else "daily"
            fields.update({"mode": filled["show"], "event_id": None})
        elif p.get("mode") == "event" and ("mode" in m or "event_id" in m or expected == "show"):
            filled["show"] = "event"
            fields.update({"mode": "event", "event_id": event_id or p.get("event_id")})
            if p.get("area") and not m.get("area"):
                fields["area"] = p["area"]
        elif expected == "show" and YES_ANSWER_RE.match(text):
            p2 = _parse(deps, text + " 공연 끝나고", area, event_id)
            if p2.get("mode") == "event" and (p2.get("event_id") or event_id):
                filled["show"] = "event"
                fields.update({"mode": "event", "event_id": event_id or p2.get("event_id")})
                if p2.get("area"):
                    fields.setdefault("area", p2["area"])

        # ---- party
        if m.get("party_ages"):   # '아이 둘 포함 네 명'(#649): 연령 구성까지 읽었다
            ages = {k: int((m["party_ages"] or {}).get(k) or 0) for k in ("adult", "teen", "child")}
            fields["party_ages"], fields["party_size"] = ages, sum(ages.values())
            filled["party"] = fields["party_size"]
        elif m.get("party_size"):
            filled["party"] = fields["party_size"] = int(p.get("party_size") or m["party_size"])
        elif expected == "party":
            n = NUM_RE.search(text)
            if n and 1 <= float(n.group(1)) <= 12:
                filled["party"] = fields["party_size"] = int(float(n.group(1)))

        # ---- budget
        if m.get("budget_per_person"):
            filled["budget"] = fields["budget_per_person"] = int(p.get("budget_per_person") or m["budget_per_person"])
        elif expected == "budget":
            n = NUM_RE.search(text.replace(",", ""))
            if n:
                v = float(n.group(1))
                won = int(v * 10000) if v <= 100 else int(v)  # "5" → 5만 원
                if 1000 <= won <= 2_000_000:
                    filled["budget"] = fields["budget_per_person"] = won

        # ---- time
        if m.get("time") and p.get("start"):
            fields["start"] = _on_day(p["start"], day0)
            tparts.add("start")
            if not event_id and re.fullmatch(r"\d{1,2}:\d{2}", str(m.get("time") or "")):
                said_end = _tonight_at(str(m["time"]))   # 공연 끝 시각을 직접 말함(N08): 시연 행사의 종료 시각 대신 이 시각
        if said_end and fields.get("mode") == "event":
            fields["start"] = said_end
        if m.get("home_by") and p.get("home_by"):   # 귀가 마감은 시작 시각과 따로 둔다(#649)
            fields["home_by"] = _on_day(p["home_by"], day0)
        if "start" not in tparts and not m.get("time") and ((expected == "time" and NOW_START_RE.search(text)) or NOW_EXPLICIT_RE.search(text)):
            tparts.add("start")   # '지금 바로'·'공연 끝나고 바로': 시작은 지금(행사면 행사 끝)
            if not _event_ready(fields):
                fields["start"] = _now_start(deps)
        if m.get("duration_min"):
            fields["duration_min"] = int(p.get("duration_min") or m["duration_min"])
            tparts.add("dur")
        elif expected == "time" and ("start" in tparts or _event_ready(fields)):
            n = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:시간)?\s*(?:요|이요|정도)?\s*", text)
            if n and 0.5 <= float(n.group(1)) <= 12:
                fields["duration_min"] = int(float(n.group(1)) * 60)
                tparts.add("dur")
        if time_done():
            filled["time"] = {"start": fields.get("start"), "duration_min": fields.get("duration_min")}

        # ---- home: 귀가지와 귀가 수단(home_mode). 자차면 막차를 따지지 않으므로 동네가 없어도 된다
        if CAR_RE.search(text):
            fields["home_mode"], mode_said = "car", True
        elif TAXI_RE.search(text):
            fields["home_mode"], mode_said = "taxi", True
        elif TRANSIT_RE.search(text) and expected in ("home", None):
            fields["home_mode"], mode_said = "transit", True
        if m.get("home") and p.get("home"):
            fields.update({"home": p["home"], "home_name": p.get("home_name") or m["home"]})
        elif expected == "home" and not WAIVE_RE.search(text):
            place = TRANSPORT_WORDS_RE.sub(" ", text).strip()
            if place:
                p2 = _parse(deps, place + " 귀가", area, event_id)
                if p2.get("home"):
                    fields.update({"home": p2["home"], "home_name": p2.get("home_name") or p2["home"].get("name")})
                else:  # 사전에 없는 동네: 이름만 기억한다(좌표가 없어 막차 계산은 빠진다)
                    fields["home_name"] = place[:40]
        if fields.get("home_name") or fields.get("home_mode") == "car":
            fields.setdefault("home_mode", "transit")
            filled["home"] = {"name": fields.get("home_name"), "mode": fields["home_mode"]}

        # ---- drink (자차일 때만): 마시면 대리운전 귀가
        if expected == "drink" and DRINK_NO_RE.search(text):
            filled["drink"] = fields["drink"] = False
        elif expected == "drink" and DRINK_YES_RE.search(text):
            filled["drink"] = fields["drink"] = True
        elif "대리" in text:
            filled["drink"] = fields["drink"] = True

        # ---- 술 빼기(#649): '술집은 빼고'. 앞에서 말한 술 취향도 지운다
        if m.get("no_alcohol"):
            fields["no_alcohol"] = True
            if fields.get("prefs"):
                fields["prefs"] = [x for x in fields["prefs"] if x != "술"]

        # ---- prefs
        if m.get("prefs") and expected not in ("drink", "indoor", "home"):
            fields["prefs"] = sorted(set(fields.get("prefs") or []) | set(p.get("prefs") or m["prefs"]))
            filled["prefs"] = fields["prefs"]
        if expected == "prefs" and not WAIVE_RE.search(text):
            fields["prefs_note"] = text.strip()[:100]
            filled["prefs"] = fields.get("prefs") or fields["prefs_note"]

        # ---- 같은 질문 되풀이 막기(#649): 답했는데 그 슬롯이 그대로면 센다. 시간은 시작·길이 중 하나라도 들었으면 진전이다
        if expected and answered:
            progressed = len(tparts) > tparts_before if expected == "time" else False
            if expected in missing() and not progressed and expected not in waived:
                retries[expected] = retries.get(expected, 0) + 1
                if retries[expected] >= ASK_MAX_REPEAT and expected != "show":
                    waived.append(expected)
                    if last:
                        waived_now.append(expected)

        # ---- 알아서
        if WAIVE_ALL_RE.search(text):
            for s in missing():
                waived.append(s)
                if last:
                    waived_now.append(s)
        elif expected and expected not in filled and expected not in waived and WAIVE_RE.search(text):
            waived.append(expected)
            if last:
                waived_now.append(expected)
    if fields.get("home_mode") != "car":
        fields.pop("drink", None)
    fields.setdefault("home_mode", "transit")
    if fields.get("home_mode") == "car" and "drink" not in filled and "술" in (fields.get("prefs") or []):
        filled["drink"] = fields["drink"] = True  # 자차인데 취향에 술: 대리운전 귀가
    if "drink" in waived and fields.get("home_mode") == "car":
        fields["drink"] = True  # 모르면 안전하게 대리운전 귀가로
    if "show" in waived:  # 기본값: 공연 없이. 나머지 슬롯 기본값은 PlanRequest 기본값(2명·5만 원·180분, 시작=지금)
        fields.setdefault("mode", "foreign" if foreign else "daily")
    if foreign and fields.get("mode") == "daily":
        fields["mode"] = "foreign"
    if fields.get("party_ages") and sum(fields["party_ages"].values()) != fields.get("party_size"):
        fields.pop("party_ages")           # 대화에서 인원을 바꿔 말했으면 연령 구성은 더 이상 맞지 않는다
    # 지난 시각으로 시작하지 않는다(#756, N02): 밤 11시 40분에 '10시부터'라고 하면 지금(10분 올림)부터
    st = _iso(fields.get("start"))
    if st is not None and fields.get("mode") != "event":
        now = _iso(_now_start(deps))
        if now is not None and st.tzinfo is not None and now.tzinfo is not None and st < now - dt.timedelta(minutes=10):
            fields["start"] = now.isoformat()
    req = {k: v for k, v in fields.items() if v is not None or k == "event_id"}
    if req.get("mode") == "event" and not said_end:
        req.pop("start", None)  # 행사 모드는 행사 종료 시각에서 시작한다(공연 끝 시각을 말했으면 그 시각, N08)
    if area and "area" not in req:
        req["area"] = area
    return SlotState(filled=filled, waived=waived, waived_now=waived_now, missing=missing(), req=req, time_parts=tparts,
                     weather=weather, home_mode_said=mode_said)


def missing_slots(deps: Any, messages: Iterable[Any], ctx: Any = None) -> list[str]:
    """빠진 슬롯 이름 목록(순서대로). ctx 는 ToolCtx 처럼 area·event_id 를 가진 객체(없어도 된다)."""
    return slot_state(deps, messages, area=getattr(ctx, "area", None), event_id=getattr(ctx, "event_id", None),
                      mode=getattr(ctx, "mode", None), weather=getattr(ctx, "weather", None)).missing


# 질문마다 화면 알약으로 내는 빠른 답(#294). rec = 추천(첫 화면에서 연한 파랑). ko·en 만 있고 다른 언어는 알약 없이 긴 질문을 쓴다.
# 알약을 낼 때는 질문 문장에서 "'혼자', '둘이'…처럼 알려 주세요" 같은 예시를 뺀다(같은 말을 두 번 보이지 않게).
SLOT_OPTIONS = {
    "ko": {"show": (0, ["공연 보고 나서요", "공연 없이 놀아요"]),
           "party": (1, ["혼자", "둘이", "3명", "4명 이상"]),
           "budget": (1, ["3만 원", "5만 원", "10만 원"]),
           "time": (0, ["지금부터 3시간", "10시부터 2시간", "11시 전에 집에 가요"]),
           "time_dur": (1, ["2시간", "3시간", "4시간"]),
           "time_dur_event": (1, ["2시간", "3시간", "4시간"]),
           "time_start": (1, ["8시", "9시 반", "10시"]),
           "home": (0, ["대중교통으로 가요", "택시로 가요", "자차로 왔어요"]),
           "drink": (0, ["한잔할 거예요", "안 마셔요"]),
           "prefs": (0, ["고기에 술 한잔", "조용한 술집", "디저트 카페"])},
    "en": {"show": (0, ["After the show", "No show tonight"]),
           "party": (1, ["Just me", "Two of us", "3 people", "4 people"]),
           "budget": (1, ["30,000 won", "50,000 won", "100,000 won"]),
           "time": (0, ["From now for 3 hours", "From 10 for 2 hours", "Home before 11"]),
           "time_dur": (1, ["2 hours", "3 hours", "4 hours"]),
           "time_dur_event": (1, ["2 hours", "3 hours", "4 hours"]),
           "time_start": (1, ["8 pm", "9:30", "10 pm"]),
           "home": (0, ["By subway or bus", "By taxi", "I drove"]),
           "drink": (0, ["Yes, a drink or two", "No drinks"]),
           "prefs": (0, ["Barbecue and a drink", "A quiet bar", "Dessert cafe"])},
}
# 술을 뺀 대화(금주·아이 동반)에서 취향 질문의 빠른 답: 술집을 권하지 않는다(#649)
DRY_PREFS = {"ko": (0, ["가벼운 맛집", "조용한 카페", "디저트 카페"]), "en": (0, ["An easy meal", "A quiet cafe", "Dessert cafe"])}
_EXAMPLES_KO = re.compile(r"\s*'[^']*'(?:\s*,\s*'[^']*')*\s*처럼[^.]*\.")
_EXAMPLES_EN = re.compile(r"(?:,\s*|\s+)(?:[Ff]or example|Answer)\s+'.*$")


def _question_key(state: SlotState) -> str | None:
    s = state.next_slot
    if s == "time":
        if "start" in state.time_parts or state.req.get("mode") == "event":
            return "time_dur_event" if state.req.get("mode") == "event" else "time_dur"
        if "dur" in state.time_parts:
            return "time_start"
    if s == "home" and state.home_mode_said:
        return "home_place"
    return s


def options_for(state: SlotState, lang: str = "ko") -> tuple[int, list[str]] | None:
    """다음 질문의 빠른 답 (추천 위치, 답 목록). 실내 질문은 INDOOR_OPTIONS. 없으면 None."""
    if state.next_slot == "indoor":
        opts = INDOOR_OPTIONS.get(lang)
        return (0, list(opts)) if opts else None
    key = _question_key(state) or ""
    if key == "prefs" and alcohol_free(state.req) and lang in DRY_PREFS:
        return DRY_PREFS[lang][0], list(DRY_PREFS[lang][1])
    got = SLOT_OPTIONS.get(lang, {}).get(key)
    if not got:
        return None
    opts = list(got[1])
    if key in ("time", "time_start") and state.req.get("mode") != "event":
        opts = _future_options(opts, lang, state.req.get("start"), short=key == "time_start")
    return (min(got[0], max(0, len(opts) - 1)), opts)


def _future_options(opts: list[str], lang: str, start: str | None, short: bool = False) -> list[str]:
    """시각이 든 빠른 답 중 이미 지난 것은 뺀다(#756, N02: 밤 11시 40분에 '10시부터 2시간'). 미래 날짜를 고른 대화는 그대로."""
    from .clock import app_now
    now = app_now()
    st = _iso(start)
    if st is not None and st.tzinfo is not None and now.tzinfo is not None and st.date() > now.date():
        return opts
    nowm = now.hour * 60 + now.minute + (1440 if now.hour < 6 else 0)
    out = []
    for o in opts:
        if "지금" in o or "now" in o.lower():
            out.append(o)
            continue
        m = re.search(r"(?<!\d)(\d{1,2})(?!\d|\s*(?:시간|hours?))", o)   # 시각(10시·11·9:30), 길이(2시간)는 아님
        if not m:
            out.append(o)
            continue
        h = int(m.group(1))
        h = h + 12 if h < 12 and h >= 6 else (h + 24 if h < 6 else h)  # 밤 기준: 8시→20시, 1시→25시
        need = 60 if ("전에" in o or "before" in o.lower()) else 0  # '11시 전에 집에': 적어도 한 시간은 놀 수 있어야
        if h * 60 - need > nowm:
            out.append(o)
    now_opt = ("지금 바로" if lang == "ko" else "Right now") if short else ("지금부터 2시간" if lang == "ko" else "From now for 2 hours")
    if len(out) < len(opts) and now_opt not in out:
        out.append(now_opt)
    return out


def strip_examples(text: str, lang: str) -> str:
    """질문에서 예시 답 문장을 뺀다(알약이 같은 답을 보여 줄 때)."""
    out = _EXAMPLES_KO.sub("", text) if lang == "ko" else _EXAMPLES_EN.sub("", text) if lang == "en" else text
    out = re.sub(r"([을를])\.$", r" 말씀해 주세요.", out.strip())
    return out if out.endswith((".", "?", "!", "요")) else out + "."


def question_for(state: SlotState, lang: str = "ko", short: bool = False) -> str | None:
    """다음 슬롯 질문 문장(예시 답 2~4개 포함). 첫 질문에는 '알아서'라고 해도 된다는 말을 붙인다.
    short=True 면 예시 답을 뺀다(알약 빠른 답을 같이 낼 때)."""
    s = state.next_slot
    if s is None:
        return None
    q = QUESTIONS.get(lang, QUESTIONS["en"])
    key = s
    if s == "time":
        if "start" in state.time_parts or state.req.get("mode") == "event":
            key = "time_dur_event" if state.req.get("mode") == "event" else "time_dur"
        elif "dur" in state.time_parts:
            key = "time_start"
    if s == "home" and state.home_mode_said:  # 수단은 들었고 동네만 남았다
        key = "home_place"
    if s == "indoor":
        text = q["indoor"].format(when=_when(state.weather, lang), what=_what(state.weather, q))
    else:
        text = q[key]
    if short:
        text = strip_examples(text, lang)
    if not state.filled and not state.waived:
        text += q["hint"]
    return text


def _when(alert: dict | None, lang: str) -> str:
    h = _hour_of((alert or {}).get("t"))
    if h is None:
        return {"ko": "오늘 밤", "en": "tonight", "ja": "今夜", "zh": "今晚"}.get(lang, "tonight")
    if lang == "ko":
        return f"오늘 밤 {h - 12}시쯤" if h >= 18 else f"오늘 오후 {h - 12}시쯤" if h > 12 else \
            f"새벽 {h}시쯤" if h < 6 else f"오늘 {h}시쯤"
    if lang == "ja":
        return f"今日{h}時ごろ"
    if lang == "zh":
        return f"今天{h}点左右"
    return f"around {h % 12 or 12} {'pm' if h >= 12 else 'am'}"


def _what(alert: dict | None, q: dict) -> str:
    a = alert or {}
    return q["wx"].get(a.get("kind"), q["wx"]["rain"]).format(
        feels=round(a["feels"]) if a.get("feels") is not None else "",
        tmp=round(a["tmp"]) if a.get("tmp") is not None else "")


def waived_clause(slots: list[str], lang: str = "ko") -> str:
    """'인원은 2명으로, 1인 예산은 5만 원으로 정할게요.' 같은 한 마디(없으면 빈 문자열)."""
    if not slots:
        return ""
    q = QUESTIONS.get(lang, QUESTIONS["en"])
    body = q["join"].join(q["waived"][s] for s in slots)
    return q.get("waived_head", "") + body + q["waived_tail"]
