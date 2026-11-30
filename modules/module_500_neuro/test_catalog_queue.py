import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import catalog_queue as q

class CatalogQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "catalog").mkdir()
        self.items = [{"id": f"legacy-{i:03}", "name": f"Item {i}", "type": "legacy-menu-action"} for i in range(3)]
        self.tasks = [{"id": "NEURO-CATALOG-" + x["id"], "catalogId": x["id"],
                       "name": x["name"], "type": x["type"], "action": "inspect_existing_and_wire",
                       "status": "pending_review", "autoApply": False, "acceptance": ["Review existing code"]}
                      for x in self.items]
        self.write()

    def write(self):
        (self.root / "catalog/contracts.json").write_text(json.dumps({"items": self.items, "targetCount": 500}))
        (self.root / "catalog/neuro_creation_queue.json").write_text(json.dumps(
            {"schema": "cybra.neuro.catalog-queue.v1", "tasks": self.tasks}))

    def test_coverage(self):
        self.assertEqual(q.report(self.root)["catalog_entries"], 3)
        self.assertEqual(q.report(self.root)["unallocated_slots"], 497)

    def test_duplicate_rejected(self):
        self.tasks.append(self.tasks[0])
        self.write()
        with self.assertRaises(ValueError):
            q.load_plan(self.root)

    def test_stale_or_unsafe_rejected(self):
        self.tasks[0]["autoApply"] = True
        self.write()
        with self.assertRaises(ValueError):
            q.load_plan(self.root)

    def test_export_bounded_and_idempotent(self):
        self.assertEqual(q.export_tasks(self.root, 2)["created"], 2)
        self.assertEqual(q.export_tasks(self.root, 2)["created"], 1)
        self.assertEqual(q.export_tasks(self.root, 2)["created"], 0)
        files = list((self.root / "modules/module_405_task_engine/data/tasks").glob("*.json"))
        self.assertEqual(len(files), 3)
        for f in files:
            record = json.loads(f.read_text())
            self.assertEqual(record["status"], "awaiting_requirements_review")
            self.assertFalse(record["action"]["autoApply"])
            self.assertIsNone(record["apply_result"])

    def test_invalid_limit(self):
        for limit in (0, 11, True):
            with self.assertRaises(ValueError):
                q.export_tasks(self.root, limit)

    def test_real_catalog(self):
        if not (q.ROOT / "catalog/contracts.json").is_file():
            self.fail("CI must supply real catalog files")
        report = q.report()
        self.assertGreater(report["catalog_entries"], 0)
        self.assertEqual(report["generated_programs"], 0)

    def test_prepare_creation_requires_eligible_item(self):
        requirements = "Create a read-only report with deterministic JSON output."
        with self.assertRaises(ValueError):
            q.prepare_creation("legacy-001", requirements, ["modules/module_1_report/main.py"], self.root)
        self.tasks[1]["action"] = "identify_requirements_before_creation"
        self.write()
        plan = q.prepare_creation("legacy-001", requirements, ["modules/module_1_report/main.py"], self.root)
        self.assertEqual(plan["task_id"], "NEURO-CATALOG-legacy-001")
        self.assertFalse(plan["autoApply"])
        self.assertEqual(plan["status"], "ready_for_staging")
        self.assertFalse((self.root / "modules").exists())

    def test_prepare_rejects_wrong_id_short_requirements_and_duplicate(self):
        self.tasks[1]["action"] = "identify_requirements_before_creation"
        self.write()
        requirements = "Create a read-only report with deterministic JSON output."
        for req, paths in [
            ("short", ["modules/module_1_report/main.py"]),
            (requirements, ["modules/module_2_report/main.py"]),
            (requirements, ["modules/module_1_report/../main.py"]),
            (requirements, ["modules/module_1_report/main.py"] * 2),
        ]:
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                q.prepare_creation("legacy-001", req, paths, self.root)
        (self.root / "modules/module_001_existing").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "already exists"):
            q.prepare_creation("legacy-001", requirements, ["modules/module_1_report/main.py"], self.root)

    def test_stage_routes_to_generator_without_apply(self):
        import neuro
        plan = {"task_id": "NEURO-CATALOG-legacy-001", "catalog_id": "legacy-001",
                "requirements": "Read-only report", "acceptance": ["JSON output"],
                "paths": ["modules/module_1_report/main.py"], "autoApply": False}
        with patch.object(q, "prepare_creation", return_value=plan), patch.object(neuro, "create_program", return_value="test-patch") as gen:
            result = q.stage_creation("legacy-001", plan["requirements"], plan["paths"])
        self.assertEqual(result["patch_id"], "test-patch")
        self.assertEqual(result["runtime"], "not_run")
        self.assertEqual(result["status"], "creation_review_only")
        self.assertIn(plan["task_id"], gen.call_args.args[0])

if __name__ == "__main__":
    unittest.main()
