"""Real SQLite backup -> isolated recovery using existing NEURO and Binary Fix."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ledger_db
import ledger_contracts
import ledger_storage
import verify_ledger_contracts
import ledger_recovery
import verify_ledger_db
from modules.smart_dump.smart_dump import SmartDump

HERE = Path(__file__).resolve().parent


class RecoveryRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.original = self.root / "original.sqlite"
        self.snapshot = self.root / "trusted.sqlite"
        self.damaged = self.root / "damaged.sqlite"
        self.candidate = self.root / "recovered.sqlite"
        self.checkpoints = self.root / "dump.sqlite"
        with closing(ledger_db.connect(self.original)) as db:
            ledger_db.initialize(db)
            ledger_db.create_account(db, "alice", "UAH")
            ledger_db.create_account(db, "bob", "UAH")
        self.assertEqual(verify_ledger_db.verify(self.original)["status"], "verified")
        self.report = ledger_storage.snapshot(self.original, self.snapshot)
        self.pin = self.report["sha256"]
        self.damaged.write_bytes(b"invalid SQLite data, not a backup")
        self.assertEqual(verify_ledger_db.verify(self.snapshot)["status"], "verified")

    def rehearse(self, **kwargs):
        args = dict(trusted_snapshot=self.snapshot, expected_sha256=self.pin,
                    observed_failure=self.damaged, destination=self.candidate,
                    checkpoint_db=self.checkpoints, task_id="LEDGER-RECOVERY")
        args.update(kwargs)
        return ledger_recovery.rehearse(**args)

    def test_original_neuro_binary_fix_restore_and_verified_checkpoint(self):
        damaged_before = self.damaged.read_bytes()
        source_before = self.snapshot.read_bytes()
        report = self.rehearse()
        self.assertEqual(report["status"], "staged_sandbox_only")
        self.assertEqual(report["neuro"], "neuro_repair_candidate")
        self.assertEqual(report["binary_fix"], "verified_sandbox_only")
        self.assertEqual(report["independent_checks_passed"], 4)
        self.assertEqual(report["contract_scope"], "base_only")
        self.assertEqual(self.candidate.read_bytes(), source_before)
        self.assertEqual(self.damaged.read_bytes(), damaged_before)
        self.assertEqual(self.snapshot.read_bytes(), source_before)
        self.assertEqual(verify_ledger_db.verify(self.candidate)["status"], "verified")
        with closing(sqlite3.connect(self.candidate)) as db:
            self.assertEqual(db.execute("SELECT account_id FROM accounts ORDER BY account_id").fetchall(),
                             [("alice",), ("bob",)])
        journal = SmartDump(self.checkpoints)
        history = journal.history("LEDGER-RECOVERY")
        self.assertEqual([x["state"] for x in history],
                         ["detected", "reproduced", "candidate_verified", "staged"])
        self.assertFalse(report["automatic_live_replace"])
        self.assertEqual(report["approval"], "required")

    def test_pin_mismatch_rejects_without_mutating_any_artifact(self):
        bad = "0" * 64
        with self.assertRaisesRegex(ValueError, "trusted snapshot checksum"):
            self.rehearse(expected_sha256=bad)
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())
        self.assertEqual(self.damaged.read_bytes(), b"invalid SQLite data, not a backup")

    def test_tampered_trusted_snapshot_rejected(self):
        self.snapshot.write_bytes(b"tampered trusted snapshot")
        with self.assertRaisesRegex(ValueError, "trusted snapshot checksum"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())

    def test_invalid_non_sqlite_pinned_backup_rejected(self):
        bad = self.root / "non-sqlite"
        bad.write_bytes(b"not a database")
        with self.assertRaisesRegex(ValueError, "trusted snapshot failed"):
            self.rehearse(trusted_snapshot=bad,
                         expected_sha256=hashlib.sha256(bad.read_bytes()).hexdigest())
        self.assertFalse(self.candidate.exists())

    def test_existing_destination_is_untouched(self):
        self.candidate.write_text("sentinel")
        with self.assertRaises(FileExistsError):
            self.rehearse()
        self.assertEqual(self.candidate.read_text(), "sentinel")
        self.assertFalse(self.checkpoints.exists())

    def test_equal_input_is_not_a_repair(self):
        self.damaged.write_bytes(self.snapshot.read_bytes())
        with self.assertRaisesRegex(ValueError, "no recovery needed"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())

    def test_neuro_retry_budget_blocks_without_restoration(self):
        with self.assertRaisesRegex(ValueError, "NEURO did not permit"):
            self.rehearse(attempt=4)
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())

    def test_binary_gate_rejection_rolls_back_isolated_candidate(self):
        original = ledger_storage.restore
        def inject_tamper(src, dst):
            result = original(src, dst)
            Path(dst).write_bytes(b"corrupted after restore")
            return result
        with patch.object(ledger_recovery.ledger_storage, "restore", inject_tamper):
            with self.assertRaisesRegex(ValueError, "digest mismatches"):
                self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertEqual(hashlib.sha256(self.snapshot.read_bytes()).hexdigest(), self.pin)
        self.assertEqual(verify_ledger_db.verify(self.original)["status"], "verified")
        self.assertEqual([r["state"] for r in SmartDump(self.checkpoints).history("LEDGER-RECOVERY")],
                         ["detected", "reproduced", "rolled_back"])

    def test_cli_isolated_restore_and_repeat_does_not_overwrite(self):
        args = [sys.executable, str(HERE / "ledger_recovery.py"),
                str(self.snapshot), self.pin, str(self.damaged),
                str(self.candidate), str(self.checkpoints)]
        p = subprocess.run(args, capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["status"], "staged_sandbox_only")
        self.assertEqual(verify_ledger_db.verify(self.candidate)["status"], "verified")
        p2 = subprocess.run(args, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(p2.returncode, 0)
        self.assertIn("already exists", p2.stderr)
        self.assertEqual(self.candidate.read_bytes(), self.snapshot.read_bytes())

    def rebuild_snapshot(self):
        # Pin a newly created SQLite backup. This PIN is a trusted test fixture,
        # NOT a production acceptance signature or live custody authorization.
        self.snapshot.unlink()
        self.report = ledger_storage.snapshot(self.original, self.snapshot)
        self.pin = self.report["sha256"]

    def test_extended_contract_snapshot_roundtrip_preserves_qr_and_webhook(self):
        with closing(ledger_db.connect(self.original)) as db:
            ledger_contracts.initialize_contracts(db)
            self.assertEqual(ledger_contracts.mock_payment(
                db, "bank1", "inbound", "alice", 125, "UAH"), "pending")
            self.assertEqual(ledger_contracts.qr_create(
                db, "qr1", "alice", 125, "UAH")["amount_minor"], 125)
            self.assertEqual(ledger_contracts.qr_link_payment(
                db, "qr1", "bank1"), "linked")
            self.assertEqual(ledger_contracts.bank_webhook(
                db, "bank1", "webhook1", "confirmed"), "confirmed")
        self.rebuild_snapshot()
        baseline = verify_ledger_contracts.verify(self.snapshot)
        self.assertEqual(baseline["status"], "verified")
        report = self.rehearse()
        self.assertEqual(report["contract_scope"], "sandbox_contracts_only")
        self.assertEqual(report["independent_checks_passed"], 4)
        self.assertEqual(verify_ledger_contracts.verify(self.candidate), baseline)
        with closing(sqlite3.connect(self.candidate.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(ledger_db.audit(db)["status"], "verified")  # mock events are not entries
        with closing(sqlite3.connect(self.candidate)) as db:
            self.assertEqual(db.execute("SELECT status FROM qr_intents WHERE intent_id='qr1'").fetchone()[0],
                             "confirmed")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 0)
        self.assertEqual(self.snapshot.read_bytes(), self.candidate.read_bytes())

    def test_valid_pinned_snapshot_with_corrupt_qr_semantics_is_blocked(self):
        with closing(ledger_db.connect(self.original)) as db:
            ledger_contracts.initialize_contracts(db)
            ledger_contracts.qr_create(db, "qr1", "alice", 40, "UAH")
            # Manual direct-SQL corruption is deliberate test fault injection.
            db.execute("UPDATE qr_intents SET status='confirmed' WHERE intent_id='qr1'")
            db.commit()
        self.rebuild_snapshot()
        self.assertEqual(verify_ledger_db.verify(self.snapshot)["status"], "verified")
        self.assertEqual(verify_ledger_contracts.verify(self.snapshot)["status"], "failed")
        with self.assertRaisesRegex(ValueError, "Escrow/Bank Sandbox/QR integrity"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())

    def test_rehashed_snapshot_rejects_boolean_qr_amount(self):
        with closing(ledger_db.connect(self.original)) as db:
            ledger_contracts.initialize_contracts(db)
            ledger_contracts.qr_create(db, "qr1", "alice", 1, "UAH")
            db.execute("UPDATE qr_intents SET payload=replace(payload,?,?)",
                       ('"amount_minor":1', '"amount_minor":true'))
            db.commit()
        self.rebuild_snapshot()
        with self.assertRaisesRegex(ValueError, "Escrow/Bank Sandbox/QR integrity"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())

    def test_pinned_snapshot_with_partial_extension_is_blocked(self):
        with closing(ledger_db.connect(self.original)) as db:
            db.execute("CREATE TABLE qr_intents (intent_id TEXT PRIMARY KEY)")
            db.commit()
        self.rebuild_snapshot()
        self.assertEqual(verify_ledger_db.verify(self.snapshot)["status"], "verified")
        with self.assertRaisesRegex(ValueError, "incomplete Ledger contract extension"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())

    def test_corrupted_bank_reconciliation_rejected_even_when_sha_is_pinned(self):
        with closing(ledger_db.connect(self.original)) as db:
            ledger_contracts.initialize_contracts(db)
            ledger_contracts.mock_payment(db, "bank1", "inbound", "alice", 12, "UAH")
            ledger_contracts.qr_create(db, "qr1", "alice", 12, "UAH")
            ledger_contracts.qr_link_payment(db, "qr1", "bank1")
            # This invalidates the mock QR/payment association without breaking SQLite.
            db.execute("UPDATE bank_mock_payments SET amount_minor=13 WHERE payment_id='bank1'")
            db.commit()
        self.rebuild_snapshot()
        self.assertEqual(verify_ledger_db.verify(self.snapshot)["status"], "verified")
        self.assertEqual(verify_ledger_contracts.verify(self.snapshot)["status"], "failed")
        with self.assertRaisesRegex(ValueError, "Escrow/Bank Sandbox/QR integrity"):
            self.rehearse()
        self.assertFalse(self.candidate.exists())
        self.assertFalse(self.checkpoints.exists())


if __name__ == "__main__":
    unittest.main()
