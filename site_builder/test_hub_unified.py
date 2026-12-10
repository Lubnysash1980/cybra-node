import unittest
from site_builder.hub_unified import unified_page

SHA = "a" * 40
def runs():
    return [{"name": name, "head_sha": SHA, "event": "push",
             "status": "completed", "conclusion": "success"}
            for name in ("Node.js CI", "CYBRA Site Builder", "CYBRA Release Status")]

class HubUnifiedTests(unittest.TestCase):
    def test_all_evidence_shown(self):
        page = unified_page({"revision": SHA, "files": {}}, runs(), SHA,
                            sync="passed", integrity="passed", rehearsal="passed")
        self.assertIn("Golden Smart Dump rehearsal: passed", page)
        self.assertIn("Release allowed: yes", page)
        self.assertIn("Published (verified): no", page)
    def test_missing_ci_blocks_release(self):
        page = unified_page({"revision": SHA}, [], SHA, sync="passed", integrity="passed")
        self.assertIn("Release allowed: no", page)
    def test_missing_integrity_blocks_release(self):
        page = unified_page({"revision": SHA}, runs(), SHA, sync="passed")
        self.assertIn("Release allowed: no", page)
    def test_mismatched_revision_rejected(self):
        with self.assertRaises(ValueError):
            unified_page({"revision": "b"*40}, runs(), SHA)
    def test_invalid_rehearsal_rejected(self):
        with self.assertRaises(ValueError):
            unified_page({"revision": SHA}, runs(), SHA, rehearsal="<script>")
    def test_manifest_escaping(self):
        page = unified_page({"revision": SHA, "files": {"<script>": "hash"}}, runs(), SHA)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
if __name__ == "__main__":
    unittest.main()
