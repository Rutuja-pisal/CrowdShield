# Recorded video detection modes

Choose the mode under the upload area or send `detection_mode` in the upload config.
Standard (`standard`, default) uses the existing full-frame YOLO settings. Dense Crowd
(`dense`) uses SAHI 0.11.36 above 1280 pixels on the long side. Smaller recordings
keep standard inference. The requested mode is saved in the SQLite session summary.

SAHI divides each dimension above 960 pixels into two overlapping windows, with
20% overlap and up to four tiles. Each crop uses YOLO with imgsz 960. Only changed
tiles need inference. A job retains the preceding raw tiles and predictions for exact
pixel comparisons. Every frame gets a fresh ByteTrack update. No extra full-frame
inference runs on sliced frames. Internal edge fragments are filtered and projected
person detections pass through global NMS at 0.50 IoU before tracking. Counts, zones,
motion, risk, alerts and reports all use this same set of tracked detections.

## Local CPU comparison

Run `python benchmark_sahi.py data/manual.csv` from backend. The local recordings and
labels stay under ignored data/. For other recordings use the evaluation.csv format
with one-based frames and paths relative to the labels file. Output goes to a sibling
.modes.csv file. The benchmark uses YOLOv8n, confidence 0.20, CPU and the existing
two-thread benchmark setup. It processes frames 1 through 31 in sequence per clip and
mode, with one warmup prediction. Timing includes inference, merging, tracking,
counting and decoding after the first frame. It excludes loading, drawing and export.

| Recording | Visual counts on frames 1, 6, 31 | Standard | Dense | MAE standard / dense | FPS standard / dense |
|---|---|---|---|---|---|
| Spectators, 2868 × 2160 | 183, 183, 178 | 67, 72, 86 | 151, 151, 153 | 106.33 / 29.67 | 4.03 / 1.93 |
| Pedestrians, 2160 × 3840 | 193, 192, 194 | 144, 142, 135 | 175, 177, 167 | 52.67 / 20.00 | 5.19 / 2.32 |

The six-frame MAE dropped from 79.50 to 24.83 (68.8%). Combined throughput
was 4.54 versus 2.11 FPS, calculated using total frames over total processing time.
Visible people were marked by hand on reduced frames, including identifiable partial
people. Frame 6 was checked against frame 1 for entries and exits. Umbrellas, edge
crops and overlapping people make these reference counts approximate.

On frames 1 and 6, 832 inputs with 16% overlap and 896 inputs with 20% overlap
had MAEs of 42.5 and 36.0 versus 24.25 for 960 with 20% overlap. Frame 31 was
checked after choosing settings. This small sample has no independent video holdout.
Both modes undercounted. Count error cannot establish individual recall, ID stability
or false-positive rates. Large people crossing seams may be missed, and NMS can
suppress nearby people or retain imperfect duplicates. CPU speed varies by hardware.

---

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
78.11% at 0.18 FPS for small. These are historical results from the original offline experiment.

## Reproduce from backend

Use the project's PyTorch environment with Ultralytics 8.4.41 and lap 0.5.14.
Place [vtest.avi](https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi)
and [palace.mp4](https://raw.githubusercontent.com/ifzhang/ByteTrack/main/videos/palace.mp4)
beside the scripts. From [MOT20-03](https://huggingface.co/datasets/Lekim89/MOT20/tree/main/ablation/MOT20-03)
save img1/000001.jpg through 000004.jpg as .deps/dense1.jpg through dense4.jpg
and gt/gt.txt as .deps/gt.txt. Only the two model weights ship with this checkout.

Run python test_counting.py, python benchmark.py evaluation.csv and python audit_ids.py.
Each benchmark overwrites its corresponding scores and predictions CSVs.
For additional footage, copy evaluation.csv to a new filename and use one-based frame numbers
with paths relative to that CSV. Label frames across longer clips, especially crossings and occlusions.
