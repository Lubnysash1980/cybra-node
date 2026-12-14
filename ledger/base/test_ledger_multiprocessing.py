#!/usr/bin/env python3
"""Multiprocess SQLite Ledger stress: parallel account creation and failed unfunded transfers."""
import json
import multiprocessing as mp
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "ledger/base/ledger_db.py"
VERIFY = ROOT / "ledger/base/verify_ledger_db.py"
VERIFY_MP = ROOT / "ledger/base/verify_ledger_multiprocessing.py"

def worker(task):
    database, operation, index = task
    if operation == "account":
        args = [database, "account", f"worker_{index}", "UAH"]
    else:
        args = [database, "transfer", f"unfunded_{index}", "source", "destination", "1"]
    result = subprocess.run([sys.executable, str(REAL), *args],
                            capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr

def main():
    with tempfile.TemporaryDirectory() as temp:
        database = str(Path(temp) / "ledger.sqlite3")
        subprocess.run([sys.executable, str(REAL), database, "init"], check=True, capture_output=True)
        for account in ("source", "destination"):
            subprocess.run([sys.executable, str(REAL), database, "account", account, "UAH"],
                           check=True, capture_output=True)
        ctx = mp.get_context("spawn")
        with ctx.Pool(processes=4) as pool:
            created = pool.map(worker, [(database, "account", i) for i in range(16)])
            rejected = pool.map(worker, [(database, "transfer", i) for i in range(16)])
        if any(code != 0 for code, _, _ in created):
            raise RuntimeError("Concurrent account creation failed")
        if any(code == 0 for code, _, _ in rejected):
            raise RuntimeError("Unfunded transfer unexpectedly succeeded")
        with sqlite3.connect(database) as db:
            accounts = db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            entries = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        if (accounts, entries, events) != (18, 0, 0):
            raise RuntimeError(f"Unexpected state: {accounts}, {entries}, {events}")
        checked = subprocess.run([sys.executable, str(VERIFY), database],
                                 check=True, capture_output=True, text=True)
        if json.loads(checked.stdout)["status"] != "verified":
            raise RuntimeError("Independent verifier failed")
        independent = subprocess.run([sys.executable, str(VERIFY_MP), database, "--accounts", "18"], check=True, capture_output=True, text=True)
        if json.loads(independent.stdout)["status"] != "verified":
            raise RuntimeError("Multiprocessing independent integrity check failed")
        print(json.dumps({"status": "verified", "workers": 4,
                          "concurrent_accounts": 16, "rejected_unfunded_transfers": 16,
                          "entries": 0, "events": 0}))
if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError, sqlite3.Error) as exc:
        print(f"Multiprocessing FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
