#!/usr/bin/env python3
"""Real local SQLite command entry point for CYBRA Ledger contracts.

Bank mode is an OFFLINE MOCK and cannot send money or credit a balance.
Use ledger_db.py for base account creation; this CLI does not issue funds.
"""
import argparse
from contextlib import closing
import json
import sqlite3
import sys

import ledger_db
import ledger_contracts as service
import verify_ledger_contracts


def main(argv=None):
    parser = argparse.ArgumentParser(description="CYBRA local contracts / no live bank payments")
    parser.add_argument("database")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    h = commands.add_parser("hold")
    for key in ("hold_id", "payer", "beneficiary"):
        h.add_argument(key)
    h.add_argument("amount", type=int)
    h.add_argument("expiry", type=int)
    for action in ("release", "refund"):
        p = commands.add_parser(action)
        p.add_argument("hold_id")
        p.add_argument("caller")
    t = commands.add_parser("timeout")
    t.add_argument("hold_id")
    p = commands.add_parser("mock-payment")
    for key in ("payment_id", "direction", "account"):
        p.add_argument(key)
    p.add_argument("amount", type=int)
    p.add_argument("currency")
    p = commands.add_parser("mock-webhook")
    for key in ("payment_id", "webhook_id", "outcome"):
        p.add_argument(key)
    p = commands.add_parser("qr-create")
    p.add_argument("intent_id")
    p.add_argument("account")
    p.add_argument("amount", type=int)
    p.add_argument("currency")
    p = commands.add_parser("qr-scan")
    p.add_argument("intent_id")
    p = commands.add_parser("qr-link")
    p.add_argument("intent_id")
    p.add_argument("payment_id")
    commands.add_parser("reconcile")
    commands.add_parser("verify")
    args = parser.parse_args(argv)
    with closing(ledger_db.connect(args.database)) as db:
        if args.command == "init":
            service.initialize_contracts(db)
            result = {"status": "initialized", "scope": "local_sandbox"}
        elif args.command == "hold":
            result = {"status": service.hold(db, args.hold_id, args.payer,
                                             args.beneficiary, args.amount, args.expiry)}
        elif args.command == "release":
            result = {"status": service.release(db, args.hold_id, args.caller)}
        elif args.command == "refund":
            result = {"status": service.refund(db, args.hold_id, args.caller)}
        elif args.command == "timeout":
            result = {"status": service.timeout_hold(db, args.hold_id)}
        elif args.command == "mock-payment":
            result = {"status": service.mock_payment(db, args.payment_id, args.direction,
                                                    args.account, args.amount, args.currency)}
        elif args.command == "mock-webhook":
            result = {"status": service.bank_webhook(db, args.payment_id, args.webhook_id,
                                                    args.outcome)}
        elif args.command == "qr-create":
            result = {"status": "created",
                      "payload": service.qr_create(db, args.intent_id, args.account,
                                                  args.amount, args.currency)}
        elif args.command == "qr-scan":
            result = {"status": "scanned", **service.qr_scan(db, args.intent_id)}
        elif args.command == "qr-link":
            result = {"status": service.qr_link_payment(db, args.intent_id, args.payment_id)}
        elif args.command == "reconcile":
            result = service.reconcile_bank(db)
        else:
            result = verify_ledger_contracts.verify(args.database)
    print(json.dumps(result, sort_keys=True))
    return 0 if result.get("status") not in ("failed", "mismatch") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, PermissionError, sqlite3.Error) as error:
        print(json.dumps({"status": "error", "reason": str(error)}), file=sys.stderr)
        sys.exit(1)
