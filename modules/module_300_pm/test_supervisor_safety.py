import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_pm_supervisor", HERE / "supervisor.py")
supervisor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(supervisor)


class PMSupervisorSafetyTests(unittest.TestCase):

    def test_unattended_selfheal_and_supervisor_are_disabled(self):
        import json
        repo_root = HERE.parents[1]
        config = json.loads((repo_root / "config" / "pm_processes.json").read_text(encoding="utf-8"))
        self.assertFalse(config["processes"]["selfheal"]["enabled"])
        self.assertTrue(config["processes"]["selfheal"]["_phone_disabled"])
        self.assertFalse(config["processes"]["supervisor"]["enabled"])

    def test_mutations_disabled_by_default(self):
        with patch.dict(supervisor.os.environ, {}, clear=True):
            self.assertIsNotNone(supervisor._mutation_block("start"))

    def test_loop_blocked_without_operator_gate(self):
        with patch.dict(supervisor.os.environ, {}, clear=True), patch.object(supervisor, "log"):
            self.assertEqual(supervisor.loop(), 2)

    def test_start_proc_blocked_without_operator_gate(self):
        proc = {"cmd": "python3 worker.py", "cwd": str(HERE),
                "pid_file": "/tmp/cybra-test.pid", "log_file": "/tmp/cybra-test.log",
                "match_pattern": "worker.py"}
        with patch.dict(supervisor.os.environ, {}, clear=True), \
             patch.object(supervisor.subprocess, "Popen") as popen, patch.object(supervisor, "log"):
            ok, _ = supervisor.start_proc("worker", proc)
        self.assertFalse(ok)
        popen.assert_not_called()

    def test_start_proc_uses_argv_and_shell_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "worker.py"
            script.write_text("# worker")
            proc = {"cmd": f'python3 {script} --label "hello world"',
                    "cwd": tmp, "pid_file": str(root / "run" / "worker.pid"),
                    "log_file": str(root / "logs" / "worker.log"),
                    "match_pattern": "worker.py"}
            class Process:
                pid = 12345
                def poll(self): return None
            with patch.dict(supervisor.os.environ, {"CYBRA_ALLOW_PM_ACTIONS": "1", "HOME": tmp}), \
                 patch.object(supervisor, "H", root), patch.object(supervisor, "_require_primary_root"), \
                 patch.object(supervisor, "_pid_matches", return_value=True), \
                 patch.object(supervisor.subprocess, "Popen", return_value=Process()) as popen, \
                 patch.object(supervisor, "log"), patch.object(supervisor.time, "sleep"):
                ok, pid = supervisor.start_proc("worker", proc)
            self.assertTrue(ok)
            self.assertEqual(pid, 12345)
            args, kwargs = popen.call_args
            self.assertEqual(args[0], ["python3", str(script), "--label", "hello world"])
            self.assertIs(kwargs["shell"], False)
            self.assertEqual(kwargs["env"]["PARLAMENT_ALLOW_MUTATIONS"], "0")
            self.assertEqual(kwargs["env"]["CYBRA_ALLOW_TESTNET_DEPLOY"], "0")
            self.assertEqual((root / "run" / "worker.pid").read_text(), "12345")


    def test_start_proc_rejects_shell_c_and_external_script_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = {"cmd": "bash -c 'echo unsafe'", "cwd": tmp,
                    "pid_file": str(root / "worker.pid"), "log_file": str(root / "worker.log"),
                    "match_pattern": "worker.sh"}
            with patch.dict(supervisor.os.environ, {"CYBRA_ALLOW_PM_ACTIONS": "1", "HOME": tmp}), \
                 patch.object(supervisor, "H", root), patch.object(supervisor, "_require_primary_root"), \
                 patch.object(supervisor.subprocess, "Popen") as popen, patch.object(supervisor, "log"):
                ok, message = supervisor.start_proc("worker", proc)
            self.assertFalse(ok)
            self.assertIn("shell command-string", message)
            popen.assert_not_called()

    def test_pid_file_reuse_is_not_accepted_without_command_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "worker.pid"
            pid_file.write_text("2345")
            proc = {"pid_file": str(pid_file), "match_pattern": "expected-worker.py"}
            with patch.object(supervisor, "_pid_matches", return_value=False), \
                 patch.object(Path, "iterdir", return_value=[]):
                running, pid = supervisor.is_running(proc)
            self.assertFalse(running)
            self.assertIsNone(pid)


if __name__ == "__main__":
    unittest.main()
