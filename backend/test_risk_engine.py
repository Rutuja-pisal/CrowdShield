import math
import unittest

from risk_engine import RiskEngine, classify, normalize, risk_csv

BASE = dict(density=.5, density_unit="people/m²", growth_per_sec=0, speed_samples=4,
            slow_ids=[], fast_ids=[], opposing_ids=[], congested=False)
HIGH = dict(BASE, density=4, growth_per_sec=2, slow_ids=[1], fast_ids=[2],
            opposing_ids=[3, 4], congested=True)
FULL = [{"occupancy_pct": 100}]
EMPTY = [{"occupancy_pct": 0}]


class RiskTests(unittest.TestCase):
    def test_boundaries(self):
        for score, expected in [(0,"LOW"),(29.999,"LOW"),(30,"MEDIUM"),(69.999,"MEDIUM"),
                                (70,"HIGH"),(100,"HIGH"),(None,"UNAVAILABLE"),(math.nan,"UNAVAILABLE")]:
            self.assertEqual(classify(score), expected)
        engine = RiskEngine(smoothing_seconds=0)
        self.assertEqual(engine.update(0, dict(BASE, growth_per_sec=2), FULL)["score"], 30)
        self.assertEqual(engine.update(1, dict(HIGH, growth_per_sec=0), EMPTY)["score"], 70)

    def test_weights_and_saturation(self):
        engine = RiskEngine(smoothing_seconds=0)
        self.assertEqual(engine.update(0, BASE, EMPTY)["score"], 0)
        result = engine.update(1, HIGH, EMPTY + FULL)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["contributions"], dict(density=25, occupancy=15, growth=15,
                                                        speed=10, direction=15, congestion=20))
        mixed = dict(BASE, density=2.25, slow_ids=[1], growth_per_sec=-2)
        self.assertEqual(engine.update(2, mixed, [{"occupancy_pct":75}])["score"], 25)
        self.assertEqual(normalize(120, (50,100)), 1)

    def test_partial_or_missing(self):
        for key in BASE:
            result = RiskEngine().update(1, {**BASE, key:None}, FULL)
            self.assertIsNone(result["score"], key)
            self.assertEqual(result["classification"], "UNAVAILABLE")
        for change in (dict(speed_samples=0), dict(density=math.nan), dict(growth_per_sec=math.inf)):
            self.assertIsNone(RiskEngine().update(1, dict(BASE, **change), FULL)["score"])
        row = risk_csv(RiskEngine().update(1, BASE))
        self.assertIsNone(row["risk_score"])
        self.assertEqual(row["risk_class"], "UNAVAILABLE")
        self.assertIsNone(row["risk_occupancy_points"])

    def test_time_smoothing_and_reset(self):
        engine = RiskEngine(smoothing_seconds=1)
        engine.update(0, BASE, EMPTY)
        engine.update(.25, HIGH, FULL)
        result = engine.update(1, HIGH, FULL)
        self.assertAlmostEqual(result["score"], 100*(1-math.exp(-1)))
        self.assertAlmostEqual(sum(result["contributions"].values()), result["score"])
        self.assertEqual(result["classification"], "MEDIUM")
        self.assertIsNone(engine.update(2, BASE)["score"])
        self.assertEqual(engine.update(3, HIGH, FULL)["score"], 100)

    def test_configuration(self):
        engine = RiskEngine(thresholds={"pixel_density": (0, 200)}, boundaries=(10,80))
        result = engine.update(0, dict(BASE, density=100, density_unit="people/MP"), EMPTY)
        self.assertEqual(result["score"], 12.5)
        self.assertEqual(result["classification"], "MEDIUM")
        with self.assertRaises(ValueError):
            RiskEngine(weights={"density": 1})
        with self.assertRaises(ValueError):
            RiskEngine(thresholds={"speed": (.2,.2)})

    def test_frame_export_and_single_pass(self):
        import csv
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        import cv2
        import numpy as np
        from processor import JobStore, process_video_job

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "risk.avi"
            writer = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"MJPG"), 2, (320, 240))
            for _ in range(12):
                writer.write(np.zeros((240, 320, 3), np.uint8))
            writer.release()
            boxes = SimpleNamespace(xyxy=np.array([[x,10,x+15,130] for x in (10,55,100,145)]),
                                    conf=np.full(4, .9))
            jobs = JobStore()
            jobs.create("risk", {})
            zone = dict(name="All", capacity=4, points=[[0,0],[1,0],[1,1],[0,1]])
            with patch("processor.PersonDetector") as detector, patch.object(jobs, "update", wraps=jobs.update) as updates:
                detector.return_value.detect.return_value = boxes, {i:i for i in range(4)}
                process_video_job("risk", str(src), tmp, {"zones":[zone], "sustained_sec":0}, jobs)
                self.assertEqual(detector.return_value.detect.call_count, 12)
                live = [call.args[1] for call in updates.call_args_list if call.args[1].get("active_alert")
                        and call.args[1].get("status") != "done"]
                self.assertEqual(live[0]["active_alert"]["level"], "WARNING")
                self.assertEqual(live[0]["unavailable_frames"], 10)
            with (Path(tmp) / "alerts.csv").open() as stream:
                events = list(csv.DictReader(stream))
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["zone"], "All")
            self.assertEqual(float(events[0]["video_time_sec"]), 5)
            job = jobs.get("risk")
            self.assertEqual(job["status"], "done", job.get("error"))
            with (Path(tmp) / "frame_stats.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 12)
            self.assertTrue(all(r["risk_class"] == "UNAVAILABLE" and not r["risk_score"] for r in rows[:10]))
            self.assertEqual(rows[-1]["risk_class"], "MEDIUM")
            self.assertEqual(float(rows[-1]["risk_score"]), job["frame_data"]["risk"]["score"])
            self.assertEqual(float(rows[-1]["risk_occupancy_points"]), 15)
