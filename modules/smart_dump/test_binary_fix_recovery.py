import hashlib
import tempfile
import unittest
from pathlib import Path
from modules.smart_dump.binary_fix_recovery import verify_recovery

class BinaryFixRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "baseline.bin"
        self.candidate = Path(self.tmp.name) / "candidate.bin"
        self.base.write_bytes(b"synthetic ledger checkpoint")
        self.candidate.write_bytes(self.base.read_bytes())
        self.sha = hashlib.sha256(self.base.read_bytes()).hexdigest()

    def run_gate(self, **changes):
        args = dict(baseline=self.base, candidate=self.candidate,
                    expected_sha256=self.sha, test_results=[True, True],
                    sync_events=["ledger", "cybra"])
        args.update(changes)
        return verify_recovery(**args)

    def test_verified_recovery(self):
        result = self.run_gate()
        self.assertEqual(result.status, "verified_sandbox_only")
        self.assertEqual(result.tests_passed, 2)
        self.assertEqual(result.sync_events, 2)

    def test_reject_corrupt_baseline(self):
        self.base.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "baseline integrity"):
            self.run_gate()

    def test_reject_corrupt_candidate(self):
        self.candidate.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "candidate differs"):
            self.run_gate()

    def test_reject_failed_tests(self):
        with self.assertRaisesRegex(ValueError, "not all green"):
            self.run_gate(test_results=[True, False])

    def test_reject_missing_tests(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            self.run_gate(test_results=[])

    def test_reject_duplicate_sync(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_gate(sync_events=["ledger", "ledger"])

    def test_reject_untrusted_digest(self):
        with self.assertRaisesRegex(ValueError, "baseline integrity"):
            self.run_gate(expected_sha256="0" * 64)

    def test_never_mutates_source_or_candidate(self):
        before = (self.base.read_bytes(), self.candidate.read_bytes())
        self.run_gate()
        self.assertEqual(before, (self.base.read_bytes(), self.candidate.read_bytes()))

if __name__ == "__main__":
    unittest.main()
