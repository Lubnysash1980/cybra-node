#!/usr/bin/env python3
"""Local-only, SQLite-atomic CYBRA escrow, bank mock and QR contracts.

No network, bank connectivity, custody, real money, or live token issuance.
Transfers use the real Ledger base event/entry tables; bank payments are
explicitly mock status records and MUST NEVER change a financial balance.
"""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import time

import ledger_db

_IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_CURRENCIES = {"UAH", "USD", "EUR", "CYBRA"}


def _id(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("invalid identifier")
    return value


def _amount(value):
    if type(value) is not int or not (0 < value <= 9223372036854775807):
        raise ValueError("positive integer minor amount required")
    return value


def _currency(value):
    if value not in _CURRENCIES:
        raise ValueError("unsupported currency")
    return value


def initialize_contracts(db):
    """Upgrade a base v1 database atomically with strictly whitelisted tables."""
    ledger_db.initialize(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        for sql in ledger_db.CONTRACT_SCHEMA.split(";"):
            if sql.strip():
                db.execute(sql)
        with closing(sqlite3.connect(":memory:")) as expected:
            expected.executescript(ledger_db.SCHEMA)
            expected.executescript(ledger_db.CONTRACT_SCHEMA)
            contract = ledger_db._schema_objects(expected)
        if ledger_db._schema_objects(db) != contract:
            raise ValueError("contract extension schema mismatch")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("contract extension FK integrity failed")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _begin(db):
    db.execute("BEGIN IMMEDIATE")


def _run(db, action):
    _begin(db)
    try:
        result = action()
        db.commit()
        return result
    except BaseException:
        db.rollback()
        raise


def _account_currency(db, account_id):
    row = db.execute("SELECT currency FROM accounts WHERE account_id=?", (account_id,)).fetchone()
    if row is None:
        raise ValueError("unknown ledger account")
    return row[0]


def _move(db, event, debit, credit, amount):
    """Post two conserved ledger entries inside caller's current transaction."""
    if debit == credit or _account_currency(db, debit) != _account_currency(db, credit):
        raise ValueError("invalid accounts or currency mismatch")
    current = ledger_db.balance(db, debit)
    if type(current) is not int or current < amount:
        raise ValueError("insufficient ledger balance")
    ledger_db.check_credit(db, credit, amount)
    payload = json.dumps([event, debit, credit, amount], separators=(",", ":"))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)", (event, digest))
    db.executemany(
        "INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,?)",
        [(event + ":debit", debit, -amount, event),
         (event + ":credit", credit, amount, event)])


def hold(db, hold_id, payer_id, beneficiary_id, amount_minor, expires_at, *, now=None):
    """Reserve funds in a dedicated Ledger account, atomically with metadata."""
    _id(hold_id)
    _amount(amount_minor)
    ledger_db.require_external_account(payer_id)
    ledger_db.require_external_account(beneficiary_id)
    if type(expires_at) is not int:
        raise ValueError("integer expiry required")
    now = int(time.time()) if now is None else now
    if expires_at <= now:
        raise ValueError("expiry must be in the future")
    if payer_id == beneficiary_id:
        raise ValueError("payer and beneficiary must differ")
    escrow_id = "escrow:" + hold_id

    def action():
        existing = db.execute(
            "SELECT payer_id,beneficiary_id,amount_minor,expires_at,status "
            "FROM escrow_holds WHERE hold_id=?", (hold_id,)).fetchone()
        if existing:
            if existing[:4] != (payer_id, beneficiary_id, amount_minor, expires_at):
                raise ValueError("conflicting hold identifier")
            return "already_" + existing[4]
        currency = _account_currency(db, payer_id)
        if _account_currency(db, beneficiary_id) != currency:
            raise ValueError("escrow currency mismatch")
        db.execute("INSERT INTO accounts(account_id,currency) VALUES (?,?)", (escrow_id, currency))
        _move(db, "hold:" + hold_id, payer_id, escrow_id, amount_minor)
        db.execute("INSERT INTO escrow_holds VALUES (?,?,?,?,?,?,?,?)",
                   (hold_id, payer_id, beneficiary_id, escrow_id,
                    amount_minor, currency, expires_at, "held"))
        return "held"
    return _run(db, action)


def _settle(db, hold_id, caller_id, *, destination, now=None):
    _id(hold_id)
    now = int(time.time()) if now is None else now

    def action():
        row = db.execute("SELECT payer_id,beneficiary_id,escrow_account,"
                         "amount_minor,expires_at,status FROM escrow_holds WHERE hold_id=?",
                         (hold_id,)).fetchone()
        if row is None:
            raise ValueError("unknown hold")
        payer, beneficiary, escrow_account, amount, expiry, status = row
        if caller_id != payer:
            raise PermissionError("only payer may authorize escrow settlement")
        target_status = "released" if destination == "beneficiary" else "refunded"
        if status == target_status:
            return "already_" + status
        if status != "held":
            raise ValueError("hold already settled")
        if destination == "beneficiary" and now >= expiry:
            raise ValueError("expired hold cannot be released")
        recipient = beneficiary if destination == "beneficiary" else payer
        ledger_db.require_external_account(payer)
        ledger_db.require_external_account(beneficiary)
        _amount(amount)
        if escrow_account != "escrow:" + hold_id or payer == beneficiary:
            raise ValueError("invalid escrow parties")
        funding = "hold:" + hold_id
        payload = json.dumps([funding, payer, escrow_account, amount], separators=(",", ":"))
        event = db.execute("SELECT digest FROM events WHERE event_id=?", (funding,)).fetchone()
        if event != (hashlib.sha256(payload.encode()).hexdigest(),):
            raise ValueError("missing or inconsistent escrow funding event")
        legs = db.execute(
            "SELECT entry_id,account_id,amount_minor,event_id FROM entries "
            "WHERE event_id=? OR account_id=? ORDER BY amount_minor",
            (funding, escrow_account)).fetchall()
        if legs != [(funding + ":debit", payer, -amount, funding),
                    (funding + ":credit", escrow_account, amount, funding)]:
            raise ValueError("unexpected escrow history")
        _move(db, target_status + ":" + hold_id, escrow_account, recipient, amount)
        db.execute("UPDATE escrow_holds SET status=? WHERE hold_id=?", (target_status, hold_id))
        return target_status
    return _run(db, action)


def release(db, hold_id, caller_id, *, now=None):
    return _settle(db, hold_id, caller_id, destination="beneficiary", now=now)


def refund(db, hold_id, caller_id, *, now=None):
    return _settle(db, hold_id, caller_id, destination="payer", now=now)


def timeout_hold(db, hold_id, *, now=None):
    now = int(time.time()) if now is None else now
    row = db.execute("SELECT payer_id,expires_at FROM escrow_holds WHERE hold_id=?",
                     (hold_id,)).fetchone()
    if row is None:
        raise ValueError("unknown hold")
    if now < row[1]:
        raise ValueError("hold not expired")
    return refund(db, hold_id, row[0], now=now)


def mock_payment(db, payment_id, direction, account_id, amount_minor, currency):
    ledger_db.require_external_account(account_id)
    _id(payment_id)
    _amount(amount_minor)
    _currency(currency)
    if direction not in ("inbound", "outbound"):
        raise ValueError("invalid mock payment direction")

    def action():
        if _account_currency(db, account_id) != currency:
            raise ValueError("payment currency mismatch")
        row = db.execute("SELECT direction,account_id,amount_minor,currency,status "
                         "FROM bank_mock_payments WHERE payment_id=?", (payment_id,)).fetchone()
        if row:
            if row[:4] != (direction, account_id, amount_minor, currency):
                raise ValueError("conflicting mock payment identifier")
            return "already_" + row[4]
        db.execute("INSERT INTO bank_mock_payments(payment_id,direction,account_id,"
                   "amount_minor,currency,status) VALUES (?,?,?,?,?,'pending')",
                   (payment_id, direction, account_id, amount_minor, currency))
        return "pending"
    return _run(db, action)


def bank_webhook(db, payment_id, webhook_id, outcome):
    """Sandbox-only idempotent confirmation; never moves actual ledger money."""
    _id(payment_id)
    _id(webhook_id)
    if outcome not in ("confirmed", "rejected"):
        raise ValueError("invalid webhook outcome")

    def action():
        row = db.execute("SELECT status,webhook_id FROM bank_mock_payments "
                         "WHERE payment_id=?", (payment_id,)).fetchone()
        if row is None:
            raise ValueError("unknown mock payment")
        status, old_webhook = row
        linked = db.execute("SELECT intent_id FROM qr_intents WHERE payment_id=?",
                            (payment_id,)).fetchone()
        if linked:
            qr_scan(db, linked[0])
        if status != "pending":
            if (status, old_webhook) == (outcome, webhook_id):
                return "already_" + status
            raise ValueError("conflicting or replayed webhook")
        db.execute("UPDATE bank_mock_payments SET status=?,webhook_id=? "
                   "WHERE payment_id=?", (outcome, webhook_id, payment_id))
        if outcome == "confirmed":
            db.execute("UPDATE qr_intents SET status='confirmed' WHERE payment_id=?",
                       (payment_id,))
        else:
            # Rejected mock attempts may be replaced; never lock the QR intent.
            db.execute("UPDATE qr_intents SET payment_id=NULL "
                       "WHERE payment_id=? AND status='pending'", (payment_id,))
        return outcome
    return _run(db, action)


def _qr_payload(intent_id, account_id, amount_minor, currency):
    ledger_db.require_external_account(account_id)
    _id(intent_id)
    _amount(amount_minor)
    _currency(currency)
    return json.dumps({"version": 1, "intent_id": intent_id, "account_id": account_id,
                       "amount_minor": amount_minor, "currency": currency},
                      sort_keys=True, separators=(",", ":"))


def qr_create(db, intent_id, account_id, amount_minor, currency):
    payload = _qr_payload(intent_id, account_id, amount_minor, currency)

    def action():
        if _account_currency(db, account_id) != currency:
            raise ValueError("QR account currency mismatch")
        existing = db.execute("SELECT payload FROM qr_intents WHERE intent_id=?",
                              (intent_id,)).fetchone()
        if existing:
            if existing[0] != payload:
                raise ValueError("conflicting QR intent")
            return qr_scan(db, intent_id)["payload"]
        db.execute("INSERT INTO qr_intents(intent_id,account_id,amount_minor,currency,payload,status)"
                   " VALUES (?,?,?,?,?,'pending')",
                   (intent_id, account_id, amount_minor, currency, payload))
        return json.loads(payload)
    return _run(db, action)


_QR_ROWS = """
    SELECT q.intent_id,q.account_id,q.amount_minor,q.currency,q.payload,q.status,
           q.payment_id,a.currency,p.direction,p.account_id,p.amount_minor,
           p.currency,p.status,p.webhook_id
    FROM qr_intents q LEFT JOIN accounts a ON q.account_id=a.account_id
    LEFT JOIN bank_mock_payments p ON q.payment_id=p.payment_id
"""


def _checked_qr(row):
    intent, account, amount, currency, payload, status, payment, actual = row[:8]
    if actual != currency or payload != _qr_payload(intent, account, amount, currency):
        raise ValueError("QR payload or account mismatch")
    if payment is None:
        if status != "pending":
            raise ValueError("QR confirmation without payment")
    else:
        _id(payment)
        if (status not in ("pending", "confirmed") or
                row[8:13] != ("inbound", account, amount, currency, status) or
                (row[13] is None) != (status == "pending")):
            raise ValueError("QR payment mismatch")
        if status == "confirmed":
            _id(row[13])
    return {"payload": json.loads(payload), "status": status}


def qr_scan(db, intent_id):
    """Repeated scans are read-only and return identical canonical payload."""
    row = db.execute(_QR_ROWS + " WHERE q.intent_id=?", (_id(intent_id),)).fetchone()
    if not row:
        raise ValueError("unknown QR intent")
    return _checked_qr(row)


def qr_link_payment(db, intent_id, payment_id):
    _id(payment_id)
    def action():
        qr = db.execute(_QR_ROWS + " WHERE q.intent_id=?", (_id(intent_id),)).fetchone()
        payment = db.execute("SELECT direction,account_id,amount_minor,currency,status,webhook_id "
                             "FROM bank_mock_payments WHERE payment_id=?", (payment_id,)).fetchone()
        if qr is None or payment is None:
            raise ValueError("QR and mock payment must exist")
        _checked_qr(qr)
        if qr[6] == payment_id:
            return "already_linked"
        if qr[5] != "pending" or qr[6] is not None:
            raise ValueError("QR intent already used")
        if payment != ("inbound", qr[1], qr[2], qr[3], "pending", None):
            raise ValueError("QR mock payment mismatch")
        db.execute("UPDATE qr_intents SET payment_id=? WHERE intent_id=?",
                   (payment_id, intent_id))
        return "linked"
    return _run(db, action)


def reconcile_bank(db):
    # Keep payment and QR checks on the same snapshot, even inside a caller transaction.
    db.execute("SAVEPOINT bank_reconciliation")
    try:
        count, mismatches = db.execute("""
            SELECT COUNT(*), COUNT(CASE WHEN a.currency IS NOT p.currency
                OR (p.status='pending') != (p.webhook_id IS NULL)
                OR typeof(p.amount_minor)!='integer' OR substr(p.account_id,1,7)='escrow:'
                THEN 1 END)
            FROM bank_mock_payments p LEFT JOIN accounts a ON a.account_id=p.account_id
        """).fetchone()
        for row in db.execute(_QR_ROWS):
            try:
                _checked_qr(row)
            except ValueError:
                mismatches += 1
        return {"status": "matched" if not mismatches else "mismatch",
                "payment_count": count, "mismatches": mismatches}
    finally:
        db.execute("RELEASE bank_reconciliation")
