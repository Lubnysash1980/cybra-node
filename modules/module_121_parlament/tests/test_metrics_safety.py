import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("cybra_metrics", HERE / "metrics.py")
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)

class MetricsSafetyTests(unittest.TestCase):
    def test_runner_uses_shell_false(self):
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(metrics.subprocess, "run", return_value=Result()) as run:
            rc, output = metrics._run(["echo", "ok"])
        self.assertEqual(rc, 0)
        self.assertEqual(output, "ok")
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_runner_rejects_string_command(self):
        with patch.object(metrics.subprocess, "run") as run:
            rc, _ = metrics._run("echo unsafe")
        self.assertNotEqual(rc, 0)
        run.assert_not_called()

if __name__ == "__main__":
    unittest.main()
