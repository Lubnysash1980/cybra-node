import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
SPEC = importlib.util.spec_from_file_location("cybra_self_audit", HERE / "self_audit.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class SelfAuditSafetyTests(unittest.TestCase):
    def test_default_cycle_does_not_persist_roadmap(self):
        gap = {"gaps": [{"id": "123"}], "ready_count": 1, "existing_modules": 10}
        with patch.dict(audit.os.environ, {}, clear=True), \
             patch.object(audit.deep_audit, "run", return_value=[]), \
             patch.object(audit.gap, "analyze", return_value=gap), \
             patch.object(audit.roadmap, "refresh") as refresh, \
             patch.object(audit.stream, "system"), patch.object(audit.stream, "audit") as stream_audit:
            result = audit.full_cycle(verbose=False)
        refresh.assert_not_called()
        self.assertEqual(result["gaps"], 1)
        self.assertTrue(any(call.args[0] == "roadmap_candidate" for call in stream_audit.call_args_list))

    def test_roadmap_persistence_requires_mutation_flag(self):
        gap = {"gaps": [], "ready_count": 0, "existing_modules": 10}
        with patch.dict(audit.os.environ, {"PARLAMENT_ALLOW_MUTATIONS": "1"}), \
             patch.object(audit.deep_audit, "run", return_value=[]), \
             patch.object(audit.gap, "analyze", return_value=gap), \
             patch.object(audit.roadmap, "refresh", return_value={"items": {}}) as refresh, \
             patch.object(audit.stream, "system"), patch.object(audit.stream, "audit"):
            audit.full_cycle(verbose=False)
        refresh.assert_called_once()


if __name__ == "__main__":
    unittest.main()
