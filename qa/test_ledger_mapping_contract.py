#!/usr/bin/env python3
"""Mapping contract regression tests. Run: python3 -m unittest discover -s qa -p 'test_*.py'"""
import json
import unittest

REQUIRED = ("id", "component", "init", "tests")
def validate_mapping(items):
    errors = []
    seen = set()
    if not isinstance(items, list) or not items:
        return ["mapping must be a nonempty list"]
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"item {i}: expected object")
            continue
        for key in REQUIRED:
            if not isinstance(item.get(key), str) or not item[key].strip():
                errors.append(f"item {i}: missing {key}")
        key = item.get("id")
        if isinstance(key, str):
            if key in seen:
                errors.append(f"duplicate id: {key}")
            seen.add(key)
    return errors

class MappingContractTests(unittest.TestCase):
    def setUp(self):
        self.valid = [{"id":"ledger.core","component":"ledger","init":"ledger.init","tests":"ledger.core.test"}]
    def test_valid(self): self.assertEqual(validate_mapping(self.valid), [])
    def test_empty(self): self.assertTrue(validate_mapping([]))
    def test_non_list(self): self.assertTrue(validate_mapping({}))
    def test_non_object(self): self.assertTrue(validate_mapping([None]))
    def test_duplicate(self): self.assertIn("duplicate id: ledger.core", validate_mapping(self.valid * 2))
    def test_missing_id(self): self.assertTrue(validate_mapping([{"component":"x","init":"x","tests":"x"}]))
    def test_missing_component(self): self.assertTrue(validate_mapping([{"id":"x","init":"x","tests":"x"}]))
    def test_missing_init(self): self.assertTrue(validate_mapping([{"id":"x","component":"x","tests":"x"}]))
    def test_missing_tests(self): self.assertTrue(validate_mapping([{"id":"x","component":"x","init":"x"}]))
    def test_blank_id(self): self.assertTrue(validate_mapping([dict(self.valid[0],id=" ")]))
    def test_blank_component(self): self.assertTrue(validate_mapping([dict(self.valid[0],component=" ")]))
    def test_blank_init(self): self.assertTrue(validate_mapping([dict(self.valid[0],init=" ")]))
    def test_blank_tests(self): self.assertTrue(validate_mapping([dict(self.valid[0],tests=" ")]))
    def test_multiple_valid(self): self.assertEqual(validate_mapping(self.valid+[{"id":"ledger.escrow","component":"escrow","init":"escrow.init","tests":"escrow.test"}]), [])
    def test_null_field(self): self.assertTrue(validate_mapping([dict(self.valid[0],tests=None)]))
    def test_numeric_field(self): self.assertTrue(validate_mapping([dict(self.valid[0],id=42)]))


    def test_implementation_reference(self):
        from qa.verify_ledger_inventory import validate_references
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "ledger.py").write_text("ok")
            (root / "verify.py").write_text("ok")
            good = {"id":"ledger.core.01","implementation":"ledger.py","dependencies":["verify.py"]}
            self.assertEqual(validate_references(good, root), [])
            self.assertTrue(any("implementation" in s for s in validate_references(dict(good, implementation="missing.py"), root)))

    def test_dependency_reference(self):
        from qa.verify_ledger_inventory import validate_references
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "ledger.py").write_text("ok")
            row = {"id":"ledger.core.01","implementation":"ledger.py","dependencies":["missing.py"]}
            self.assertTrue(any("dependency" in s for s in validate_references(row, root)))
            self.assertTrue(validate_references(dict(row, dependencies=[]), root))
            (root / "verify.py").write_text("ok")
            self.assertEqual(validate_references(dict(row, dependencies=["verify.py"]), root), [])

    def test_no_shared_or_missing_test_bindings(self):
        from qa.ledger_coverage import MAPPING, COMPONENTS, DEPENDENCY_PATHS
        from qa.verify_ledger_inventory import inventory_rows, validate_inventory
        rows = inventory_rows(MAPPING, COMPONENTS, DEPENDENCY_PATHS)
        self.assertEqual(len({row["test"] for row in rows}), 50)
        for value in (rows[0]["test"], "", None, []):
            with self.subTest(value=value):
                self.assertTrue(validate_inventory([*rows[:-1], dict(rows[-1], test=value)]))

    def test_skip_and_duplicate_result_cannot_pass(self):
        from qa.ledger_coverage import suite_complete
        result = unittest.TestResult()
        result.testsRun = 1
        result.records = {"example": {"status":"passed"}}
        self.assertTrue(suite_complete(result))
        result.addSkip(self, "offline")
        self.assertFalse(suite_complete(result))
        result.skipped.clear()
        result.testsRun = 2
        self.assertFalse(suite_complete(result))

    def test_canonical_inventory_completeness(self):
        from qa.ledger_coverage import MAPPING, COMPONENTS, DEPENDENCY_PATHS
        from qa.verify_ledger_inventory import inventory_rows, validate_inventory
        rows = inventory_rows(MAPPING, COMPONENTS, DEPENDENCY_PATHS)
        self.assertEqual(len(rows), 50)
        self.assertEqual(validate_inventory(rows), [])
        self.assertTrue(validate_inventory(rows[:-1]))
        self.assertTrue(validate_inventory(rows + [rows[0]]))

if __name__ == "__main__":
    unittest.main()
