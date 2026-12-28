"""CPU sweep. Input CSV: video,density,frame,count (one-based, relative paths)."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import cv2
from processor import PersonDetector, select_people


def metrics(pairs):
    error = sum(abs(n - truth) for n, truth in pairs)
    total = sum(t for _, t in pairs)
    return error / len(pairs), max(0, 100 * (1 - error / total)) if total else None


def evaluate(path, labels, model, size, baseline, log, factory=PersonDetector):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    detector = factory(model, size, fps, baseline, "cpu")
    thresholds = [0.4] if baseline else [0.2, 0.25, 0.4]
    pairs = defaultdict(list)
    elapsed_by_conf = defaultdict(float)
    try:
        for i in range(1, max(labels) + 1):
            start = perf_counter()
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"Missing frame {i} in {path}")
            if i == 1:
                detector.model.predict(frame, imgsz=size, device="cpu", verbose=False, classes=[0])
                start = perf_counter()
            boxes, ids = detector.detect(frame)
            shared = perf_counter() - start
            for threshold in thresholds:
                start = perf_counter()
                people = list(select_people(boxes.conf, ids, threshold, baseline))
                elapsed_by_conf[threshold] += shared + perf_counter() - start
                if i in labels:
                    pairs[threshold].append((len(people), labels[i]))
                    if log is None:
                        continue
                    log.writerow([path.name, model, size, baseline, threshold, i, labels[i],
                                  len(people), ' '.join(str(t) for _, t in people if t is not None)])
    finally:
        cap.release()
    return pairs, elapsed_by_conf


if __name__ == "__main__":
    import torch
    torch.set_num_threads(2)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    clips = defaultdict(dict)
    with args.csv.open(encoding="utf-8-sig") as src:
        for row in csv.DictReader(src):
            key = (row["density"], args.csv.parent / row["video"])
            i, n = int(row["frame"]), int(row["count"])
            if i < 1 or n < 0 or i in clips[key]:
                raise ValueError(row)
            clips[key][i] = n
    with open(args.csv.with_suffix(".predictions.csv"), "w", newline="") as out, open(args.csv.with_suffix(".scores.csv"), "w", newline="") as summary:
        log, scores = csv.writer(out), csv.writer(summary)
        log.writerow("video model size baseline confidence frame truth count ids".split())
        scores.writerow("density video model size baseline confidence mae accuracy fps".split())
        for (density, path), labels in clips.items():
            for model in ("yolov8n.pt", "yolov8s.pt"):
                for size in (640, 960, 1280):
                    for baseline in ([True, False] if size == 640 and model == "yolov8n.pt" else [False]):
                        results, elapsed_by_conf = evaluate(path, labels, model, size, baseline, log)
                        for threshold, pairs in results.items():
                            scores.writerow([density, path.name, model, size, baseline, threshold,
                                             *metrics(pairs), max(labels) / elapsed_by_conf[threshold]])
                        print(path, model, size, baseline, flush=True)
                        summary.flush()
                        out.flush()
