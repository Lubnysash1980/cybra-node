"""Synthetic integrity checks for the actual CYBRA dump/restore guard."""
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE = ROOT / "bin/cybra_dump_integrity.py"
spec = importlib.util.spec_from_file_location("dump_integrity", MODULE)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

class DumpIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "dump"
        self.root.mkdir()
        (self.root / "pm2.dump").write_bytes(b"synthetic-only")
        state = self.root / "state"
        state.mkdir()
        (state / "manifest.json").write_text('{"test":true}')

    def test_unreadable_directory_blocks_manifest_and_verification(self):
        from unittest.mock import patch
        def broken_walk(*args, **kwargs):
            kwargs["onerror"](PermissionError("unreadable directory"))
        guard.create(self.root)
        with patch.object(guard.os, "walk", side_effect=broken_walk):
            with self.assertRaises(PermissionError):
                guard.verify(self.root)
            (self.root / guard.MANIFEST).unlink()
            with self.assertRaises(PermissionError):
                guard.create(self.root)
        self.assertFalse((self.root / guard.MANIFEST).exists())

    def test_valid_dump(self):
        guard.create(self.root)
        self.assertEqual(guard.verify(self.root)["algorithm"], "sha256")

    def test_modified_file_rejected(self):
        guard.create(self.root)
        (self.root / "pm2.dump").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            guard.verify(self.root)

    def test_extra_file_rejected(self):
        guard.create(self.root)
        (self.root / "extra").write_text("unexpected")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            guard.verify(self.root)

    def test_missing_manifest_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            guard.verify(self.root)

    def test_symlink_rejected(self):
        (self.root / "link").symlink_to(self.root / "pm2.dump")
        with self.assertRaisesRegex(ValueError, "symlink"):
            guard.create(self.root)

    def test_no_overwrite_baseline(self):
        guard.create(self.root)
        with self.assertRaisesRegex(ValueError, "already exists"):
            guard.create(self.root)

    def test_removed_file_rejected(self):
        guard.create(self.root)
        (self.root / "pm2.dump").unlink()
        with self.assertRaisesRegex(ValueError, "mismatch"):
            guard.verify(self.root)

    def test_nested_symlink_rejected_after_manifest(self):
        guard.create(self.root)
        (self.root / "state" / "unsafe").symlink_to(self.root / "pm2.dump")
        with self.assertRaisesRegex(ValueError, "symlink"):
            guard.verify(self.root)

    def test_invalid_manifest_metadata_rejected(self):
        import json
        guard.create(self.root)
        manifest = self.root / guard.MANIFEST
        data = json.loads(manifest.read_text())
        data["algorithm"] = "md5"
        manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "invalid integrity"):
            guard.verify(self.root)

    def test_manifest_symlink_rejected(self):
        guard.create(self.root)
        manifest = self.root / guard.MANIFEST
        saved = self.root.parent / "manifest-copy.json"
        manifest.rename(saved)
        manifest.symlink_to(saved)
        with self.assertRaisesRegex(ValueError, "unsafe integrity"):
            guard.verify(self.root)

    def test_corruption_blocks_restore_before_pm2(self):
        import subprocess
        guard.create(self.root)
        (self.root / "pm2.dump").write_bytes(b"corrupt")
        result = subprocess.run(
            ["python3", str(MODULE), "verify", str(self.root)],
            capture_output=True, text=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dump integrity check failed", result.stderr)

    def test_trusted_digest_matches(self):
        guard.create(self.root)
        expected = guard.digest(self.root / guard.MANIFEST)
        self.assertEqual(guard.verify(self.root, expected)["format"], 1)

    def test_rewritten_manifest_and_payload_rejected_by_trusted_digest(self):
        guard.create(self.root)
        expected = guard.digest(self.root / guard.MANIFEST)
        (self.root / "pm2.dump").write_bytes(b"rewritten")
        (self.root / guard.MANIFEST).unlink()
        guard.create(self.root)
        # Internal hashes now match, but the independent baseline must reject it.
        self.assertEqual(guard.verify(self.root)["format"], 1)
        with self.assertRaisesRegex(ValueError, "trusted manifest digest mismatch"):
            guard.verify(self.root, expected)

    def test_invalid_trusted_digest_rejected(self):
        guard.create(self.root)
        with self.assertRaisesRegex(ValueError, "invalid trusted"):
            guard.verify(self.root, "not-a-sha256")

    def test_restore_gate_precedes_pm2_kill(self):
        body = (ROOT / "bin/cybra_autorestore.sh").read_text()
        self.assertLess(body.index('cybra_dump_integrity.py" verify'),
                        body.index('pgrep -f "PM2.*God Daemon"'))

    def test_backup_gate_precedes_archive(self):
        body = (ROOT / "bin/cybra_dump.sh").read_text()
        self.assertLess(body.index('cybra_dump_integrity.py" create'),
                        body.index('tar czf "dump_$TS.tar.gz"'))


    def test_synthetic_rollback_restores_verified_baseline(self):
        """Simulate rollback with copies only; never touch PM2 or live state."""
        import shutil
        baseline = pathlib.Path(self.tmp.name) / "trusted-baseline"
        shutil.copytree(self.root, baseline)
        guard.create(baseline)
        trusted = guard.digest(baseline / guard.MANIFEST)
        (self.root / "pm2.dump").write_bytes(b"broken-synthetic-state")
        # Binary Smart Dump fix gate: verify before accepting the rollback copy.
        guard.verify(baseline, trusted)
        staged = pathlib.Path(self.tmp.name) / "rollback-staged"
        shutil.copytree(baseline, staged)
        guard.verify(staged, trusted)
        self.assertEqual((staged / "pm2.dump").read_bytes(), b"synthetic-only")
        self.assertEqual((self.root / "pm2.dump").read_bytes(), b"broken-synthetic-state")

    def test_synthetic_rollback_rejects_corrupt_baseline_without_mutation(self):
        """A damaged Smart Dump must not replace the current sandbox state."""
        import shutil
        baseline = pathlib.Path(self.tmp.name) / "trusted-baseline"
        shutil.copytree(self.root, baseline)
        guard.create(baseline)
        trusted = guard.digest(baseline / guard.MANIFEST)
        (baseline / "pm2.dump").write_bytes(b"tampered")
        current = (self.root / "pm2.dump").read_bytes()
        with self.assertRaisesRegex(ValueError, "mismatch"):
            guard.verify(baseline, trusted)
        self.assertEqual((self.root / "pm2.dump").read_bytes(), current)

if __name__ == "__main__":
    unittest.main()
