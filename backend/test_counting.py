import unittest
import numpy as np

from processor import select_people, PersonDetector
from benchmark import metrics


class CountingTests(unittest.TestCase):
    def test_count_once(self):
        self.assertEqual(list(select_people([.7, .8, .3], {0: 4, 1: 4}, .25)),
                         [(1, 4), (2, None)])

    def test_recovery(self):
        self.assertEqual(list(select_people([.18, .18], {0: 2}, .25)), [(0, 2)])
        self.assertEqual(list(select_people([], {}, .25)), [])

    def test_metrics(self):
        self.assertEqual(metrics([(3, 4), (5, 4)]), (1, 75))
        self.assertEqual(metrics([(0, 0)]), (0, None))

    def test_bytetrack(self):
        from ultralytics.engine.results import Boxes
        detector = PersonDetector("yolov8n.pt", 640, 30, device="cpu")
        frame = np.zeros((200, 200, 3), dtype=np.uint8)

        def update(xs, confidence):
            rows = np.array([[x, 10, x+30, 100, confidence, 0] for x in xs], dtype=np.float32)
            return detector.associate(Boxes(rows.reshape(-1, 6), frame.shape[:2]), frame)

        ids = update([10, 120], .9)
        self.assertEqual(len(set(ids.values())), 2)
        swapped = {0: ids[1], 1: ids[0]}
        self.assertEqual(update([118, 12], .9), swapped)
        self.assertEqual(update([116, 14], .18), swapped)
        mixed = Boxes(np.array([[16,10,46,100,.18,0], [114,10,144,100,.9,0]], np.float32), frame.shape[:2])
        self.assertEqual(detector.associate(mixed, frame), ids)
        self.assertEqual(update([], .9), {})
        self.assertEqual(update([112, 18], .9), swapped)


if __name__ == "__main__":
    unittest.main()
