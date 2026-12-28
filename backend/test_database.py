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
            self.assertEqual(len(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()), 8)
            self.assertNotIn("secret", "".join(db.iterdump()))
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")

    def test_dashboard_filters_before_pagination(self):
        for key, date, risk in (("a", 100, "LOW"), ("b", 101, "HIGH"), ("c", 102, "LOW"), ("d", 103, None)):
            self.db.create(key, dict(self.job, created_at=date), {})
            frame = {"risk": {"classification": risk}} if risk else {}
            self.db.finish(key, dict(status="done", frame_data=frame))
        with patch.object(main, "database", self.db), TestClient(main.app) as api:
            rows = api.get("/api/analyses?start=100&end=102&risk=LOW&limit=1").json()
            self.assertEqual([(r["job_id"], r["risk_level"]) for r in rows], [("a", "LOW")])
            self.assertEqual(api.get("/api/analyses?risk=LOW&offset=1").json()[0]["job_id"], "a")
            self.assertEqual(api.get("/api/analyses?risk=UNAVAILABLE").json()[0]["job_id"], "d")
            self.assertEqual(api.get("/api/analyses?risk=HIGH&start=102").json(), [])
            self.assertEqual(api.get("/api/analyses?risk=invalid").status_code, 422)
            self.assertEqual(api.get("/api/analyses?start=200&end=100").status_code, 422)
            self.assertNotIn("zip_url", api.get("/api/status/a").json())
            self.assertEqual(api.get("/api/preview/a").status_code, 404)

    def test_dense_pipeline(self):
        import torch
        from ultralytics.engine.results import Boxes

        with TestClient(main.app) as api:
            response = api.post("/api/analyze", files={"video": ("clip.mp4", b"x", "video/mp4")},
                                data={"config": json.dumps({"detection_mode": "unknown"})})
            self.assertEqual(response.status_code, 400)

        video = self.root / "dense.avi"
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 2, (1440, 720))
        for _ in range(14):
            writer.write(np.zeros((720, 1440, 3), np.uint8))
        writer.release()
        store = JobStore(self.db)
        store.create("abc", self.job)
        # Both overlapping crops see the same four people. Use real NMS and ByteTrack.
        def crop(offset):
            rows = [[x-offset, 100, x-offset+15, 230, .9, 0] for x in (655, 690, 725, 760)]
            return [SimpleNamespace(boxes=Boxes(torch.tensor(rows), (720, 800)))]

        with patch("ultralytics.YOLO") as model:
            model.return_value.predict.side_effect = [crop(0), crop(640)]
            process_video_job("abc", str(video), str(self.root), dict(self.cfg, detection_mode="dense"), store)
            self.assertEqual(model.return_value.predict.call_count, 2)
        saved = self.db.get("abc")
        self.assertEqual(saved["stats"]["detection_mode"], "dense")
        self.assertEqual(saved["stats"]["unique_people_tracked"], 4)
        samples = self.db.history("abc", 100, 0)["samples"]
        self.assertTrue(all(s["people_count"] == 4 and s["zones"][0]["occupancy_pct"] == 100 for s in samples))
        self.assertEqual(len(samples[-1]["risk"]["contributions"]), 6)
        self.assertIsNotNone(samples[-1]["risk"]["score"])
        self.assertTrue(saved["alerts"])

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
            self.assertEqual(api.get("/api/analyses/abc/analytics?offset=2&limit=2").json()["samples"], samples[2:4])
            self.assertEqual(api.get("/api/analyses").json()[0]["risk_level"], samples[-1]["risk"]["classification"])
            self.assertIn("zip_url", result)
            for url in (result["annotated_video_url"] + "?attachment=true", result["frame_stats_url"],
                        result["alerts_url"], result["zone_stats_url"]):
                response = api.get(url)
                self.assertTrue(response.content)
                self.assertIn("attachment", response.headers["content-disposition"])
            self.assertEqual(api.get(result["heatmap_url"]).headers["content-type"], "image/png")
            preview = api.get("/api/preview/abc")
            self.assertEqual(preview.headers["content-type"], "video/webm")
            self.assertEqual(preview.content, api.get("/api/preview/abc").content)
            cap = cv2.VideoCapture(str(self.root / "preview.webm"))
            try:
                self.assertTrue(cap.read()[0])
            finally:
                cap.release()
            self.assertEqual(api.get("/api/download/abc/zip").status_code,200)
            self.assertNotIn("secret",json.dumps([result,data,alerts]))
        with fresh.connect() as db:
            self.assertNotIn("secret","".join(db.iterdump()))
