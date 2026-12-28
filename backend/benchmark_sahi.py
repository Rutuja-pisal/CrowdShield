"""Compare production modes on the same one-based manual labels as benchmark.py."""
import argparse
import csv
from collections import defaultdict
from functools import partial
from pathlib import Path

import torch

from benchmark import evaluate, metrics
from processor import PersonDetector, dense_tiles


def compare(source):
    dense_tiles(1080, 1920)  # Exclude one-time SAHI import from steady-state timing.
    clips = defaultdict(dict)
    with source.open(encoding="utf-8-sig") as src:
        for row in csv.DictReader(src):
            path = source.parent / row["video"]
            frame, count = int(row["frame"]), int(row["count"])
            if frame < 1 or count < 0 or frame in clips[path]:
                raise ValueError(row)
            clips[path][frame] = count

    with source.with_suffix(".modes.csv").open("w", newline="") as summary:
        writer = csv.writer(summary)
        writer.writerow("video mode frames reference predicted mae fps".split())
        for path, truth in clips.items():
            for mode in ("standard", "dense"):
                results, elapsed = evaluate(path, truth, "yolov8n.pt", 1280, False, None,
                                            partial(PersonDetector, mode=mode))
                pairs = results[.2]
                row = [path.parent.name + "/" + path.name, mode, sorted(truth),
                       [ref for _, ref in pairs], [count for count, _ in pairs],
                       metrics(pairs)[0], round(max(truth) / elapsed[.2], 3)]
                writer.writerow(row)
                summary.flush()
                print(*row, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    torch.set_num_threads(2)
    compare(parser.parse_args().csv)
