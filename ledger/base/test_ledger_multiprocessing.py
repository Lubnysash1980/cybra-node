#!/usr/bin/env python3
"""Multiprocess SQLite Ledger stress: parallel account creation, unfunded rejection and funded contention."""
import json
from contextlib import closing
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
    elif operation == "unfunded":
        args = [database, "transfer", f"unfunded_{index}", "source", "destination", "1"]
    elif operation in ("funded", "replay"):
        event = f"funded_{index}" if operation == "funded" else "same_request"
        args = [database, "transfer", event, "source", "destination", "10"]
    else:
        raise ValueError("Unknown test operation")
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
            rejected = pool.map(worker, [(database, "unfunded", i) for i in range(16)])
        if any(code != 0 for code, _, _ in created):
            raise RuntimeError("Concurrent account creation failed")
        if any(code == 0 for code, _, _ in rejected):
            raise RuntimeError("Unfunded transfer unexpectedly succeeded")
        with closing(sqlite3.connect(database)) as db:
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
        # Test-only balanced allocation; the negative fixture reserve is intentionally
        # not a production balance, deposit, mint or custody claim.
        subprocess.run([sys.executable, str(REAL), database, "account", "fixture_reserve", "UAH"],
                       check=True, capture_output=True)
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)", ("test_funding_only","isolated_fixture"))
            db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,?)", [
                ("test_funding_only:debit","fixture_reserve",-100,"test_funding_only"),
                ("test_funding_only:credit","source",100,"test_funding_only")])
        with ctx.Pool(processes=4) as pool:
            repeated = pool.map(worker, [(database, "replay", i) for i in range(16)])
            competing = pool.map(worker, [(database, "funded", i) for i in range(16)])
        replay_status = [json.loads(stdout)["status"] for code,stdout,_ in repeated if code == 0]
        if sorted(replay_status) != sorted(["applied"] + ["already_applied"]*15):
            raise RuntimeError("Concurrent idempotency failed")
        applied = [json.loads(stdout)["status"] for code,stdout,_ in competing if code == 0]
        errors = [json.loads(stderr)["reason"] for code,_,stderr in competing if code != 0]
        if applied != ["applied"]*9 or errors != ["Insufficient balance"]*7:
            raise RuntimeError("Funded contention did not conserve available balance")
        funded_check = subprocess.run([sys.executable, str(VERIFY_MP), database, "--funded-fixture"],
                                     check=True, capture_output=True, text=True)
        if json.loads(funded_check.stdout)["status"] != "verified":
            raise RuntimeError("Funded fixture independent verification failed")
        print(json.dumps({"status": "verified", "workers": 4,
                          "concurrent_accounts": 16, "rejected_unfunded_transfers": 16,
                          "unfunded_entries": 0, "unfunded_events": 0,
                          "funded_applied": 10, "funded_rejected": 7,
                          "duplicate_replays": 15, "funded_scope": "isolated_fixture"}))
if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError, sqlite3.Error) as exc:
        print(f"Multiprocessing FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
