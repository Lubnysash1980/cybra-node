"""Read-only interface contract tests for the actual stakeawtodump shell entrypoints.

These tests do not execute Termux, PM2, cron, backup, or restore commands.
They are a safety gate, not proof of Binary Smart Dump compatibility.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DUMP = ROOT / "modules/stakeawtodump/bin/dump.sh"
RESTORE = ROOT / "modules/stakeawtodump/bin/restore.sh"
COMPONENT = ROOT / "bin/cybra_restore_component.sh"
BACKUP = ROOT / "bin/cybra_dump.sh"

class StakeDumpInterfaceTests(unittest.TestCase):
    def test_dump_entrypoint_delegates_to_repository_scripts(self):
        body = DUMP.read_text(encoding="utf-8")
        self.assertIn('cybra_dump_components.sh', body)
        self.assertIn('cybra_dump.sh', body)
        self.assertTrue(BACKUP.is_file())

    def test_restore_entrypoint_delegates_to_component(self):
        body = RESTORE.read_text(encoding="utf-8")
        self.assertIn('cybra_restore_component.sh', body)
        self.assertTrue(COMPONENT.is_file())
        self.assertIn('cybra_autorestore.sh', COMPONENT.read_text(encoding="utf-8"))

    def test_backup_manifest_and_sha256_gate(self):
        body = BACKUP.read_text(encoding="utf-8")
        self.assertIn('"score"', body)
        self.assertIn('"portable"', body)
        self.assertIn('cybra_dump_integrity.py" create', body)
        self.assertLess(body.index('cybra_dump_integrity.py" create'), body.index('tar czf "dump_$TS.tar.gz"'))
        self.assertTrue((ROOT / "bin/cybra_dump_integrity.py").is_file())

    def test_restore_requires_isolated_runtime_gate(self):
        # Do not execute these scripts in GitHub Actions: they target a user's
        # Termux home and can mutate PM2 state and backup directories.
        body = COMPONENT.read_text(encoding="utf-8")
        self.assertIn('CYBRA="${CYBRA_ROOT:-$HOME/CYBRA}"', body)
        self.assertIn('exec bash "$CYBRA/bin/cybra_autorestore.sh"', body)

if __name__ == "__main__":
    unittest.main()
