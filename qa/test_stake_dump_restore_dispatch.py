"""Isolated contract tests for Stake Dump restore dispatch; no PM2 or real data."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DISPATCH = ROOT / "bin/cybra_restore_component.sh"
WRAPPER = ROOT / "modules/stakeawtodump/bin/restore.sh"

class RestoreDispatchTests(unittest.TestCase):
    def test_restore_dependencies_exist(self):
        self.assertTrue(DISPATCH.is_file(), "restore dispatcher missing")
        self.assertTrue(WRAPPER.is_file(), "Stake Dump restore wrapper missing")
        self.assertTrue((ROOT / "bin/cybra_autorestore.sh").is_file(), "autorestore missing")

    def test_dispatch_forwards_target_without_running_real_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            bindir = home / "CYBRA/bin"
            bindir.mkdir(parents=True)
            log = home / "arguments.txt"
            stub = bindir / "cybra_autorestore.sh"
            stub.write_text('#!/bin/sh\nfor arg in "$@"; do printf "%s\\n" "$arg"; done > "$TEST_RESTORE_LOG"\n')
            stub.chmod(0o700)
            env = {**os.environ, "HOME": str(home), "TEST_RESTORE_LOG": str(log)}
            for arg, expected in [(None, []), ("ledger", ["ledger"])]:
                command = ["bash", str(DISPATCH)] + ([] if arg is None else [arg])
                proc = subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(log.read_text().splitlines(), expected)

    def test_stake_wrapper_default_and_explicit_target(self):
        """Exercise the real wrapper and dispatcher with a harmless restore stub."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            bindir = home / "CYBRA/bin"
            bindir.mkdir(parents=True)
            log = home / "arguments.txt"
            stub = bindir / "cybra_autorestore.sh"
            stub.write_text('#!/bin/sh\nfor arg in "$@"; do printf "%s\\n" "$arg"; done > "$TEST_RESTORE_LOG"\n')
            stub.chmod(0o700)
            env = {**os.environ, "HOME": str(home), "TEST_RESTORE_LOG": str(log)}
            for args, expected in [([], []), (["ledger"], ["ledger"])]:
                proc = subprocess.run(
                    ["bash", str(WRAPPER), *args],
                    env=env, capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(log.read_text().splitlines(), expected)

if __name__ == "__main__":
    unittest.main()
