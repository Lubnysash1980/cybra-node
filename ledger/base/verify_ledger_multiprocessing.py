#!/usr/bin/env python3
"""Independent read-only validation of multiprocessing Ledger state."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

def verify(path, expected_accounts=18):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        fk = db.execute("PRAGMA foreign_key_check").fetchall()
        accounts = db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        entries = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        duplicate_ids = db.execute("SELECT COUNT(*) FROM (SELECT event_id FROM events GROUP BY event_id HAVING COUNT(*)>1)").fetchone()[0]
        unbalanced = db.execute("SELECT COUNT(*) FROM (SELECT event_id FROM entries GROUP BY event_id HAVING COUNT(*) != 2 OR SUM(amount_minor) != 0)").fetchone()[0]
        negative = db.execute("SELECT COUNT(*) FROM (SELECT account_id FROM entries GROUP BY account_id HAVING SUM(amount_minor)<0)").fetchone()[0]
    ok = integrity == "ok" and not fk and not duplicate_ids and not unbalanced and not negative and accounts == expected_accounts and events == 0 and entries == 0
    return {"status":"verified" if ok else "failed", "sqlite_integrity":integrity, "accounts":accounts, "events":events, "entries":entries, "foreign_key_errors":len(fk), "duplicate_events":duplicate_ids, "unbalanced_events":unbalanced, "negative_balances":negative}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--accounts", type=int, default=18)
    args = parser.parse_args()
    try:
        result = verify(args.database, args.accounts)
        print(json.dumps(result, sort_keys=True))
        sys.exit(0 if result["status"] == "verified" else 1)
    except (sqlite3.Error, OSError) as exc:
        print(json.dumps({"status":"failed","reason":str(exc)}), file=sys.stderr)
        sys.exit(1)
