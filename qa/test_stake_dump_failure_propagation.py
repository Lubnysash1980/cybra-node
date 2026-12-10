"""Check Stake Dump never claims success when any stage fails."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "modules/stakeawtodump/bin/dump.sh"

class StakeDumpFailureTests(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["bash", "-n", str(SCRIPT)], check=True)

    def test_fail_fast_is_enabled(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail", source)
        self.assertLess(source.index('cybra_dump_components.sh'), source.index('cybra_dump.sh'))
        self.assertLess(source.index('cybra_dump.sh'), source.index('status.sh'))
        self.assertLess(source.index('status.sh'), source.index('echo "dump done"'))

if __name__ == "__main__":
    unittest.main()
