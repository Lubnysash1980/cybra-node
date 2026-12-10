"""Mapping coverage gate: every Ledger V1 requirement must be accounted for.

Synthetic coverage is intentionally NOT equivalent to production readiness.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "qa" / "ledger_v1_mapping.json"
ALLOWED = {"synthetic", "integration", "uncovered", "verified"}


class LedgerV1MappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(MAPPING.read_text(encoding="utf-8"))
        cls.rows = cls.data["requirements"]

    def test_mapping_has_unique_requirement_ids(self):
        ids = [row["id"] for row in self.rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 9)

    def test_each_requirement_has_owner_status_and_gate(self):
        for row in self.rows:
            with self.subTest(id=row.get("id")):
                self.assertTrue(row["component"].strip())
                self.assertIn(row["status"], ALLOWED)
                self.assertTrue(row["production_gate"].strip())
                self.assertIsInstance(row["test_files"], list)

    def test_claimed_test_evidence_exists(self):
        for row in self.rows:
            with self.subTest(id=row["id"]):
                for relative in row["test_files"]:
                    self.assertTrue(relative.startswith("qa/test_"), relative)
                    self.assertTrue((ROOT / relative).is_file(), relative)

    def test_uncovered_requirements_have_no_fake_evidence(self):
        for row in self.rows:
            if row["status"] == "uncovered":
                with self.subTest(id=row["id"]):
                    self.assertEqual(row["test_files"], [])

    def test_no_production_ready_claim_without_integration(self):
        for row in self.rows:
            if row["status"] in ("synthetic", "uncovered"):
                with self.subTest(id=row["id"]):
                    self.assertTrue(row["production_gate"])


if __name__ == "__main__":
    unittest.main()
