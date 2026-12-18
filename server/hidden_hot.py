"""콘솔 개요: 숨은 핫플로 가는 손님·지출 비중(모델 추정, #651). 읽기 전용.

GET /api/console/hidden-share?area=jamsil
  이 지역의 다가오는 행사 밤(없으면 일상 저녁)에 엔진이 짜는 패키지 표본(취향 5종 × 3안)으로 센다.
  - guest_share: 패키지 손님의 가게 방문 중 숨은 핫플 방문 비중(안마다 손님이 고르게 나뉜다고 가정)
  - spend_share: 가게 결제액(할인 뒤) 중 숨은 핫플 몫
  - partner_won_per_guest: 숨은 핫플·핫플 등급 할인 중 제휴·정책 지원 재원이 내는 1인 평균(원)
실측 예약이 아니라 엔진 추천 표본에서 셈한 추정값이다.
"""
from __future__ import annotations

import threading
import time

from fastapi import FastAPI, Query

from engine import data, geo, place_tier, router

from .errors import ApiError
from .jsonutil import ok

PREFS = ([], ["술"], ["맛집"], ["카페", "디저트"], ["조용"])
TTL_S = 3600
_cache: dict = {}
_lock = threading.Lock()


def _event_for(area: str) -> dict | None:
    evs = [e for e in data.events(area) if e.get("end") and geo.parse_iso(e["end"]).hour >= 19]
    now = geo.now_kst()
    up = [e for e in evs if geo.parse_iso(e["end"]) >= now]
    pool = up or evs
    return sorted(pool, key=lambda e: e["start"])[0] if pool else None


def hidden_share(area: str) -> dict:
    ev = _event_for(area)
    base = ({"area": area, "mode": "event", "event_id": ev["id"]} if ev else
            {"area": area, "mode": "daily", "start": geo.iso(geo.now_kst().replace(hour=19, minute=30, second=0, microsecond=0))})
    visits = hid_visits = 0.0
    spend = hid_spend = partner = 0
    n_pkg = n_mixed = 0
    for pr in PREFS:
        try:
            pk = router.plan_packages(dict(base, prefs=pr, party_size=2), k=3)
        except Exception:  # noqa: BLE001 - 표본 하나가 실패해도 나머지로 센다
            continue
        for p in pk:
            paid = [s for s in p["stops"] if s.get("item")]
            if not paid:
                continue
            n_pkg += 1
            n_mixed += 1 if (p.get("tier_mix") or {}).get("mixed") else 0
            visits += 1.0
            hid_visits += sum(1 for s in paid if s.get("tier") == place_tier.HIDDEN) / len(paid)
            for s in paid:
                it = s["item"]
                spend += int(it["package"])
                partner += int((it.get("split") or {}).get("partner") or 0)
                if s.get("tier") == place_tier.HIDDEN:
                    hid_spend += int(it["package"])
    return {
        "area": area, "estimate": True, "basis": "엔진 추천 표본(모델 추정, 실제 예약 아님)",
        "scenario": {"mode": base["mode"], "event_id": ev["id"] if ev else None,
                     "event_name": (ev or {}).get("name") or (ev or {}).get("title"), "samples": n_pkg},
        "guest_share": round(hid_visits / visits, 3) if visits else None,
        "spend_share": round(hid_spend / spend, 3) if spend else None,
        "mix_rate": round(n_mixed / n_pkg, 3) if n_pkg else None,
        "partner_won_per_guest": int(round(partner / n_pkg / 100.0)) * 100 if n_pkg else None,
        "method": "숨은 핫플 = 밤 9시~자정 유동인구·매출(서울 상권 백분위)이 이 지역 중앙값보다 낮고, 밤에 문 연 근거가 있으며 "
                  "폐업률이 낮은 상권의 가게. 손님 비중은 안마다 손님이 고르게 나뉜다고 보고 센 값.",
        "sources": ["OA-15568", "OA-15572"],
    }


def register_hidden_hot_routes(app: FastAPI) -> None:
    @app.get("/api/console/hidden-share")
    def console_hidden_share(area: str = Query("jamsil", max_length=32)):
        """숨은 핫플로 가는 손님·지출 비중(모델 추정). 1시간 캐시."""
        if area not in {a["id"] for a in data.areas()}:
            raise ApiError(404, f"모르는 지역이에요: {area}", {"field": "area"})
        now = time.monotonic()
        with _lock:
            hit = _cache.get(area)
        if hit and hit[0] > now:
            return ok(hit[1])
        doc = hidden_share(area)
        with _lock:
            _cache[area] = (now + TTL_S, doc)
        return ok(doc)
