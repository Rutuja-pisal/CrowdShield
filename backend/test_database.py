import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

import main
from database import Database
from processor import JobStore, process_video_job


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "history.sqlite3"
        self.db = Database(self.path)
        self.job = dict(filename="O'Brien.mp4", job_dir=str(self.root), created_at=123, status="queued")
        self.zone = dict(name="Gate 'A'", capacity=4, points=[[0,0],[1,0],[1,1],[0,1]])
        self.cfg = dict(zones=[self.zone], sustained_sec=0, email_password="private-mail-secret",
                        camera_url="rtsp://u:private-camera-secret@host", camera_password="private-camera-secret",
                        calibration=dict(width_m=3, depth_m=2))
        self.db.create("abc", self.job, self.cfg)

    def test_transaction_and_secrets(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.create("rollback", self.job, {"zones":[self.zone,self.zone]})
        self.assertIsNone(self.db.get("rollback"))
        with self.db.connect() as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(len(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()), 6)
            self.assertNotIn("secret", "".join(db.iterdump()))
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")

    def test_api_restart_and_sampling(self):
        video = self.root / "sample.avi"
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 4, (320,240))
        for _ in range(24):
            writer.write(np.zeros((240,320,3), np.uint8))
        writer.release()
        store = JobStore(self.db)
        store.create("abc", self.job)
        boxes = SimpleNamespace(xyxy=np.array([[x,10,x+15,130] for x in (10,55,100,145)]),
                                conf=np.full(4,.9))
        with patch("processor.PersonDetector") as model:
            model.return_value.detect.return_value = boxes, {i:i for i in range(4)}
            process_video_job("abc",str(video),str(self.root),self.cfg,store)
            self.assertEqual(model.return_value.detect.call_count, 24)
        self.assertEqual(store.get("abc")["status"],"done",store.get("abc").get("error"))
        fresh = Database(self.path)
        with patch.object(main,"database",fresh), patch.object(main,"jobs",JobStore(fresh)), TestClient(main.app) as api:
            rows = api.get("/api/analyses").json()
            self.assertEqual(rows[0]["filename"],"O'Brien.mp4")
            self.assertEqual(api.get("/api/analyses?offset=1").json(), [])
            self.assertEqual(api.get("/api/analyses?limit=0").status_code,422)
            self.assertEqual(api.get("/api/analyses/unknown/alerts").status_code,404)
            self.assertEqual(api.get("/api/analyses/abc%27%20OR%201=1/analytics").status_code,404)
            result = api.get("/api/status/abc").json()
            self.assertEqual(result["stats"]["total_frames"],24)
            data = api.get("/api/analyses/abc/analytics").json()
            self.assertEqual(data["camera"]["width_m"],3)
            self.assertEqual(data["zones"], [self.zone])
            samples = data["samples"]
            self.assertEqual([s["frame"] for s in samples], [1,5,9,13,17,21,24])
            self.assertEqual(samples[0]["risk"]["classification"],"UNAVAILABLE")
            self.assertIsNone(samples[0]["risk"]["score"])
            self.assertEqual(samples[-1]["risk"],result["frame_data"]["risk"])
            self.assertEqual(samples[-1]["zones"][0]["occupancy_pct"],100)
            self.assertEqual(samples[-1]["analytics"]["mean_speed"],0)
            alerts = api.get("/api/analyses/abc/alerts").json()
            self.assertEqual(len(alerts),1)
            self.assertEqual(alerts,result["alerts"])
            self.assertEqual(api.get("/api/download/abc/csv").status_code,200)
            self.assertEqual(api.get("/api/download/abc/zip").status_code,200)
            self.assertNotIn("secret",json.dumps([result,data,alerts]))
        with fresh.connect() as db:
            self.assertNotIn("secret","".join(db.iterdump()))
