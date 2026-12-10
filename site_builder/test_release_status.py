import json
import tempfile
import unittest
from pathlib import Path
from site_builder.release_status import summarize, from_file, render_status

class ReleaseStatusTests(unittest.TestCase):
    def test_all_green_without_publish(self):
        result = summarize("passed", "passed", "passed", "unavailable")
        self.assertTrue(result["release_allowed"])
        self.assertFalse(result["published"])
    def test_integrity_failure_blocks(self):
        result = summarize("passed", "passed", "failed", "passed")
        self.assertFalse(result["release_allowed"])
    def test_unknown_blocks(self):
        with self.assertRaises(ValueError):
            summarize("passed", "passed", "unknown", "unavailable")
    def test_missing_status_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "status.json"
            path.write_text(json.dumps({"build": "passed"}))
            self.assertFalse(from_file(path)["release_allowed"])
    def test_html_summary(self):
        page = render_status(summarize("passed", "pending", "passed", "unavailable"))
        self.assertIn("CYBRA Hub", page)
        self.assertIn("Release allowed: no", page)

if __name__ == "__main__":
    unittest.main()
