import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from processor import JobStore, process_video_job
from zones import Zone, validate_zones


LOWER = dict(name="Lower", capacity=1, points=[[0,.5], [1,.5], [1,1], [0,1]])


class ZoneTests(unittest.TestCase):
    def test_validation(self):
        validate_zones([])
        for changes in (dict(capacity=0), dict(capacity=1.5), dict(name=" "),
                        dict(points=[[0,0],[1,0],[2,1]]), dict(points=[[0,0],[.5,.5],[1,1]])):
            with self.assertRaises(ValueError):
                validate_zones([{**LOWER, **changes}])
        with self.assertRaises(ValueError):
            validate_zones([LOWER, LOWER])

    def test_boundary_and_over_capacity(self):
        zone = Zone(LOWER, 320, 240)
        self.assertEqual(zone.measure([(0,120), (100,119), (320,240)])["occupancy_pct"], 200)
        self.assertEqual(zone.measure([])["people_count"], 0)

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "sample.avi"
            writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 25, (320,240))
            for _ in range(2):
                writer.write(np.zeros((240,320,3), np.uint8))
            writer.release()
            boxes = SimpleNamespace(xyxy=np.array([[10,10,70,140],[10,10,70,144],[190,10,230,100]],np.float32),
                                    conf=np.array([.9,.8,.7]))
            both = [LOWER, dict(name="Left", capacity=4, points=[[0,0],[.5,0],[.5,1],[0,1]])]
            for zones in (both, []):
                folder = root / str(len(zones))
                folder.mkdir()
                store = JobStore()
                store.create("test", {})
                with patch("processor.PersonDetector") as detector:
                    detector.return_value.detect.return_value = boxes, {0:7,1:7,2:9}
                    process_video_job("test", str(source), str(folder), {"zones":zones}, store)
                    self.assertEqual(detector.return_value.detect.call_count, 2)
                job = store.get("test")
                self.assertEqual(job["status"], "done", job.get("error"))
                self.assertEqual(job["frame_data"]["people_count"], 2)
                with (folder / "frame_stats.csv").open() as f:
                    frames = list(csv.DictReader(f))
                self.assertEqual(len(frames), 2)
                self.assertEqual(frames[-1]["density_unit"], "people/MP")
                self.assertEqual(frames[-1]["mean_speed"], "")
                self.assertEqual(job["frame_data"]["analytics"]["speed_samples"], 0)
                path = folder / "zone_stats.csv"
                if zones:
                    self.assertEqual([z["occupancy_pct"] for z in job["frame_data"]["zones"]], [100,25])
                    with path.open() as f:
                        rows = list(csv.DictReader(f))
                    self.assertEqual([r["people_count"] for r in rows], ["1"]*4)
                    self.assertEqual(rows[-1]["zone"], "Left")
                else:
                    self.assertFalse(path.exists())
                    self.assertNotIn("zones", job["frame_data"])
