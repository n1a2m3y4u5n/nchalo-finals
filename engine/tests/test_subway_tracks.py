"""정적 OSM 지하철 선로(data/subway_lines.json) 잘라내기·보강 단위 테스트."""
import unittest

from engine import subway_router, subway_tracks


def _min_dist_to_tracks(pt: list[float], tracks: list[list[list[float]]]) -> float:
    best = float("inf")
    for tr in tracks:
        cum = subway_tracks._cum_dists(tr)
        d = subway_tracks._project(tr, cum, pt)[0]
        if d < best:
            best = d
    return best


class SubwayTracksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = subway_tracks.load_lines()

    def test_static_data_loaded_and_under_2mb(self):
        self.assertTrue(subway_tracks.DATA_PATH.exists())
        self.assertLessEqual(subway_tracks.DATA_PATH.stat().st_size, 2 * 1024 * 1024)
        for key in ("1호선", "2호선", "3호선", "4호선", "5호선", "9호선"):
            self.assertIn(key, self.lines)
            self.assertTrue(len(self.lines[key]) >= 1)

    def test_hyehwa_to_seoul_line4_follows_track(self):
        """혜화 → 서울역(4호선): 점 수가 2개보다 많고 중간 점이 실제 4호선 선로 근처다."""
        res = subway_router.route((37.5823, 127.0019), (37.5547, 126.9707))
        self.assertIsNotNone(res)
        sub = next(s for s in res["paths"][0]["sections"] if s["mode"] == "subway")
        self.assertIn("4호선", sub["lines"][0])
        pts = sub["path"]
        # 역 좌표 7개 직선보다 훨씬 촘촘한 선로 곡선
        self.assertGreater(len(pts), 2)
        self.assertGreater(len(pts), sub["stations"] + 1)
        mid = pts[len(pts) // 2]
        self.assertLess(_min_dist_to_tracks(mid, self.lines["4호선"]), 50.0)
        # 중간 역(충무로)도 선로에서 200m 안에 놓인다
        chungmuro = [37.561318, 126.994076]
        cum = subway_tracks._cum_dists(pts)
        self.assertLess(subway_tracks._project(pts, cum, chungmuro)[0], 200.0)

    def test_ddp_to_seongsu_line2_follows_track(self):
        """동대문역사문화공원 → 성수(2호선): 점 수가 2개보다 많고 중간 점이 실제 2호선 선로 근처다."""
        res = subway_router.route((37.5651, 127.0079), (37.5446, 127.0557))
        self.assertIsNotNone(res)
        sub = next(s for s in res["paths"][0]["sections"] if s["mode"] == "subway")
        self.assertIn("2호선", sub["lines"][0])
        pts = sub["path"]
        self.assertGreater(len(pts), 2)
        self.assertGreater(len(pts), sub["stations"] + 1)
        mid = pts[len(pts) // 2]
        self.assertLess(_min_dist_to_tracks(mid, self.lines["2호선"]), 50.0)
        # 중간 역(왕십리)이 잘라낸 선로 근처에 있다(반대쪽 긴 순환 호로 잘못 자르지 않음)
        wangsimni = [37.5612, 127.0371]
        cum = subway_tracks._cum_dists(pts)
        self.assertLess(subway_tracks._project(pts, cum, wangsimni)[0], 250.0)

    def test_transfer_slices_each_line_separately(self):
        """환승이 있으면 노선별로 따로 자른다(예: 4호선 → 3호선 또는 2호선)."""
        res = subway_router.route((37.5823, 127.0019), (37.4979, 127.0276))  # 혜화 → 강남
        subs = [s for s in res["paths"][0]["sections"] if s["mode"] == "subway"]
        self.assertGreaterEqual(len(subs), 2)
        for s in subs:
            self.assertGreater(len(s["path"]), 2)
            keys = subway_tracks.candidate_keys(s["lines"][0])
            tracks = [t for k in keys for t in self.lines.get(k, [])]
            mid = s["path"][len(s["path"]) // 2]
            self.assertLess(_min_dist_to_tracks(mid, tracks), 80.0)

    def test_unknown_line_keeps_straight_fallback(self):
        """노선 이름이 안 맞거나 데이터가 없으면 기존 직선 좌표를 그대로 둔다."""
        orig = [[37.5823, 127.0019], [37.5547, 126.9707]]
        sec = {"mode": "subway", "lines": ["없는노선 99호선"], "stations": 1, "path": list(orig)}
        subway_tracks.enrich_section(sec, source="local")
        self.assertEqual(sec["path"], orig)

    def test_kakao_detailed_path_preserved(self):
        """카카오 대중교통 경로처럼 이미 선로 좌표가 촘촘하면 덮어쓰지 않는다."""
        dense = [[37.5823 - i * 0.001, 127.0019 - i * 0.001] for i in range(20)]
        sec = {"mode": "subway", "lines": ["4호선"], "stations": 6, "path": list(dense)}
        subway_tracks.enrich_section(sec, source="kakao")
        self.assertEqual(sec["path"], dense)

    def test_two_point_seoul_path_enriched(self):
        """서울시 환승경로처럼 양 끝 2점만 있어도 정적 선로에서 잘라 채운다."""
        sec = {"mode": "subway", "lines": ["4호선"], "stations": 0,
               "path": [[37.582336, 127.001844], [37.554924, 126.971597]]}
        subway_tracks.enrich_section(sec, source="seoul")
        self.assertGreater(len(sec["path"]), 10)
        mid = sec["path"][len(sec["path"]) // 2]
        self.assertLess(_min_dist_to_tracks(mid, self.lines["4호선"]), 50.0)


if __name__ == "__main__":
    unittest.main()
