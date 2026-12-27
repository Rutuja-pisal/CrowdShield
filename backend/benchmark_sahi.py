"""Optional SAHI experiment. Use the same tracker after cross-tile NMS."""
import csv
from collections import defaultdict

import torch
from torchvision.ops import nms
from ultralytics.engine.results import Boxes
from sahi.slicing import get_slice_bboxes

from benchmark import evaluate, metrics
from processor import PersonDetector
from pathlib import Path


class SlicedDetector(PersonDetector):
    def detect(self, frame, confidence=.25):
        h, w = frame.shape[:2]
        candidates = []
        for x, y, right, bottom in get_slice_bboxes(h, w, 640, 640, overlap_height_ratio=.2, overlap_width_ratio=.2):
            result = self.model.predict(frame[y:bottom, x:right], imgsz=640, classes=[0],
                                        conf=self.low, iou=self.iou, max_det=3000,
                                        device="cpu", verbose=False)[0]
            data = result.boxes.data.cpu().clone()
            # Exclude fragments against internal seams.
            keep = (((x == 0) | (data[:, 0] > 2)) & ((y == 0) | (data[:, 1] > 2))
                    & ((right == w) | (data[:, 2] < right-x-2))
                    & ((bottom == h) | (data[:, 3] < bottom-y-2)))
            data[:, :4] += torch.tensor([x, y, x, y])
            candidates.append(data[keep])
        data = torch.cat(candidates)
        boxes = Boxes(data[nms(data[:, :4], data[:, 4], .5)].numpy(), (h, w))
        return boxes, self.associate(boxes, frame)


if __name__ == "__main__":
    torch.set_num_threads(2)
    labels = defaultdict(dict)
    with open("evaluation.csv") as src:
        for row in csv.DictReader(src):
            if row["density"] == "dense":
                labels[Path(row["video"])][int(row["frame"])] = int(row["count"])
    with open("sliced.predictions.csv", "w", newline="") as out, open("sliced.scores.csv", "w", newline="") as summary:
        csv.writer(out).writerow("video model size baseline confidence frame truth count ids".split())
        writer = csv.writer(summary)
        writer.writerow("video model confidence mae accuracy fps".split())
        for path, truth in labels.items():
            for model in ("yolov8n.pt", "yolov8s.pt"):
                results, elapsed = evaluate(path, truth, model, 640, False, csv.writer(out), SlicedDetector)
                for t, counts in results.items():
                    writer.writerow([path, model, t, *metrics(counts), max(truth)/elapsed[t]])
                summary.flush()
