# CrowdShield CPU counting pilot

The default is yolov8n.pt with imgsz 1280 and a 0.20 counting threshold.
The upload config accepts model (yolov8n.pt or yolov8s.pt), imgsz (640, 960, 1280)
and confidence. The dashboard still exposes its original controls.
For faster processing try 960, which scored 70.28% at 1.57 FPS on the dense clip.

## What was measured

Eight labeled frames from three public sequences. Each run processed frames 1 through 4 in order.
The sparse and moderate labels are my visual counts on frames 1 and 4, including identifiable
partial people. Distant figures and people cut off at the edges make the palace estimate uncertain.
Dense labels are the MOT20 human annotations with flag 1 and class 1 on frames 1–4.
I visually spot-checked the first and last overlays. MOT pedestrian labels exclude some visible bystanders.
This is a tuning sample with no independent holdout. It cannot establish accuracy on your videos.

| Scene | Reference | Original counts | New counts | MAE before / after | Accuracy before / after | CPU FPS before / after |
|---|---|---|---|---|---|---|
| Sparse | 3, 3 | 3, 3 | 3, 3 | 0 / 0 | 100% / 100% | 3.72 / 0.85 |
| Moderate | 28, 28 | 11, 12 | 23, 20 | 16.5 / 6.5 | 41.07% / 76.79% | 4.01 / 1.45 |
| Dense | 124, 124, 125, 125 | 19, 16, 18, 14 | 89, 96, 97, 97 | 107.75 / 29.75 | 13.45% / 76.10% | 3.54 / 0.98 |

MAE = sum(abs(prediction - truth)) / labeled frames.
Counting accuracy = 100 × max(0, 1 - sum(abs(prediction - truth)) / sum(truth)).
Blank when total truth is zero. False positives can offset misses within a frame.
FPS = frames / timed seconds for prediction, tracking, counting and decoding after the first read.
One warmup prediction, two PyTorch CPU threads requested, no model loading, drawing or export.
Short single runs are noisy. The app uses its normal runtime thread settings.

## Decisions

The baseline reproduces the original count settings (nano, 640, confidence 0.40, NMS IoU 0.45).
Increasing NMS IoU to 0.60 retains more overlapping boxes. Higher resolution gives distant
pedestrians more pixels. YOLO passes person boxes down to 0.10 to ByteTrack. The sweep shares
those predictions across count thresholds 0.20, 0.25 and 0.40. At settings up to 0.30,
a matched track can count up to 0.10 below the threshold, with a recovery floor of 0.15.
No predicted-only tracks are counted. The strongest current detection per ID wins.
Unconfirmed detections still count if confident enough. NMS reduces duplicates but distinct
IDs or unmatched boxes for one person remain possible.

Ultralytics is pinned because this version returns separate high and low pool indices.
Score fusion is disabled to let low-confidence detections pass second-stage matching.
The tracker uses the source FPS. Unique track IDs over a whole video can include reappearances.

The dense audit matched tracked boxes one-to-one to MOT20 annotations at IoU >= 0.50.
It found 71, 73, 74 and 77 matches, with zero ID changes across 206 consecutive matched
pairs and no duplicate counted IDs. Unmatched people are outside this continuity measure.
The end-to-end export contained four frames and reproduced all four dense counts.

At 1280 and 0.20, YOLOv8s reached 77.31% dense accuracy at 0.42 FPS.
Nano was faster and scored higher on the palace clip. SAHI 640-pixel slices with 20% overlap,
internal-edge filtering and global NMS at 0.50 reached 74.90% at 0.44 FPS for nano and
78.11% at 0.18 FPS for small. Slicing remains an offline experiment.

## Reproduce from backend

Use the project's PyTorch environment with Ultralytics 8.4.41 and lap 0.5.14.
Place [vtest.avi](https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi)
and [palace.mp4](https://raw.githubusercontent.com/ifzhang/ByteTrack/main/videos/palace.mp4)
beside the scripts. From [MOT20-03](https://huggingface.co/datasets/Lekim89/MOT20/tree/main/ablation/MOT20-03)
save img1/000001.jpg through 000004.jpg as .deps/dense1.jpg through dense4.jpg
and gt/gt.txt as .deps/gt.txt. These inputs and both model weights are present locally.

Run python test_counting.py, python benchmark.py evaluation.csv and python audit_ids.py.
The optional python benchmark_sahi.py uses SAHI 0.19.0 in a separate evaluation environment.
The local test packages are in .deps, which can be added to PYTHONPATH.
Each benchmark overwrites its corresponding scores and predictions CSVs.
For additional footage, copy evaluation.csv to a new filename and use one-based frame numbers
with paths relative to that CSV. Label frames across longer clips, especially crossings and occlusions.
