"""Opt-in integration; no automatic execution or approval."""
import sqlite3
from contextlib import closing
from .executor_bridge import capture_failure

MAX_ATTEMPTS = 3

def dispatch_failure(db_path, result, submit):
    checkpoint = capture_failure(db_path, result)
    if checkpoint is None:
        return {"status": "unsupported", "completed": False}
    digest = checkpoint["sha256"]
    def outcome(status):
        return {"status": status, "completed": False, "checkpoint": digest}
    if not callable(submit):
        return outcome("blocked_pending_review")
    with closing(sqlite3.connect(db_path, timeout=10)) as conn:
        with conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS autofix_dispatch (
                checkpoint TEXT PRIMARY KEY, attempts INTEGER NOT NULL,
                status TEXT NOT NULL)""")
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT attempts,status FROM autofix_dispatch WHERE checkpoint=?",
                               (digest,)).fetchone()
            attempts, status = row or (0, "new")
            if status == "cli_exit_ok_unverified":
                return outcome(status)
            if status == "in_flight":
                return outcome("blocked_pending_review")
            if attempts >= MAX_ATTEMPTS:
                return outcome("retry_limit_reached")
            conn.execute("""INSERT INTO autofix_dispatch VALUES (?, ?, 'in_flight')
                ON CONFLICT(checkpoint) DO UPDATE SET attempts=excluded.attempts,
                status=excluded.status""", (digest, attempts + 1))
        try:
            response = submit({"task": checkpoint["task"],
                               "event": checkpoint["event"],
                               "checkpoint": digest})
        except Exception:
            response = None
        status = ("cli_exit_ok_unverified"
                  if isinstance(response, dict)
                  and response.get("status") == "cli_exit_ok_unverified"
                  and response.get("completed") is False
                  else "dispatch_failed")
        with conn:
            conn.execute("UPDATE autofix_dispatch SET status=? WHERE checkpoint=?",
                         (status, digest))
        return outcome(status)
