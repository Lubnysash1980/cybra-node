import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
SPEC = importlib.util.spec_from_file_location("cybra_evolve", HERE / "evolve.py")
evolve = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evolve)
import metrics

class EvolveSafetyTests(unittest.TestCase):
    def test_default_auto_act_is_off(self):
        self.assertFalse(evolve.DEFAULT_CFG["auto_act"])

    def test_missing_baseline_does_not_auto_initialize(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.json"
            log = Path(tmp) / "log.jsonl"
            healthy = {"tests_success_rate":100, "chain_broken":0,
                       "signatures_invalid":0, "executions_corrupted":0}
            with patch.object(evolve, "BASE", base), patch.object(evolve, "LOG", log), \
                 patch.object(metrics, "collect", return_value=healthy), \
                 patch.object(metrics, "save"), patch.object(metrics, "history", return_value=[]), \
                 patch.dict(os.environ, {}, clear=True):
                result = evolve.cycle(dry_run=False, verbose=False)
            self.assertFalse(result["ok"])
            self.assertEqual(result["phase"], "baseline_missing")
            self.assertFalse(base.exists())

    def test_candidate_baseline_can_be_computed_without_persisting(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.json"
            with patch.object(evolve, "BASE", base), patch.object(evolve, "save_baseline") as save:
                result = evolve.update_baseline({"tests_success_rate":100}, [], persist=False)
            self.assertEqual(result["metrics"]["tests_success_rate"], 100)
            save.assert_not_called()
            self.assertFalse(base.exists())

if __name__ == "__main__":
    unittest.main()
