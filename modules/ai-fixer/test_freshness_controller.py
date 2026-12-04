import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CONTROLLER = ROOT / "bin/cybra_neuro_controller.py"
ROW = {"component_id": "module_405_task_engine", "status": "review_due"}

class TestFreshnessController(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = dict(os.environ, HOME=str(self.home), PM2_HOME=str(self.home / ".pm2"))

    def run_cmd(self, *args, rows=None):
        return subprocess.run([sys.executable, str(CONTROLLER), "freshness", *args],
                              input=json.dumps(rows).encode() if rows is not None else b"",
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env,
                              timeout=10, check=False)

    def test_explicit_stage_survives_restart(self):
        init = self.run_cmd("init")
        self.assertEqual(init.returncode, 0, init.stderr)
        first = self.run_cmd("stage", "0", rows=[ROW])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(json.loads(first.stdout)["new_proposals"]), 1)
        second = self.run_cmd("stage", "1", rows=[ROW])
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)["new_proposals"], [])
        state = self.run_cmd("status")
        self.assertEqual(json.loads(state.stdout)["version"], 2)
        self.assertEqual(list((self.home / "CYBRA/queue/parliament").iterdir()), [])

    def test_missing_or_stale_state_rejected(self):
        self.assertNotEqual(self.run_cmd("stage", "0", rows=[ROW]).returncode, 0)
        self.assertEqual(self.run_cmd("init").returncode, 0)
        self.assertEqual(self.run_cmd("stage", "0", rows=[ROW]).returncode, 0)
        self.assertNotEqual(self.run_cmd("stage", "0", rows=[]).returncode, 0)
        state = self.run_cmd("status")
        self.assertEqual(json.loads(state.stdout)["version"], 1)

    def test_bad_snapshot_cannot_advance(self):
        self.assertEqual(self.run_cmd("init").returncode, 0)
        self.assertNotEqual(self.run_cmd("stage", "0", rows=[{"component_id":"../bad","status":"review_due"}]).returncode, 0)
        self.assertEqual(json.loads(self.run_cmd("status").stdout)["version"], 0)

if __name__ == "__main__":
    unittest.main()
