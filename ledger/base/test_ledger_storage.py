"""Tests-first specification: SQLite storage snapshot, independent verification and safe restore."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
def load(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
storage=load("ledger_storage")
verifier=load("verify_ledger_storage")

class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.db=self.root/"ledger.db"
        with sqlite3.connect(self.db) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, amount INTEGER NOT NULL)")
            conn.execute("INSERT INTO entries(amount) VALUES (25)")
    def test_snapshot_restore_and_verify(self):
        snapshot=self.root/"snapshot.sqlite3"
        evidence=storage.snapshot(self.db,snapshot)
        self.assertEqual(evidence["status"],"created")
        self.assertEqual(verifier.verify(snapshot)["status"],"verified")
        restored=self.root/"restored.sqlite3"
        storage.restore(snapshot,restored)
        self.assertEqual(verifier.verify(restored)["sha256"],evidence["sha256"])
        with sqlite3.connect(restored) as db:
            self.assertEqual(db.execute("SELECT amount FROM entries").fetchone()[0],25)
    def test_never_overwrite_existing_snapshot_or_restore(self):
        snapshot=self.root/"snapshot.sqlite3"
        snapshot.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):storage.snapshot(self.db,snapshot)
        self.assertEqual(snapshot.read_bytes(),b"keep")
        source=self.root/"source.sqlite3"
        storage.snapshot(self.db,source)
        with self.assertRaises(FileExistsError):storage.restore(source,snapshot)
        self.assertEqual(snapshot.read_bytes(),b"keep")
    def test_corrupt_snapshot_is_rejected(self):
        damaged=self.root/"bad.sqlite3"
        damaged.write_bytes(b"not sqlite")
        self.assertEqual(verifier.verify(damaged)["status"],"failed")
        with self.assertRaises(ValueError):storage.restore(damaged,self.root/"recovered.sqlite3")
        self.assertFalse((self.root/"recovered.sqlite3").exists())
    def test_wal_committed_records_included(self):
        db=sqlite3.connect(self.db)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("INSERT INTO entries(amount) VALUES (77)")
            db.commit()
            snap=self.root/"wal.sqlite3"
            storage.snapshot(self.db,snap)
            with sqlite3.connect(snap) as copy:
                self.assertEqual(copy.execute("SELECT COUNT(*) FROM entries").fetchone()[0],2)
        finally:db.close()
    def test_source_missing_and_invalid_paths(self):
        with self.assertRaises(FileNotFoundError):storage.snapshot(self.root/"missing",self.root/"dest")
        with self.assertRaises(ValueError):storage.snapshot(self.db,self.db)
if __name__=="__main__":unittest.main()
