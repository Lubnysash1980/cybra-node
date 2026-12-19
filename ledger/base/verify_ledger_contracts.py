#!/usr/bin/env python3
"""Independent read-only SQLite contracts verifier; imports no application code.

Only verifies sandbox contract semantics; does NOT approve a fixture reserve
with a negative balance or attest to any real bank/wallet settlement.
"""
import argparse
import hashlib
from contextlib import closing
import json
import re
import sqlite3
import sys
from pathlib import Path


def verify(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"accounts", "entries", "events", "escrow_holds",
                "bank_mock_payments", "qr_intents"} <= tables:
            return {"status": "failed", "errors": ["missing contract tables"]}
        errors = []
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            errors.append("SQLite integrity")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            errors.append("foreign keys")
        if db.execute("SELECT 1 FROM accounts a WHERE substr(a.account_id,1,7)='escrow:' "
                      "AND NOT EXISTS (SELECT 1 FROM escrow_holds h "
                      "WHERE h.escrow_account=a.account_id) LIMIT 1").fetchone():
            errors.append("orphan escrow account")
        for event, count, amount in db.execute(
            "SELECT event_id,COUNT(*),SUM(amount_minor) FROM entries GROUP BY event_id"):
            if count != 2 or amount != 0:
                errors.append("unbalanced ledger event: " + event)
        for (hold_id, payer, beneficiary, escrow, amount, currency, expiry, state) in db.execute(
            "SELECT * FROM escrow_holds"):
            if (escrow != "escrow:" + hold_id or payer == beneficiary
                    or payer.startswith("escrow:") or beneficiary.startswith("escrow:")):
                errors.append("escrow parties: " + hold_id)
            account = db.execute("SELECT currency FROM accounts WHERE account_id=?",
                                 (escrow,)).fetchone()
            if not account or account[0] != currency:
                errors.append("escrow account currency: " + hold_id)
            expected_balance = amount if state == "held" else 0
            balance = db.execute("SELECT COALESCE(SUM(amount_minor),0) "
                                 "FROM entries WHERE account_id=?", (escrow,)).fetchone()[0]
            if balance != expected_balance:
                errors.append("escrow balance: " + hold_id)
            events = db.execute(
                "SELECT event_id FROM events WHERE event_id IN (?,?,?)",
                ("hold:" + hold_id, "released:" + hold_id,
                 "refunded:" + hold_id)).fetchall()
            found = {x[0] for x in events}
            expected = {"hold:" + hold_id}
            if state in ("released", "refunded"):
                expected.add(state + ":" + hold_id)
            if found != expected:
                errors.append("escrow event set: " + hold_id)
            history = db.execute("SELECT event_id FROM entries WHERE account_id=?",
                                 (escrow,)).fetchall()
            if sorted(row[0] for row in history) != sorted(expected):
                errors.append("unexpected escrow history: " + hold_id)
            for event_id, debit, credit in (
                ("hold:" + hold_id, payer, escrow),
                ("released:" + hold_id, escrow, beneficiary),
                ("refunded:" + hold_id, escrow, payer)):
                if event_id not in expected:
                    continue
                payload = json.dumps([event_id, debit, credit, amount], separators=(",", ":"))
                digest = db.execute("SELECT digest FROM events WHERE event_id=?", (event_id,)).fetchone()
                if digest != (hashlib.sha256(payload.encode()).hexdigest(),):
                    errors.append("escrow event digest: " + event_id)
                legs = db.execute("SELECT account_id,amount_minor FROM entries "
                                  "WHERE event_id=? ORDER BY amount_minor",
                                  (event_id,)).fetchall()
                if legs != [(debit, -amount), (credit, amount)]:
                    errors.append("escrow ledger legs: " + event_id)
        # Sandbox records must not impersonate real Ledger settlement events.
        for payment_id, direction, account_id, amount, currency, state, webhook in db.execute(
            "SELECT * FROM bank_mock_payments"):
            acct = db.execute("SELECT currency FROM accounts WHERE account_id=?",
                              (account_id,)).fetchone()
            if not acct or acct[0] != currency:
                errors.append("bank account currency: " + payment_id)
            if (type(amount) is not int or amount <= 0 or account_id.startswith("escrow:")
                    or currency not in {"CYBRA", "UAH", "USD", "EUR"}):
                errors.append("bank payment fields: " + payment_id)
            if ((state == "pending") != (webhook is None) or
                    (webhook is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", webhook))):
                errors.append("bank webhook state: " + payment_id)
            if db.execute("SELECT 1 FROM events WHERE event_id=?",
                          ("bank:" + payment_id,)).fetchone():
                errors.append("mock payment caused ledger event: " + payment_id)
        for intent_id, account_id, amount, currency, payload, status, payment_id in db.execute(
            "SELECT * FROM qr_intents"):
            expected_payload = {"version": 1, "intent_id": intent_id,
                                "account_id": account_id, "amount_minor": amount,
                                "currency": currency}
            canonical = json.dumps(expected_payload, sort_keys=True, separators=(",", ":"))
            if (payload != canonical or type(amount) is not int or amount <= 0
                    or account_id.startswith("escrow:") or currency not in {"CYBRA", "UAH", "USD", "EUR"}):
                errors.append("QR payload: " + intent_id)
            acct = db.execute("SELECT currency FROM accounts WHERE account_id=?",
                              (account_id,)).fetchone()
            if not acct or acct[0] != currency:
                errors.append("QR currency: " + intent_id)
            if status == "confirmed" and payment_id is None:
                errors.append("QR confirmation without payment: " + intent_id)
            if payment_id is not None:
                payment = db.execute(
                    "SELECT direction,account_id,amount_minor,currency,status "
                    "FROM bank_mock_payments WHERE payment_id=?",
                    (payment_id,)).fetchone()
                if payment is None or payment[:4] != ("inbound", account_id, amount, currency):
                    errors.append("QR payment link: " + intent_id)
                elif status != payment[4]:
                    errors.append("QR confirmation mismatch: " + intent_id)
        return {
            "status": "verified" if not errors else "failed",
            "scope": "sandbox_contracts_only",
            "errors": errors,
            "escrows": db.execute("SELECT COUNT(*) FROM escrow_holds").fetchone()[0],
            "bank_mocks": db.execute("SELECT COUNT(*) FROM bank_mock_payments").fetchone()[0],
            "qr_intents": db.execute("SELECT COUNT(*) FROM qr_intents").fetchone()[0],
            "negative_balances": db.execute(
                "SELECT COUNT(*) FROM (SELECT account_id FROM entries "
                "GROUP BY account_id HAVING SUM(amount_minor)<0)").fetchone()[0],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    args = parser.parse_args()
    try:
        result = verify(args.database)
    except (OSError, sqlite3.DatabaseError) as exc:
        result = {"status": "failed", "errors": [str(exc)]}
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["status"] == "verified" else 1)
