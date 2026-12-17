"""Sandbox risk store. Separate from the existing Ledger and PSP stores."""
import json
import os
import sqlite3
import stat
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS risk_accounts (
 account_id TEXT PRIMARY KEY, created INTEGER NOT NULL,
 blocked INTEGER NOT NULL CHECK(blocked IN (0,1)));
CREATE TABLE IF NOT EXISTS risk_provider_bindings (
 account_id TEXT NOT NULL REFERENCES risk_accounts(account_id),
 environment TEXT NOT NULL CHECK(environment='sandbox'),
 provider TEXT NOT NULL CHECK(provider='monobank'),
 merchant_account_id TEXT,
 PRIMARY KEY(account_id,environment,provider));
CREATE TABLE IF NOT EXISTS risk_limits (
 account_id TEXT PRIMARY KEY, max_amount INTEGER NOT NULL, daily_amount INTEGER NOT NULL,
 monthly_amount INTEGER NOT NULL, hourly_ops INTEGER NOT NULL, daily_ops INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS risk_rules (code TEXT PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), params TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS risk_blacklist (subject TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS risk_intents (
 reference TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES risk_accounts(account_id),
 amount INTEGER NOT NULL CHECK(amount>0), ts INTEGER NOT NULL,
 decision TEXT NOT NULL CHECK(decision IN ('allow','deny','escalate')), rule_code TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS risk_audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, op TEXT NOT NULL, subject TEXT NOT NULL,
 decision TEXT NOT NULL CHECK(decision IN ('allow','deny','escalate','manual')),
 rule_code TEXT NOT NULL, operator_id TEXT, reason TEXT, payload_json TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS risk_audit_no_update BEFORE UPDATE ON risk_audit
 BEGIN SELECT RAISE(ABORT,'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS risk_audit_no_delete BEFORE DELETE ON risk_audit
 BEGIN SELECT RAISE(ABORT,'audit is append-only'); END;
CREATE TABLE IF NOT EXISTS risk_events (
 event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL, ts INTEGER NOT NULL,
 delivered INTEGER NOT NULL DEFAULT 0 CHECK(delivered IN (0,1)));
CREATE TABLE IF NOT EXISTS risk_delivery (event_id TEXT PRIMARY KEY REFERENCES risk_events(event_id), attempts INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','delivered','dlq')));
CREATE TABLE IF NOT EXISTS risk_reviews (
 subject TEXT PRIMARY KEY, disposition TEXT NOT NULL CHECK(disposition IN ('reviewed','denied')));
"""

def connect(path):
    """Open an owner-private, sandbox-specific DB only; never accept a Ledger file."""
    path=Path(path)
    if not path.is_absolute() or path.name!="risk-sandbox.sqlite" or path.resolve()!=path:
        raise ValueError("canonical sandbox database path required")
    st=path.parent.stat()
    if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        raise PermissionError("private sandbox directory required")
    if path.exists():
        st=path.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600:
            raise PermissionError("private sandbox DB required")
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    os.close(fd)
    db=sqlite3.connect(path,timeout=10)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA journal_mode=WAL")
        existing={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if any(not name.startswith("risk_") for name in existing):
            raise ValueError("not a sandbox risk database")
        db.executescript(SCHEMA)
        return db
    except BaseException:
        db.close()
        raise

def append(db, op, subject, decision, rule_code, *, operator_id=None, reason=None, payload=None, now=None):
    """Caller commits atomically with its risk decision; no secrets or card data."""
    ts=int(time.time()) if now is None else now
    db.execute("INSERT INTO risk_audit(ts,op,subject,decision,rule_code,operator_id,reason,payload_json) VALUES (?,?,?,?,?,?,?,?)",
               (ts,op,subject,decision,rule_code,operator_id,reason,json.dumps(payload or {},sort_keys=True,separators=(",",":"))))
