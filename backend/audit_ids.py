"""Compare consecutive ByteTrack IDs to annotated MOT20 pedestrian IDs."""
from pathlib import Path

import cv2
import numpy as np
import torch
from scipy.optimize import linear_sum_assignment
from torchvision.ops import box_iou

from processor import PersonDetector, select_people


def audit():
    torch.set_num_threads(2)
    labels = np.loadtxt(Path(".deps/gt.txt"), delimiter=",")
    detector = PersonDetector("yolov8n.pt", 1280, 25, device="cpu")
    previous = {}
    comparisons = switches = 0
    cap = cv2.VideoCapture(".deps/dense%d.jpg")
    for i in range(1, 5):
        ok, frame = cap.read()
        assert ok
        boxes, ids = detector.detect(frame)
        people = list(select_people(boxes.conf, ids, .20))
        current_ids = [t for _, t in people if t is not None]
        assert len(set(current_ids)) == len(current_ids)
        gt = labels[(labels[:, 0] == i) & (labels[:, 6] == 1) & (labels[:, 7] == 1)]
        xyxy = gt[:, 2:6].copy()
        xyxy[:, 2:] += xyxy[:, :2]
        detected = boxes.xyxy[[j for j, _ in people]]
        iou = box_iou(torch.tensor(xyxy), torch.tensor(detected)).numpy()
        rows, cols = linear_sum_assignment(np.where(iou >= .5, 1 + iou, 0), maximize=True)
        current = {}
        for r, c in zip(rows, cols):
            t = people[c][1]
            if iou[r, c] >= .5 and t is not None:
                current[int(gt[r, 1])] = t
        for person in current.keys() & previous.keys():
            comparisons += 1
            switches += int(current[person] != previous[person])
        previous = current
        print(i, len(people), len(current_ids), len(current))
    cap.release()
    print("Consecutive matched pairs", comparisons, "ID changes", switches)


if __name__ == "__main__":
    audit()
