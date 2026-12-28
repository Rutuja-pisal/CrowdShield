"""Local camera monitoring. Never persist frames, credentials or stream addresses."""
import base64
import logging
import os
import sqlite3
import threading
import time
import uuid
from urllib.parse import urlsplit

import cv2
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from processor import CrowdAlerts, FrameAnalysis, PersonDetector
from zones import validate_zones

logger = logging.getLogger(__name__)
MAX_FPS = 4
STALE_SECONDS = 4


def open_capture(source):
    if isinstance(source, int):
        return cv2.VideoCapture(source)
    return cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 4000,
    ])


def stream_address(kind, value):
    try:
        if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() for c in value):
            raise ValueError()
        url = urlsplit(value)
        schemes = ("rtsp", "rtsps") if kind == "rtsp" else ("http", "https")
        if url.scheme not in schemes or not url.hostname or url.port == 0 or url.fragment:
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Provide a valid camera stream URL for this input type.") from None
    return value


def validate_settings(body):
    name = body.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 60 or not name.isprintable() or "://" in name or "@" in name:
        raise HTTPException(400, "Enter a camera name without a stream address.")
    zones = body.get("zones", [])
    try:
        validate_zones(zones)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return name.strip(), zones


class Camera:
    def __init__(self, info, source=None):
        self.info = info
        self.source = info["device"] if info["kind"] == "webcam" else source
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.stop.set()
        self.reader = None
        self.status = "offline"
        self.message = ""
        self.generation = 0
        self.reset()

    def reset(self):
        self.generation += 1
        self.pending = self.latest = self.analysis = None
        self.last_taken = self.last_saved = self.last_read = 0

    def snapshot(self):
        with self.lock:
            data = self.latest
            status, message = self.status, self.message
            if data and time.monotonic() - data["tick"] > STALE_SECONDS:
                status, message, data = "reconnecting", "Waiting for fresh measurements.", None
            return {**self.info, "status": status, "message": message,
                    "configured": self.source is not None, "connected": not self.stop.is_set(),
                    "reading": data["reading"] if data else None}

    def connect(self):
        with self.lock:
            if not self.stop.is_set():
                return
            if self.reader and self.reader.is_alive():
                raise HTTPException(409, "Camera is still closing. Try again shortly.")
            self.reset()
            self.status, self.message = "connecting", ""
            self.stop.clear()
            self.reader = threading.Thread(target=self.capture, daemon=True)
            self.reader.start()

    def disconnect(self):
        with self.lock:
            self.stop.set()
            self.reset()
            self.status, self.message = "offline", ""

    def capture(self):
        delay = 1
        while not self.stop.is_set():
            cap = None
            try:
                cap = open_capture(self.source)
                while not self.stop.is_set() and cap.isOpened():
                    ok, frame = cap.read()
                    if not ok or frame is None or not frame.size:
                        break
                    now = time.monotonic()
                    with self.lock:
                        if self.stop.is_set():
                            break
                        if self.last_read and now - self.last_read > STALE_SECONDS:
                            self.reset()
                        self.last_read = now
                        # Keep draining the decoder, but never queue a backlog.
                        if now - self.last_taken >= 1 / MAX_FPS:
                            self.pending = (now, time.time(), frame)
                    delay = 1
            except Exception:
                # Capture errors may contain credentials. Do not relay them.
                pass
            finally:
                if cap is not None:
                    cap.release()
            with self.lock:
                if self.stop.is_set():
                    return
                self.reset()
                self.status = "reconnecting"
                self.message = f"Camera unavailable. Retrying in {delay} s."
            self.stop.wait(delay)
            delay = min(30, delay * 2)


class LiveAnalysis:
    def __init__(self, model, frame, zones, tick):
        self.shape = frame.shape[:2]
        height, width = self.shape
        detector = PersonDetector("yolov8n.pt", 640, MAX_FPS, model=model)
        self.pipeline = FrameAnalysis(detector, width, height, {"zones": zones}, MAX_FPS)
        # Scheduling across cameras may make the actual interval longer than 250 ms.
        self.pipeline.motion.max_gap = 1.5
        self.alerts = CrowdAlerts(None, 3, 30, {})
        self.start = self.previous = tick

    def measure(self, frame, tick, captured_at):
        elapsed = tick - self.start
        self.previous = tick
        centers, _, metrics, zones, risk = self.pipeline.run(frame, elapsed, .20)
        self.alerts.check(risk, zones, elapsed)
        event = self.alerts.history.pop() if self.alerts.history else None
        if event:
            event["captured_at"] = captured_at
        occupied = []
        for zone, row in zip(self.pipeline.zones, zones):
            zone.draw(frame, row, occupied)
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 74])
        if not ok:
            raise ValueError("Preview unavailable")
        data = dict(people_count=len(centers), analytics=metrics, zones=zones, risk=risk,
                    active_alert=self.alerts.active, captured_at=captured_at,
                    preview=base64.b64encode(jpeg).decode("ascii"))
        return data, event


class Monitor:
    """Single inference worker shares model weights, never tracker or motion state."""
    def __init__(self, database):
        self.db = database
        self.cameras = {row["id"]: Camera(row) for row in database.cameras()}
        self.lock = threading.RLock()
        self.worker = self.model = None
        self.closing = threading.Event()

    def get(self, key):
        if key not in self.cameras:
            raise HTTPException(404, "Unknown camera.")
        return self.cameras[key]

    def add(self, body):
        name, zones = validate_settings(body)
        kind = body.get("kind")
        device = body.get("device", 0) if kind == "webcam" else None
        if kind not in ("webcam", "ip", "rtsp") or (kind == "webcam" and
                (type(device) is not int or not 0 <= device <= 32)):
            raise HTTPException(400, "Invalid camera type or webcam index.")
        source = device if kind == "webcam" else stream_address(kind, body.get("url"))
        info = dict(id=uuid.uuid4().hex, name=name, kind=kind, device=device, zones=zones)
        with self.lock:
            if any(c.source == source for c in self.cameras.values()):
                raise HTTPException(409, "That source is already registered.")
            try:
                self.db.save_camera(info)
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Choose a unique camera name.") from None
            self.cameras[info["id"]] = Camera(info, source)
            return info

    def connect(self, key, address=None):
        with self.lock:
            camera = self.get(key)
            if camera.info["kind"] != "webcam" and camera.stop.is_set():
                source = stream_address(camera.info["kind"], address or camera.source)
                if any(c is not camera and c.source == source for c in self.cameras.values()):
                    raise HTTPException(409, "That stream is already registered.")
                camera.source = source
            camera.connect()
            if not self.worker or not self.worker.is_alive():
                self.closing.clear()
                self.worker = threading.Thread(target=self.run, daemon=True)
                self.worker.start()

    def step(self, camera):
        with camera.lock:
            if not camera.pending or camera.stop.is_set():
                return False
            tick, captured, frame = camera.pending
            camera.pending = None
            camera.last_taken = tick
            generation, analysis = camera.generation, camera.analysis
        try:
            h, w = frame.shape[:2]
            if max(w, h) > 960:
                ratio = 960 / max(w, h)
                frame = cv2.resize(frame, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
            if analysis is None or analysis.shape != frame.shape[:2] or tick - analysis.previous > 1.5:
                analysis = LiveAnalysis(self.model, frame, camera.info["zones"], tick)
                self.model = analysis.pipeline.detector.model
            data, event = analysis.measure(frame, tick, captured)
            with camera.lock:
                if camera.generation != generation or time.monotonic() - tick > STALE_SECONDS:
                    return True
                camera.analysis = analysis
                if tick - camera.last_saved >= 1 or event:
                    self.db.save_live(camera.info["id"], captured, data, event)
                    camera.last_saved = tick
                camera.latest = dict(tick=tick, reading=data)
                camera.status, camera.message = "online", ""
        except Exception as exc:
            logger.error("Camera %s analysis failed (%s)", camera.info["id"], type(exc).__name__)
            with camera.lock:
                if camera.generation == generation:
                    camera.stop.set()
                    camera.reset()
                    camera.status, camera.message = "offline", "Processing or storage failed. Check the service and reconnect."
        return True

    def run(self):
        while not self.closing.is_set():
            with self.lock:
                cameras = list(self.cameras.values())
                if all(c.stop.is_set() for c in cameras):
                    self.worker = self.model = None
                    return
            worked = False
            for camera in cameras:
                worked |= self.step(camera)
            if not worked:
                self.closing.wait(.03)

    def close(self):
        self.closing.set()
        for camera in self.cameras.values():
            camera.disconnect()
        for thread in [self.worker, *(c.reader for c in self.cameras.values())]:
            if thread:
                thread.join(timeout=6)
        self.model = None


def local_access(request: Request, response: Response):
    # Do not expose local devices to arbitrary sites via the recording API's wildcard CORS.
    origins = {"http://localhost:3000", "http://127.0.0.1:3000"}
    if os.getenv("CROWDSHIELD_LIVE_ORIGIN"):
        origins.add(os.environ["CROWDSHIELD_LIVE_ORIGIN"])
    origin = request.headers.get("origin")
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or request.url.hostname not in ("localhost", "127.0.0.1", "::1")
            or (origin and origin not in origins) or request.headers.get("X-CrowdShield") != "live"):
        raise HTTPException(403, "Live monitoring requires a local CrowdShield dashboard.")
    response.headers["Cache-Control"] = "no-store"


def camera_router(monitor):
    router = APIRouter(prefix="/api/cameras", dependencies=[Depends(local_access)])

    @router.get("")
    def cameras():
        with monitor.lock:
            return [camera.snapshot() for camera in monitor.cameras.values()]

    @router.post("", status_code=201)
    def add(body: dict):
        return monitor.add(body)

    @router.post("/{key}/connect")
    def connect(key: str, body: dict):
        monitor.connect(key, body.get("url"))
        return {"ok": True}

    @router.post("/{key}/disconnect")
    def disconnect(key: str):
        with monitor.lock:
            monitor.get(key).disconnect()
        return {"ok": True}

    @router.put("/{key}")
    def configure(key: str, body: dict):
        name, zones = validate_settings(body)
        with monitor.lock:
            camera = monitor.get(key)
            with camera.lock:
                info = dict(camera.info, name=name, zones=zones)
                try:
                    monitor.db.save_camera(info)
                except sqlite3.IntegrityError:
                    raise HTTPException(409, "Choose a unique camera name.") from None
                if zones != camera.info["zones"]:
                    camera.reset()
                    if not camera.stop.is_set():
                        camera.status = "connecting"
                camera.info = info
                return info

    @router.get("/{key}/history")
    def history(key: str, limit: int = Query(30, ge=1, le=300)):
        monitor.get(key)
        return monitor.db.live_history(key, limit)

    return router
