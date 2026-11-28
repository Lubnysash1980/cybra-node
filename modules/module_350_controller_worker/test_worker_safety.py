import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_controller_worker", HERE / "worker.py")
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


class WorkerSafetyTests(unittest.TestCase):
    def test_runner_rejects_shell_string(self):
        with patch.object(worker.subprocess, "run") as run:
            rc, message = worker._run("echo unsafe")
        self.assertNotEqual(rc, 0)
        self.assertIn("argument list", message)
        run.assert_not_called()

    def test_runner_uses_shell_false(self):
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(worker.subprocess, "run", return_value=Result()) as run:
            rc, _ = worker._run(["echo", "ok"])
        self.assertEqual(rc, 0)
        self.assertIs(run.call_args.kwargs["shell"], False)


    def test_successful_cycle_does_not_overwrite_baseline(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            baseline_path = Path(tmp) / "baseline.json"
            metrics = {"controllers_ok": 8, "controllers_total": 8, "health": 100,
                       "completion": 100, "processes_offline": 0, "disk_free_mb": 1000}
            good_controllers = ([{"id": "signatures", "ok": True}],)
            with patch.object(worker, "STATE", state_path), patch.object(worker, "BASELINE", baseline_path), \
                 patch.object(worker, "gate_status", return_value=(True, {})), \
                 patch.object(worker, "sic_snapshot", return_value={}), \
                 patch.object(worker, "load_mapping", return_value={"items": {}}), \
                 patch.object(worker, "snapshot", return_value=metrics), \
                 patch.object(worker, "load_baseline", return_value={"metrics": metrics}), \
                 patch.object(worker, "detect_deviation", return_value=[]), \
                 patch.object(worker, "check_controllers", return_value=(True, good_controllers[0])), \
                 patch.object(worker, "check_health", return_value={"overall": 100}), \
                 patch.object(worker, "check_completion", return_value=100), \
                 patch.object(worker, "check_processes", return_value=0), \
                 patch.object(worker, "_log"):
                result = worker.cycle(max_heal_rounds=1, verbose=False)
            self.assertTrue(result["all_ok"])
            self.assertFalse(baseline_path.exists())


    def test_worker_actions_disabled_by_default(self):
        with patch.dict(worker.os.environ, {}, clear=True):
            self.assertFalse(worker._worker_actions_allowed())

    def test_worker_actions_require_explicit_opt_in(self):
        with patch.dict(worker.os.environ, {"CYBRA_ALLOW_WORKER_ACTIONS": "1"}, clear=True):
            self.assertTrue(worker._worker_actions_allowed())


if __name__ == "__main__":
    unittest.main()
