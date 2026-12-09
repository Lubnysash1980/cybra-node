import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.smart_dump import SmartDump
from modules.smart_dump.golden_fixture_dump import (
    create_fixture_dump, verify_fixture_dump, restore_fixture_dump, sha256,
)

class GoldenIntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = Ledger(self.root / "source.jsonl")
        self.ledger.append("board_order", {"order_id": "fixture-1", "status": "requested"})
        self.ledger.append("board_order", {"order_id": "fixture-1", "status": "delivered"})
        self.db = SmartDump(self.root / "source.sqlite")
        self.db.record("fixture", "first", "detected", 1)
        self.db.record("fixture", "second", "reproduced", 1)
        self.dump = self.root / "golden"
        create_fixture_dump(self.ledger.path, self.db.path, self.dump)
        self.pin = sha256(self.dump / "manifest.json")
        self.destination = self.root / "restore"

    def reject_restore(self):
        with self.assertRaises(ValueError):
            restore_fixture_dump(self.dump, self.destination, self.pin)
        self.assertFalse(self.destination.exists())

    def test_valid_manifest_and_hashes(self):
        manifest = verify_fixture_dump(self.dump, self.pin)
        for name, expected in manifest["sha256"].items():
            self.assertEqual(sha256(self.dump / name), expected)

    def test_restore_both_histories_and_sqlite_integrity(self):
        restore_fixture_dump(self.dump, self.destination, self.pin)
        self.assertEqual(Ledger(self.destination / "ledger.jsonl").verify(), self.ledger.verify())
        recovered = SmartDump(self.destination / "checkpoints.sqlite")
        self.assertEqual(recovered.history("fixture"), self.db.history("fixture"))
        with sqlite3.connect(self.destination / "checkpoints.sqlite") as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        for name in ("ledger.jsonl", "checkpoints.sqlite"):
            self.assertEqual(sha256(self.destination / name), sha256(self.dump / name))

    def test_modified_ledger_rejected(self):
        with (self.dump / "ledger.jsonl").open("ab") as handle:
            handle.write(b"corruption")
        self.reject_restore()

    def test_modified_sqlite_rejected(self):
        with sqlite3.connect(self.dump / "checkpoints.sqlite") as db:
            db.execute("UPDATE checkpoints SET sha=?", ("0" * 64,))
        self.reject_restore()

    def test_truncated_file_rejected(self):
        (self.dump / "ledger.jsonl").write_bytes(b"")
        self.reject_restore()

    def test_missing_file_rejected(self):
        (self.dump / "checkpoints.sqlite").unlink()
        self.reject_restore()

    def test_manifest_rewrite_rejected(self):
        manifest = self.dump / "manifest.json"
        body = json.loads(manifest.read_text())
        body["sha256"]["ledger.jsonl"] = "0" * 64
        manifest.write_text(json.dumps(body))
        self.reject_restore()

    def test_symlink_rejected(self):
        path = self.dump / "ledger.jsonl"
        path.unlink()
        path.symlink_to(self.ledger.path)
        self.reject_restore()

    def test_existing_destination_not_overwritten(self):
        self.destination.mkdir()
        sentinel = self.destination / "keep"
        sentinel.write_text("unchanged")
        with self.assertRaises(FileExistsError):
            restore_fixture_dump(self.dump, self.destination, self.pin)
        self.assertEqual(sentinel.read_text(), "unchanged")

if __name__ == "__main__":
    unittest.main()
