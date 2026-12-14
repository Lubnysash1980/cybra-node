#!/usr/bin/env python3
"""Independent read-only SQLite Ledger base verifier; does not import ledger_db."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

def verify(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        fk = db.execute("PRAGMA foreign_key_check").fetchall()
        missing = [name for name in ("accounts","entries","events") if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone()]
        if missing:
            return {"status":"failed","reason":"Missing tables","tables":missing}
        version = db.execute("PRAGMA user_version").fetchone()[0]
        indexes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        schema_version_errors = int(version != 1)
        missing_indexes = len({"entries_account", "entries_event"} - indexes)
        malformed = db.execute("""
            SELECT e.event_id FROM entries e GROUP BY e.event_id
            HAVING COUNT(*) != 2 OR SUM(e.amount_minor) != 0
            OR SUM(CASE WHEN e.amount_minor>0 THEN 1 ELSE 0 END)!=1
        """).fetchall()
        missing_events=db.execute("""
            SELECT COUNT(*) FROM events v WHERE NOT EXISTS
            (SELECT 1 FROM entries e WHERE e.event_id=v.event_id)
        """).fetchone()[0]
        unknown_events=db.execute("""
            SELECT COUNT(*) FROM entries e WHERE NOT EXISTS
            (SELECT 1 FROM events v WHERE v.event_id=e.event_id)
        """).fetchone()[0]
        mixed_currency=db.execute("""
            SELECT COUNT(*) FROM (
              SELECT e.event_id FROM entries e JOIN accounts a ON a.account_id=e.account_id
              GROUP BY e.event_id HAVING COUNT(DISTINCT a.currency)!=1
            )
        """).fetchone()[0]
        negative_balances=db.execute("""
            SELECT COUNT(*) FROM (
              SELECT account_id FROM entries GROUP BY account_id HAVING SUM(amount_minor)<0
            )
        """).fetchone()[0]
        errors={"schema_version_errors":schema_version_errors,"missing_indexes":missing_indexes,"invalid_pairs":len(malformed),"missing_event_entries":missing_events,
                "unknown_events":unknown_events,"mixed_currency_events":mixed_currency,
                "negative_balances":negative_balances,"foreign_key_errors":len(fk)}
        ok=integrity=="ok" and all(v==0 for v in errors.values())
        return {"status":"verified" if ok else "failed","sqlite_integrity":integrity,"schema_version":version,**errors}
    finally:db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("database");args=p.parse_args()
    try:
        result=verify(args.database)
        print(json.dumps(result,sort_keys=True))
        sys.exit(0 if result["status"]=="verified" else 1)
    except (OSError,sqlite3.Error) as e:
        print(json.dumps({"status":"failed","reason":str(e)}),file=sys.stderr)
        sys.exit(1)
