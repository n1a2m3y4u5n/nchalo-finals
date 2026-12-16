"""취향 반영 시연: 같은 패키지 요청이 가상 일행마다 다른 순서로 나온다.

    python -m server.preference_demo

임시 메모리 DB 로 서버를 띄워(디스크·배포 환경은 건드리지 않는다) 시연 행사를 만들고, 가상 일행 3팀의 취향 기록을
선택·후기 경로로 만든 뒤, 같은 /api/plan 요청의 엔진 순서와 취향 반영 순서를 일행별로 출력한다.
모두 가상 데이터이며 추천 정확도가 좋아졌다는 주장이 아니다. ml.prefer 가 없으면 기능이 꺼진 채로 안내만 출력한다.
"""
from __future__ import annotations

import os
import sys
import warnings

warnings.filterwarnings("ignore")
os.environ["NCHALO_DB_PATH"] = ":memory:"
os.environ.setdefault("NCHALO_ORG_CODE", "preference-demo")


def run(out=print) -> dict | None:
    from fastapi.testclient import TestClient

    from server.main import create_app
    from server.preference import HONESTY

    org_code = os.environ["NCHALO_ORG_CODE"]
    org = TestClient(create_app())
    org.post("/api/organizer/login", json={"code": org_code})
    ev = org.post("/api/organizer/demo/reset", json={"end_in_min": 20}).json()
    seed = org.post("/api/demo/preference-seed")
    if seed.status_code != 200:
        out(f"취향 모델을 쓸 수 없어 시연을 건너뜁니다: {seed.json().get('message') or seed.text}")
        out("(ml.prefer 가 아직 없으면 기능이 꺼지고 엔진 원래 순서로 동작합니다.)")
        return None
    seed = seed.json()
    out("== 가상 일행의 취향 기록 (모두 가상 데이터) ==")
    for p in seed["parties"]:
        feats = ", ".join(f"{f['label']} {f['weight']:+.2f}" for f in p["top_features"]) or "기록 없음"
        out(f"- {p['label']}: 선택 {p['n_choices']}회·후기 {p['n_reviews']}건 → 배운 취향 {feats}")
    scenarios = [("기본 요청", {}), ("'술' 취향을 입력한 요청", {"prefs": ["술"]}), ("'디저트' 취향을 입력한 요청", {"prefs": ["디저트"]})]
    result: dict = {}

    def fmt(rows):
        return " > ".join(f"{r['title'].replace('공연 끝, ', '')}[{'·'.join(r['kinds']) or '-'}]" for r in rows)

    for name, extra in scenarios:
        out(f"\n== {name}: 같은 /api/plan 요청({ev['event_id']})을 일행마다 보냄 ==")
        for i, p in enumerate(seed["parties"]):
            c = TestClient(org.app)
            c.cookies.set("nc_sid", p["session_id"])
            plan = c.post("/api/plan?k=3", json={"area": "jamsil", "mode": "event", "event_id": ev["event_id"],
                                                 "party_size": 2, **extra}).json()
            ex = c.get("/api/preference/explain").json()
            result[(name, p["key"])] = ex
            if not ex.get("shown_order"):
                out(f"- {p['label']}: 취향 반영 안 됨({ex.get('reason') or (plan['preference'] or {}).get('reason')})")
                continue
            if i == 0:
                out(f"  엔진 순서                    : {fmt(ex['baseline_order'])}")
            mark = "바뀜" if ex["changed"] else "같음"
            out(f"  {p['label'][:8]:<10} 취향 반영 순서({mark}): {fmt(ex['shown_order'])}")
    out(f"\n{HONESTY}")
    return result


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    run()
