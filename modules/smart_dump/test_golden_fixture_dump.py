import concurrent.futures
import json
import subprocess
import sys
import threading
from unittest.mock import patch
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

    def test_unsupported_format_rejected_even_with_valid_checksum(self):
        manifest = self.dump / "manifest.json"
        body = json.loads(manifest.read_text(encoding="utf-8"))
        body["format"] += 1
        manifest.write_text(json.dumps(body), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid fixture manifest"):
            restore_fixture_dump(self.dump, self.destination, sha256(manifest))
        self.assertFalse(self.destination.exists())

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

    @staticmethod
    def interrupt_copy(source, destination):
        Path(destination).write_bytes(b"partial")
        raise OSError("injected interrupted copy")

    def test_create_failure_can_retry_same_name(self):
        target = self.root / "interrupted"
        with patch("modules.smart_dump.golden_fixture_dump.shutil.copyfile", self.interrupt_copy):
            with self.assertRaisesRegex(OSError, "injected"):
                create_fixture_dump(self.ledger.path, self.db.path, target)
        self.assertFalse(target.exists())
        self.assertFalse(list(self.root.glob(".interrupted.stage-*")))
        create_fixture_dump(self.ledger.path, self.db.path, target)
        verify_fixture_dump(target, sha256(target / "manifest.json"))

    def test_restore_failure_hides_partial_output(self):
        def interrupt(source, destination):
            Path(destination).write_bytes(b"partial")
            self.assertFalse(self.destination.exists())
            raise OSError("injected")
        with patch("modules.smart_dump.golden_fixture_dump.shutil.copyfile", interrupt):
            with self.assertRaisesRegex(OSError, "injected"):
                restore_fixture_dump(self.dump, self.destination, self.pin)
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob(".restore.stage-*")))
        restore_fixture_dump(self.dump, self.destination, self.pin)

    def test_repeat_dump_has_same_hashes(self):
        second = self.root / "second"
        create_fixture_dump(self.ledger.path, self.db.path, second)
        for filename in ("manifest.json", "ledger.jsonl", "checkpoints.sqlite"):
            self.assertEqual(sha256(self.dump / filename), sha256(second / filename))

    def test_process_exit_does_not_reserve_final_name(self):
        target = self.root / "killed"
        helper = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from modules.smart_dump.golden_fixture_dump import create_fixture_dump
def stop(_source, destination):
    Path(destination).write_bytes(b"incomplete")
    os._exit(37)
with patch("modules.smart_dump.golden_fixture_dump.shutil.copyfile", stop):
    create_fixture_dump(*sys.argv[1:])
"""
        proc = subprocess.run([sys.executable, "-c", helper, str(self.ledger.path),
                               str(self.db.path), str(target)], timeout=10)
        self.assertEqual(proc.returncode, 37)
        self.assertFalse(target.exists())
        create_fixture_dump(self.ledger.path, self.db.path, target)
        verify_fixture_dump(target, sha256(target / "manifest.json"))

    def test_two_writers_one_complete_copy(self):
        target = self.root / "race"
        other = self.root / "other.jsonl"
        other.write_bytes(b"other immutable test input")
        ready = threading.Barrier(2, timeout=5)
        from shutil import copyfile
        def copy_both(source, destination):
            ready.wait()
            return copyfile(source, destination)
        def create(source):
            try:
                create_fixture_dump(source, self.db.path, target)
                return source
            except FileExistsError:
                return None
        with patch("modules.smart_dump.golden_fixture_dump.shutil.copyfile", copy_both):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                sources = list(pool.map(create, [self.ledger.path, other]))
        winners = [s for s in sources if s is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual((target / "ledger.jsonl").read_bytes(), Path(winners[0]).read_bytes())
        verify_fixture_dump(target, sha256(target / "manifest.json"))

if __name__ == "__main__":
    unittest.main()

