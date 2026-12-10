"""Regression checks: scheduled autorestore must never kill PM2 or mutate state."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bin/cybra_autorestore.sh"

class RuntimeGuardTests(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash", "-n", str(SCRIPT)], check=True)

    def test_default_and_apply_mode_are_fail_closed(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('CYBRA_RESTORE_APPLY:-0', source)
        self.assertIn('exit 2', source)
        self.assertIn('DRY RUN: restore not applied', source)
        guard = source.index('if [ "${CYBRA_RESTORE_APPLY:-0}" != "1" ]')
        block = source.index('exit 2', guard)
        legacy = source.index('pgrep -f "PM2.*God Daemon"')
        self.assertLess(guard, block)
        self.assertLess(block, legacy)

if __name__ == "__main__":
    unittest.main()
