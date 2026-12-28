"""SQLite history for recorded and live analyses. Never serialize the upload configuration."""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS analysis_sessions (
    job_id TEXT PRIMARY KEY, filename TEXT NOT NULL, job_dir TEXT NOT NULL,
    created_at REAL NOT NULL, completed_at REAL, status TEXT NOT NULL,
    summary TEXT, unavailable_frames INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS session_time ON analysis_sessions(created_at DESC);
CREATE TABLE IF NOT EXISTS camera_details (
    job_id TEXT PRIMARY KEY REFERENCES analysis_sessions ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT 'recording', resolution TEXT, source_fps REAL,
    width_m REAL, depth_m REAL
);
CREATE TABLE IF NOT EXISTS zone_configurations (
    job_id TEXT REFERENCES analysis_sessions ON DELETE CASCADE,
    name TEXT, capacity INTEGER NOT NULL, points TEXT NOT NULL,
    PRIMARY KEY(job_id, name)
);
CREATE TABLE IF NOT EXISTS crowd_metrics (
    job_id TEXT REFERENCES analysis_sessions ON DELETE CASCADE,
    frame INTEGER, video_time_sec REAL NOT NULL, people_count INTEGER,
    density REAL, occupancy TEXT, growth_per_sec REAL, mean_speed REAL,
    speed_anomalies TEXT, opposing_ids TEXT, congested INTEGER, analytics TEXT,
    PRIMARY KEY(job_id, frame)
);
CREATE TABLE IF NOT EXISTS risk_assessments (
    job_id TEXT, frame INTEGER, video_time_sec REAL NOT NULL,
    score REAL, classification TEXT NOT NULL, basis TEXT, contributions TEXT,
    PRIMARY KEY(job_id, frame),
    FOREIGN KEY(job_id, frame) REFERENCES crowd_metrics ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS alert_history (
    job_id TEXT REFERENCES analysis_sessions ON DELETE CASCADE,
    sequence INTEGER, timestamp TEXT, video_time_sec REAL, level TEXT,
    severity TEXT, risk_score REAL, zone TEXT, contributions TEXT, event TEXT NOT NULL,
    PRIMARY KEY(job_id, sequence)
);
CREATE TABLE IF NOT EXISTS live_cameras (
    id TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, kind TEXT NOT NULL,
    device INTEGER, zones TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_samples (
    camera_id TEXT REFERENCES live_cameras(id), captured_at REAL NOT NULL,
    people_count INTEGER NOT NULL, zones TEXT NOT NULL, analytics TEXT NOT NULL,
    risk TEXT NOT NULL, alert TEXT, PRIMARY KEY(camera_id, captured_at)
);
CREATE INDEX IF NOT EXISTS live_events ON live_samples(camera_id, captured_at) WHERE alert IS NOT NULL;
"""


def encode(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def recording_name(name):
    filename = Path(name).name
    return "Recording" if "://" in name or "@" in filename else filename


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def cameras(self):
        with self.connect() as db:
            return [dict(row) | {"zones": json.loads(row["zones"])}
                    for row in db.execute("SELECT * FROM live_cameras ORDER BY rowid")]

    def save_camera(self, camera):
        with self.connect() as db:
            db.execute("""INSERT INTO live_cameras VALUES(?,?,?,?,?)
                          ON CONFLICT(id) DO UPDATE SET name=excluded.name, zones=excluded.zones""",
                       (camera["id"], camera["name"], camera["kind"], camera.get("device"), encode(camera["zones"])))

    def save_live(self, camera_id, captured_at, data, event):
        with self.connect() as db:
            db.execute("INSERT INTO live_samples VALUES(?,?,?,?,?,?,?)",
                       (camera_id, captured_at, data["people_count"], encode(data["zones"]),
                        encode(data["analytics"]), encode(data["risk"]), encode(event) if event else None))

    def live_history(self, camera_id, limit):
        with self.connect() as db:
            rows = db.execute("""SELECT * FROM live_samples WHERE camera_id=?
                                 ORDER BY captured_at DESC LIMIT ?""", (camera_id, limit))
            samples = [dict(captured_at=r["captured_at"], people_count=r["people_count"],
                            zones=json.loads(r["zones"]), analytics=json.loads(r["analytics"]),
                            risk=json.loads(r["risk"])) for r in rows]
            alerts = [json.loads(r[0]) for r in db.execute(
                """SELECT alert FROM live_samples WHERE camera_id=? AND alert IS NOT NULL
                   ORDER BY captured_at DESC LIMIT ?""", (camera_id, limit))]
            return dict(samples=samples, alerts=alerts)

    def create(self, job_id, job, config):
        calibration = config.get("calibration") or {}
        filename = recording_name(job["filename"])
        with self.connect() as db:
            db.execute("""INSERT INTO analysis_sessions(job_id,filename,job_dir,created_at,status)
                          VALUES(?,?,?,?,?)""", (job_id, filename, str(Path(job["job_dir"]).resolve()),
                                                job["created_at"], "queued"))
            db.execute("INSERT INTO camera_details(job_id,width_m,depth_m) VALUES(?,?,?)",
                       (job_id, calibration.get("width_m"), calibration.get("depth_m")))
            db.executemany("INSERT INTO zone_configurations VALUES(?,?,?,?)",
                           [(job_id, z["name"], z["capacity"], encode(z["points"])) for z in config.get("zones", [])])

    def start(self, job_id, width, height, fps):
        with self.connect() as db:
            db.execute("UPDATE analysis_sessions SET status='processing' WHERE job_id=?", (job_id,))
            db.execute("UPDATE camera_details SET resolution=?, source_fps=? WHERE job_id=?",
                       (f"{width}x{height}", fps, job_id))
        return Samples(self, job_id)

    def finish(self, job_id, result):
        # Only worker-produced results are persisted, never request settings or error text.
        summary = {k: result[k] for k in ("stats", "frame_data", "fps", "total_frames", "processed_frames",
                                          "progress") if k in result}
        with self.connect() as db:
            db.execute("""UPDATE analysis_sessions SET completed_at=?, status=?, summary=?,
                          unavailable_frames=? WHERE job_id=?""",
                       (time.time(), result["status"], encode(summary), result.get("unavailable_frames", 0), job_id))

    def analyses(self, limit, offset, start=None, end=None, risk=None):
        # Filter before pagination. Match the final frame shown on the dashboard.
        query = """
            WITH sessions AS (
                SELECT job_id, filename, created_at, completed_at, status,
                       COALESCE(json_extract(summary, '$.frame_data.risk.classification'),
                                'UNAVAILABLE') AS risk_level
                FROM analysis_sessions WHERE status='done'
            )
            SELECT * FROM sessions WHERE 1=1"""
        params = []
        for condition, value in (("created_at >= ?", start), ("created_at < ?", end), ("risk_level = ?", risk)):
            if value is not None:
                query += " AND " + condition
                params.append(value)
        query += " ORDER BY created_at DESC, job_id DESC LIMIT ? OFFSET ?"
        with self.connect() as db:
            return [dict(r) for r in db.execute(query, (*params, limit, offset))]

    def get(self, job_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM analysis_sessions WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                return None
            job = dict(row)
            job.update(json.loads(job.pop("summary") or "{}"))
            job["alerts"] = [json.loads(r[0]) for r in db.execute(
                "SELECT event FROM alert_history WHERE job_id=? ORDER BY sequence", (job_id,))]
            if job["status"] != "done":
                job.update(status="error", error="Analysis interrupted or failed. Please analyze the recording again.")
            return job

    def history(self, job_id, limit, offset, alerts=False):
        with self.connect() as db:
            camera = db.execute("SELECT * FROM camera_details WHERE job_id=?", (job_id,)).fetchone()
            if not camera:
                return None
            args = (job_id, limit, offset)
            if alerts:
                return [json.loads(r[0]) for r in db.execute(
                    "SELECT event FROM alert_history WHERE job_id=? ORDER BY sequence LIMIT ? OFFSET ?", args)]
            zones = [dict(r) for r in db.execute(
                "SELECT name,capacity,points FROM zone_configurations WHERE job_id=?", (job_id,))]
            for z in zones:
                z["points"] = json.loads(z["points"])
            rows = db.execute("""SELECT m.frame,m.video_time_sec,m.people_count,m.analytics,m.occupancy,
                r.score,r.classification,r.basis,r.contributions FROM crowd_metrics m
                JOIN risk_assessments r USING(job_id,frame) WHERE m.job_id=? ORDER BY m.frame LIMIT ? OFFSET ?""", args)
            return dict(camera=dict(camera), zones=zones, samples=[
                dict(frame=r["frame"], video_time_sec=r["video_time_sec"], people_count=r["people_count"],
                     analytics=json.loads(r["analytics"]), zones=json.loads(r["occupancy"]),
                     risk=dict(score=r["score"], classification=r["classification"], basis=r["basis"],
                               contributions=json.loads(r["contributions"]))) for r in rows])


class Samples:
    """Worker-local buffer. Sample once per video second, on alerts and at completion."""
    def __init__(self, database, job_id):
        self.database, self.job_id = database, job_id
        self.metrics, self.risks, self.events = [], [], []
        self.second = -1
        self.last_frame = self.event_count = 0
        self.last_write = time.monotonic()

    def record(self, frame, t, data, history, final=False):
        new_events = len(history) > self.event_count
        if frame != self.last_frame and (int(t) != self.second or new_events or final):
            self.second, self.last_frame = int(t), frame
            a, r = data["analytics"], data["risk"]
            key = (self.job_id, frame, t)
            self.metrics.append((*key, data["people_count"], a["density"], encode(data.get("zones", [])),
                                 a["growth_per_sec"], a["mean_speed"], encode([a["slow_ids"], a["fast_ids"]]),
                                 encode(a["opposing_ids"]), a["congested"], encode(a)))
            self.risks.append((*key, r["score"], r["classification"], r["basis"], encode(r["contributions"])))
        for event in history[self.event_count:]:
            self.event_count += 1
            self.events.append((self.job_id, self.event_count, event["timestamp"], event["video_time_sec"],
                                event["level"], event.get("severity"), event.get("risk_score"), event.get("zone"),
                                event.get("contributions"), encode(event)))
        if final or new_events or len(self.metrics) >= 10 or time.monotonic() - self.last_write >= 10:
            self.flush()

    def flush(self):
        if not self.metrics and not self.events:
            return
        with self.database.connect() as db:
            db.executemany("INSERT INTO crowd_metrics VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", self.metrics)
            db.executemany("INSERT INTO risk_assessments VALUES(?,?,?,?,?,?,?)", self.risks)
            db.executemany("INSERT INTO alert_history VALUES(?,?,?,?,?,?,?,?,?,?)", self.events)
        self.metrics.clear()
        self.risks.clear()
        self.events.clear()
        self.last_write = time.monotonic()
