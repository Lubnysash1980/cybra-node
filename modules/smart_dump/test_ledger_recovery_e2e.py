"""Synthetic Ledger -> Binary Fix -> Smart Dump end-to-end regression."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from modules.smart_dump.binary_fix_recovery import verify_recovery
from modules.smart_dump.smart_dump import SmartDump


class LedgerRecoveryE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.baseline = root / "baseline.json"
        self.candidate = root / "restored.json"
        self.db = root / "checkpoints.sqlite"
        self.baseline.write_bytes(b'{"ledger":"synthetic","hold":"pending"}')
        self.candidate.write_bytes(self.baseline.read_bytes())
        self.sha = hashlib.sha256(self.baseline.read_bytes()).hexdigest()

    def test_verified_restore_and_idempotent_resync(self):
        report = verify_recovery(self.baseline, self.candidate, self.sha,
                                 [True, True], ["restore", "sync"])
        self.assertEqual(report.status, "verified_sandbox_only")
        dump = SmartDump(self.db)
        first = dump.record("LEDGER-E2E", "restore", "detected", 1)
        again = SmartDump(self.db).record("LEDGER-E2E", "restore", "detected", 1)
        self.assertEqual(first, again)
        self.assertEqual(len(dump.history("LEDGER-E2E")), 1)

    def test_corrupt_restore_blocks_checkpoint(self):
        self.candidate.write_bytes(b'{"ledger":"corrupt"}')
        with self.assertRaisesRegex(ValueError, "candidate differs"):
            verify_recovery(self.baseline, self.candidate, self.sha,
                            [True], ["restore"])
        self.assertFalse(self.db.exists())

    def test_duplicate_sync_blocks_checkpoint(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            verify_recovery(self.baseline, self.candidate, self.sha,
                            [True], ["sync", "sync"])
        self.assertFalse(self.db.exists())

    def test_failed_regression_blocks_checkpoint(self):
        with self.assertRaisesRegex(ValueError, "not all green"):
            verify_recovery(self.baseline, self.candidate, self.sha,
                            [True, False], ["restore"])
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
