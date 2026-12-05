import pathlib
import shutil
import subprocess
import tempfile
import unittest

from store import Store


@unittest.skipUnless(shutil.which("git"), "Git is required")
class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name) / "repos"
        self.store = Store(self.root)

    def test_empty(self):
        self.assertEqual(self.store.list(), [])

    def test_create_and_list(self):
        self.store.create("alpha")
        self.store.create("beta")
        self.assertEqual(self.store.list(), ["alpha", "beta"])

    def test_duplicate(self):
        self.store.create("alpha")
        with self.assertRaises(FileExistsError):
            self.store.create("alpha")

    def test_bad_names(self):
        for name in ("../x", "/tmp/x", "-flag", "a/b", "a\\b", ".", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.store.create(name)

    def test_missing(self):
        with self.assertRaises(FileNotFoundError):
            self.store.refs("missing")

    def test_empty_refs(self):
        self.store.create("alpha")
        self.assertEqual(self.store.refs("alpha"), [])

    def test_clone_commit_push(self):
        self.store.create("alpha")
        work = pathlib.Path(self.temp.name) / "work"
        def git(*args):
            return subprocess.check_output(["git", *map(str, args)], text=True).strip()
        git("clone", self.root / "alpha.git", work)
        (work / "README.md").write_text("demo\n")
        git("-C", work, "add", "README.md")
        git("-C", work, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-m", "initial")
        git("-C", work, "push", "origin", "HEAD:refs/heads/main")
        sha = git("-C", work, "rev-parse", "HEAD")
        self.assertEqual(self.store.refs("alpha"), [{"ref": "refs/heads/main", "sha": sha}])

    def test_non_repo(self):
        (self.root / "fake.git").mkdir()
        self.assertEqual(self.store.list(), [])

    def test_symlink(self):
        self.store.create("alpha")
        link = self.root / "alias.git"
        try:
            link.symlink_to(self.root / "alpha.git", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        with self.assertRaises(ValueError):
            self.store.refs("alias")
        self.assertEqual(self.store.list(), ["alpha"])


if __name__ == "__main__":
    unittest.main()
