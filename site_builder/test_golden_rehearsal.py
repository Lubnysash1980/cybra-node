import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from site_builder.golden_rehearsal import rehearse, render_hub_evidence

class GoldenRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "backup").mkdir()
        (self.root / "backup" / "dump.bin").write_bytes(b"synthetic CYBRA backup")
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({"files": {
            "backup/dump.bin": hashlib.sha256(b"synthetic CYBRA backup").hexdigest()
        }}), encoding="utf-8")
    def test_rehearsal_passes(self):
        self.assertEqual(rehearse(self.root, self.manifest)["status"], "passed")
    def test_corruption_fails_closed(self):
        (self.root / "backup" / "dump.bin").write_bytes(b"corrupted")
        self.assertEqual(rehearse(self.root, self.manifest)["status"], "failed")
    def test_no_source_mutation(self):
        original = (self.root / "backup" / "dump.bin").read_bytes()
        rehearse(self.root, self.manifest)
        self.assertEqual((self.root / "backup" / "dump.bin").read_bytes(), original)
    def test_hub_does_not_claim_published(self):
        html = render_hub_evidence(build="passed", sync="passed", integrity="passed", rehearsal="passed")
        self.assertIn("Golden Smart Dump rehearsal: passed", html)
        self.assertIn("Published (verified): no", html)
    def test_rehearsal_is_not_integrity(self):
        html = render_hub_evidence(rehearsal="passed")
        self.assertIn("Release allowed: no", html)
if __name__ == "__main__":
    unittest.main()
