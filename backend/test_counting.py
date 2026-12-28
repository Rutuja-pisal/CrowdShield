import unittest
from unittest.mock import Mock
from types import SimpleNamespace
import numpy as np

from processor import select_people, PersonDetector, dense_tiles, merge_tiles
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

    def test_tile_merge(self):
        import torch
        from ultralytics.engine.results import Boxes

        def boxes(rows):
            return Boxes(torch.tensor(rows, dtype=torch.float32).reshape(-1, 6), (720, 800))

        left = (0, 0, 800, 720)
        right = (640, 0, 1440, 720)
        output = merge_tiles([
            (left, boxes([[690, 30, 740, 180, .6, 0], [770, 30, 800, 110, .9, 0]])),
            (right, boxes([[50, 30, 100, 180, .8, 0], [740, 0, 800, 100, .7, 0]])),
        ], (720, 1440))
        np.testing.assert_allclose(output.conf, [.8, .7])
        np.testing.assert_array_equal(output.xyxy, [[690, 30, 740, 180], [1380, 0, 1440, 100]])
        self.assertEqual(len(merge_tiles([(left, boxes([]))], (720, 1440))), 0)

    def test_modes_and_inference_frequency(self):
        import torch
        from ultralytics.engine.results import Boxes

        frame = np.zeros((1080, 1920, 3), np.uint8)
        detector = PersonDetector("yolov8n.pt", 1280, 30, device="cpu")
        detector.model = Mock()
        detector.model.predict.return_value = [SimpleNamespace(boxes=Boxes(torch.empty(0, 6), (600, 1067)))]
        detector.associate = Mock(return_value={})
        detector.detect(frame)
        self.assertEqual(detector.model.predict.call_count, 1)
        self.assertEqual(detector.model.predict.call_args.kwargs["imgsz"], 1280)
        detector.mode = "dense"
        detector.detect(frame[:720, :1280])
        self.assertEqual(detector.model.predict.call_count, 2)
        detector.model.reset_mock()
        detector.associate.reset_mock()
        detector.detect(frame)
        self.assertEqual(detector.model.predict.call_count, 4)
        self.assertTrue(all(call.args[0].shape[:2] == (600, 1067)
                            for call in detector.model.predict.call_args_list))
        detector.detect(frame)
        self.assertEqual(detector.model.predict.call_count, 4)
        frame[0, 0] = 255
        detector.detect(frame)
        self.assertEqual(detector.model.predict.call_count, 5)
        self.assertEqual(detector.associate.call_count, 3)
        self.assertEqual(len(dense_tiles(3840, 2160)), 4)
        self.assertEqual(len(dense_tiles(720, 1920)), 2)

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
