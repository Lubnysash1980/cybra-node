import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_evo_cycle", HERE / "evo_cycle.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

class EvoCycleTests(unittest.TestCase):
    def test_task_id_commit_mapping(self):
        tasks = [{"_task_id": "T-123-abcdef12", "_record_path": "x.json",
                  "status": "done", "target": "modules/module_x/a.py"}]
        index = {"ok": True, "commits": [{"sha": "abc123", "subject": "fix T-123-abcdef12",
                  "body": "", "files": []}]}
        mapped = mod.map_tasks_to_commits(tasks, index)
        self.assertEqual(mapped[0]["mapping_status"], "mapped")
        self.assertEqual(mapped[0]["commits"][0]["match"], "task_id")

    def test_target_path_commit_mapping(self):
        tasks = [{"_task_id": "T-1-aaaa1111", "_record_path": "x.json",
                  "status": "done", "target": "modules/module_x/a.py"}]
        index = {"commits": [{"sha": "abc", "subject": "fix", "body": "",
                              "files": ["modules/module_x/a.py"]}]}
        mapped = mod.map_tasks_to_commits(tasks, index)[0]
        self.assertEqual(mapped["mapping_status"], "path_overlap")
        self.assertEqual(mapped["provenance"], "path_overlap_only_not_completion_proof")


    def test_explicit_commit_sha_is_provenance_mapping(self):
        tasks = [{"_task_id": "T-8-bbbb8888", "_record_path": "x.json",
                  "status": "done", "target": "modules/module_x/a.py",
                  "commit_sha": "abcdef1234567890"}]
        index = {"commits": [{"sha": "abcdef1234567890" + "0" * 24, "subject": "fix",
                              "body": "", "files": []}]}
        mapped = mod.map_tasks_to_commits(tasks, index)[0]
        self.assertEqual(mapped["mapping_status"], "mapped")
        self.assertEqual(mapped["provenance"], "explicit_task_or_commit_reference")
        self.assertEqual(mapped["commits"][0]["match"], "commit_sha")

    def test_short_commit_prefix_is_not_provenance(self):
        tasks = [{"_task_id": "T-9-cccc9999", "_record_path": "x.json",
                  "status": "done", "target": "modules/module_x/a.py",
                  "commit_sha": "abc"}]
        index = {"commits": [{"sha": "abcdef1234567890" + "0" * 24, "subject": "fix",
                              "body": "", "files": ["modules/module_x/a.py"]}]}
        mapped = mod.map_tasks_to_commits(tasks, index)[0]
        self.assertEqual(mapped["mapping_status"], "path_overlap")

    def test_blocked_task_routes_to_assistance_not_bypass(self):
        tasks = [{"_task_id": "T-2-bbbb2222", "status": "permission_denied"}]
        item = mod.classify_recovery(tasks)[0]
        self.assertEqual(item["category"], "blocked_assistance")
        self.assertIn("do not bypass", item["reason"])

    def test_failed_task_becomes_neuro_candidate(self):
        tasks = [{"_task_id": "T-3-cccc3333", "status": "test_failed"}]
        item = mod.classify_recovery(tasks)[0]
        self.assertEqual(item["category"], "neuro_repair_candidate")

    def test_missing_target_is_revalidated_not_recreated(self):
        tasks = [{"_task_id": "T-4-dddd4444", "status": "failed",
                  "target": "modules/module_nonexistent/missing.py"}]
        item = mod.classify_recovery(tasks)[0]
        self.assertEqual(item["category"], "stale_revalidation")
        self.assertIn("no longer exists", item["reason"])


    def test_failed_task_retry_budget_routes_to_assistance(self):
        tasks = [{"_task_id": "T-6-ffff6666", "status": "test_failed", "attempts": 3}]
        item = mod.classify_recovery(tasks)[0]
        self.assertEqual(item["category"], "blocked_assistance")
        self.assertEqual(item["next_action"], "retry_budget_exhausted_manual_review")

    def test_invalid_retry_metadata_fails_closed_at_budget(self):
        tasks = [{"_task_id": "T-7-aaaa7777", "status": "failed", "attempts": "unknown"}]
        item = mod.classify_recovery(tasks)[0]
        self.assertEqual(item["attempts"], mod.MAX_REPAIR_ATTEMPTS)
        self.assertEqual(item["category"], "blocked_assistance")

    def test_terminal_tasks_not_requeued(self):
        self.assertEqual(mod.classify_recovery([{"_task_id":"T-5-eeee5555","status":"done"}]), [])



    def test_task_engine_limit_scales_with_complexity_level(self):
        expected = {1: 0, 2: 1, 3: 3, 4: 5, 5: 10, 6: 20, 7: 50}
        for level, cap in expected.items():
            with self.subTest(level=level):
                self.assertEqual(mod.task_limit_for_complexity(100, level), cap)
        self.assertEqual(mod.task_limit_for_complexity(4, 7), 4)
        self.assertEqual(mod.task_limit_for_complexity(50, 7, scale_ok=False), 0)
        self.assertEqual(mod.task_limit_for_complexity(50, 99), 0)
        self.assertEqual(mod.task_limit_for_complexity(50, True), 0)
        self.assertEqual(mod.task_limit_for_complexity("20", 7), 0)
        self.assertEqual(mod.task_limit_for_complexity(True, 7), 0)

    def test_cycle_complete_requires_all_gates_and_empty_recovery_queue(self):
        passed = {"ok": True}
        executor = {"ok": True, "mode": "plan_only"}
        engine = {"ok": True, "executed": True}
        self.assertTrue(mod.cycle_is_complete(passed, passed, executor, passed, passed, engine, passed, []))
        self.assertFalse(mod.cycle_is_complete(passed, passed, executor, passed, passed, engine, passed,
                                               [{"task_id": "T-open"}]))
        self.assertFalse(mod.cycle_is_complete(passed, passed, executor, passed, passed,
                                               {"ok": True, "skipped": True}, passed, []))
        self.assertFalse(mod.cycle_is_complete(passed, passed, {"ok": True, "mode": "run"},
                                               passed, passed, engine, passed, []))

    def test_cycle_measures_scale_before_running_bounded_task_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / "tasks"
            parliament_dir = root / "parliament_tasks"
            task_dir.mkdir()
            parliament_dir.mkdir()
            events = []
            scale = {"ok": True, "complexity": {"level": 3},
                     "levels": [{"files": 0}]}
            def probe():
                events.append("scale")
                return scale
            def engine(limit):
                events.append("engine")
                return {"ok": True, "executed": True, "effective_limit": limit}
            patches = [
                patch.object(mod, "STATE", root / "cycle"),
                patch.object(mod, "TASK_DIR", task_dir),
                patch.object(mod, "PARLIAMENT_TASK_DIR", parliament_dir),
                patch.object(mod, "git_commit_index", return_value={"ok": True, "commits": []}),
                patch.object(mod, "run_it_audit", return_value={"ok": True}),
                patch.object(mod, "run_operability_controller", return_value={"ok": True}),
                patch.object(mod, "run_executor_plan", return_value={"ok": True, "mode": "plan_only"}),
                patch.object(mod, "run_evo_gate", return_value={"ok": True, "state": "pass"}),
                patch.object(mod, "run_scale_probe", side_effect=probe),
                patch.object(mod, "run_task_engine", side_effect=engine),
            ]
            for item in patches:
                item.start()
            try:
                report = mod.cycle(limit=20)
            finally:
                for item in reversed(patches):
                    item.stop()
            self.assertEqual(events, ["scale", "engine"])
            self.assertEqual(report["progress"]["task_engine_limit_effective"], 3)

    def test_cycle_skips_task_engine_at_safe_minimal_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / "tasks"
            parliament_dir = root / "parliament_tasks"
            task_dir.mkdir()
            parliament_dir.mkdir()
            patches = [
                patch.object(mod, "STATE", root / "cycle"),
                patch.object(mod, "TASK_DIR", task_dir),
                patch.object(mod, "PARLIAMENT_TASK_DIR", parliament_dir),
                patch.object(mod, "git_commit_index", return_value={"ok": True, "commits": []}),
                patch.object(mod, "run_it_audit", return_value={"ok": True}),
                patch.object(mod, "run_operability_controller", return_value={"ok": True}),
                patch.object(mod, "run_executor_plan", return_value={"ok": True, "mode": "plan_only"}),
                patch.object(mod, "run_evo_gate", return_value={"ok": True, "state": "pass"}),
                patch.object(mod, "run_scale_probe", return_value={"ok": True, "complexity": {"level": 1}, "levels": []}),
                patch.object(mod, "run_task_engine", side_effect=AssertionError("L1 must not start Task Engine")),
            ]
            for item in patches:
                item.start()
            try:
                report = mod.cycle(limit=20)
            finally:
                for item in reversed(patches):
                    item.stop()
            self.assertTrue(report["components"]["task_engine"]["skipped"])
            self.assertEqual(report["progress"]["task_engine_limit_effective"], 0)
            self.assertFalse(report["progress"]["cycle_complete"])

    def test_caller_can_disable_task_engine_without_false_effective_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / "tasks"
            parliament_dir = root / "parliament_tasks"
            task_dir.mkdir()
            parliament_dir.mkdir()
            patches = [
                patch.object(mod, "STATE", root / "cycle"),
                patch.object(mod, "TASK_DIR", task_dir),
                patch.object(mod, "PARLIAMENT_TASK_DIR", parliament_dir),
                patch.object(mod, "git_commit_index", return_value={"ok": True, "commits": []}),
                patch.object(mod, "run_it_audit", return_value={"ok": True}),
                patch.object(mod, "run_operability_controller", return_value={"ok": True}),
                patch.object(mod, "run_executor_plan", return_value={"ok": True, "mode": "plan_only"}),
                patch.object(mod, "run_evo_gate", return_value={"ok": True, "state": "pass"}),
                patch.object(mod, "run_scale_probe", return_value={"ok": True, "complexity": {"level": 7}, "levels": []}),
                patch.object(mod, "run_task_engine", side_effect=AssertionError("caller disabled Task Engine")),
            ]
            for item in patches:
                item.start()
            try:
                report = mod.cycle(limit=20, include_task_engine=False)
            finally:
                for item in reversed(patches):
                    item.stop()
            engine = report["components"]["task_engine"]
            self.assertTrue(engine["skipped"])
            self.assertEqual(engine["effective_limit"], 0)
            self.assertEqual(engine["reason"], "Task Engine disabled by caller")

    def test_task_engine_requires_valid_stats_and_no_pending_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "module_405_task_engine"
            module.mkdir()
            (module / "engine.py").write_text("# engine")
            stats = {"results": {"created": 1, "tested": 1, "applied": 0,
                                 "failed": 0, "skipped": 0, "duplicates": 0},
                     "issues_total": 1}
            (module / "data").mkdir()
            (module / "data" / "stats.json").write_text(json.dumps(stats))
            with patch.object(mod, "MODULES", Path(tmp)), patch.object(mod, "_run", return_value={"ok": True}):
                result = mod.run_task_engine(5)
            self.assertTrue(result["ok"])
            stats["results"]["skipped"] = 1
            (module / "data" / "stats.json").write_text(json.dumps(stats))
            with patch.object(mod, "MODULES", Path(tmp)), patch.object(mod, "_run", return_value={"ok": True}):
                pending = mod.run_task_engine(5)
            self.assertFalse(pending["ok"])
            self.assertEqual(pending["pending_approval_or_sandbox"], 1)


    def test_task_engine_rejects_stale_stats_report(self):
        import os
        import time
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "module_405_task_engine"
            module.mkdir()
            (module / "engine.py").write_text("# engine")
            data = module / "data"
            data.mkdir()
            stats_path = data / "stats.json"
            stats_path.write_text(json.dumps({"results": {"created": 0, "tested": 0, "applied": 0,
                "failed": 0, "skipped": 0, "duplicates": 0}}))
            old = time.time() - 60
            os.utime(stats_path, (old, old))
            with patch.object(mod, "MODULES", Path(tmp)), patch.object(mod, "_run", return_value={"ok": True}):
                result = mod.run_task_engine(1)
            self.assertFalse(result["ok"])
            self.assertIn("stale", result["error"])

    def test_scale_probe_requires_complete_scan(self):
        payload = {"schema": "cybra.scale-probe.v1", "units": {"size": {"bytes": 10}},
                   "levels": [{"level": i} for i in range(8)], "groups": {}, "complexity": {"level": 4, "name": "NORMAL"},
                   "largest_modules": [], "scan_errors": [],
                   "limits": {"files_truncated": False}}
        with patch.object(mod, "_json_command", return_value={"ok": True, "result": payload}):
            result = mod.run_scale_probe()
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["levels"]), 8)


    def test_scale_probe_rejects_incomplete_level_schema(self):
        payload = {"schema": "cybra.scale-probe.v1", "units": {"size": {"bytes": 1}},
                   "levels": [{"level": 0}], "groups": {}, "complexity": {"level": 1, "name": "SAFE_MINIMAL"}, "scan_errors": [],
                   "limits": {"files_truncated": False}}
        with patch.object(mod, "_json_command", return_value={"ok": True, "result": payload}):
            result = mod.run_scale_probe()
        self.assertFalse(result["ok"])

    def test_scale_probe_truncation_blocks_cycle_gate(self):
        payload = {"schema": "cybra.scale-probe.v1", "units": {"size": {"bytes": 0}}, "levels": [{"level": i} for i in range(8)],
                   "groups": {}, "complexity": {"level": 1, "name": "SAFE_MINIMAL"}, "largest_modules": [], "scan_errors": [],
                   "limits": {"files_truncated": True}}
        with patch.object(mod, "_json_command", return_value={"ok": True, "result": payload}):
            result = mod.run_scale_probe()
        self.assertFalse(result["ok"])

    def test_evo_gate_does_not_create_missing_baseline(self):
        with patch.object(mod, "ROOT", Path(tempfile.mkdtemp())):
            result = mod.run_evo_gate()
        self.assertIn(result["state"], {"baseline_missing", "error"})

if __name__ == "__main__":
    unittest.main()
