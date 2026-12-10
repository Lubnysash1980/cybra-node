import hashlib
import html
import json
import tempfile
import unittest
from pathlib import Path
from site_builder.builder import build, ROUTES
from site_builder.release import verify

SHA = "abcdef0123456789abcdef0123456789abcdef01"

class MenuIntegrationTests(unittest.TestCase):
    def test_private_menu_all_targets_exist_and_are_unique(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"private"
            build(out, revision=SHA, portal="private")
            page = (out/"index.html").read_text(encoding="utf-8")
            for key, label in ROUTES.items():
                self.assertEqual(page.count('id="'+key+'"'), 1)
                self.assertIn('href="#'+key+'"', page)
                self.assertIn(html.escape(label), page)
            self.assertEqual(verify(out)["revision"], SHA)
    def test_board_to_private_navigation_and_disabled_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/"board"
            build(out, revision=SHA, portal="board")
            page=(out/"index.html").read_text(encoding="utf-8")
            self.assertIn('href="../private/#ledger"', page)
            self.assertIn('href="../private/#hub"', page)
            self.assertIn('id="ads"', page)
            self.assertIn("Розміщення та оплата вимкнені", page)
            self.assertEqual(verify(out)["portal"], "board")
    def test_no_unimplemented_transaction_forms_or_scripts(self):
        with tempfile.TemporaryDirectory() as temp:
            for portal in ("private","board"):
                out=Path(temp)/portal
                build(out, revision=SHA, portal=portal)
                page=(out/"index.html").read_text(encoding="utf-8")
                self.assertNotIn("<form",page)
                self.assertNotIn("<script",page)
                self.assertNotIn('href="#"',page)
    def test_reproducible_manifest_and_content(self):
        with tempfile.TemporaryDirectory() as temp:
            a=Path(temp)/"a"
            b=Path(temp)/"b"
            self.assertEqual(build(a,revision=SHA),build(b,revision=SHA))
            self.assertEqual((a/"index.html").read_bytes(),(b/"index.html").read_bytes())
            self.assertEqual(verify(a)["files"]["index.html"],
                             hashlib.sha256((a/"index.html").read_bytes()).hexdigest())
if __name__ == "__main__":
    unittest.main()
