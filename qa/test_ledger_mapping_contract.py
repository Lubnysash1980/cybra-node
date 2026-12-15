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

if __name__ == "__main__":
    unittest.main()
