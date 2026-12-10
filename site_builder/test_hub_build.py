import tempfile
import unittest
from pathlib import Path
from site_builder.hub_build import build_with_hub
from site_builder.release import verify

SHA = "a"*40
def runs():
    return [{"name": name, "head_sha": SHA, "event": "push",
             "status": "completed", "conclusion": "success"}
            for name in ("Node.js CI", "CYBRA Site Builder", "CYBRA Release Status")]

class HubBuildTests(unittest.TestCase):
    def test_build_contains_hub_and_verified_checksum(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"private"
            manifest = build_with_hub(out, revision=SHA, runs=runs(),
                                      sync="passed", integrity="passed", rehearsal="passed")
            self.assertEqual(verify(out), manifest)
            page = (out/"index.html").read_text(encoding="utf-8")
            self.assertIn("Golden Smart Dump rehearsal: passed", page)
            self.assertIn("Published (verified): no", page)
    def test_missing_checks_block_release(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"private"
            build_with_hub(out, revision=SHA, runs=[])
            self.assertIn("Release allowed: no", (out/"index.html").read_text())
    def test_revision_mismatch_blocks_release(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"private"
            build_with_hub(out, revision="b"*40, runs=runs(),
                           sync="passed", integrity="passed")
            self.assertIn("Release allowed: no", (out/"index.html").read_text())
    def test_invalid_status_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                build_with_hub(Path(temp)/"private", revision=SHA, runs=runs(),
                               integrity="<script>")
if __name__ == "__main__":
    unittest.main()
