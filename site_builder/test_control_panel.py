import unittest
from site_builder.control_panel import render

class ControlPanelTests(unittest.TestCase):
    def test_html_escaped(self):
        page = render({"revision": "<script>x</script>", "files": {"<img>": "abc"}})
        self.assertNotIn("<script>", page)
        self.assertNotIn("<img>", page)
        self.assertIn("&lt;script&gt;", page)
    def test_read_only(self):
        self.assertIn("Лише перегляд", render({"revision": "abc", "files": {}}))
    def test_bad_manifest(self):
        with self.assertRaises(ValueError):
            render({"files": []})
    def test_sorted_entries(self):
        page = render({"files": {"z": "1", "a": "2"}})
        self.assertLess(page.index("<td>a</td>"), page.index("<td>z</td>"))
if __name__ == "__main__":
    unittest.main()
