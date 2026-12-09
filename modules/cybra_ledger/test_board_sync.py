"""Synthetic Board order records: local journal compatibility, not live replication."""
import shutil
import tempfile
import unittest
from pathlib import Path
from journal import Ledger

class BoardJournalSyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "source.jsonl"
        self.ledger = Ledger(self.path)

    def test_order_lifecycle_and_chain(self):
        first = self.ledger.append("board_order", {"order_id": "demo-1", "status": "requested"})
        second = self.ledger.append("board_order", {"order_id": "demo-1", "status": "delivered"})
        self.assertEqual(second["previous"], first["hash"])
        self.assertEqual(self.ledger.verify(), [first, second])

    def test_isolated_snapshot_restore(self):
        self.ledger.append("board_order", {"order_id": "demo-2", "status": "requested"})
        expected = self.ledger.verify()
        restored = self.root / "restored.jsonl"
        shutil.copyfile(self.path, restored)
        self.assertEqual(restored.read_bytes(), self.path.read_bytes())
        recovered = Ledger(restored)
        self.assertEqual(recovered.verify(), expected)
        recovered.append("board_order", {"order_id": "demo-2", "status": "delivered"})
        self.assertEqual(len(recovered.verify()), 2)
        self.assertEqual(self.ledger.verify(), expected)

    def test_corrupted_snapshot_rejected(self):
        self.ledger.append("board_order", {"order_id": "demo-3", "status": "requested"})
        restored = self.root / "corrupt.jsonl"
        restored.write_text(self.path.read_text().replace("requested", "delivered"))
        with self.assertRaises(ValueError):
            Ledger(restored).verify()

if __name__ == "__main__":
    unittest.main()
