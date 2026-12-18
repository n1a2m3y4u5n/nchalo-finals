"""화면용 표 내보내기 (#374): ml/models/venue_any.json → web/data/venue_any.json (웹이 그대로 읽는 작은 판).

    python -m ml.export_web

필드는 web/js/venue-now.js predict 가 쓰는 것만(lat·lng·lines·p·base_median·excess_q), p 는 소수 둘째 자리.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "ml" / "models" / "venue_any.json"
OUT = ROOT / "web" / "data" / "venue_any.json"
KEEP = ("lat", "lng", "lines", "base_median", "excess_q")


def export() -> dict:
    m = json.loads(SRC.read_text(encoding="utf-8"))
    st = {n: {**{k: s.get(k) for k in KEEP}, "p": [[round(v, 2) for v in row] for row in s["p"]]} for n, s in m["stations"].items()}
    return {"model_id": m["model_id"], "built_from": m.get("built_from"), "period": m.get("period", ["2025-01-01", "2025-12-31"]),
            "stations": st}


if __name__ == "__main__":
    out = export()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text, encoding="utf-8")
    print(out["model_id"], len(out["stations"]), "stations", len(text), "bytes")
