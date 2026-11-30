import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "bin" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

absolute = load("cybra-absolute-state")
evo = load("cybra-evo-safe")

class LegacyRepairTests(unittest.TestCase):
    def test_manifest_report_never_claims_runtime(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "readiness").mkdir()
            path = root / "readiness/true100_manifest.json"
            items = [{"id": "a", "required": True, "status": "verified", "evidence": ["CI"]},
                     {"id": "b", "required": True, "status": "partial"}]
            path.write_text(json.dumps({"workstreams": [{"items": items}]}))
            result = absolute.report(root)
            self.assertEqual(result["score"], 50)
            self.assertFalse(result["true100"])
            self.assertFalse(result["runtime_verified"])
            self.assertEqual(result["blockers"], ["b"])
            self.assertEqual(evo.report(root)["status"], "blocked_baseline")
            self.assertEqual(list(root.iterdir()), [root / "readiness"])

    def test_missing_manifest_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(absolute.report(Path(d))["score"])

    def test_three_percentage_point_threshold(self):
        baseline = {"metric": evo.METRIC, "score": 50, "required": 100, "commit": "a"*40}
        for score, status in [(47, "review_regression"), (53, "review_progress"), (50, "within_threshold")]:
            result = evo.compare({"metric": evo.METRIC, "score": score, "required": 100}, baseline)
            self.assertEqual(result["status"], status)
            self.assertFalse(result["automatic_rollback"])
            self.assertFalse(result["automatic_commit"])

    def test_incompatible_or_untrusted_baseline_blocks(self):
        current = {"metric": evo.METRIC, "score": 50, "required": 100}
        for baseline in (None, {"metric": evo.METRIC, "score": 100, "commit": "HEAD"},
                         {"metric": evo.METRIC, "score": 50, "required": 99, "commit": "a"*40}):
            self.assertEqual(evo.compare(current, baseline)["status"], "blocked_baseline")

if __name__ == "__main__":
    unittest.main()
