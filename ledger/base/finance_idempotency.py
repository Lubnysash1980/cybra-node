"""Durable reservation before dispatch; uncertain requests never auto-retry."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path

class UncertainOperation(RuntimeError):
    pass

class IdempotencyStore:
    def __init__(self, path):
        path = Path(path)
        if path.is_symlink() or not path.parent.is_dir():
            raise ValueError("private database path required")
        self.db = sqlite3.connect(path, timeout=15)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_operations (key TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT, created INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_invoice_ids (invoice_id TEXT PRIMARY KEY, op_key TEXT UNIQUE NOT NULL)")
        self.db.commit()

    def close(self):
        self.db.close()

    def get_or_create(self, key, payload, fn):
        if not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise ValueError("invalid operation key")
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",",":")).encode()).hexdigest()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT digest,state,receipt FROM mono_operations WHERE key=?", (key,)).fetchone()
            if row:
                if row[0] != digest:
                    raise ValueError("conflicting idempotency key")
                self.db.commit()
                if row[1] != "completed":
                    raise UncertainOperation("previous dispatch unresolved; reconcile before retry")
                return json.loads(row[2])
            self.db.execute("INSERT INTO mono_operations VALUES (?,?,?,NULL,?)", (key,digest,"pending",int(time.time())))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        try:
            result = fn()
            encoded = json.dumps(result, sort_keys=True)
            with self.db:
                if key.startswith("create:"):
                    try:
                        self.db.execute("INSERT INTO mono_invoice_ids VALUES (?,?)", (result["provider_id"],key))
                    except sqlite3.IntegrityError:
                        raise UncertainOperation("duplicate provider invoice ID; reconcile before retry") from None
                self.db.execute("UPDATE mono_operations SET state='completed',receipt=? WHERE key=? AND state='pending'", (encoded,key))
            return result
        except BaseException:
            with self.db:
                self.db.execute("UPDATE mono_operations SET state='uncertain' WHERE key=? AND state='pending'", (key,))
            raise
