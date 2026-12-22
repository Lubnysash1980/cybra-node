#!/usr/bin/env python3
"""CYBRA Ledger V1 local durable database. No network or payment execution."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
  account_id TEXT PRIMARY KEY NOT NULL CHECK(length(account_id)>0),
  currency TEXT NOT NULL CHECK(length(currency)>0),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS entries (
  entry_id TEXT PRIMARY KEY NOT NULL CHECK(length(entry_id)>0),
  account_id TEXT NOT NULL REFERENCES accounts(account_id),
  amount_minor INTEGER NOT NULL CHECK(amount_minor != 0),
  event_id TEXT NOT NULL CHECK(length(event_id)>0),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS entries_account ON entries(account_id);
CREATE INDEX IF NOT EXISTS entries_event ON entries(event_id);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  digest TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

def connect(path):
    p = Path(path)
    if not p.parent.is_dir():
        raise ValueError("Database parent directory does not exist")
    db = sqlite3.connect(str(p), timeout=20)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=20000")
        deadline = time.monotonic() + 20
        # Concurrent first-open may return SQLITE_BUSY immediately when
        # negotiating the persistent WAL journal mode.
        while True:
            try:
                mode = db.execute("PRAGMA journal_mode").fetchone()[0]
                if mode.lower() == "wal":
                    break
                if db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal":
                    break
                raise sqlite3.OperationalError("WAL journal mode unavailable")
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", 0) & 255
                if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        return db
    except BaseException:
        db.close()
        raise

# Optional additive v1 service tables: base v1 databases remain valid.
# Only these exact definitions are permitted by the base schema integrity gate.
CONTRACT_SCHEMA = """
CREATE TABLE IF NOT EXISTS escrow_holds (
  hold_id TEXT PRIMARY KEY NOT NULL,
  payer_id TEXT NOT NULL REFERENCES accounts(account_id),
  beneficiary_id TEXT NOT NULL REFERENCES accounts(account_id),
  escrow_account TEXT NOT NULL UNIQUE REFERENCES accounts(account_id),
  amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
  currency TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('held','released','refunded'))
);
CREATE TABLE IF NOT EXISTS bank_mock_payments (
  payment_id TEXT PRIMARY KEY NOT NULL,
  direction TEXT NOT NULL CHECK(direction IN ('inbound','outbound')),
  account_id TEXT NOT NULL REFERENCES accounts(account_id),
  amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
  currency TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','confirmed','rejected')),
  webhook_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS qr_intents (
  intent_id TEXT PRIMARY KEY NOT NULL,
  account_id TEXT NOT NULL REFERENCES accounts(account_id),
  amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
  currency TEXT NOT NULL,
  payload TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','confirmed')),
  payment_id TEXT UNIQUE REFERENCES bank_mock_payments(payment_id)
);
"""

SCHEMA_VERSION = 1
SCHEMA_OBJECTS = {"accounts", "entries", "events", "entries_account", "entries_event"}

def _schema_objects(db):
    return {name: (kind, " ".join(sql.split()))
            for name, kind, sql in db.execute(
                "SELECT name,type,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' AND sql IS NOT NULL")}

def initialize(db):
    """Atomic, repeatable initialization; refuse incomplete or incompatible state."""
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(SCHEMA)
        contract = _schema_objects(expected)
        expected.executescript(CONTRACT_SCHEMA)
        extended_contract = _schema_objects(expected)
    db.execute("BEGIN IMMEDIATE")
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SCHEMA_VERSION):
            raise ValueError("Unsupported Ledger schema version")
        actual = _schema_objects(db)
        if not actual and version == 0:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
        elif actual != contract and actual != extended_contract:
            raise ValueError("Incomplete or incompatible Ledger schema; restore from verified backup")
        if _schema_objects(db) not in (contract, extended_contract):
            raise ValueError("Ledger schema verification failed")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Ledger database integrity failed")
        db.execute("PRAGMA user_version = 1")
        db.commit()
    except BaseException:
        db.rollback()
        raise

def require_external_account(account_id):
    if type(account_id) is not str or not account_id or account_id.startswith("escrow:"):
        raise ValueError("Invalid or reserved account")


def check_credit(db, account_id, amount_minor):
    # Must run under the writer's BEGIN IMMEDIATE, after idempotency checks.
    current = balance(db, account_id)
    if type(current) is not int or current > 9223372036854775807 - amount_minor:
        raise ValueError("Invalid or overflowing credit balance")


def create_account(db, account_id, currency):
    require_external_account(account_id)
    if not account_id or not currency:
        raise ValueError("Account and currency are required")
    with db:
        db.execute("INSERT INTO accounts(account_id,currency) VALUES (?,?)", (account_id,currency))

def transfer(db, event_id, debit_id, credit_id, amount_minor):
    require_external_account(debit_id)
    require_external_account(credit_id)
    if type(event_id) is not str or event_id.startswith(("hold:", "released:", "refunded:", "bank:")):
        raise ValueError("Invalid or reserved event id")
    if not event_id or not debit_id or not credit_id or debit_id == credit_id:
        raise ValueError("Distinct accounts and event id required")
    if type(amount_minor) is not int or amount_minor <= 0 or amount_minor > 9223372036854775807:
        raise ValueError("Positive integer amount in minor units required")
    payload = json.dumps([event_id,debit_id,credit_id,amount_minor],separators=(',',':'))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    try:
        previous = db.execute("SELECT digest FROM events WHERE event_id=?", (event_id,)).fetchone()
        if previous:
            if previous[0] != digest:
                raise ValueError("Conflicting event id")
            db.rollback()
            return "already_applied"
        accounts = db.execute("SELECT account_id,currency FROM accounts WHERE account_id IN (?,?)",(debit_id,credit_id)).fetchall()
        if len(accounts)!=2 or accounts[0][1]!=accounts[1][1]:
            raise ValueError("Accounts missing or currencies differ")
        current = db.execute("SELECT COALESCE(SUM(amount_minor),0) FROM entries WHERE account_id=?",(debit_id,)).fetchone()[0]
        if type(current) is not int or current < amount_minor:
            raise ValueError("Insufficient balance")
        check_credit(db, credit_id, amount_minor)
        db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)",(event_id,digest))
        db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,?)",[
            (event_id+':debit',debit_id,-amount_minor,event_id),
            (event_id+':credit',credit_id,amount_minor,event_id)
        ])
        db.commit()
        return "applied"
    except BaseException:
        db.rollback()
        raise

def balance(db, account_id):
    return db.execute("SELECT COALESCE(SUM(amount_minor),0) FROM entries WHERE account_id=?",(account_id,)).fetchone()[0]

def audit(db):
    invalid = db.execute("""
    SELECT event_id FROM entries GROUP BY event_id
    HAVING COUNT(*)!=2 OR SUM(amount_minor)!=0
    OR SUM(CASE WHEN amount_minor>0 THEN 1 ELSE 0 END)!=1
    """).fetchall()
    orphan = db.execute("SELECT COUNT(*) FROM events WHERE event_id NOT IN (SELECT event_id FROM entries)").fetchone()[0]
    foreign = db.execute("PRAGMA foreign_key_check").fetchall()
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    return {"status":"verified" if not invalid and not orphan and not foreign and integrity=="ok" else "failed",
            "sqlite_integrity":integrity,"invalid_events":len(invalid),"orphan_events":orphan,"foreign_key_errors":len(foreign),
            "accounts":db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
            "events":db.execute("SELECT COUNT(*) FROM events").fetchone()[0]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("database")
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("init")
    account=sub.add_parser("account");account.add_argument("id");account.add_argument("currency")
    txn=sub.add_parser("transfer");txn.add_argument("event");txn.add_argument("from_account");txn.add_argument("to_account");txn.add_argument("amount",type=int)
    bal=sub.add_parser("balance");bal.add_argument("account")
    sub.add_parser("audit")
    args=parser.parse_args()
    with closing(connect(args.database)) as db:
        if args.command=="init":initialize(db);result={"status":"initialized"}
        elif args.command=="account":create_account(db,args.id,args.currency);result={"status":"created"}
        elif args.command=="transfer":result={"status":transfer(db,args.event,args.from_account,args.to_account,args.amount)}
        elif args.command=="balance":result={"account":args.account,"balance_minor":balance(db,args.account)}
        else:result=audit(db)
    print(json.dumps(result,sort_keys=True))

if __name__=="__main__":
    try:main()
    except (sqlite3.Error,ValueError) as exc:
        print(json.dumps({"status":"error","reason":str(exc)}),file=sys.stderr)
        sys.exit(1)
