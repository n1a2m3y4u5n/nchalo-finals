"""보이는 코스 다양성·패키지 이름(engine/variety.py)."""
import json
import re
import unittest

from engine import router, variety


def _route(*stops):
    out = [{"role": "venue", "name": "출발"}]
    for k, extra in stops:
        out.append({"role": "poi", "poi_kind": k, "name": extra.get("name", "가게"), "alley_name": "송파나루역 일대", **extra})
    return out


def _n(k, **kw):
    return (k, kw)


class TestPackageName(unittest.TestCase):
    CASES = [
        ((_n("karaoke", name="악쓰는하마 코인노래연습장"), _n("dessert")), "코인노래방 패키지"),
        ((_n("restaurant", biz="중식"), _n("karaoke", name="수 노래방")), "노래방 패키지"),
        ((_n("escape"), _n("bar")), "방탈출 패키지"),
        ((_n("game"), _n("bowling")), "놀이공원형 패키지"),
        ((_n("boardgame"), _n("restaurant")), "보드게임 패키지"),
        ((_n("bowling"),), "볼링 패키지"),
        ((_n("billiards"),), "당구 패키지"),
        ((_n("comic"),), "만화카페 패키지"),
        ((_n("photo"), _n("dessert")), "셀프 사진 패키지"),
        ((_n("cinema"),), "심야 영화 패키지"),
        ((_n("walk"), _n("cafe")), "야경 산책 패키지"),
        ((_n("spot"), _n("restaurant")), "야경 산책 패키지"),
        ((_n("exhibit"), _n("bar")), "전시 감상 패키지"),
        ((_n("popup"),), "밤 마켓 구경 패키지"),
        ((_n("bar", biz="LP·재즈바"), _n("restaurant")), "음악 바 패키지"),
        ((_n("cafe"), _n("dessert")), "디저트 투어 패키지"),
        ((_n("restaurant"), _n("bar")), "한잔 패키지"),
        ((_n("restaurant"), _n("cafe")), "저녁과 디저트 패키지"),
        ((_n("restaurant"),), "든든한 저녁 패키지"),
    ]

    def test_kinds(self):
        for stops, want in self.CASES:
            with self.subTest(want=want):
                names = variety.package_names(_route(*stops))
                self.assertEqual(names[0][0], want)
                for ko, en in names:
                    self.assertTrue(ko.endswith("패키지"))
                    self.assertNotRegex(ko, r"[A-Za-z]")            # 한국어 이름에 영어 없음
                    self.assertNotRegex(ko, r"인기|추천|1위|가상")      # 근거 없는 말 없음
                    self.assertTrue(en.endswith(("package",)) or " package " in en)

    def test_unique_within_visible_set(self):
        ctx = type("C", (), {})()
        ctx.div = {}
        a = _route(_n("restaurant", biz="중식"), _n("karaoke"))
        b = _route(_n("karaoke"), _n("dessert"))
        c = _route(_n("karaoke"), _n("cafe"))
        got = [variety.pick_name(ctx, r)["package_name_ko"] for r in (a, b, c)]
        self.assertEqual(got, ["노래방 패키지", "디저트 곁들인 노래방 패키지", "카페 곁들인 노래방 패키지"])
        self.assertEqual(len(set(got)), 3)

    def test_plan_names_unique_and_varied(self):
        ev = {e["id"]: e for e in json.load(open("data/events.json", encoding="utf-8"))}["ev-004"]
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-004", "start": ev["end"], "party_size": 2,
               "home": {"lat": 37.4979, "lng": 127.0276}}
        pk = router.plan_packages(req, k=3)
        names = [p["package_name"] for p in pk]
        self.assertEqual(len(set(names)), len(names))
        self.assertTrue(all(re.search(r"패키지$", n) for n in names))
        stops = [[s for s in p["stops"][1:] if s.get("kind") != "home"] for p in pk]
        self.assertGreaterEqual(sum(any(s.get("activity") for s in st) for st in stops), 1)   # 상위 3안 중 놀거리 1안 이상
        firsts = [st[0].get("poi_kind") for st in stops if st]
        self.assertGreater(len(set(firsts)), 1)                                               # 모두 같은 종류로 시작하지 않는다

    def test_wanted_play_in_two_of_three(self):
        ev = {e["id"]: e for e in json.load(open("data/events.json", encoding="utf-8"))}["ev-004"]
        req = {"area": "jamsil", "mode": "event", "event_id": "ev-004", "start": ev["end"], "party_size": 2,
               "home": {"lat": 37.4979, "lng": 127.0276}, "taste": {"play": ["karaoke"]}}
        pk = router.plan_packages(req, k=3)
        self.assertGreaterEqual(sum(any(s.get("poi_kind") == "karaoke" for s in p["stops"]) for p in pk), 2)


if __name__ == "__main__":
    unittest.main()
