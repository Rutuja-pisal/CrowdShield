"""Process uploaded video with full-frame YOLO detection and ByteTrack."""

import base64
import csv
import logging
from functools import lru_cache
from math import ceil
import smtplib
import threading
import time
from collections import deque
from contextlib import nullcontext
from datetime import datetime
from email.mime.text import MIMEText
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter
from zones import Zone
from risk_engine import RiskEngine, CSV_FIELDS as RISK_FIELDS, risk_csv
from crowd_analytics import CrowdAnalytics as MotionAnalytics, FIELDS, VideoClock, csv_metrics


logger = logging.getLogger(__name__)
TRACKER_LOCK = threading.Lock()


class JobStore:
    """Thread-safe in-memory store shared by the worker and FastAPI."""

    def __init__(self, database=None):
        self.database = database
        self._data = {}
        self._lock = threading.Lock()

    def create(self, job_id: str, data: dict):
        with self._lock:
            self._data[job_id] = data.copy()

    def update(self, job_id: str, updates: dict):
        if self.database and updates.get("status") in ("done", "error"):
            self.database.finish(job_id, updates)
        with self._lock:
            if job_id in self._data:
                self._data[job_id].update(updates)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._data.get(job_id)
            if job is not None:
                return job.copy()
        return self.database.get(job_id) if self.database else None


class CrowdAnalytics:
    def __init__(self, shape):
        self.frames = 0
        self.people_total = 0
        self.peak_people_count = 0
        self.track_ids = set()
        self.heatmap = np.zeros(shape, dtype=np.float32)

    def record_frame(self, people_count, track_ids, centers):
        self.frames += 1
        self.people_total += people_count
        self.peak_people_count = max(self.peak_people_count, people_count)
        self.track_ids.update(track_ids)
        for x, y in centers:
            self.heatmap[y, x] += 1

        return {
            "people_count": people_count,
            "peak_people_count": self.peak_people_count,
            "average_people_count": round(self.people_total / self.frames, 2),
            "unique_people_tracked": len(self.track_ids),
        }

    def save_heatmap(self, path):
        if not self.heatmap.any():
            return
        density = gaussian_filter(self.heatmap, sigma=40)
        normalized = cv2.normalize(density, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        colors = cv2.applyColorMap(normalized, cv2.COLORMAP_JET)
        background = np.full_like(colors, 22)
        cv2.imwrite(str(path), cv2.addWeighted(colors, 0.65, background, 0.35, 0))


class CrowdAlerts:
    fields = ("timestamp", "video_time_sec", "type", "level", "severity", "risk_score",
              "zone", "basis", "contributions")

    def __init__(self, log, sustained_sec, cooldown_sec, config):
        self.log = log
        self.sustained_sec = sustained_sec
        self.cooldown_sec = cooldown_sec
        self.config = config
        self.history = []
        self.severity = self.last_known = None
        self.since = self.active = None
        self.last_sent = -float("inf")
        self.unavailable_frames = 0

    def check(self, risk, zones, video_time):
        """Return True when the worker should publish immediately, even between previews."""
        severity = risk["classification"] if risk["score"] is not None else "UNAVAILABLE"
        changed = self.severity != severity
        if changed:
            self.severity = severity
            self.since = video_time
            self.active = None
        if severity == "UNAVAILABLE":
            self.unavailable_frames += 1
            return changed

        escalation = severity == "HIGH" and self.last_known != "HIGH"
        self.last_known = severity
        if severity == "LOW" or self.active is not None:
            return changed
        if severity == "MEDIUM" and video_time - self.since + 1e-9 < self.sustained_sec:
            return changed
        if not escalation and video_time - self.last_sent + 1e-9 < self.cooldown_sec:
            return changed

        peak = max((z["occupancy_pct"] for z in zones), default=0)
        zone = ", ".join(z["name"] for z in zones if z["occupancy_pct"] == peak and peak > 0)
        points = sorted(risk["contributions"].items(), key=lambda item: -item[1])
        alert = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "video_time_sec": round(video_time, 3),
            "type": "CROWD_RISK",
            "level": "CRITICAL" if severity == "HIGH" else "WARNING",
            "severity": severity,
            "risk_score": round(risk["score"], 4),
            "zone": zone,
            "basis": risk["basis"],
            "contributions": ", ".join(f"{key} {value:.2f}" for key, value in points if value > 0),
        }
        self.active = alert
        self.history.append(alert)
        self.last_sent = video_time
        safe_zone = "'" + zone if zone.startswith(("=", "+", "-", "@")) else zone
        if self.log is not None:
            self.log.writerow({**alert, "zone": safe_zone})
        enabled = str(self.config.get("email_enabled", False)).lower() in ("true", "1", "yes")
        if severity == "HIGH" and enabled:
            threading.Thread(target=self._send_email, args=(alert,), daemon=True).start()
        return True

    def snapshot(self):
        return {"alerts": self.history.copy(), "active_alert": self.active,
                "unavailable_frames": self.unavailable_frames}

    def _send_email(self, alert):
        sender = self.config.get("email_from")
        password = self.config.get("email_password")
        recipient = self.config.get("email_to")
        if not all((sender, password, recipient)):
            return

        message = MIMEText(
            f"Critical HIGH risk at {alert['video_time_sec']:.3f} s in the recording.\n"
            f"Score {alert['risk_score']:.2f}/100 ({alert['basis']}).\n"
            f"Highest occupancy zone: {alert['zone'] or 'N/A'}\n"
            f"Contributions in points: {alert['contributions']}"
        )
        message["Subject"] = "[CrowdShield] Critical crowd risk"
        message["From"] = sender
        message["To"] = recipient
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as smtp:
                smtp.login(sender, password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError):
            logger.warning("Could not send a CrowdShield crowd alert email")

def draw_hud(frame, counts, fps, alert_active):
    items = [
        "CrowdShield",
        f"People in frame: {counts['people_count']}",
        f"Peak: {counts['peak_people_count']}  Avg: {counts['average_people_count']:.2f}",
        f"Unique track IDs: {counts['unique_people_tracked']}",
        f"Processing: {fps:.1f} FPS",
    ]
    if alert_active:
        items.append(f"{alert_active['level']} {alert_active['risk_score']:.1f}/100")

    hud = frame[:10 + 17 * len(items), :231]
    hud[:] = cv2.addWeighted(hud, 0.35, np.full_like(hud, 25), 0.65, 0)
    for index, text in enumerate(items):
        color = (0, 210, 255) if index == 0 else (230, 230, 230)
        cv2.putText(frame, text, (7, 17 + 17 * index), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)


def select_people(scores, ids, confidence, baseline=False):
    """Keep current detections only. Prefer the strongest match for repeated IDs."""
    seen = set()
    for index in np.argsort(-np.asarray(scores)):
        track_id = ids.get(index)
        cutoff = confidence
        if not baseline and track_id is not None and confidence <= 0.3:
            cutoff = min(confidence, max(0.15, confidence - 0.1))
        if scores[index] < cutoff:
            continue
        if track_id is not None and not baseline:
            if track_id in seen:
                continue
            seen.add(track_id)
        yield index, track_id


@lru_cache(maxsize=16)
def dense_tiles(height, width):
    """Fit overlapping crops to the frame without a near-duplicate final row or column."""
    from sahi.slicing import get_slice_bboxes

    overlap = .20

    def extent(length):
        return length if length <= 960 else ceil(length / (2 - overlap))

    return get_slice_bboxes(height, width, extent(height), extent(width),
                            overlap_height_ratio=overlap, overlap_width_ratio=overlap)


def merge_tiles(predictions, shape):
    """Project SAHI crops to source pixels before global person-only NMS."""
    import torch
    from torchvision.ops import nms
    from ultralytics.engine.results import Boxes

    height, width = shape
    candidates = []
    for (x, y, right, bottom), boxes in predictions:
        data = boxes.data.float().cpu()
        # Reject truncated fragments at internal seams, preserving true frame edges.
        keep = (((x == 0) | (data[:, 0] > 2)) & ((y == 0) | (data[:, 1] > 2))
                & ((right == width) | (data[:, 2] < right-x-2))
                & ((bottom == height) | (data[:, 3] < bottom-y-2)))
        data = data[keep]
        data[:, :4] += data.new_tensor([x, y, x, y])
        candidates.append(data)
    data = torch.cat(candidates)
    selected = nms(data[:, :4], data[:, 4], .50)
    return Boxes(data[selected].numpy(), shape)


class PersonDetector:
    def __init__(self, name, size, fps, baseline=False, device=None, mode="standard", model=None):
        import torch
        import ultralytics
        from ultralytics import YOLO
        from ultralytics.trackers.basetrack import BaseTrack
        from ultralytics.trackers.byte_tracker import BYTETracker
        from yaml import safe_load

        if name not in ("yolov8n.pt", "yolov8s.pt") or size not in (640, 960, 1280):
            raise ValueError("Unsupported YOLO model or image size")
        if mode not in ("standard", "dense"):
            raise ValueError("Unsupported detection mode")
        self.mode = mode
        self.previous_tiles = {}
        self.size = size
        self.iou = 0.45 if baseline else 0.60
        model_path = Path(__file__).with_name(name)
        self.model = model if model is not None else YOLO(str(model_path) if model_path.is_file() else name)
        self.device = "0" if torch.cuda.is_available() else "cpu"
        tracker_path = Path(ultralytics.__file__).parent / "cfg" / "trackers" / "bytetrack.yaml"
        with tracker_path.open(encoding="utf-8") as settings:
            tracker_args = SimpleNamespace(**safe_load(settings))

        # Score fusion prevents even perfect low-score matches passing stage two.
        if not baseline:
            tracker_args.fuse_score = False
        self.high = tracker_args.track_high_thresh
        with TRACKER_LOCK:
            # Ultralytics uses a shared ID counter and resets it at tracker creation.
            previous_track_count = BaseTrack._count
            self.tracker = BYTETracker(tracker_args, frame_rate=30 if baseline else max(1, round(fps)))
            BaseTrack._count = previous_track_count

        self.device = device or self.device
        self.low = tracker_args.track_low_thresh

    def detect(self, frame, confidence=0.20):
        shape = frame.shape[:2]
        options = dict(classes=[0], conf=min(confidence, self.low), iou=self.iou,
                       max_det=3000, verbose=False, device=self.device)
        if self.mode == "dense" and max(shape) > 1280:
            # Only the crops run through YOLO. One tracker update per source frame.
            predictions = []
            current = {}
            for x, y, right, bottom in dense_tiles(*shape):
                tile = (x, y, right, bottom)
                crop = frame[y:bottom, x:right]
                key = (tile, options["conf"])
                cached = self.previous_tiles.get(key)
                # Reuse only pixel-identical crops. Annotation mutates the source frame.
                if cached is None or not np.array_equal(crop, cached[0]):
                    prediction = self.model.predict(crop, imgsz=960, **options)[0]
                    cached = (crop.copy(), prediction.boxes.cpu())
                current[key] = cached
                predictions.append((tile, cached[1]))
            self.previous_tiles = current
            boxes = merge_tiles(predictions, shape)
        else:
            boxes = self.model.predict(frame, imgsz=self.size, **options)[0].boxes.cpu().numpy()
        return boxes, self.associate(boxes, frame)

    def associate(self, boxes, frame):
        with TRACKER_LOCK:
            tracks = self.tracker.update(boxes, frame)
        # Ultralytics 8.4.41 numbers each association pool separately.
        high = np.flatnonzero(boxes.conf >= self.high)
        low = np.flatnonzero((boxes.conf > self.low) & (boxes.conf < self.high))
        ids = {}
        for row in tracks:
            pool = high if row[5] >= self.high else low
            offset = int(row[-1])
            index = int(pool[offset])
            if index in ids or not np.isclose(boxes.conf[index], row[5]):
                raise RuntimeError("Invalid ByteTrack detection mapping")
            ids[index] = int(row[4])
        return ids


class FrameAnalysis:
    """Per-source tracker, motion history, occupancy and risk for a single video clock."""
    def __init__(self, detector, width, height, config, fps):
        self.detector = detector
        self.motion = MotionAnalytics(width, height, config.get("calibration"), fps)
        self.zones = [Zone(z, width, height) for z in config.get("zones", [])]
        self.risk_engine = RiskEngine()

    def run(self, frame, video_time, confidence):
        height, width = frame.shape[:2]
        boxes, ids = self.detector.detect(frame, confidence)
        frame_track_ids = []
        person_ids = []
        centers = []
        feet = []
        for index, track_id in select_people(boxes.conf, ids, confidence):
            box, score = boxes.xyxy[index], boxes.conf[index]
            feet.append((float(box[0] + box[2]) / 2, float(box[3])))
            person_ids.append(track_id)
            x1, y1, x2, y2 = map(int, box)
            x1, x2 = np.clip((x1, x2), 0, width - 1)
            y1, y2 = np.clip((y1, y2), 0, height - 1)
            centers.append(((x1 + x2) // 2, (y1 + y2) // 2))
            if track_id is not None:
                frame_track_ids.append(track_id)

            label = f"#{track_id} {score:.2f}" if track_id is not None else f"Person {score:.2f}"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, label, (x1, max(12, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)

        metrics = self.motion.update(video_time, feet, person_ids)
        zone_rows = [zone.measure(feet) for zone in self.zones]
        risk = self.risk_engine.update(video_time, metrics, zone_rows)
        return centers, frame_track_ids, metrics, zone_rows, risk


def process_video_job(job_id: str, video_path: str, job_dir: str, config: dict, jobs: JobStore):
    """Detect people across every decoded frame, track IDs, and publish the results."""
    cap = writer = samples = None
    try:
        confidence = float(config.get("confidence", 0.20))
        sustained_sec = float(config.get("sustained_sec", 3))
        cooldown_sec = float(config.get("cooldown_sec", 30))
        if not 0 < confidence <= 1 or not all(0 <= v < float("inf") for v in (sustained_sec, cooldown_sec)):
            raise ValueError("Invalid confidence, warning duration or cooldown.")

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError("Could not open the uploaded video.")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(source_fps) or source_fps <= 0:
            source_fps = 25.0
        total_frames = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        jobs.update(job_id, {"status": "processing", "total_frames": total_frames})
        if jobs.database:
            samples = jobs.database.start(job_id, width, height, source_fps)

        mode = config.get("detection_mode", "standard")
        detector = PersonDetector(config.get("model", "yolov8n.pt"), int(config.get("imgsz", 1280)),
                                  source_fps, mode=mode)
        destination = Path(job_dir)
        writer = cv2.VideoWriter(
            str(destination / "annotated.mp4"),
            cv2.VideoWriter_fourcc(*"mp4v"),
            source_fps,
            (width, height),
        )
        if not writer.isOpened():
            raise ValueError("Could not create the annotated video.")

        analytics = CrowdAnalytics((height, width))
        pipeline = FrameAnalysis(detector, width, height, config, source_fps)
        clock = VideoClock(source_fps)
        zones = pipeline.zones
        frame_times = deque(maxlen=30)
        preview_every = max(1, total_frames // 200) if total_frames else 10

        with (destination / "frame_stats.csv").open("w", newline="", encoding="utf-8") as frame_file, (
            destination / "alerts.csv"
        ).open("w", newline="", encoding="utf-8") as alert_file, (
            (destination / "zone_stats.csv").open("w", newline="", encoding="utf-8") if zones else nullcontext()
        ) as zone_file:
            if zones:
                zone_log = csv.writer(zone_file)
                zone_log.writerow(["frame", "video_time_sec", "zone", "capacity", "people_count", "occupancy_pct"])
            frame_log = csv.DictWriter(frame_file, (
                "frame", "video_time_sec", "people_count", "peak_people_count",
                "average_people_count", "unique_people_tracked", "fps", *FIELDS, *RISK_FIELDS,
            ))
            frame_log.writeheader()
            alert_log = csv.DictWriter(alert_file, CrowdAlerts.fields)
            alert_log.writeheader()
            alerts = CrowdAlerts(alert_log, sustained_sec, cooldown_sec, config)

            frame_number = 0
            while True:
                started = time.perf_counter()
                ok, frame = cap.read()
                if not ok:
                    break

                video_time = clock.read(cap.get(cv2.CAP_PROP_POS_MSEC))
                centers, frame_track_ids, metrics, zone_rows, risk = pipeline.run(frame, video_time, confidence)
                frame_number += 1
                counts = analytics.record_frame(len(centers), frame_track_ids, centers)
                publish = alerts.check(risk, zone_rows, video_time)
                frame_times.append(time.perf_counter() - started)
                fps = round(len(frame_times) / sum(frame_times), 1)

                frame_data = {**counts, "fps": fps}
                frame_log.writerow({"frame": frame_number, "video_time_sec": round(video_time, 3),
                                    **frame_data, **csv_metrics(metrics), **risk_csv(risk)})
                frame_data["risk"] = risk
                frame_data["analytics"] = metrics

                draw_hud(frame, counts, fps, alerts.active)
                if zones:
                    frame_data["zones"] = zone_rows
                    occupied = [(0, 231, 0, 112)]
                    for zone, row in zip(zones, zone_rows):
                        zone.draw(frame, row, occupied)
                        name = zone.name
                        if name.startswith(("=", "+", "-", "@")):
                            name = "'" + name
                        zone_log.writerow([frame_number, round(video_time, 3), name, zone.capacity,
                                           row["people_count"], row["occupancy_pct"]])
                writer.write(frame)
                if samples:
                    samples.record(frame_number, video_time, frame_data, alerts.history)
                if publish or frame_number == 1 or frame_number % preview_every == 0:
                    preview_width = min(width, 640)
                    preview = cv2.resize(frame, (preview_width, max(1, round(height * preview_width / width))))
                    encoded, jpeg = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    jobs.update(job_id, {
                        "progress": min(99, int(frame_number / total_frames * 100)) if total_frames else 0,
                        "processed_frames": frame_number,
                        "fps": fps,
                        "preview_frame": base64.b64encode(jpeg).decode("ascii") if encoded else None,
                        "frame_data": frame_data,
                        **alerts.snapshot(),
                    })

        if not frame_number:
            raise ValueError("The uploaded video had no decodable frames.")
        if samples:
            samples.record(frame_number, video_time, frame_data, alerts.history, final=True)

        writer.release()
        writer = None
        analytics.save_heatmap(destination / "heatmap.png")

        jobs.update(job_id, {
            "status": "done",
            "progress": 100,
            "total_frames": frame_number,
            "processed_frames": frame_number,
            "fps": fps,
            "preview_frame": None,
            "frame_data": frame_data,
            "stats": {
                **counts,
                "detection_mode": mode,
                "total_alerts": len(alerts.history),
                "duration_sec": round(video_time + 1 / source_fps, 2),
                "resolution": f"{width}x{height}",
                "source_fps": round(source_fps, 2),
                "total_frames": frame_number,
            },
            **alerts.snapshot(),
        })
    except Exception as error:
        logger.exception("Video analysis failed for job %s", job_id)
        if samples:
            try:
                samples.flush()
            except Exception:
                logger.exception("Could not persist partial samples for %s", job_id)
        jobs.update(job_id, {"status": "error", "error": str(error)})
    finally:
        if cap is not None:
            cap.release()
        if writer is not None:
            writer.release()
