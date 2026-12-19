import concurrent.futures
import json
import tempfile
import unittest
from pathlib import Path

from journal import Ledger


class JournalRegressionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "ledger.jsonl"
        self.ledger = Ledger(self.path)

    def test_reopen_preserves_chain_and_resumes_sequence(self):
        first = self.ledger.append("synthetic", {"amount": 25})
        reopened = Ledger(self.path)
        self.assertEqual(reopened.verify(), [first])
        second = reopened.append("synthetic", {"amount": 50})
        self.assertEqual(second["id"], 2)
        self.assertEqual(second["previous"], first["hash"])
        self.assertEqual(self.ledger.verify(), [first, second])

    def test_concurrent_writers_preserve_every_record(self):
        def append(number):
            return Ledger(self.path).append("synthetic", {"number": number})

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            committed = list(pool.map(append, range(16)))
        entries = self.ledger.verify()
        self.assertEqual(entries, sorted(committed, key=lambda record: record["id"]))
        self.assertEqual([record["id"] for record in entries], list(range(1, 17)))
        self.assertCountEqual([record["data"]["number"] for record in entries], range(16))

    def test_duplicate_sequence_rejected_without_mutating_journal(self):
        first = self.ledger.append("synthetic", {"amount": 25})
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(first) + "\n")
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "Broken ledger sequence at line 2"):
            self.ledger.append("synthetic", {"amount": 50})
        self.assertEqual(self.path.read_bytes(), original)

    def test_storage_error_propagates_and_later_append_succeeds(self):
        self.path.mkdir()
        with self.assertRaises(OSError):
            self.ledger.append("synthetic", {"amount": 25})
        self.assertEqual(list(self.path.iterdir()), [])
        self.path.rmdir()
        record = self.ledger.append("synthetic", {"amount": 50})
        self.assertEqual(record["id"], 1)
        self.assertEqual(self.ledger.verify(), [record])

    def test_unterminated_tail_blocks_append_without_mutation(self):
        self.ledger.append("fixture", {"value": 1})
        original = self.path.read_bytes().rstrip(b"\r\n")
        self.path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.ledger.append("fixture", {"value": 2})
        self.assertEqual(self.path.read_bytes(), original)

    def test_duplicate_json_field_rejected(self):
        self.ledger.append("fixture", {"value": 1})
        original = self.path.read_bytes().replace(b'"value":1', b'"value":2,"value":1')
        self.path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.ledger.verify()
        self.assertEqual(self.path.read_bytes(), original)

    def test_nested_sensitive_fields_and_nonfinite_numbers(self):
        for data in ({"nested": [{"PassWord": "fixture"}]}, {"x": float("nan")},
                     {"x": float("inf")}, {1: "ambiguous"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.ledger.append("fixture", data)
        self.assertFalse(self.path.exists())

    def test_append_detaches_mutable_input(self):
        data = {"nested": [{"value": 1}]}
        record = self.ledger.append("fixture", data)
        data["nested"][0]["value"] = 2
        self.assertEqual(self.ledger.verify(), [record])
