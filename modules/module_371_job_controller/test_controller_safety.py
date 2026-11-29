import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_job_controller", HERE / "controller.py")
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class JobControllerSafetyTests(unittest.TestCase):
    def test_runner_rejects_shell_strings(self):
        with patch.object(controller.subprocess, "run") as run:
            rc, message = controller._run("echo unsafe")
        self.assertNotEqual(rc, 0)
        self.assertIn("argument list", message)
        run.assert_not_called()

    def test_runner_uses_shell_false(self):
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(controller.subprocess, "run", return_value=Result()) as run:
            rc, _ = controller._run(["echo", "ok"])
        self.assertEqual(rc, 0)
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_disabled_recovery_preserves_queued_job(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(controller.os.environ, {}, clear=True):
            path = Path(tmp) / "job.json"
            job = {"id": "job-1", "name": "test", "state": "queued", "cmd": ["echo", "hello"]}
            path.write_text(json.dumps(job))
            result = controller.binmixer_run_job(path, job)
            self.assertFalse(result)
            self.assertEqual(json.loads(path.read_text())["state"], "queued")


    def test_approved_argv_job_writes_valid_atomic_completion_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = root / "jobs"
            jobs.mkdir()
            job_file = jobs / "job-3.json"
            job = {"id": "job-3", "name": "safe", "state": "queued", "cmd": ["echo", "hello"]}
            job_file.write_text(json.dumps(job), encoding="utf-8")
            class Result:
                returncode = 0
                stdout = "hello"
                stderr = ""
            with patch.object(controller, "_recovery_allowed", return_value=True), \
                 patch.object(controller, "DONE_DIR", root / "done"), \
                 patch.object(controller, "FAILED_DIR", root / "failed"), \
                 patch.object(controller, "_log"), \
                 patch.object(controller.subprocess, "run", return_value=Result()) as run:
                ok = controller.binmixer_run_job(job_file, job)
            self.assertTrue(ok)
            run.assert_called_once()
            self.assertIs(run.call_args.kwargs["shell"], False)
            self.assertFalse(job_file.exists())
            done = json.loads((root / "done" / "job-3.json").read_text(encoding="utf-8"))
            self.assertEqual(done["state"], "done")

    def test_job_command_rejects_nul_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "job.json"
            job = {"id": "job-4", "state": "queued", "cmd": ["echo", "bad" + chr(0)]}
            path.write_text(json.dumps(job), encoding="utf-8")
            with patch.object(controller, "_recovery_allowed", return_value=True), \
                 patch.object(controller.subprocess, "run") as run, patch.object(controller, "_log"):
                ok = controller.binmixer_run_job(path, job)
            self.assertFalse(ok)
            run.assert_not_called()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["state"], "queued")

    def test_shell_command_job_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(controller.os.environ, {"CYBRA_ALLOW_JOB_RECOVERY": "1"}):
            path = Path(tmp) / "job.json"
            job = {"id": "job-2", "name": "unsafe", "state": "queued", "cmd": "echo unsafe"}
            path.write_text(json.dumps(job))
            with patch.object(controller.subprocess, "run") as run:
                result = controller.binmixer_run_job(path, job)
            self.assertFalse(result)
            run.assert_not_called()
            self.assertEqual(json.loads(path.read_text())["state"], "queued")


if __name__ == "__main__":
    unittest.main()
