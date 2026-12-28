"""Opt-in hardware smoke check. Only use with a local webcam you intend to activate."""
import tempfile
import time
from pathlib import Path

from database import Database
from live import Monitor


def check():
    with tempfile.TemporaryDirectory() as root:
        database = Database(Path(root) / "webcam.sqlite3")
        monitor = Monitor(database)
        camera = monitor.add(dict(name="Webcam check", kind="webcam", device=0))
        key = camera["id"]
        try:
            monitor.connect(key)
            deadline = time.monotonic() + 90
            observed = set()
            while time.monotonic() < deadline:
                state = monitor.get(key).snapshot()
                reading = state["reading"]
                if reading and reading["preview"]:
                    observed.add(reading["captured_at"])
                if len(observed) >= 10 or state["status"] in ("offline", "reconnecting"):
                    break
                time.sleep(.1)
            saved = database.live_history(key, 10)
            print("Status", state["status"], state["message"], "annotated frames observed", len(observed),
                  "SQLite samples", len(saved["samples"]), flush=True)
            if not observed or not saved["samples"]:
                raise RuntimeError("No live readings")
            print("Six contributions", len(reading["risk"]["contributions"]),
                  "classification", reading["risk"]["classification"], flush=True)
        finally:
            monitor.close()
            print("Disconnected", monitor.get(key).snapshot()["status"], flush=True)


if __name__ == "__main__":
    check()
