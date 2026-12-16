"""골목 좌석 정원 — N차로가 골목이 앉힐 수 있는 것보다 많은 자리를 팔지 않게 한다.

정원(15분 슬롯당, 좌석·분) = 밤에 여는 외식·주점 점포 추정 × 점포당 좌석 × 제휴 비율 × 행사 밤 빈 좌석 비율 × 15분.
- 밤에 여는 점포 = 호프·간이주점(bar_stores) + 그 밖의 외식 점포 × min(1, 외식 21~24시 매출 비중 / 0.26).
  night_stores 는 외식 10개 업종 '전체' 점포 수(커피·제과 포함)라 밤 영업 근거가 아니다 → 21~24시 외식 매출로 깎는다.
- 21~24시 외식 매출(외식 10업종, OA-15572)이 분기 1,000만 원 미만이거나 밤에 여는 점포 추정이 0이면 분산 후보에서
  뺀다(night_status 가 이유를 돌려준다). 예: 잠실나루역 골목은 21~24시 외식 카드매출 0원(분식·한식만, 주점 0곳).
- 한 구매자는 골목에 머무는 동안 겹치는 슬롯마다 '겹친 분'만큼 좌석·분을 쓴다(체류가 길면 더 쓴다 = 회전율).
  평균 체류 MEAN_DWELL_MIN 이면 15분마다 새로 앉을 수 있는 사람 = 빈 좌석 × 15 / 평균 체류(turnover_per_slot).
- 장부(SeatLedger)는 한 행사 밤의 판매를 모은다(simulate 는 행사 전체 구매자, router 는 넘겨받은 장부).
  골목이 차면 router 는 같은 자치구의 다음 골목 → 이웃 구 → 매진(sold_out_reason) 순으로 넘어간다.
모든 값은 가정치다(아래 상수, research/impact/E2_problem_effect.md §1-4 #4 와 같은 식).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import data, geo

SEATS_PER_STORE = 25        # 야간 업종 점포 1곳 좌석 수 — 가정(E2·externality 와 같음)
PARTNER_SHARE = 1.0         # 야간 업종 점포 중 N차로 손님을 받는 비율 — 가정(시범에서는 제휴 점포 비율로 낮춘다)
FREE_SEAT_SHARE = 0.35      # 행사 밤에 N차로에 내줄 수 있는 빈 좌석 비율 — 가정(E2 범위 0.20~0.50 의 가운데)
SLOT_MIN = 15               # 정원 슬롯(분)
MEAN_DWELL_MIN = 45         # 보고용 회전율 계산의 평균 체류(분) — 가정(router DWELL 식당·주점 40~60분)
NIGHT_FOOD_SALES_MIN_WON = 10_000_000   # 분기 21~24시 외식 매출 하한(≈ 하루 11만 원, 외식 2~3건) — 가정
FOOD_NIGHT_SHARE_FULL = 0.26  # 외식 21~24시 매출 비중이 이 이상이면 외식 점포 대부분이 밤에 연다고 본다(서울 상권 90분위)
EPS = 1e-6
BLOCK_LOAD = 0.9            # 판매가 넘친 슬롯이 이만큼 차 있으면 그 골목을 '다 참'으로 본다(더 작은 일행도 거의 못 앉음)
VISIT_WINDOW_MIN = 90       # router 후보 거르기: 시작 후 이 시간 안의 가장 빡빡한 슬롯 기준

ASSUMPTIONS = [
    f"밤에 여는 점포 = 호프·간이주점 + 그 밖의 외식 점포 × min(1, 외식 21~24시 매출 비중 / {FOOD_NIGHT_SHARE_FULL}) "
    f"(서울 상권 90분위). 21~24시 외식 매출이 분기 {NIGHT_FOOD_SALES_MIN_WON / 1e6:,.0f}백만 원 미만이면 분산 후보에서 뺀다",
    f"골목 정원(15분당) = 밤에 여는 점포 × {SEATS_PER_STORE}석 × 제휴 {PARTNER_SHARE:.0%} × 행사 밤 빈 좌석 "
    f"{FREE_SEAT_SHARE:.0%}(E2 범위 20~50%) × {SLOT_MIN}분 — 구매자는 머무는 분만큼 좌석·분을 쓴다",
    f"회전율: 평균 {MEAN_DWELL_MIN}분 머물면 15분마다 빈 좌석 × {SLOT_MIN}/{MEAN_DWELL_MIN} 명이 새로 앉는다",
    "골목이 차면 같은 자치구의 다음 골목 → 이웃 구 → 매진 순. 정원을 넘는 구매자는 패키지를 못 사고 기존처럼 움직인다",
]


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def night_evidence(alley: dict | None) -> tuple[float | None, float | None, str]:
    """(21~24시 외식 매출 원/분기, 21~24시 매출 비중, 근거 이름). 외식 자료가 없으면 전체 업종 21~24시 매출."""
    a = alley or {}
    ft, fs = _num(a.get("food_sales_total")), _num(a.get("food_night_sales_share"))
    if ft is not None and fs is not None:
        return ft * fs, fs, "외식 10업종 21~24시 매출(OA-15572)"
    s24, sh = _num(a.get("sales_21_24")), _num(a.get("night_sales_share"))
    return s24, sh, "전체 업종 21~24시 매출(외식 자료 없음)"


def night_open_stores(alley: dict | None) -> float:
    """밤(21~24시)에 여는 외식·주점 점포 추정."""
    a = alley or {}
    sales, share, _ = night_evidence(a)
    if sales is None or sales < NIGHT_FOOD_SALES_MIN_WON or not share:
        return 0.0
    ns = _num(a.get("night_stores")) or 0.0
    bars = min(ns, _num(a.get("bar_stores")) or 0.0)
    return bars + (ns - bars) * min(1.0, share / FOOD_NIGHT_SHARE_FULL)


def night_status(alley: dict | None) -> tuple[bool, str | None]:
    """분산 후보 자격: (True, None) 또는 (False, 이유)."""
    sales, share, src = night_evidence(alley)
    if sales is None:
        return True, None                       # 근거 자료 자체가 없으면 거르지 않는다(이유 없음)
    if sales < NIGHT_FOOD_SALES_MIN_WON:
        return False, (f"{src} 분기 {sales / 1e6:,.1f}백만 원 — 하한 {NIGHT_FOOD_SALES_MIN_WON / 1e6:,.0f}백만 원 미만"
                       "(밤에 문 연 가게 근거 없음)")
    if night_open_stores(alley) < 1.0:
        return False, "밤에 여는 외식·주점 점포 추정 0곳"
    return True, None


def free_seats(alley: dict | None) -> float:
    """행사 밤 N차로에 내줄 수 있는 동시 좌석 수(명) = 밤에 여는 점포 × 좌석 × 제휴 × 빈 좌석."""
    return max(0.0, night_open_stores(alley) * SEATS_PER_STORE * PARTNER_SHARE * FREE_SEAT_SHARE)


SHOP_MIN_SEATS = 4          # 가상 거점 정원 하한 — 일행 최대 인원(party_size 4). 이보다 작으면 한 팀도 못 받는다


def shop_capacity(alley_code, n_shops: int | None = None) -> dict | None:
    """가상 거점 하나의 행사 정원(명) — 골목 정원을 그 골목의 가상 거점 수로 나눈 가정치(실측 아님).

    골목 정원 = free_seats(동시 좌석, 위 공식). 거점 수 = 그 골목에서 N차로가 보낼 수 있는 가게(POI) 수(n_shops 로 덮어쓸 수 있다).
    예약 정원은 한 행사의 party_size 합이라 시간 슬롯과 회전율은 쳐 주지 않는다(한 번 앉는 것만 센다 = 보수적).
    골목 근거가 없으면 None(호출자가 기본값을 쓴다). 골목 정원이 0이어도 SHOP_MIN_SEATS 는 남긴다.
    반환: {"capacity", "alley_seats", "n_shops", "basis"}.
    """
    a = data.alley(str(alley_code)) if alley_code not in (None, "") else None
    if a is None:
        return None
    if n_shops is None:
        from . import router            # router 가 이 모듈을 import 하므로 함수 안에서
        n_shops = len(router._pois_by_alley(a.get("area")).get(str(a["code"]), [])) if a.get("area") else 0
    n = max(1, int(n_shops))
    seats = free_seats(a)
    cap = max(SHOP_MIN_SEATS, int(round(seats / n)))
    return {"capacity": cap, "alley_seats": round(seats, 1), "n_shops": n,
            "basis": f"가정(실측 아님): 골목 정원 {seats:,.0f}석 ÷ 가상 거점 {n}곳, 하한 {SHOP_MIN_SEATS}명"}


def turnover_per_slot(alley: dict | None) -> float:
    """평균 체류 기준 15분마다 새로 앉을 수 있는 사람 수(보고용)."""
    return free_seats(alley) * SLOT_MIN / MEAN_DWELL_MIN


def _slot(t):
    return int(t.timestamp() // (SLOT_MIN * 60))


def _overlaps(s0, s1):
    """[s0, s1) 와 겹치는 (슬롯, 겹친 분)."""
    if s1 <= s0:
        return []
    out = []
    k = _slot(s0)
    while True:
        a = datetime.fromtimestamp(k * SLOT_MIN * 60, tz=s0.tzinfo or geo.KST)
        b = a + timedelta(minutes=SLOT_MIN)
        if a >= s1:
            break
        ov = (min(b, s1) - max(a, s0)).total_seconds() / 60.0
        if ov > 0:
            out.append((k, ov))
        k += 1
    return out


class SeatLedger:
    """한 행사 밤의 골목 좌석 판매 장부(사람·분 단위).

    need: router 가 '자리가 남았다'고 볼 최소 인원(기본 = 요청 일행 인원). simulate 는 그룹 크기 × 에이전트 배율."""

    def __init__(self, area: str | None = None, need: float | None = None):
        self.area = area
        self.need = need
        self._cap: dict[str, float] = {}
        self.used: dict[tuple, float] = {}
        self.booked_people = 0.0
        self.rejected_people = 0.0
        self.blocked: set[str] = set()      # 판매가 넘친 골목: 이후 router 후보에서 '다 참'으로 본다

    def cap_seats(self, code) -> float:
        code = str(code)
        if code not in self._cap:
            self._cap[code] = free_seats(data.alley(code))
        return self._cap[code]

    def block(self, code) -> None:
        self.blocked.add(str(code))

    def overflow(self, stays, people: float, min_load: float = 0.0) -> set[str]:
        """이 체류를 더하면 정원을 넘는 골목 코드(min_load: 그 슬롯이 이미 이만큼 차 있는 경우만)."""
        need: dict[tuple, float] = {}
        for code, s0, s1 in stays:
            for k, ov in _overlaps(s0, s1):
                need[(str(code), k)] = need.get((str(code), k), 0.0) + people * ov
        out = set()
        for key, v in need.items():
            cap = self.cap_seats(key[0]) * SLOT_MIN
            used = self.used.get(key, 0.0)
            if used + v > cap + EPS and (cap <= 0 or used / cap >= min_load):
                out.add(key[0])
        return out

    def remaining_seats(self, code, s0, s1) -> float:
        """[s0, s1) 동안 가장 빡빡한 슬롯의 남은 좌석(명)."""
        if str(code) in self.blocked:
            return 0.0
        cap = self.cap_seats(code) * SLOT_MIN
        ov = _overlaps(s0, s1)
        if not ov:
            return self.cap_seats(code)
        return min((cap - self.used.get((str(code), k), 0.0)) / SLOT_MIN for k, _ in ov)

    def max_remaining_seats(self, code, s0, s1) -> float:
        """[s0, s1) 안에서 가장 여유 있는 슬롯의 남은 좌석(후보 거르기용)."""
        if str(code) in self.blocked:
            return 0.0
        cap = self.cap_seats(code) * SLOT_MIN
        ov = _overlaps(s0, s1)
        if not ov:
            return self.cap_seats(code)
        return max((cap - self.used.get((str(code), k), 0.0)) / SLOT_MIN for k, _ in ov)

    def fits(self, stays, people: float) -> bool:
        """stays: [(code, s0, s1)] — 모든 슬롯에서 남은 좌석·분 안에 들어가면 True."""
        need: dict[tuple, float] = {}
        for code, s0, s1 in stays:
            for k, ov in _overlaps(s0, s1):
                need[(str(code), k)] = need.get((str(code), k), 0.0) + people * ov
        return all(self.used.get(key, 0.0) + v <= self.cap_seats(key[0]) * SLOT_MIN + EPS for key, v in need.items())

    def book(self, stays, people: float) -> None:
        for code, s0, s1 in stays:
            for k, ov in _overlaps(s0, s1):
                key = (str(code), k)
                self.used[key] = self.used.get(key, 0.0) + people * ov
        self.booked_people += people

    def try_book(self, stays, people: float) -> bool:
        if self.fits(stays, people):
            self.book(stays, people)
            return True
        self.rejected_people += people
        return False

    def peak_load(self) -> dict[str, float]:
        """골목별 최대 슬롯 사용률(좌석·분 / 정원)."""
        out: dict[str, float] = {}
        for (code, _), v in self.used.items():
            c = self.cap_seats(code) * SLOT_MIN
            out[code] = max(out.get(code, 0.0), v / c if c > 0 else float("inf"))
        return out
