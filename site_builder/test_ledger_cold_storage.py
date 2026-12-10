"""Paired tests for ledger_cold_storage.py; never touch real user files."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from site_builder.ledger_cold_storage import store, verify, restore

class ColdStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "source.bin"
        self.source.write_bytes(b"CYBRA offline test payload")
        self.device = self.root / "device"
        self.sd = self.root / "sd"
        self.usb = self.root / "usb"
        for folder in (self.device, self.sd, self.usb):
            folder.mkdir()

    def test_store_and_verify_each_target(self):
        for folder in (self.device, self.sd, self.usb):
            result = store(self.source, folder, "test.bin")
            self.assertEqual(result["status"], "VERIFIED")
            self.assertEqual(verify(folder / "test.bin", result["sha256"])["status"], "VERIFIED")

    def test_restore_from_verified_backup(self):
        stored = store(self.source, self.sd, "backup.bin")
        restored = restore(self.sd / "backup.bin", self.usb, "restored.bin", stored["sha256"])
        self.assertEqual(restored["sha256"], stored["sha256"])
        self.assertEqual((self.usb / "restored.bin").read_bytes(), self.source.read_bytes())

    def test_corrupted_backup_refused(self):
        stored = store(self.source, self.sd, "backup.bin")
        (self.sd / "backup.bin").write_bytes(b"tampered")
        self.assertEqual(verify(self.sd / "backup.bin", stored["sha256"])["status"], "FAIL")
        with self.assertRaises(ValueError):
            restore(self.sd / "backup.bin", self.usb, "restored.bin", stored["sha256"])

    def test_no_overwrite(self):
        store(self.source, self.device, "test.bin")
        with self.assertRaises(FileExistsError):
            store(self.source, self.device, "test.bin")

    def test_no_path_traversal(self):
        with self.assertRaises(ValueError):
            store(self.source, self.device, "../escape.bin")

    def test_symlink_source_refused(self):
        link = self.root / "link.bin"
        link.symlink_to(self.source)
        with self.assertRaises(ValueError):
            store(link, self.device, "test.bin")

if __name__ == "__main__":
    unittest.main()
