import subprocess
import tempfile
from pathlib import Path
import unittest
from site_builder.device_sync import SyncError, inspect

def run(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

class DeviceSyncTests(unittest.TestCase):
    def test_clean_and_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(root, "init", "-q")
            run(root, "config", "user.name", "CYBRA Test")
            run(root, "config", "user.email", "cybra@example.invalid")
            run(root, "remote", "add", "origin", "https://example.invalid/cybra.git")
            (root/"README.md").write_text("test")
            run(root, "add", "README.md")
            run(root, "commit", "-qm", "initial")
            report = inspect(root, "https://example.invalid/cybra.git")
            self.assertTrue(report["build_allowed"])
            self.assertEqual(len(report["revision"]), 40)
            (root/"README.md").write_text("changed")
            self.assertTrue(inspect(root)["dirty"])

    def test_remote_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(root, "init", "-q")
            run(root, "config", "user.name", "CYBRA Test")
            run(root, "config", "user.email", "cybra@example.invalid")
            run(root, "remote", "add", "origin", "https://example.invalid/cybra.git")
            (root/"README.md").write_text("test")
            run(root, "add", ".")
            run(root, "commit", "-qm", "initial")
            with self.assertRaises(SyncError):
                inspect(root, "https://wrong.invalid/cybra.git")

if __name__ == "__main__":
    unittest.main()
