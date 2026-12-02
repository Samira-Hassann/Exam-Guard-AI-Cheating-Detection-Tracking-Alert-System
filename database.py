"""Alert storage: SQLite (always) + Firebase Firestore/Storage (optional)."""
import sqlite3
import threading
from datetime import timedelta
from pathlib import Path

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
                    screenshot_path TEXT NOT NULL,
                    firebase_url TEXT DEFAULT ''
                )""")
        self.fs = None
        self.bucket = None
        self.firebase_status = "Firebase: not configured (using local SQLite only)"
        self._init_firebase()

    # ---------- SQLite ----------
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
            row_id = cur.lastrowid
        if self.fs is not None:
            threading.Thread(target=self._sync_firebase, args=(row_id, r), daemon=True).start()
        return row_id

    def list_alerts(self):
        with self._conn() as c:
            c.row_factory = sqlite3.Row
            return [dict(x) for x in c.execute(
                "SELECT * FROM cheating_incidents ORDER BY id DESC")]

    def _set_url(self, row_id, url):
        with self._conn() as c:
            c.execute("UPDATE cheating_incidents SET firebase_url=? WHERE id=?", (url, row_id))

    # ---------- Firebase ----------
    def _init_firebase(self):
        if not C.FIREBASE_KEY.exists():
            return
        try:
            import firebase_admin
            from firebase_admin import credentials, firestore, storage
            bucket_name = C.firebase_bucket()
            cred = credentials.Certificate(str(C.FIREBASE_KEY))
            firebase_admin.initialize_app(cred, {"storageBucket": bucket_name} if bucket_name else {})
            self.fs = firestore.client()
            if bucket_name:
                self.bucket = storage.bucket()
            self.firebase_status = "Firebase: connected (Firestore" + (" + Storage)" if self.bucket else " only)")
        except Exception as e:
            self.fs = None
            self.firebase_status = f"Firebase: failed to connect ({e})"

    def _sync_firebase(self, row_id, r):
        url = ""
        try:
            if self.bucket is not None:
                name = Path(r["screenshot_path"]).name
                blob = self.bucket.blob(f"screenshots/{name}")
                blob.upload_from_filename(r["screenshot_path"], content_type="image/jpeg")
                try:
                    blob.make_public()
                    url = blob.public_url
                except Exception:
                    url = blob.generate_signed_url(expiration=timedelta(days=7))
            self.fs.collection(C.FIRESTORE_COLLECTION).document(str(row_id)).set({
                "event_time": r["event_time"],
                "video_name": r.get("video_name", ""),
                "video_time": r.get("video_time", ""),
                "frame_number": r.get("frame_number", 0),
                "student_id": int(r["student_id"]),
                "behavior": r["behavior"],
                "confidence": float(r["confidence"]),
                "screenshot_path": r["screenshot_path"],
                "screenshot_url": url,
            })
            if url:
                self._set_url(row_id, url)
        except Exception as e:
            print("[Firebase sync failed]", e)
