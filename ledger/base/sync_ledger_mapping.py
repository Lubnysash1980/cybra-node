#!/usr/bin/env python3
"""Fail-closed mapping gate: tests -> real SQLite -> independent verifier -> integrity."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "ledger" / "base"
REQUIRED = ["ledger_db.py", "test_ledger_db.py", "verify_ledger_db.py"]
def run(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True)

def main():
    for name in REQUIRED:
        if not (BASE / name).is_file():
            raise RuntimeError("Missing mapping target: " + name)
    run("-m", "unittest", "discover", "-s", BASE, "-p", "test_ledger_db.py", "-v")
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / "ledger.sqlite3"
        real = BASE / "ledger_db.py"
        verify = BASE / "verify_ledger_db.py"
        run(real, db, "init")
        run(real, db, "account", "alice", "UAH")
        run(real, db, "account", "bob", "UAH")
        run(real, db, "audit")
        run(verify, db)
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as connection:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite integrity failed")
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Foreign key integrity failed")
        digest = hashlib.sha256(db.read_bytes()).hexdigest()
        print(json.dumps({"status": "verified", "mapping": REQUIRED,
                          "database_sha256": digest, "layers": ["test", "real", "independent", "integrity"]}))
if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Ledger mapping gate FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
