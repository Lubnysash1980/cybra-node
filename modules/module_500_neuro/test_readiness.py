import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_readiness", HERE / "readiness.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

class ReadinessTests(unittest.TestCase):
    def test_unverified_required_item_blocks_true100(self):
        data = {"workstreams":[{"items":[
            {"id":"a","name":"A","status":"verified","priority":"P0","required":True,"acceptance":["test"],"evidence":["CI run"]},
            {"id":"b","name":"B","status":"partial","priority":"P0","required":True,"acceptance":["test"],"evidence":[]}
        ]}],"completion_rule":"all"}
        result = mod.calculate(data)
        self.assertFalse(result["true100"])
        self.assertEqual(result["readiness_percent"], 50.0)
        self.assertEqual(result["blockers"][0]["id"], "b")

    def test_verified_without_evidence_is_invalid(self):
        data = {"workstreams":[{"items":[
            {"id":"a","name":"A","status":"verified","priority":"P0","required":True,"acceptance":["test"],"evidence":[]}
        ]}],"completion_rule":"all"}
        result = mod.calculate(data)
        self.assertFalse(result["true100"])
        self.assertTrue(result["invalid_manifest_entries"])

    def test_optional_item_does_not_block_true100(self):
        data = {"workstreams":[{"items":[
            {"id":"a","name":"A","status":"verified","priority":"P0","required":True,"acceptance":["test"],"evidence":["run"]},
            {"id":"b","name":"B","status":"not_started","priority":"P2","required":False,"acceptance":["test"],"evidence":[]}
        ]}],"completion_rule":"all"}
        self.assertTrue(mod.calculate(data)["true100"])

if __name__ == "__main__":
    unittest.main()
