import json
import tempfile
import unittest
from pathlib import Path
from journal import Ledger

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "ledger.jsonl"
        self.ledger = Ledger(self.path)

    def test_append_and_verify(self):
        self.assertEqual(self.ledger.verify(), [])
        first = self.ledger.append("ride", {"trip": "abc", "status": "created"})
        second = self.ledger.append("ride", {"trip": "abc", "status": "completed"})
        self.assertEqual(second["previous"], first["hash"])
        self.assertEqual(len(self.ledger.verify()), 2)

    def test_rejects_tampering(self):
        self.ledger.append("listing", {"id": "a"})
        self.path.write_text(self.path.read_text().replace('"a"', '"b"'))
        with self.assertRaises(ValueError):
            self.ledger.verify()
        with self.assertRaises(ValueError):
            self.ledger.append("listing", {"id": "c"})

    def test_rejects_credentials(self):
        with self.assertRaises(ValueError):
            self.ledger.append("account", {"private_key": "unsafe"})

    def test_rejects_truncated_or_invalid_journal(self):
        self.path.write_text('{"bad": true}\n')
        with self.assertRaises(ValueError):
            self.ledger.verify()

if __name__ == "__main__":
    unittest.main()
