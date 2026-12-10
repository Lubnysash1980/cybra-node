import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from site_builder.golden_integrity import verify

class GoldenIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "dump.bin").write_bytes(b"CYBRA test backup")
        self.manifest = self.root / "manifest.json"
        self.write_manifest({"dump.bin": hashlib.sha256(b"CYBRA test backup").hexdigest()})
    def write_manifest(self, files):
        self.manifest.write_text(json.dumps({"files": files}), encoding="utf-8")
    def test_valid(self):
        self.assertEqual(verify(self.root, self.manifest)["status"], "passed")
    def test_corrupted(self):
        (self.root / "dump.bin").write_bytes(b"changed")
        self.assertEqual(verify(self.root, self.manifest)["status"], "failed")
    def test_missing(self):
        (self.root / "dump.bin").unlink()
        self.assertEqual(verify(self.root, self.manifest)["status"], "failed")
    def test_traversal(self):
        self.write_manifest({"../secret": "a"*64})
        with self.assertRaises(ValueError):
            verify(self.root, self.manifest)
    def test_empty_manifest(self):
        self.write_manifest({})
        with self.assertRaises(ValueError):
            verify(self.root, self.manifest)
    def test_symlink_escape(self):
        (self.root / "dump.bin").unlink()
        (self.root / "dump.bin").symlink_to(self.manifest)
        with self.assertRaises(ValueError):
            verify(self.root, self.manifest)
if __name__ == "__main__":
    unittest.main()
