import tempfile
import subprocess
from pathlib import Path
import unittest
from site_builder.safe_update import plan, update
from site_builder.device_sync import SyncError

def run(*args):
    subprocess.run(args, check=True, capture_output=True, text=True)

class SafeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.remote = root/"remote.git"
        self.repo = root/"work"
        run("git", "init", "--bare", "-q", str(self.remote))
        run("git", "clone", "-q", str(self.remote), str(self.repo))
        run("git", "-C", str(self.repo), "config", "user.name", "Test")
        run("git", "-C", str(self.repo), "config", "user.email", "test@example.invalid")
        run("git", "-C", str(self.repo), "checkout", "-qb", "main")
        (self.repo/"README").write_text("initial")
        run("git", "-C", str(self.repo), "add", "README")
        run("git", "-C", str(self.repo), "commit", "-qm", "init")
        run("git", "-C", str(self.repo), "push", "-qu", "origin", "main")
        self.url = str(self.remote)

    def test_dry_run_is_non_mutating(self):
        before = (self.repo/"README").read_text()
        self.assertEqual(update(self.repo, self.url)["status"], "dry-run")
        self.assertEqual((self.repo/"README").read_text(), before)

    def test_dirty_tree_refused(self):
        (self.repo/"README").write_text("dirty")
        with self.assertRaises(SyncError):
            plan(self.repo, self.url)

    def test_wrong_remote_refused(self):
        with self.assertRaises(SyncError):
            plan(self.repo, "https://wrong.invalid/repo.git")

    def test_fast_forward_noop(self):
        result = update(self.repo, self.url, apply=True)
        self.assertEqual(result["before"], result["after"])

if __name__ == "__main__":
    unittest.main()
