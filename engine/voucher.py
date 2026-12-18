"""금액권(정액 바우처) 모델 (#698).

식당·술집·카페·디저트 정거장은 정해진 메뉴 대신 금액권 한 장을 산다. 금액권 액면 안에서는 그 가게의 어떤 메뉴든
고를 수 있고, 넘는 금액은 가게에서 따로 낸다. 할인(숨은 핫플 등급 할인 포함)은 액면에 붙는다: 손님은 액면 − 할인을
내고, 가게는 계산대에서 액면만큼 정산받는다. 놀거리(방탈출·보드게임 등)는 지금처럼 1인 이용권 가격을 쓴다.

액면 선택지와 기본값은 data/dining_prices_seoul.json(한국소비자원 참가격 서울 외식비 기준, 출처·월 포함)에 있다.
가게별 메뉴·가격은 만들지 않는다.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "dining_prices_seoul.json"
KINDS = ("restaurant", "bar", "cafe", "dessert")
LINE_KO = "금액권 · 메뉴는 가게에서 자유롭게 골라요"
LINE_EN = "Voucher · pick any menu at the shop"


@lru_cache(maxsize=1)
def _doc() -> dict:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"voucher": {"restaurant": {"options": [10000, 15000, 20000], "base": 1},
                            "bar": {"options": [15000, 20000, 30000], "base": 1},
                            "cafe": {"options": [5000, 8000, 10000], "base": 0},
                            "dessert": {"options": [5000, 8000, 10000], "base": 0}},
                "budget_steps": {"low_below": 30000, "high_from": 70000}}


def is_voucher_kind(kind: str | None) -> bool:
    return kind in KINDS


def options(kind: str | None) -> list[int]:
    v = (_doc()["voucher"].get(kind or "") or {}).get("options")
    return [int(x) for x in v] if v else []


def default_face(kind: str | None, budget: int | None = None) -> int:
    """1인 예산으로 고른 기본 액면. 예산이 낮으면 한 단계 낮게, 높으면 한 단계 높게."""
    v = _doc()["voucher"].get(kind or "")
    if not v:
        return 0
    opts, i = [int(x) for x in v["options"]], int(v.get("base", 0))
    st = _doc().get("budget_steps") or {}
    b = int(budget or 50000)
    if b < int(st.get("low_below", 30000)):
        i -= 1
    elif b >= int(st.get("high_from", 70000)):
        i += 1
    return opts[max(0, min(len(opts) - 1, i))]


def label(face: int, lang: str = "ko") -> str:
    """"금액권 1.5만 원" / "Voucher 15,000 KRW"."""
    if lang == "en":
        return f"Voucher {int(face):,} KRW"
    man = face / 10000
    s = f"{man:.1f}".rstrip("0").rstrip(".")
    return f"금액권 {s}만 원" if face >= 10000 else f"금액권 {int(face):,}원"


def pay_of(face: int, rate: float) -> int:
    """손님이 내는 값 = 액면 − 할인, 100원 단위(router._items 와 같은 반올림)."""
    return int(round(int(face) * (1 - float(rate)) / 100.0)) * 100


def split_of(face: int, rate: float, shop_rate: float) -> dict:
    pk = pay_of(face, rate)
    shop = min(face - pk, int(round(face * float(shop_rate) / 100.0)) * 100)
    return {"shop": shop, "partner": (face - pk) - shop}


def _shift(price: dict, dl: int, dp: int) -> dict:
    """합계를 바뀐 만큼만 옮긴다(귀가 선택 등 다른 조정과 순서에 상관없이 같은 값, booking.apply_home_option 과 같은 방식)."""
    out = dict(price)
    if isinstance(out.get("list_total"), (int, float)):
        out["list_total"] = int(out["list_total"]) + dl
    if isinstance(out.get("package_total"), (int, float)):
        out["package_total"] = int(out["package_total"]) + dp
    if isinstance(out.get("list_total"), int) and isinstance(out.get("package_total"), int):
        out["saving"] = out["list_total"] - out["package_total"]
        out["saving_rate"] = round(out["saving"] / out["list_total"], 3) if out["list_total"] > 0 else 0.0
    return out


def apply_faces(pkg: dict, faces: dict | None) -> dict:
    """정거장 번호(order) → 액면으로 금액권을 바꾼 사본. 선택지에 없는 액면·금액권이 아닌 정거장은 무시한다.

    할인율(discount_rate)·가게 몫(shop_rate)은 그대로 두고 액면만 바꾼다. 가격 내역 줄을 바꾸고 합계는 바뀐 만큼만 옮긴다.
    web/js/voucher.js 가 화면에서 같은 계산을 한다.
    """
    if not faces:
        return pkg
    want = {}
    for k, v in faces.items():
        try:
            want[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    out = copy.deepcopy(pkg)
    price = out.get("price") or {}
    br = price.get("breakdown") or []
    dl = dp = 0
    for s in out.get("stops") or []:
        it = s.get("item") or {}
        vc = it.get("voucher") or {}
        face = want.get(int(s.get("order") or -1))
        if not vc or face is None or face not in (vc.get("options") or []) or face == it.get("list"):
            continue
        rate, shop_rate = float(it.get("discount_rate") or 0), float(it.get("shop_rate") or 0)
        old_l, old_p = int(it.get("list") or 0), int(it.get("package") or 0)
        it.update({"list": face, "package": pay_of(face, rate), "split": split_of(face, rate, shop_rate),
                   "name": label(face, (out.get("meta") or {}).get("lang") or "ko")})
        it["voucher"] = {**vc, "face": face}
        s["list_price"] = face
        for b in br:
            if b.get("order") == s.get("order") and b.get("voucher"):
                b.update({"name": f"{s.get('name')} · {it['name']}", "list": face, "package": it["package"],
                          "split": it["split"], "voucher": it["voucher"]})
        dl += face - old_l
        dp += it["package"] - old_p
    if (dl or dp) and price:
        out["price"] = _shift(price, dl, dp)
    return out
