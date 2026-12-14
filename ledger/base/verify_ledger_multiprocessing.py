#!/usr/bin/env python3
"""Independent read-only validation of multiprocessing Ledger state."""
import argparse
import hashlib
from contextlib import closing
import json
import sqlite3
import sys
from pathlib import Path

def verify(path, expected_accounts=18):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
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


def verify_funded(path):
    """Verify the exact isolated allocation and postings, not custody or settlement."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign = db.execute("PRAGMA foreign_key_check").fetchall()
        accounts = dict(db.execute("SELECT account_id,currency FROM accounts"))
        balances = dict(db.execute("SELECT a.account_id,COALESCE(SUM(e.amount_minor),0) FROM accounts a LEFT JOIN entries e ON a.account_id=e.account_id GROUP BY a.account_id"))
        events = dict(db.execute("SELECT event_id,digest FROM events"))
        entries = db.execute("SELECT entry_id,account_id,amount_minor,event_id FROM entries").fetchall()
    expected_accounts = {"source","destination","fixture_reserve"} | {f"worker_{i}" for i in range(16)}
    expected_balances = {a:0 for a in expected_accounts}
    expected_balances.update({"fixture_reserve":-100,"destination":100})
    fixture = "test_funding_only"
    transfers = set(events) - {fixture}
    errors = []
    if set(accounts) != expected_accounts or set(accounts.values()) != {"UAH"}:
        errors.append("account inventory or currency mismatch")
    if balances != expected_balances:
        errors.append("balance or fixture conservation mismatch")
    if len(transfers) != 10 or "same_request" not in transfers or not (transfers - {"same_request"}) <= {f"funded_{i}" for i in range(16)}:
        errors.append("unexpected transfer IDs")
    expected_entries = {(fixture+":debit","fixture_reserve",-100,fixture),(fixture+":credit","source",100,fixture)}
    if events.get(fixture) != "isolated_fixture":
        errors.append("missing test-only allocation")
    for event in transfers:
        payload = json.dumps([event,"source","destination",10],separators=(",",":"))
        if events[event] != hashlib.sha256(payload.encode()).hexdigest():
            errors.append("event digest mismatch: "+event)
        expected_entries.update({(event+":debit","source",-10,event),(event+":credit","destination",10,event)})
    if len(entries) != len(expected_entries) or set(entries) != expected_entries:
        errors.append("posting mismatch")
    if integrity != "ok" or foreign:
        errors.append("SQLite integrity failure")
    return {"status":"verified" if not errors else "failed","scope":"isolated_funded_fixture",
            "sqlite_integrity":integrity,"events":len(events),"entries":len(entries),
            "balances":balances,"errors":errors}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--accounts", type=int, default=18)
    parser.add_argument("--funded-fixture", action="store_true")
    args = parser.parse_args()
    try:
        result = verify_funded(args.database) if args.funded_fixture else verify(args.database, args.accounts)
        print(json.dumps(result, sort_keys=True))
        sys.exit(0 if result["status"] == "verified" else 1)
    except (sqlite3.Error, OSError) as exc:
        print(json.dumps({"status":"failed","reason":str(exc)}), file=sys.stderr)
        sys.exit(1)
