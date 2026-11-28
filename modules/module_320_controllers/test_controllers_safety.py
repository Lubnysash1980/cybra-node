import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_controllers", HERE / "controllers.py")
controllers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controllers)

class ControllerSafetyTests(unittest.TestCase):
    def test_auto_fix_is_report_only(self):
        with patch.object(controllers, "check_all", return_value=[
            {"id": "backend", "ok": False, "msg": "offline"}
        ]), patch.object(controllers, "_run") as run:
            result = controllers.auto_fix()
        run.assert_not_called()
        self.assertEqual(len(result), 1)
        self.assertIn("no mutation performed", result[0][2])

    def test_command_runner_disables_shell(self):
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(controllers.subprocess, "run", return_value=Result()) as run:
            controllers._run(["echo", "ok"])
        self.assertIs(run.call_args.kwargs["shell"], False)
        self.assertEqual(run.call_args.args[0], ["echo", "ok"])

if __name__ == "__main__":
    unittest.main()
