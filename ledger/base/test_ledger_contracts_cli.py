#!/usr/bin/env python3
"""Subprocess-level real command / independent verifier integration checks."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

import ledger_db

HERE = Path(__file__).resolve().parent


class ContractCLITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "sandbox.sqlite3"
        self.run_cli("init")
        self.run_base("account", "payer", "UAH")

    def command(self, script, *args, success=True):
        process = subprocess.run(
            [sys.executable, str(HERE / script), str(self.db), *map(str, args)],
            text=True, capture_output=True, timeout=15)
        if success:
            self.assertEqual(process.returncode, 0, process.stderr)
            return json.loads(process.stdout)
        self.assertNotEqual(process.returncode, 0)
        return process.stderr

    def run_cli(self, *args, success=True):
        return self.command("ledger_contracts_cli.py", *args, success=success)

    def run_base(self, *args, success=True):
        return self.command("ledger_db.py", *args, success=success)

    def test_cli_repeat_init_and_independent_verifier(self):
        self.assertEqual(self.run_cli("init")["scope"], "local_sandbox")
        self.run_base("init")  # additive schema is permitted by base integrity gate
        self.assertEqual(self.run_cli("verify")["status"], "verified")
        self.assertEqual(self.run_cli("verify")["negative_balances"], 0)

    def test_cli_bank_mock_qr_payment_reconcile(self):
        self.assertEqual(self.run_cli("mock-payment", "payment1", "inbound",
                                       "payer", 50, "UAH")["status"], "pending")
        payload = self.run_cli("qr-create", "intent1", "payer", 50, "UAH")["payload"]
        self.assertEqual(payload["account_id"], "payer")
        self.assertEqual(self.run_cli("qr-link", "intent1", "payment1")["status"], "linked")
        self.assertEqual(self.run_cli("mock-webhook", "payment1", "webhook1",
                                       "confirmed")["status"], "confirmed")
        self.assertEqual(self.run_cli("mock-webhook", "payment1", "webhook1",
                                       "confirmed")["status"], "already_confirmed")
        self.assertEqual(self.run_cli("qr-scan", "intent1")["status"], "confirmed")
        self.assertEqual(self.run_cli("reconcile")["status"], "matched")
        self.assertEqual(self.run_cli("verify")["status"], "verified")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def test_cli_rejects_bad_payment_without_mutation(self):
        error = self.run_cli("mock-payment", "bad", "inbound", "payer", -10, "UAH",
                             success=False)
        self.assertIn("positive integer", error)
        self.assertEqual(self.run_cli("verify")["bank_mocks"], 0)
        self.assertEqual(self.run_cli("mock-payment", "ok", "outbound",
                                       "payer", 20, "UAH")["status"], "pending")
        error = self.run_cli("mock-payment", "ok", "outbound", "payer", 21, "UAH",
                             success=False)
        self.assertIn("conflicting", error)
        self.assertEqual(self.run_cli("verify")["status"], "verified")

    def test_cli_real_escrow_atomic_release_with_fixture(self):
        self.run_base("account", "reserve", "UAH")
        self.run_base("account", "beneficiary", "UAH")
        with closing(ledger_db.connect(self.db)) as db:
            with db:
                db.execute("INSERT INTO events(event_id,digest) VALUES ('fixture','fixture')")
                db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id)"
                               " VALUES (?,?,?,'fixture')",
                               [("fixture:debit","reserve",-1000),
                                ("fixture:credit","payer",1000)])
        expiry = int(time.time()) + 3600
        self.assertEqual(self.run_cli("hold", "h1", "payer", "beneficiary",
                                       100, expiry)["status"], "held")
        self.assertEqual(self.run_cli("release", "h1", "payer")["status"], "released")
        self.assertEqual(self.run_cli("release", "h1", "payer")["status"], "already_released")
        self.assertEqual(self.run_base("balance", "beneficiary")["balance_minor"], 100)
        result = self.run_cli("verify")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["negative_balances"], 1)  # Reject live readiness.

if __name__ == "__main__":
    unittest.main()
