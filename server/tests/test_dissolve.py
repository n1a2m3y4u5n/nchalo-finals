"""GET /api/dissolve-sim (콘솔 해산 시뮬레이션, #283). 가짜 엔진으로 모양·캐시·실측 대체값을 본다."""
from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from server import dissolve
from server.tests.helpers import Env

CALLS: Counter = Counter()


def _side(peak, t50, t90):
    return {"station_queue_max": {"올림픽공원": peak, "한성백제": 0}, "clear_T50_min": t50, "clear_T90_min": t90,
            "station_queue_series": {"올림픽공원": [{"min": 0, "queue": 0}, {"min": 20, "queue": peak},
                                                {"min": 60, "queue": 0}]}}


def simulate(area, event_id, n_users=500, seed=7):
    CALLS["simulate"] += 1
    return {"baseline": _side(3432, 42.3, 74.9), "nchalo": _side(1757, 35.1, 70.0),
            "params": {"event_id": event_id, "event_title": "콘서트", "n_users": n_users, "venue_station": "올림픽공원",
                       "scale_people_per_agent": 30.0, "calibration": "fitted-concert"}}


def exit_quantile(calibration="fitted-concert", q=0.9):
    return 70.8


def plan_exit_waves(venue_code, attendance=None, end_time=None, sections=6, **kw):
    CALLS["plan"] += 1
    share, alt = kw["alt_share_max"], kw["alt_station"]
    same = alt == "잠실새내"
    clear = 132 if same else {0.10: 117, 0.25: 112, 0.40: 112}[share]
    return {"venue_name": "잠실종합운동장", "station": {"name": "종합운동장"},
            "alt_station": {"share": 0.0 if same else min(share, 0.25), "station": {"name": alt, "lines": ["2" if same else "9"]},
                            "waves": {"clear_min": clear}, "without_lever": {"waves_clear_min": 132}}}


class DissolveTests(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        self.env = Env()
        self.env.engine._modules["simulate"] = SimpleNamespace(simulate=simulate, exit_quantile=exit_quantile)
        self.env.engine._modules["exitwave"] = SimpleNamespace(plan_exit_waves=plan_exit_waves)
        self.c = self.env.client

    def tearDown(self):
        self.env.close()

    def test_shape_and_cache(self):
        r = self.c.get("/api/dissolve-sim")
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        q = b["queue"]
        self.assertEqual((q["baseline"]["peak"], q["nchalo"]["peak"], q["fewer"]), (3432, 1757, 1675))
        self.assertAlmostEqual(q["reduction_pct"], 0.488, places=3)
        self.assertEqual(q["station"], "올림픽공원")
        self.assertEqual(q["nchalo"]["series"][1], {"min": 20, "queue": 1757})
        self.assertEqual(b["clear"]["baseline"], {"t50_min": 42.3, "t90_min": 74.9})
        self.assertEqual(b["clear"]["nchalo"]["t90_min"], 70.0)
        self.assertEqual([(x["share"], x["clear_min"]) for x in b["alt"]["rows"]], [(0.0, 132), (0.1, 117), (0.25, 112)])
        self.assertEqual(b["alt"]["same_line"]["clear_min"], 132)
        self.assertEqual(b["alt"]["same_line"]["best_share"], 0.0)
        self.assertEqual(b["real"]["engine_t90_min"], 70.8)
        self.assertGreaterEqual(b["real"]["n"], 1)
        self.c.get("/api/dissolve-sim")
        self.assertEqual(CALLS["simulate"], 1)   # 6시간 캐시
        self.assertEqual(CALLS["plan"], 4)
        self.assertEqual(b["alt"]["cap"], {"share_max": 0.4, "best_share": 0.25, "clear_min": 112})


class RealNightsTests(unittest.TestCase):
    def test_file_filters_ok_concert(self):
        doc = {"places": {"POI127": {"venue": "KSPO", "kind": "concert", "nights": [
            {"date": "2026-11-28", "quality": "ok", "T90_min": 60},
            {"date": "2026-12-09", "quality": "noisy", "T90_min": 10},
            {"date": "2026-12-10", "quality": "ok", "T90_min": None}]},
            "POIX": {"kind": "sports", "nights": [{"date": "d", "quality": "ok", "T90_min": 30}]}}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps(doc), encoding="utf-8")
            nights, src = dissolve.real_nights(p)
        self.assertEqual(src, "file")
        self.assertEqual([n["T90_min"] for n in nights], [60.0])

    def test_static_fallback(self):
        nights, src = dissolve.real_nights(Path("없는파일.json"))
        self.assertEqual(src, "static")
        self.assertEqual(sorted(n["T90_min"] for n in nights), [40, 50, 60, 60, 60, 70, 70, 110])

    def test_repo_labels_match_static(self):
        if not dissolve.LABELS_FILE.exists():
            self.skipTest("pipeline/work 없음")
        nights, src = dissolve.real_nights()
        self.assertEqual(sorted(n["T90_min"] for n in nights), sorted(r["T90_min"] for r in dissolve.STATIC_REAL_NIGHTS))


if __name__ == "__main__":
    unittest.main()
