"""CYBRA Ads local listing service (standard library only)."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 160),
  description TEXT NOT NULL,
  country TEXT NOT NULL,
  language TEXT NOT NULL,
  seller_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','paused','sold')),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS listings_country_status ON listings(country, status);
"""

class Ads:
    def __init__(self, db_path):
        self.path = str(db_path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def create(self, *, title, description, country, language, seller_id):
        values = (title, description, country, language, seller_id)
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("All listing fields must be non-empty strings")
        if len(title) > 160 or len(description) > 10000:
            raise ValueError("Listing text is too long")
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO listings (title,description,country,language,seller_id,created_at) VALUES (?,?,?,?,?,?)",
                (*values, datetime.now(timezone.utc).isoformat()),
            )
            created_id = cursor.lastrowid
        return self.get(created_id)

    def get(self, listing_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
            return dict(row) if row else None

    def search(self, *, country=None, status="active", limit=50):
        if status not in ("active", "paused", "sold"):
            raise ValueError("Invalid status")
        limit = max(1, min(int(limit), 100))
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM listings WHERE status=? AND (? IS NULL OR country=?) ORDER BY id DESC LIMIT ?",
                (status, country, country, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def update_status(self, listing_id, seller_id, status):
        if status not in ("active", "paused", "sold"):
            raise ValueError("Invalid status")
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE listings SET status=? WHERE id=? AND seller_id=?",
                (status, listing_id, seller_id),
            )
            if cursor.rowcount != 1:
                raise PermissionError("Listing not found or seller mismatch")
        return self.get(listing_id)
