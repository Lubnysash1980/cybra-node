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

    def test_assess_reports_plus_three_percent_improvement(self):
        baseline = {"metrics": {"tests_success_rate": 90.0}}
        result = evolve.assess({"tests_success_rate": 93.0}, baseline)
        self.assertEqual(len(result["improvements"]), 1)
        self.assertEqual(result["improvements"][0]["metric"], "tests_success_rate")
        self.assertEqual(result["regressions"], [])

    def test_assess_reports_three_percent_regression(self):
        baseline = {"metrics": {"stream_error_rate": 10.0}}
        result = evolve.assess({"stream_error_rate": 11.0}, baseline)
        self.assertEqual(result["improvements"], [])
        self.assertEqual(len(result["regressions"]), 1)
        self.assertEqual(result["regressions"][0]["kind"], "regression")

    def test_dry_run_never_invokes_completion_or_git_commit(self):
        import types
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.json"
            log = Path(tmp) / "log.jsonl"
            base.write_text('{"metrics":{"tests_success_rate":100},"count":1}', encoding="utf-8")
            completion = types.SimpleNamespace(run=lambda **kwargs: (_ for _ in ()).throw(AssertionError("completion ran")))
            metrics_git = types.SimpleNamespace(commit_snapshot=lambda *a, **k: (_ for _ in ()).throw(AssertionError("git commit ran")))
            healthy = {"tests_success_rate":100}
            with patch.object(evolve, "BASE", base), patch.object(evolve, "LOG", log), \
                 patch.object(metrics, "collect", return_value=healthy), \
                 patch.object(metrics, "save"), patch.object(metrics, "history", return_value=[]), \
                 patch.dict(sys.modules, {"completion": completion, "metrics_git": metrics_git}), \
                 patch.dict(os.environ, {}, clear=True):
                result = evolve.cycle(dry_run=True, verbose=False)
            self.assertFalse(result["mutations_enabled"])
            self.assertEqual(result["actions"], 0)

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
