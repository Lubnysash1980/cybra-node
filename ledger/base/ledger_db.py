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

def create_account(db, account_id, currency):
    if not account_id or not currency:
        raise ValueError("Account and currency are required")
    with db:
        db.execute("INSERT INTO accounts(account_id,currency) VALUES (?,?)", (account_id,currency))

# Offline accounting policy. No client-supplied point labels or point IDs.
# Only provisioned account IDs in this deployment's reviewed registry qualify.
CYBRA_POINTS = frozenset()
# Trusted account-to-customer bindings. Unlinked accounts form their own scope.
CUSTOMERS = {}

def transfer_status(db, debit_id, credit_id, amount_minor, *, settling=None):
    if not all(type(x) is str and x for x in (debit_id, credit_id)) or debit_id == credit_id:
        raise ValueError("Distinct account identifiers required")
    if type(amount_minor) is not int or not 0 < amount_minor <= 9223372036854775807:
        raise ValueError("Positive integer amount in minor units required")
    accounts = db.execute("SELECT account_id,currency FROM accounts WHERE account_id IN (?,?)",
                          (debit_id, credit_id)).fetchall()
    if len(accounts) != 2 or accounts[0][1] != accounts[1][1]:
        raise ValueError("Accounts missing or currencies differ")
    currency = accounts[0][1]
    if currency != "UAH":
        raise ValueError("No UAH risk policy for this currency")
    owner = CUSTOMERS.get(debit_id)
    scope = [debit_id] if owner is None else [k for k,v in CUSTOMERS.items() if v == owner]
    # Same SQLite snapshot as posting. Count gross outgoing entries only.
    reservations = {}
    used = 0
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='escrow_holds'").fetchone():
        if db.execute("SELECT 1 FROM escrow_holds WHERE escrow_account=?", (debit_id,)).fetchone():
            raise ValueError("Use escrow settlement")
        for hid, escrow, target, value, status, stamp, age in db.execute("""
            SELECT h.hold_id,h.escrow_account,h.beneficiary_id,h.amount_minor,h.status,
                   e.created_at,julianday('now')-julianday(e.created_at)
            FROM escrow_holds h LEFT JOIN events e ON e.event_id='released:'||h.hold_id
            WHERE h.currency='UAH' AND h.payer_id IN (""" + ",".join("?" for _ in scope) + ")", scope):
            reservations["hold:"+hid] = escrow
            if status == "released" and (age is None or age < 0):
                raise ValueError("Invalid settlement history")
            if (hid != settling and target not in CYBRA_POINTS and
                    (status == "held" or (status == "released" and age < 1))):
                used += value
    rows = db.execute("""
        SELECT d.event_id,d.amount_minor, c.account_id, c.amount_minor, a.currency,
               julianday(d.created_at), julianday('now')
        FROM entries d JOIN accounts s ON s.account_id=d.account_id
        LEFT JOIN entries c ON c.event_id=d.event_id AND c.amount_minor>0
        LEFT JOIN accounts a ON a.account_id=c.account_id
        WHERE d.account_id IN (""" + ",".join("?" for _ in scope) + """)
        AND s.currency='UAH' AND d.amount_minor<0
        AND (julianday(d.created_at) IS NULL OR julianday(d.created_at)>julianday('now','-24 hours'))
        """, scope)
    for event, debit, target, credit, unit, stamp, now in rows:
        if (type(debit) is not int or type(credit) is not int or credit != -debit
                or not target or unit != currency or stamp is None or stamp > now):
            raise ValueError("Invalid risk history")
        if reservations.get(event) != target and target not in CYBRA_POINTS:
            used += credit
    point = credit_id in CYBRA_POINTS
    projected = used + (0 if point else amount_minor)
    color = "red" if projected >= 5_000_000 else "yellow" if projected >= 1_000_000 else "green"
    return {"risk": color, "external_minor_24h": used, "projected_minor": projected,
            "point": point, "blocked": color == "red" and not point, "currency": currency}

def transfer(db, event_id, debit_id, credit_id, amount_minor):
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
        if current < amount_minor:
            raise ValueError("Insufficient balance")
        # Only UAH has configured thresholds. Preserve other ledgers.
        if accounts[0][1] == "UAH":
            decision = transfer_status(db, debit_id, credit_id, amount_minor)
            if decision["blocked"]:
                raise ValueError("RED_EXTERNAL_BLOCKED")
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
    risk=sub.add_parser("risk")
    risk.add_argument("sender");risk.add_argument("recipient");risk.add_argument("amount",type=int)
    bal=sub.add_parser("balance");bal.add_argument("account")
    sub.add_parser("audit")
    args=parser.parse_args()
    with closing(connect(args.database)) as db:
        if args.command=="init":initialize(db);result={"status":"initialized"}
        elif args.command=="account":create_account(db,args.id,args.currency);result={"status":"created"}
        elif args.command=="transfer":result={"status":transfer(db,args.event,args.from_account,args.to_account,args.amount)}
        elif args.command=="risk":result=transfer_status(db,args.sender,args.recipient,args.amount)
        elif args.command=="balance":result={"account":args.account,"balance_minor":balance(db,args.account)}
        else:result=audit(db)
    print(json.dumps(result,sort_keys=True))

if __name__=="__main__":
    try:main()
    except (sqlite3.Error,ValueError) as exc:
        print(json.dumps({"status":"error","reason":str(exc)}),file=sys.stderr)
        sys.exit(1)
