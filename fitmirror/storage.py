"""SQLite persistence; save derived movement records, never camera frames."""

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


class Storage:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions
                       (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, mode TEXT NOT NULL,
                        profile TEXT NOT NULL, payload TEXT NOT NULL)""")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, session_id, mode, profile, payload):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO sessions VALUES (?,?,?,?,?)",
                       (session_id, datetime.now(timezone.utc).isoformat(), mode, profile,
                        json.dumps(payload, ensure_ascii=False)))

    def list(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM sessions ORDER BY created_at DESC LIMIT 100").fetchall()
        return [dict(id=r["id"], created_at=r["created_at"], mode=r["mode"],
                     profile=r["profile"], **json.loads(r["payload"])) for r in rows]

    def get(self, session_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            return None
        return dict(id=row["id"], created_at=row["created_at"], mode=row["mode"],
                    profile=row["profile"], **json.loads(row["payload"]))

    def delete(self, session_id):
        with self.connect() as db:
            return db.execute("DELETE FROM sessions WHERE id=?", (session_id,)).rowcount > 0
