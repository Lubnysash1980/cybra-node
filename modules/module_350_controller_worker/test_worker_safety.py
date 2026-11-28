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

    def test_worker_actions_disabled_by_default(self):
        with patch.dict(worker.os.environ, {}, clear=True):
            self.assertFalse(worker._worker_actions_allowed())

    def test_worker_actions_require_explicit_opt_in(self):
        with patch.dict(worker.os.environ, {"CYBRA_ALLOW_WORKER_ACTIONS": "1"}, clear=True):
            self.assertTrue(worker._worker_actions_allowed())


if __name__ == "__main__":
    unittest.main()
