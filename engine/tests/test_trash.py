"""야간 쓰레기 위험 지도."""
import unittest

from engine import trash


class TestTrashHotspots(unittest.TestCase):
    def test_hotspots(self):
        h = trash.trash_hotspots("jamsil")
        self.assertTrue(h)
        self.assertTrue(all(0 <= x["risk"] <= 1 and x["why"] for x in h))
        self.assertEqual([x["risk"] for x in h], sorted((x["risk"] for x in h), reverse=True))


if __name__ == "__main__":
    unittest.main()
