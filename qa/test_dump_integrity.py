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

    def test_restore_gate_precedes_pm2_kill(self):
        body = (ROOT / "bin/cybra_autorestore.sh").read_text()
        self.assertLess(body.index('cybra_dump_integrity.py" verify'),
                        body.index('pgrep -f "PM2.*God Daemon"'))

    def test_backup_gate_precedes_archive(self):
        body = (ROOT / "bin/cybra_dump.sh").read_text()
        self.assertLess(body.index('cybra_dump_integrity.py" create'),
                        body.index('tar czf "dump_$TS.tar.gz"'))

if __name__ == "__main__":
    unittest.main()
