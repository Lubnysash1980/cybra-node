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


    def test_level_controller_requires_passing_unit_suite(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "module_96_evo7"
            module.mkdir()
            (module / "level_controller.py").write_text("# controller")
            (module / "test_level_controller.py").write_text("# tests")
            with patch.object(controllers, "M", Path(tmp)):
                with patch.object(controllers, "_run", return_value=(0, "OK")) as run:
                    ok, message = controllers.c_level()
        self.assertTrue(ok)
        self.assertIn("tests passed", message)
        self.assertEqual(run.call_args.args[0][1:4], ["-m", "unittest", "discover"])

    def test_exoskeleton_requires_matching_protected_hashes(self):
        import hashlib
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "critical.py"
            target.write_text("safe")
            state = root / "modules" / "module_97_evo_controller" / "data" / "shell.json"
            state.parent.mkdir(parents=True)
            digest = hashlib.sha256(b"safe").hexdigest()
            state.write_text(json.dumps({"protected": {"critical.py": {"hash": digest}}}))
            with patch.object(controllers, "H", root), patch.object(controllers, "M", root / "modules"):
                self.assertTrue(controllers.c_exoskeleton()[0])
                target.write_text("changed")
                self.assertFalse(controllers.c_exoskeleton()[0])


    def test_backend_requires_pid_and_matching_process_command(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "config" / "pm_processes.json"
            cfg.parent.mkdir()
            pid_file = root / "worker.pid"
            pid_file.write_text("2345")
            cfg.write_text(json.dumps({"processes": {
                "worker": {"enabled": True, "pid_file": "$HOME/worker.pid", "match_pattern": "worker.py"}
            }}))
            with patch.object(controllers, "H", root), patch.dict(controllers.os.environ, {"HOME": tmp}), \
                 patch.object(controllers.os, "kill") as kill, \
                 patch.object(Path, "read_bytes", return_value=b"python worker.py\\x00"):
                ok, message = controllers.c_backend()
            self.assertTrue(ok)
            self.assertIn("1/1 online", message)
            kill.assert_called_once_with(2345, 0)

    def test_backend_rejects_pid_with_unrelated_command_line(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "config" / "pm_processes.json"
            cfg.parent.mkdir()
            (root / "worker.pid").write_text("2345")
            cfg.write_text(json.dumps({"processes": {
                "worker": {"enabled": True, "pid_file": "$HOME/worker.pid", "match_pattern": "worker.py"}
            }}))
            with patch.object(controllers, "H", root), patch.dict(controllers.os.environ, {"HOME": tmp}), \
                 patch.object(controllers.os, "kill"), \
                 patch.object(Path, "read_bytes", return_value=b"python unrelated.py\\x00"):
                ok, message = controllers.c_backend()
            self.assertFalse(ok)
            self.assertIn("offline", message)

    def test_signature_controller_fails_closed_on_invalid_json(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "modules" / "module_19_contract_tui_menu" / "evidence"
            evidence.mkdir(parents=True)
            (evidence / "C-INV-bad.json").write_text("{broken")
            with patch.object(controllers, "H", root):
                ok, message = controllers.c_signatures()
        self.assertFalse(ok)
        self.assertIn("invalid contract", message)

    def test_signature_controller_fails_closed_on_unknown_status(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "modules" / "module_19_contract_tui_menu" / "evidence"
            evidence.mkdir(parents=True)
            (evidence / "C-INV-x.json").write_text(json.dumps({"cid": "x", "status": "mystery"}))
            with patch.object(controllers, "H", root):
                ok, message = controllers.c_signatures()
        self.assertFalse(ok)
        self.assertIn("invalid contract", message)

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
