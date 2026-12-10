import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from site_builder.builder import build, PRIMARY

class SiteBuilderTests(unittest.TestCase):
    def test_deterministic_private_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = build(Path(tmp) / "a", revision="abcdef012345", portal="private")
            b = build(Path(tmp) / "b", revision="abcdef012345", portal="private")
            self.assertEqual(a, b)
            page = (Path(tmp) / "a/index.html").read_text()
            self.assertIn('id="ledger"', page)
            self.assertIn('Статус API: не підключено', page)
            self.assertEqual(a["files"]["index.html"], hashlib.sha256(page.encode()).hexdigest())

    def test_board_links_to_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(Path(tmp) / "board", revision="abcdef012345", portal="board")
            self.assertIn(PRIMARY, (Path(tmp) / "board/index.html").read_text())

    def test_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            build(out, revision="abcdef012345")
            with self.assertRaises(ValueError):
                build(out, revision="abcdef012345")

    def test_refuse_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "actual").mkdir()
            (base / "link").symlink_to(base / "actual", target_is_directory=True)
            with self.assertRaises(ValueError):
                build(base / "link", revision="abcdef012345")

    def test_invalid_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build(Path(tmp) / "x", revision="<script>")

if __name__ == "__main__":
    unittest.main()
