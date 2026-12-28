"""Camera lifecycle tests. No network calls, generated video or physical devices."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from database import Database
from live import LiveAnalysis, Monitor, camera_router


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "test.sqlite3")
        self.monitor = Monitor(self.db)
        self.addCleanup(self.monitor.close)
        app = FastAPI()

        @app.middleware("http")
        async def local_client(request, call_next):
            request.scope["client"] = ("127.0.0.1", 5555)
            return await call_next(request)

        app.include_router(camera_router(self.monitor))
        self.api = TestClient(app, base_url="http://localhost:8000",
                              headers={"X-CrowdShield": "live", "Origin": "http://localhost:3000"})
        self.addCleanup(self.api.close)

    def test_shared_weights_independent_pipelines(self):
        # Only inspect state ownership. No frames are passed to the detector.
        from types import SimpleNamespace
        dimensions = SimpleNamespace(shape=(480, 640, 3))
        first = LiveAnalysis(None, dimensions, [], 0)
        second = LiveAnalysis(first.pipeline.detector.model, dimensions, [], 0)
        self.assertIs(first.pipeline.detector.model, second.pipeline.detector.model)
        self.assertIsNot(first.pipeline.detector.tracker, second.pipeline.detector.tracker)
        self.assertIsNot(first.pipeline.motion, second.pipeline.motion)
        self.assertIsNot(first.pipeline.risk_engine, second.pipeline.risk_engine)
        self.assertIsNot(first.alerts, second.alerts)

    def test_local_only(self):
        self.assertEqual(self.api.get("/api/cameras", headers={"origin": "https://other.example"}).status_code, 403)
        self.assertEqual(self.api.get("/api/cameras", headers={"x-crowdshield": ""}).status_code, 403)
        self.assertEqual(self.api.get("/api/cameras", headers={"host": "other.example"}).status_code, 403)
        self.assertEqual(self.api.get("/api/cameras").json(), [])

    def test_settings_and_source_privacy(self):
        first = self.api.post("/api/cameras", json=dict(name="Laptop", kind="webcam", device=0)).json()
        self.assertEqual(self.api.post("/api/cameras", json=dict(name="Other", kind="webcam")).status_code, 409)
        self.assertEqual(self.api.post("/api/cameras", json=dict(name="Bad", kind="ip", url="file:///a")).status_code, 400)
        second = self.api.post("/api/cameras", json=dict(name="Gate", kind="rtsp",
                               url="rtsp://user:private-password@camera.invalid/live")).json()
        self.assertNotEqual(first["id"], second["id"])
        zone = dict(name="Door", capacity=20, points=[[0,0],[1,0],[1,1]])
        path = "/api/cameras/" + first["id"]
        self.assertEqual(self.api.put(path, json=dict(name="Doorway", zones=[zone])).status_code, 200)
        self.assertEqual(self.api.put(path, json=dict(name="Doorway", zones=[zone, zone])).status_code, 400)
        self.assertEqual(self.api.get(path + "/history").json(), {"samples": [], "alerts": []})
        self.assertEqual(self.db.analyses(10, 0), [])
        self.assertNotIn("private-password", self.api.get("/api/cameras").text)
        restored = Monitor(self.db)
        self.assertEqual(restored.get(first["id"]).info["zones"], [zone])
        self.assertEqual(restored.get(second["id"]).info["zones"], [])
        self.assertFalse(restored.get(second["id"]).snapshot()["configured"])
        with self.db.connect() as db:
            self.assertNotIn("private-password", "".join(db.iterdump()))

    def test_webcam_open_failure_retries_and_stops(self):
        key = self.monitor.add(dict(name="Laptop", kind="webcam"))["id"]
        other = self.monitor.add(dict(name="Other", kind="webcam", device=1))["id"]
        path = "/api/cameras/" + key
        with patch("live.open_capture", side_effect=OSError("private-error")) as capture:
            self.assertEqual(self.api.post(path + "/connect", json={}).status_code, 200)
            deadline = time.monotonic() + 4
            while capture.call_count < 2 and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertGreaterEqual(capture.call_count, 2)
            state = self.monitor.get(key).snapshot()
            self.assertEqual(state["status"], "reconnecting")
            self.assertNotIn("private-error", json.dumps(state))
            self.assertIsNone(state["reading"])
            self.assertEqual(self.monitor.get(other).snapshot()["status"], "offline")
            self.assertEqual(self.api.post(path + "/disconnect").status_code, 200)
            self.monitor.get(key).reader.join(1)
            self.assertFalse(self.monitor.get(key).reader.is_alive())
            self.assertEqual(self.monitor.get(key).snapshot()["status"], "offline")
            self.assertEqual(self.db.live_history(key, 5), {"samples": [], "alerts": []})
