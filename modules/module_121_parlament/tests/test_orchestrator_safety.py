import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("cybra_orchestrator", HERE / "orchestrator.py")
orchestrator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(orchestrator)


class OrchestratorSafetyTests(unittest.TestCase):
    def test_mutations_are_disabled_by_default(self):
        with patch.dict(orchestrator.os.environ, {}, clear=True):
            self.assertIsNotNone(orchestrator._mutation_block("test"))

    def test_mutations_require_explicit_opt_in(self):
        with patch.dict(orchestrator.os.environ, {"CYBRA_ALLOW_ORCHESTRATOR_MUTATIONS": "1"}):
            self.assertIsNone(orchestrator._mutation_block("test"))

    def test_full_cycle_is_blocked_before_any_step(self):
        instance = orchestrator.Orchestrator.__new__(orchestrator.Orchestrator)
        with patch.dict(orchestrator.os.environ, {}, clear=True):
            result = instance.full_cycle()
        self.assertTrue(result["blocked"])

    def test_cli_run_and_daemon_are_blocked_by_default(self):
        with patch.dict(orchestrator.os.environ, {}, clear=True):
            self.assertEqual(orchestrator.cmd_run(SimpleNamespace()), 2)
            self.assertEqual(orchestrator.cmd_daemon(SimpleNamespace(interval=1)), 2)

    def test_direct_auto_fix_method_is_blocked(self):
        instance = orchestrator.Orchestrator.__new__(orchestrator.Orchestrator)
        with patch.dict(orchestrator.os.environ, {}, clear=True):
            result = instance.fix_auto()
        self.assertTrue(result["blocked"])


if __name__ == "__main__":
    unittest.main()
