import hashlib
import tempfile
import unittest
from pathlib import Path

from modules.smart_dump.ledger_atomic_sandbox import restore_sandbox


class LedgerAtomicSandboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.source = root / "snapshot.json"
        self.destination = root / "restored.json"
        self.source.write_bytes(b'{"synthetic":true,"balance":0}')
        self.sha = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def restore(self, **changes):
        args = dict(snapshot=self.source, destination=self.destination,
                    trusted_sha256=self.sha, regression_results=[True],
                    sync_ids=["ledger", "cybra"])
        args.update(changes)
        return restore_sandbox(**args)

    def test_atomic_publish_verified_snapshot(self):
        report = self.restore()
        self.assertEqual(report.status, "verified_sandbox_only")
        self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())

    def test_corrupt_source_never_publishes(self):
        self.source.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "baseline integrity"):
            self.restore()
        self.assertFalse(self.destination.exists())

    def test_failed_regression_never_publishes(self):
        with self.assertRaisesRegex(ValueError, "not all green"):
            self.restore(regression_results=[False])
        self.assertFalse(self.destination.exists())

    def test_duplicate_sync_never_publishes(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.restore(sync_ids=["ledger", "ledger"])
        self.assertFalse(self.destination.exists())

    def test_existing_destination_never_overwritten(self):
        self.destination.write_bytes(b"keep existing")
        with self.assertRaisesRegex(ValueError, "destination already exists"):
            self.restore()
        self.assertEqual(self.destination.read_bytes(), b"keep existing")

    def test_second_restore_is_blocked_without_mutation(self):
        self.restore()
        with self.assertRaisesRegex(ValueError, "destination already exists"):
            self.restore()
        self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())

    def test_atomic_link_failure_cleans_temporary_file(self):
        from unittest.mock import patch
        with patch("modules.smart_dump.ledger_atomic_sandbox.publish_noreplace",
                   side_effect=OSError("synthetic disk failure")):
            with self.assertRaisesRegex(OSError, "synthetic disk failure"):
                self.restore()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.source.parent.glob(".cybra-restore-*")), [])

    def test_candidate_verification_failure_cleans_temporary_file(self):
        from unittest.mock import patch
        with patch("modules.smart_dump.ledger_atomic_sandbox.verify_recovery",
                   side_effect=ValueError("synthetic verification failure")):
            with self.assertRaisesRegex(ValueError, "synthetic verification failure"):
                self.restore()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.source.parent.glob(".cybra-restore-*")), [])

    def test_reject_symlink_source(self):
        link = self.source.parent / "snapshot-link.json"
        link.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, "snapshot must be"):
            self.restore(snapshot=link)
        self.assertFalse(self.destination.exists())

    def test_published_integrity_mismatch_removes_destination(self):
        from unittest.mock import patch
        from ledger.base.atomic_publish import publish_noreplace as real_link

        def corrupt_after_link(src, dst):
            real_link(src, dst)
            Path(dst).write_bytes(b"synthetic corruption after publish")

        with patch("modules.smart_dump.ledger_atomic_sandbox.publish_noreplace",
                   side_effect=corrupt_after_link):
            with self.assertRaisesRegex(ValueError, "published snapshot integrity mismatch"):
                self.restore()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.source.parent.glob(".cybra-restore-*")), [])

    def test_published_read_failure_removes_destination(self):
        from unittest.mock import patch
        real_read = Path.read_bytes

        def fail_published_read(path):
            if path == self.destination:
                raise OSError("synthetic published read failure")
            return real_read(path)

        with patch.object(Path, "read_bytes", fail_published_read):
            with self.assertRaisesRegex(OSError, "synthetic published read failure"):
                self.restore()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.source.parent.glob(".cybra-restore-*")), [])

    def test_unwritable_destination_parent_rejected(self):
        missing_parent = self.source.parent / "absent" / "restore.json"
        with self.assertRaisesRegex(ValueError, "destination parent missing"):
            self.restore(destination=missing_parent)
        self.assertFalse(missing_parent.exists())

    def test_symlink_destination_rejected_without_mutating_target(self):
        target = self.source.parent / "existing-target.json"
        target.write_bytes(b"preserve target")
        self.destination.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "destination already exists"):
            self.restore()
        self.assertEqual(target.read_bytes(), b"preserve target")

    def test_bad_digest_never_publishes(self):
        with self.assertRaisesRegex(ValueError, "baseline integrity"):
            self.restore(trusted_sha256="0" * 64)
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.source.parent.glob(".cybra-restore-*")), [])

    def test_missing_source_rejected(self):
        self.source.unlink()
        with self.assertRaisesRegex(ValueError, "snapshot must be"):
            self.restore()
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
