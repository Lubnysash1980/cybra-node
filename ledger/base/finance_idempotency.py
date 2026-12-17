"""Durable reservation before dispatch; uncertain requests never auto-retry."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path

ESCALATE_AFTER = 24 * 3600
MANUAL_AFTER = 72 * 3600

class UncertainOperation(RuntimeError):
    pass

class IdempotencyStore:
    def __init__(self, path):
        path = Path(path)
        if path.is_symlink() or not path.parent.is_dir():
            raise ValueError("private database path required")
        self.db = sqlite3.connect(path, timeout=15)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_operations (key TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT, created INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_invoice_ids (invoice_id TEXT PRIMARY KEY, op_key TEXT UNIQUE NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_create_intents (reference TEXT PRIMARY KEY, op_key TEXT UNIQUE NOT NULL, amount_minor INTEGER NOT NULL, currency INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS mono_escalation_events (op_key TEXT NOT NULL, level TEXT NOT NULL, recorded INTEGER NOT NULL, PRIMARY KEY(op_key,level))")
        self.db.commit()

    def close(self):
        self.db.close()

    def get_or_create(self, key, payload, fn):
        if not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise ValueError("invalid operation key")
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",",":")).encode()).hexdigest()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT digest,state,receipt FROM mono_operations WHERE key=?", (key,)).fetchone()
            if row:
                if row[0] != digest:
                    raise ValueError("conflicting idempotency key")
                self.db.commit()
                if row[1] != "completed":
                    raise UncertainOperation("previous dispatch unresolved; reconcile before retry")
                return json.loads(row[2])
            if key.startswith("create:"):
                try:
                    self.db.execute("INSERT INTO mono_create_intents VALUES (?,?,?,?)", (payload["merchantPaymInfo"]["reference"],key,payload["amount"],payload["ccy"]))
                except sqlite3.IntegrityError:
                    raise ValueError("reference already reserved; new key cannot bypass reconciliation") from None
            self.db.execute("INSERT INTO mono_operations VALUES (?,?,?,NULL,?)", (key,digest,"pending",int(time.time())))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        try:
            result = fn()
            encoded = json.dumps(result, sort_keys=True)
            with self.db:
                if key.startswith("create:"):
                    try:
                        self.db.execute("INSERT INTO mono_invoice_ids VALUES (?,?)", (result["provider_id"],key))
                    except sqlite3.IntegrityError:
                        raise UncertainOperation("duplicate provider invoice ID; reconcile before retry") from None
                self.db.execute("UPDATE mono_operations SET state='completed',receipt=? WHERE key=? AND state='pending'", (encoded,key))
            return result
        except BaseException:
            with self.db:
                self.db.execute("UPDATE mono_operations SET state='uncertain' WHERE key=? AND state='pending'", (key,))
            raise

    def uncertain_create(self, key):
        """Read only: pending may still be in flight, never reconcile it automatically."""
        row = self.db.execute(
            "SELECT o.state,o.created,i.reference,i.amount_minor,i.currency FROM mono_operations o JOIN mono_create_intents i ON i.op_key=o.key WHERE o.key=?",
            (key,)).fetchone()
        if row is None or row[0] != "uncertain":
            raise UncertainOperation("no eligible ambiguous create; in-flight/legacy operations require review")
        return {"created":row[1],"reference":row[2],"amount_minor":row[3],"currency":row[4]}

    def record_reconciled_create(self, key, expected, receipt):
        """Only called after the adapter has verified a unique statement/status match.
        Never used for payout, balance posting or approval to retry an absent invoice.
        """
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.uncertain_create(key) != expected:
                raise UncertainOperation("reservation changed")
            try:
                self.db.execute("INSERT INTO mono_invoice_ids VALUES (?,?)", (receipt["provider_id"],key))
            except sqlite3.IntegrityError:
                raise UncertainOperation("invoice already assigned to another operation") from None
            n=self.db.execute("UPDATE mono_operations SET state='completed',receipt=? WHERE key=? AND state='uncertain'", (json.dumps(receipt,sort_keys=True),key)).rowcount
            if n!=1:
                raise UncertainOperation("reservation changed")
            self.db.commit()
            return receipt
        except BaseException:
            self.db.rollback()
            raise

    def is_merchant_reference(self, value):
        # Check actual reserved references, not guessed provider ID prefixes.
        return self.db.execute("SELECT 1 FROM mono_create_intents WHERE reference=?", (value,)).fetchone() is not None

    def escalate_unresolved(self, *, now=None):
        """Record review events without changing an unresolved financial outcome.
        No age threshold proves absence; no retry authorization is issued.
        The caller must deliver these durable events to an operator (future job).
        Pending crash reservations also require review, never automatic dispatch.
        """
        now=int(time.time()) if now is None else now
        if type(now) is not int or now<0:
            raise ValueError("invalid review time")
        events=[]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for key,state,created in self.db.execute("SELECT key,state,created FROM mono_operations WHERE state IN ('pending','uncertain')").fetchall():
                age=now-created
                for level,threshold in (("review_required",ESCALATE_AFTER),("manual_required",MANUAL_AFTER)):
                    if age>=threshold:
                        n=self.db.execute("INSERT OR IGNORE INTO mono_escalation_events VALUES (?,?,?)",(key,level,now)).rowcount
                        if n:
                            events.append({"operation_key":key,"level":level,"state":state,"retry_allowed":False})
            self.db.commit()
            return events
        except BaseException:
            self.db.rollback()
            raise
