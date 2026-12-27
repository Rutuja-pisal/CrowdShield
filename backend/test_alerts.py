import csv
import io
import unittest
from unittest.mock import patch

from processor import CrowdAlerts
from risk_engine import classify


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.csv = io.StringIO()
        writer = csv.DictWriter(self.csv, CrowdAlerts.fields)
        writer.writeheader()
        self.engine = CrowdAlerts(writer, 3, 30, {})

    def feed(self, t, score):
        risk = dict(score=score, classification=classify(score), basis="pixel estimate",
                    contributions=dict(density=25, occupancy=15, growth=10, speed=0,
                                       direction=10, congestion=10))
        return self.engine.check(risk, [dict(name="Gate", occupancy_pct=90),
                                        dict(name="Exit", occupancy_pct=80)], t)

    def test_duration_and_escalation(self):
        self.feed(0, 29.99)
        self.feed(1, 30)
        self.feed(3.99, 69.99)
        self.assertFalse(self.engine.history)
        self.assertTrue(self.feed(4, 69.99))
        snapshot = self.engine.snapshot()
        self.assertEqual(snapshot["active_alert"]["level"], "WARNING")
        self.assertTrue(self.feed(4.1, 70))
        self.assertEqual(len(snapshot["alerts"]), 1)
        self.assertFalse(self.feed(40, 100))
        rows = list(csv.DictReader(io.StringIO(self.csv.getvalue())))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["severity"], "HIGH")
        self.assertEqual(rows[1]["zone"], "Gate")
        self.assertIn("density 25.00", rows[1]["contributions"])
        self.assertEqual(rows[1]["video_time_sec"], "4.1")
        self.feed(41, 0)
        self.assertIsNone(self.engine.active)

    def test_cooldown_and_recovery(self):
        self.feed(0, 40)
        self.feed(3, 40)
        self.feed(4, 0)
        self.feed(5, 40)
        self.feed(32.9, 40)
        self.assertIsNone(self.engine.active)
        self.assertTrue(self.feed(33, 40))
        self.assertEqual(len(self.engine.history), 2)

    def test_unavailable_breaks_duration_and_does_not_retrigger_high(self):
        self.feed(0, 50)
        self.feed(2, None)
        self.assertEqual(self.engine.severity, "UNAVAILABLE")
        self.feed(4, 50)
        self.assertFalse(self.engine.history)
        self.feed(5, 80)
        self.feed(6, None)
        self.assertIsNone(self.engine.active)
        self.feed(7, 80)
        self.assertEqual(len(self.engine.history), 1)
        self.assertEqual(self.engine.unavailable_frames, 2)

    @patch("processor.threading.Thread")
    def test_email_only_for_opted_in_critical(self, thread):
        self.feed(0, 100)
        thread.assert_not_called()
        self.engine.config["email_enabled"] = True
        self.feed(1, 40)
        self.feed(31, 40)
        thread.assert_not_called()
        self.feed(32, 70)
        self.feed(33, 99)
        thread.return_value.start.assert_called_once()
        self.assertEqual(thread.call_args.kwargs["args"][0]["level"], "CRITICAL")
