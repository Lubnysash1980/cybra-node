"""Isolated Parliament executor regressions: no Redis connection or shell execution."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

redis_stub = types.ModuleType("redis")
redis_stub.RedisError = type("RedisError", (Exception,), {})
with patch.dict(sys.modules, {"redis": redis_stub}):
    spec = importlib.util.spec_from_file_location(
        "parliament_executor_test_target",
        Path(__file__).resolve().parents[2] / "parliament_executor_v6.py")
    target = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(target)


class ParliamentSafetyTests(unittest.TestCase):
    def test_missing_script_does_not_execute(self):
        with patch.object(target, "BASE", Path("/nonexistent/cybra-test")):
            with patch.object(target.subprocess, "run") as run:
                result = target.run_script("missing.sh", {"type": "test"})
        self.assertEqual(result["returncode"], 127)
        run.assert_not_called()

    def test_timeout_returns_failed_result(self):
        with patch.object(target.Path, "exists", return_value=True):
            with patch.object(target.subprocess, "run",
                              side_effect=target.subprocess.TimeoutExpired("bash", 1200)):
                result = target.run_script("test.sh", {"type": "test"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["returncode"], 124)

    def test_oserror_returns_failed_result(self):
        with patch.object(target.Path, "exists", return_value=True):
            with patch.object(target.subprocess, "run", side_effect=OSError):
                result = target.run_script("test.sh", {"type": "test"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["returncode"], 127)

    def test_single_main_entrypoint(self):
        import ast
        source = (Path(__file__).resolve().parents[2] /
                  "parliament_executor_v6.py").read_text()
        tree = ast.parse(source)
        entries = [node for node in tree.body if isinstance(node, ast.If)
                   and isinstance(node.test, ast.Compare)
                   and isinstance(node.test.left, ast.Name)
                   and node.test.left.id == "__name__"]
        self.assertEqual(len(entries), 1)


if __name__ == "__main__":
    unittest.main()
