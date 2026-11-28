import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_task_engine", HERE / "engine.py")
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


class TaskEngineApprovalTests(unittest.TestCase):
    def test_detect_reports_component_import_failures(self):
        import builtins
        real_import = builtins.__import__

        def fail_detectors(name, *args, **kwargs):
            if name in {"doctor", "controllers", "health", "structure"}:
                raise ImportError("simulated detector unavailable")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=fail_detectors):
            issues = engine.detect()

        errors = [item for item in issues if item["type"] == "diagnostic_error"]
        self.assertEqual(
            {item["target"] for item in errors},
            {"menu_doctor", "controllers", "parliament_health", "structure"},
        )
        self.assertTrue(all(item["severity"] == "critical" for item in errors))


    def test_task_json_persistence_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "task.json"
            engine._write_json_atomic(target, {"id": "T-atomic", "status": "created"})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["id"], "T-atomic")
            self.assertFalse(target.with_name("task.json.tmp").exists())

    def test_command_runner_uses_argument_vector_without_shell(self):
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(engine.subprocess, "run", return_value=Result()) as run:
            rc, output = engine._run(["echo", "safe"])
        self.assertEqual(rc, 0)
        self.assertEqual(output, "ok")
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_command_runner_rejects_shell_string(self):
        with patch.object(engine.subprocess, "run") as run:
            rc, _ = engine._run("echo unsafe")
        self.assertNotEqual(rc, 0)
        run.assert_not_called()


    def test_issue_fingerprint_ignores_volatile_detail(self):
        first = {"type": "controller", "target": "backend", "source": "320", "detail": "offline 1"}
        second = {"type": "controller", "target": "backend", "source": "320", "detail": "offline 2"}
        self.assertEqual(engine.issue_fingerprint(first), engine.issue_fingerprint(second))

    def test_open_duplicate_task_is_reused_not_recreated(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks = Path(tmp)
            record = {
                "id": "T-1-abcdef12",
                "status": "test_failed",
                "issue": {"type": "controller", "target": "backend", "source": "320"},
            }
            (tasks / "existing.json").write_text(json.dumps(record), encoding="utf-8")
            issue = {"type": "controller", "target": "backend", "source": "320", "detail": "still offline"}
            with patch.object(engine, "TASKS", tasks):
                existing = engine.find_open_task(issue)
            self.assertIsNotNone(existing)
            self.assertEqual(existing["id"], "T-1-abcdef12")

    def test_terminal_duplicate_can_be_recreated_as_new_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks = Path(tmp)
            record = {
                "id": "T-2-abcdef12",
                "status": "resolved",
                "issue": {"type": "controller", "target": "backend", "source": "320"},
            }
            (tasks / "resolved.json").write_text(json.dumps(record), encoding="utf-8")
            issue = {"type": "controller", "target": "backend", "source": "320"}
            with patch.object(engine, "TASKS", tasks):
                self.assertIsNone(engine.find_open_task(issue))


    def test_controller_sandbox_uses_fixed_source_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            modules = root / "modules"
            source = modules / "module_96_evo7" / "level_controller.py"
            source.parent.mkdir(parents=True)
            source.write_text("print('level')", encoding="utf-8")
            sandbox = root / "sandbox"
            task = {"id": "T-1-abcdef12", "issue": {"type": "controller", "target": "level"}}
            with patch.object(engine, "M", modules), patch.object(engine, "SANDBOX", sandbox):
                copied, message = engine.sandbox_copy(task)
            self.assertEqual(message, "ok")
            self.assertEqual(copied.read_text(encoding="utf-8"), "print('level')")

    def test_sandbox_rejects_unknown_controller_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = {"id": "T-2-abcdef12", "issue": {"type": "controller", "target": "../../etc/passwd"}}
            with patch.object(engine, "M", root / "modules"), patch.object(engine, "SANDBOX", root / "sandbox"):
                copied, message = engine.sandbox_copy(task)
            self.assertIsNone(copied)
            self.assertIn("no verified sandbox source", message)

    def test_json_sandbox_check_parses_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"data": "x" * 120}), encoding="utf-8")
            ok, tests = engine.test_in_sandbox({}, path)
            self.assertTrue(ok)
            self.assertTrue(any(name == "json_parse" and result for name, result, _ in tests))

    def test_cycle_never_applies_live_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks = root / "tasks"
            sandbox = root / "sandbox"
            tasks.mkdir()
            sandbox.mkdir()
            staged = sandbox / "menu.sh"
            staged.write_text("#!/bin/sh\necho safe\n", encoding="utf-8")
            issue = {"type": "menu_item", "target": "402", "severity": "normal", "detail": "test"}
            patches = [
                patch.object(engine, "TASKS", tasks),
                patch.object(engine, "SANDBOX", sandbox),
                patch.object(engine, "STATS", root / "stats.json"),
                patch.object(engine, "detect", return_value=[issue]),
                patch.object(engine, "sandbox_copy", return_value=(staged, "ok")),
                patch.object(engine, "test_in_sandbox", return_value=(True, [("syntax", True, "ok")])),
                patch.object(engine, "_log_task"),
                patch.object(engine, "apply_task", side_effect=AssertionError("live apply must not run")),
            ]
            for item in patches:
                item.start()
            try:
                result = engine.cycle(limit=1, verbose=False)
            finally:
                for item in reversed(patches):
                    item.stop()
            self.assertEqual(result["results"]["applied"], 0)
            self.assertEqual(result["results"]["skipped"], 1)
            task_files = list(tasks.glob("*.json"))
            self.assertEqual(len(task_files), 1)
            task = json.loads(task_files[0].read_text(encoding="utf-8"))
            self.assertEqual(task["status"], "awaiting_approval")


if __name__ == "__main__":
    unittest.main()
