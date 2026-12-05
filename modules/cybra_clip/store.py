"""CYBRA Clip metadata store; media bytes belong in separate approved storage."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

class Clips:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id TEXT NOT NULL,
                title TEXT NOT NULL,
                media_url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'published',
                created_at TEXT NOT NULL
            )""")

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def publish(self, creator_id, title, media_url):
        if not all(isinstance(v, str) and v.strip() for v in (creator_id, title, media_url)):
            raise ValueError("Missing clip fields")
        if len(title) > 160:
            raise ValueError("Clip title too long")
        # Only accept HTTPS links; reject embedded data and local-file URLs.
        from urllib.parse import urlsplit
        parsed = urlsplit(media_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or len(media_url) > 2048:
            raise ValueError("A public HTTPS media URL is required")
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO clips (creator_id,title,media_url,created_at) VALUES (?,?,?,?)",
                (creator_id, title, media_url, datetime.now(timezone.utc).isoformat()),
            )
            created_id = cursor.lastrowid
        return self.get(created_id)

    def get(self, clip_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
            return dict(row) if row else None

    def feed(self, limit=30):
        limit = max(1, min(int(limit), 100))
        with self._connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM clips WHERE status='published' ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()]

    def unpublish(self, clip_id, creator_id):
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE clips SET status='unpublished' WHERE id=? AND creator_id=?",
                (clip_id, creator_id),
            )
            if cursor.rowcount != 1:
                raise PermissionError("Clip not found or creator mismatch")
        return self.get(clip_id)
