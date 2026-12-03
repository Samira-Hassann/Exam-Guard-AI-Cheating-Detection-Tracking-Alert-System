"""Alert storage using SQLite."""
import sqlite3

import config as C


class AlertDB:
    def __init__(self):
        C.ALERTS_DIR.mkdir(parents=True, exist_ok=True)
        C.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("""
                CREATE TABLE IF NOT EXISTS cheating_incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_time TEXT NOT NULL,
                    video_name TEXT,
                    video_time TEXT,
                    frame_number INTEGER,
                    student_id INTEGER NOT NULL,
                    behavior TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    screenshot_path TEXT NOT NULL
                )""")
        self.status = f"Database: SQLite ({C.DB_PATH.name})"

    def _conn(self):
        return sqlite3.connect(str(C.DB_PATH), timeout=10)

    def add_alert(self, **r) -> int:
        with self._conn() as c:
            cur = c.execute(
                """INSERT INTO cheating_incidents
                   (event_time, video_name, video_time, frame_number, student_id,
                    behavior, confidence, screenshot_path)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (r["event_time"], r.get("video_name", ""), r.get("video_time", ""),
                 r.get("frame_number", 0), int(r["student_id"]), r["behavior"],
                 float(r["confidence"]), r["screenshot_path"]))
            return cur.lastrowid

    def list_alerts(self):
        with self._conn() as c:
            c.row_factory = sqlite3.Row
            return [dict(x) for x in c.execute(
                "SELECT * FROM cheating_incidents ORDER BY id DESC")]
