"""#224: AI 상담이 동선 설계 조건(공연 여부·인원·예산·시간·귀가지·취향)을 하나씩 묻는다(실제 엔진 파서)."""
from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from types import SimpleNamespace  # noqa: E402

from server.external import ExternalService  # noqa: E402
from server.guards import RateLimitConfig  # noqa: E402
from server.main import create_app  # noqa: E402
from server.slots import QUESTIONS, missing_slots, question_for, slot_state, weather_alert  # noqa: E402

BASE = ["show", "party", "budget", "time", "home", "prefs"]  # 날씨 괜찮고 자차가 아닐 때 묻는 순서


class StubExternal(ExternalService):
    """네트워크 없는 외부 서비스. weather 만 시험값을 돌려준다(None 이면 예보 없음)."""

    def __init__(self):
        super().__init__(env={})
        self.wx = None

    def weather(self, area, center, now=None, hours=6):
        if self.wx is None:
            return {"area": area, "fallback": True, "fallback_reason": "no_key", "hours": []}
        return {"area": area, "fallback": False, "now": None, "hours": self.wx}


RAIN = [{"t": "2026-12-17T20:00:00+09:00", "tmp": 3.0, "feels": 1.0, "pop": 20, "pty": 0, "pcp_mm": 0},
        {"t": "2026-12-17T21:00:00+09:00", "tmp": 3.0, "feels": 1.0, "pop": 70, "pty": 1, "pcp_mm": 2}]
CLEAR = [{"t": "2026-12-17T21:00:00+09:00", "tmp": 3.0, "feels": 1.0, "pop": 10, "pty": 0, "pcp_mm": 0}]


@pytest.fixture(scope="module")
def app():
    a = create_app(rate_limit=RateLimitConfig(capacity=10_000, refill_per_sec=1000))
    a.state.external = StubExternal()
    return a


@pytest.fixture(autouse=True)
def clear_weather(app):
    app.state.external.wx = None
    yield
    app.state.external.wx = None


@pytest.fixture(scope="module")
def deps(app):
    return SimpleNamespace(st=app.state.nchalo, booking_store=getattr(app.state, "booking_store", None))


def msgs(*turns):
    """사용자 말 사이에 AI 질문을 끼운 대화(질문 문장은 내용과 상관없다)."""
    out = []
    for i, t in enumerate(turns):
        if i:
            out.append({"role": "assistant", "content": "질문"})
        out.append({"role": "user", "content": t})
    return out


def talk(app, turns, **extra):
    """규칙 기반(/api/concierge, 키 없음)으로 한 턴씩 대화한다. 응답 목록을 돌려준다."""
    c = TestClient(app)
    history, outs = [], []
    for t in turns:
        history.append({"role": "user", "content": t})
        r = c.post("/api/concierge", json={"messages": history, "area": "jamsil", "lang": "ko", **extra})
        assert r.status_code == 200, r.text
        b = r.json()
        outs.append(b)
        history.append({"role": "assistant", "content": b["reply"]})
    return outs


# ---------------------------------------------------------------- missing_slots
def test_missing_slots_order(deps):
    assert missing_slots(deps, msgs("오늘 밤 놀 거 추천해줘")) == BASE
    assert missing_slots(deps, msgs("공연 없이 둘이서 1인 3만원")) == ["time", "home", "prefs"]
    assert missing_slots(deps, msgs("둘이서 놀래", "콘서트 끝나고")) == ["budget", "time", "home", "prefs"]


def test_missing_slots_short_answers(deps):
    """질문 바로 뒤의 짧은 답(숫자만, 동네 이름만, 자유 문장 취향)은 그 슬롯의 답이다."""
    st = slot_state(deps, msgs("공연 안 봐요", "3", "5", "9시부터 2시간", "마곡", "매운 건 못 먹어요"), area="jamsil")
    assert st.missing == [] and st.req["home_mode"] == "transit" and "drink" not in st.req
    assert st.req["party_size"] == 3 and st.req["budget_per_person"] == 50000
    assert st.req["duration_min"] == 120 and "T21:00" in st.req["start"]
    assert st.req["home_name"] == "마곡" and st.req["home"]["lat"] > 37
    assert st.req["prefs_note"] == "매운 건 못 먹어요"


def test_missing_slots_app_context_skips_show(deps):
    class Ctx:
        area, event_id, mode = "jamsil", "ev-002", None
    assert missing_slots(deps, msgs("둘이서"), Ctx())[0] == "budget"
    Ctx.event_id, Ctx.mode = None, "daily"
    assert "show" not in missing_slots(deps, msgs("뭐 하지"), Ctx())


def test_event_mode_time_needs_only_duration(deps):
    st = slot_state(deps, msgs("콘서트 끝나고 둘이서 1인 5만원"), area="jamsil")
    assert st.next_slot == "time"
    assert question_for(st, "ko") == QUESTIONS["ko"]["time_dur_event"]


def test_waiver_only_after_question(deps):
    """첫 말의 '추천해줘'는 '알아서'가 아니다. 질문 뒤의 '알아서'만 그 슬롯을 기본값으로 정한다."""
    assert slot_state(deps, msgs("오늘 밤 놀 거 추천해줘")).waived == []
    st = slot_state(deps, msgs("공연 없이 놀래요", "알아서"))
    assert st.waived == ["party"] and st.waived_now == ["party"] and st.next_slot == "budget"


def test_saved_survey_taste_fills_prefs(deps):
    """저장된 취향 설문의 보기·주관식이 있으면 prefs 를 다시 묻지 않는다. 다른 슬롯은 그대로 묻는다."""
    survey = {"mood": ["quiet", "talk"], "drink": ["light"], "budget_per_person": 50000}
    st = slot_state(deps, msgs("오늘 밤 놀 거 추천해줘"), taste=survey)
    assert "prefs" not in st.missing and st.missing == [s for s in BASE if s != "prefs"]
    assert "조용한" in st.filled["prefs"]
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 3만원 8시부터 3시간", "마곡, 지하철"), taste=survey)
    assert st.missing == [] and st.complete
    assert slot_state(deps, msgs("매운 건 못 먹어요"), taste={"note": "조용한 곳이 좋아요"}).filled["prefs"] == "조용한 곳이 좋아요"
    # 취향이 아닌 설문(예산·걷기만, 빈 설문)은 취향을 묻는다
    assert "prefs" in slot_state(deps, msgs("오늘 밤 놀 거 추천해줘"), taste={"budget_per_person": 50000, "walk": "little"}).missing
    assert "prefs" in slot_state(deps, msgs("오늘 밤 놀 거 추천해줘"), taste={}).missing


# ---------------------------------------------------------------- 규칙 기반 질문 순서
def test_rule_fallback_six_turns_reach_plan(app):
    outs = talk(app, ["오늘 밤 놀 거 추천해줘", "공연 없이 놀아요", "둘이요", "5만원", "8시부터 3시간", "마곡, 지하철", "고기에 술 한잔"])
    asked = [o["ask"]["slot"] for o in outs[:-1]]
    assert asked == ["show", "party", "budget", "time", "home", "prefs"]
    for i, o in enumerate(outs[:-1]):
        assert o["packages"] is None and o["request"] is None
        if i == 0:  # 첫 턴은 오프닝 인사가 앞에 붙는다(#275). 질문은 문장 끝에 그대로
            assert o["reply"] == "안녕하세요, 오늘 밤 계획을 같이 짜 볼게요. " + o["ask"]["question"]
        else:
            assert o["reply"].startswith(o["ask"]["question"][:10])
    assert "'알아서'" in outs[0]["reply"]  # 첫 질문에만 '알아서'라고 해도 된다는 말
    last = outs[-1]
    assert "ask" not in last and len(last["packages"]) == 3
    req = last["request"]
    assert (req["mode"], req["party_size"], req["budget_per_person"], req["duration_min"]) == ("daily", 2, 50000, 180)
    assert req["start"].endswith("T20:00:00+09:00") and req["home_name"] == "마곡" and "술" in req["prefs"]
    assert "가정치" not in last["reply"] and "샘플 데이터" not in last["reply"]


def test_rule_fallback_waiver(app):
    outs = talk(app, ["공연 안 보고 그냥 놀러 왔어요. 둘이서", "알아서"])
    assert outs[0]["ask"]["slot"] == "budget"
    assert outs[1]["ask"]["slot"] == "time"
    assert outs[1]["reply"].startswith("1인 예산은 5만 원으로 정할게요.")
    outs = talk(app, ["공연 안 보고 그냥 놀러 왔어요. 둘이서 1인 3만원", "나머지 다 알아서"])
    assert outs[1]["packages"] and outs[1]["request"]["budget_per_person"] == 30000
    assert outs[1]["reply"].startswith("시간은 지금부터 3시간으로, 귀가지는 정하지 않고, 취향은 고루 섞어서 정할게요.")


def test_rule_fallback_complete_first_message_plans(app):
    out = talk(app, ["KSPO DOME 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가, 야경 보고 싶어"])[0]
    assert "ask" not in out and len(out["packages"]) == 3
    assert out["request"]["mode"] == "event" and out["request"]["home_name"] == "마곡"


def test_rule_fallback_english_question(app):
    b = TestClient(app).post("/api/concierge", json={"messages": [{"role": "user", "content": "plan my night"}],
                                                     "lang": "en"}).json()
    assert b["ask"]["slot"] == "show" and b["reply"].startswith("Hi, let's plan tonight together. Are you going out after a show")


# ---------------------------------------------------------------- 날씨 선제 제안·귀가 수단
def test_weather_alert_rules():
    assert weather_alert({"fallback": False, "hours": RAIN})["kind"] == "rain"
    assert weather_alert({"fallback": False, "hours": CLEAR}) is None
    assert weather_alert({"fallback": True, "hours": RAIN}) is None  # 예보를 못 받았으면 묻지 않는다
    cold = [{**CLEAR[0], "tmp": -2.0, "feels": -6.0}]
    hot = [{**CLEAR[0], "tmp": 34.0, "feels": 34.0}]
    assert weather_alert({"hours": cold})["kind"] == "cold" and weather_alert({"hours": hot})["kind"] == "heat"


def test_bad_weather_asks_indoor_first(app):
    app.state.external.wx = RAIN
    outs = talk(app, ["오늘 밤 놀 거 추천해줘", "실내 위주로", "공연 없이 둘이서 1인 5만원 8시부터 3시간",
                      "마곡, 대중교통", "조용한 카페"])
    first = outs[0]
    assert first["ask"]["slot"] == "indoor" and first["ask"]["options"] == ["실내 위주로", "상관없어요"]
    assert first["reply"].startswith("탑승권 보고 오늘 밤을 미리 살펴봤어요. 오늘 밤 9시쯤 비 예보가 있어요. 실내 위주로 짤까요?")
    assert outs[1]["ask"]["slot"] == "show"
    assert [o["ask"]["slot"] for o in outs[2:4]] == ["home", "prefs"]
    assert outs[-1]["packages"] and outs[-1]["request"]["indoor"] is True
    out = talk(app, ["밤에 놀래", "상관없어요"])[1]
    assert out["ask"]["slot"] == "show"  # '상관없어요'는 indoor=False 로 받고 다음 질문
    st = slot_state(SimpleNamespace(st=app.state.nchalo, booking_store=None), msgs("밤에 놀래", "상관없어요"),
                    weather=weather_alert({"hours": RAIN}))
    assert st.req["indoor"] is False and st.filled["indoor"] is False


def test_good_weather_never_asks_indoor(app):
    app.state.external.wx = CLEAR
    outs = talk(app, ["오늘 밤 놀 거 추천해줘"])
    assert outs[0]["ask"]["slot"] == "show"
    full = talk(app, ["KSPO DOME 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가, 야경 보고 싶어"])[0]
    assert full["packages"] and not full["request"].get("indoor")   # PlanRequest 기본값 False 는 있어도 된다


def test_car_and_drink_designated_driver(app):
    outs = talk(app, ["공연 없이 둘이서 1인 5만원 8시부터 3시간", "자차로 왔어요", "네, 한잔할 거예요", "고기"])
    assert [o["ask"]["slot"] for o in outs[:3]] == ["home", "drink", "prefs"]
    assert outs[1]["reply"].startswith("자차로 오셨으면 술 드실 계획이 있나요?")
    req = outs[-1]["request"]
    assert (req["home_mode"], req["drink"]) == ("car", True)
    st = slot_state(SimpleNamespace(st=app.state.nchalo, booking_store=None),
                    msgs("공연 없이 둘이서 1인 5만원 8시부터 3시간", "자차", "안 마셔요", "아무거나"))
    assert st.missing == [] and (st.req["home_mode"], st.req["drink"]) == ("car", False)


def test_taxi_then_place(deps):
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원 8시부터 3시간", "택시요"))
    assert st.next_slot == "home" and question_for(st, "ko") == QUESTIONS["ko"]["home_place"]
    st = slot_state(deps, msgs("공연 없이 둘이서 1인 5만원 8시부터 3시간", "택시요", "홍대"))
    assert st.next_slot == "prefs" and st.req["home_mode"] == "taxi" and st.req["home_name"] == "홍대"


# ---------------------------------------------------------------- 알약 빠른 답(#294)
def test_every_pill_answers_its_question(app, monkeypatch):
    """질문마다 내는 알약을 누르면(그 말을 보내면) 그 조건이 채워져 다음 질문으로 넘어간다. 질문에는 예시가 없다."""
    from server import slots as _slots
    from server.slots import SLOT_OPTIONS
    monkeypatch.setattr(_slots, "_future_options", lambda opts, *a, **k: opts)  # 지난 시각 빼기(#756)는 시계 따라 달라서 끈다
    app.state.external.wx = None
    lead = {"show": [], "party": ["공연 없이 놀아요"], "budget": ["공연 없이 놀아요", "둘이"],
            "time": ["공연 없이 놀아요", "둘이", "5만 원"], "home": ["공연 없이 놀아요", "둘이", "5만 원", "8시부터 3시간"],
            "prefs": ["공연 없이 놀아요", "둘이", "5만 원", "8시부터 3시간", "마곡, 대중교통"]}
    for slot, before in lead.items():
        rec, opts = SLOT_OPTIONS["ko"][slot]
        for o in opts:
            outs = talk(app, ["오늘 밤 계획 도와줘", *before, o])
            asked = outs[-2]["ask"]
            assert asked["slot"] == slot and asked["options"] == opts and asked["recommended"] == rec
            assert "처럼" not in asked["question"]
            nxt = outs[-1].get("ask")
            if slot == "home" and nxt and nxt["question"].startswith("어느 동네로"):
                continue   # 수단 알약만 눌렀다: 동네만 남았다(#649, 지어낸 동네를 알약으로 내지 않는다)
            assert not nxt or slot not in nxt["missing"], (slot, o, nxt)


def test_out_of_area_place_and_play_carry_to_plan_request(deps):
    """#575: '광화문에서 … 놀거리' → 슬롯 요청이 광화문 중심(area=auto + center)과 놀거리를 들고 간다."""
    st = slot_state(deps, msgs("광화문에서 둘이 저녁 먹고 놀거리, 3시간"), area="jamsil")
    assert st.req["area"] == "auto" and st.req["center"]["name"] == "광화문"
    assert "karaoke" in st.req["taste"]["play"]
    st = slot_state(deps, msgs("광화문에서 둘이 저녁", "아니다 잠실로 할게요"), area="jamsil")
    assert st.req["area"] == "jamsil" and "center" not in st.req
